import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


setup = load("jazai_setup_p", ROOT / "setup" / "jazai_setup.py")
stub = load("installer_stub_p", ROOT / "setup" / "installer_stub.py")
builder = load("build_offline_pack_p", ROOT / "tools" / "build_offline_pack.py")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.env = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "HOME", "USERPROFILE", "OLLAMA_MODELS")}
        os.environ.update(LOCALAPPDATA=str(self.tmp / "Local"), HOME=str(self.tmp / "Home"), USERPROFILE=str(self.tmp / "Home"),
                          OLLAMA_MODELS=str(self.tmp / "ollama-models"))

    def tearDown(self):
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._dir.cleanup()

    def ctx(self, pack=None, **kw):
        ctx = setup.Context(yes=True, offline_dir=pack, **kw)
        ctx.log = lambda text="": None
        return ctx

    def make_pack(self, model_parts=False, name="pack"):
        pack = self.tmp / name
        (pack / "wheels").mkdir(parents=True)
        (pack / "wheels" / "a-1.whl").write_bytes(b"wheel")
        blob_data = b"model-bytes" * 1000
        config = b'{"x":1}'
        layers = {sha(blob_data): blob_data, sha(config): config}
        blobs = pack / "models" / "blobs"
        blobs.mkdir(parents=True)
        for digest, data in layers.items():
            if model_parts and data is blob_data:
                half = len(data) // 2
                (blobs / ("sha256-%s.part01" % digest)).write_bytes(data[:half])
                (blobs / ("sha256-%s.part02" % digest)).write_bytes(data[half:])
            else:
                (blobs / ("sha256-" + digest)).write_bytes(data)
        manifest = {"config": {"digest": "sha256:" + sha(config)}, "layers": [{"digest": "sha256:" + sha(blob_data)}]}
        target = pack / "models" / "manifests" / "registry.ollama.ai" / "library" / "tiny" / "2b"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(manifest))
        (pack / "MANIFEST.json").write_text(json.dumps({"files": {"wheels/a-1.whl": sha(b"wheel")}}))
        return pack, sha(blob_data)


class PackTests(Base):
    def test_a_good_pack_is_accepted_and_gives_pip_arguments(self):
        pack, _ = self.make_pack()
        ctx = self.ctx(pack)
        self.assertEqual(setup.offline_pip_args(ctx, "wheels"), ["--no-index", "--find-links", str(pack / "wheels")])
        self.assertEqual(setup.offline_pip_args(ctx, "voice-wheels"), [])

    def test_no_pack_means_normal_pip(self):
        self.assertEqual(setup.offline_pip_args(self.ctx(), "wheels"), [])
        self.assertEqual(setup.offline_pip_args(self.ctx(self.tmp), "wheels"), [])

    def test_a_changed_or_missing_file_refuses_the_whole_pack(self):
        pack, _ = self.make_pack()
        (pack / "wheels" / "a-1.whl").write_bytes(b"tampered")
        with self.assertRaises(setup.SetupError):
            setup.offline_pip_args(self.ctx(pack), "wheels")
        pack2, _ = self.make_pack(name="pack2")
        (pack2 / "wheels" / "a-1.whl").unlink()
        with self.assertRaises(setup.SetupError):
            setup.verified_pack(self.ctx(pack2))

    def test_an_unsafe_manifest_path_is_refused(self):
        pack, _ = self.make_pack()
        (pack / "MANIFEST.json").write_text(json.dumps({"files": {"../outside.txt": "00"}}))
        with self.assertRaises(setup.SetupError):
            setup.verified_pack(self.ctx(pack))


class ModelTests(Base):
    def test_the_model_is_copied_and_checked(self):
        pack, digest = self.make_pack()
        self.assertTrue(setup.import_offline_model(self.ctx(pack), "tiny:2b"))
        models = self.tmp / "ollama-models"
        self.assertEqual((models / "blobs" / ("sha256-" + digest)).read_bytes(), b"model-bytes" * 1000)
        self.assertTrue((models / "manifests" / "registry.ollama.ai" / "library" / "tiny" / "2b").is_file())

    def test_split_pieces_are_joined(self):
        pack, digest = self.make_pack(model_parts=True)
        self.assertTrue(setup.import_offline_model(self.ctx(pack), "tiny:2b"))
        self.assertEqual((self.tmp / "ollama-models" / "blobs" / ("sha256-" + digest)).read_bytes(), b"model-bytes" * 1000)

    def test_a_corrupt_piece_installs_nothing(self):
        pack, digest = self.make_pack(model_parts=True)
        part = pack / "models" / "blobs" / ("sha256-%s.part02" % digest)
        part.write_bytes(b"bad")
        with self.assertRaises(setup.SetupError):
            setup.import_offline_model(self.ctx(pack), "tiny:2b")
        self.assertFalse((self.tmp / "ollama-models" / "manifests").exists())
        self.assertFalse(list((self.tmp / "ollama-models" / "blobs").glob("*.tmp")))

    def test_other_models_and_no_pack_do_nothing(self):
        pack, _ = self.make_pack()
        self.assertFalse(setup.import_offline_model(self.ctx(pack), "other:1b"))
        self.assertFalse(setup.import_offline_model(self.ctx(pack), "someone/model:1b"))
        self.assertFalse(setup.import_offline_model(self.ctx(), "tiny:2b"))

    def test_an_installed_model_is_not_copied_again(self):
        pack, _ = self.make_pack()
        self.assertTrue(setup.import_offline_model(self.ctx(pack), "tiny:2b"))
        blobs = list((self.tmp / "ollama-models" / "blobs").iterdir())
        for blob in blobs:
            blob.write_bytes(b"x")
        self.assertTrue(setup.import_offline_model(self.ctx(pack), "tiny:2b"))
        self.assertEqual({b.read_bytes() for b in blobs}, {b"x"})


class CarriedFileTests(Base):
    def test_a_file_carried_in_the_setup_is_used_before_downloading(self):
        carried = self.tmp / "carried"
        carried.mkdir()
        (carried / "thing.bin").write_bytes(b"data")
        entry = {"file": "thing.bin", "url": "http://127.0.0.1:9/never", "sha256": sha(b"data")}
        ctx = self.ctx()
        with mock.patch.object(setup, "HERE", carried):
            self.assertEqual(setup.fetch(ctx, entry), carried / "thing.bin")
            entry["sha256"] = "0" * 64
            with self.assertRaises(setup.SetupError):
                setup.fetch(ctx, entry)


class StubTests(Base):
    def test_offline_dir_is_passed_on_and_checked(self):
        command = stub.build_command(Path("x.ps1"), ["install", "--offline-dir", "D:\\pack", "--yes"])
        self.assertIn("-OfflineDir", command)
        self.assertEqual(command[command.index("-OfflineDir") + 1], "D:\\pack")
        self.assertIn("-Yes", command)
        with self.assertRaises(SystemExit):
            stub.build_command(Path("x.ps1"), ["--offline-dir"])

    def test_extract_carries_installers_app_and_ollama(self):
        source = self.tmp / "src"
        source.mkdir()
        for name in stub.FILES:
            (source / name).write_text("x")
        carried = ["python-3.14.11-amd64.exe", "python-3.13.9-amd64.exe", "JazAI-0.1.9.zip", "JazAI-Ollama-CPU-0.40.24.zip"]
        for name in carried + ["unrelated.txt"]:
            (source / name).write_text("x")
        out = self.tmp / "out"
        stub.extract(out, source)
        for name in carried:
            self.assertTrue((out / name).is_file(), name)
        self.assertFalse((out / "unrelated.txt").exists())

    def test_a_pack_next_to_the_exe_is_found(self):
        pack = self.tmp / "JazAI-Offline-Pack"
        pack.mkdir()
        (pack / "MANIFEST.json").write_text("{}")
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", str(self.tmp / "JazAI-Setup.exe")):
            self.assertEqual(stub.find_pack([]), pack)
            self.assertIsNone(stub.find_pack(["--offline-dir", "x"]))


class BuilderTests(Base):
    def test_model_copy_splits_big_files_and_refuses_a_missing_model(self):
        models = self.tmp / "ollama-models"
        (models / "blobs").mkdir(parents=True)
        data = b"y" * 10
        digest = sha(data)
        (models / "blobs" / ("sha256-" + digest)).write_bytes(data)
        config = b"{}"
        (models / "blobs" / ("sha256-" + sha(config))).write_bytes(config)
        manifest = models / "manifests" / "registry.ollama.ai" / "library" / "m" / "1b"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"config": {"digest": "sha256:" + sha(config)}, "layers": [{"digest": "sha256:" + digest}]}))
        pack = self.tmp / "pack"
        with mock.patch.object(builder, "PART", 4):
            builder.copy_model("m:1b", pack)
        parts = sorted((pack / "models" / "blobs").glob("sha256-%s.part*" % digest))
        self.assertEqual(b"".join(p.read_bytes() for p in parts), data)
        self.assertEqual(len(parts), 3)
        with self.assertRaises(SystemExit):
            builder.copy_model("missing:1b", pack)

    def test_manifest_lists_every_wheel_with_its_checksum(self):
        pack = self.tmp / "pack"
        (pack / "wheels").mkdir(parents=True)
        (pack / "voice-wheels").mkdir()
        (pack / "wheels" / "a.whl").write_bytes(b"a")
        (pack / "voice-wheels" / "b.whl").write_bytes(b"b")
        self.assertEqual(builder.write_manifest(pack), 2)
        files = json.loads((pack / "MANIFEST.json").read_text())["files"]
        self.assertEqual(files, {"wheels/a.whl": sha(b"a"), "voice-wheels/b.whl": sha(b"b")})


if __name__ == "__main__":
    unittest.main()
