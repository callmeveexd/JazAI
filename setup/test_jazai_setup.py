import hashlib
import os
import shutil
import subprocess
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
    os.environ["APPDATA"] = str(tmp / "Roaming")        # uninstall removes the "JazAI Setup" shortcut from the Start menu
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


def release_json(tag="v0.2.0", host="https://github.com/callmeveexd/JazAI/releases/download/v0.2.0/"):
    v = tag.lstrip("v")
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [
        {"name": "JazAI-%s.zip" % v, "browser_download_url": host + "JazAI-%s.zip" % v},
        {"name": "JazAI-%s.zip.sha256" % v, "browser_download_url": host + "JazAI-%s.zip.sha256" % v}]}


class ReleaseTests(Base):
    def test_release_entry(self):
        entry = js.release_entry_from_json(release_json(), "callmeveexd/JazAI")
        self.assertEqual(entry["version"], "0.2.0")
        self.assertTrue(entry["url"].endswith("JazAI-0.2.0.zip"))

    def test_bad_releases_are_ignored(self):
        repo = "callmeveexd/JazAI"
        self.assertIsNone(js.release_entry_from_json(release_json(host="https://evil.example/"), repo))
        self.assertIsNone(js.release_entry_from_json(release_json(tag="nightly"), repo))
        draft = release_json(); draft["draft"] = True
        self.assertIsNone(js.release_entry_from_json(draft, repo))
        missing = release_json(); missing["assets"].pop()
        self.assertIsNone(js.release_entry_from_json(missing, repo))

    def test_step_app_installs_the_pinned_release_and_verifies_it(self):
        files = {"JazAI-9.9.9/src/app/ui/chat_app.py": "new", "JazAI-9.9.9/requirements.txt": "x"}
        archive = self.tmp / "JazAI-9.9.9.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for name, text in files.items():
                zf.writestr(name, text)
        ctx = make_ctx(self.tmp)
        ctx.lock["app"] = {"repo": "r/r", "version": "9.9.9", "url": archive.as_uri(),
                           "file": "pinned-%d.zip" % os.getpid(), "sha256": sha(archive.read_bytes())}
        js.step_app(ctx)
        self.assertEqual((ctx.paths.app / "src/app/ui/chat_app.py").read_text(), "new")

    def test_step_app_refuses_a_tampered_release(self):
        archive = self.tmp / "t.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("JazAI-9.9.9/src/app/ui/chat_app.py", "evil")
        ctx = make_ctx(self.tmp)
        ctx.lock["app"] = {"repo": "r/r", "version": "9.9.9", "url": archive.as_uri(),
                           "file": "tamper-%d.zip" % os.getpid(), "sha256": "0" * 64}
        with self.assertRaises(js.SetupError):
            js.step_app(ctx)
        self.assertFalse(ctx.paths.app.exists())

    def test_update_uses_the_newest_release_when_found(self):
        ctx = make_ctx(self.tmp)
        ctx.refresh_app = True
        ctx.paths.app.mkdir(parents=True)
        (ctx.paths.app / "src/app/ui").mkdir(parents=True)
        (ctx.paths.app / "src/app/ui/chat_app.py").write_text("old")
        archive = self.tmp / "n.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("JazAI-0.2.0/src/app/ui/chat_app.py", "newer")
            zf.writestr("JazAI-0.2.0/requirements.txt", "x")
        entry = {"version": "0.2.0", "url": archive.as_uri(), "file": "n-%d.zip" % os.getpid(), "sha256": sha(archive.read_bytes())}
        with mock.patch.object(js, "latest_release_entry", return_value=entry):
            js.step_app(ctx)
        self.assertEqual((ctx.paths.app / "src/app/ui/chat_app.py").read_text(), "newer")
        self.assertEqual((ctx.paths.previous / "src/app/ui/chat_app.py").read_text(), "old")


class VoiceStepTests(Base):
    def app_with_voice(self, ctx):
        (ctx.paths.app / "voice").mkdir(parents=True)
        (ctx.paths.app / "voice" / "jazai_voice_helper.py").write_text("")
        (ctx.paths.app / "voice" / "requirements.txt").write_text("")

    def test_skipped_with_no_voice_flag(self):
        ctx = make_ctx(self.tmp, no_voice=True)
        with mock.patch.object(js, "run") as run:
            js.step_voice(ctx)
        run.assert_not_called()

    def finished_voice(self, ctx):
        models = ctx.paths.data / "voice" / "models"
        venv = ctx.paths.data / "voice" / "venv"
        hearing = self.tmp / "hub" / "models--Systran--faster-whisper-base.en" / "snapshots" / "abc"
        files = {"tts": models / "kokoro-v1.0.onnx", "voices": models / "voices-v1.0.bin", "python": venv / "Scripts" / "python.exe",
                 "pip": venv / "Lib" / "site-packages" / "pip" / "__init__.py", "hearing": hearing / "model.bin"}
        for path in files.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
        patch = mock.patch.dict(os.environ, {"HF_HUB_CACHE": str(self.tmp / "hub")})
        patch.start()
        self.addCleanup(patch.stop)
        return files

    def test_already_set_up(self):
        ctx = make_ctx(self.tmp)
        self.finished_voice(ctx)
        with mock.patch.object(js, "run") as run:
            js.step_voice(ctx)
        run.assert_not_called()

    def test_repair_finishes_a_voice_that_is_only_partly_there(self):
        for missing in ("hearing", "pip"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as folder:
                self.tmp = Path(folder)
                ctx = make_ctx(self.tmp)
                self.app_with_voice(ctx)
                gone = self.finished_voice(ctx)[missing]
                gone.unlink()
                if missing == "pip":
                    gone.parent.rmdir()
                with mock.patch.object(js, "find_voice_python", return_value="C:/py313/python.exe"), mock.patch.object(js, "run") as run:
                    js.step_voice(ctx)
                commands = [call.args[1] for call in run.call_args_list]
                self.assertEqual(any(c[1:3] == ["-m", "venv"] for c in commands), missing == "pip")
                self.assertEqual(commands[-1][-1], "--setup")

    def test_builds_the_voice_environment(self):
        ctx = make_ctx(self.tmp)
        self.app_with_voice(ctx)
        with mock.patch.object(js, "find_voice_python", return_value="C:/py313/python.exe"), mock.patch.object(js, "run") as run:
            js.step_voice(ctx)
        commands = [call.args[1] for call in run.call_args_list]
        self.assertEqual(commands[0][1:3], ["-m", "venv"])
        self.assertIn("-r", commands[1])
        self.assertEqual(commands[2][-1], "--setup")

    def test_voice_failure_never_breaks_the_install(self):
        ctx = make_ctx(self.tmp)
        self.app_with_voice(ctx)
        with mock.patch.object(js, "find_voice_python", return_value=None), mock.patch.object(js.shutil, "which", return_value=None), \
                mock.patch.object(js, "fetch", side_effect=OSError("offline")), mock.patch.object(js, "run") as run:
            js.step_voice(ctx)  # must not raise, and must not download or run anything real
        run.assert_not_called()
        with mock.patch.object(js, "find_voice_python", return_value="p"), mock.patch.object(js, "run", side_effect=js.SetupError("pip failed")):
            js.step_voice(ctx)

    def test_a_dropped_connection_never_breaks_the_install(self):
        ctx = make_ctx(self.tmp)
        self.app_with_voice(ctx)
        with mock.patch.object(js, "find_voice_python", return_value=None), \
                mock.patch.object(js, "fetch", side_effect=TimeoutError("timed out")), mock.patch.object(js, "run") as run:
            js.step_voice(ctx)  # must not raise
        run.assert_not_called()

    def test_old_app_without_voice_is_skipped(self):
        ctx = make_ctx(self.tmp)
        with mock.patch.object(js, "run") as run:
            js.step_voice(ctx)
        run.assert_not_called()


def rename_once(source, target, seconds=0):
    """js.rename_with_retry without the wait for a refusal made up by blocked(). A real one from Windows (it has a
    winerror; a virus scanner reading the new files) is still waited for."""
    try:
        source.rename(target)
    except OSError as error:
        if not getattr(error, "winerror", None):
            raise
        real_rename_with_retry(source, target)


real_rename_with_retry = js.rename_with_retry


def blocked(*names):
    """Path.rename as Windows does it while a program is running inside one of these folders."""
    real = Path.rename
    def rename(self, target):
        if self.name in names:
            raise PermissionError(13, "Access is denied", str(self))
        return real(self, target)
    return mock.patch.object(Path, "rename", rename)


class WindowsProblemTests(Base):
    APP = {"src/app/ui/chat_app.py": "x", "requirements.txt": "x"}

    def zip_with(self, version, text):
        archive = self.tmp / ("JazAI-%s.zip" % version)
        with zipfile.ZipFile(archive, "w") as zf:
            for name, body in {**self.APP, "src/app/ui/chat_app.py": text, "VERSION": version}.items():
                zf.writestr("JazAI-%s/%s" % (version, name), body)
        return archive

    def installed(self, version, **kw):
        ctx = make_ctx(self.tmp, **kw)
        js.install_app_from_zip(ctx, self.zip_with(version, version), self.tmp / ("w" + version))
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(js, "rename_with_retry", rename_once).start()
        return ctx

    def pin(self, ctx, version):
        archive = self.zip_with(version, version)
        ctx.lock["app"] = {"repo": "r/r", "version": version, "url": archive.as_uri(), "file": "w-%s-%d.zip" % (version, os.getpid()),
                           "sha256": sha(archive.read_bytes())}

    def text(self, folder):
        return (folder / "src/app/ui/chat_app.py").read_text()

    def test_update_while_jazai_is_open_changes_nothing_and_says_why(self):
        ctx = self.installed("0.1.10")
        ctx.paths.previous.mkdir()
        (ctx.paths.previous / "keep").write_text("x")
        with blocked("app"), self.assertRaisesRegex(js.SetupError, "in use"):
            js.install_app_from_zip(ctx, self.zip_with("0.1.12", "0.1.12"), self.tmp / "w")
        self.assertEqual(self.text(ctx.paths.app), "0.1.10")
        self.assertTrue((ctx.paths.previous / "keep").exists())

    def test_update_under_an_open_window_is_refused(self):
        """JazAI 0.1.12 no longer keeps the app folder busy, so Windows itself does not refuse any more."""
        ctx = self.installed("0.1.12")
        self.pin(ctx, "0.1.13")
        name = "JazAI-" + hashlib.sha256(str(ctx.paths.data).lower().encode("utf-8")).hexdigest()[:16]
        with mock.patch.object(js, "open_pipes", lambda: ["other", name], create=True):
            with self.assertRaisesRegex(js.SetupError, "JazAI is open"):
                js.step_app(ctx)
            with self.assertRaisesRegex(js.SetupError, "JazAI is open"):
                js.install_app_from_zip(ctx, self.zip_with("0.1.13", "0.1.13"), self.tmp / "w")
        self.assertEqual(self.text(ctx.paths.app), "0.1.12")
        js.step_app(ctx)
        self.assertEqual(self.text(ctx.paths.app), "0.1.13")

    def leftover_script(self, ctx):
        with mock.patch.object(js.os, "name", "nt"), mock.patch.object(js.subprocess, "run") as run:
            js.stop_leftover_voice_helper(ctx)
        return run.call_args[0][0][-1]

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "needs PowerShell")
    def test_a_leftover_voice_helper_is_stopped_but_not_while_jazai_is_open(self):
        ctx = self.installed("0.1.11")
        ctx.paths.app = Path("C:/Users/J\u00fcrgen O'Brien/JazAI/app")
        voice, chat = ctx.paths.app / "voice" / "jazai_voice_helper.py", ctx.paths.app / "src" / "app" / "ui" / "chat_app.py"
        fake = ("function Get-CimInstance { %s }; function Stop-Process { param($Id, [switch]$Force, $ErrorAction) \"stop $Id\" }; ")
        def stopped(*commands):
            rows = "; ".join("[pscustomobject]@{ProcessId=%d;CommandLine=%s}" % (n, "'%s'" % js.ps_quote(c) if c else "$null")
                             for n, c in enumerate(commands, 1))
            out = subprocess.run([shutil.which("pwsh") or "powershell", "-NoProfile", "-Command", fake % rows + self.leftover_script(ctx)],
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, out.stderr)     # Windows PowerShell may write progress there: not an error
            return out.stdout.split()
        helper = '"pythonw.exe" "%s" --voice bf_emma' % str(voice).upper()
        self.assertEqual(stopped(helper, None, "python.exe other.py", helper), ["stop", "1", "stop", "4"])
        self.assertEqual(stopped(helper, 'pythonw.exe "%s"' % chat), [])

    def test_new_files_held_by_a_virus_scanner_put_the_old_version_back(self):
        ctx = self.installed("0.1.10")
        with blocked("app.new"), self.assertRaisesRegex(js.SetupError, "put back"):
            js.install_app_from_zip(ctx, self.zip_with("0.1.12", "0.1.12"), self.tmp / "w")
        self.assertEqual(self.text(ctx.paths.app), "0.1.10")

    def test_running_a_newer_setup_updates_an_older_install(self):
        ctx = self.installed("0.1.9")
        self.pin(ctx, "0.1.12")
        js.step_app(ctx)
        self.assertEqual((self.text(ctx.paths.app), self.text(ctx.paths.previous)), ("0.1.12", "0.1.9"))

    def test_an_older_setup_or_repair_leaves_the_version_alone(self):
        ctx = self.installed("0.1.12")
        self.pin(ctx, "0.1.10")
        js.step_app(ctx)
        self.assertEqual(self.text(ctx.paths.app), "0.1.12")
        self.pin(ctx, "0.1.13")
        ctx.repairing = True
        js.step_app(ctx)
        self.assertEqual(self.text(ctx.paths.app), "0.1.12")

    def test_update_without_github_never_goes_back_a_version(self):
        ctx = self.installed("0.1.11")
        self.pin(ctx, "0.1.10")
        ctx.refresh_app = True
        with mock.patch.object(js.urllib.request, "urlopen", side_effect=OSError("HTTP Error 403: rate limit exceeded")):
            js.step_app(ctx)
        self.assertEqual(self.text(ctx.paths.app), "0.1.11")

    def test_updating_to_the_same_version_keeps_the_rollback_copy(self):
        ctx = self.installed("0.1.11")
        js.install_app_from_zip(ctx, self.zip_with("0.1.12", "0.1.12"), self.tmp / "a")
        js.install_app_from_zip(ctx, self.zip_with("0.1.12", "again"), self.tmp / "b")
        self.assertEqual((self.text(ctx.paths.app), self.text(ctx.paths.previous)), ("again", "0.1.11"))

    def test_repair_after_a_power_cut_between_the_two_moves(self):
        for name in ("app.previous", "app.swap"):       # 0.1.11 and older move to app.previous, 0.1.12 to app.swap
            ctx = make_ctx(self.tmp / name)
            js.install_app_from_zip(ctx, self.zip_with("0.1.11", "0.1.11"), self.tmp / name / "w")
            js.rename_with_retry(ctx.paths.app, ctx.paths.root / name)
            with mock.patch.object(js, "fetch", side_effect=AssertionError("must work without the internet")):
                ctx.repairing = True
                js.step_app(ctx)
            self.assertEqual(self.text(ctx.paths.app), "0.1.11")

    def test_no_internet_is_explained(self):
        ctx = make_ctx(self.tmp)
        entry = {"url": "https://github.com/x", "file": "none-%d.bin" % os.getpid(), "sha256": "0" * 64}
        for error in (js.urllib.error.URLError("getaddrinfo failed"), js.http.client.IncompleteRead(b"")):
            with mock.patch.object(js.urllib.request, "urlopen", side_effect=error), self.assertRaisesRegex(js.SetupError, "internet"):
                js.fetch(ctx, entry)

    def test_damaged_backup_and_locked_file_do_not_end_in_a_traceback(self):
        make_ctx(self.tmp)
        bad = self.tmp / "bad.zip"
        bad.write_bytes(b"not a zip")
        self.assertEqual(js.main(["restore", "--yes", "--file", str(bad)]), 1)
        with mock.patch.dict(js.ACTIONS, {"backup": mock.Mock(side_effect=PermissionError("in use"))}):
            self.assertEqual(js.main(["backup"]), 1)

    def test_a_finished_install_needs_little_disk_space(self):
        ctx = make_ctx(self.tmp)
        usage = mock.Mock(free=9 * 1024 ** 3)
        with mock.patch.object(js.shutil, "disk_usage", return_value=usage):
            with self.assertRaises(js.SetupError):
                js.step_system(ctx)
            for path in (ctx.paths.venv_python, ctx.paths.app / "VERSION"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("")
            js.step_system(ctx)

    def test_repair_in_use_or_without_internet_keeps_the_environment(self):
        ctx = self.installed("0.1.11")
        ctx.paths.venv_python.parent.mkdir(parents=True)
        ctx.paths.venv_python.write_text("works")
        ctx.rebuild_venv = True
        with blocked("venv"), self.assertRaisesRegex(js.SetupError, "in use"):
            js.step_venv(ctx)
        self.assertEqual(ctx.paths.venv_python.read_text(), "works")

        def no_internet(ctx, command, **kw):
            ctx.paths.venv_python.parent.mkdir(parents=True, exist_ok=True)
            ctx.paths.venv_python.write_text("half built")
            if "pip" in command:
                raise js.SetupError("pip failed")
        with mock.patch.object(js, "run", no_internet), self.assertRaises(js.SetupError):
            js.step_venv(ctx)
        self.assertEqual(ctx.paths.venv_python.read_text(), "works")

    def test_repair_and_update_leave_an_open_jazai_alone(self):
        ctx = self.installed("0.1.12")
        ctx.paths.venv_python.parent.mkdir(parents=True)
        ctx.paths.venv_python.write_text("works")
        name = "JazAI-" + js.hashlib.sha256(str(ctx.paths.data).lower().encode("utf-8")).hexdigest()[:16]
        with mock.patch.object(js, "open_pipes", lambda: [name]), mock.patch.object(js, "install") as steps:
            for action in (js.repair, js.update):
                with self.assertRaisesRegex(js.SetupError, "JazAI is open"):
                    action(ctx)
        steps.assert_not_called()
        self.assertEqual(ctx.paths.venv_python.read_text(), "works")

    def test_uninstall_says_when_files_are_left_and_removes_the_start_menu_entry(self):
        ctx = make_ctx(self.tmp)
        ctx.paths.root.mkdir(parents=True)
        said = []
        ctx.log = lambda text="": said.append(text)
        with mock.patch.dict(os.environ, {"APPDATA": str(self.tmp / "Roaming")}), mock.patch.object(js, "desktop_folder", return_value=self.tmp), \
                mock.patch.object(js.shutil, "rmtree"), mock.patch.object(js.time, "sleep"):
            js.start_menu_link().parent.mkdir(parents=True)
            js.start_menu_link().write_text("")
            js.uninstall(ctx)
            self.assertFalse(js.start_menu_link().exists())
        self.assertIn("could not be removed", said[-1])

    def test_desktop_of_a_user_with_an_umlaut_or_a_quote(self):
        wanted = "C:\\Users\\J\u00fcrgen O'Brien\\Desktop"

        def powershell(command, **kw):
            if kw.get("text"):                      # what text mode does on Windows: console code page in, cp1252 out
                wanted.encode("cp850").decode("cp1252")
            return mock.Mock(stdout=js.base64.b64encode(wanted.encode("utf-8")) + b"\r\n")
        with mock.patch.object(js, "os", mock.Mock(name="os")) as fake, mock.patch.object(js.subprocess, "run", powershell):
            fake.name = "nt"
            self.assertEqual(str(js.desktop_folder()), wanted)
        self.assertEqual(js.ps_quote("O'Brien"), "O''Brien")

    def test_output_to_a_file_in_a_windows_code_page(self):
        import contextlib, io
        ctx = make_ctx(self.tmp)
        out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        with contextlib.redirect_stdout(out):
            js.Context.log(ctx, "C:\\Users\\\u0418\u0432\u0430\u043d")


class LockTests(unittest.TestCase):
    def test_shipped_lock_is_valid(self):
        lock = js.load_lock()
        for name in ("python", "ollama", "node"):
            self.assertTrue(lock[name]["url"].startswith("https://"))
        self.assertEqual(len(lock["python"]["sha256"]), 64)
        self.assertEqual(len(lock["node"]["sha256"]), 64)
        self.assertEqual(len(lock["app"]["sha256"]), 64)
        self.assertTrue(lock["app"]["url"].startswith("https://github.com/callmeveexd/JazAI/releases/download/"))
        self.assertIn(lock["app"]["version"], lock["app"]["url"])


class TermsTests(Base):
    def terms_ctx(self, **kw):
        return make_ctx(self.tmp, **kw)

    def test_the_shipped_terms_have_a_version_and_the_key_promises(self):
        text = js.terms_text()
        self.assertGreaterEqual(js.terms_version(text), 1)
        for needle in ("NO MALICIOUS USE", "fork", "not responsible", "arbitration", "fully responsible"):
            self.assertIn(needle, text)
        self.assertLessEqual(max(len(line) for line in text.splitlines()), 78)

    def test_declining_stops_before_anything_changes(self):
        ctx = self.terms_ctx()
        ctx.ask_terms = lambda text: False
        with self.assertRaises(js.SetupError):
            js.ensure_terms(ctx)
        self.assertFalse(js.terms_record(ctx).exists())

    def test_yes_alone_does_not_accept_the_terms(self):
        ctx = self.terms_ctx(yes=True)
        asked = []
        ctx.ask_terms = lambda text: asked.append(text) or False
        with self.assertRaises(js.SetupError):
            js.ensure_terms(ctx)
        self.assertEqual(len(asked), 1)

    def test_agreeing_is_recorded_and_not_asked_again(self):
        ctx = self.terms_ctx()
        ctx.ask_terms = lambda text: True
        js.ensure_terms(ctx)
        data = js.json.loads(js.terms_record(ctx).read_text(encoding="utf-8"))
        self.assertEqual(data["terms_version"], js.terms_version(js.terms_text()))
        self.assertEqual(set(data), {"terms_version", "accepted", "accepted_with"})   # nothing personal is stored
        ctx.ask_terms = lambda text: self.fail("asked twice")
        js.ensure_terms(ctx)

    def test_accept_terms_flag_records_without_asking(self):
        ctx = self.terms_ctx(accept_terms=True)
        ctx.ask_terms = lambda text: self.fail("should not ask")
        js.ensure_terms(ctx)
        self.assertTrue(js.terms_record(ctx).is_file())

    def test_an_older_agreement_asks_again(self):
        ctx = self.terms_ctx()
        record = js.terms_record(ctx)
        record.parent.mkdir(parents=True)
        record.write_text(js.json.dumps({"terms_version": 0}))
        ctx.ask_terms = lambda text: True
        js.ensure_terms(ctx)
        self.assertGreaterEqual(js.json.loads(record.read_text())["terms_version"], 1)

    def test_a_damaged_record_asks_again(self):
        ctx = self.terms_ctx()
        record = js.terms_record(ctx)
        record.parent.mkdir(parents=True)
        record.write_text("{not json")
        asked = []
        ctx.ask_terms = lambda text: asked.append(1) or True
        js.ensure_terms(ctx)
        self.assertEqual(asked, [1])

    def test_nobody_at_the_keyboard_never_means_yes(self):
        ctx = self.terms_ctx(yes=False)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(ctx.ask("Download something big?"))
            self.assertFalse(ctx.ask_terms("terms"))

    def test_dry_run_changes_nothing(self):
        ctx = self.terms_ctx(dry_run=True)
        ctx.ask_terms = lambda text: self.fail("dry run must not ask")
        js.ensure_terms(ctx)
        self.assertFalse(js.terms_record(ctx).exists())

    def test_install_asks_first(self):
        ctx = self.terms_ctx()
        ctx.ask_terms = lambda text: False
        with mock.patch.object(js, "step_system") as first:
            with self.assertRaises(js.SetupError):
                js.install(ctx)
        first.assert_not_called()

    def test_the_launcher_and_the_stub_know_about_the_terms(self):
        here = Path(__file__).resolve().parent
        script = (here / "JazAI-Setup.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("[switch]$AcceptTerms", script)
        self.assertLess(script.index("TERMS.txt"), script.index("$python = Find-Python\nif"))   # before Python is installed
        import installer_stub as stub
        self.assertIn("TERMS.txt", stub.FILES)
        self.assertEqual(stub.FLAGS["--accept-terms"], "-AcceptTerms")
        build = (here.parent / "tools" / "build_installer.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("TERMS.txt", build)


class StartMenuTermsTests(Base):
    """The Start menu keeps a copy of the setup; it must be able to Update and Repair."""

    def test_the_copy_includes_the_terms(self):
        ctx = make_ctx(self.tmp)
        with mock.patch.object(js, "run"), mock.patch.object(js, "start_menu_link", return_value=self.tmp / "x.lnk"):
            js.install_setup_tools(ctx)
        self.assertTrue((ctx.paths.root / "setup" / "TERMS.txt").is_file())

    def test_a_copy_without_terms_uses_the_installed_apps(self):
        app = self.tmp / "app" / "setup"
        app.mkdir(parents=True)
        (app / "TERMS.txt").write_text("Terms version: 7\n", encoding="utf-8")
        with mock.patch.object(js, "TERMS_FILE", self.tmp / "setup" / "TERMS.txt"):
            self.assertEqual(js.terms_version(js.terms_text()), 7)


class DownloadFailureTests(Base):
    def test_a_dropped_connection_is_a_clear_setup_error(self):
        ctx = make_ctx(self.tmp)
        entry = {"file": "thing-%d.bin" % os.getpid(), "url": "https://example.invalid/thing.bin", "sha256": "0" * 64}
        with mock.patch.object(js.urllib.request, "urlopen", side_effect=OSError("connection reset")):
            with self.assertRaises(js.SetupError) as caught:
                js.fetch(ctx, entry)
        self.assertIn("internet connection", str(caught.exception))
        self.assertFalse(list((Path(tempfile.gettempdir()) / "JazAI-Setup").glob(entry["file"] + "*")))


if __name__ == "__main__":
    unittest.main()
