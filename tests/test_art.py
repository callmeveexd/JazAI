import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_art  # noqa: E402

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 466 466" data-ring="#FFFFFF" data-loop-ms="1000">'
       '<g class="frame" data-ms="0">%s</g>%s</svg>')
BOX = '<path id="a" fill="#FF0000" d="M 223 223 h 20 v 20 h -20 z"/>'


class Compiler(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.svg"
            p.write_text(text, encoding="utf-8")
            return make_art.read(p)

    def test_art_header_matches_the_drawings(self):
        self.assertEqual(make_art.OUT.read_text(encoding="utf-8"), make_art.header())

    def test_order_matches_the_looks_in_the_firmware(self):
        rig = (ROOT / "firmware" / "JazAI_Companion" / "rig.h").read_text(encoding="utf-8")
        looks = rig.split("enum Look {")[1].split("LOOK_COUNT")[0]
        self.assertEqual([n.split()[0].strip().lower()[5:] for n in looks.split(",") if n.strip()], make_art.ORDER)

    def test_outline_is_resampled_around_the_middle(self):
        shape = self.read(SVG % (BOX, ""))["shapes"][0]
        self.assertEqual(len(shape["points"]), 2 * make_art.POINTS)
        self.assertEqual((min(shape["points"]), max(shape["points"])), (-40, 40))
        self.assertEqual(shape["color"], 0xF800)

    def test_transforms_and_relative_curves(self):
        moved = BOX.replace("<path", '<path transform="translate(10,0)"')
        self.assertEqual(self.read(SVG % (moved, ""))["shapes"][0]["points"][0], 0)
        self.assertGreater(len(make_art.path_points("m 0 0 c 1 1 2 2 3 0 s 2 -2 3 0 q 1 1 2 0 t 2 0 z")), 40)

    def test_mistakes_are_explained(self):
        for text, words in ((SVG % (BOX, '<g class="frame" data-ms="500"></g>'), "same shapes"),
                            (SVG % (BOX.replace("h 20", "a 1 1 0 0 1 2 2"), ""), "arcs"),
                            (SVG % ('<circle id="c" r="3"/>', ""), "convert"),
                            (SVG % (BOX.replace("#FF0000", "red"), ""), "#RRGGBB")):
            with self.assertRaisesRegex(make_art.ArtError, words):
                self.read(text)


class Renderer(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "needs g++")
    def test_every_animation_fits_every_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "vector_test"
            here = ROOT / "tests" / "firmware"
            subprocess.run(["g++", "-std=gnu++17", "-O1", "-I", str(here), "-I", str(ROOT / "firmware" / "JazAI_Companion"),
                            str(here / "vector_test.cpp"), "-o", str(exe)], check=True)
            done = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
