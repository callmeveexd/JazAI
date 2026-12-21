import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication
    from app.ui import brain_view
except Exception:
    brain_view = None


def graph(n=30):
    nodes = [{"key": "b:%d" % i, "bank": "b", "id": str(i), "label": "A rather long memory title number %d that will not fit" % i,
              "text": "t%d" % i, "context": "", "date": "", "entities": [], "color": "#90caf9", "fact": "world"} for i in range(n)]
    edges = [{"a": "b:%d" % i, "b": "b:%d" % (i + 1), "type": "semantic", "weight": 1.0, "color": "#4cc9f0"} for i in range(n - 1)]
    return {"nodes": nodes, "edges": edges, "banks": ["b"]}


@unittest.skipIf(brain_view is None, "PySide6 not available")
class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def page(self):
        page = brain_view.BrainPage("b", "http://127.0.0.1:1", QTextDocument(), lambda t: None, lambda w, ok, fail: None)
        page.resize(1300, 800)
        page.show()
        page.view.set_graph(graph(), "b")
        page.refresh_explore()
        page.fit_picker()
        return page

    def test_lists_do_not_scroll_sideways_and_show_counts_first(self):
        page = self.page()
        self.assertEqual(page.hub_list.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        self.assertEqual(page.neighbor_list.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        first = page.hub_list.item(0)
        self.assertRegex(first.text(), r"^\d+\s+\u00b7\s+A rather long")
        self.assertIn("memory title number", first.toolTip())

    def test_minimizing_the_brain_picker_pulls_the_explore_panel_up(self):
        page = self.page()
        full_height, explore_top = page.picker.height(), page.explore.y()
        page.toggle_picker()
        self.assertFalse(page.picker_body.isVisible())
        self.assertLess(page.picker.height(), full_height)
        self.assertLess(page.explore.y(), explore_top)
        self.assertEqual(page.picker_toggle.text(), "+")
        page.toggle_picker()
        self.assertTrue(page.picker_body.isVisible())
        self.assertEqual(page.picker.height(), full_height)
        self.assertEqual(page.picker_toggle.text(), "\u2013")

    def test_minimizing_the_explore_panel_shrinks_it_to_its_title(self):
        page = self.page()
        full = page.explore.height()
        page.toggle_explore()
        self.assertFalse(page.tabs.isVisible())
        self.assertLess(page.explore.height(), 60)
        page.toggle_explore()
        self.assertTrue(page.tabs.isVisible())
        self.assertEqual(page.explore.height(), full)

    def test_chat_minimize_still_works(self):
        page = self.page()
        self.assertEqual(page.hide_button.text(), "Minimize")
        page.toggle_chat()
        self.assertEqual(page.hide_button.text(), "Show chat")
        self.assertFalse(page.chat_line.isVisible())
        page.toggle_chat()
        self.assertTrue(page.chat_line.isVisible())

    def test_resize_keeps_collapsed_panels_collapsed(self):
        page = self.page()
        page.toggle_explore()
        page.resize(1500, 900)
        self.assertLess(page.explore.height(), 60)


if __name__ == "__main__":
    unittest.main()
