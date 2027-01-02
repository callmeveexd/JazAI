import time
import unittest

from app.core import skills
from app.core.skill_math import answer


class MathMoreTests(unittest.TestCase):
    def check(self, cases):
        for text, part in cases.items():
            with self.subTest(text=text):
                self.assertIn(part, answer(text) or "None")

    def test_spoken_and_lead_ins(self):
        self.check({
            "12 times 8 plus 5": "= 101", "2 + 3 * (4 - 1)": "= 11", "half of 50": "= 25",
            "what's a quarter of 80?": "= 20", "two thirds of 90": "= 60", "three quarters of 200": "= 150",
            "double 21": "= 42", "triple 7 plus 1": "= 22", "2 to the 8th power": "= 256",
            "can you calculate 45 * 3": "= 135", "can you tell me what 12 times 8 is": "= 96",
            "what's the answer to 7 * 6": "= 42", "work out 20% off 80": "64", "evaluate (2+3)^2": "= 25",
            "what is 20% off 80": "64",
        })

    def test_lists(self):
        self.check({
            "average of 3, 5 and 10": "Average: 6 ", "what is the mean of 2 and 3": "2.5",
            "median of 9, 1, 5, 3": "Median: 4 ", "sum of 1, 2, 3 and 4": "= 10", "add up 5, 10, 15": "= 30",
            "what's the total of $4.50 and $3": "$7.50", "smallest of 8, 3 and 9": "is 3.",
            "what is the largest number in 4, 17, 2": "is 17.", "product of 3 and 4": "= 12",
            "difference between 3 and 10": "= 7", "add 5 and 3": "= 8", "add 5 to 12": "= 17",
            "subtract 3 from 10": "= 7", "multiply 6 by 7": "= 42", "divide 100 by 8": "= 12.5",
            "divide 5 by 0": "divide by zero", "average of 1,000 and 2,000": "1,500", "sum of 1,2,3": "= 6",
        })

    def test_percent_change(self):
        self.check({
            "percent change from 50 to 75": "50% increase", "what is the percentage decrease from $80 to $60": "25% decrease",
            "percent increase from 50 to 40": "20% decrease", "percent change from 0 to 5": "no percent change from zero",
            "increase 50 by 10%": "= 55", "80 decreased by 25 percent": "= 60", "what is 10% more than 200": "= 220",
            "20% less than $90": "$72.00", "add 15% to 40": "= 46",
        })

    def test_in_order(self):
        self.assertEqual("square root of 144 = 12; 12 + 5 = 17; 17 × 2 = 34.",
                         answer("square root of 144 then add 5 then double it"))
        self.check({
            "what is 12 times 8, then subtract 6 and divide by 9": "90 ÷ 9 = 10",
            "start with 10, then halve it, then square it": "5 squared = 25",
            "take 7 and then multiply it by 3": "= 21", "5 plus 5 then divide by 0": "divide by zero",
        })

    def test_word_problems(self):
        self.check({
            "If I have 5 apples and buy 3 more, how many apples do I have?": "5 + 3 = 8",
            "i had 12 cookies and ate 5, how many do i have left": "12 - 5 = 7",
            "i have $20 and spent $7.25, how much do i have left": "$12.75",
            "if 3 pens cost $6, how much do 5 pens cost": "$10.00",
            "if one ticket costs 12 dollars how much would 4 tickets cost": "$48.00",
            "if i drive at 60 mph for 2.5 hours how far will i go": "150 miles",
        })

    def test_stays_with_the_model(self):
        for text in (
                "half of my friends are late", "a quarter to 5", "double check this", "what is the average person like",
                "average of 5", "average of 100,200", "total of my shopping", "sum of the first 10 numbers",
                "sum of 3 and 4 times 2", "what is 5 times the sum of 2 and 3", "add 5 minutes to the timer",
                "add 5 and 3 to my calendar", "divide 10 and 2", "10 then 20", "call mom then add 5",
                "5 plus 5 then tell me a joke", "5 plus 5 then add it to my list", "then add 5",
                "percent change in the economy", "increase the volume by 10%", "lower the volume by 10 percent",
                "i have 5 apples and buy 3 more oranges, how many apples do i have",
                "i have 2 apples and ate 5, how many do i have left",
                "i have 5 apples and buy 3 more, how many do i need for 4 pies",
                "if 3 pens cost $6, how much do 5 books cost", "if 3 men dig a hole in 6 days, how long do 6 men take",
                "what is the difference between 2 and 3 phase power", "take 2 and call me then"):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))

    def test_safety(self):
        start = time.monotonic()
        self.check({
            "10^900 then square it then square it then square it": "too big",
            "2 plus 2 then cube it then cube it then cube it then cube it then cube it then cube it then cube it "
            "then cube it then cube it then cube it": "too big",
            "average of 9999999999999999 and 1": "too big", "product of 999999999999, 999999999999 and 5": "×",
        })
        self.assertLess(time.monotonic() - start, 1)


if __name__ == "__main__":
    unittest.main()
