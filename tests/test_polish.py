import unittest

from app.core import brain_graph as bg


def raw(*texts):
    return {"nodes": [{"data": {"id": "n%d" % i, "text": t, "color": "#42a5f5"}} for i, t in enumerate(texts)], "edges": []}


class TitleTests(unittest.TestCase):
    def test_titles_stop_before_the_metadata(self):
        graph = bg.normalize_graph("b", raw("User says hello | When: 2026-12-01 | Involving: Vee, JazAI", "plain memory", "x" * 200,
                                            " | starts with a bar"))
        labels = [n["label"] for n in graph["nodes"]]
        self.assertEqual(labels[0], "User says hello")
        self.assertEqual(labels[1], "plain memory")
        self.assertEqual(len(labels[2]), 80)
        self.assertEqual(labels[3], "| starts with a bar")

    def test_the_full_text_is_kept_for_the_inspector(self):
        graph = bg.normalize_graph("b", raw("User says hello | When: 2026-12-01"))
        self.assertEqual(graph["nodes"][0]["text"], "User says hello | When: 2026-12-01")

    def test_a_given_label_is_shortened_the_same_way(self):
        data = {"nodes": [{"data": {"id": "a", "label": "Short one | extra", "text": "t"}}], "edges": []}
        self.assertEqual(bg.normalize_graph("b", data)["nodes"][0]["label"], "Short one")


if __name__ == "__main__":
    unittest.main()
