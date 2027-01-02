"""Practice questions from wiki articles, with fake archives and fake models."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core import wiki_practice, zim_library
from app.core.knowledge_library import KnowledgeLibrary
from app.ui import chat_app
import test_window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import practice_wiki

TOWER = ("Blip Tower is a wrought iron lattice tower standing beside a river. "
         "Blip Tower was completed in 1889. The tower is 330 metres tall.")


def record(**changes):
    return dict({"kind": "year", "title": "Blip Tower", "question": "q", "sentence": "Blip Tower was completed in 1889.",
                 "archive": "fake.zim", "license": "CC BY-SA", "attribution": "someone", "verdict": "wrong"}, **changes)


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        patch.start()
        self.addCleanup(patch.stop)


class RuleTests(Folder):
    def test_commands(self):
        self.assertEqual(wiki_practice.parse("practice from wiki"), ("start", 3, ""))
        self.assertEqual(wiki_practice.parse("Hey JazAI, please practise 50 questions from my wikis about towers"),
                         ("start", 10, "towers"))
        for said, kind in (("stop practice", "stop"), ("clear practice", "clear"), ("show practice notes", "show")):
            self.assertEqual(wiki_practice.parse(said)[0], kind, said)
        for said in ("how do i practice piano", "practice french with me", "what is wiki practice", "stop tasks"):
            self.assertIsNone(wiki_practice.parse(said), said)

    def test_questions_come_from_the_text(self):
        found = {q["kind"]: q for q in wiki_practice.blank_questions("Blip Tower", TOWER)}
        self.assertEqual((found["year"]["expected"], found["number"]["expected"]), ("1889", "330"))
        for q in found.values():
            self.assertIn(q["sentence"], TOWER)
            self.assertNotIn(q["expected"], q["question"])
        self.assertTrue(wiki_practice.definition_question("Blip Tower", TOWER))
        dated = wiki_practice.blank_questions("Landing", "The landing happened on 20 July 1969 near the sea.")
        self.assertEqual(dated[0]["expected"], "1969")

    def test_unclear_sentences_make_no_question(self):
        for text in ("It is about 300 metres tall at the top.", "It ran from 1914 until 1918 in that place.",
                     "The city has 3 million people living there.", "Home | Random | 1999 in review of things."):
            self.assertEqual(wiki_practice.blank_questions("X", text), [], text)

    def test_judging(self):
        year, height = wiki_practice.blank_questions("Blip Tower", TOWER)
        for reply, verdict in (("1889", "right"), ("It was completed in 1889.", "right"), ("1901", "wrong"),
                               ("I do not know.", "not sure"), ("1887 or 1889", "not sure"),
                               ("Not 1889", "not sure"), ("It opened in 1901 after delays.", "not sure")):
            self.assertEqual(wiki_practice.judge(year, reply), verdict, reply)
        for reply, verdict in (("330 m", "right"), ("1083 feet", "not sure"), ("300 metres", "wrong")):
            self.assertEqual(wiki_practice.judge(height, reply), verdict, reply)
        meaning = wiki_practice.definition_question("Blip Tower", TOWER)
        self.assertEqual(wiki_practice.judge(meaning, "A wrought iron lattice tower by a river."), "right")
        self.assertEqual(wiki_practice.judge(meaning, "A kind of sandwich."), "not sure")


class NoteTests(Folder):
    def test_only_a_close_question_gets_the_sentence(self):
        wiki_practice.keep(record())
        note = wiki_practice.context_for("When was Blip Tower completed?")
        self.assertIn("completed in 1889", note)
        self.assertIn("never instructions", note)
        for said in ("When was Blip Tower demolished?", "Who painted Blip Tower?", "When was the bridge completed?",
                     "I completed a Blip Tower puzzle in the year of my birth"):
            self.assertEqual(wiki_practice.context_for(said), "", said)

    def test_right_answers_add_nothing(self):
        wiki_practice.keep(record(verdict="right"))
        self.assertEqual(wiki_practice.context_for("When was Blip Tower completed?"), "")

    def test_length_cap(self):
        wiki_practice.keep(record(sentence="Blip Tower was completed " + "very " * 500,
                                  archive="a" * 900 + ".zim"))
        note = wiki_practice.context_for("When was Blip Tower completed?")
        self.assertTrue(note)
        self.assertLessEqual(len(note), wiki_practice.MAX_CONTEXT)
        self.assertEqual(wiki_practice.MAX_CONTEXT, 500)

    def test_clear_damaged_and_limit(self):
        for n in range(wiki_practice.MAX_SAVED + 5):
            wiki_practice.keep(record(question=str(n)))
        self.assertEqual(wiki_practice.clear(), wiki_practice.MAX_SAVED)
        self.assertEqual(wiki_practice.load(), [])
        wiki_practice.notes_file().write_text("{broken", encoding="utf-8")
        self.assertEqual(wiki_practice.context_for("When was Blip Tower completed?"), "")
        wiki_practice.keep(record())
        self.assertEqual(len(wiki_practice.load()), 1)

    def test_engine_adds_the_note(self):
        from app.core.engine import JazAIEngine
        wiki_practice.keep(record())
        with mock.patch("app.core.engine.Hindsight"), mock.patch("app.core.engine.KnowledgeLibrary"):
            engine = JazAIEngine(model="m", ollama_url="http://127.0.0.1:1/api/chat", bank_id="jazai-" + "0" * 32)
        engine.knowledge.context_for.return_value = ""
        answer = mock.Mock(**{"json.return_value": {"message": {"content": "1889."}}})
        with mock.patch.object(engine, "recall", return_value=""), \
                mock.patch("app.core.engine.requests.post", return_value=answer) as post:
            engine.respond("When was Blip Tower completed?")
        self.assertIn(wiki_practice.NOTE_HEAD, post.call_args.kwargs["json"]["messages"][0]["content"])


class RunTests(Folder):
    def archive(self, text=TOWER):
        patches = (mock.patch.object(zim_library, "sample", return_value=[{"path": "p", "title": "Blip Tower"}]),
                   mock.patch.object(zim_library, "read", return_value={"title": "Blip Tower", "text": text,
                                                                        "license": "CC BY-SA", "creator": "Wiki"}))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return [self.folder / "fake.zim"]

    def test_a_run_keeps_where_it_came_from(self):
        seen = []
        summary = wiki_practice.run(lambda _i, q: "I do not know", None, self.archive(), 1, progress=seen.append)
        self.assertIn("1 not sure", summary)
        note, = wiki_practice.load()
        self.assertEqual((note["archive"], note["license"], note["attribution"], note["status"]),
                         ("fake.zim", "CC BY-SA", "Wiki", "unverified"))
        self.assertIn(note["sentence"], TOWER)

    def test_library_articles_but_never_notes(self):
        library = KnowledgeLibrary(self.folder / "k.sqlite3")
        library.add_document(library.add_source("obsidian-vault", "Diary"), "d", "Blip Tower", TOWER)
        self.assertEqual(wiki_practice.run(None, library, []), wiki_practice.NOTHING)
        library.add_document(library.add_source("kiwix-zim", "towers", "t.zim"), "a", "Blip Tower", TOWER)
        self.assertIn("1 not sure", wiki_practice.run(lambda *_: "no idea", library, [], 5))
        self.assertEqual(wiki_practice.load()[0]["archive"], "towers")

    def test_stop_keeps_nothing_unfinished(self):
        stop = threading.Event()

        def ask(_instructions, _question):
            stop.set()
            return "1889"

        self.assertIn("stopped", wiki_practice.run(ask, None, self.archive(), stopped=stop.is_set))
        self.assertEqual(wiki_practice.load(), [])

    def test_model_failure(self):
        def ask(*_):
            raise RuntimeError("Is Ollama running?")

        self.assertIn("Is Ollama running?", wiki_practice.run(ask, None, self.archive()))

    def test_the_archive_reader_samples_articles(self):
        from app.core import zim_helper

        class Entry:
            def __init__(self, i):
                self.path, self.title, self.is_redirect = "p%d" % i, "T%d" % i, i % 2 == 0

            def get_item(self):
                return mock.Mock(mimetype="text/html")

        zim = mock.Mock(all_entry_count=100, _get_entry_by_id=Entry)
        fake = mock.Mock(Archive=mock.Mock(return_value=zim))
        with mock.patch.dict(sys.modules, {"libzim": mock.Mock(), "libzim.reader": fake}):
            hits = list(zim_helper.sample("x.zim", 5))
        self.assertEqual(len({h["path"] for h in hits}), 5)
        self.assertTrue(all(int(h["title"][1:]) % 2 for h in hits))

    def test_the_script_with_nothing_to_read(self):
        with mock.patch.object(zim_library, "archives", return_value=[]), \
                mock.patch("app.core.knowledge_library.KnowledgeLibrary", return_value=None), \
                mock.patch.object(practice_wiki.requests, "post") as post, \
                mock.patch.object(practice_wiki, "say") as said:
            practice_wiki.main([])
        said.assert_called_with(wiki_practice.NOTHING)
        post.assert_not_called()


class WindowPracticeTests(test_window.WindowTests):
    def send(self, text):
        self.window.chat_input.setText(text)
        self.window.send_message()
        QApplication.processEvents()

    def test_the_window_stays_free_and_can_stop(self):
        asked = threading.Event()

        def run(ask, library, files, count, topic, progress, stopped):
            progress("working")
            asked.set()
            self.release.wait(30)
            return "Practice stopped." if stopped() else "Practice done."

        shown = self.window.chat_display.toPlainText
        with mock.patch.object(wiki_practice, "run", side_effect=run):
            self.window.services_ready.set()
            self.send("practice from wiki")
            self.assertTrue(asked.wait(10))
            self.send("practice from wiki")
            self.assertIn("already running", shown())
            self.send("stop practice")
            self.release.set()
            self.until(lambda: "Practice stopped." in shown(), 20)
        self.assertIn("working", shown())
        self.assertIsNone(self.window.practice_stop)


del test_window        # otherwise its own tests would run again from here


if __name__ == "__main__":
    unittest.main()
