import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.core import agenda, safe_files

NOW = datetime(2026, 12, 28, 9, 0)          # a Monday, the 4th one of that month


def event(name, start, extra=""):
    return "BEGIN:VEVENT\r\nUID:%s\r\nSUMMARY:%s\r\nDTSTART:%s\r\n%sEND:VEVENT\r\n" % (name, name, start, extra)


def dates(ics, start, days):
    return [s.date().isoformat() for s, _e, _v in
            agenda.events_between(agenda.parse_ics(ics), start, start + timedelta(days=days))]


class BadEventTests(unittest.TestCase):
    def names(self, ics):
        midnight = NOW.replace(hour=0)
        return [v.summary for _s, _e, v in agenda.events_between(agenda.parse_ics(ics), midnight, midnight + timedelta(days=1))]

    def test_one_impossible_event_does_not_hide_the_others(self):
        good = event("good", "20261228T100000")
        for bad in ("RRULE:FREQ=DAILY;INTERVAL=99999999999\r\n", "RRULE:FREQ=YEARLY;INTERVAL=99999999999\r\n",
                    "RRULE:FREQ=DAILY;INTERVAL=\u00b2\r\n", "RRULE:FREQ=DAILY;COUNT=\u00b2\r\n",
                    "DURATION:P99999999999W\r\n", "RRULE:FREQ=DAILY;UNTIL=99991231\r\n",
                    "RRULE:FREQ=MONTHLY;INTERVAL=999999\r\n", "DTEND:99991231T000000\r\nRRULE:FREQ=DAILY\r\n"):
            self.assertIn("good", self.names(event("bad", "20200106T080000", bad) + good), bad)

    def test_a_rule_that_never_ends_is_shown(self):
        self.assertEqual(self.names(event("a", "20200106T080000", "RRULE:FREQ=DAILY;UNTIL=99991231\r\n")), ["a"])

    def test_windows_cannot_convert_times_before_1970(self):
        class WindowsDatetime(datetime):            # what CPython does on Windows: localtime fails below zero
            def astimezone(self, tz=None):
                if tz is None and self.replace(tzinfo=timezone.utc).timestamp() < 0:
                    raise OSError(22, "Invalid argument")
                return super().astimezone(tz)

        with mock.patch.object(agenda, "datetime", WindowsDatetime):
            events = agenda.parse_ics(event("birthday", "19650228T120000Z", "RRULE:FREQ=YEARLY\r\n") + event("good", "20261228T100000"))
        self.assertEqual([e.summary for e in events], ["birthday", "good"])


class RepeatTests(unittest.TestCase):
    def test_daily_event_from_long_ago_is_still_there(self):
        self.assertEqual(dates(event("a", "20100106T080000", "RRULE:FREQ=DAILY\r\n"), NOW.replace(hour=0), 2), ["2026-12-28", "2026-12-29"])

    def test_skipping_old_dates_changes_nothing(self):
        for rule in ("FREQ=DAILY;INTERVAL=3", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SA", "FREQ=MONTHLY;INTERVAL=5", "FREQ=YEARLY;INTERVAL=2",
                     "FREQ=MONTHLY;BYMONTHDAY=-1", "FREQ=DAILY;BYDAY=MO,TU"):
            e = agenda.parse_ics(event("a", "20190131T080000", "RRULE:" + rule + "\r\n"))[0]
            for start in (datetime(2019, 1, 1), datetime(2020, 2, 20), datetime(2026, 1, 30)):
                end = start + timedelta(days=400)
                every = [d for d in agenda._candidates(e) if d >= e.start and start < d + timedelta(minutes=1) and d < end]
                self.assertEqual([s for s, _ in agenda.occurrences(e, start, end)], every, (rule, start))

    def test_nth_weekday_of_the_month(self):
        start = datetime(2026, 10, 1)
        cases = {"20260824T090000|FREQ=MONTHLY;BYDAY=4MO": ["2026-10-26", "2026-11-23", "2026-12-28"],
                 "20260828T090000|FREQ=MONTHLY;BYDAY=-1FR": ["2026-10-30", "2026-11-27", "2026-12-25"],
                 "20260831T090000|FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1": ["2026-10-30", "2026-11-30", "2026-12-31"],
                 "20260831T090000|FREQ=MONTHLY;BYMONTHDAY=-1": ["2026-10-31", "2026-11-30", "2026-12-31"],
                 "20201126T090000|FREQ=YEARLY;BYMONTH=11;BYDAY=4TH": ["2026-11-26"]}
        for case, expected in cases.items():
            when, rule = case.split("|")
            self.assertEqual(dates(event("a", when, "RRULE:" + rule + "\r\n"), start, 92), expected, rule)

    def test_many_old_repeating_events_are_quick(self):
        with mock.patch.object(agenda, "_days_in_month", wraps=agenda._days_in_month):
            events = agenda.parse_ics("".join(event(str(i), "20150105T080000", "RRULE:FREQ=DAILY\r\n") for i in range(5)))
            for e in events:
                visited = list(agenda._candidates(e, NOW))
                self.assertLess((NOW - visited[0]).days, 3)


class SavingTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        patch = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.dir.name})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_busy_settings_file_does_not_lose_calendars(self):
        agenda.add_link("https://example.com/one.ics", "One")
        with mock.patch.object(safe_files, "PAUSE", 0), mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "busy")):
            with self.assertRaises(OSError):
                agenda.add_link("https://example.com/two.ics", "Two")
        self.assertEqual([s.name for s in agenda.load_sources()], ["One"])

    def test_saving_is_all_or_nothing(self):
        agenda.add_link("https://example.com/one.ics", "One")
        with mock.patch.object(safe_files, "PAUSE", 0), mock.patch.object(safe_files.os, "replace", side_effect=PermissionError(13, "busy")):
            with self.assertRaises(OSError):
                agenda.add_link("https://example.com/two.ics", "Two")
        self.assertEqual([s.name for s in agenda.load_sources()], ["One"])

    def test_one_calendar_that_cannot_be_saved_does_not_stop_the_others(self):
        one = agenda.add_link("https://example.com/one.ics", "One")
        agenda.add_link("https://example.com/two.ics", "Two")
        real = safe_files.replace

        def busy(source, target):
            if str(target) == str(agenda.cache_path(one.id)):
                raise PermissionError(13, "busy")
            real(source, target)

        with mock.patch.object(agenda, "download", return_value=b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"), \
                mock.patch.object(safe_files, "replace", busy):
            results = agenda.sync_all()
        self.assertEqual([(name, ok) for name, ok, _ in results], [("One", False), ("Two", True)])

    def test_two_calendars_are_both_kept_in_memory(self):
        paths = []
        for name in ("a", "b"):
            path = Path(self.dir.name) / (name + ".ics")
            path.write_text("BEGIN:VCALENDAR\r\n" + event(name, "20261228T100000") + "END:VCALENDAR\r\n")
            paths.append(str(path))
        agenda._cache.clear()
        with mock.patch.object(agenda, "parse_ics", wraps=agenda.parse_ics) as parsed:
            for _ in range(3):
                for path in paths:
                    agenda.load_events(path)
        self.assertEqual(parsed.call_count, 2)


if __name__ == "__main__":
    unittest.main()
