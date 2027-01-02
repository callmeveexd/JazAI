import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import examples
from test_short_prompt import system_message

BEFORE = [{"role": "user", "content": "how do i fix it"}, {"role": "assistant", "content": "Restart it."}]
MATCHES = {
    "rambling": "ok so this is a bit long but my week has been a mess and i only just got home, the thing is my "
                "router has been blinking since the storm and i have work tomorrow morning and my flatmate is no "
                "help at all, how do i get it back online?",
    "broken": "my bluetooth speaker stopped working this morning",
    "comparison": "what is the difference between a virus and a worm?",
    "several": "Where is it kept, who can open it, and how do I delete it? "
               "What is the cost? When does it run? Why is it slow?",
    "missing": "can you recommend a phone for my dad",
    "typos": "hey pls tell me wat u think about my essay plan",
}


class ExamplesTest(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict("os.environ", {"LOCALAPPDATA": str(self.folder)})
        patch.start()
        self.addCleanup(patch.stop)

    def test_ordinary_messages_get_nothing(self):
        for message in ("hi", "what is 2 plus 2", "tell me a joke", "send an email to Bob", "tea or coffee?",
                        "it doesn't work", "what is the capital of Peru and how many people live there?",
                        "write a short poem about the sea in autumn", "```\n" + MATCHES["broken"] + "\n```",
                        MATCHES["broken"] + " x" * 1000):
            self.assertEqual(examples.hint(message), "", message[:60])

    def test_each_shape_gets_one_short_example(self):
        for shape, message in MATCHES.items():
            self.assertEqual(examples.shape_of(message), shape, message)
            found = examples.hint(message)
            self.assertEqual(found.count("Asked:"), 1)
            self.assertLessEqual(len(found), examples.MAX_HINT)

    def test_follow_up_needs_an_earlier_reply(self):
        message = "i tried that and nothing changed at all"
        self.assertEqual(examples.shape_of(message, BEFORE), "followup")
        self.assertEqual(examples.hint(message), "")

    def test_every_built_in_example_fits_whole(self):
        rows = json.loads(examples.BUILT_IN.read_text(encoding="utf-8"))
        self.assertEqual({row["shape"] for row in rows}, set(MATCHES) | {"followup"})
        for row in rows:
            whole = examples._START + row["message"] + examples._MIDDLE + row["reply"]
            self.assertLessEqual(len(whole), examples.MAX_HINT, row["message"])

    def test_import_text_and_strong_match_only(self):
        source = self.folder / "mine.txt"
        source.write_text("Q: how do I prune my tomato plants in summer\nA: Short steps,\nthen one tip.\n"
                          "Q: no answer here\n", encoding="utf-8")
        self.assertEqual(examples.import_file(source), 1)
        self.assertEqual(examples.imported_count(), 1)
        found = examples.hint("when should i prune tomato plants in summer")
        self.assertIn("Short steps, then one tip.", found)
        self.assertNotIn("tomato", examples.hint("how do i water my lemon tree in summer"))
        examples.remove_imported()
        self.assertEqual(examples.hint("when should i prune tomato plants in summer"), "")

    def test_long_imported_pair_is_cut(self):
        source = self.folder / "mine.json"
        message = "prune tomato plants summer " + "again " * 100
        source.write_text(json.dumps([{"message": message, "reply": 'say "x"\n' * 100}]), encoding="utf-8")
        examples.import_file(source)
        found = examples.hint("please help me prune tomato plants this summer")
        self.assertTrue(found)
        self.assertLessEqual(len(found), examples.MAX_HINT)

    def test_bad_files_are_refused(self):
        for content in (b"", b"just words", b"[broken", b"\xff\xfe\x00", b"x" * (examples.MAX_FILE + 1)):
            source = self.folder / "bad"
            source.write_bytes(content)
            with self.assertRaises(ValueError):
                examples.import_file(source)
        self.assertEqual(examples.imported_count(), 0)

    def test_in_the_prompt_unless_spoken(self):
        self.assertIn("Style example only", system_message(MATCHES["broken"]))
        self.assertNotIn("Style example only", system_message(MATCHES["broken"], spoken=True))
        self.assertNotIn("Style example only", system_message("tell me a joke"))


if __name__ == "__main__":
    unittest.main()
