"""A settings file that cannot be read must never cost a pairing, and a device is never left waiting for nothing."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_companion_stress as stress  # noqa: E402
from test_companion_stress import c, mask_frame  # noqa: E402


class Unreadable(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}), mock.patch.object(c.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)
        self.path = c.settings_file()
        c.save_settings({"enabled": True, "devices": {"d": {"name": "board", "hash": "h"}}})

    def test_saving_after_a_failed_read_keeps_the_pairings(self):
        with mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "in use")):
            settings = c.load_settings()
        self.assertTrue(settings["unreadable"])
        settings["enabled"] = True                       # the box was ticked again in Settings
        with self.assertRaises(OSError):
            c.save_settings(settings)
        self.assertEqual(c.load_settings()["devices"], {"d": {"name": "board", "hash": "h"}})
        self.assertNotIn("unreadable", c.load_settings())

    def test_a_damaged_file_is_kept_aside(self):
        self.path.write_text("{half", encoding="utf-8")
        self.assertEqual(c.load_settings()["devices"], {})
        self.assertEqual(self.path.with_name("companion.json.damaged").read_text(encoding="utf-8"), "{half")
        c.save_settings({"enabled": True, "devices": {}})
        self.assertTrue(json.loads(self.path.read_text(encoding="utf-8"))["enabled"])

    def test_no_file_yet_is_normal(self):
        self.path.unlink()
        self.assertNotIn("unreadable", c.load_settings())


class NeverLeftWaiting(stress.Case):
    def test_a_recording_that_is_too_long_ends_in_idle(self):
        self.start()
        board = self.board()
        with mock.patch.object(c, "MAX_AUDIO_BYTES", 20000):
            board.text(type="listen_start")
            board.until("state", "listening")
            for _ in range(12):
                board.sock.sendall(mask_frame(2, b"\0" * 2000))
            self.assertIn("too long", board.until("error")["message"])
            board.until("state", "idle")
            board.text(type="listen_end")                # the board now shows "Thinking"
            board.until("state", "idle")


if __name__ == "__main__":
    unittest.main()
