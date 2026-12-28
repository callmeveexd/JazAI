import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.core import commands, reminders, safe_files

NOW = datetime(2026, 12, 28, 9, 0)


class ReminderFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "reminders.json"
        self.store = reminders.ReminderStore(self.path)
        patch = mock.patch.object(safe_files, "PAUSE", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_busy_file_does_not_lose_the_waiting_reminders(self):
        self.store.add("pay rent", datetime(2027, 1, 1, 9))
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "busy")):
            with self.assertRaises(OSError):
                self.store.add("call mom", datetime(2027, 1, 1, 10))
        self.assertEqual([r["text"] for r in self.store.pending()], ["pay rent"])

    def test_a_file_that_is_busy_for_a_moment_is_saved_on_the_next_try(self):
        real, calls = os.replace, []

        def replace(a, b):
            calls.append(b)
            if len(calls) < 3:
                raise PermissionError(5, "Access is denied")
            real(a, b)

        with mock.patch.object(safe_files.os, "replace", replace):
            self.store.add("pay rent", datetime(2027, 1, 1, 9))
        self.assertEqual(len(self.store.pending()), 1)

    def test_a_damaged_file_is_kept_aside(self):
        self.path.write_text('[{"id": "a", "text": "pay re')
        self.store.add("call mom", datetime(2027, 1, 1, 10))
        self.assertIn("pay re", self.path.with_name("reminders.json.damaged").read_text())
        self.assertEqual(len(self.store.pending()), 1)

    def test_a_time_with_a_zone_does_not_stop_every_reminder(self):
        self.path.write_text('[{"id":"a","text":"x","due":"2026-12-01T08:00:00+00:00"},{"id":"b","text":"y","due":"2026-12-28T08:00:00"}]')
        self.assertEqual([r["id"] for r in self.store.due(NOW)], ["a", "b"])


class HugeNumberTests(unittest.TestCase):
    def test_huge_amounts_get_an_answer(self):
        for amount in ("99999999999 weeks", "9" * 400 + " days"):
            request = reminders.parse("remind me in " + amount + " to x", NOW)
            self.assertEqual(request.kind, "unknown", amount[:20])
        action = commands.parse("set a timer for " + "9" * 400 + " minutes", {})
        self.assertEqual(action.kind, "unknown")


if __name__ == "__main__":
    unittest.main()
