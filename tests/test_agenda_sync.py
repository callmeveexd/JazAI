import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from app.core import agenda

NOW = datetime(2026, 12, 21, 8, 0)
SECRET = "https://calendar.example.com/ical/secret-token-123/basic.ics"
ICS = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nSUMMARY:Online meeting\nDTSTART:20261221T150000\nDTEND:20261221T160000\nEND:VEVENT\nEND:VCALENDAR\n"


def public(host, *a):
    return [(2, 1, 6, "", ("93.184.216.34", 0))]


def private(host, *a):
    return [(2, 1, 6, "", ("10.0.0.5", 0))]


class Reply:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code = status
        self.body = body
        self.headers = headers or {}

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i:i + size]

    def close(self):
        pass


def serving(*replies):
    queue = list(replies)
    seen = []

    def getter(url):
        seen.append(url)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    getter.seen = seen
    return getter


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = str(self.tmp)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self._dir.cleanup()

    def link(self):
        return agenda.add_link(SECRET, "Work")

    def today(self, target):
        query = agenda.parse("what's on my calendar today", NOW)
        return agenda.respond(query, NOW, target)


class LinkTests(Base):
    def test_webcal_becomes_https_and_other_schemes_are_refused(self):
        self.assertEqual(agenda.normalize_link("webcal://p01-caldav.icloud.com/published/2/abc"), "https://p01-caldav.icloud.com/published/2/abc")
        self.assertEqual(agenda.normalize_link("  " + SECRET + " "), SECRET)
        for bad in ("http://example.com/a.ics", "file:///C:/x.ics", "ftp://x/y", "javascript:alert(1)", "https://user:pw@example.com/a.ics", "nonsense", ""):
            with self.assertRaises(ValueError, msg=bad):
                agenda.normalize_link(bad)

    def test_sources_are_saved_and_listed(self):
        first = self.link()
        self.assertEqual(first.name, "Work")
        self.assertEqual([s.kind for s in agenda.load_sources()], ["url"])
        with self.assertRaises(ValueError):
            agenda.add_link(SECRET)
        agenda.save_file(str(self.tmp / "old.ics"))                  # the older single-file setting still works
        self.assertEqual([s.kind for s in agenda.load_sources()], ["file", "url"])
        agenda.add_file(str(self.tmp / "other.ics"))
        self.assertEqual(len(agenda.load_sources()), 3)
        agenda.save_file(str(self.tmp / "old.ics"))
        self.assertEqual(len(agenda.load_sources()), 3)             # saving the file does not erase the links

    def test_the_default_name_is_the_site_not_the_secret(self):
        source = agenda.add_link(SECRET)
        self.assertEqual(source.name, "calendar.example.com")


class SyncTests(Base):
    def test_a_good_link_is_downloaded_and_answers_questions(self):
        source = self.link()
        getter = serving(Reply(200, ICS.encode()))
        self.assertEqual(agenda.sync_source(source, getter, public, NOW), 1)
        self.assertEqual(getter.seen, [SECRET])
        self.assertIn("3:00 PM: Online meeting", self.today(agenda.load_sources()))
        line = agenda.source_status(source)
        self.assertIn("1 events", line)
        self.assertNotIn("secret", line)

    def test_html_instead_of_a_calendar_is_refused_and_the_old_copy_is_kept(self):
        source = self.link()
        agenda.sync_source(source, serving(Reply(200, ICS.encode())), public, NOW)
        with self.assertRaises(agenda.SyncError):
            agenda.sync_source(source, serving(Reply(200, b"<html>Please sign in</html>")), public, NOW)
        self.assertIn("Online meeting", self.today(agenda.load_sources()))
        status = agenda.source_status(source)
        self.assertIn("last sync failed", status)
        self.assertNotIn("secret", status)

    def test_errors_are_friendly_and_never_contain_the_link(self):
        source = self.link()
        for reply in (Reply(404), Reply(403), Reply(500), ConnectionError(SECRET)):
            with self.assertRaises(agenda.SyncError) as caught:
                agenda.sync_source(source, serving(reply), public, NOW)
            self.assertNotIn("secret-token", str(caught.exception))
        self.assertNotIn("secret-token", (self.tmp / "JazAI" / "config" / "calendar-status.json").read_text())

    def test_redirects_are_followed_but_checked(self):
        source = self.link()
        ok = serving(Reply(302, headers={"Location": "/moved/basic.ics"}), Reply(200, ICS.encode()))
        self.assertEqual(agenda.sync_source(source, ok, public, NOW), 1)
        self.assertEqual(ok.seen[1], "https://calendar.example.com/moved/basic.ics")
        for target in ("http://calendar.example.com/x.ics", "https://localhost/x.ics", "https://calendar.example.com:8443/x.ics"):
            with self.assertRaises(agenda.SyncError, msg=target):
                agenda.sync_source(source, serving(Reply(302, headers={"Location": target})), public, NOW)
        with self.assertRaises(agenda.SyncError):
            agenda.sync_source(source, serving(*[Reply(302, headers={"Location": "/again"})] * 8), public, NOW)

    def test_private_addresses_are_never_contacted(self):
        source = self.link()
        getter = serving(Reply(200, ICS.encode()))
        with self.assertRaises(agenda.SyncError):
            agenda.sync_source(source, getter, private, NOW)
        self.assertEqual(getter.seen, [])

    def test_a_huge_download_is_cut_off(self):
        source = self.link()
        with mock.patch.object(agenda, "MAX_BYTES", 50):
            with self.assertRaises(agenda.SyncError):
                agenda.sync_source(source, serving(Reply(200, ICS.encode() * 5)), public, NOW)

    def test_sync_all_never_raises_and_skips_files(self):
        self.link()
        agenda.add_file(str(self.tmp / "x.ics"))
        results = agenda.sync_all(getter=serving(Reply(404)), resolver=public)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0][1])

    def test_when_a_sync_is_due(self):
        self.assertFalse(agenda.sync_due())
        source = self.link()
        self.assertTrue(agenda.sync_due())
        agenda.sync_source(source, serving(Reply(200, ICS.encode())), public, datetime.now())
        self.assertFalse(agenda.sync_due())
        agenda.sync_source(source, serving(Reply(200, ICS.encode())), public, datetime.now() - timedelta(hours=2))
        self.assertTrue(agenda.sync_due())

    def test_removing_a_calendar_removes_its_copy(self):
        source = self.link()
        agenda.sync_source(source, serving(Reply(200, ICS.encode())), public, NOW)
        self.assertTrue(agenda.cache_path(source.id).is_file())
        agenda.remove_source(source.id)
        self.assertEqual(agenda.load_sources(), [])
        self.assertFalse(agenda.cache_path(source.id).exists())


class AnswerTests(Base):
    def test_several_calendars_are_merged(self):
        source = self.link()
        agenda.sync_source(source, serving(Reply(200, ICS.encode())), public, NOW)
        mine = self.tmp / "mine.ics"
        mine.write_text("BEGIN:VEVENT\nSUMMARY:Dentist\nDTSTART:20261221T100000\nEND:VEVENT\n", encoding="utf-8")
        agenda.add_file(str(mine))
        text = self.today(agenda.load_sources())
        self.assertIn("10:00 AM: Dentist", text)
        self.assertIn("3:00 PM: Online meeting", text)

    def test_an_unsynced_link_is_explained_and_does_not_hide_other_calendars(self):
        self.link()
        self.assertIn("has not synced yet", self.today(agenda.load_sources()))
        mine = self.tmp / "mine.ics"
        mine.write_text("BEGIN:VEVENT\nSUMMARY:Dentist\nDTSTART:20261221T100000\nEND:VEVENT\n", encoding="utf-8")
        agenda.add_file(str(mine))
        text = self.today(agenda.load_sources())
        self.assertIn("Dentist", text)
        self.assertIn("Could not use", text)

    def test_no_sources_means_set_up_instructions(self):
        self.assertIn("Settings > Internet Access > Calendar", self.today([]))
        self.assertIn("Settings > Internet Access > Calendar", self.today(""))


if __name__ == "__main__":
    unittest.main()
