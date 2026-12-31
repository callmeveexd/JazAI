import os
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

from app.core import agenda

NOW = datetime(2026, 12, 21, 8, 0)      # a Monday

ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:a
SUMMARY:Team sync
DTSTART:20261221T090000
DTEND:20261221T093000
LOCATION:Room 2
END:VEVENT
BEGIN:VEVENT
UID:b
SUMMARY:Gym
DTSTART:20261214T180000
DTEND:20261214T190000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE
EXDATE:20261223T180000
END:VEVENT
BEGIN:VEVENT
UID:c
SUMMARY:Holiday\\, all day
DTSTART;VALUE=DATE:20261225
DTEND;VALUE=DATE:20261226
END:VEVENT
BEGIN:VEVENT
UID:d
SUMMARY:Cancelled thing
STATUS:CANCELLED
DTSTART:20261221T100000
END:VEVENT
BEGIN:VEVENT
UID:e
SUMMARY:Folded 
 title here
DTSTART:20261222T120000
DURATION:PT1H
END:VEVENT
END:VCALENDAR
"""


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = str(self.tmp)
        self.file = self.tmp / "cal.ics"
        self.file.write_text(ICS, encoding="utf-8")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self._dir.cleanup()

    def ask(self, text):
        query = agenda.parse(text, NOW, "JazAI")
        self.assertIsNotNone(query, text)
        return agenda.respond(query, NOW, str(self.file))


class ReadingTests(Base):
    def test_events_repeats_and_exceptions(self):
        events = agenda.parse_ics(ICS)
        self.assertEqual(len(events), 4)             # the cancelled one is dropped
        names = {e.summary for e in events}
        self.assertIn("Holiday, all day", names)
        self.assertIn("Folded title here", names)
        gym = [e for e in events if e.summary == "Gym"][0]
        days = [s.date().isoformat() for s, _e in agenda.occurrences(gym, datetime(2026, 12, 20), datetime(2027, 1, 4))]
        self.assertEqual(days, ["2026-12-21", "2026-12-28", "2026-12-30"])    # the 23rd is excluded

    def test_count_and_until_stop_a_repeat(self):
        text = ICS.replace("RRULE:FREQ=WEEKLY;BYDAY=MO,WE", "RRULE:FREQ=DAILY;COUNT=3")
        gym = [e for e in agenda.parse_ics(text) if e.summary == "Gym"][0]
        got = agenda.occurrences(gym, datetime(2026, 12, 1), datetime(2027, 3, 1))
        self.assertEqual(len(got), 3)
        text = ICS.replace("RRULE:FREQ=WEEKLY;BYDAY=MO,WE", "RRULE:FREQ=DAILY;UNTIL=20261216T000000")
        gym = [e for e in agenda.parse_ics(text) if e.summary == "Gym"][0]
        self.assertEqual(len(agenda.occurrences(gym, datetime(2026, 12, 1), datetime(2027, 3, 1))), 2)

    def test_a_moved_instance_replaces_the_original(self):
        text = ICS.replace("END:VCALENDAR", """BEGIN:VEVENT
UID:b
SUMMARY:Gym (moved)
RECURRENCE-ID:20261228T180000
DTSTART:20261228T200000
DTEND:20261228T210000
END:VEVENT
END:VCALENDAR""")
        items = agenda.events_between(agenda.parse_ics(text), datetime(2026, 12, 28), datetime(2026, 12, 29))
        self.assertEqual([(i[2].summary, i[0].hour) for i in items], [("Gym (moved)", 20)])

    def test_utc_times_are_shown_in_local_time(self):
        events = agenda.parse_ics("BEGIN:VEVENT\nSUMMARY:X\nDTSTART:20261221T120000Z\nEND:VEVENT")
        expected = datetime(2026, 12, 21, 12).replace(tzinfo=__import__("datetime").timezone.utc).astimezone().replace(tzinfo=None)
        self.assertEqual(events[0].start, expected)

    def test_garbage_does_not_crash(self):
        self.assertEqual(agenda.parse_ics("not a calendar at all"), [])
        self.assertEqual(agenda.parse_ics("BEGIN:VEVENT\nDTSTART:nonsense\nEND:VEVENT"), [])
        self.assertEqual(len(agenda.parse_ics("BEGIN:VEVENT\nSUMMARY:\x07bell\nDTSTART:20261221T090000\nRRULE:FREQ=SECONDLY\nEND:VEVENT")), 1)


class QuestionTests(Base):
    def test_today_next_week_and_weekday_questions(self):
        today = self.ask("what's on my calendar today")
        self.assertIn("9:00 AM: Team sync (Room 2)", today)
        self.assertIn("6:00 PM: Gym", today)
        self.assertIn("Folded title here", self.ask("what's my schedule tomorrow"))
        self.assertIn("nothing", self.ask("what's my schedule on thursday"))
        self.assertIn("Holiday, all day", self.ask("do I have anything on friday"))
        self.assertIn("Wednesday 30 December", self.ask("show my calendar next week"))
        self.assertIn("Your next event is Team sync, today at 9:00 AM", self.ask("what's my next meeting"))
        self.assertIn("in the next 7 days", self.ask("what's on my calendar"))

    def test_the_name_can_start_the_question(self):
        self.assertIsNotNone(agenda.parse("JazAI, what is on my calendar tomorrow?", NOW, "JazAI"))

    def test_ordinary_chat_is_left_alone(self):
        for text in ["tell me a story about a calendar", "what is a calendar", "how do I export my calendar",
                     "what do I have for dinner tonight", "remind me to check my calendar", "write my schedule poem",
                     "hello there", "what events happened in 1969"]:
            self.assertIsNone(agenda.parse(text, NOW, "JazAI"), text)

    def test_no_calendar_chosen_or_missing_file(self):
        query = agenda.parse("what's on my calendar today", NOW)
        self.assertIn("Settings > Internet Access > Calendar", agenda.respond(query, NOW, ""))
        self.assertIn("cannot find", agenda.respond(query, NOW, str(self.tmp / "gone.ics")))

    def test_event_text_is_shortened_and_cleaned(self):
        long_title = "A" * 300
        self.file.write_text("BEGIN:VEVENT\nSUMMARY:%s\nDTSTART:20261221T090000\nEND:VEVENT\n" % long_title, encoding="utf-8")
        text = self.ask("what's on my calendar today")
        self.assertLess(len(text), 200)
        self.assertTrue(text.rstrip().endswith("..."))

    def test_a_changed_file_is_read_again(self):
        self.ask("what's on my calendar today")
        self.file.write_text("BEGIN:VEVENT\nSUMMARY:Brand new\nDTSTART:20261221T130000\nEND:VEVENT\n", encoding="utf-8")
        os.utime(self.file, (NOW.timestamp() + 99, NOW.timestamp() + 99))
        self.assertIn("Brand new", self.ask("what's on my calendar today"))

    def test_many_events_are_cut_off_politely(self):
        body = "".join("BEGIN:VEVENT\nSUMMARY:E%d\nDTSTART:20261221T%02d0000\nEND:VEVENT\n" % (i, i % 24) for i in range(30))
        self.file.write_text(body, encoding="utf-8")
        text = self.ask("what's on my calendar today")
        self.assertIn("and 18 more", text)

    def test_the_chosen_file_is_remembered(self):
        self.assertEqual(agenda.load_file(), "")
        agenda.save_file(str(self.file))
        self.assertEqual(agenda.load_file(), str(self.file))

    def test_a_huge_file_is_refused(self):
        with unittest.mock.patch.object(agenda, "MAX_BYTES", 10):
            query = agenda.parse("what's on my calendar today", NOW)
            self.assertIn("larger than 5 MB", agenda.respond(query, NOW, str(self.file)))


if __name__ == "__main__":
    unittest.main()
