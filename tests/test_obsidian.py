import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core import obsidian
from app.core.knowledge_library import KnowledgeLibrary


def write(root, name, text, mtime=None):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


class VaultCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = Path(self.tmp.name) / "My Vault"
        self.vault.mkdir()
        self.lib = KnowledgeLibrary(Path(self.tmp.name) / "k.sqlite3")

    def run_import(self, seen=None, exclude=obsidian.DEFAULT_EXCLUDE):
        return obsidian.import_vault(self.lib, self.vault, exclude, seen)

    def titles(self):
        with self.lib._session() as db:
            return sorted(r["title"] for r in db.execute("SELECT title FROM documents"))


class ReadingRules(VaultCase):
    def test_only_markdown_notes_are_read(self):
        write(self.vault, "a.md", "Alpha note")
        write(self.vault, "b.txt", "not a note")
        write(self.vault, "pic.png", "x")
        stats, seen = self.run_import()
        self.assertEqual(stats["notes"], 1)
        self.assertEqual(list(seen), ["a.md"])

    def test_hidden_and_excluded_folders_are_skipped(self):
        write(self.vault, ".obsidian/workspace.md", "settings")
        write(self.vault, ".trash/old.md", "deleted")
        write(self.vault, "JazAI/written by jazai.md", "mine")
        write(self.vault, "Private/diary.md", "secret")
        write(self.vault, "Notes/ok.md", "fine")
        _stats, seen = self.run_import(exclude=("JazAI", "private"))
        self.assertEqual(sorted(seen), ["Notes/ok.md"])

    def test_nested_exclude_path(self):
        write(self.vault, "Work/Taxes/t.md", "taxes")
        write(self.vault, "Work/Plans/p.md", "plans")
        _s, seen = self.run_import(exclude=("work/taxes",))
        self.assertEqual(sorted(seen), ["Work/Plans/p.md"])

    def test_big_files_are_skipped(self):
        write(self.vault, "big.md", "x" * (obsidian.MAX_NOTE_BYTES + 1))
        write(self.vault, "small.md", "small")
        _s, seen = self.run_import()
        self.assertEqual(list(seen), ["small.md"])

    def test_link_pointing_outside_the_vault_is_skipped(self):
        outside = write(self.tmp.name, "outside/secret.md", "outside text")
        link = self.vault / "link.md"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        write(self.vault, "in.md", "inside")
        _s, seen = self.run_import()
        self.assertEqual(list(seen), ["in.md"])

    def test_missing_vault_is_an_error(self):
        with self.assertRaises(ValueError):
            obsidian.import_vault(self.lib, Path(self.tmp.name) / "nope")

    def test_vault_is_never_written(self):
        write(self.vault, "a.md", "# T\ntext")
        before = {p: (p.stat().st_mtime, p.read_bytes()) for p in self.vault.rglob("*") if p.is_file()}
        self.run_import()
        after = {p: (p.stat().st_mtime, p.read_bytes()) for p in self.vault.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in self.vault.rglob("*")), ["a.md"])


class Cleaning(unittest.TestCase):
    def test_frontmatter_comments_embeds_and_links(self):
        raw = ("---\ntags: [x]\n---\nSee [[Other Note|the other]] and [[Plain]] and [[Page#Head]].\n"
               "![[diagram.png]] ![alt](pic.png) [site](https://e.test/a)\n%%hidden%% shown ^block1\n"
               "<!-- gone -->end")
        text = obsidian.clean_markdown(raw)
        self.assertNotIn("tags:", text)
        self.assertIn("the other", text)
        self.assertNotIn("[[", text)
        self.assertIn("Plain", text)
        self.assertIn("Page", text)
        self.assertNotIn("diagram.png", text)
        self.assertNotIn("pic.png", text)
        self.assertIn("site", text)
        self.assertNotIn("https://e.test", text)
        self.assertNotIn("hidden", text)
        self.assertNotIn("^block1", text)
        self.assertNotIn("gone", text)

    def test_split_by_heading(self):
        chunks = obsidian.chunk_note("Intro line\n# One\nfirst\n## Two\nsecond\n", "Note")
        self.assertEqual([c[0] for c in chunks], ["Note", "Note > One", "Note > Two"])
        self.assertEqual(chunks[2][1], "second")

    def test_long_section_is_split(self):
        body = "\n\n".join(["paragraph %d " % i + "w " * 400 for i in range(10)])
        chunks = obsidian.chunk_note("# Big\n" + body, "N")
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(text) <= obsidian.MAX_CHUNK for _t, text in chunks))

    def test_one_endless_line_is_split(self):
        chunks = obsidian.chunk_note("a" * 10000, "N")
        self.assertTrue(all(len(text) <= obsidian.MAX_CHUNK for _t, text in chunks))
        self.assertEqual(sum(len(t) for _x, t in chunks), 10000)

    def test_empty_note_gives_no_passages(self):
        self.assertEqual(obsidian.chunk_note("---\na: b\n---\n", "N"), [])


class Importing(VaultCase):
    def test_notes_are_searchable_and_unverified(self):
        write(self.vault, "Tea.md", "# Brewing\nGreen tea likes cooler water.")
        self.run_import()
        rows = self.lib.search("cooler water")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["verification_status"], "unverified")
        self.assertEqual(rows[0]["source_title"], "My Vault")
        self.assertEqual(rows[0]["title"], "Tea > Brewing")
        self.assertEqual(rows[0]["license"], "Your own notes")

    def test_unchanged_notes_are_not_read_again(self):
        write(self.vault, "a.md", "alpha", mtime=1_700_000_000)
        _s, seen = self.run_import()
        stats, _seen = self.run_import(seen)
        self.assertEqual((stats["changed"], stats["unchanged"]), (0, 1))

    def test_changed_note_replaces_its_old_passages(self):
        write(self.vault, "a.md", "# A\nold words\n# B\nmore old", mtime=1_700_000_000)
        _s, seen = self.run_import()
        self.assertEqual(len(self.titles()), 2)
        write(self.vault, "a.md", "# A\nnew words only", mtime=1_700_000_100)
        stats, _ = self.run_import(seen)
        self.assertEqual(stats["changed"], 1)
        self.assertEqual(self.titles(), ["a > A"])
        self.assertEqual(self.lib.search("old"), [])
        self.assertEqual(len(self.lib.search("new words")), 1)

    def test_deleted_note_is_removed_and_no_longer_found(self):
        write(self.vault, "a.md", "keep this", mtime=1_700_000_000)
        gone = write(self.vault, "b.md", "temporary zebra", mtime=1_700_000_000)
        _s, seen = self.run_import()
        gone.unlink()
        stats, seen2 = self.run_import(seen)
        self.assertEqual(stats["removed"], 1)
        self.assertEqual(list(seen2), ["a.md"])
        self.assertEqual(self.lib.search("zebra"), [])

    def test_adding_after_deleting_the_last_row_does_not_break_search_index(self):
        gone = write(self.vault, "b.md", "temporary zebra", mtime=1_700_000_000)
        _s, seen = self.run_import()
        gone.unlink()
        _s, seen = self.run_import(seen)
        write(self.vault, "c.md", "fresh giraffe", mtime=1_700_000_200)
        self.run_import(seen)
        self.assertEqual(len(self.lib.search("giraffe")), 1)
        self.assertEqual(self.lib.search("zebra"), [])

    def test_one_source_is_reused_between_syncs(self):
        write(self.vault, "a.md", "alpha", mtime=1_700_000_000)
        _s, seen = self.run_import()
        write(self.vault, "b.md", "beta", mtime=1_700_000_000)
        self.run_import(seen)
        self.assertEqual(self.lib.stats()["sources"], 1)

    def test_other_library_sources_are_untouched(self):
        other = self.lib.add_source("kiwix-zim", "Wikipedia", "", "CC", "")
        self.lib.add_document(other, "p1", "Moon", "The moon orbits the earth.")
        write(self.vault, "a.md", "alpha")
        self.run_import()
        removed = obsidian.forget_vault(self.lib)
        self.assertEqual(removed, 1)
        self.assertEqual(len(self.lib.search("moon orbits")), 1)
        self.assertEqual(self.lib.search("alpha"), [])
        self.assertEqual(self.lib.stats()["sources"], 1)

    def test_note_names_with_percent_and_underscore(self):
        write(self.vault, "100%_done.md", "first version", mtime=1_700_000_000)
        write(self.vault, "100X_done.md", "other note", mtime=1_700_000_000)
        _s, seen = self.run_import()
        write(self.vault, "100%_done.md", "second version", mtime=1_700_000_100)
        self.run_import(seen)
        self.assertEqual(len(self.lib.search("other")), 1)
        self.assertEqual(len(self.lib.search("second")), 1)
        self.assertEqual(self.lib.search("first"), [])


class Settings(unittest.TestCase):
    def test_round_trip_and_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                self.assertEqual(obsidian.load_settings()["exclude"], ["JazAI"])
                obsidian.save_settings({"vault": "C:/v", "exclude": [" A ", "", "B"], "seen": {"a.md": [1, 2]}, "last_sync": 5})
                loaded = obsidian.load_settings()
                self.assertEqual(loaded["vault"], "C:/v")
                self.assertEqual(loaded["exclude"], ["A", "B"])
                self.assertEqual(loaded["seen"], {"a.md": [1, 2]})

    def test_broken_file_falls_back(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                path = obsidian.config_file()
                path.parent.mkdir(parents=True)
                path.write_text("{not json", encoding="utf-8")
                self.assertEqual(obsidian.load_settings()["vault"], "")
                path.write_text(json.dumps({"vault": 5, "exclude": "x", "seen": []}), encoding="utf-8")
                loaded = obsidian.load_settings()
                self.assertEqual((loaded["vault"], loaded["exclude"], loaded["seen"]), ("", ["JazAI"], {}))

    def test_sync_due(self):
        self.assertFalse(obsidian.sync_due({"vault": "", "last_sync": 0}))
        self.assertTrue(obsidian.sync_due({"vault": "v", "last_sync": 0}, now=10_000))
        self.assertFalse(obsidian.sync_due({"vault": "v", "last_sync": 9_000}, now=10_000))

    def test_sync_uses_saved_settings_and_remembers_what_it_saw(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                vault = Path(folder) / "V"
                write(vault, "a.md", "alpha")
                lib = KnowledgeLibrary(Path(folder) / "k.sqlite3")
                self.assertIsNone(obsidian.sync(lib))
                obsidian.save_settings({"vault": str(vault), "exclude": ["JazAI"]})
                first = obsidian.sync(lib)
                second = obsidian.sync(lib)
                self.assertEqual(first["changed"], 1)
                self.assertEqual(second["unchanged"], 1)
                self.assertGreater(obsidian.load_settings()["last_sync"], 0)
                self.assertIn("1 notes read", obsidian.describe(first))


if __name__ == "__main__":
    unittest.main(verbosity=2)
