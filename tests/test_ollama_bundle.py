import hashlib
import importlib.util
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


builder = load("build_ollama_cpu_t", ROOT / "tools" / "build_ollama_cpu.py")
setup = load("jazai_setup_t", ROOT / "setup" / "jazai_setup.py")
stub = load("installer_stub_t", ROOT / "setup" / "installer_stub.py")


def official_zip(path, with_cpu=True):
    names = {
        "ollama.exe": b"exe",
        "lib/ollama/ggml-base.dll": b"base",
        "lib/ollama/GO_LICENSE": b"go",
        "lib/ollama/cuda_v12/ggml-cuda.dll": b"x" * 50,
        "lib/ollama/cuda_v13/ggml-cuda.dll": b"x" * 50,
        "lib/ollama/rocm/ggml-hip.dll": b"x",
        "lib/ollama/vulkan/ggml-vulkan.dll": b"x",
    }
    if with_cpu:
        names["lib/ollama/ggml-cpu-haswell.dll"] = b"cpu"
        names["lib/ollama/ggml-cpu-x64.dll"] = b"cpu"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("lib/", b"")
        for name, data in names.items():
            z.writestr(name, data)


class TrimTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_graphics_libraries_go_and_cpu_libraries_stay(self):
        official_zip(self.tmp / "o.zip")
        builder.strip(self.tmp / "o.zip", self.tmp / "t.zip", "0.40.24", "MIT License\n...")
        names = zipfile.ZipFile(self.tmp / "t.zip").namelist()
        self.assertIn("ollama.exe", names)
        self.assertIn("lib/ollama/ggml-cpu-haswell.dll", names)
        self.assertIn("lib/ollama/GO_LICENSE", names)
        self.assertIn("OLLAMA_LICENSE.txt", names)
        self.assertFalse([n for n in names if "cuda" in n or "rocm" in n or "vulkan" in n])

    def test_the_same_input_gives_the_same_file(self):
        official_zip(self.tmp / "o.zip")
        builder.strip(self.tmp / "o.zip", self.tmp / "a.zip", "1", "MIT License")
        builder.strip(self.tmp / "o.zip", self.tmp / "b.zip", "1", "MIT License")
        self.assertEqual((self.tmp / "a.zip").read_bytes(), (self.tmp / "b.zip").read_bytes())

    def test_a_zip_without_cpu_libraries_or_exe_is_refused(self):
        official_zip(self.tmp / "o.zip", with_cpu=False)
        with self.assertRaises(SystemExit):
            builder.strip(self.tmp / "o.zip", self.tmp / "t.zip", "1", "MIT License")
        with zipfile.ZipFile(self.tmp / "bad.zip", "w") as z:
            z.writestr("lib/ollama/ggml-cpu-x64.dll", b"x")
        with self.assertRaises(SystemExit):
            builder.strip(self.tmp / "bad.zip", self.tmp / "t.zip", "1", "MIT License")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.env = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "HOME", "USERPROFILE", "PROGRAMFILES")}
        os.environ.update(LOCALAPPDATA=str(self.tmp / "Local"), HOME=str(self.tmp / "Home"),
                          USERPROFILE=str(self.tmp / "Home"), PROGRAMFILES=str(self.tmp / "PF"))
        official_zip(self.tmp / "o.zip")
        self.pack = self.tmp / "bundle" / "JazAI-Ollama-CPU-1.zip"
        self.pack.parent.mkdir()
        builder.strip(self.tmp / "o.zip", self.pack, "1", "MIT License")
        self.digest = hashlib.sha256(self.pack.read_bytes()).hexdigest()
        self.ctx = setup.Context(yes=True)
        self.ctx.log = lambda text="": None
        self.ctx.lock = {"ollama": {"version": "1", "file": "OllamaSetup.exe", "url": "x", "sha256": "ab", "size": 1},
                         "ollama_cpu": {"version": "1", "file": self.pack.name, "sha256": self.digest}}

    def tearDown(self):
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._dir.cleanup()

    def run_step(self):
        with mock.patch.object(setup, "HERE", self.pack.parent), mock.patch.object(setup.shutil, "which", return_value=None):
            setup.step_ollama(self.ctx)

    def test_the_bundled_copy_is_unpacked_and_found(self):
        self.run_step()
        exe = self.ctx.paths.root / "ollama" / "ollama.exe"
        self.assertTrue(exe.is_file())
        with mock.patch.object(setup.shutil, "which", return_value=None):
            self.assertEqual(setup.find_ollama(self.ctx), str(exe))
        self.assertFalse((self.ctx.paths.root / "ollama.new").exists())

    def test_an_existing_ollama_is_left_alone(self):
        with mock.patch.object(setup, "HERE", self.pack.parent), mock.patch.object(setup.shutil, "which", return_value="C:/x/ollama.exe"):
            setup.step_ollama(self.ctx)
        self.assertFalse((self.ctx.paths.root / "ollama").exists())

    def test_a_changed_package_is_refused(self):
        self.ctx.lock["ollama_cpu"]["sha256"] = "0" * 64
        with self.assertRaises(setup.SetupError):
            self.run_step()
        self.assertFalse((self.ctx.paths.root / "ollama").exists())

    def test_without_a_pinned_package_it_falls_back_to_the_full_installer(self):
        del self.ctx.lock["ollama_cpu"]["sha256"]
        self.ctx.ask = lambda *a, **k: False
        with self.assertRaises(setup.SetupError) as caught:
            self.run_step()
        self.assertIn("required", str(caught.exception))

    def test_running_setup_again_leaves_the_installed_copy_alone(self):
        self.run_step()
        marker = self.ctx.paths.root / "ollama" / "marker.txt"
        marker.write_text("x")
        self.run_step()
        self.assertTrue(marker.exists())

    def test_dry_run_changes_nothing(self):
        self.ctx.dry_run = True
        self.run_step()
        self.assertFalse((self.ctx.paths.root / "ollama").exists())

    def test_the_setup_exe_carries_the_package_out(self):
        bundle = self.tmp / "bundle"
        for name in stub.FILES:
            (bundle / name).write_text("x")
        out = self.tmp / "out"
        stub.extract(out, bundle)
        self.assertTrue((out / self.pack.name).is_file())


if __name__ == "__main__":
    unittest.main()
