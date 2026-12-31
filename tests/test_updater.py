import hashlib, io, os, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import updater as u, apply_update as a, platform_support as plat


def release_json(tag="v0.2.0", host=u.ASSET_PREFIX + "v0.2.0/", extra=None):
    v = tag.lstrip("v")
    assets = [{"name": "JazAI-%s.zip" % v, "browser_download_url": host + "JazAI-%s.zip" % v},
              {"name": "JazAI-%s.zip.sha256" % v, "browser_download_url": host + "JazAI-%s.zip.sha256" % v}]
    d = {"tag_name": tag, "body": "notes", "draft": False, "prerelease": False, "assets": assets}
    d.update(extra or {}); return d


def make_zip(version="0.2.0", missing=None, evil=False, prefix="JazAI-0.2.0/"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        files = {"src/app/ui/chat_app.py": "print('new')", "requirements.txt": "requests\n", "VERSION": version + "\n"}
        for n, c in files.items():
            if n != missing: z.writestr(prefix + n, c)
        if evil: z.writestr("../evil.txt", "x")
    return buf.getvalue()


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *e): return False


def opener_for(data, sha):
    def op(request, timeout=0):
        url = request.full_url
        return Resp(sha.encode() if url.endswith(".sha256") else data)
    return op


class Versions(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(u.parse_version("v1.2.3"), (1, 2, 3))
        for bad in ["1.2", "latest", "1.2.3-beta", "", None, "../1.2.3"]:
            self.assertIsNone(u.parse_version(bad))

    def test_release_from_json(self):
        self.assertEqual(u.release_from_json(release_json(), "0.1.0").version, "0.2.0")
        self.assertIsNone(u.release_from_json(release_json(), "0.2.0"))
        self.assertIsNone(u.release_from_json(release_json(), "0.10.0"))
        for old in ("0.1.9", "0.1.10", "0.1.11"): self.assertEqual(u.release_from_json(release_json("v0.1.12", u.ASSET_PREFIX + "v0.1.12/"), old).version, "0.1.12")
        for new in ("0.1.12", "0.1.13", "0.2.0"): self.assertIsNone(u.release_from_json(release_json("v0.1.12", u.ASSET_PREFIX + "v0.1.12/"), new))
        self.assertIsNone(u.release_from_json(release_json(extra={"prerelease": True}), "0.1.0"))
        self.assertIsNone(u.release_from_json(release_json(host="https://evil.example/"), "0.1.0"))
        d = release_json(); d["assets"].pop()
        self.assertIsNone(u.release_from_json(d, "0.1.0"))
        self.assertIsNone(u.release_from_json({"tag_name": "nope"}, "0.1.0"))


class Check(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); os.environ["LOCALAPPDATA"] = self.t.name
    def tearDown(self): self.t.cleanup()

    def test_check_and_throttle(self):
        calls = []
        def gj(url): calls.append(url); return release_json()
        r, msg = u.check_latest("0.1.0", get_json=gj, now=lambda: 1e9)
        self.assertEqual(r.version, "0.2.0"); self.assertEqual(len(calls), 1)
        r, _ = u.check_latest("0.1.0", get_json=gj, now=lambda: (1e9+1000))   # within a day: cached, no request
        self.assertEqual(r.version, "0.2.0"); self.assertEqual(len(calls), 1)
        u.check_latest("0.1.0", get_json=gj, now=lambda: (1e9+1000), force=True)
        self.assertEqual(len(calls), 2)
        r, _ = u.check_latest("0.1.0", get_json=gj, now=lambda: 1e9 + 90000)
        self.assertEqual(len(calls), 3)

    def test_a_clock_that_was_wrong_does_not_stop_checks(self):
        calls = []
        def gj(url): calls.append(url); return release_json()
        u.check_latest("0.1.0", get_json=gj, now=lambda: 9e9)          # the clock was far in the future
        u.check_latest("0.1.0", get_json=gj, now=lambda: 1e9)
        self.assertEqual(len(calls), 2)
        u._save_state({"last_check": "yesterday"})
        self.assertEqual(u.check_latest("0.1.0", get_json=gj, now=lambda: 1e9)[0].version, "0.2.0")

    def test_up_to_date_and_offline(self):
        r, msg = u.check_latest("0.2.0", force=True, get_json=lambda url: release_json())
        self.assertIsNone(r); self.assertIn("up to date", msg)
        def boom(url): raise OSError("offline")
        r, msg = u.check_latest("0.1.0", force=True, get_json=boom)
        self.assertIsNone(r); self.assertIn("Could not check", msg)


class Stage(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.install = Path(self.t.name)
        (self.install / "app" / "src").mkdir(parents=True)
        _python = plat.venv_python(self.install / "venv", gui=True)
        _python.parent.mkdir(parents=True)
        _python.write_bytes(b"")
        self.root = self.install / "app"
        self.rel = u.release_from_json(release_json(), "0.1.0")
    def tearDown(self): self.t.cleanup()

    def stage(self, data, sha=None, rel=None):
        sha = sha or hashlib.sha256(data).hexdigest() + "  JazAI-0.2.0.zip"
        return u.stage_update(rel or self.rel, self.root, opener_for(data, sha))

    def test_good(self):
        out = self.stage(make_zip())
        self.assertEqual(out, self.install / "app.new"); self.assertEqual(u.current_version(out), "0.2.0")

    def test_bad_checksum(self):
        with self.assertRaises(u.UpdateError): self.stage(make_zip(), sha="0" * 64)
        self.assertFalse((self.install / "app.new").exists())

    def test_unreadable_checksum(self):
        with self.assertRaises(u.UpdateError): self.stage(make_zip(), sha="garbage")

    def test_bad_layouts(self):
        for kw in ({"missing": "VERSION"}, {"missing": "requirements.txt"}, {"version": "0.9.9"}, {"evil": True}):
            with self.assertRaises(u.UpdateError, msg=str(kw)): self.stage(make_zip(**kw))

    def test_refuses_dev_copy_and_foreign_url(self):
        with self.assertRaises(u.UpdateError): u.stage_update(self.rel, Path(self.t.name) / "dev")
        rel = u.Release("0.2.0", "https://evil.example/a.zip", u.ASSET_PREFIX + "x.sha256")
        with self.assertRaises(u.UpdateError): self.stage(make_zip(), rel=rel)


class SetupCopyTerms(unittest.TestCase):
    """The new setup refuses to install or update without TERMS.txt beside it."""
    def test_the_terms_are_copied_beside_the_setup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "setup").mkdir()
            (root / "app" / "setup").mkdir(parents=True)
            (root / "app" / "setup" / "TERMS.txt").write_text("Terms version: 1")
            a.refresh_setup_tools(root)
            self.assertEqual((root / "setup" / "TERMS.txt").read_text(), "Terms version: 1")


class SetupCopy(unittest.TestCase):
    """The updater of 0.1.11 and older leaves the old JazAI Setup in the Start menu; the new JazAI replaces it when it starts."""
    @mock.patch.object(plat, "system", lambda: "windows")
    def test_the_installed_copy_is_brought_up_to_date(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name, text in (("app/setup/jazai_setup.py", "new"), ("app/setup/components.lock.json", "same"), ("setup/jazai_setup.py", "old"),
                               ("setup/components.lock.json", "same"), ("venv/Scripts/pythonw.exe", "")):
                (root / name).parent.mkdir(parents=True, exist_ok=True); (root / name).write_text(text)
            os.utime(root / "setup/components.lock.json", (1, 1))
            u.refresh_setup_tools(root / "app")
            self.assertEqual((root / "setup/jazai_setup.py").read_text(), "new")
            self.assertEqual((root / "setup/components.lock.json").stat().st_mtime, 1)      # equal files are left alone
            (root / "venv/Scripts/pythonw.exe").unlink(); (root / "setup/jazai_setup.py").write_text("dev")
            u.refresh_setup_tools(root / "app")
            self.assertEqual((root / "setup/jazai_setup.py").read_text(), "dev")            # not the installed copy


class Swap(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.r = Path(self.t.name)
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.r / "local")}); env.start(); self.addCleanup(env.stop)   # update.log
        for name, v in (("app", "old"), ("app.new", "new")):
            (self.r / name).mkdir(); (self.r / name / "VERSION").write_text(v)
        self.launched = []
    def tearDown(self): self.t.cleanup()
    def v(self, n): return (self.r / n / "VERSION").read_text()

    def test_apply_then_rollback(self):
        res = a.apply(self.r, "apply", lambda r: True, lambda r: self.launched.append(1))
        self.assertEqual(res, "done"); self.assertEqual((self.v("app"), self.v("app.previous")), ("new", "old"))
        self.assertFalse((self.r / "app.new").exists())
        res = a.apply(self.r, "rollback", lambda r: True, lambda r: self.launched.append(1))
        self.assertEqual(res, "done"); self.assertEqual((self.v("app"), self.v("app.previous")), ("old", "new"))
        self.assertEqual(len(self.launched), 2)

    def test_apply_failure_restores(self):
        res = a.apply(self.r, "apply", lambda r: False, lambda r: self.launched.append(1))
        self.assertIn("old version restored", res); self.assertEqual(self.v("app"), "old")
        self.assertEqual(self.launched, [1])

    def test_rollback_failure_restores(self):
        a.apply(self.r, "apply", lambda r: True, lambda r: None)
        res = a.apply(self.r, "rollback", lambda r: False, lambda r: None)
        self.assertIn("nothing changed", res); self.assertEqual((self.v("app"), self.v("app.previous")), ("new", "old"))

    def test_nothing_staged_and_no_previous(self):
        import shutil; shutil.rmtree(self.r / "app.new")
        self.assertEqual(a.apply(self.r, "apply", lambda r: True, lambda r: None), "nothing staged")
        self.assertEqual(a.apply(self.r, "rollback", lambda r: True, lambda r: None), "no previous version")

    def test_locked_folder_reopens_old_version_unchanged(self):
        def locked(src, dst): raise PermissionError("in use")
        res = a.apply(self.r, "apply", lambda r: True, lambda r: self.launched.append(1), rename=locked)
        self.assertIn("could not move", res)
        self.assertEqual((self.v("app"), self.v("app.new")), ("old", "new")); self.assertEqual(self.launched, [1])

    def test_second_rename_fails_puts_old_back(self):
        calls = []
        def flaky(src, dst):
            calls.append(1)
            if len(calls) == 2: raise PermissionError("in use")
            src.rename(dst)
        res = a.apply(self.r, "apply", lambda r: True, lambda r: self.launched.append(1), rename=flaky)
        self.assertIn("could not put the new version", res); self.assertEqual(self.v("app"), "old")

    def test_a_failure_at_any_step_leaves_a_version_that_starts(self):
        """Fail at every folder move in turn: JazAI must reopen once, on a complete version."""
        base = self.r
        for mode in ("apply", "rollback"):
            for packages_ok in (True, False):
                for step in range(1, 7):
                    self.r = base / ("%s-%s-%d" % (mode, packages_ok, step)); self.r.mkdir()     # Windows can be slow to free a deleted name
                    for name, v in (("app", "old"), ("app.new", "new"), ("app.previous", "older")):
                        (self.r / name).mkdir(); (self.r / name / "VERSION").write_text(v)
                    calls, launched = [], []
                    def rename(src, dst):
                        calls.append(1)
                        if len(calls) == step: raise PermissionError("in use")
                        a.rename_with_retry(src, dst)       # a virus scanner may be reading the new files
                    result = a.apply(self.r, mode, lambda r: packages_ok, lambda r: launched.append(self.v("app")), rename=rename)
                    label = "%s packages=%s step=%d -> %s" % (mode, packages_ok, step, result)
                    self.assertEqual(len(launched), 1, label)
                    self.assertEqual(launched, [self.v("app")], label)
                    if step <= 2 or not packages_ok and step not in (3, 4):
                        self.assertEqual(self.v("app"), "old", label)

    def test_a_blocked_update_keeps_the_rollback_copy(self):
        (self.r / "app.previous").mkdir(); (self.r / "app.previous" / "VERSION").write_text("older")
        def locked(src, dst): raise PermissionError("in use")
        a.apply(self.r, "apply", lambda r: True, lambda r: None, rename=locked)
        self.assertEqual(self.v("app.previous"), "older")

    def test_old_packages_are_put_back_when_the_new_ones_fail_halfway(self):
        for name, text in (("app", "x==1"), ("app.new", "x==2")): (self.r / name / "requirements.txt").write_text(text)
        seen = []
        def packages(r): seen.append((r / "app" / "requirements.txt").read_text()); return len(seen) > 1
        a.apply(self.r, "apply", packages, lambda r: None)
        self.assertEqual(seen, ["x==2", "x==1"])

    def test_reopens_jazai_outside_the_program_folder(self):
        # Windows cannot rename a folder that is the working folder of any running program (Ollama, Notepad...).
        for f in ("venv/Scripts/pythonw.exe", "app/src/app/ui/chat_app.py"):
            (self.r / f).parent.mkdir(parents=True, exist_ok=True); (self.r / f).write_text("")
        with mock.patch.object(a.subprocess, "Popen") as popen: a.relaunch(self.r)
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.r))

    def test_the_start_menu_setup_is_updated_too(self):
        (self.r / "setup").mkdir(); (self.r / "setup" / "jazai_setup.py").write_text("old")
        (self.r / "app.new" / "setup").mkdir(); (self.r / "app.new" / "setup" / "jazai_setup.py").write_text("new")
        self.assertEqual(a.apply(self.r, "apply", lambda r: True, lambda r: None), "done")
        self.assertEqual((self.r / "setup" / "jazai_setup.py").read_text(), "new")

    @mock.patch.object(plat, "system", lambda: "windows")
    def test_a_blocked_update_is_told_to_the_reopened_jazai_once(self):
        local = self.r / "local"
        for f in ("venv/Scripts/pythonw.exe", "app/src/app/ui/chat_app.py"):
            (self.r / f).parent.mkdir(parents=True, exist_ok=True); (self.r / f).write_text("")
        (self.r / "app" / "VERSION").write_text("0.1.12")
        (self.r / "app.new").mkdir(exist_ok=True)
        note = local / "JazAI" / "logs" / "update-failed.txt"
        seen = []
        def blocked(*args, **kwargs):
            raise PermissionError(5, "Access is denied")
        real = a.apply
        def apply(root, mode, launcher):
            return real(root, mode, launcher=launcher, rename=blocked)
        old = os.getcwd()
        try:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}), mock.patch.object(a, "apply", apply), \
                    mock.patch.object(a, "relaunch", lambda root: seen.append(note.is_file())):
                self.assertEqual(a.main(["--root", str(self.r)]), 1)
                self.assertEqual(seen, [True])          # reopened once, with the note already there
                text = u.take_failed_update(self.r / "app")
                self.assertIn("did not work, so this is JazAI 0.1.12", text)
                self.assertIn("Quit Ollama", text)
                self.assertEqual(u.take_failed_update(self.r / "app"), "")
                a.note_result(self.r, "apply", "failed: x")
                a.note_result(self.r, "apply", "done")
                self.assertFalse(note.exists())
        finally: os.chdir(old)

    def test_an_unexpected_error_still_reopens_jazai(self):
        old = os.getcwd()
        try:
            with mock.patch.object(a, "apply", side_effect=TypeError("x")), mock.patch.object(a, "relaunch") as again, mock.patch.object(a, "log_to"):
                self.assertEqual(a.main(["--root", str(self.r)]), 1)
        finally: os.chdir(old)
        again.assert_called_once()

    def test_a_pip_that_never_ends_counts_as_failed(self):
        for f in ("venv/Scripts/python.exe", "app/requirements.txt"):
            (self.r / f).parent.mkdir(parents=True, exist_ok=True); (self.r / f).write_text("")
        with mock.patch.object(a.subprocess, "run", side_effect=a.subprocess.TimeoutExpired("pip", 1)), mock.patch.object(a, "log_to"):
            self.assertFalse(a.install_packages(self.r))

    def test_tasklist_text_in_another_code_page(self):
        german = "INFORMATION: Es werden keine Aufgaben mit den angegebenen Kriterien ausgef\u00fchrt.\r\n".encode("cp850")
        def run(command, **kw):         # behaves like Windows with cp1252: text mode cannot decode this
            out = german.decode("cp1252") if kw.get("text") else german
            return a.subprocess.CompletedProcess(command, 0, out, b"")
        with mock.patch.object(a, "os", mock.Mock(name="os")) as fake, mock.patch.object(a.subprocess, "run", run):
            fake.name = "nt"
            self.assertFalse(a.pid_running(4321))
            german = b"pythonw.exe    4321 Console  1   90.000 K"
            self.assertTrue(a.pid_running(4321))

    def test_waits_for_a_long_reply_to_finish(self):
        import inspect
        self.assertGreaterEqual(inspect.signature(a.wait_for_exit).parameters["seconds"].default, 420)

    def test_rename_retry_waits_for_release(self):
        tries = []
        class P:
            def rename(self, t): tries.append(1); (_ for _ in ()).throw(OSError("busy")) if len(tries) < 3 else None
        a.rename_with_retry(P(), "x", seconds=30, sleep=lambda s: None)
        self.assertEqual(len(tries), 3)

    def test_wait_for_exit(self):
        n = [0]
        def running(pid): n[0] += 1; return n[0] < 3
        self.assertTrue(a.wait_for_exit(1234, 5, running))
        self.assertFalse(a.wait_for_exit(1234, 0.1, lambda p: True))


if __name__ == "__main__":
    unittest.main()
