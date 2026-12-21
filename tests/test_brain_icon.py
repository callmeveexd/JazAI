import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtGui import QImage, QTextDocument
    from PySide6.QtWidgets import QApplication
    from app.ui import brain_view
except Exception:
    brain_view = None


@unittest.skipIf(brain_view is None, "PySide6 not available")
class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def lit_pixels(self, button):
        image = QImage(button.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        button.render(image)
        return [(x, y) for x in range(image.width()) for y in range(image.height())
                if image.pixelColor(x, y).getRgb()[:3] == (232, 234, 240)]

    def test_minus_and_plus_are_centred(self):
        button = brain_view.MinimizeButton()
        for collapsed in (False, True):
            button.set_collapsed(collapsed)
            pixels = self.lit_pixels(button)
            self.assertTrue(pixels)
            xs = [p[0] for p in pixels]
            ys = [p[1] for p in pixels]
            self.assertAlmostEqual((min(xs) + max(xs)) / 2, (button.width() - 1) / 2, delta=1.0)
            self.assertAlmostEqual((min(ys) + max(ys)) / 2, (button.height() - 1) / 2, delta=1.0)
        self.assertGreater(len(self.lit_pixels(button)), 0)

    def test_plus_has_more_ink_than_minus(self):
        button = brain_view.MinimizeButton()
        button.set_collapsed(False)
        minus = len(self.lit_pixels(button))
        button.set_collapsed(True)
        self.assertGreater(len(self.lit_pixels(button)), minus)

    def test_page_buttons_follow_the_panel_state(self):
        page = brain_view.BrainPage("b", "http://x", QTextDocument(), lambda t: None, lambda w, ok, fail: None)
        page.resize(1000, 700)
        page.toggle_picker()
        self.assertTrue(page.picker_toggle.collapsed)
        page.toggle_picker()
        self.assertFalse(page.picker_toggle.collapsed)
        page.toggle_explore()
        self.assertTrue(page.explore_toggle.collapsed)


if __name__ == "__main__":
    unittest.main()
