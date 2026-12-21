import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from app.ui import hud
except Exception:                      # PySide6 missing: skip
    hud = None


@unittest.skipIf(hud is None, "PySide6 not available")
class HudTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_every_state_paints_something(self):
        ring = hud.StatusRing()
        for state in hud.STATES:
            ring.set_state(state)
            image = QImage(ring.size(), QImage.Format.Format_ARGB32)
            image.fill(0)
            ring.render(image)
            seen = {image.pixel(x, y) for x in range(0, 76, 3) for y in range(0, 76, 3)}
            self.assertGreater(len(seen), 2, state)

    def test_timer_runs_only_when_visible_and_active(self):
        ring = hud.StatusRing()
        self.assertFalse(ring._timer.isActive())          # hidden
        ring.show()
        ring.set_state("thinking")
        self.assertTrue(ring._timer.isActive())
        self.assertEqual(ring._timer.interval(), 40)
        ring.set_state("ready")
        self.assertEqual(ring._timer.interval(), 110)
        ring.set_state("offline")
        self.assertFalse(ring._timer.isActive())
        ring.set_state("thinking")
        ring.hide()
        self.assertFalse(ring._timer.isActive())

    def test_unknown_state_falls_back_to_ready(self):
        header = hud.HudHeader("qwen3.5:2b")
        header.set_state("nonsense")
        self.assertEqual(header.state, "ready")
        self.assertEqual(header.state_chip.text(), "ONLINE")
        self.assertEqual(header.model_chip.text(), "QWEN3.5:2B")
        header.set_model("qwen3.5:9b")
        self.assertEqual(header.model_chip.text(), "QWEN3.5:9B")

    def test_speaking_returns_to_ready_but_not_over_newer_state(self):
        header = hud.HudHeader("m")
        hud.speaking_seconds = lambda _t: 0.05
        header.speaking_for("hi")
        self.assertEqual(header.state, "speaking")
        for _ in range(30):
            QCoreApplication.processEvents()
            import time; time.sleep(0.01)
        self.assertEqual(header.state, "ready")
        header.speaking_for("hi")
        header.set_state("thinking")
        for _ in range(30):
            QCoreApplication.processEvents()
            time.sleep(0.01)
        self.assertEqual(header.state, "thinking")

    def test_speaking_seconds_is_bounded(self):
        import importlib
        importlib.reload(hud)
        self.assertEqual(hud.speaking_seconds(""), 1.0)
        self.assertEqual(hud.speaking_seconds("word " * 5000), 120.0)


if __name__ == "__main__":
    unittest.main()
