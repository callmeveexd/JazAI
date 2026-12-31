import json, os, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import commands as c


class Fake:
    def __init__(self): self.calls = []
    def start_app(self, p): self.calls.append(("app", p))
    def open_folder(self, p): self.calls.append(("folder", p))
    def open_url(self, u): self.calls.append(("url", u))
    def press(self, k, n): self.calls.append(("key", k, n))


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); os.environ["LOCALAPPDATA"] = self.tmp.name
        self.targets = c.load_targets()

    def tearDown(self): self.tmp.cleanup()

    def test_chat_is_not_a_command(self):
        for s in ["How do I open a jar of pickles and why is it stuck", "tell me a joke", "what is the capital of France",
                  "explain how the timer interrupt works in an operating system kernel when it fires"]:
            a = c.parse(s, self.targets)
            self.assertTrue(a is None, s)

    def test_time_date(self):
        self.assertEqual(c.parse("What time is it?").kind, "time")
        self.assertEqual(c.parse("what's the date today").kind, "date")
        self.assertEqual(c.execute(c.parse("what time is it"), now=datetime(2026, 12, 21, 15, 5)), "It is 3:05 PM.")

    def test_timer(self):
        self.assertEqual(c.parse("set a timer for 5 minutes").seconds, 300)
        self.assertEqual(c.parse("timer 1 hour 30 minutes").seconds, 5400)
        self.assertEqual(c.parse("set a timer for ten seconds").seconds, 10)
        self.assertEqual(c.parse("set a timer for 99 hours").kind, "unknown")
        self.assertEqual(c.parse("set a timer").kind, "unknown")
        self.assertIn("5 minutes", c.execute(c.parse("timer 5 minutes")))

    def test_open_known_and_unknown(self):
        a = c.parse("Open Notepad.", self.targets)
        self.assertEqual((a.kind, a.key, a.needs_confirm), ("app", "app:notepad", True))
        self.assertEqual(c.parse("open the downloads folder", self.targets).kind, "folder")
        u = c.parse("open evil", self.targets)
        self.assertEqual(u.kind, "unknown"); self.assertFalse(u.needs_confirm)

    def test_volume_media(self):
        self.assertEqual(c.parse("volume up").value, "volume_up")
        self.assertEqual(c.parse("turn it down").value, "volume_down")
        self.assertEqual(c.parse("mute").value, "volume_mute")
        self.assertEqual(c.parse("pause").value, "play_pause")
        self.assertEqual(c.parse("next song").value, "next")

    def test_execute_runs_only_through_runner(self):
        f = Fake()
        c.execute(c.parse("volume up"), f); c.execute(c.parse("pause"), f)
        self.assertEqual(f.calls, [("key", "volume_up", 5), ("key", "play_pause", 1)])
        c.execute(c.parse("open notepad", self.targets), f)
        self.assertEqual(f.calls[-1], ("app", c.DEFAULT_TARGETS["apps"]["notepad"]))

    def test_user_targets_validated(self):
        c.targets_file().parent.mkdir(parents=True)
        c.targets_file().write_text(json.dumps({"apps": {"Code": "C:\\x\\code.exe", "bad": 5},
            "sites": {"YouTube": "https://youtube.com", "evil": "file:///c:/windows", "js": "javascript:alert(1)"}}))
        t = c.load_targets()
        self.assertIn("code", t["apps"]); self.assertNotIn("bad", t["apps"])
        self.assertEqual(list(t["sites"]), ["youtube"])
        self.assertEqual(c.parse("go to youtube", t).value, "https://youtube.com")

    def test_broken_file_falls_back(self):
        c.targets_file().parent.mkdir(parents=True); c.targets_file().write_text("{nope")
        self.assertIn("notepad", c.load_targets()["apps"])

    def test_approvals_and_log(self):
        self.assertEqual(c.load_approved(), set())
        c.save_approved({"app:notepad"}); self.assertEqual(c.load_approved(), {"app:notepad"})
        c.log({"action": "app:notepad", "outcome": "ran"})
        self.assertIn("app:notepad", c.log_file().read_text())

    def test_ensure_file(self):
        p = c.ensure_targets_file(); self.assertIn("notepad", p.read_text())


if __name__ == "__main__":
    unittest.main()
