import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication
    from app.ui import sprite
except ImportError:
    sprite = None


class Screen:
    def __init__(self, *rect):
        self.rect = QRect(*rect)

    def availableGeometry(self):
        return self.rect


@unittest.skipIf(sprite is None, "PySide6 is not available")
class MonitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        main, second = Screen(0, 0, 1920, 1040), Screen(1920, 0, 1920, 1040)
        for patch in (mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}),
                      mock.patch.object(sprite.QApplication, "primaryScreen", return_value=main),
                      mock.patch.object(sprite.QApplication, "screens", return_value=[main, second]),
                      mock.patch.object(sprite.QApplication, "screenAt",
                                        side_effect=lambda p: next((s for s in (main, second) if s.rect.contains(p)), None))):
            patch.start()
            self.addCleanup(patch.stop)

    def open(self, **saved):
        sprite.save_settings(**saved)
        window = sprite.SpriteWindow()
        self.addCleanup(window.deleteLater)
        return window

    def test_the_orb_stays_on_the_second_monitor(self):
        window = self.open(x=2500, y=300)
        self.assertEqual((window.x(), window.y()), (2500, 300))
        window.quick.place_near(window)
        self.assertGreater(window.quick.x(), 1920)

    def test_an_unplugged_monitor_or_a_silly_position_brings_it_back(self):
        for x in (9000, 10 ** 12):
            window = self.open(x=x, y=300)
            self.assertTrue(QRect(0, 0, 1920, 1040).contains(window.pos()), x)


if __name__ == "__main__":
    unittest.main()
