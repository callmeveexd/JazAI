"""Follow-ups to built-in answers: "again", "20% of that", "make it 10 minutes", answers to JazAI's own questions."""
import concurrent.futures
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core import commands, followup
from app.ui import chat_app
import test_window


class FollowupTests(unittest.TestCase):
    finish = test_window.WindowTests.finish

    @classmethod
    def setUpClass(cls):
        test_window.WindowTests.setUpClass()

    def setUp(self):
        self.timers = []
        test_window.WindowTests.setUp(self)
        self.addCleanup(commands.approvals_file().unlink, missing_ok=True)
        self.window.reminder_store.clear()
        patch = mock.patch.object(chat_app.QTimer, "singleShot", lambda ms, call: self.timers.append((ms, call)))
        patch.start()
        self.addCleanup(patch.stop)

    def say(self, text):
        """The built-in reply, or None when the message is left for the AI model, unchanged."""
        self.window.last_command_reply = None
        handled = self.window.command_for(None, text)[0]
        return self.window.last_command_reply if handled else None

    def test_sums_follow_on(self):
        self.assertEqual("12 * 20 = 240", self.say("what is 12 * 20"))
        self.assertTrue(self.say("and 20% of that?").endswith("= 48"))
        self.assertTrue(self.say("times 2").endswith("= 96"))
        self.assertEqual("15 times 8 = 120", self.say("what about 15 times 8"))
        self.assertTrue(self.say("no, i meant 15 times 9").endswith("= 135"))

    def test_nothing_to_follow(self):
        for text in ("and 20% of that?", "again", "make it 10 minutes", "what about the ifixit one", "yes",
                     "the second one", "what about 15 times 8?x", "no, i meant tomorrow", "10 minutes"):
            self.assertIsNone(self.say(text), text)

    def test_context_does_not_survive_another_topic_or_time(self):
        self.say("what is 5 + 5")
        self.assertIsNone(self.say("tell me a story"))
        self.assertIsNone(self.say("double that"))
        self.say("what is 5 + 5")
        with mock.patch.object(followup, "_now", return_value=followup._now() + followup.EXPIRES + 1):
            self.assertIsNone(self.say("double that"))

    def test_doubtful_follow_ups_go_to_the_model(self):
        for text in ("take 5", "what about love", "do that", "i meant it", "no", "20% of people agree"):
            self.say("what is 5 + 5")
            self.assertIsNone(self.say(text), text)

    def test_again_reads_but_never_acts(self):
        self.say("what time is it")
        self.assertTrue(self.say("again").startswith("It is"))
        self.assertTrue(self.say("do that again").startswith("It is"))
        self.say("add milk to my shopping list")
        with mock.patch("app.core.skill_daily._list_answer") as change:
            self.assertIn("did not do that again", self.say("again"))
        change.assert_not_called()
        with mock.patch.object(chat_app.QMessageBox, "question", return_value=chat_app.QMessageBox.Yes), \
                mock.patch.object(commands.WindowsRunner, "press") as press:
            self.say("volume up")
            self.assertIn("did not do that again", self.say("do it again"))
        press.assert_called_once()

    def test_make_it_replaces_the_timer(self):
        self.say("set a timer for 5 minutes")
        reply = self.say("make it 10 minutes")
        self.assertIn("Timer set for 10 minutes", reply)
        self.assertIn("cancelled the 5 minutes timer", reply)
        with mock.patch.object(self.window, "timer_done") as done:
            for _ms, call in self.timers:
                call()
        done.assert_called_once_with(600)
        self.assertIn("Timer set for 2 minutes", self.say("no, i meant 2 minutes"))

    def test_make_it_something_else_leaves_the_timer(self):
        self.say("set a timer for 5 minutes")
        self.assertIsNone(self.say("make it funny"))
        self.assertEqual(1, len(self.timers))
        self.assertFalse(self.window.last_alarm.cancelled)

    def test_timer_question(self):
        self.assertTrue(self.say("set a timer").startswith("Tell me how long"))
        self.assertIn("Timer set for 10 minutes", self.say("10 minutes"))
        self.say("set a timer")
        self.assertIsNone(self.say("10 reasons to sleep"))
        self.assertIsNone(self.say("10 minutes"))

    def test_reminder_questions(self):
        self.assertIn("What should I remind you about", self.say("remind me"))
        self.assertEqual("When should I remind you to call mom?", self.say("call mom"))
        self.assertIn("I will remind you to call mom", self.say("in 10 minutes"))
        self.assertIn("did not do that again", self.say("again"))
        self.say("remind me to stretch")
        self.assertIn("I will remind you to stretch", self.say("20 minutes"))
        self.say("remind me at 11:59 pm tomorrow")
        self.assertIn("I will remind you to feed the cat", self.say("feed the cat"))
        self.assertEqual(3, len(self.window.reminder_store.pending()))

    def test_a_reminder_question_takes_only_an_answer(self):
        for text in ("what is the capital of France?", "thanks", "i don't know", "tell me a joke"):
            self.say("remind me")
            self.assertIsNone(self.say(text), text)
        self.say("remind me")
        self.assertEqual("Okay, never mind.", self.say("never mind"))
        self.say("remind me to stretch")
        self.assertTrue(self.say("what time is it").startswith("It is"))
        self.assertIsNone(self.say("in 10 minutes"))
        self.assertEqual([], self.window.reminder_store.pending())

    def test_search_question(self):
        self.assertEqual("What should I search for?", self.say("search for"))
        with mock.patch.object(self.window, "handle_web_lookup", return_value=True) as look:
            self.window.command_for(None, "black holes")
        self.assertEqual("black holes", look.call_args[0][1].query)
        self.say("search for")
        self.assertIsNone(self.say("why?"))

    def test_after_a_web_search_again_does_not_send(self):
        with mock.patch.object(self.window, "handle_web_lookup", return_value=True) as look:
            self.window.command_for(None, "search wikipedia for cats")
            self.assertIn("did not do that again", self.say("again"))
            self.window.command_for(None, "what about dogs")
        self.assertEqual(2, look.call_count)
        self.assertEqual("dogs", look.call_args[0][1].query)
        self.assertIsNone(self.say("what about you"))

    def test_picking_from_the_kiwix_list(self):
        listed = [{"title": "Wikipedia", "name": "wikipedia_en.zim", "size": 5},
                  {"title": "iFixit", "name": "ifixit_en.zim", "size": 5}]
        found = lambda **_: setattr(self.window, "zim_list", listed)
        with mock.patch.object(self.window, "search_kiwix_catalog", side_effect=found), \
                mock.patch.object(self.window, "download_zim") as download:
            self.say("find a zim for repair")
            self.assertIn('download 2', self.say("what about the ifixit one"))
            self.assertIn("ifixit_en.zim", self.say("what about the second one"))
            self.assertIsNone(self.say("what about the cooking one"))
            self.say("find a zim for repair")               # the same list object: not a new one
            self.assertIsNone(self.say("the second one"))
            self.window.zim_list = []
            self.say("find a zim for repair")
            self.assertEqual([], self.timers)
            self.assertIn("Answer the box", self.say("the second one"))
            download.assert_not_called()                    # only after pick_zims' own timer, which asks first

    def test_a_device_has_its_own_context(self):
        self.say("what is 5 + 5")
        self.assertFalse(self.window.command_for(concurrent.futures.Future(), "double that")[0])
        self.assertTrue(self.say("double that").endswith("= 20"))

    def test_the_chat_shows_what_was_typed(self):
        self.say("what is 5 + 5")
        self.say("double that")
        QApplication.processEvents()
        self.assertIn("double that", self.window.chat_display.toPlainText())


if __name__ == "__main__":
    unittest.main()
