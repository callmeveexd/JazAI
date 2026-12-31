import os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "voice"))
from app.core import platform_support as plat, commands as c, updater as u, apply_update as a, voice_client as vc
from app.core import persona

POSIX = os.name != "nt"


class DataFolders(unittest.TestCase):
    """Every module finds its folder through platform_support, and the standalone scripts agree with it."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("LOCALAPPDATA", None)
        os.environ.pop("XDG_DATA_HOME", None)
        home = mock.patch.object(Path, "home", return_value=Path(self.t.name))
        home.start()
        self.addCleanup(home.stop)

    def test_modules_follow_the_system(self):
        for value, expected in (("win32", "AppData/Local"), ("darwin", "Library/Application Support"), ("linux", ".local/share")):
            with mock.patch.object(sys, "platform", value):
                want = Path(self.t.name) / expected / "JazAI"
                self.assertEqual(c.local_dir(), want)
                self.assertEqual(u.local_dir(), want)
                self.assertEqual(vc.local_dir(), want)
                self.assertEqual(persona.settings_file().parents[1] if hasattr(persona, "settings_file") else want, want)

    def test_standalone_scripts_agree(self):
        import jazai_voice_helper as helper
        from app.ui import companion_sim as sim
        for value in ("win32", "darwin", "linux"):
            with mock.patch.object(sys, "platform", value):
                self.assertEqual(helper.local_dir(), plat.local_dir(), value)
                self.assertEqual(sim.state_file(), plat.local_dir() / "config" / "companion-sim.json", value)
        os.environ["XDG_DATA_HOME"] = str(Path(self.t.name) / "xdg")
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(helper.local_dir(), Path(self.t.name) / "xdg" / "JazAI")


class CommandRunner(unittest.TestCase):
    def runner(self, system, which=None):
        return mock.patch.multiple(plat, system=mock.Mock(return_value=system)), mock.patch.object(
            plat.shutil, "which", side_effect=which or (lambda name: None))

    def test_linux_starts_programs_without_a_console_window_flag(self):
        with mock.patch.object(plat, "system", return_value="linux"), \
                mock.patch.object(plat.shutil, "which", side_effect=lambda n: "/usr/bin/gedit" if n == "gedit" else None), \
                mock.patch.object(c.subprocess, "Popen") as popen:
            c.WindowsRunner().start_app("gedit")
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/gedit"])
        self.assertEqual(popen.call_args.kwargs, {"start_new_session": True})

    def test_macos_opens_apps_by_name(self):
        with mock.patch.object(plat, "system", return_value="macos"), mock.patch.object(plat.shutil, "which", return_value=None), \
                mock.patch.object(c.subprocess, "Popen") as popen:
            c.WindowsRunner().start_app("TextEdit")
        self.assertEqual(popen.call_args.args[0], ["open", "-a", "TextEdit"])

    def test_a_missing_program_is_reported(self):
        with mock.patch.object(plat, "system", return_value="linux"), mock.patch.object(plat.shutil, "which", return_value=None):
            with self.assertRaises(OSError):
                c.WindowsRunner().start_app("no-such-program")

    def test_folders_open_through_the_desktop(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(plat, "system", return_value="linux"), \
                mock.patch.object(plat.shutil, "which", return_value="/usr/bin/xdg-open"), mock.patch.object(plat.subprocess, "Popen") as popen:
            c.WindowsRunner().open_folder(folder)
        self.assertEqual(popen.call_args.args[0], ["xdg-open", folder])

    def test_volume_keys_repeat_on_unix(self):
        with mock.patch.object(plat, "system", return_value="linux"), mock.patch.object(plat.shutil, "which", return_value="/bin/pactl"), \
                mock.patch.object(c.subprocess, "run") as run:
            c.WindowsRunner().press("volume_up", 3)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(run.call_args.args[0][:2], ["pactl", "set-sink-volume"])

    def test_default_commands_file_matches_this_system(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
            targets = c.load_targets()
            self.assertEqual(set(targets["apps"]), {"notepad", "calculator", "paint", "file explorer"})
            self.assertIn("jazai", targets["folders"])


class UpdateLayout(unittest.TestCase):
    def layout(self, system):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        install = Path(t.name)
        (install / "app").mkdir()
        with mock.patch.object(plat, "system", return_value=system):
            python = plat.venv_python(install / "venv", gui=True)
        python.parent.mkdir(parents=True)
        python.write_bytes(b"")
        return install

    def test_installed_layout_per_system(self):
        for system in ("windows", "linux", "macos"):
            install = self.layout(system)
            with mock.patch.object(plat, "system", return_value=system):
                self.assertTrue(u.installed_layout(install / "app"), system)
        wrong = self.layout("windows")
        with mock.patch.object(plat, "system", return_value="linux"):
            self.assertFalse(u.installed_layout(wrong / "app"))

    def test_swap_helper_is_started_detached_on_every_system(self):
        for system, expect in (("linux", {"start_new_session": True}), ("macos", {"start_new_session": True}),
                               ("windows", None)):
            install = self.layout(system)
            with mock.patch.object(plat, "system", return_value=system), mock.patch.object(u.subprocess, "Popen") as popen, \
                    mock.patch.object(plat.subprocess, "CREATE_NO_WINDOW", 1, create=True), mock.patch.object(plat.subprocess, "DETACHED_PROCESS", 8, create=True):
                u.launch_swap("apply", install / "app")
            kwargs = popen.call_args.kwargs
            if expect is None:
                self.assertEqual(kwargs["creationflags"], 9)
                self.assertNotIn("start_new_session", kwargs)
            else:
                self.assertTrue(kwargs["start_new_session"])
                self.assertNotIn("creationflags", kwargs)
            with mock.patch.object(plat, "system", return_value=system):
                self.assertEqual(popen.call_args.args[0][0], str(plat.venv_python(install / "venv", gui=True)))

    def test_apply_update_uses_the_native_venv_layout(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bin_dir = root / "venv" / ("Scripts" if os.name == "nt" else "bin")
            bin_dir.mkdir(parents=True)
            python = bin_dir / ("python.exe" if os.name == "nt" else "python")
            python.write_bytes(b"")
            (root / "app").mkdir()
            (root / "app" / "requirements.txt").write_text("requests\n")
            with mock.patch.object(a.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
                self.assertTrue(a.install_packages(root))
            self.assertEqual(run.call_args.args[0][0], str(python))
            script = root / "app" / "src" / "app" / "ui" / "chat_app.py"
            script.parent.mkdir(parents=True)
            script.write_text("")
            launcher = bin_dir / ("pythonw.exe" if os.name == "nt" else "python")
            launcher.write_bytes(b"")
            with mock.patch.object(a.subprocess, "Popen") as popen:
                a.relaunch(root)
            self.assertEqual(popen.call_args.args[0], [str(launcher), str(script)])


class NothingWindowsOnly(unittest.TestCase):
    """A guard: the Windows-only spellings must stay inside platform_support."""
    FORBIDDEN = (r"subprocess\.CREATE_NO_WINDOW", r'Path\.home\(\) / "AppData"', r'"notepad\.exe"', r"os\.startfile",
                 r"ctypes\.windll")
    ALLOWED = {"platform_support.py": FORBIDDEN, "commands.py": (r"ctypes\.windll",), "model_advisor.py": (r"ctypes\.windll",),
               "chat_app.py": (r"ctypes\.windll",), "ui_text.py": (r"ctypes\.windll",),
               "home.py": (r"ctypes\.windll",)}        # bringing the window forward, Windows only

    def test_no_stray_windows_calls(self):
        problems = []
        for path in (ROOT / "src" / "app").rglob("*.py"):
            text = path.read_text(encoding="utf-8-sig")
            for pattern in self.FORBIDDEN:
                if pattern in self.ALLOWED.get(path.name, ()):
                    continue
                if re.search(pattern, text):
                    problems.append("%s uses %s" % (path.relative_to(ROOT), pattern))
        self.assertEqual(problems, [])


@unittest.skipUnless(POSIX and shutil.which("bash"), "needs bash")
class InstallScripts(unittest.TestCase):
    def test_scripts_parse_and_refuse_a_wrong_folder(self):
        for name in ("install-linux.sh", "install-macos.sh"):
            script = ROOT / "setup" / name
            self.assertEqual(subprocess.run(["bash", "-n", str(script)]).returncode, 0, name)
            with tempfile.TemporaryDirectory() as folder:
                (Path(folder) / "setup").mkdir()
                shutil.copy(script, Path(folder) / "setup" / name)
                env = dict(os.environ, HOME=folder, XDG_DATA_HOME=folder + "/x")
                result = subprocess.run(["bash", str(Path(folder) / "setup" / name), "--dry-run", "--yes"],
                                        capture_output=True, text=True, env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("does not look like a JazAI folder", result.stdout)

    def test_dry_run_changes_nothing(self):
        python = next((p for p in ("python3", "python") if shutil.which(p)), None)
        if not python:
            self.skipTest("needs python3 on PATH")
        for name in ("install-linux.sh", "install-macos.sh"):
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                source = folder / "src"
                for rel in ("VERSION", "requirements.txt", "src/app/ui/chat_app.py"):
                    (source / rel).parent.mkdir(parents=True, exist_ok=True)
                    (source / rel).write_text("0.1.10\n" if rel == "VERSION" else "x\n")
                (source / "setup").mkdir()
                shutil.copy(ROOT / "setup" / name, source / "setup" / name)
                home = folder / "home"
                home.mkdir()
                env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(folder / "xdg"))
                result = subprocess.run(["bash", str(source / "setup" / name), "--dry-run", "--yes", "--no-model"],
                                        capture_output=True, text=True, env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("[dry run]", result.stdout)
                self.assertEqual(list(home.iterdir()), [])
                self.assertFalse((folder / "xdg").exists())

    def test_a_failed_update_leaves_the_installed_copy_alone(self):
        # A stand-in Python whose pip fails, as when the network drops half way.
        fake = ('#!/bin/sh\n[ "$1" = -c ] && exit 0\nmkdir -p "$3/bin"\n'
                'printf \'#!/bin/sh\\ncase "$*" in *pip*) exit 1;; esac\\n\' > "$3/bin/python"\n'
                'chmod +x "$3/bin/python"\n')
        for name, data in (("install-linux.sh", "xdg/JazAI"), ("install-macos.sh", "home/Library/Application Support/JazAI")):
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                source = folder / "src"
                for rel, text in (("VERSION", "9.9.9"), ("requirements.txt", "x"), ("src/app/ui/chat_app.py", "new")):
                    (source / rel).parent.mkdir(parents=True, exist_ok=True)
                    (source / rel).write_text(text + "\n")
                (source / "setup").mkdir()
                for part in (name, "TERMS.txt"):
                    shutil.copy(ROOT / "setup" / part, source / "setup" / part)
                app = folder / data / "app"
                (app / "src" / "app" / "ui").mkdir(parents=True)
                (app / "src" / "app" / "ui" / "chat_app.py").write_text("working")
                (app / "requirements.txt").write_text("y")
                tools = folder / "bin"
                tools.mkdir()
                (tools / "python3.14").write_text(fake)
                (tools / "python3.14").chmod(0o755)
                env = dict(os.environ, HOME=str(folder / "home"), XDG_DATA_HOME=str(folder / "xdg"),
                           PATH=str(tools) + os.pathsep + os.environ["PATH"])
                for _ in range(2):              # trying again must not lose it either
                    result = subprocess.run(["bash", str(source / "setup" / name), "--yes", "--accept-terms", "--no-model"],
                                            capture_output=True, text=True, env=env)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertEqual((app / "src" / "app" / "ui" / "chat_app.py").read_text(), "working", name)
                    self.assertFalse(app.with_name("app.new").exists())


if __name__ == "__main__":
    unittest.main()
