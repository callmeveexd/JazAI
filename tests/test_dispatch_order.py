import unittest
from datetime import datetime
from unittest import mock

from app.core import agenda, commands, reminders, skills

NOW = datetime(2026, 12, 31, 14, 0)


class DispatchOrderTests(unittest.TestCase):
    def test_list_requests_are_recognised_before_other_rules(self):
        with mock.patch("app.core.skill_daily.answer", return_value="listed"):
            for text in ("add look at github.com to my to-do list", "remove reminder cards from my shopping list",
                         "add reminder to my shopping list"):
                self.assertEqual("listed", skills.list_answer(text), text)
            self.assertIsNone(skills.list_answer("what is 2 plus 2"))
        self.assertIsNone(agenda.parse("what do i have on my to do list today", NOW))

    def test_day_after_tomorrow(self):
        request = reminders.parse("remind me the day after tomorrow to pay", NOW)
        self.assertEqual(("pay", datetime(2027, 1, 2, 9, 0)), (request.text, request.due))
        self.assertEqual(datetime(2027, 1, 2), agenda.parse("what's on my calendar the day after tomorrow", NOW).start)

    def test_spoken_numbers(self):
        request = reminders.parse("remind me in twenty five minutes to go", NOW)
        self.assertEqual(datetime(2026, 12, 31, 14, 25), request.due)
        self.assertEqual(90, commands.parse("timer for ninety seconds", {}).seconds)

    def test_repeating_reminder_is_refused_not_set_once(self):
        request = reminders.parse("remind me to water the plants every day at 9am", NOW)
        self.assertEqual("unknown", request.kind)

    def test_other_wordings_for_reminders(self):
        for text, what, due in (("wake me in 10 minutes", "wake up", datetime(2026, 12, 31, 14, 10)),
                                ("wake me up at 7", "wake up", datetime(2027, 1, 1, 7, 0)),
                                ("set an alarm for 7:30 pm", "wake up", datetime(2026, 12, 31, 19, 30)),
                                ("in 5 minutes remind me to stretch", "stretch", datetime(2026, 12, 31, 14, 5)),
                                ("don't let me forget to call mom at 5 pm", "call mom", datetime(2026, 12, 31, 17, 0))):
            request = reminders.parse(text, NOW)
            self.assertEqual((what, due), (request.text, request.due), text)
        for text in ("wake me up when september ends", "alert me when the door opens", "set an alarm for 10 minutes"):
            self.assertIsNone(reminders.parse(text, NOW), text)

    def test_other_wordings_for_commands(self):
        for text in ("start a countdown for 5 minutes", "set a 5 minute alarm", "set an alarm for 5 minutes"):
            self.assertEqual(300, commands.parse(text, {}).seconds, text)
        for text in ("raise the volume", "skip this track", "do you have the time"):
            self.assertIsNotNone(commands.parse(text, {}), text)
        for text in ("countdown to christmas", "set the alarm to away"):
            self.assertIsNone(commands.parse(text, {}), text)

    def test_list_question_ending_in_today(self):
        with mock.patch("app.core.skill_daily._list_answer", return_value="listed"):
            for text in ("what do i have on my to do list today", "do i have anything on my shopping list today"):
                self.assertEqual("listed", skills.list_answer(text), text)


if __name__ == "__main__":
    unittest.main()
