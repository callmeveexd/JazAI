import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import brain_graph as bg


def raw(n, entities=None, text=lambda i: "memory %d" % i):
    nodes = [{"data": {"id": "n%d" % i, "label": "L%d" % i, "text": text(i), "entities": entities or "None", "color": "#42a5f5"}}
             for i in range(n)]
    edges = [{"data": {"source": "n%d" % i, "target": "n%d" % ((i + 1) % n), "linkType": "semantic", "weight": 1.0, "color": "#4cc9f0"}}
             for i in range(n)]
    edges.append({"data": {"source": "n0", "target": "n0", "linkType": "entity"}})          # self link
    edges.append({"data": {"source": "n1", "target": "n0", "linkType": "semantic"}})        # duplicate (reverse)
    edges.append({"data": {"source": "n0", "target": "missing", "linkType": "semantic"}})   # dangling
    return {"nodes": nodes, "edges": edges, "total_units": n}


class Normalize(unittest.TestCase):
    def test_drops_self_duplicate_and_dangling_links(self):
        g = bg.normalize_graph("bankA", raw(5))
        self.assertEqual(len(g["nodes"]), 5)
        self.assertEqual(len(g["edges"]), 5)
        self.assertTrue(all(e["a"] != e["b"] for e in g["edges"]))
        self.assertTrue(g["nodes"][0]["key"].startswith("bankA:"))

    def test_entities_in_all_shapes(self):
        self.assertEqual(bg._entities('["Vee", "JazAI"]'), ["Vee", "JazAI"])
        self.assertEqual(bg._entities("Vee, JazAI"), ["Vee", "JazAI"])
        self.assertEqual(bg._entities(["Vee", {"name": "JazAI"}]), ["Vee", "JazAI"])
        self.assertEqual(bg._entities("None"), [])
        self.assertEqual(bg._entities(None), [])

    def test_bad_input_is_empty_not_a_crash(self):
        for bad in (None, {}, {"nodes": None, "edges": None}, {"nodes": [{"data": {}}]}):
            g = bg.normalize_graph("b", bad)
            self.assertEqual((g["nodes"], g["edges"]), ([], []))

    def test_bank_id_checked(self):
        with self.assertRaises(ValueError):
            bg.fetch_graph("../evil")


class Merge(unittest.TestCase):
    def test_same_text_links_across_banks_only(self):
        a, b = bg.normalize_graph("a", raw(4)), bg.normalize_graph("b", raw(4))
        m = bg.merge_graphs([a, b])
        same = [e for e in m["edges"] if e["type"] == "same"]
        self.assertEqual(len(same), 4)
        self.assertTrue(all(e["a"].split(":")[0] != e["b"].split(":")[0] for e in same))
        self.assertEqual(len(m["nodes"]), 8)

    def test_shared_entity_and_cap(self):
        a = bg.normalize_graph("a", raw(10, '["Vee"]', lambda i: "a%d" % i))
        b = bg.normalize_graph("b", raw(10, '["Vee"]', lambda i: "b%d" % i))
        m = bg.merge_graphs([a, b], max_cross=7)
        self.assertEqual(len([e for e in m["edges"] if e["type"] in ("same", "shared")]), 7)

    def test_single_brain_has_no_cross_links_and_inputs_untouched(self):
        a = bg.normalize_graph("a", raw(4))
        before = (len(a["nodes"]), len(a["edges"]))
        m = bg.merge_graphs([a])
        self.assertEqual(len(m["edges"]), before[1])
        self.assertEqual((len(a["nodes"]), len(a["edges"])), before)


class Layout(unittest.TestCase):
    def test_settles_and_keeps_known_positions(self):
        m = bg.merge_graphs([bg.normalize_graph("a", raw(30)), bg.normalize_graph("b", raw(30))])
        lay = bg.ForceLayout(m["nodes"], m["edges"])
        lay.settle(200)
        pos = lay.positions()
        self.assertEqual(len(pos), 60)
        self.assertTrue(all(all(abs(c) < 1e5 for c in p) for p in pos.values()))
        lay2 = bg.ForceLayout(m["nodes"], m["edges"], previous=pos)
        self.assertEqual(lay2.positions()["a:n0"], pos["a:n0"])

    def test_empty(self):
        lay = bg.ForceLayout([], [])
        self.assertFalse(lay.step())

    def test_no_overlap_collapse(self):
        nodes = [{"key": "a:%d" % i, "bank": "a"} for i in range(5)]
        lay = bg.ForceLayout(nodes, [], previous={n["key"]: (0.0, 0.0, 0.0) for n in nodes})
        lay.settle(50)
        self.assertGreater(len({tuple(round(c, 2) for c in p) for p in lay.positions().values()}), 1)


class Api(unittest.TestCase):
    def test_list_banks_filters_bad_ids(self):
        old = bg._get
        bg._get = lambda *a, **k: {"banks": [{"bank_id": "jazai-1", "name": "N", "fact_count": 3},
                                             {"bank_id": "../x", "name": "bad"}, {"bank_id": "local-agent", "fact_count": None}]}
        try:
            banks = bg.list_banks()
        finally:
            bg._get = old
        self.assertEqual([b["id"] for b in banks], ["jazai-1", "local-agent"])
        self.assertEqual(banks[1]["count"], 0)


@unittest.skipUnless(os.environ.get("QT_QPA_PLATFORM") == "offscreen", "needs QT_QPA_PLATFORM=offscreen")
class Window(unittest.TestCase):
    def test_page_draws_and_merges(self):
        from PySide6.QtWidgets import QApplication, QTextEdit
        app = QApplication.instance() or QApplication([])
        from app.ui import brain_view as bv
        old = (bg.list_banks, bg.fetch_graph)
        bg.list_banks = lambda base: [{"id": "cur", "name": "cur", "count": 6}, {"id": "oth", "name": "Other", "count": 6},
                                      {"id": "empty", "name": "E", "count": 0}]
        bg.fetch_graph = lambda bank, base, limit=300, timeout=90: bg.normalize_graph(bank, raw(6))
        try:
            edit = QTextEdit()
            sent = []
            page = bv.BrainPage("cur", "http://x", edit.document(), sent.append, lambda f, ok, fail: ok(f(lambda text: None)))
            page.resize(900, 600)
            page.show()
            app.processEvents()
            self.assertEqual(len(page.view.nodes), 6)
            page._toggle("oth", True)
            self.assertEqual(len(page.view.nodes), 12)
            page.chat_line.setText("hello")
            page.send()
            self.assertEqual(sent, ["hello"])
            self.assertFalse(page.grab().isNull())
            page.toggle_chat()
            page._toggle("oth", False)
            self.assertEqual(len(page.view.nodes), 6)
        finally:
            bg.list_banks, bg.fetch_graph = old


if __name__ == "__main__":
    unittest.main()
