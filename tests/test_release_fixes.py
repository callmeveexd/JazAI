"""0.2.0: terms of use inside the app, the command log under Observation Lock, calendar time zones, companion origin."""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.core import agenda, commands, home_actions, terms, updater   # noqa: E402

try:
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
    from app.ui import chat_app, terms_dialog, web_research_panel
except ImportError:
    chat_app = None

TERMS = "JAZAI TERMS OF USE\nTerms version: 1\nBe kind.\n"


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def app_folder(self, name="app.new", text=TERMS):
        folder = self.folder / "Programs" / name
        (folder / "setup").mkdir(parents=True)
        if text is not None:
            (folder / "setup" / "TERMS.txt").write_text(text, encoding="utf-8")
        return folder


class TermsRecord(Base):
    def test_a_yes_in_the_app_counts_for_setup_and_the_other_way_round(self):
        sys.path.insert(0, str(ROOT / "setup"))
        self.addCleanup(sys.path.remove, str(ROOT / "setup"))
        import jazai_setup
        ctx = type("Ctx", (), {})()
        ctx.paths = type("Paths", (), {"data": self.folder / "JazAI"})()
        shipped = (ROOT / "setup" / "TERMS.txt").read_text(encoding="utf-8-sig")
        self.assertEqual(terms.version_of(shipped), jazai_setup.terms_version(shipped))
        self.assertEqual(terms.record_file(), jazai_setup.terms_record(ctx))
        self.assertFalse(jazai_setup.terms_accepted(ctx, shipped))
        terms.record(shipped, "app update")
        self.assertTrue(jazai_setup.terms_accepted(ctx, shipped))
        ctx.dry_run, ctx.accept_terms, ctx.log = False, True, lambda text: None
        terms.record_file().unlink()
        jazai_setup.ensure_terms(ctx)
        self.assertTrue(terms.accepted(shipped))

    def test_newer_terms_are_asked_again_and_an_app_without_terms_asks_nothing(self):
        terms.record(TERMS, "setup")
        self.assertIsNone(terms.to_agree(self.app_folder()))
        newer = self.app_folder("next", TERMS.replace("version: 1", "version: 2"))
        self.assertIn("version: 2", terms.to_agree(newer))
        self.assertIsNone(terms.to_agree(self.app_folder("none", None)))


@unittest.skipIf(chat_app is None, "PySide6 is not installed")
class UpdateNow(Base):
    def window(self):
        window = mock.Mock(spec=["set_update_status", "set_update_buttons", "update_failed", "close"])
        return window

    def stage(self, answer, text=TERMS):
        staging = self.app_folder(text=text)
        window, shown = self.window(), []

        class Dialog:
            DialogCode = QDialog.DialogCode

            def __init__(self, text, note, parent=None):
                shown.append(text)

            def exec(self):
                return answer

        with mock.patch.object(chat_app.terms_dialog, "TermsDialog", Dialog), \
                mock.patch.object(updater, "launch_swap") as swap:
            chat_app.JazAIWindow.update_staged(window, staging)
        return window, staging, shown, swap

    def test_declining_leaves_the_install_as_it_was(self):
        window, staging, shown, swap = self.stage(QDialog.DialogCode.Rejected)
        self.assertEqual(shown, [TERMS])
        swap.assert_not_called()
        window.close.assert_not_called()
        self.assertFalse(staging.exists())
        self.assertFalse(terms.record_file().exists())
        window.set_update_buttons.assert_called_with(True)

    def test_agreeing_records_it_and_applies_the_update(self):
        window, staging, shown, swap = self.stage(QDialog.DialogCode.Accepted)
        swap.assert_called_once_with("apply")
        window.close.assert_called_once()
        self.assertTrue(terms.accepted(TERMS))

    def test_terms_already_accepted_are_not_shown(self):
        terms.record(TERMS, "setup")
        _window, _staging, shown, swap = self.stage(QDialog.DialogCode.Rejected)
        self.assertEqual(shown, [])
        swap.assert_called_once_with("apply")


@unittest.skipIf(chat_app is None, "PySide6 is not installed")
class FirstStartAfterAnOldUpdater(Base):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def start(self, answer, previous=True, installed=True):
        root = self.app_folder("app")
        buttons = []

        def exec_(dialog):
            buttons.append(dialog.back_button is not None)
            return answer

        with mock.patch.object(updater, "installed_layout", return_value=installed), \
                mock.patch.object(updater, "app_root", return_value=root), \
                mock.patch.object(updater, "previous_available", return_value=previous), \
                mock.patch.object(updater, "launch_swap") as swap, \
                mock.patch.object(terms_dialog.TermsDialog, "exec", exec_):
            opened = []
            result = chat_app.agree_to_terms(opened)
        self.assertEqual(opened, [])
        return result, buttons, swap

    def test_agree(self):
        result, buttons, swap = self.start(QDialog.DialogCode.Accepted)
        self.assertEqual((result, buttons), (True, [True]))
        swap.assert_not_called()
        self.assertTrue(terms.accepted(TERMS))

    def test_decline_changes_nothing_and_does_not_start(self):
        result, buttons, swap = self.start(QDialog.DialogCode.Rejected, previous=False)
        self.assertEqual((result, buttons), (False, [False]))
        swap.assert_not_called()
        self.assertFalse(terms.record_file().exists())

    def test_go_back(self):
        result, _buttons, swap = self.start(terms_dialog.ROLLBACK)
        self.assertFalse(result)
        swap.assert_called_once_with("rollback")
        self.assertFalse(terms.record_file().exists())

    def test_a_development_folder_is_not_asked(self):
        self.assertEqual(self.start(QDialog.DialogCode.Rejected, installed=False)[:2], (True, []))

    def test_main_starts_nothing_after_a_no(self):
        with mock.patch.object(chat_app, "agree_to_terms", return_value=False), \
                mock.patch.object(chat_app, "show_running_instance", return_value=False), \
                mock.patch.object(chat_app, "listen_for_second_start"), \
                mock.patch.object(chat_app, "leave_app_folder"), \
                mock.patch.object(chat_app.local_traffic, "keep_local"), \
                mock.patch.object(chat_app.ui_text, "install", return_value=None), \
                mock.patch.object(chat_app, "QApplication"), \
                mock.patch.object(chat_app, "JazAIWindow") as window:
            chat_app.main()
        window.assert_not_called()


class LockedCommandLog(Base):
    def lines(self):
        return [json.loads(line) for line in commands.log_file().read_text(encoding="utf-8").splitlines()]

    def test_locked_writes_no_words(self):
        for action in ("obsidian:write", "app:secret diary", "teardown:private.example"):
            commands.log_command(action, "make a note: my secret", "failed: secret path", words=False)
        self.assertNotIn("secret", commands.log_file().read_text(encoding="utf-8"))
        self.assertNotIn("private", commands.log_file().read_text(encoding="utf-8"))
        self.assertEqual([(l["action"], l["outcome"]) for l in self.lines()],
                         [("obsidian:write", "failed"), ("app", "failed"), ("teardown", "failed")])
        self.assertIn("time", self.lines()[0])

    def test_unlocked_keeps_them_and_the_home_list_copes_with_both(self):
        commands.log_command("home:action", "lock the door", "ran", words=True)
        commands.log_command("home:action", "open the garage", "ran", words=False)
        recent = home_actions.recent()
        self.assertIn("words not recorded", recent[0])
        self.assertIn("lock the door", recent[1])

    @unittest.skipIf(chat_app is None, "PySide6 is not installed")
    def test_the_window_logs_by_the_lock(self):
        window = mock.Mock()
        window.engine.observation_enabled = False
        with mock.patch.object(chat_app.obsidian, "load_settings", return_value={"vault": ""}):
            chat_app.JazAIWindow.handle_note(window, "make a note: the secret word", ("text", "the secret word"))
        self.assertNotIn("secret", commands.log_file().read_text(encoding="utf-8"))


class CalendarZones(unittest.TestCase):
    def setUp(self):
        if not hasattr(time, "tzset"):
            self.skipTest("needs time.tzset")
        patch = mock.patch.dict(os.environ, {"TZ": "America/Phoenix"})      # no summer time
        patch.start()
        self.addCleanup(time.tzset)
        self.addCleanup(patch.stop)
        time.tzset()

    def events(self, extra):
        return agenda.parse_ics("BEGIN:VEVENT\nSUMMARY:x\n%s\nEND:VEVENT\n" % extra)

    def test_a_windows_zone_name(self):
        for zone in ('"Eastern Standard Time"', "Eastern Standard Time", "America/New_York"):
            start = self.events("DTSTART;TZID=%s:20260715T090000" % zone)[0].start
            self.assertEqual(start, datetime(2026, 7, 15, 6, 0), zone)

    def test_a_series_keeps_its_own_clock_across_summer_time(self):
        events = self.events("DTSTART;TZID=Eastern Standard Time:20260105T090000\nRRULE:FREQ=WEEKLY;COUNT=40\n"
                             "EXDATE;TZID=Eastern Standard Time:20260713T090000")
        july = agenda.events_between(events, datetime(2026, 7, 1), datetime(2026, 7, 21))
        self.assertEqual([s for s, _e, _x in july], [datetime(2026, 7, 6, 6, 0), datetime(2026, 7, 20, 6, 0)])
        january = agenda.events_between(events, datetime(2026, 1, 12), datetime(2026, 1, 13))
        self.assertEqual(january[0][0], datetime(2026, 1, 12, 7, 0))

    def test_until_and_a_utc_series(self):
        events = self.events("DTSTART:20260301T170000Z\nRRULE:FREQ=DAILY;UNTIL=20260303T170000Z")
        found = agenda.events_between(events, datetime(2026, 3, 1), datetime(2026, 3, 10))
        self.assertEqual([s.day for s, _e, _x in found], [1, 2, 3])


@unittest.skipIf(chat_app is None, "PySide6 is not installed")
class CompanionOrigin(unittest.TestCase):
    def test_the_website_box_says_when_a_device_asked(self):
        with mock.patch.object(web_research_panel.QMessageBox, "question", return_value=QMessageBox.No) as box:
            web_research_panel.ask_site_approval(None, "example.com", "example.com/a", device=True)
            self.assertIn("companion device", box.call_args[0][2])
            web_research_panel.ask_site_approval(None, "example.com")
            self.assertNotIn("companion device", box.call_args[0][2])

    def test_the_teardown_and_command_boxes_too(self):
        window = mock.Mock(companion_asking=object(), teardown_busy=False)
        with mock.patch.object(chat_app.QMessageBox, "question", return_value=QMessageBox.No) as box, \
                mock.patch.object(chat_app.commands, "load_approved", return_value=set()), \
                mock.patch.object(chat_app.commands, "log_command"):
            chat_app.JazAIWindow.handle_teardown(window, "how is example.com built", "https://example.com/")
            self.assertIn("companion device", box.call_args[0][2])
        self.assertEqual(chat_app.from_device(mock.Mock(companion_asking=None)), "")


if __name__ == "__main__":
    unittest.main()
