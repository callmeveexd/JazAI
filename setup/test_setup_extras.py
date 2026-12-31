"""The optional extras: what is asked, what is remembered and which commands run. Nothing real is installed."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jazai_setup as js  # noqa: E402


class ExtrasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name, "APPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def context(self, **kwargs):
        ctx = js.Context(**kwargs)
        ctx.log = lambda text="": None
        return ctx

    def answering(self, ctx, keys):
        ctx.choose_extras = mock.Mock(return_value=None if keys is None else set(keys))
        return ctx

    def test_asked_once_and_remembered(self):
        first = self.answering(self.context(), {"zim"})
        js.step_extras(first)
        self.assertEqual((first.with_zim, first.no_voice), (True, True))
        again = self.answering(self.context(), {"voice"})
        js.step_extras(again)
        again.choose_extras.assert_not_called()
        self.assertEqual((again.with_zim, again.no_voice), (True, True))

    def test_the_extras_action_asks_again(self):
        js.step_extras(self.answering(self.context(), {"voice"}))
        ctx = self.answering(self.context(), {"voice", "zim"})
        js.step_extras(ctx, ask_again=True)
        self.assertTrue(ctx.with_zim)
        self.assertTrue(ctx.voice_chosen)

    def test_skip_adds_nothing_and_asks_next_time(self):
        ctx = self.answering(self.context(), None)
        js.step_extras(ctx)
        self.assertTrue(ctx.no_voice)
        self.assertEqual(js.saved_extras(ctx), {})

    def test_yes_keeps_the_old_defaults(self):
        ctx = self.context(yes=True)
        js.step_extras(ctx)
        self.assertEqual((ctx.with_zim, ctx.no_voice), (False, False))

    def test_zim_runs_pip_in_jazais_environment_only_when_ticked(self):
        ctx = self.context()
        (ctx.paths.app).mkdir(parents=True)
        (ctx.paths.app / "requirements-knowledge-library.txt").write_text("libzim==4.1.0\n")
        with mock.patch.object(js, "run") as run:
            js.step_zim(ctx)
            run.assert_not_called()
            ctx.with_zim = True
            js.step_zim(ctx)
        command = run.call_args[0][1]
        self.assertEqual(command[0], str(ctx.paths.venv_python))
        self.assertIn("--only-binary=:all:", command)
        self.assertEqual(command[-1], str(ctx.paths.app / "requirements-knowledge-library.txt"))

    def test_a_failed_zim_install_does_not_stop_setup(self):
        ctx = self.context(with_zim=True, dry_run=True)
        with mock.patch.object(js, "run", side_effect=js.SetupError("no network")):
            js.step_zim(ctx)


class DialogTests(unittest.TestCase):
    def test_boxes_start_as_told(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import jazai_setup_gui as gui
        except ImportError:
            self.skipTest("PySide6 is not installed")
        app = gui.QApplication.instance() or gui.QApplication([])
        dialog, boxes = gui.extras_dialog([("voice", "Voice", "text", True), ("zim", ".zim file import", "text", False)])
        self.assertEqual({key: box.isChecked() for key, box in boxes.items()}, {"voice": True, "zim": False})
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
