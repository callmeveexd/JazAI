import os, tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from app.core import obsidian, obsidian_write as w

NOW = datetime(2026, 12, 29, 9, 30)


class WriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.vault = Path(self.tmp.name) / "vault"
        self.vault.mkdir()
        obsidian.save_settings({"vault": str(self.vault)})

    def test_understands_only_clear_requests(self):
        self.assertEqual(w.parse("make a note: Order flux, 2 packs"), ("text", "Order flux, 2 packs"))
        self.assertEqual(w.parse("Hey JazAI, take a note that the board is a 1.75C."), ("text", "the board is a 1.75C."))
        self.assertEqual(w.parse("note down call Sam\nabout the case"), ("text", "call Sam\nabout the case"))
        self.assertEqual(w.parse("save that to obsidian"), ("last", ""))
        self.assertEqual(w.parse("Friday, save that as a note.", "Friday"), ("last", ""))
        for chat in ("write a note to my landlord about the heating", "what is a note", "make a note",
                     "save that to my library", "can you explain how to take a note in class?", "notes on Rust"):
            self.assertIsNone(w.parse(chat), chat)

    def test_new_note_with_header_and_never_over_an_old_one(self):
        first = w.save_note("Order flux, 2 packs", NOW)
        self.assertEqual(first.parent, self.vault.resolve() / "JazAI")
        self.assertEqual(first.name, "2026-12-29 0930 Order flux 2 packs.md")
        text = first.read_text(encoding="utf-8")
        self.assertTrue(w.is_jazai_note(text) and "Order flux, 2 packs" in text)
        first.write_text("changed by me", encoding="utf-8")
        second = w.save_note("Order flux, 2 packs", NOW)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_text(encoding="utf-8"), "changed by me")
        self.assertEqual(sorted(p.suffix for p in first.parent.iterdir()), [".md", ".md"])

    def test_a_failed_write_leaves_nothing(self):
        with mock.patch("os.rename", side_effect=OSError("power")):
            with self.assertRaises(OSError):
                w.save_note("x", NOW)
        self.assertEqual(list((self.vault / "JazAI").iterdir()), [])

    def test_folder_cannot_leave_the_vault(self):
        for bad in ("..", "a/../..", "/etc", "\\\\server\\share", "C:\\Temp", ".obsidian", "con", "a/b/c/d/e", ""):
            with self.assertRaises(ValueError, msg=bad):
                w.clean_folder(bad)
        self.assertEqual(w.save_folder("Work\\JazAI"), "Work/JazAI")
        self.assertEqual(w.load_folder(), "Work/JazAI")
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        try:
            os.symlink(outside, self.vault / "link", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("links cannot be made here")
        w.save_folder("link")
        with self.assertRaises(ValueError):
            w.save_note("x", NOW)
        self.assertEqual(list(outside.iterdir()), [])

    def test_needs_a_vault(self):
        obsidian.save_settings({"vault": ""})
        with self.assertRaises(ValueError):
            w.save_note("x", NOW)

    def test_own_notes_are_not_read_back(self):
        from app.core.knowledge_library import KnowledgeLibrary
        library = KnowledgeLibrary(Path(self.tmp.name) / "k.db")
        (self.vault / "mine.md").write_text("flux is in drawer two", encoding="utf-8")
        w.save_folder("Elsewhere")
        w.save_note("flux came from JazAI", NOW)
        stats, seen = obsidian.import_vault(library, str(self.vault))
        self.assertEqual(list(seen), ["mine.md"])

    def test_window_asks_once_and_save_that_means_the_last_answer(self):
        try:
            from app.ui import chat_app
        except ImportError:
            self.skipTest("PySide6 is not installed")

        class Fake:
            def __init__(self):
                self.said, self.last_command_reply, self.last_answer = [], "", ""

            def say(self, who, color, text):
                self.said.append(text)
                if who == "JazAI":
                    self.last_answer = text

            def speak_reply(self, text):
                pass

        Fake.handle_note = chat_app.JazAIWindow.handle_note
        Fake.save_approvals = chat_app.JazAIWindow.save_approvals
        window, asked = Fake(), []

        def answer(choice):
            def question(*args):
                asked.append(args[2])
                return choice
            return mock.patch.object(chat_app.QMessageBox, "question", question)

        def notes():
            return sorted((self.vault / "JazAI").glob("*.md"))

        with answer(chat_app.QMessageBox.No):
            window.handle_note("make a note: one", ("text", "one"))
        self.assertEqual(len(asked), 1)
        self.assertFalse((self.vault / "JazAI").exists())
        window.last_answer = "Use a 1.75C board."
        with answer(chat_app.QMessageBox.Yes):
            window.handle_note("save that to obsidian", ("last", ""))
            window.handle_note("save that to obsidian", ("last", ""))
        self.assertEqual(len(asked), 2)                      # not asked again after Yes
        self.assertEqual(len(notes()), 2)
        for note in notes():
            self.assertIn("Use a 1.75C board.", note.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
