import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app.core import brain_copy

try:
    from PySide6.QtGui import QTextDocument
    from PySide6.QtWidgets import QApplication
    from app.ui import brain_view
    from app.ui.brain_copy_dialog import CopyDialog
except Exception:
    brain_view = None

HERE, OTHER = "jazai-" + "a" * 32, "work-brain"


def node(bank, i, text, context="", date=""):
    return {"key": "%s:%d" % (bank, i), "bank": bank, "id": str(i), "label": text[:30], "text": text,
            "context": context, "date": date, "entities": [], "color": "", "fact": "world"}


def graph(bank, texts):
    return {"bank": bank, "nodes": [node(bank, i, t) for i, t in enumerate(texts)], "edges": [], "total": len(texts)}


class Recorder:
    def __init__(self, fail_from=None, always_fail=False):
        self.calls, self.fail_from, self.always_fail = [], fail_from, always_fail

    def __call__(self, bank, content, context, tags):
        if self.always_fail or (self.fail_from is not None and len(self.calls) >= self.fail_from):
            raise RuntimeError("memory service said no")
        self.calls.append((bank, content, context, tags))


class CoreTests(unittest.TestCase):
    def test_candidates_mark_what_this_brain_already_has(self):
        items = brain_copy.candidates(graph(OTHER, ["Likes tea", "Owns a boat", "  likes   TEA "]), graph(HERE, ["likes tea"]))
        self.assertEqual([i["duplicate"] for i in items], [True, False, True])

    def test_copies_only_into_this_brain_and_notes_where_it_came_from(self):
        rec = Recorder()
        items = brain_copy.candidates(graph(OTHER, ["Owns a boat"]), graph(HERE, []))
        items[0]["date"], items[0]["context"] = "2026-03-04T10:00:00", "chat"
        result = brain_copy.copy_memories(rec, HERE, OTHER, items, "Work", today="2026-12-21")
        self.assertEqual(result["copied"], 1)
        bank, content, context, tags = rec.calls[0]
        self.assertEqual((bank, content), (HERE, "Owns a boat"))
        self.assertIn("Copied from the brain called Work on 2026-12-21", context)
        self.assertIn("2026-03-04", context)
        self.assertIn("copied-memory", tags)

    def test_duplicates_and_repeats_are_left_out(self):
        rec = Recorder()
        items = brain_copy.candidates(graph(OTHER, ["a", "b", "b", "c"]), graph(HERE, ["c"]))
        result = brain_copy.copy_memories(rec, HERE, OTHER, items, "Work")
        self.assertEqual((result["copied"], result["skipped"]), (2, 2))
        self.assertEqual([c[1] for c in rec.calls], ["a", "b"])

    def test_same_brain_and_bad_ids_are_refused(self):
        with self.assertRaises(ValueError):
            brain_copy.copy_memories(Recorder(), HERE, HERE, [], "x")
        with self.assertRaises(ValueError):
            brain_copy.copy_memories(Recorder(), "../etc", OTHER, [], "x")

    def test_stops_early_when_the_service_keeps_failing(self):
        rec = Recorder(always_fail=True)
        items = brain_copy.candidates(graph(OTHER, ["m%d" % i for i in range(10)]), graph(HERE, []))
        result = brain_copy.copy_memories(rec, HERE, OTHER, items, "Work")
        self.assertEqual((result["copied"], result["failed"]), (0, 3))
        self.assertEqual(result["left_over"], 7)
        self.assertIn("said no", result["error"])
        self.assertIn("could not be copied", brain_copy.summary(result))

    def test_one_failure_does_not_stop_the_rest(self):
        class Flaky(Recorder):
            def __call__(self, bank, content, context, tags):
                if content == "m1":
                    raise RuntimeError("bad one")
                super().__call__(bank, content, context, tags)
        rec = Flaky()
        items = brain_copy.candidates(graph(OTHER, ["m0", "m1", "m2"]), graph(HERE, []))
        result = brain_copy.copy_memories(rec, HERE, OTHER, items, "Work")
        self.assertEqual((result["copied"], result["failed"]), (2, 1))

    def test_a_run_is_capped(self):
        rec = Recorder()
        items = brain_copy.candidates(graph(OTHER, ["m%d" % i for i in range(brain_copy.MAX_PER_RUN + 5)]), graph(HERE, []))
        result = brain_copy.copy_memories(rec, HERE, OTHER, items, "Work")
        self.assertEqual((result["copied"], result["left_over"]), (brain_copy.MAX_PER_RUN, 5))
        self.assertIn("run it again", brain_copy.summary(result))

    def test_the_source_graph_is_not_changed(self):
        source = graph(OTHER, ["a", "b"])
        before = repr(source)
        brain_copy.copy_memories(Recorder(), HERE, OTHER, brain_copy.candidates(source, graph(HERE, [])), "Work")
        self.assertEqual(repr(source), before)


@unittest.skipIf(brain_view is None, "PySide6 not available")
class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def page(self, retain=True):
        rec = Recorder()
        page = brain_view.BrainPage(HERE, "http://127.0.0.1:1", QTextDocument(), lambda t: None,
                                    lambda work, ok, fail: ok(work()), retain=rec if retain else None)
        page.available = [{"id": HERE, "name": "This", "count": 3}, {"id": OTHER, "name": "Work", "count": 4}]
        page._build_boxes()
        return page, rec

    def test_button_is_hidden_without_a_retain_function_and_enabled_with_another_brain(self):
        page, _ = self.page(retain=False)
        self.assertTrue(page.copy_button.isHidden())
        page, _ = self.page()
        self.assertTrue(page.copy_button.isEnabled())
        page.available = [{"id": HERE, "name": "This", "count": 3}]
        page._build_boxes()
        self.assertFalse(page.copy_button.isEnabled())

    def test_dialog_lists_ticks_and_filters(self):
        items = brain_copy.candidates(graph(OTHER, ["Likes tea", "Owns a boat", "Has a cat"]), graph(HERE, ["has a cat"]))
        dialog = CopyDialog("Work", items)
        self.assertFalse(dialog.copy_button.isEnabled())
        self.assertEqual(dialog.ticked(), [])
        dialog.filter.setText("boat")
        dialog.set_shown(True)
        self.assertEqual([i["text"] for i in dialog.ticked()], ["Owns a boat"])
        self.assertTrue(dialog.copy_button.isEnabled())
        dialog.filter.setText("")
        dialog.set_shown(True)
        self.assertEqual(sorted(i["text"] for i in dialog.ticked()), ["Likes tea", "Owns a boat"])  # the duplicate stays out
        dialog.set_shown(False, everything=True)
        self.assertEqual(dialog.ticked(), [])

    def test_nothing_is_written_unless_confirmed(self):
        page, rec = self.page()
        items = brain_copy.candidates(graph(OTHER, ["Likes tea"]), graph(HERE, []))
        asked = []
        page.confirm_copy = lambda name, n: asked.append((name, n)) or False
        source = {"id": OTHER, "name": "Work"}
        original = CopyDialog.exec
        try:
            CopyDialog.exec = lambda self: (self.set_shown(True), 1)[1]
            page._copy_loaded((source, items))
        finally:
            CopyDialog.exec = original
        self.assertEqual(asked, [("Work", 1)])
        self.assertEqual(rec.calls, [])

    def test_confirmed_copy_writes_into_this_brain_only(self):
        page, rec = self.page()
        page.reload = lambda *_: None
        items = brain_copy.candidates(graph(OTHER, ["Likes tea", "Owns a boat"]), graph(HERE, []))
        page.start_copy({"id": OTHER, "name": "Work"}, items)
        self.assertEqual([c[0] for c in rec.calls], [HERE, HERE])
        self.assertIn("Copied 2 memories", page.status.text())
        self.assertIn("other brain was not changed", page.status.text())


if __name__ == "__main__":
    unittest.main()
