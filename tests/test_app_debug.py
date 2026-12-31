"""One test per bug found while debugging the app: each failed before its fix."""
import datetime as dt
import gzip
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from app.core import agenda, commands, home_actions, obsidian, reminders, teardown, web_lookup, web_research  # noqa: E402
from app.core.knowledge_library import KnowledgeLibrary, clean  # noqa: E402

try:
    from app.core import engine
except Exception:
    engine = None
try:
    from app.ui import chat_app
except Exception:
    chat_app = None


class Timers(unittest.TestCase):
    def seconds(self, text):
        action = commands.parse(text, {})
        return (action.kind, action.seconds)

    def test_halves_and_two_word_numbers(self):
        for text, seconds in (("set a timer for half an hour", 1800), ("set a timer for half a minute", 30),
                              ("set a timer for 2 and a half minutes", 150), ("set a timer for two and a half hours", 9000),
                              ("set a timer for an hour and a half", 5400), ("set a 1 minute and a half timer", 90),
                              ("set a timer for twenty five minutes", 1500)):
            self.assertEqual(self.seconds(text), ("timer", seconds), text)

    def test_cancelling_or_asking_never_starts_one(self):
        for text in ("cancel the 5 minute timer", "stop the 10 minute timer", "don't set a 5 minute timer",
                     "how long is left on the 5 minute timer"):
            self.assertEqual(self.seconds(text), ("unknown", 0), text)


class Reminders(unittest.TestCase):
    def parse(self, text):
        return reminders.parse(text, dt.datetime(2026, 1, 1, 10))

    def test_a_time_or_amount_is_not_a_reminder_number(self):
        for text in ("cancel my 5 pm reminder", "delete the 3 o'clock reminder", "cancel the reminder to buy 2 eggs"):
            self.assertEqual(self.parse(text).number, 0, text)
        self.assertEqual(self.parse("cancel the reminder to buy 2 eggs").match, "buy 2 eggs")

    def test_numbers_still_work(self):
        for text in ("cancel reminder 2", "cancel reminder number 2", "delete reminder #2", "cancel number 2 reminder",
                     "remove 2 from my reminders", "cancel reminder 2 please"):
            self.assertEqual(self.parse(text).number, 2, text)


class Home(unittest.TestCase):
    def test_plural_names_are_asked_about_every_time(self):
        for name in ("Space Heaters", "Ovens", "Irons", "Side Gates"):
            self.assertTrue(home_actions.sensitive("switch.relay1", name), name)
        self.assertFalse(home_actions.sensitive("switch.relay1", "Desk Lamps"))


class Text(unittest.TestCase):
    def test_a_page_without_a_closing_head_is_readable(self):
        self.assertEqual(web_research.html_to_text("<html><head><title>T</title><body><p>Hello</p>"), ("T", "Hello"))

    def test_small_fonts_are_shown_and_invisible_ones_are_not(self):
        for size in ("0.9em", "0.875rem", ".8em", "12px"):
            self.assertEqual(web_research.html_to_text('<p style="font-size: %s">seen</p>' % size)[1], "seen", size)
        for size in ("0", "0px", "0.0", ".0em", "0.01px", "0.001em", "00"):
            self.assertEqual(web_research.html_to_text('<p style="font-size:%s">hidden</p>' % size)[1], "", size)

    def test_less_than_and_greater_than_are_kept(self):
        self.assertEqual(clean("if x < 5 then stop, but y > 2 is fine"), "if x < 5 then stop, but y > 2 is fine")
        self.assertEqual(clean("<b>bold</b><!-- c --><br/> text"), "bold text")


def public(host, port, *_):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 0))]


class PinnedDownloads(unittest.TestCase):
    """The website reader behind "how is x built" and the online calendar: no second name lookup."""

    def serve(self, body, extra=b""):
        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        self.addCleanup(ours.close)
        theirs.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n" + extra +
                       b"Content-Length: %d\r\n\r\n" % len(body) + body)
        went_to = []

        def connect(family, ip, port, timeout):
            went_to.append((ip, port))
            return ours

        import requests
        for patcher in (mock.patch.object(web_research, "default_connect", connect),
                        mock.patch.object(requests.utils, "get_environ_proxies", lambda *a, **k: {}),
                        mock.patch.object(requests, "get", side_effect=AssertionError("a second name lookup"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        return went_to, theirs

    def test_the_connection_goes_to_the_checked_address(self):
        went_to, server = self.serve(gzip.compress(b"<title>Hi</title>"), b"Content-Encoding: gzip\r\n")
        page = teardown.fetch("http://example.com/a?b=1", resolver=public)
        self.assertEqual((page.html, went_to), ("<title>Hi</title>", [("93.184.216.34", 80)]))
        self.assertIn(b"GET /a?b=1 HTTP/1.1\r\nHost: example.com\r\n", server.recv(2000))

    def test_the_calendar_too(self):
        went_to, _ = self.serve(b"BEGIN:VCALENDAR")
        with mock.patch.object(web_research, "default_tls_context") as tls:
            tls.return_value.wrap_socket = lambda sock, server_hostname: sock
            self.assertEqual(agenda.download("https://example.com/c.ics", resolver=public), b"BEGIN:VCALENDAR")
        self.assertEqual(went_to, [("93.184.216.34", 443)])

    def test_an_answer_that_changes_to_your_own_computer_is_refused(self):
        went_to, _ = self.serve(b"secret")
        answers = iter(["93.184.216.34", "127.0.0.1"])

        def changing(host, port, *_):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), 0))]

        with self.assertRaises(teardown.TeardownError):
            teardown.fetch("http://example.com/", resolver=changing)
        self.assertEqual(went_to, [])

    def test_a_backslash_in_the_website_name_is_refused(self):
        with self.assertRaises(teardown.TeardownError):
            teardown.check_url("http://127.0.0.1\\.example.com/", public)


class Vault(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.vault = self.root / "vault"
        (self.vault / "Private").mkdir(parents=True)
        (self.vault / "a.md").write_text("apples", encoding="utf-8")
        (self.vault / "Private" / "b.md").write_text("bananas", encoding="utf-8")
        patcher = mock.patch.object(obsidian, "config_file", lambda: self.root / "obsidian.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.library = KnowledgeLibrary(self.root / "k.sqlite3")
        obsidian.save_settings({"vault": str(self.vault), "exclude": []})

    def sync_while(self, change):
        real = obsidian.import_vault

        def slow(*args):
            result = real(*args)
            change()
            return result

        with mock.patch.object(obsidian, "import_vault", slow):
            return obsidian.sync(self.library)

    def test_skipping_a_folder_during_a_sync_is_kept(self):
        def skip():
            obsidian.save_settings(dict(obsidian.load_settings(), exclude=["Private"]))

        self.sync_while(skip)
        self.assertEqual(obsidian.load_settings()["exclude"], ["Private"])
        self.assertTrue(obsidian.sync_due())
        obsidian.sync(self.library)
        self.assertEqual(self.library.search("bananas"), [])

    def test_removing_the_vault_during_a_sync_is_kept(self):
        def remove():
            obsidian.forget_vault(self.library)
            obsidian.save_settings({"vault": "", "exclude": []})

        self.sync_while(remove)
        self.assertEqual(obsidian.load_settings()["vault"], "")
        self.assertEqual(self.library.search("apples"), [])

    def test_a_note_that_is_busy_stays_in_the_library(self):
        obsidian.sync(self.library)
        (self.vault / "a.md").write_text("apples and pears", encoding="utf-8")
        real = Path.read_text

        def busy(path, *args, **kwargs):
            if path.name == "a.md":
                raise PermissionError("busy")
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", busy):
            obsidian.sync(self.library)
        self.assertEqual(len(self.library.search("apples")), 1)


@unittest.skipIf(engine is None, "the engine's packages are not available")
class Lock(unittest.TestCase):
    def test_a_message_sent_while_locked_is_not_saved_when_unlocked_before_the_answer(self):
        brain = engine.JazAIEngine.__new__(engine.JazAIEngine)
        brain.__dict__.update(model="m", ollama_url="u", system_prompt="", conversation=[], observation_enabled=False,
                              persona_settings={"name": "JazAI", "address_as": "", "style": "plain"},
                              reply_will_be_spoken=False, knowledge=mock.Mock(context_for=lambda _m: ""))
        brain.recall = lambda _m: ""
        saved = []
        brain.remember = lambda message: saved.append(message) or True

        def answer_after_unlock(*_args, **_kwargs):
            brain.observation_enabled = True
            return mock.Mock(json=lambda: {"message": {"content": "ok"}})

        with mock.patch.object(engine.requests, "post", answer_after_unlock):
            brain.respond("private")
        self.assertEqual(saved, [])


class Redirects(unittest.TestCase):
    def test_a_redirect_to_another_website_is_reported_for_asking(self):
        fetcher = web_research.Fetcher(settings={"enabled": True, "approved_hosts": ["example.com"], "max_per_hour": 20},
                                       save=lambda s: None, resolver=public, min_gap=0)
        fetcher._one = lambda *a: (301, {"location": "https://www.example.com/"}, b"", False)
        outcome = web_lookup.run_safe(web_lookup.Request("read", "https://example.com/"), fetcher)
        self.assertEqual(outcome.needs_host, "www.example.com")


@unittest.skipIf(chat_app is None, "PySide6 or the app is not available")
class Window(unittest.TestCase):
    def fake(self, outcomes, answer=True):
        W = chat_app.JazAIWindow

        class Fake:
            handle_web_lookup = W.handle_web_lookup
            web_lookup_done = W.web_lookup_done
            web_lookup_failed = W.web_lookup_failed
            handle_teardown = W.handle_teardown
            teardown_done = W.teardown_done
            teardown_failed = W.teardown_failed
            answer_teardown_device = W.answer_teardown_device
            companion_asking = None
            silent_next_reply = False
            last_command_reply = ""

            def __init__(self):
                self.said, self.spoken, self.device, self.asked, self.tasks = [], [], [], [], []
                self.hud = mock.Mock()
                self._web_fetcher = web_research.Fetcher(
                    settings={"enabled": True, "approved_hosts": ["example.com"], "max_per_hour": 20}, save=lambda s: None)

            def web_fetcher(self):
                return self._web_fetcher

            def say(self, who, color, text):
                self.said.append(text)

            def speak_reply(self, text):
                if self.silent_next_reply:
                    self.silent_next_reply = False
                    return
                self.spoken.append(text)

            speak_alert = speak_reply

            def set_hud(self, state):
                pass

            def save_approvals(self, approved):
                pass

            def companion_answer(self, future, text):
                self.device.append((future, text))

            def run_voice_task(self, function, done, fail):
                self.tasks.append((function, done))

            def finish(self):
                while self.tasks:
                    function, done = self.tasks.pop(0)
                    done(function(None))

        window = Fake()
        queue = iter(outcomes)
        for target, name, value in (
                (chat_app.web_research_panel, "ask_site_approval", lambda p, host, url="", **k: window.asked.append(host) or answer),
                (chat_app.web_lookup, "run_safe", lambda request, fetcher: next(queue)),
                (chat_app.commands, "log", lambda entry: None),
                (chat_app.commands, "load_approved", lambda: {"teardown:example.com"}),
                (chat_app.teardown, "teardown", lambda url: "Teardown of example.com"),
                (chat_app.web_research, "save_settings", lambda settings, path=None: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return window

    def test_a_redirect_asks_and_reads_again(self):
        w = self.fake([web_lookup.Outcome("not allowed", needs_host="www.example.com"), web_lookup.Outcome("the page")])
        w.handle_web_lookup("read example.com", web_lookup.parse("read example.com"))
        w.finish()
        self.assertEqual((w.asked, w.said[-1]), (["www.example.com"], "the page"))

    def test_no_to_the_redirect_stops(self):
        w = self.fake([web_lookup.Outcome("not allowed", needs_host="www.example.com")], answer=False)
        w.handle_web_lookup("read example.com", web_lookup.parse("read example.com"))
        w.finish()
        self.assertEqual(w.said[-1], "not allowed")

    def test_a_device_gets_the_result_of_a_lookup_and_the_pc_stays_quiet(self):
        w = self.fake([web_lookup.Outcome("Tea is a drink.")])
        w.companion_asking, w.silent_next_reply = "device", True
        w.handle_web_lookup("look up tea on wikipedia", web_lookup.parse("look up tea on wikipedia"))
        w.finish()
        self.assertEqual((w.device, w.spoken), ([("device", "Tea is a drink.")], []))
        self.assertIsNone(w.companion_asking)

    def test_a_device_gets_the_result_of_a_teardown(self):
        w = self.fake([])
        w.companion_asking, w.silent_next_reply = "device", True
        w.handle_teardown("how is example.com built", "https://example.com")
        w.finish()
        self.assertEqual((w.device, w.spoken), ([("device", "Teardown of example.com")], []))


if __name__ == "__main__":
    unittest.main()
