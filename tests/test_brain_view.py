import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from app.ui import brain_view
except Exception:
    brain_view = None


def graph(n=30):
    nodes = [{"key": "b:%d" % i, "bank": "b", "label": "m%d" % i, "text": "memory %d" % i, "context": "", "date": "",
              "color": "#90caf9"} for i in range(n)]
    edges = [{"a": "b:%d" % i, "b": "b:%d" % ((i + 1) % n), "type": "entity", "weight": 1.0, "color": "#7a8499"} for i in range(n)]
    return {"nodes": nodes, "edges": edges, "banks": ["b"]}


@unittest.skipIf(brain_view is None, "PySide6 not available")
class BrainViewSmooth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def make(self):
        view = brain_view.BrainMapView()
        view.resize(800, 500)
        view.set_graph(graph(), "b")
        return view

    def render(self, view):
        image = QImage(view.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        view.render(image)
        return image

    def test_paints_nodes(self):
        view = self.make()
        image = self.render(view)
        seen = {image.pixel(x, y) for x in range(0, 800, 7) for y in range(0, 500, 7)}
        self.assertGreater(len(seen), 5)

    def test_rotation_follows_the_clock_and_is_capped(self):
        view = self.make()
        view._last_tick -= 10          # a long stall must not make the map jump
        before = view.yaw
        view._tick()
        step = view.yaw - before
        self.assertGreater(step, 0)
        self.assertLessEqual(step, 0.15 * 0.1 + 1e-9)

    def test_tiny_rotation_moves_points_tiny_amounts(self):
        view = self.make()
        first = dict(view.project_all())
        view.yaw += 0.001
        second = view.project_all()
        for key, (x, y, _f, _d) in first.items():
            self.assertLess(abs(second[key][0] - x) + abs(second[key][1] - y), 2.0)


if __name__ == "__main__":
    unittest.main()
