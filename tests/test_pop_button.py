import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
    from app.ui.hud import HudHeader
    from app.ui.sprite import SpriteWindow
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class PopButtonTests(unittest.TestCase):
    def test_the_button_follows_the_orb_window(self):
        app = QApplication.instance() or QApplication([])
        header, orb = HudHeader("JazAI Chat", "model"), SpriteWindow()
        orb.popped.connect(header.set_popped)
        for _ in range(2):
            orb.show()
            app.processEvents()
            self.assertEqual(header.pop_button.text(), "Pop in")
            self.assertIn("#90caf9", header.pop_button.styleSheet())
            orb.hide()
            app.processEvents()
            self.assertEqual((header.pop_button.text(), header.pop_button.styleSheet()), ("Pop out", ""))
        orb.close()
        header.deleteLater()


if __name__ == "__main__":
    unittest.main()
