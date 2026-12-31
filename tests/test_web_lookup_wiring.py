"""Checks that the chat window hands lookups to web_lookup correctly (without building the real window)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
try:
    from PySide6.QtWidgets import QApplication
    from app.ui import chat_app
except Exception:
    chat_app = None
from app.core import guide_lookup, help_tools, skills, subtasks, web_lookup, web_research, zim_library  # noqa: E402

SOURCE = (ROOT / "src" / "app" / "ui" / "chat_app.py").read_text(encoding="utf-8-sig")


class Source(unittest.TestCase):
    def test_hooks_are_in_place_in_the_right_order(self):
        self.assertIn("from app.core import guide_lookup, help_tools, skills, subtasks, web_lookup, web_research, zim_library", SOURCE)
        self.assertIn("window.add_web_controls", (ROOT / "src/app/ui/settings_page.py").read_text(encoding="utf-8"))
        order = [SOURCE.index(text) for text in ("reminders.parse(message", "agenda.parse(message", "teardown.parse(message",
                                                  "web_lookup.parse(message", "commands.parse(message")]
        self.assertEqual(order, sorted(order))      # reminders, calendar and teardown win over lookups; lookups win over commands

    def test_the_fetcher_never_asks_from_a_worker_thread(self):
        self.assertIn("web_research.Fetcher(observation_lock=lambda: not self.engine.observation_enabled)", SOURCE)
        self.assertNotIn("approve=", SOURCE.split("def web_fetcher")[1].split("def add_web_controls")[0])


class FakeEngine:
    observation_enabled = True


class FakeHud:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, enabled=True, approved=(), answer=True, observation=True):
        W = chat_app.JazAIWindow
        outer = self

        class Fake:
            web_fetcher = W.web_fetcher
            handle_web_lookup = W.handle_web_lookup
            web_lookup_done = W.web_lookup_done
            web_lookup_failed = W.web_lookup_failed
            save_last_web_page = W.save_last_web_page

            def __init__(self):
                self.engine = FakeEngine()
                self.engine.observation_enabled = observation
                self.said, self.spoken, self.tasks, self.hud_states = [], [], [], []
                self.hud = FakeHud()
                self.last_command_reply = ""
                self._web_fetcher = web_research.Fetcher(
                    settings={"enabled": enabled, "approved_hosts": list(approved), "max_per_hour": 20}, save=lambda s: None)

            def say(self, who, color, text):
                self.said.append((who, text))

            def speak_reply(self, text):
                self.spoken.append(text)

            def set_hud(self, state):
                self.hud_states.append(state)

            def run_voice_task(self, function, done, fail):
                self.tasks.append((function, done, fail))

        outer.asked = []
        for target, value in (
                (chat_app.web_research_panel, ("ask_site_approval", lambda parent, host, url="", **k: outer.asked.append(host) or answer)),
                (chat_app.commands, ("log", lambda entry: None)),
                (chat_app.web_research, ("save_settings", lambda settings, path=None: None))):
            patcher = mock.patch.object(target, value[0], value[1])
            patcher.start()
            self.addCleanup(patcher.stop)
        return Fake()

    def test_off_means_off(self):
        w = self.make(enabled=False)
        self.assertTrue(w.handle_web_lookup("look up tea on wikipedia", web_lookup.parse("look up tea on wikipedia")))
        self.assertEqual(w.tasks, [])
        self.assertIn("turn them on in Settings", w.said[-1][1])

    def test_stopped_means_stopped(self):
        w = self.make()
        w._web_fetcher.stop()
        w.handle_web_lookup("x", web_lookup.parse("look up tea on wikipedia"))
        self.assertEqual(w.tasks, [])
        self.assertIn("stopped", w.said[-1][1])

    def test_wikipedia_starts_without_asking(self):
        w = self.make()
        w.handle_web_lookup("look up tea on wikipedia", web_lookup.parse("look up tea on wikipedia"))
        self.assertEqual(self.asked, [])
        self.assertEqual(len(w.tasks), 1)
        self.assertEqual(w.hud_states, ["thinking"])
        self.assertTrue(w.web_busy)

    def test_a_new_site_asks_then_remembers(self):
        w = self.make(answer=True)
        req = web_lookup.parse("read example.com/a")
        w.handle_web_lookup("read example.com/a", req)
        self.assertEqual(self.asked, ["example.com"])
        self.assertIn("example.com", w._web_fetcher.settings["approved_hosts"])
        self.assertEqual(len(w.tasks), 1)
        w.web_busy = False
        w.handle_web_lookup("read example.com/b", web_lookup.parse("read example.com/b"))
        self.assertEqual(self.asked, ["example.com"])      # not asked again

    def test_no_to_a_site_stops_everything(self):
        w = self.make(answer=False)
        w.handle_web_lookup("read example.com/a", web_lookup.parse("read example.com/a"))
        self.assertEqual(w.tasks, [])
        self.assertNotIn("example.com", w._web_fetcher.settings["approved_hosts"])
        self.assertIn("will not open", w.said[-1][1])

    def test_a_private_address_is_never_offered_for_approval(self):
        w = self.make()
        w.handle_web_lookup("read 127.0.0.1/admin", web_lookup.parse("read 127.0.0.1/admin"))
        self.assertEqual(self.asked, [])
        self.assertEqual(len(w.tasks), 1)                   # the fetcher itself refuses it, with its own message

    def test_busy(self):
        w = self.make()
        w.web_busy = True
        w.handle_web_lookup("x", web_lookup.parse("look up tea on wikipedia"))
        self.assertEqual(w.tasks, [])
        self.assertIn("still looking", w.said[-1][1])

    def test_the_worker_runs_run_safe_and_done_shows_the_text(self):
        w = self.make()
        w.handle_web_lookup("x", web_lookup.parse("look up tea on wikipedia"))
        function, done, fail = w.tasks[0]
        self.assertEqual((done.__func__, fail.__func__), (chat_app.JazAIWindow.web_lookup_done, chat_app.JazAIWindow.web_lookup_failed))
        page = web_research.PageText("https://en.wikipedia.org/wiki/Tea", "Tea", "Tea is a drink.", "2026-12-25", source="wikipedia")
        w.web_lookup_done(web_lookup.Outcome("Tea:\nTea is a drink.\nSource: x", page))
        self.assertFalse(w.web_busy)
        self.assertIs(w.last_web_page, page)
        self.assertEqual(w.said[-1], ("JazAI", "Tea:\nTea is a drink.\nSource: x"))
        self.assertEqual(w.hud_states[-1], "ready")

    def test_failure_text_is_generic(self):
        w = self.make()
        w.web_busy = True
        w.web_lookup_failed("Traceback C:\\Users\\Vee\\secret")
        self.assertFalse(w.web_busy)
        self.assertNotIn("secret", w.said[-1][1])

    def test_save_that(self):
        saved = []

        class Library:
            def add_source(self, kind, title, uri, license, attribution):
                saved.append(("source", kind, uri))
                return 7

            def add_document(self, source_id, external_id, title, content):
                saved.append(("doc", source_id, title))
                return 1

        page = web_research.PageText("https://en.wikipedia.org/wiki/Tea", "Tea", "Tea is a drink.", "2026-12-25", source="wikipedia")
        w = self.make(observation=True)
        self.assertIn("not read a page", w.save_last_web_page())
        w.last_web_page = page
        w.knowledge_library = Library()
        w.refresh_knowledge_status = lambda: None
        self.assertIn("Saved \"Tea\"", w.save_last_web_page())
        self.assertEqual(saved, [("source", "wikipedia", "https://en.wikipedia.org/wiki/Tea"), ("doc", 7, "Tea")])

    def test_save_does_nothing_under_observation_lock(self):
        w = self.make(observation=False)
        w.last_web_page = web_research.PageText("u", "t", "text", "2026-12-25")
        w.knowledge_library = object()
        self.assertIn("Observation Lock is on", w.save_last_web_page())


if __name__ == "__main__":
    unittest.main()
