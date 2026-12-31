import unittest

from app.core import skill_app
from app.core.skill_app import EXAMPLES, FACTS, answer


class SkillAppTest(unittest.TestCase):
    def test_every_example_is_answered_and_every_answer_is_reachable(self):
        found = {answer(example) for example in EXAMPLES}
        self.assertNotIn(None, found)
        self.assertEqual(found, set(skill_app._TEXT.values()))

    def test_facts(self):
        self.assertLessEqual(len(FACTS), 1200)
        self.assertIn(".help tools", FACTS)
        self.assertIn("cannot do actions", FACTS)
        self.assertIn("Never invent commands", FACTS)

    def test_spoken_forms_and_chosen_name(self):
        self.assertEqual(answer("Hey JazAI, how do I update you?"), answer("how do i update jazai"))
        self.assertEqual(answer("How do I change Friday's voice?", "Friday"), answer("how do i change your voice"))
        self.assertIsNotNone(answer("how do I update Friday", "Friday"))
        self.assertIsNone(answer("how do I update Friday"))
        self.assertIsNotNone(answer("What\u2019s the Observation Lock?"))

    def test_other_things_are_left_alone(self):
        for text in (
            "", "how do i change a tire", "how do i update windows", "how do i update", "how do i change the model",
            "how do i change my name", "how do i change my voice", "how do i add a calendar in outlook",
            "how do i back up my phone", "how do i back up my data", "how do i restore a chair",
            "how do i uninstall chrome", "where is my data stored", "how do i set up home assistant",
            "how do i update windows for jazai", "how do i download a zip file", "what is a companion plant",
            "are you sure", "open notepad", "grab ifixit english zim", "find a zim for first aid",
            "how do i update jazai and also change a tire", "write a poem about how to update jazai",
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text))


if __name__ == "__main__":
    unittest.main()
