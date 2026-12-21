import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import jazai_setup as js


def make_ctx(tmp, **kw):
    os.environ["LOCALAPPDATA"] = str(tmp / "Local")
    os.environ["HOME"] = str(tmp / "Home")
    os.environ["USERPROFILE"] = str(tmp / "Home")
    kw.setdefault("yes", True)
    ctx = js.Context(**kw)
    ctx.log = lambda text="": None
    return ctx


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()


class FetchTests(Base):
    def entry(self, data, name="thing.bin", digest=None):
        source = self.tmp / "src.bin"
        source.write_bytes(data)
        return {"url": source.as_uri(), "file": name, "sha256": sha(data) if digest is None else digest}

    def test_good_download_is_accepted(self):
        ctx = make_ctx(self.tmp)
        path = js.fetch(ctx, self.entry(b"hello", "ok-%d.bin" % os.getpid()))
        self.assertEqual(path.read_bytes(), b"hello")

    def test_wrong_checksum_is_refused_and_deleted(self):
        ctx = make_ctx(self.tmp)
        entry = self.entry(b"hello", "bad-%d.bin" % os.getpid(), digest="0" * 64)
        with self.assertRaises(js.SetupError):
            js.fetch(ctx, entry)
        self.assertFalse((Path(js.tempfile.gettempdir()) / "JazAI-Setup" / entry["file"]).exists())

    def test_missing_pin_is_refused(self):
        ctx = make_ctx(self.tmp)
        entry = self.entry(b"x")
        entry["sha256"] = ""
        with self.assertRaises(js.SetupError):
            js.fetch(ctx, entry)

    def test_offline_folder_is_used_and_verified(self):
        offline = self.tmp / "offline"
        offline.mkdir()
        (offline / "a.bin").write_bytes(b"local")
        ctx = make_ctx(self.tmp, offline_dir=offline)
        entry = {"url": "file:///nonexistent", "file": "a.bin", "sha256": sha(b"local")}
        self.assertEqual(js.fetch(ctx, entry), offline / "a.bin")
        entry["sha256"] = sha(b"other")
        with self.assertRaises(js.SetupError):
            js.fetch(ctx, entry)


class ArchiveTests(Base):
    def zip_with(self, files, name="JazAI-main"):
        archive = self.tmp / "a.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path, text in files.items():
                zf.writestr("%s/%s" % (name, path), text)
        return archive

    def test_path_traversal_is_rejected(self):
        archive = self.tmp / "evil.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("../escape.txt", "x")
        with self.assertRaises(js.SetupError):
            js.safe_extract(archive, self.tmp / "out")
        self.assertFalse((self.tmp / "escape.txt").exists())

    def test_install_and_update_keep_previous_version(self):
        ctx = make_ctx(self.tmp)
        files = {"src/app/ui/chat_app.py": "v1", "requirements.txt": "x"}
        js.install_app_from_zip(ctx, self.zip_with(files), self.tmp / "w1")
        self.assertEqual((ctx.paths.app / "src/app/ui/chat_app.py").read_text(), "v1")
        files["src/app/ui/chat_app.py"] = "v2"
        js.install_app_from_zip(ctx, self.zip_with(files), self.tmp / "w2")
        self.assertEqual((ctx.paths.app / "src/app/ui/chat_app.py").read_text(), "v2")
        self.assertEqual((ctx.paths.previous / "src/app/ui/chat_app.py").read_text(), "v1")

    def test_incomplete_download_changes_nothing(self):
        ctx = make_ctx(self.tmp)
        js.install_app_from_zip(ctx, self.zip_with({"src/app/ui/chat_app.py": "v1", "requirements.txt": "x"}), self.tmp / "w1")
        with self.assertRaises(js.SetupError):
            js.install_app_from_zip(ctx, self.zip_with({"README.md": "no app"}), self.tmp / "w2")
        self.assertEqual((ctx.paths.app / "src/app/ui/chat_app.py").read_text(), "v1")


class BackupUninstallTests(Base):
    def test_backup_and_restore_roundtrip(self):
        ctx = make_ctx(self.tmp)
        cfg = ctx.paths.data / "config"
        kb = ctx.paths.data / "data" / "knowledge"
        cfg.mkdir(parents=True)
        kb.mkdir(parents=True)
        (cfg / "model.json").write_text('{"model": "a"}')
        (kb / "knowledge.sqlite3").write_bytes(b"db")
        (ctx.paths.data / "logs").mkdir()
        (ctx.paths.data / "logs" / "x.log").write_text("log")
        archive = js.backup(ctx)
        names = zipfile.ZipFile(archive).namelist()
        self.assertIn("config/model.json", names)
        self.assertNotIn("logs/x.log", names)
        (cfg / "model.json").write_text('{"model": "changed"}')
        js.restore(ctx, archive)
        self.assertEqual((cfg / "model.json").read_text(), '{"model": "a"}')

    def test_uninstall_keeps_data_by_default(self):
        ctx = make_ctx(self.tmp)
        ctx.paths.root.mkdir(parents=True)
        (ctx.paths.root / "file").write_text("x")
        ctx.paths.data.mkdir(parents=True)
        (ctx.paths.data / "keep").write_text("mine")
        with mock.patch.object(js, "desktop_folder", return_value=self.tmp):
            js.uninstall(ctx)
        self.assertFalse(ctx.paths.root.exists())
        self.assertTrue((ctx.paths.data / "keep").exists())

    def test_uninstall_refuses_unexpected_folder(self):
        ctx = make_ctx(self.tmp)
        ctx.paths.root = self.tmp / "Documents"
        ctx.paths.root.mkdir()
        with self.assertRaises(js.SetupError):
            js.uninstall(ctx)
        self.assertTrue(ctx.paths.root.exists())

    def test_dry_run_uninstall_removes_nothing(self):
        ctx = make_ctx(self.tmp, dry_run=True)
        ctx.paths.root.mkdir(parents=True)
        with mock.patch.object(js, "desktop_folder", return_value=self.tmp):
            js.uninstall(ctx)
        self.assertTrue(ctx.paths.root.exists())


class LockTests(unittest.TestCase):
    def test_shipped_lock_is_valid(self):
        lock = js.load_lock()
        for name in ("python", "ollama", "node"):
            self.assertTrue(lock[name]["url"].startswith("https://"))
        self.assertEqual(len(lock["python"]["sha256"]), 64)
        self.assertEqual(len(lock["node"]["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
