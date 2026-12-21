import tempfile
import unittest
from pathlib import Path

import installer_stub as stub


class StubTests(unittest.TestCase):
    def test_default_is_install(self):
        cmd = stub.build_command(Path("x.ps1"), [])
        self.assertEqual(cmd[-2:], ["-Action", "install"])
        self.assertIn("Bypass", cmd)

    def test_action_and_flags(self):
        cmd = stub.build_command(Path("x.ps1"), ["update", "--yes", "--no-voice"])
        self.assertIn("update", cmd)
        self.assertIn("-Yes", cmd)
        self.assertIn("-NoVoice", cmd)

    def test_unknown_things_are_refused(self):
        with self.assertRaises(SystemExit):
            stub.build_command(Path("x.ps1"), ["format-disk"])
        with self.assertRaises(SystemExit):
            stub.build_command(Path("x.ps1"), ["install", "--file", "evil"])

    def test_extract_copies_every_file(self):
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            script = stub.extract(Path(tmp) / "out", here)
            self.assertTrue(script.is_file())
            for name in stub.FILES:
                self.assertTrue((Path(tmp) / "out" / name).is_file(), name)

    def test_ps1_accepts_every_flag_the_stub_sends(self):
        text = (Path(__file__).resolve().parent / "JazAI-Setup.ps1").read_text(encoding="utf-8-sig")
        for flag in stub.FLAGS.values():
            self.assertIn("[switch]$" + flag[1:], text, flag)


if __name__ == "__main__":
    unittest.main()
