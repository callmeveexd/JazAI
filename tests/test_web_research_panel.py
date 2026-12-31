import copy
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from PySide6.QtWidgets import QApplication
    from app.ui import web_research_panel as panel
except Exception:
    panel = None
from app.core import web_research as wr  # noqa: E402


class StubFetcher:
    def __init__(self, enabled=False, locked=True):
        self.settings = {"enabled": enabled, "approved_hosts": ["a.test", "b.test"], "max_per_hour": 20}
        self._stopped, self.locked, self.entries = False, locked, []

    enabled = property(lambda self: self.settings["enabled"] is True)
    stopped = property(lambda self: self._stopped)

    def stop(self):
        self._stopped = True

    def resume(self):
        self._stopped = False

    def recent_log(self, n=50):
        return self.entries[-n:]

    def observation_lock(self):
        return self.locked


@unittest.skipIf(panel is None, "PySide6 not available")
class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, answer=True, **kw):
        self.fetcher = StubFetcher(**kw)
        self.saved = []
        self.asked = []
        return panel.WebResearchPanel(self.fetcher, save=lambda s: self.saved.append(copy.deepcopy(s)),
                                      confirm=lambda text: self.asked.append(text) or answer)

    def test_starts_off(self):
        p = self.make()
        self.assertFalse(p.switch.isChecked())
        self.assertIn("Off", p.status.text())

    def test_turning_on_asks_first_and_saves(self):
        p = self.make()
        p.switch.click()
        self.assertEqual(len(self.asked), 1)
        self.assertIn("only when you ask", self.asked[0])
        self.assertTrue(self.fetcher.settings["enabled"])
        self.assertTrue(self.saved[-1]["enabled"])
        self.assertIn("On.", p.status.text())

    def test_saying_no_leaves_it_off(self):
        p = self.make(answer=False)
        p.switch.click()
        self.assertFalse(p.switch.isChecked())
        self.assertFalse(self.fetcher.settings["enabled"])
        self.assertEqual(self.saved, [])

    def test_turning_off_needs_no_question(self):
        p = self.make(enabled=True)
        self.assertTrue(p.switch.isChecked())
        p.switch.click()
        self.assertEqual(self.asked, [])
        self.assertFalse(self.fetcher.settings["enabled"])
        self.assertFalse(self.saved[-1]["enabled"])

    def test_stop_and_allow_again(self):
        p = self.make(enabled=True)
        p.stop_button.click()
        self.assertTrue(self.fetcher.stopped)
        self.assertIn("Stopped", p.status.text())
        self.assertIn("again", p.stop_button.text())
        p.stop_button.click()
        self.assertFalse(self.fetcher.stopped)
        self.assertIn("On.", p.status.text())

    def test_limit_is_saved(self):
        p = self.make()
        p.limit.setValue(5)
        self.assertEqual(self.saved[-1]["max_per_hour"], 5)

    def test_sites_can_be_forgotten(self):
        p = self.make()
        self.assertEqual([p.sites.item(i).text() for i in range(p.sites.count())], ["a.test", "b.test"])
        p.sites.setCurrentRow(0)
        p.forget_selected_button.click()
        self.assertEqual(self.fetcher.settings["approved_hosts"], ["b.test"])
        p.forget_selected_button.click()                         # nothing selected after refresh: harmless
        p.forget_all_button.click()
        self.assertEqual(self.fetcher.settings["approved_hosts"], [])
        self.assertEqual(p.sites.count(), 0)
        self.assertEqual(self.saved[-1]["approved_hosts"], [])

    def test_log_is_shown_newest_first(self):
        p = self.make()
        self.fetcher.entries = [
            {"time": "2026-12-25 10:00:01", "url": "https://en.wikipedia.org/wiki/Water", "outcome": "ok", "bytes": 2048, "ms": 120},
            {"time": "2026-12-25 10:00:09", "url": "http://127.0.0.1/", "outcome": "refused: not public"}]
        p.refresh()
        lines = p.log_view.toPlainText().splitlines()
        self.assertTrue(lines[0].startswith("10:00:09  refused"))
        self.assertIn("(2.0 KB, 120 ms)", lines[1])

    def test_log_note_follows_observation_lock(self):
        locked = self.make(locked=True)
        self.assertIn("only until JazAI closes", locked.log_note.text())
        open_ = self.make(locked=False)
        self.assertIn("web-fetch.jsonl", open_.log_note.text())

    def test_real_fetcher_works_with_the_panel(self):
        fetcher = wr.Fetcher(settings=wr.default_settings(), save=lambda s: None)
        p = panel.WebResearchPanel(fetcher, save=lambda s: None, confirm=lambda t: True)
        p.switch.click()
        self.assertTrue(fetcher.enabled)
        p.stop_button.click()
        self.assertTrue(fetcher.stopped)


class Formatting(unittest.TestCase):
    @unittest.skipIf(panel is None, "PySide6 not available")
    def test_sizes_and_entries(self):
        self.assertEqual(panel._size(10), "10 B")
        self.assertEqual(panel._size(1536), "1.5 KB")
        self.assertEqual(panel._size(3 * 1048576), "3.0 MB")
        self.assertEqual(panel._size("x"), "?")
        self.assertIn("(started by JazAI)", panel.format_entry({"time": "2026-12-25 10:00:01", "url": "u", "outcome": "refused", "trigger": "auto"}))
        self.assertTrue(panel.format_entry({}).startswith("--:--:--"))


if __name__ == "__main__":
    unittest.main()
