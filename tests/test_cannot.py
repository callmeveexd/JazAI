"""Orders JazAI has no action for get an honest "I can't" at once; everything else still reaches the model."""
import time
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core import cannot, commands, reminders, skills
import test_window

CANT = {
    cannot._SEND: (
        "send an email to bob", "send an email", "send a text to mom saying i'm late", "text mom that i'm late",
        "text my boss i'll be late", "text bob that the meeting moved", "email bob", "email my boss about friday",
        "email me the list", "send bob a message", "send mom a text", "send this report by email",
        "forward that to my boss", "message him", "Can you send an email to Bob?", "pls text dad.",
        "hey jazai, send a whatsapp to anna please", "send a message to bob saying hi"),
    cannot._CALL: ("call mom", "phone the dentist", "call my boss now", "give mom a call", "make a phone call",
                   "ring the bank about my card", "call 555-123-4567"),
    cannot._EMERGENCY: ("call 911", "call the police", "call an ambulance"),
    cannot._POST: ("post this on facebook", "post a photo to instagram", "tweet this", "share that on linkedin",
                   "post on reddit that i finished", "upload the video to youtube", "post this on x"),
    cannot._PAY: ("pay my electric bill", "pay the rent", "send $20 to bob", "transfer money to my savings",
                  "venmo bob 10 dollars"),
    cannot._BUY: ("buy milk on amazon", "order a pizza", "order me some food", "buy me a new keyboard",
                  "purchase two tickets", "order batteries online"),
    cannot._BOOK: ("book a flight to paris", "book a table for two", "reserve a hotel room", "book me an uber",
                   "call me a cab", "make a dinner reservation", "schedule a meeting with bob",
                   "add lunch with sam to my calendar"),
    cannot._PRINT: ("print this document", "print my resume", "print that out", "print out the recipe"),
    cannot._FILES: ("delete my photos", "move my files to the usb drive", "delete all my downloads",
                    "rename this folder", "empty the recycle bin", "delete report.docx", "organize my desktop"),
    cannot._INSTALL: ("install spotify", "uninstall chrome", "install a new browser", "install the app on my pc"),
}

MODEL = (
    "how do i send an email", "how do i send an email in python", "write an email to my boss", "draft a text",
    "draft a text to mom", "compose an email to bob", "what should i post on facebook", "can you help me email bob",
    "write a tweet about cats", "send me a poem", "send me a message of encouragement", "text me a joke",
    "message me a haiku", "send a message function in javascript", "write code to send an email",
    "email etiquette tips", "email signature ideas", "text formatting in css", "text editor recommendations",
    "message queue vs event bus", "should i email bob", "did i call mom", "why can't you send emails",
    "call me bob", "call it a day", "call my function twice", "call mom a legend in a poem",
    "order these numbers from smallest to largest: 3 1 2", "order the list alphabetically", "order of operations",
    "buy or rent a house?", "buy me some time", "book recommendations for a long flight", "book a",
    "book summary of dune", "pay attention to this", "post mortem of the outage", "post the value on x axis",
    "print hello world", "print the first 10 primes", "print this list in reverse order",
    "print the file contents in python", "delete the second word from this sentence",
    "remove the file extension from this string", "move the last sentence to the start", "rename this variable",
    "copy this", "delete it", "install a ceiling fan", "install a new faucet", "how to uninstall chrome",
    "email bob and then write a summary of our chat", "i sent an email yesterday", "the printer is broken",
    "my boss told me to call mom", "should i delete my photos?", "share your thoughts on twitter",
    "send help", "can you explain how to book a flight", "email\nbob", "email bob. Actually, how are you",
)


class Cannot(unittest.TestCase):
    def test_orders_are_refused_honestly(self):
        for reply, said in CANT.items():
            for words in said:
                with self.subTest(words):
                    self.assertEqual(cannot.answer(words), reply)

    def test_everything_else_goes_to_the_model(self):
        for words in MODEL + ("", "send " + "x " * 200):
            with self.subTest(words):
                self.assertIsNone(cannot.answer(words))

    def test_replies_are_short_and_say_cannot(self):
        for reply in CANT:
            self.assertTrue(reply.startswith("I can't "), reply)
            self.assertLessEqual(reply.count(". "), 1, reply)

    def test_the_alternatives_offered_really_work(self):
        from datetime import datetime
        for said in ("remind me to call mom at 5 pm", "remind me to pay the rent tomorrow at 9 am",
                     "remind me to book it tomorrow at 9 am"):
            self.assertEqual(reminders.parse(said, datetime.now()).kind, "add", said)
        self.assertTrue(skills.recognises("add milk to my shopping list"))
        self.assertEqual(commands.parse("open downloads", commands.DEFAULT_TARGETS).kind, "folder")

    def test_the_assistants_own_name(self):
        self.assertEqual(cannot.answer("ok friday, call mom", "Friday"), cannot._CALL)


class InTheWindow(unittest.TestCase):
    setUpClass = classmethod(test_window.WindowTests.setUpClass.__func__)
    setUp = test_window.WindowTests.setUp
    finish = test_window.WindowTests.finish

    def send(self, text):
        self.window.chat_input.setText(text)
        self.window.send_message()
        return self.window.chat_display.toPlainText()

    def test_answered_at_once_without_the_model(self):
        with mock.patch.object(self.window, "new_chat_worker") as model:
            self.assertIn(cannot._SEND, self.send("send an email to bob"))
        model.assert_not_called()

    def test_a_real_action_wins(self):
        targets = dict(commands.DEFAULT_TARGETS, sites={"call mom": "https://example.com"})
        with mock.patch.object(commands, "load_targets", return_value=targets):
            shown = self.send("remind me to call mom at 5 pm")
        self.assertNotIn(cannot._CALL, shown)

    def test_a_task_list_reports_it_as_not_done(self):
        window = self.window
        window.services_ready.set()
        self.assertTrue(window.known_action("email bob"))
        self.assertFalse(window.known_action("draft a text to mom"))
        self.send("email bob then flip a coin")
        end = time.time() + 10
        while "The list has ended" not in window.chat_display.toPlainText() and time.time() < end:
            QApplication.processEvents()
            time.sleep(0.01)
        shown = window.chat_display.toPlainText()
        self.assertIn("1 of 2 tasks done", shown)
        self.assertIn("Not done: email bob", shown)


class Forwarding(unittest.TestCase):
    def test_it_to_a_name(self):
        for text in ("email it to bob", "send that to sarah", "forward this to my boss"):
            self.assertTrue(cannot.answer(text), text)
        for text in ("add that to it", "send it to me", "send it to the model"):
            self.assertIsNone(cannot.answer(text), text)


if __name__ == "__main__":
    unittest.main()
