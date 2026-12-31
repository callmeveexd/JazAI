"""The .zim search, the how-to requests and the checked download. Uses a small archive made here; no network."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.core import guide_lookup, zim_library
from app.core.knowledge_library import KnowledgeLibrary

try:
    from libzim.writer import Creator, Hint, Item, StringProvider
except ImportError:
    Creator = None


def make_zim(path):
    class Page(Item):
        def __init__(self, name, title, body):
            super().__init__()
            self.name, self.title, self.body = name, title, body

        def get_path(self):
            return self.name

        def get_title(self):
            return self.title

        def get_mimetype(self):
            return "text/html"

        def get_contentprovider(self):
            return StringProvider("<html><body><h1>%s</h1><p>%s</p><script>bad()</script></body></html>" % (self.title, self.body))

        def get_hints(self):
            return {Hint.FRONT_ARTICLE: True}

    with Creator(path).config_indexing(True, "eng") as creator:
        creator.add_item(Page("fire", "Starting a survival fire",
                              "Gather dry tinder, then kindling, then fuel. Keep the wood dry before you light the fire. " * 3))
        creator.add_item(Page("knots", "Useful knots", "The bowline makes a loop that does not slip under load. " * 3))


class ParseTests(unittest.TestCase):
    def test_requests(self):
        cases = {"pull up a guide how to start a fire": ("guide", "start a fire"),
                 "put together a survival fire guide": ("guide", "survival fire guide"),
                 "find a zim for first aid": ("catalog", "first aid"),
                 "can you grab ifix-it english kiwix zim": ("catalog", "ifix-it english"),
                 "download the ifixit zim": ("catalog", "ifixit"),
                 "search my zim files for knots": ("guide", "knots"),
                 "how do I get the zim importer?": ("importer", "")}
        for said, (kind, query) in cases.items():
            with self.subTest(said=said):
                found = guide_lookup.parse(said)
                self.assertEqual((found.kind, found.query), (kind, query))

    def test_how_to_needs_your_own_files_and_leaves_chat_alone(self):
        with mock.patch.object(zim_library, "archives", return_value=[]):
            self.assertIsNone(guide_lookup.parse("how do I start a fire"))
        with mock.patch.object(zim_library, "archives", return_value=[Path("a.zim")]):
            self.assertEqual(guide_lookup.parse("how do I start a fire").kind, "guide")
            self.assertIsNone(guide_lookup.parse("how do I make you talk faster"))
            self.assertIsNone(guide_lookup.parse("how are you today"))

    def test_spoken_wordings_and_things_that_are_not_requests(self):
        for said, query in {"grab the ifixit zim for me": "ifixit", "download wikipedia zim please": "wikipedia",
                            "Grab the iFixit zim, please.": "ifixit", "hey jazai grab ifixit english zim": "ifixit english",
                            "go get the ifixit zim": "ifixit", "ok now download the ifixit zim": "ifixit",
                            "i want the ifixit zim": "ifixit", "download ifixit zim in english": "ifixit english",
                            "download zim ifixit": None, "get me the kiwix zim for ifixit": "ifixit",
                            "grab ifixit from kiwix": "ifixit"}.items():
            if query is not None:
                with self.subTest(said=said):
                    self.assertEqual(guide_lookup.parse(said).query, query)
        for said in ("download the zim", "get a zim", "get my zim", "get the latest zim", "download the kiwix zim"):
            self.assertEqual(guide_lookup.parse(said).kind, "which", said)
        with mock.patch.object(zim_library, "archives", return_value=[Path("a.zim")]):
            for said in ("get all files in the folder and make a zim", "download a python script that extracts a zim",
                         "find files ending in .zim", "get rid of the ifixit zim", "how do i remove the last commit in git",
                         "how to replace text in a string", "how can i patch things up with my friend"):
                found = guide_lookup.parse(said)
                self.assertTrue(found is None, (said, found))
        self.assertEqual(zim_library.split_language("french cooking"), ("french cooking", ""))
        self.assertEqual(zim_library.split_language("wikipedia in spanish"), ("wikipedia", "spa"))
        self.assertIsNone(zim_library.best_item([{"title": "Cats", "name": "cats.zim"}], "ifixit"))

    def test_language_and_best_match(self):
        self.assertEqual(zim_library.split_language("ifix-it english"), ("ifix-it", "eng"))
        items = [{"title": "Wiki", "name": "wiki.zim"}, {"title": "iFixit in English", "name": "ifixit_en.zim"}]
        self.assertEqual(zim_library.best_item(items, "ifix-it english")["name"], "ifixit_en.zim")

    def test_keywords(self):
        self.assertEqual(guide_lookup.keywords("how to put together a survival fire"), "survival fire")


@unittest.skipIf(Creator is None, "libzim is not installed")
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        make_zim(self.folder / "test.zim")
        patch = mock.patch.object(zim_library, "FOLDER", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_answer_quotes_the_article_and_names_the_file(self):
        found = guide_lookup.answer("start a survival fire", KnowledgeLibrary(self.folder / "k.sqlite3"))
        self.assertIn("Gather dry tinder", found.text)
        self.assertIn("test.zim", found.text)
        self.assertNotIn("bad()", found.body)

    def test_nothing_found_offers_the_catalog_and_downloads_nothing(self):
        with mock.patch.object(zim_library, "download", side_effect=AssertionError("no")):
            found = guide_lookup.answer("quantum entanglement", KnowledgeLibrary(self.folder / "k.sqlite3"))
        self.assertIn("find a zim for quantum entanglement", found.text)
        self.assertEqual(found.body, "")


class Reply:
    def __init__(self, data=b"", text="", status=200, location=""):
        self.data, self.text, self.status_code, self.headers = data, text, status, {"Location": location}

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *ignored):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, _size):
        yield self.data


class DownloadTests(unittest.TestCase):
    ITEM = {"name": "a.zim", "url": "https://download.kiwix.org/zim/a.zim", "size": 4, "title": "A", "summary": ""}

    def get(self, checksum, mirror="https://mirror.example/a.zim", seen=None):
        def get(url, **_kw):
            if seen is not None:
                seen.append(url)
            if url.endswith(".sha256"):
                return Reply(text=checksum + "  a.zim")
            if url == self.ITEM["url"]:
                return Reply(status=302, location=mirror)
            return Reply(b"data")
        return get

    def test_only_a_matching_file_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(zim_library.ZimError):
                zim_library.download(self.ITEM, folder=folder, get=self.get("0" * 64))
            self.assertEqual(list(Path(folder).iterdir()), [])
            good = self.get(hashlib.sha256(b"data").hexdigest())
            self.assertEqual(zim_library.download(self.ITEM, folder=folder, get=good).read_bytes(), b"data")

    def test_a_plain_http_mirror_is_asked_over_https(self):
        seen = []
        with tempfile.TemporaryDirectory() as folder:
            zim_library.download(self.ITEM, folder=folder, get=self.get(hashlib.sha256(b"data").hexdigest(),
                                                                         "http://mirror.example/a.zim", seen))
        self.assertEqual(seen[-1], "https://mirror.example/a.zim")

    def test_cancel_and_strange_redirect_leave_nothing(self):
        digest = hashlib.sha256(b"data").hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            for kwargs in ({"stopped": lambda: True, "get": self.get(digest)},
                           {"get": self.get(digest, "file:///etc/passwd")}):
                with self.assertRaises(zim_library.ZimError):
                    zim_library.download(self.ITEM, folder=folder, **kwargs)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_catalog_links_must_be_kiwix_https(self):
        def entry(href):
            return {"title": "T", "downloads": [{"href": href, "length": "5"}]}
        good = zim_library.catalog_item(entry("https://download.kiwix.org/zim/x/a_2026-01.zim.meta4"))
        self.assertEqual((good["name"], good["size"]), ("a_2026-01.zim", 5))
        balanced = zim_library.catalog_item(entry("https://lb.download.kiwix.org/zim/ifixit/ifixit_en_all_2026-12.zim"))
        self.assertEqual(balanced["name"], "ifixit_en_all_2026-12.zim")
        for bad in ("http://download.kiwix.org/a.zim", "https://evil.example/a.zim", "https://download.kiwix.org/..zim",
                    "https://download.kiwix.org/a.exe"):
            self.assertIsNone(zim_library.catalog_item(entry(bad)), bad)


if __name__ == "__main__":
    unittest.main()
