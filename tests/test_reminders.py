import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app.core import reminders as r

NOW = datetime(2026, 12, 21, 14, 30)           # a Monday


def due(text, now=NOW):
    request = r.parse(text, now)
    assert request is not None and request.kind == "add", (text, request)
    return request.text, request.due


class ParseTests(unittest.TestCase):
    def test_relative_times(self):
        self.assertEqual(due("remind me to call mom in 20 minutes"), ("call mom", NOW + timedelta(minutes=20)))
        self.assertEqual(due("remind me in an hour to stretch"), ("stretch", NOW + timedelta(hours=1)))
        self.assertEqual(due("remind me to stand up in half an hour"), ("stand up", NOW + timedelta(minutes=30)))
        self.assertEqual(due("remind me to check the oven in 1 hour and 30 minutes")[1], NOW + timedelta(minutes=90))
        self.assertEqual(due("remind me to x in two days")[1], NOW + timedelta(days=2))

    def test_clock_times_pick_the_next_one(self):
        self.assertEqual(due("remind me to call mom at 5")[1], datetime(2026, 12, 21, 17, 0))
        self.assertEqual(due("remind me to take pills at 8 pm")[1], datetime(2026, 12, 21, 20, 0))
        self.assertEqual(due("remind me to eat at 2 p.m.")[1], datetime(2026, 12, 22, 14, 0))      # 2 pm has passed today
        self.assertEqual(due("remind me to ring at 14:45")[1], datetime(2026, 12, 21, 14, 45))
        self.assertEqual(due("remind me to swim at noon")[1], datetime(2026, 12, 22, 12, 0))
        self.assertEqual(due("remind me to x at 12:30 am")[1], datetime(2026, 12, 22, 0, 30))

    def test_days_and_dates(self):
        self.assertEqual(due("remind me tomorrow at 9 to submit the report"), ("submit the report", datetime(2026, 12, 22, 9, 0)))
        self.assertEqual(due("remind me to leave at 9 am tomorrow"), ("leave", datetime(2026, 12, 22, 9, 0)))
        self.assertEqual(due("remind me on friday at 3 pm to pay rent"), ("pay rent", datetime(2026, 12, 25, 15, 0)))
        self.assertEqual(due("remind me to call dad on 5 january")[1], datetime(2027, 1, 5, 9, 0))
        self.assertEqual(due("remind me to call dad on January 5th at 6pm")[1], datetime(2027, 1, 5, 18, 0))
        self.assertEqual(due("remind me to go tonight")[1], datetime(2026, 12, 21, 20, 0))
        self.assertEqual(due("remind me to buy milk this evening")[1], datetime(2026, 12, 21, 18, 0))
        self.assertEqual(due("remind me to x in 2 days at 5pm")[1], datetime(2026, 12, 23, 17, 0))
        self.assertEqual(due("remind me to walk tomorrow at 3")[1], datetime(2026, 12, 22, 15, 0))
        self.assertEqual(due("remind me to call on monday")[1], datetime(2026, 12, 28, 9, 0))        # today is Monday

    def test_other_ways_to_ask(self):
        self.assertEqual(due("JazAI, remind me to stretch in 10 minutes")[0], "stretch")
        self.assertEqual(due("please set a reminder to stretch in 10 minutes")[0], "stretch")
        request = r.parse("Friday, remind me to stretch in 10 minutes", NOW, name="Friday")
        self.assertEqual((request.kind, request.text), ("add", "stretch"))

    def test_helpful_refusals(self):
        self.assertIn("When", r.parse("remind me to do the thing", NOW).message)
        self.assertIn("What should", r.parse("remind me at 5pm", NOW).message)
        self.assertIn("already passed", r.parse("remind me to go yesterday at 3pm", NOW).message)
        self.assertIn("did not understand that time", r.parse("remind me to x at 25", NOW).message)
        self.assertIn("did not understand that time", r.parse("remind me to x at 13 pm", NOW).message)
        self.assertIn("already passed", r.parse("remind me to x in 0 minutes", NOW).message)
        self.assertIn("year", r.parse("remind me to x in 400 days", NOW).message)
        self.assertIn("What time", r.parse("remind me to call today", NOW).message)

    def test_ordinary_chat_is_left_alone(self):
        for text in ("what is the capital of France", "I need to remember to call mom", "set a timer for 5 minutes",
                     "tell me a story about a reminder", "remind me how to tie a tie",
                     "remind me what the capital of France is", "x " * 60):
            self.assertIsNone(r.parse(text, NOW), text)

    def test_list_and_cancel_requests(self):
        for text in ("what are my reminders", "list my reminders", "do I have any reminders", "show reminders"):
            self.assertEqual(r.parse(text, NOW).kind, "list", text)
        self.assertEqual(r.parse("cancel reminder 2", NOW).number, 2)
        self.assertTrue(r.parse("clear all reminders", NOW).everything)
        self.assertTrue(r.parse("cancel my reminders", NOW).everything)
        self.assertEqual(r.parse("cancel the reminder about milk", NOW).match, "milk")
        self.assertEqual(r.parse("cancel the reminder", NOW).kind, "unknown")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = r.ReminderStore(Path(self.tmp.name) / "config" / "reminders.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_sorted_due_and_remove(self):
        b = self.store.add("later", NOW + timedelta(hours=2))
        a = self.store.add("sooner", NOW + timedelta(minutes=5))
        self.assertEqual([x["text"] for x in self.store.pending()], ["sooner", "later"])
        self.assertEqual(self.store.due(NOW), [])
        self.assertEqual([x["id"] for x in self.store.due(NOW + timedelta(minutes=6))], [a["id"]])
        self.assertTrue(self.store.remove(a["id"]))
        self.assertFalse(self.store.remove(a["id"]))
        self.assertEqual([x["id"] for x in self.store.pending()], [b["id"]])
        self.assertEqual(self.store.clear(), 1)

    def test_survives_restart_and_ignores_damage(self):
        self.store.add("keep me", NOW + timedelta(hours=1))
        again = r.ReminderStore(self.store.path)
        self.assertEqual(again.pending()[0]["text"], "keep me")
        self.store.path.write_text(json.dumps([{"id": "a", "text": "ok", "due": NOW.isoformat()}, {"id": 5}, "junk",
                                               {"id": "b", "text": "", "due": NOW.isoformat()}, {"id": "c", "text": "x", "due": "never"}]))
        self.assertEqual([x["id"] for x in r.ReminderStore(self.store.path).pending()], ["a"])
        self.store.path.write_text("not json")
        self.assertEqual(r.ReminderStore(self.store.path).pending(), [])

    def test_limits(self):
        for i in range(r.MAX_PENDING):
            self.store.add("r%d" % i, NOW + timedelta(minutes=i + 1))
        with self.assertRaises(ValueError):
            self.store.add("one too many", NOW + timedelta(days=1))
        long = r.ReminderStore(Path(self.tmp.name) / "other.json")
        self.assertEqual(len(long.add("x" * 1000, NOW + timedelta(minutes=1))["text"]), r.MAX_TEXT)


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = r.ReminderStore(Path(self.tmp.name) / "reminders.json")

    def tearDown(self):
        self.tmp.cleanup()

    def say(self, text, now=NOW):
        return r.respond(self.store, r.parse(text, now), now)

    def test_add_list_cancel_conversation(self):
        self.assertEqual(self.say("remind me to call mom in 20 minutes"), "Okay, I will remind you to call mom in 20 minutes, at 2:50 PM.")
        self.assertIn("tomorrow at 9:00 AM", self.say("remind me tomorrow at 9 to submit the report"))
        self.assertIn("on Friday at 3:00 PM", self.say("remind me on friday at 3 pm to pay rent"))
        listing = self.say("what are my reminders")
        self.assertTrue(listing.startswith("You have 3 reminders: 1. call mom"), listing)
        self.assertIn("3. pay rent", listing)
        self.assertEqual(self.say("cancel reminder 9"), "You have 3 reminders waiting, so there is no number 9.")
        self.assertEqual(self.say("cancel the reminder about rent"), "Cancelled the reminder to pay rent.")
        self.assertEqual(self.say("cancel reminder 1"), "Cancelled the reminder to call mom.")
        self.assertEqual(self.say("clear all reminders"), "Cleared 1 reminder.")
        self.assertEqual(self.say("list my reminders"), "You have no reminders waiting.")
        self.assertIn("could not find", self.say("cancel the reminder about milk"))

    def test_alerts(self):
        item = {"id": "a", "text": "call mom", "due": NOW.isoformat()}
        self.assertEqual(r.alert_text(item, NOW + timedelta(seconds=30)), "Reminder: call mom.")
        self.assertEqual(r.alert_text(item, NOW + timedelta(hours=3)), "Missed reminder: call mom. It was due today at 2:30 PM.")
        self.assertIn("yesterday at 2:30 PM", r.alert_text(item, NOW + timedelta(days=1)))
        self.assertIn("Monday 21 December", r.alert_text(item, NOW + timedelta(days=5)))


if __name__ == "__main__":
    unittest.main()
