import os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import platform_support as plat

POSIX = os.name != "nt"


def fake_home(home):
    return mock.patch.object(Path, "home", return_value=Path(home))


class Folders(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.home = self.t.name
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("LOCALAPPDATA", None)
        os.environ.pop("XDG_DATA_HOME", None)
        self.addCleanup(self.t.cleanup)

    def test_localappdata_wins_on_every_system(self):
        os.environ["LOCALAPPDATA"] = self.home
        for system in ("windows", "linux", "macos"):
            with mock.patch.object(plat, "system", return_value=system):
                self.assertEqual(plat.local_dir(), Path(self.home) / "JazAI")

    def test_windows_default(self):
        with mock.patch.object(plat, "system", return_value="windows"), fake_home(self.home):
            self.assertEqual(plat.local_base(), Path(self.home) / "AppData" / "Local")

    def test_macos_default(self):
        with mock.patch.object(plat, "system", return_value="macos"), fake_home(self.home):
            self.assertEqual(plat.local_base(), Path(self.home) / "Library" / "Application Support")

    def test_linux_default_and_xdg(self):
        with mock.patch.object(plat, "system", return_value="linux"), fake_home(self.home):
            self.assertEqual(plat.local_base(), Path(self.home) / ".local" / "share")
            os.environ["XDG_DATA_HOME"] = str(Path(self.home) / "xdg")
            self.assertEqual(plat.local_base(), Path(self.home) / "xdg")
            os.environ["XDG_DATA_HOME"] = "relative/path"       # the standard says to ignore relative values
            self.assertEqual(plat.local_base(), Path(self.home) / ".local" / "share")

    def test_system_follows_sys_platform(self):
        for value, expected in (("win32", "windows"), ("darwin", "macos"), ("linux", "linux"), ("freebsd14", "linux")):
            with mock.patch.object(sys, "platform", value):
                self.assertEqual(plat.system(), expected)


class Programs(unittest.TestCase):
    def test_exe_names_and_venv_layouts(self):
        with mock.patch.object(plat, "system", return_value="windows"):
            self.assertEqual(plat.exe_name("pg_ctl"), "pg_ctl.exe")
            self.assertEqual(plat.venv_python("V", gui=True), Path("V/Scripts/pythonw.exe"))
            self.assertEqual(plat.venv_python("V"), Path("V/Scripts/python.exe"))
            self.assertEqual(plat.venv_bin("V", "hindsight-api"), Path("V/Scripts/hindsight-api.exe"))
        for system in ("linux", "macos"):
            with mock.patch.object(plat, "system", return_value=system):
                self.assertEqual(plat.exe_name("pg_ctl"), "pg_ctl")
                self.assertEqual(plat.venv_python("V", gui=True), Path("V/bin/python"))
                self.assertEqual(plat.venv_bin("V", "hindsight-api"), Path("V/bin/hindsight-api"))

    def test_ollama_places_include_the_one_jazai_installs(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "L"}), mock.patch.object(plat, "system", return_value="windows"):
            self.assertIn(Path("L") / "Programs" / "JazAI" / "ollama" / "ollama.exe", plat.ollama_candidates())
        with mock.patch.object(plat, "system", return_value="macos"):
            self.assertIn(Path("/opt/homebrew/bin/ollama"), plat.ollama_candidates())
        with mock.patch.object(plat, "system", return_value="linux"):
            self.assertIn(Path("/usr/local/bin/ollama"), plat.ollama_candidates())

    def test_default_targets_keep_the_same_four_apps_everywhere(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "L"}), mock.patch.object(plat, "system", return_value="windows"):
            targets = plat.default_targets()
        self.assertEqual(targets["apps"], {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe",
                                           "file explorer": "explorer.exe"})
        self.assertEqual(targets["folders"]["jazai"], "%LOCALAPPDATA%\\JazAI")
        for system in ("linux", "macos"):
            with mock.patch.object(plat, "system", return_value=system), mock.patch.object(plat.shutil, "which", return_value=None):
                targets = plat.default_targets()
            self.assertEqual(set(targets["apps"]), {"notepad", "calculator", "paint", "file explorer"})
            for value in targets["folders"].values():
                self.assertTrue(os.path.isabs(value), value)
        with mock.patch.object(plat, "system", return_value="macos"):
            self.assertEqual(plat.default_targets()["apps"]["notepad"], "TextEdit")

    def test_linux_picks_an_installed_program(self):
        with mock.patch.object(plat, "system", return_value="linux"), \
                mock.patch.object(plat.shutil, "which", side_effect=lambda n: "/usr/bin/" + n if n in ("kate", "kcalc") else None):
            apps = plat.default_targets()["apps"]
        self.assertEqual((apps["notepad"], apps["calculator"]), ("kate", "kcalc"))


class Opening(unittest.TestCase):
    def test_open_commands(self):
        with mock.patch.object(plat, "system", return_value="macos"):
            self.assertEqual(plat.open_path_command("/x"), ["open", "/x"])
        with mock.patch.object(plat, "system", return_value="linux"):
            self.assertEqual(plat.open_path_command("/x"), ["xdg-open", "/x"])

    def test_missing_helper_is_a_clear_error(self):
        with mock.patch.object(plat, "system", return_value="linux"), mock.patch.object(plat.shutil, "which", return_value=None):
            with self.assertRaises(OSError):
                plat.open_path("/x")
            with self.assertRaises(OSError):
                plat.open_in_editor("/x")

    def test_start_app_command(self):
        with mock.patch.object(plat, "system", return_value="macos"), mock.patch.object(plat.shutil, "which", return_value=None):
            self.assertEqual(plat.start_app_command("TextEdit"), ["open", "-a", "TextEdit"])
        with mock.patch.object(plat, "system", return_value="linux"), mock.patch.object(plat.shutil, "which", return_value=None):
            self.assertIsNone(plat.start_app_command("nothing-like-this"))
        with mock.patch.object(plat, "system", return_value="linux"), mock.patch.object(plat.shutil, "which", return_value="/usr/bin/gedit"):
            self.assertEqual(plat.start_app_command("gedit"), ["/usr/bin/gedit"])

    def test_keys(self):
        with mock.patch.object(plat, "system", return_value="macos"):
            command = plat.key_command("volume_up")
            self.assertEqual(command[:2], ["osascript", "-e"])
            self.assertIn("Music", plat.key_command("next")[2])
        have = lambda *names: mock.patch.object(plat.shutil, "which", side_effect=lambda n: "/bin/" + n if n in names else None)
        with mock.patch.object(plat, "system", return_value="linux"):
            with have("pactl", "playerctl"):
                self.assertEqual(plat.key_command("volume_down")[:2], ["pactl", "set-sink-volume"])
                self.assertEqual(plat.key_command("play_pause"), ["playerctl", "play-pause"])
            with have("amixer"):
                self.assertEqual(plat.key_command("volume_mute")[0], "amixer")
                with self.assertRaises(OSError):
                    plat.key_command("next")                      # no playerctl
            with have():
                with self.assertRaises(OSError):
                    plat.key_command("volume_up")


class Hardware(unittest.TestCase):
    def test_macos_memory_and_cpu_through_sysctl(self):
        def run(command, **kw):
            return subprocess.CompletedProcess(command, 0, stdout="17179869184\n" if "hw.memsize" in command else "Apple M2\n")
        self.assertEqual(plat.total_ram_bytes_macos(run), 17179869184)
        with mock.patch.object(plat, "system", return_value="macos"):
            self.assertEqual(plat.cpu_name(run), "Apple M2")

    def test_sysctl_failure_is_not_fatal(self):
        def run(command, **kw):
            raise OSError("no sysctl")
        self.assertIsNone(plat.total_ram_bytes_macos(run))
        with mock.patch.object(plat, "system", return_value="macos"):
            self.assertEqual(plat.cpu_name(run), "")


@unittest.skipUnless(POSIX, "Unix process groups")
class Processes(unittest.TestCase):
    def test_terminate_tree_stops_a_service_and_its_children(self):
        code = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); time.sleep(60)"
        process = subprocess.Popen([sys.executable, "-c", code], **plat.service_kwargs())
        time.sleep(0.5)
        plat.terminate_tree(process, 10)
        self.assertIsNotNone(process.poll())

    def test_never_signals_its_own_process_group(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])    # same group as the tests
        try:
            with mock.patch.object(plat.os, "killpg") as killpg:
                plat.terminate_tree(process, 10)
            killpg.assert_not_called()
            self.assertIsNotNone(process.poll())
        finally:
            if process.poll() is None:
                process.kill()

    def test_pid_running(self):
        self.assertTrue(plat.pid_running(os.getpid()))
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        self.assertFalse(plat.pid_running(process.pid))

    def test_flags(self):
        with mock.patch.object(plat, "system", return_value="linux"):
            self.assertEqual(plat.no_window_flags(), 0)
            self.assertEqual(plat.detached_kwargs(), {"start_new_session": True})
            self.assertEqual(plat.service_kwargs(), {"start_new_session": True})


if __name__ == "__main__":
    unittest.main()
