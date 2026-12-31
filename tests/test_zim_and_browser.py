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
    def __init__(self, data=b"", text="", url="https://download.kiwix.org/zim/a.zim", status=200):
        self.data, self.text, self.url, self.status_code, self.history = data, text, url, status, []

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

    def get(self, checksum, final="https://mirror.example/a.zim"):
        return lambda url, **_kw: Reply(text=checksum + "  a.zim") if url.endswith(".sha256") else Reply(b"data", url=final)

    def test_only_a_matching_file_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(zim_library.ZimError):
                zim_library.download(self.ITEM, folder=folder, get=self.get("0" * 64))
            self.assertEqual(list(Path(folder).iterdir()), [])
            good = self.get(hashlib.sha256(b"data").hexdigest())
            self.assertEqual(zim_library.download(self.ITEM, folder=folder, get=good).read_bytes(), b"data")

    def test_cancel_and_insecure_redirect_leave_nothing(self):
        digest = hashlib.sha256(b"data").hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            for kwargs in ({"stopped": lambda: True, "get": self.get(digest)},
                           {"get": self.get(digest, "http://mirror.example/a.zim")}):
                with self.assertRaises(zim_library.ZimError):
                    zim_library.download(self.ITEM, folder=folder, **kwargs)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_catalog_links_must_be_kiwix_https(self):
        def entry(href):
            return {"title": "T", "downloads": [{"href": href, "length": "5"}]}
        good = zim_library.catalog_item(entry("https://download.kiwix.org/zim/x/a_2026-01.zim.meta4"))
        self.assertEqual((good["name"], good["size"]), ("a_2026-01.zim", 5))
        for bad in ("http://download.kiwix.org/a.zim", "https://evil.example/a.zim", "https://download.kiwix.org/..zim",
                    "https://download.kiwix.org/a.exe"):
            self.assertIsNone(zim_library.catalog_item(entry(bad)), bad)


if __name__ == "__main__":
    unittest.main()
