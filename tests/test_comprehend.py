import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import comprehend
from test_short_prompt import system_message

BEFORE = [{"role": "user", "content": "what is 17 plus 25"}, {"role": "assistant", "content": "32"}]


class ComprehendTest(unittest.TestCase):

    def check(self, message, expected, conversation=()):
        found = comprehend.hint(message, conversation)
        self.assertIn(expected, found, message)
        self.assertLess(len(found), 200, message)
        self.assertTrue(found.startswith("\n\nFor this reply: "), message)

    def test_several_requests_in_order(self):
        self.assertEqual(comprehend.requests_in("What is 8 times 7? And which day comes after Monday?"),
                         ["What is 8 times 7", "which day comes after Monday"])
        self.assertEqual(comprehend.requests_in("Do both, in order: first write the word 'stone' backwards, "
                                                "then say how many letters it has."),
                         ["write the word 'stone' backwards", "say how many letters it has"])
        self.check("what is the capital of Peru and how many people live there?", "Answer all 2 requests in order: (1)")
        self.check("Explain what DNS is. Then give me an example of it. Also tell me why it matters.", "all 3")
        self.check(" ".join("What is the number after %d?" % n for n in range(9)), "all 9 requests in order.")

    def test_long_requests_still_fit(self):
        long = "tell me everything about the history of the very long canals of the world"
        self.check("In one sentence, %s, then %s, then %s, then %s." % ((long,) * 4), "one sentence")

    def test_formats(self):
        self.check("In one word, what colour is the sky?", "one word")
        self.check("explain tides briefly", "very short")
        self.check("Briefly, why do cats purr?", "very short")
        self.check("walk me through it step by step", "numbered steps")
        self.check("give me a list of 5 names for a cat", "exactly 5")
        self.check("top 5 films of all time", "exactly 5")
        self.check("list three fruits", "exactly 3")
        self.check("can you give me 4 dinner ideas", "exactly 4")

    def test_wrong_and_frustrated(self):
        for message in ("that's wrong", "No, that is not right.", "Wrong!", "try again", "you didn't answer my question",
                        "no, I meant the other file", "that\u2019s not what I asked"):
            self.check(message, "reply was wrong", BEFORE)
        self.check("ugh, my printer stopped again", "frustrated")
        self.check("I'm so frustrated with this laptop", "frustrated")

    def test_vague_and_follow_up(self):
        for message in ("help me", "can you fix it?", "it doesn't work", "I have a problem"):
            self.check(message, "unclear")
        for message in ("what about Tuesday?", "make it shorter", "why?", "fix it", "tell me more",
                        "and which is cheaper?"):
            self.check(message, "follows your last reply", BEFORE)

    def test_ordinary_messages_get_nothing(self):
        for message in (
                "hello there", "thanks so much", "what is 2 plus 2", "what time is it", "tell me a joke",
                "help me write an email to my landlord", "fix the spelling in this: teh cat",
                "is it wrong to eat meat?", "why is the sky blue?", "the power went out briefly, why?",
                "give me 5 minutes", "I need 2 dollars",
                "I have a list of 5 chores to do", "I finished in the top 10 of my class", "omg that is amazing", "I have 3 cats and 2 dogs.", "name 1 fruit",
                "how do salt and pepper differ?", "When I was young I liked trains. I still do.",
                "I know how to cook and how to bake.", "Really? Why? Wow.", "I love my dog. What should I feed him?",
                'what does "in one word" mean?', "translate 'what is this? who are you?' into French",
                "how do I deal with feeling frustrated at work?", "what is a step ladder",
                "that is a nice idea", "no thanks", "how about that, I won a raffle at work and they gave me a bike today"):
            self.assertEqual(comprehend.hint(message), "", message)

    def test_needs_an_earlier_reply_or_none(self):
        self.assertEqual(comprehend.hint("that's wrong"), "")
        self.assertEqual(comprehend.hint("what about Tuesday?"), "")
        for message in ("what is the capital of Peru", "is it wrong to lie?", "thanks, that's right", "what time is it",
                        "write a story about a fox"):
            self.assertEqual(comprehend.hint(message, BEFORE), "", message)

    def test_pasted_text_and_code_are_left_alone(self):
        self.assertEqual(comprehend.hint("What is this? Who wrote it? " * 40), "")
        self.assertEqual(comprehend.hint("```\nprint('a')\n``` what does it do? why does it fail?"), "")

    def test_engine_puts_it_last_and_ignores_memory(self):
        plain = system_message("list three fruits")
        full = system_message("list three fruits", memory="likes tea", knowledge="x")
        self.assertTrue(plain.endswith("List exactly 3 items."))
        self.assertTrue(full.endswith("likes tea" + comprehend.hint("list three fruits")))
        self.assertNotIn("For this reply", system_message("tell me a joke", memory="Answer in one word. Wrong!"))


if __name__ == "__main__":
    unittest.main()
