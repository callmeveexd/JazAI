import unittest
from unittest import mock

from app.core import engine as engine_module
from app.core.verify_math import annotate

WRONG = (
    ("17 × 24 = 398", "17 × 24 is 408, not 398."),
    ("$45 + $12 = $58", "$45 + $12 is $57, not $58."),
    ("So 17*24 = 398.", "17*24 is 408, not 398."),
    ("- **17 x 24 = 398**", "17 x 24 is 408, not 398."),
    ("The answer is 2 + 2 = 5.", "2 + 2 is 4, not 5."),
    ("Total: (3 + 4) * 2 = 15", "(3 + 4) * 2 is 14, not 15."),
    ("1,250 - 300 = 900.", "1,250 - 300 is 950, not 900."),
    ("100 ÷ 8 = 13.5", "100 ÷ 8 is 12.5, not 13.5."),
    ("Step 2: $19.99 × 3 = $58.97", "$19.99 × 3 is $59.97, not $58.97."),
    ("It costs more. 12.5 + 12.5 = 24 in total.", "12.5 + 12.5 is 25, not 24."),
    ("2 + 3 × 4 = 20", "2 + 3 × 4 is 14, not 20."),
)

LEFT_ALONE = (
    # right, or rounded
    "17 × 24 = 408", "$45 + $12 = $57.", "10 / 3 = 3.33", "10 / 3 = 3.34", "2 / 3 = 0.66", "7 / 2 = 3",
    "7 / 2 = 4", "1234 × 5678 = 7,007,000", "0.1 + 0.2 = 0.3", "1 / 3 + 1 / 3 = 0.67",
    # code, quotes, tables, formulas
    "```\n2 + 2 = 5\n```", "```python\nx = 1\n2 + 2 = 5", "    2 + 2 = 5", "Use `2 + 2 = 5` here.",
    "> 2 + 2 = 5", 'He wrote "2 + 2 = 5" on it.', "He wrote “\n2 + 2 = 5\n” there.", "It said '2 + 2 = 5' there.",
    "| 2 + 2 = 5 |", "$2 + 2 = 5$", "\\(2 + 2 = 5\\)",
    # versions, dates, times, ratios, codes, ranges
    "Version 0.2.5 + 1 = 0.2.6", "1.2 + 0.1 = 1.3.0", "v1.2 + 3 = 9", "12/25 = 1", "2026-12-31 + 1 = 2027",
    "9:30 + 2 = 11:30", "10 + 5 = 3:00", "24/7 = 365", "3 - 1 = 2:1", "2-3 = 5", "0x10 + 1 = 99",
    # units and words after the value, percentages
    "5 km + 300 m = 5.3 km", "60 + 30 = 1 hour", "2 + 3 = 6 million", "45 / 50 = 90%", "50 + 10% = 55",
    "$5 + €5 = $11", "2 + 2 = 5 apples",
    # only part of a longer sum
    "... + 3 = 10", "x + 3 + 4 = 12", "2x + 3 + 4 = 12", "y = 3 + 4 = 8", "3 + 4 = 7 + 1", "4 + 4 = 2 × 5",
    "half of 2 + 4 = 4", "The square of 2 + 3 = 25", "sqrt 9 + 1 = 4", "3² + 4 = 13", "5! + 1 = 121",
    "5 factorial - 1 = 119", "10 +\n3 + 4 = 17", "3 + 4 = 8\n= 9", "45\n- 3 + 10 = 52", "1 000 + 5 = 1005",
    "1,5 + 2 = 3,5", "Add 2, 3 + 4 = 9", "2**3 + 1 = 9", "2 ** 3 + 1 = 9", "2^3 + 1 = 9", "f(3) + 1 = 7",
    "(2 + 3 = 6", "-5 + 3 = -2", "5 = 6", "= 58", "When n is 3 + 1 = 16",
    # not claimed as true
    "Is 2 + 2 = 5?", "2 + 2 = 5 is not true.", "A common mistake: 2 + 3 × 4 = 20.", "In base 8,\n7 + 1 = 10",
    "In binary:\n1 + 1 = 10", "If 2 + 2 = 5, then anything follows.", "Roughly: 19 × 21 = 390",
    "17 / 5 = 3, remainder 2", "1 + 1 = 3, as the joke goes.",
    "Double it: 3 + 4 = 14", "Multiply each by 2: 3 + 4 = 14", "Add them and halve: 10 + 20 = 15",
    "On a clock, 9 + 5 = 2.", "Left to right: 2 + 3 × 4 = 20", "In Roman numerals, 1 + 1 = 11", "5 / 0 = 0", "9999999999999 × 9 = 1",
)


class CheckerTests(unittest.TestCase):
    def test_wrong_sums_get_a_note(self):
        for text, note in WRONG:
            with self.subTest(text=text):
                self.assertEqual(annotate(text), text + "\n\nJazAI's math check: " + note)

    def test_everything_else_is_left_alone(self):
        for text in LEFT_ALONE:
            with self.subTest(text=text):
                self.assertEqual(annotate(text), text)

    def test_a_sum_from_the_message_is_not_corrected(self):
        self.assertEqual(annotate("2 + 2 = 5", "say 2+2=5"), "2 + 2 = 5")

    def test_checking_twice_adds_nothing(self):
        once = annotate("17 × 24 = 398")
        self.assertEqual(annotate(once), once)

    def test_each_note_once_and_not_too_many(self):
        text = "\n".join("%d + 1 = 99" % n for n in (1, 1, 2, 3, 4, 5))
        self.assertEqual(annotate(text).count("math check"), 3)


class ReplyPathTests(unittest.TestCase):
    def test_sub_task_answer_is_checked(self):
        response = mock.Mock()
        response.json.return_value = {"message": {"content": "17 × 24 = 398\n"}}
        engine = engine_module.JazAIEngine.__new__(engine_module.JazAIEngine)
        engine.model, engine.ollama_url = "m", "u"
        with mock.patch.object(engine_module.requests, "post", return_value=response):
            self.assertIn("is 408, not 398", engine.complete("rules", "multiply"))


if __name__ == "__main__":
    unittest.main()
