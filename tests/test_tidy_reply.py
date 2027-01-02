"""Filler, closing offers, talk about the rules and raw LaTeX are taken out of replies; nothing else is."""
import unittest
from unittest import mock

from app.core import engine as engine_module
from app.core.tidy_reply import tidy
from test_reasoning import make_engine, reply


class CleanedTests(unittest.TestCase):

    def check(self, before, after, request="What is 7 trays of 12 eggs?"):
        self.assertEqual(tidy(before, request), after, before)

    def test_greetings_and_filler(self):
        self.check("Hello! I can certainly help you with that. There are 84.", "There are 84.")
        self.check("Okay, VCode, let's break this down.\n\nThere are 84.", "There are 84.")
        self.check("That's a great question! Ice is less dense.", "Ice is less dense.", "why does ice float")
        self.check("Certainly! Here are the steps.", "Here are the steps.", "list the steps")
        self.check("Hi there, VCode! Let's dive in:\n- one\n- two", "- one\n- two", "two numbers")

    def test_closing_offers(self):
        for offer in ("Let me know if you'd like help setting that up!", "I hope this helps!",
                      "Let me know if you have any other questions.", "Is there anything else I can help you with?",
                      "Would you like me to explain further?", "Hope that helps! 😊"):
            self.check("There are 84 eggs. " + offer, "There are 84 eggs.")
            self.check("There are 84 eggs.\n\n" + offer, "There are 84 eggs.")

    def test_talk_about_the_rules(self):
        self.check("There's no need to open tools. There are 84.", "There are 84.")
        self.check("There are 84. Since this is simple, there is no need to open tools.", "There are 84.")
        self.check("As mentioned in your app's rules, nothing is downloaded unasked.",
                   "Nothing is downloaded unasked.", "do you download things")

    def test_latex(self):
        self.check(r"$$7 \text{ trays} \times 12 = 84$$", "7 trays × 12 = 84")
        self.check(r"So $8 \times 7 = 56$.", "So 8 × 7 = 56.")
        self.check(r"\[ \frac{3}{4} + \frac{1}{4} = 1 \]", "3/4 + 1/4 = 1")
        self.check(r"It is \(2\frac{1}{2}\) cups.", "It is 2 1/2 cups.")
        self.check(r"$\frac{a+b}{2}x$ and $\sqrt{16} = 4$", "((a+b)/2)x and √16 = 4")
        self.check(r"$x^{2} + 10^{-3}$ at $90^\circ$", "x^2 + 10^(-3) at 90°")
        self.check("$$\n5 \\div 2 = 2.5\n$$", "5 ÷ 2 = 2.5")


class LeftAloneTests(unittest.TestCase):

    def same(self, text, request="How do I do it?"):
        self.assertEqual(tidy(text, request), text)

    def test_code_and_quotes(self):
        self.same("```\nHello! $a = b$\nLet me know if you have questions.\n```")
        self.same("Use this:\n```python\nprint('Hello!')  # $x^2$\n")
        self.same("Type `$x = \\times$` there.")
        self.same('The sign reads "Hello! I can help you. I hope this helps!"')
        self.same("> Hello! That is a great question.")
        self.same("    $$a = b$$")

    def test_requested_writing(self):
        letter = "Hello! I hope this helps. Let me know if you have any questions."
        for request in ("Write an email to Sam", "draft a letter", "tell me a story", "how do I say hi in French",
                        "make it shorter"):
            self.same(letter, request)
        self.same("Subject: Lunch\n\nHi Sam,\n\nFree Friday? Let me know if you have questions.", "ask Sam to lunch")
        self.same("Hello! How can I help you today?", "hello")

    def test_answers_that_look_like_filler(self):
        self.same("Of course! Penguins are birds.", "Are penguins birds?")
        self.same("Absolutely.", "list one")
        self.same("I can help with the list but not the payment. Pay on their site.")
        self.same("I can help with that. But I cannot send it.")
        self.same("Hello world is the usual first program.")
        self.same("Great question marks appear in the font.")

    def test_offers_that_matter(self):
        self.same("This deletes 3 files. Would you like me to delete them?")
        self.same("It failed. Let me know if you want me to help, and send me the error.")
        self.same("Done. Let me know if you need more than 5 copies.")
        self.same("Let me know if you have any questions before you sign, because it is binding.\n\nSign below.")

    def test_not_about_the_rules(self):
        self.same("Turn it by hand; there is no need to use tools.")
        self.same("According to the rules of chess, the king moves one square.")
        self.same("According to my instructions manual check, use 5 amps.")

    def test_money_and_unsure_latex(self):
        for text in ("It costs $5 and $10.", "Pay $5 + $3 = $8 today.", "From $5-$10.", "Set $HOME and $PATH.",
                     r"$$\sum_{i=1}^{n} i$$", r"$$\begin{matrix} 1 & 2 \end{matrix}$$", r"See \[1\].",
                     r"$x\frac{1}{y}$", r"The folder is C:\new\times."):
            self.same(text)

    def test_never_empty(self):
        for text in ("Hello!", "I hope this helps!", "That's a great question!", "How can I help you?",
                     "There's no need to open tools."):
            self.same(text, "ok")


class EngineTests(unittest.TestCase):

    def test_shown_and_saved_text_match(self):
        raw = "Hello! " + r"$8 \times 7 = 54$." + " I hope this helps!"
        clean = "8 × 7 = 54.\n\nJazAI's math check: 8 × 7 is 56, not 54."
        engine, shown = make_engine(), []
        with mock.patch.object(engine_module.requests, "post", return_value=reply(raw)):
            self.assertEqual(engine.respond("What is 8 times 7?", shown.append), clean)
            self.assertEqual(shown, [clean])
            self.assertEqual(engine.conversation[-1]["content"], clean)
            self.assertEqual(engine.complete("Rules.", "What is 8 times 7?"), clean)


class SeenOpeners(unittest.TestCase):
    def test_openers_from_a_real_log(self):
        for opener in ("Hello! I can certainly help you figure out the math for this baking problem.",
                       "I can certainly help you figure that out."):
            self.assertEqual("There are 25 rolls left.",
                             tidy(opener + " There are 25 rolls left.", "how many rolls are left"))
        kept = "I can help you work out the total, but not the tax."
        self.assertEqual(kept, tidy(kept, "what is the total"))


if __name__ == "__main__":
    unittest.main()
