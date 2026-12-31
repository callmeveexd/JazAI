"""Kiwix from the chat: the real catalog is listed with numbers, and downloads need one yes."""
import os
import tempfile
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication, QMessageBox

from app.core import guide_lookup, web_lookup, web_research
from app.core.engine import JazAIEngine
from app.core.knowledge_library import KnowledgeLibrary
from app.ui import chat_app
import test_window


class WordingTests(unittest.TestCase):
    def test_the_wordings(self):
        for said in ("use kiwix to to grab survival wikis", "grab survival wikis"):
            self.assertEqual(guide_lookup.parse(said), guide_lookup.Request("catalog", "survival"), said)
        self.assertEqual(guide_lookup.parse("download 1-5"), guide_lookup.Request("pick", "1-5"))
        self.assertEqual(guide_lookup.picked_numbers("1-3 and 5", 8), [1, 2, 3, 5])
        self.assertIsNone(guide_lookup.parse("make a wiki page"))


def item(n):
    return {"title": "Survival %d" % n, "summary": "", "url": "https://download.kiwix.org/zim/s%d.zim" % n,
            "name": "s%d_test.zim" % n, "size": n * 1000000}


class MoreWordingTests(unittest.TestCase):
    def test_ordinary_sentences_are_left_alone(self):
        for said in ("i need help with my wikis", "i want to edit our wikis", "find out who writes wikis",
                     "add wiki link to my readme", "save wiki changes", "save my wiki"):
            self.assertIsNone(guide_lookup.parse(said), said)
            self.assertIsNone(web_lookup.parse(said), said)

    def test_natural_wordings(self):
        for said in ("search kiwix for survival", "grab survival wikis using kiwix",
                     "i want to use kiwix to grab survival wikis", "use kiwix to find survival wikis and download them"):
            self.assertEqual(guide_lookup.parse(said), guide_lookup.Request("catalog", "survival"), said)
        for said, numbers in (("download the first one", "1"), ("download number two", "2"),
                              ("yes download 1-3", "1-3"), ("download them all", "all")):
            self.assertEqual(guide_lookup.parse(said), guide_lookup.Request("pick", numbers), said)
        for said in ("save the first aid wiki", "jazai save wiki first aid please",
                     "add first aid wiki to my knowledge library"):
            self.assertEqual(web_lookup.parse(said), web_lookup.Request("learn", "first aid"), said)
        self.assertEqual(web_lookup.parse("save that wiki"), web_lookup.Request("save"))


class CompactTests(unittest.TestCase):
    def test_every_kind_of_request(self):
        guide, web = guide_lookup.Request, web_lookup.Request
        for said, expected in (
                ("how do i get the zim importer", guide("importer")),
                ("pull up a guide on knots", guide("guide", "knots")),
                ("make me a survival guide", guide("guide", "survival guide")),
                ("search my zim files for water", guide("guide", "water")),
                ("look up survival wiki", guide("catalog", "survival")),
                ("look up survival wikis", guide("catalog", "survival")),
                ("how do i load a wiki", None)):
            self.assertEqual(guide_lookup.parse(said), expected, said)
        for said, expected in (
                ("look up survival wikis on wikipedia", web("wikipedia", "survival wikis")),
                ("google knots", web("web", "knots")),
                ("search the web for knots", web("web", "knots")),
                ("hey friday, can you please save wiki knots", web("learn", "knots"))):
            self.assertIsNone(guide_lookup.parse(said, "Friday"), said)
            self.assertEqual(web_lookup.parse(said, "Friday"), expected, said)

    def test_an_imported_archive_is_listed_once(self):
        text = guide_lookup.learned([("kiwix-zim", "survival", 5), ("kiwix-zim", "moved_away", 2)], ["survival.zim"])
        self.assertEqual(text.count("survival"), 1)
        self.assertIn("moved_away (2 articles)", text)


class PickTests(test_window.WindowTests):
    def send(self, text):
        self.window.chat_input.setText(text)
        self.window.send_message()
        QApplication.processEvents()
        QApplication.processEvents()

    def test_without_a_real_list_nothing_is_downloaded(self):
        with mock.patch.object(QMessageBox, "question") as box:
            self.send("download 1-5")
        box.assert_not_called()
        self.assertIn("no Kiwix list", self.text())

    def test_cancel_mid_queue_says_what_was_left(self):
        def work(_window, function, done, failed):
            self.window.zim_stop.set()
            done((chat_app.Path("s1_test.zim"), 0, ""))
            return mock.Mock()

        with mock.patch.object(chat_app.JazAIWindow, "run_voice_task", work), \
                mock.patch.object(chat_app.JazAIWindow, "remember_learned"):
            self.window.run_download(item(1), [item(2)])
        self.assertIn("Not downloaded: s2_test.zim", self.text())

    def test_numbers_ask_once_with_every_name(self):
        self.window.zim_list = [item(1), item(2), item(3)]
        started = []
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as box, \
                mock.patch.object(chat_app.JazAIWindow, "run_download", lambda _w, i, rest: started.append((i, rest))):
            self.send("download 1 and 3")
        self.assertEqual(box.call_count, 1)
        self.assertIn("s1_test.zim", box.call_args.args[2])
        self.assertIn("s3_test.zim", box.call_args.args[2])
        self.assertEqual(started, [(item(1), [item(3)])])

    def test_no_means_no_and_a_number_off_the_list_says_so(self):
        self.window.zim_list = [item(1)]
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No), \
                mock.patch.object(chat_app.JazAIWindow, "run_download") as run:
            self.send("download all")
            self.send("download 4")
        run.assert_not_called()
        self.assertIn("numbers 1 to 1", self.text())


class LearnTests(unittest.TestCase):
    def test_wordings(self):
        for said in ("save wiki first aid", "add the wikipedia article on first aid to my library",
                     "learn about first aid from wikipedia", "download first aid from wikipedia"):
            self.assertEqual(web_lookup.parse(said), web_lookup.Request("learn", "first aid"), said)
            self.assertIsNone(guide_lookup.parse(said), said)
        self.assertEqual(guide_lookup.parse("download the wikipedia zim").kind, "catalog")
        self.assertEqual(guide_lookup.parse("what have you learned?").kind, "learned")

    def test_learned_lists_what_is_there(self):
        with tempfile.TemporaryDirectory() as folder:
            library = KnowledgeLibrary(os.path.join(folder, "k.sqlite3"))
            page = mock.Mock(text="Stop the bleeding.", title="First aid", url="https://en.wikipedia.org/wiki/First_aid",
                             license="CC BY-SA", fetched="2026-12-30", host="en.wikipedia.org", source="wikipedia")
            web_research.store_page(library, page)
            web_research.store_page(library, page)
            self.assertEqual(library.sources(), [("wikipedia", "First aid", 1)])
            self.assertIn("First aid (1 article)", guide_lookup.learned(library.sources(), []))
            self.assertEqual(library.context_for("what do you have for me"), "")
            self.assertIn("bleeding", library.context_for("how do I stop bleeding"))

    def test_nothing_is_remembered_under_the_lock(self):
        engine = JazAIEngine.__new__(JazAIEngine)
        engine.observation_enabled, engine.memory = False, mock.Mock()
        self.assertFalse(engine.note_learned("x"))
        engine.memory.retain.assert_not_called()


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test"):
        setattr(PickTests, _name, None)


if __name__ == "__main__":
    unittest.main()
