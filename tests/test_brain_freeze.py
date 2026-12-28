import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication, QDialog
    from app.core import brain_graph
    from app.ui import brain_copy_dialog, brain_view
except ImportError:
    brain_view = None


def graph(bank, count=12):
    return brain_graph.normalize_graph(bank, {
        "nodes": [{"data": {"id": str(i), "text": "memory %d" % i}} for i in range(count)],
        "edges": [{"data": {"source": str(i), "target": str((i + 1) % count)}} for i in range(count)]})


@unittest.skipIf(brain_view is None, "PySide6 is not available")
class BrainFreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tasks = []
        self.page = brain_view.BrainPage("b", "http://x", QTextDocument(), lambda t: None,
                                         lambda work, ok, fail: self.tasks.append((work, ok, fail)))
        self.addCleanup(self.page.deleteLater)
        for name, value in (("list_banks", lambda base: [{"id": b, "name": b, "count": 12} for b in ("b", "c")]),
                            ("fetch_graph", lambda bank, base: graph(bank))):
            patch = mock.patch.object(brain_view.brain_graph, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_task(self):
        work, ok, _fail = self.tasks.pop(0)
        result = work()
        with mock.patch.object(brain_graph.ForceLayout, "settle", side_effect=AssertionError("layout on the window's thread")):
            ok(result)

    def test_the_layout_is_worked_out_in_the_task(self):
        self.page.reload()
        self.run_task()
        self.assertEqual(len(self.page.view.pos), 12)
        self.page.reload()                          # same memories: nothing moves
        before = dict(self.page.view.pos)
        self.run_task()
        self.assertEqual(before, self.page.view.pos)

    def test_the_sliders_settle_in_the_task_and_an_old_answer_is_dropped(self):
        self.page.reload()
        self.run_task()
        before = dict(self.page.view.pos)
        with mock.patch.object(brain_graph.ForceLayout, "settle", side_effect=AssertionError("layout on the window's thread")):
            self.page.view.set_forces(2.0, 2.0)
            self.page.view.set_forces(0.5, 2.0)
        self.run_task()
        self.assertEqual(before, self.page.view.pos)
        self.run_task()
        self.assertNotEqual(before, self.page.view.pos)

    def test_a_brain_ticked_while_loading_is_shown(self):
        self.page.reload()
        self.page._toggle("c", True)
        self.run_task()
        self.run_task()
        self.assertEqual(self.page.view.banks, ["b", "c"])
        self.assertEqual(self.tasks, [])

    def test_slow_drawing_leaves_time_for_everything_else(self):
        self.page.view._pace(200)
        self.assertGreaterEqual(self.page.view.timer.interval(), 500)
        self.page.view._pace(5)
        self.assertEqual(self.page.view.timer.interval(), brain_view.FRAME_MS)

    def test_the_copy_window_is_released(self):
        items = [{"key": "k", "label": "l", "text": "t", "duplicate": False}]
        with mock.patch.object(brain_view.CopyDialog, "exec", return_value=QDialog.DialogCode.Rejected), \
                mock.patch.object(brain_view.CopyDialog, "deleteLater") as released:
            self.page._copy_loaded(({"id": "c", "name": "c"}, items))
        released.assert_called_once()

    def test_tick_all_is_quick_with_many_memories(self):
        items = [{"key": str(i), "label": "l", "text": "t%d" % i, "duplicate": False} for i in range(1000)]
        dialog = brain_copy_dialog.CopyDialog("x", items)
        with mock.patch.object(dialog, "ticked", wraps=dialog.ticked) as counted:
            dialog.set_shown(True)
        self.assertLess(counted.call_count, 3)
        self.assertEqual(len(dialog.ticked()), 1000)


if __name__ == "__main__":
    unittest.main()
