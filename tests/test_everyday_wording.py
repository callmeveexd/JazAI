"""Casual wordings answered without the model, sentences that must not trigger anything, and failed Settings saves."""
import os
import tempfile
import unittest
from datetime import date, datetime
from unittest import mock

import test_window                                          # adds src to the path
from app.core import commands, help_tools, reminders, skill_app, skill_daily, voice_client

NOW = datetime(2027, 1, 1, 10, 0)
TARGETS = {"apps": {"notepad": "notepad"}, "folders": {"photos from trip to japan": "x"}, "sites": {}}


class CommandWordingTests(unittest.TestCase):
    def kind(self, said):
        return getattr(commands.parse(said, TARGETS), "kind", None)

    def test_time_and_date_as_people_type_them(self):
        for said in ("whats the time", "wat time is it", "what\u2019s the time", "hi what time is it"):
            self.assertEqual(self.kind(said), "time", said)
        for said in ("whats the date", "what day is it today", "what year is it", "what month is it"):
            self.assertEqual(self.kind(said), "date", said)

    def test_talk_about_timers_sets_nothing(self):
        for said in ("how do i set a 5 minute timer in python", "write a timer for 10 seconds in javascript",
                     "i set my alarm for 6 hours", "how does a timer work", "my timer is broken"):
            self.assertIsNone(self.kind(said), said)
        self.assertEqual(self.kind("can you set a timer for 5 minutes"), "timer")
        self.assertIn("cannot tell", commands.parse("is my timer done", TARGETS).message)

    def test_soft_open_words_are_only_for_listed_things(self):
        for said in ("show me an example", "start over", "go to bed", "take me to the next step"):
            self.assertIsNone(self.kind(said), said)
        self.assertEqual(self.kind("open youtube"), "unknown")
        self.assertEqual(self.kind("start notepad"), "app")

    def test_a_listed_name_of_more_than_four_words_opens(self):
        self.assertEqual(self.kind("open photos from the trip to japan"), "folder")

    def test_help_and_about_typed_casually(self):
        for said in ("help", "show help", "what can u do", "what features do you have"):
            self.assertTrue(help_tools.asked(said), said)
        self.assertFalse(help_tools.asked("help me with my taxes"))
        self.assertIsNotNone(skill_app.answer("whats new in this version"))
        self.assertIsNotNone(skill_app.answer("how do i change ur voice") or skill_app.answer("how do u update jazai"))


class DailyWordingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}),
                      mock.patch.object(skill_daily, "_today", return_value=date(2027, 1, 1))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_dates(self):
        for said, part in (("what is tomorrow's date", "2 January"), ("whats the date tomorrow", "2 January"),
                           ("what day was it yesterday", "Thursday"), ("how many days till xmas", "358 days"),
                           ("how long until christmas", "358 days"), ("days until new years", "today")):
            self.assertIn(part, skill_daily.answer(said) or "", said)
        self.assertIsNone(skill_daily.answer("how long to boil an egg"))

    def test_lists(self):
        skill_daily.answer("add milk to my shoping list")
        for said in ("shopping list", "my shopping list", "whats on my shoping list"):
            self.assertIn("milk", skill_daily.answer(said), said)
        self.assertIn("Cleared", skill_daily.answer("empty my shopping list"))
        self.assertIn(skill_daily.answer("flip coin"), ("Heads.", "Tails."))


class ReminderWordingTests(unittest.TestCase):
    def test_a_misspelled_tomorrow_is_not_today(self):
        for word in ("tomorow", "tommorrow", "tmrw"):
            found = reminders.parse("remind me %s at 9am to pay rent" % word, NOW)
            self.assertEqual((found.due, found.text), (datetime(2027, 1, 2, 9), "pay rent"), word)

    def test_a_time_it_cannot_read_is_asked_about(self):
        for said in ("remind me in 5 minuts to stretch", "remind me in 5m to stretch", "remind me later to stretch",
                     "remind me in a few minutes to stretch", "remind me to call mom on the 5th at 3pm"):
            self.assertEqual(reminders.parse(said, NOW).kind, "unknown", said)
        self.assertEqual(reminders.parse("i need you to remind me to call mom at 5", NOW).kind, "add")
        self.assertEqual(reminders.parse("remind me to sit on the 3rd floor at 5pm", NOW).kind, "add")


class SettingsSaveTests(test_window.WindowTests):
    def test_a_failed_voice_save_is_undone_and_said(self):
        was = self.window.speak_replies_box.isChecked()
        with mock.patch.object(voice_client, "save_settings", side_effect=PermissionError("held")):
            self.window.speak_replies_box.toggle()
            self.window.voice_choice.setCurrentIndex(self.window.voice_choice.currentIndex() + 1)
        self.assertEqual(self.window.speak_replies_box.isChecked(), was)
        self.assertEqual(self.window.voice_choice.currentData(), voice_client.load_settings()["voice"])
        self.assertIn("Could not save", self.window.voice_status.text())

    def test_a_failed_lookup_setting_save_is_said(self):
        panel = self.window.web_panel
        with mock.patch.object(panel, "_save", side_effect=PermissionError("held")):
            panel.limit.setValue(panel.limit.value() + 1)
        self.assertIn("Could not save", panel.status.text())


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test") and _name not in vars(SettingsSaveTests):
        setattr(SettingsSaveTests, _name, None)

if __name__ == "__main__":
    unittest.main()
