"""Sub tasks: what starts them, the plan, stopping, and that nothing but text comes out."""
import unittest

from app.core import subtasks


class SubtaskTests(unittest.TestCase):
    def test_a_request_with_no_task_starts_nothing(self):
        for said in ("use sub agents", "run subtasks.", "sub agent: ..."):
            self.assertIsNone(subtasks.parse(said), said)

    def test_long_results_are_never_cut(self):
        long = "x" * (subtasks.KEPT_CHARS + 50) + "END"
        replies = iter(["1. a\n2. b", long, "short"])
        _steps, answer = subtasks.run("job", lambda i, r: next(replies))
        self.assertIn(long, answer)
        self.assertIn("short", answer)

    def test_what_starts_them(self):
        said = "simulate sub agent: task it with coding a small program that changes a button"
        self.assertEqual(subtasks.parse(said), "coding a small program that changes a button")
        self.assertEqual(subtasks.parse("Break this down: Plan a Trip"), "Plan a Trip")
        self.assertEqual(subtasks.parse("sub tasks: tidy my notes"), "tidy my notes")
        for ordinary in ("what is a sub agent?", "sub tasks are hard", "run a timer", "break it down for me"):
            self.assertIsNone(subtasks.parse(ordinary), ordinary)
        self.assertTrue(subtasks.asks_to_stop("Stop tasks."))
        self.assertFalse(subtasks.asks_to_stop("stop the music"))

    def test_plan_steps_then_combine(self):
        asked = []

        def ask(instructions, request):
            asked.append(request)
            return "1. draw it\n2) colour it\n- check it" if "numbered" in instructions else "done %d" % len(asked)

        steps, answer = subtasks.run("make a button", ask)
        self.assertEqual(steps, ["draw it", "colour it", "check it"])
        self.assertEqual((len(asked), answer), (5, "done 5"))
        self.assertIn("Result of step 1", asked[2])

    def test_no_list_means_one_step_and_stop_stops(self):
        self.assertEqual(subtasks.steps_from("sure thing", "job"), ["job"])
        self.assertEqual(len(subtasks.steps_from("\n".join("%d. s" % n for n in range(1, 9)), "job")), 4)
        steps, answer = subtasks.run("job", lambda *_: "1. a\n2. b", stopped=lambda: True)
        self.assertIsNone(answer)


if __name__ == "__main__":
    unittest.main()
