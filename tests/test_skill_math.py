import time
import unittest

from app.core import skill_math
from app.core.skill_math import answer


class SkillMathTests(unittest.TestCase):
    def check(self, cases):
        for text, part in cases.items():
            with self.subTest(text=text):
                self.assertIn(part, answer(text) or "None")

    def test_examples(self):
        for text in skill_math.EXAMPLES:
            with self.subTest(text=text):
                self.assertIsNotNone(answer(text))

    def test_arithmetic(self):
        self.check({
            "what is 12 times 7": "= 84", "What's twelve times seven?": "= 84", "23% of 80": "= 18.4",
            "square root of 144": "= 12", "what is the cube root of 27": "= 3", "2^10": "= 1,024",
            "5 squared": "= 25", "0.1 + 0.2": "= 0.3", "(3+4)*2": "= 14", "80 + 20%": "= 96",
            "1,000 divided by 8": "= 125", "what is 10 mod 3": "= 1", "3 x 4": "= 12",
            "one hundred and five minus 5": "= 100", "hey jazai, can you calculate 2 + 2 please": "= 4",
            "what percent of 80 is 20": "25%", "20 is what percent of 80": "25%", "20% off $50": "$40.00",
            "100/4": "= 25",
        })

    def test_bills(self):
        self.check({
            "what is a 20% tip on $48": "$9.60", "tip on 60 dollars": "18% tip is $10.80",
            "split $120 4 ways": "$30.00 each", "split 100 between 3 people": "1 pays $33.34 and 2 pay $33.33",
            "split an $85 bill between 3 people with an 18% tip": "$100.30",
            "20 percent tip on 60 split 4 ways": "$18.00 each",
            "split the $90 check in half": "$45.00 each", "split $50 0 ways": "divide by zero",
            "tip on $50 at 20% split 2 ways": "$30.00 each", "split $60 3 ways plus 20% tip": "$24.00 each",
        })

    def test_units(self):
        self.check({
            "convert 5 miles to km": "8.04672 kilometers", "how many ounces in a pound": "16 ounces",
            "how many ounces in a cup": "8 fluid ounces", "what is 70 f in celsius": "21.11°C",
            "100 c to f": "212°F", "1 gallon in liters": "3.78541 liters", "60 mph in km/h": "96.5606 km/h",
            "how many mb in 2 gb": "2,048 MB", "how many feet are in 3 miles": "15,840 feet",
            "5 miles to kg": "can't convert",
        })

    def test_ordinary_chat(self):
        for text in ("what is 2 factor authentication", "convert me to your religion", "what is 24/7",
                     "what is 9/11", "555-1234", "12/25/2026", "what is 5", "-5", "hello", "what is a cup",
                     "split the work between 3 people", "i ran 5 miles today", "what is 5 in french",
                     "give me 2 to 3 ideas", "what is windows 11", "tip on parking", "one on one",
                     "what is 12 times 7 in roman history", "split 5 ways to say hello", "1/2", "split 5 ways", "split $5 into the night", "a + b"):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))

    def test_safety(self):
        start = time.monotonic()
        self.check({
            "1/0": "divide by zero", "5 mod 0": "divide by zero", "0^-1": "divide by zero",
            "9^9^9": "too big", "10^1000 ^ 1000": "too big", "sqrt(-4)": "no real-number",
            "0^0": "= 1", "10^100": "10^100",
        })
        for text in ("__import__('os')", "1+" * 500 + "1", "(" * 90 + "1+1" + ")" * 90):
            self.assertIsNone(answer(text))
        answer("-" * 190 + "1+1")
        self.assertLess(time.monotonic() - start, 1)


if __name__ == "__main__":
    unittest.main()
