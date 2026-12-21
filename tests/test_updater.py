import hashlib, io, json, os, sys, tempfile, time, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import updater as u, apply_update as a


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
        (self.install / "venv" / "Scripts").mkdir(parents=True)
        (self.install / "venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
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


class Swap(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.r = Path(self.t.name)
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
