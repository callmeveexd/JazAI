import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fetch_components  # noqa: E402
import make_version_info  # noqa: E402
import release_notes  # noqa: E402


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def opener_for(data):
    return lambda url, timeout=0: Response(data)


class VersionInfoTests(unittest.TestCase):
    def test_renders_product_name_and_matching_version(self):
        text = make_version_info.render("0.1.10")
        self.assertIn("filevers=(0, 1, 10, 0)", text)
        self.assertIn("StringStruct('ProductName', 'JazAI')", text)
        self.assertIn("StringStruct('ProductVersion', '0.1.10')", text)
        self.assertIn("JazAI-Setup-0.1.10.exe", text)

    def test_rejects_odd_versions(self):
        for bad in ("", "1.2", "1.2.x", "1.2.3; calc", "../1.2.3"):
            with self.assertRaises(ValueError):
                make_version_info.render(bad)

    def test_the_file_is_valid_for_pyinstaller(self):
        try:
            from PyInstaller.utils.win32 import versioninfo
            loader = versioninfo.load_version_info_from_text_file
        except Exception:
            self.skipTest("PyInstaller not available")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "v.txt"
            path.write_text(make_version_info.render("0.1.9"), encoding="utf-8")
            info = loader(str(path))
        self.assertEqual(info.ffi.filevers, (0, 1, 9, 0))


class FetchTests(unittest.TestCase):
    def entry(self, data, url="https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe", name="p.exe"):
        return {"url": url, "file": name, "sha256": hashlib.sha256(data).hexdigest()}

    def test_keeps_a_download_that_matches(self):
        with tempfile.TemporaryDirectory() as d:
            path = fetch_components.fetch(self.entry(b"abc"), d, opener_for(b"abc"))
            self.assertEqual(path.read_bytes(), b"abc")

    def test_deletes_and_refuses_a_download_that_does_not_match(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                fetch_components.fetch(self.entry(b"abc"), d, opener_for(b"evil"))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_refuses_other_hosts_and_odd_file_names(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                fetch_components.fetch(self.entry(b"a", url="https://example.com/p.exe"), d, opener_for(b"a"))
            with self.assertRaises(SystemExit):
                fetch_components.fetch(self.entry(b"a", name="..\\p.exe"), d, opener_for(b"a"))
            with self.assertRaises(SystemExit):
                fetch_components.fetch({"url": "https://www.python.org/ftp/python/x.exe", "file": "x.exe"}, d, opener_for(b""))

    def test_reuses_a_file_that_is_already_correct(self):
        with tempfile.TemporaryDirectory() as d:
            fetch_components.fetch(self.entry(b"abc"), d, opener_for(b"abc"))
            def boom(*a, **k):
                raise AssertionError("should not download again")
            fetch_components.fetch(self.entry(b"abc"), d, boom)

    def test_the_real_lock_file_only_points_at_allowed_places(self):
        lock = json.loads((ROOT / "setup" / "components.lock.json").read_text(encoding="utf-8-sig"))
        for name in fetch_components.NAMES:
            self.assertTrue(lock[name]["url"].startswith(fetch_components.ALLOWED), name)
            self.assertRegex(lock[name]["sha256"], r"^[0-9a-f]{64}$")


class BuildPartsTests(unittest.TestCase):
    """tools/build_installer.ps1 gets its parts with collect(): OneDrive may refuse to hand over a file it keeps in the cloud."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.out, self.old = Path(self._dir.name) / "out", Path(self._dir.name) / "old"
        self.out.mkdir()
        self.old.mkdir()
        github = "https://github.com/callmeveexd/JazAI/releases/download/v9.9.9/"
        self.lock = {"app": {"url": github + "a.zip", "file": "a.zip", "sha256": hashlib.sha256(b"app").hexdigest()},
                     "ollama_cpu": {"file": "o.zip", "sha256": hashlib.sha256(b"ollama").hexdigest()}}
        self.taken = []

    def collect(self, opener):
        def take(entries, out, opener):
            self.taken = [e["file"] for e in entries]
        with mock.patch.object(fetch_components, "take_from_setup", take), contextlib.redirect_stdout(io.StringIO()) as said:
            fetch_components.collect(self.lock, self.out, self.old, opener)
        return said.getvalue()

    def test_readable_parts_are_copied_and_nothing_is_downloaded(self):
        (self.old / "a.zip").write_bytes(b"app")
        (self.old / "o.zip").write_bytes(b"ollama")
        self.collect(opener_for(b"must not be used"))
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a.zip", "o.zip"])
        self.assertEqual(self.taken, [])

    def test_a_cloud_only_part_is_fetched_again(self):
        (self.old / "a.zip").write_bytes(b"app")
        (self.old / "o.zip").write_bytes(b"ollama")
        real = open

        def cloud(path, *a, **k):
            if Path(path).parent == self.old:
                raise OSError(22, "The cloud operation was not completed before the time-out period expired")
            return real(path, *a, **k)
        with mock.patch.object(fetch_components, "open", cloud, create=True):
            said = self.collect(opener_for(b"app"))
        self.assertIn("only in the cloud", said)
        self.assertEqual((self.out / "a.zip").read_bytes(), b"app")
        self.assertEqual(self.taken, ["o.zip"])

    def test_a_wrong_copy_is_not_used_and_no_internet_stops_the_build(self):
        (self.old / "a.zip").write_bytes(b"something else")

        def offline(*a, **k):
            raise OSError("getaddrinfo failed")
        with self.assertRaisesRegex(SystemExit, "internet"):
            self.collect(offline)
        self.assertEqual(list(self.out.iterdir()), [])


class ChangelogTests(unittest.TestCase):
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig")

    def test_the_current_version_has_notes(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
        self.assertTrue(release_notes.section(self.text, version), "CHANGELOG.md needs a section for %s" % version)

    def test_every_listed_release_has_a_body(self):
        versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", self.text, re.M)
        self.assertGreaterEqual(len(versions), 9)
        for v in versions:
            self.assertTrue(release_notes.section(self.text, v), v)

    def test_unknown_versions_have_no_notes(self):
        self.assertIsNone(release_notes.section(self.text, "9.9.9"))


class WorkflowAndDocsTests(unittest.TestCase):
    flow = (ROOT / ".github" / "workflows" / "build-installer.yml").read_text(encoding="utf-8")

    def test_runs_only_by_hand_on_github_hosted_windows(self):
        self.assertIn("workflow_dispatch", self.flow)
        self.assertIn("runs-on: windows-latest", self.flow)
        self.assertNotIn("pull_request", self.flow)
        self.assertNotIn("self-hosted", self.flow)

    def test_user_input_never_goes_straight_into_a_script(self):
        for number, line in enumerate(self.flow.splitlines(), 1):
            if "${{ inputs." in line:
                self.assertRegex(line.strip(), r"^(VERSION_INPUT:|if:|description:)", "line %d" % number)

    def test_signing_is_optional_and_attaching_is_opt_in(self):
        self.assertIn("vars.SIGNPATH_ORGANIZATION_ID != ''", self.flow)
        self.assertIn("if: ${{ inputs.attach_to_release }}", self.flow)

    def test_build_script_writes_the_version_resource(self):
        script = (ROOT / "tools" / "build_installer.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("make_version_info.py", script)
        self.assertIn("--version-file", script)
        self.assertIn("JAZAI_PYTHON", script)

    def test_readme_has_the_code_signing_policy(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8-sig")
        self.assertIn("## Code signing policy", readme)
        for needle in ("SignPath.io", "SignPath Foundation", "docs/privacy.md", "callmeveexd"):
            self.assertIn(needle, readme)
        for doc in ("docs/privacy.md", "docs/code-signing.md", "CHANGELOG.md"):
            self.assertTrue((ROOT / doc).is_file(), doc)


if __name__ == "__main__":
    unittest.main()
