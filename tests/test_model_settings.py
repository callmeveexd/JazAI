import json
import os
import tempfile
import unittest
from unittest import mock

from app.core import model_settings as ms


class FakeStream:
    def __init__(self, lines, status=200):
        self.lines = lines
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError("http error")

    def iter_lines(self):
        for line in self.lines:
            yield json.dumps(line).encode() if isinstance(line, dict) else line


class ModelSettingsTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.folder.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.folder.cleanup()

    def test_default_when_nothing_saved(self):
        self.assertEqual(ms.load_model(), ms.DEFAULT_MODEL)

    def test_save_and_load(self):
        ms.save_model("qwen3.5:4b", "qwen3.5:2b")
        self.assertEqual(ms.load_settings(), {"model": "qwen3.5:4b", "previous": "qwen3.5:2b"})

    def test_bad_file_falls_back_to_default(self):
        path = ms.config_file()
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(ms.load_model(), ms.DEFAULT_MODEL)
        path.write_text(json.dumps({"model": "bad name; rm -rf"}), encoding="utf-8")
        self.assertEqual(ms.load_model(), ms.DEFAULT_MODEL)

    def test_invalid_tags_are_rejected(self):
        for bad in ["", " x", "a b", "a;b", "../x", "x" * 200, None, 5]:
            self.assertFalse(ms.valid_tag(bad), bad)
        with self.assertRaises(ValueError):
            ms.save_model("bad tag")

    def test_switch_saves_only_after_success(self):
        with mock.patch.object(ms, "installed_tags", return_value={"qwen3.5:2b"}), \
             mock.patch.object(ms, "pull_model", return_value=True) as pull, \
             mock.patch.object(ms, "verify_model", return_value=True):
            result = ms.switch_model("qwen3.5:4b")
        self.assertTrue(result["changed"])
        pull.assert_called_once()
        self.assertEqual(ms.load_settings(), {"model": "qwen3.5:4b", "previous": "qwen3.5:2b"})

    def test_failed_test_keeps_previous_model(self):
        with mock.patch.object(ms, "installed_tags", return_value={"qwen3.5:4b"}), \
             mock.patch.object(ms, "verify_model", side_effect=RuntimeError("will not load")):
            with self.assertRaises(RuntimeError):
                ms.switch_model("qwen3.5:4b")
        self.assertEqual(ms.load_model(), ms.DEFAULT_MODEL)

    def test_failed_download_keeps_previous_model(self):
        with mock.patch.object(ms, "installed_tags", return_value=set()), \
             mock.patch.object(ms, "pull_model", side_effect=RuntimeError("no such model")):
            with self.assertRaises(RuntimeError):
                ms.switch_model("qwen3.5:9b")
        self.assertEqual(ms.load_model(), ms.DEFAULT_MODEL)

    def test_switching_to_current_model_is_a_no_op(self):
        result = ms.switch_model(ms.DEFAULT_MODEL)
        self.assertFalse(result["changed"])

    def test_installed_model_is_not_downloaded_again(self):
        with mock.patch.object(ms, "installed_tags", return_value={"qwen3.5:4b"}), \
             mock.patch.object(ms, "pull_model") as pull, \
             mock.patch.object(ms, "verify_model", return_value=True):
            ms.switch_model("qwen3.5:4b")
        pull.assert_not_called()

    def test_pull_reports_progress_and_success(self):
        lines = [{"status": "pulling manifest"},
                 {"status": "pulling abc", "total": 100, "completed": 50},
                 {"status": "success"}]
        seen = []
        with mock.patch.object(ms.requests, "post", return_value=FakeStream(lines)):
            self.assertTrue(ms.pull_model("qwen3.5:4b", seen.append))
        self.assertIn("Downloading qwen3.5:4b: 50%", seen)

    def test_pull_error_line_raises(self):
        with mock.patch.object(ms.requests, "post", return_value=FakeStream([{"error": "model not found"}])):
            with self.assertRaises(RuntimeError) as caught:
                ms.pull_model("nope:1b")
        self.assertIn("model not found", str(caught.exception))

    def test_pull_without_success_raises(self):
        with mock.patch.object(ms.requests, "post", return_value=FakeStream([{"status": "pulling manifest"}])):
            with self.assertRaises(RuntimeError):
                ms.pull_model("qwen3.5:4b")

    def test_unreachable_ollama_gives_readable_error(self):
        with mock.patch.object(ms.requests, "get", side_effect=ms.requests.ConnectionError("refused")):
            with self.assertRaises(ConnectionError) as caught:
                ms.installed_tags()
        self.assertIn("Is it running", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
