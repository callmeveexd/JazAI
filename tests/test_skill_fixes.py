"""Fixes to the fixed-rule answers: sub task wording, lists, past dates, bill shares."""
import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal, localcontext
from unittest import mock

from app.core import engine, help_tools, skill_app, skill_daily, skill_math, subtasks


class SkillFixTests(unittest.TestCase):
    def test_talk_about_sub_tasks_starts_nothing(self):
        for said in ("create a sub task list", "start sub agent monitoring", "make a sub agent for me",
                     "use sub agents to"):
            self.assertIsNone(subtasks.parse(said), said)
        self.assertEqual(subtasks.parse("use a sub agent, write a poem"), "write a poem")
        self.assertEqual(subtasks.parse("use sub agents to plan a trip"), "plan a trip")

    def test_list_wordings(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder.name}), \
                mock.patch.object(skill_daily, "lists_file", return_value=skill_daily.Path(folder.name, "l.json")):
            skill_daily.answer("add milk, eggs to my shopping list")
            self.assertIn("Removed milk", skill_daily.answer("cross off milk from my shopping list"))
            self.assertIn("Cleared", skill_daily.answer("remove everything from my shopping list"))

    def test_what_day_was(self):
        with mock.patch.object(skill_daily, "_today", return_value=date(2026, 12, 31)):
            self.assertEqual(skill_daily.answer("what day was christmas"), "25 December 2026 was a Friday.")
            self.assertEqual(skill_daily.answer("what day is christmas"), "25 December 2027 is a Saturday.")

    def test_one_person_pays(self):
        self.assertIn("1 pays $33.34 and 2 pay $33.33", skill_math.answer("split 100 3 ways"))

    def test_digits_of_pi_and_e(self):
        def digits(said):
            return skill_math.answer(said).split("\n")[1].replace(".", "")

        with localcontext() as context:                     # checked against other formulas than the app's
            context.prec = 1020

            def atan(x):
                total, power, k = Decimal(0), Decimal(1) / x, 1
                while power > Decimal("1e-1015"):
                    total, power, k = total + (power / k if k % 4 == 1 else -power / k), power / x / x, k + 2
                return total

            pi = str(48 * atan(18) + 32 * atan(57) - 20 * atan(239)).replace(".", "")
            e = str(Decimal(1).exp()).replace(".", "")
        self.assertEqual(digits("give me 1000 digits of pi"), pi[:1000])
        self.assertEqual(digits("e to 1000 decimal places"), e[:1001])
        self.assertEqual(digits("what are the first ten digits of pi"), "3141592653")
        self.assertEqual(digits("pi to 767 decimals")[-6:], "999999")
        self.assertIn("1 to 1000", skill_math.answer("1001 digits of pi"))

    def test_version_news_run_and_wiki(self):
        version = skill_app.updater.current_version()
        self.assertEqual(skill_app.answer("What version are you?"), "I am JazAI %s." % version)
        news = skill_app.answer("what's new in your engine")
        self.assertIn("New in JazAI %s:\n- " % version, news)
        self.assertLess(len(news), 900)
        self.assertIn("py tool.py", skill_app.answer("how do i run tool.py in the terminal"))
        for said in ("how do i load a wiki", "what is the command to import zim files"):
            self.assertEqual(skill_app.answer(said), skill_app._TEXT["wiki"], said)
        for said in ("what's new", "what's new with you", "how do i run a marathon", "what version is python"):
            self.assertIsNone(skill_app.answer(said), said)

    def test_asking_for_the_tool_list(self):
        for said in ("run down of everything you can do", "list all available features", "what can you do",
                     "give me a rundown of all you can do", "what are your commands"):
            self.assertTrue(help_tools.asked(said), said)
        for said in ("list all available features of python", "what are the features", "run down the hill"):
            self.assertFalse(help_tools.asked(said), said)

    def test_greetings_are_not_looked_up_or_saved(self):
        jazai = engine.JazAIEngine.__new__(engine.JazAIEngine)
        jazai.conversation, jazai.observation_enabled, jazai.system_prompt = [], True, ""
        jazai.persona_settings, jazai.reply_will_be_spoken = engine.persona.load_settings(), False
        jazai.model, jazai.ollama_url = "m", "u"
        jazai.knowledge, jazai.recall, jazai.remember = mock.Mock(), mock.Mock(return_value=""), mock.Mock()
        jazai.knowledge.context_for.return_value = ""
        with mock.patch.object(engine.requests, "post") as post:
            post.return_value.json.return_value = {"message": {"content": "Hello."}}
            for said in ("hi", "Hello JazAI!", "thanks so much", "ok"):
                jazai.respond(said)
            jazai.recall.assert_not_called()
            jazai.remember.assert_not_called()
            jazai.respond("hi, my dog is called Rex")
        jazai.remember.assert_called_once()


if __name__ == "__main__":
    unittest.main()
