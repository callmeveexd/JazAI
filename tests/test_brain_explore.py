import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app.core import brain_graph

try:
    from PySide6.QtCore import QCoreApplication, QPointF, Qt
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication
    from app.ui import brain_view
except Exception:
    brain_view = None


def make_graph(n=12, facts=("world", "experience")):
    nodes = [{"key": "b:%d" % i, "bank": "b", "id": str(i), "label": "memory %d" % i,
              "text": "text about %s %d" % ("coffee" if i % 3 == 0 else "work", i), "context": "", "date": "2026-01-0%d" % (i % 9 + 1),
              "entities": ["Vee"] if i % 2 == 0 else [], "color": "#90caf9" if i % 2 == 0 else "#ff9f43",
              "fact": facts[i % len(facts)]} for i in range(n)]
    edges = [{"a": "b:%d" % i, "b": "b:%d" % (i + 1), "type": "semantic", "weight": 1.0, "color": "#4cc9f0"} for i in range(n - 1)]
    edges.append({"a": "b:0", "b": "b:5", "type": "entity", "weight": 1.0, "color": "#ff69b4"})
    return {"nodes": nodes, "edges": edges, "banks": ["b"]}


class GraphTests(unittest.TestCase):
    def test_fact_types_come_from_table_rows(self):
        raw = {"nodes": [{"data": {"id": "1", "text": "a"}}, {"data": {"id": "2", "text": "b"}}, {"data": {"id": "3", "text": "c"}}],
               "edges": [], "table_rows": [{"id": "1", "fact_type": "world"}, {"id": "2", "fact_type": "experience"}]}
        graph = brain_graph.normalize_graph("b", raw)
        self.assertEqual([n["fact"] for n in graph["nodes"]], ["world", "experience", "memory"])

    def test_force_settings_change_spacing(self):
        g = make_graph(20)

        def spread(**kw):
            layout = brain_graph.ForceLayout(g["nodes"], g["edges"], **kw)
            layout.alpha = 1.0
            layout.settle(300)
            pts = list(layout.positions().values())
            return sum(max(abs(p[0]), abs(p[1]), abs(p[2])) for p in pts) / len(pts)

        self.assertGreater(spread(length=2.0), spread(length=1.0) * 1.2)
        self.assertGreater(spread(repel=2.5), spread(repel=0.5))


@unittest.skipIf(brain_view is None, "PySide6 not available")
class ViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def view(self, n=12):
        view = brain_view.BrainMapView()
        view.resize(900, 600)
        view.set_graph(make_graph(n), "b")
        return view

    def test_filter_hides_nodes_edges_and_picking(self):
        view = self.view()
        view.project_all()
        sx, sy = view.proj["b:1"][:2]
        view.set_hidden_facts({"experience"})                    # odd numbers are 'experience'
        self.assertFalse(view.is_visible("b:1"))
        self.assertTrue(view.is_visible("b:2"))
        self.assertNotEqual(view.node_at(QPointF(sx, sy)), "b:1")
        self.assertFalse(view.edge_visible({"a": "b:1", "b": "b:2", "type": "semantic"}))
        self.assertEqual([k for k, _l, _d in view.hubs(50) if k == "b:1"], [])
        view.set_hidden_links({"semantic"})
        self.assertFalse(view.edge_visible({"a": "b:2", "b": "b:4", "type": "semantic"}))

    def test_selection_is_cleared_when_hidden(self):
        view = self.view()
        got = []
        view.selection_changed.connect(got.append)
        view.focus_node("b:1")
        view.set_hidden_facts({"experience"})
        self.assertIsNone(view.selected)
        self.assertEqual(got[-1], "")

    def test_search_matches_text_label_and_entities(self):
        view = self.view()
        view.set_query("coffee")
        self.assertEqual(view.match, {"b:0", "b:3", "b:6", "b:9"})
        view.set_query("vee")
        self.assertEqual(view.match, {"b:%d" % i for i in range(0, 12, 2)})
        view.set_query("nothing like this")
        self.assertEqual(view.match, set())
        self.assertIsNone(view.first_match())
        view.set_query("")
        self.assertIsNone(view.match)
        view.set_query("coffee")
        self.assertIn(view.first_match(), view.match)

    def test_hubs_sorted_by_links(self):
        view = self.view()
        hubs = view.hubs(3)
        self.assertEqual(len(hubs), 3)
        self.assertEqual(hubs[0][2], max(view.degree.values()))
        self.assertTrue(all(hubs[i][2] >= hubs[i + 1][2] for i in range(2)))

    def test_path_tracing(self):
        view = self.view()
        got = []
        view.path_changed.connect(got.append)
        path = view.trace_path("b:0", "b:5")
        self.assertEqual(path, ["b:0", "b:5"])                    # the direct 'entity' link
        view.set_hidden_links({"entity"})
        path = view.trace_path("b:0", "b:5")
        self.assertEqual(path, ["b:%d" % i for i in range(6)])
        view.set_hidden_facts({"experience"})
        self.assertEqual(view.path, [])                           # filters clear the path
        self.assertEqual(view.trace_path("b:0", "b:6"), [])       # odd nodes hidden: chain is cut
        self.assertEqual(got[-1], [])

    def test_focus_centres_the_memory(self):
        view = self.view()
        view.auto_rotate = False
        view.show()
        view.project_all()
        view.focus_node("b:4")
        for _ in range(80):
            view._tick()
            view.project_all()
        cx, cy = view.view_center()
        sx, sy = view.proj["b:4"][:2]
        self.assertLess(abs(sx - cx) + abs(sy - cy), 3.0)
        self.assertGreaterEqual(view.zoom, 1.59)
        self.assertIsNone(view._focus_goal)
        view.hide()

    def test_force_change_glides_and_ends_at_new_layout(self):
        view = self.view(20)
        view.auto_rotate = False
        view.show()
        before = dict(view.pos)
        view.set_forces(1.0, 2.0)
        self.assertIsNotNone(view._glide)
        end = view._glide["end"]
        for _ in range(20):
            view._tick()
        self.assertIsNone(view._glide)
        self.assertEqual(view.pos.keys(), end.keys())
        self.assertTrue(all(abs(view.pos[k][0] - end[k][0]) < 1e-6 for k in end))
        self.assertNotEqual(before, view.pos)
        view.hide()


@unittest.skipIf(brain_view is None, "PySide6 not available")
class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def page(self):
        page = brain_view.BrainPage("b", "http://127.0.0.1:1", QTextDocument(), lambda t: None, lambda work, ok, fail: None)
        page.resize(1300, 800)
        page.view.set_graph(make_graph(), "b")
        page.refresh_explore()
        return page

    def test_panel_lists_kinds_and_hubs(self):
        page = self.page()
        self.assertEqual(sorted(page.fact_boxes), ["experience", "world"])
        self.assertEqual(page.hub_list.count(), 8)
        self.assertIn("(6)", page.fact_boxes["world"].text())

    def test_fact_checkbox_filters_hubs_and_map(self):
        page = self.page()
        page.fact_boxes["experience"].setChecked(False)
        self.assertEqual(page.hidden_facts, {"experience"})
        self.assertFalse(page.view.is_visible("b:1"))
        keys = [page.hub_list.item(i).data(Qt.UserRole) for i in range(page.hub_list.count())]
        self.assertTrue(all(page.view.is_visible(k) for k in keys))
        page.refresh_explore()                                    # reload keeps the choice
        self.assertFalse(page.fact_boxes["experience"].isChecked())

    def test_search_enter_selects_and_inspector_shows_it(self):
        page = self.page()
        page.search.setText("coffee")
        self.assertIn("4 memories match", page.search_info.text())
        page.search.returnPressed.emit()
        self.assertIsNotNone(page.view.selected)
        self.assertIn("coffee", page.inspector.toPlainText())
        self.assertGreater(page.neighbor_list.count(), 0)
        self.assertEqual(page.tabs.currentIndex(), 2)

    def test_hub_click_and_neighbor_click_focus(self):
        page = self.page()
        item = page.hub_list.item(0)
        page._item_clicked(item)
        self.assertEqual(page.view.selected, item.data(Qt.UserRole))
        neighbor = page.neighbor_list.item(0)
        wanted = neighbor.data(Qt.UserRole)
        page._item_clicked(neighbor)
        self.assertEqual(page.view.selected, wanted)

    def test_path_message(self):
        page = self.page()
        page.view.trace_path("b:0", "b:5")
        self.assertIn("1 step", page.path_label.text())
        page.view.set_hidden_facts({"experience"})
        page.view.trace_path("b:0", "b:6")
        self.assertIn("No path", page.path_label.text())

    def test_force_sliders_apply_after_a_pause(self):
        page = self.page()
        page.length_slider.setValue(20)
        self.assertTrue(page.force_timer.isActive())
        page.force_timer.stop()
        page._apply_forces()
        self.assertEqual(page.view.length, 2.0)
        page._reset_forces()
        self.assertEqual((page.view.repel, page.view.length), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
