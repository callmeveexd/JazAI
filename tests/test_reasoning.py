"""Reasoning first for the questions that need it. Fakes stand in for Ollama."""
import unittest
from unittest import mock

import requests

from app.core import engine as engine_module
from app.core import model_settings
from app.core.engine import JazAIEngine, THINK_TIMEOUT_SECONDS


def reply(content, status=200, error=None, thinking=None):
    response = mock.Mock(status_code=status)
    response.json.return_value = {"error": error} if error else {"message": {"content": content, "thinking": thinking}}
    if status >= 400:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(error)
    return response


def make_engine():
    engine = JazAIEngine.__new__(JazAIEngine)
    engine.model, engine.ollama_url = "qwen3.5:2b", "http://127.0.0.1:11434/api/chat"
    engine.conversation, engine.system_prompt = [], "You are JazAI."
    engine.persona_settings = {"name": "JazAI", "address_as": "", "style": "friendly"}
    engine.reply_will_be_spoken = False
    engine.reasoning_enabled = True
    engine.observation_enabled = False
    engine.knowledge = mock.Mock(context_for=mock.Mock(return_value=""))
    engine.recall = lambda message: ""
    return engine


class TriggerTests(unittest.TestCase):

    def test_questions_that_need_reasoning(self):
        engine = make_engine()
        for message in ("Why does ice float on water?", "Compare SSDs and hard drives",
                        "Help me plan a week of dinners", "Solve this puzzle for me",
                        "Explain it step by step",
                        "A train goes 60 miles in 2 hours. How far does it go in 5 hours?"):
            self.assertTrue(engine.should_think(message), message)

    def test_ordinary_messages(self):
        engine = make_engine()
        for message in ("hello", "What is the capital of France?", "why?", "why not", "Tell me a joke",
                        "What is my plan today?", "How many legs does a spider have?", "Thanks a lot"):
            self.assertFalse(engine.should_think(message), message)

    def test_everyday_talk_does_not_trigger(self):
        engine = make_engine()
        for message in ("why not just say hi", "why don't you tell me a joke", "why are you so slow",
                        "that's why I asked you", "Why thank you, that's very kind", "compare",
                        "what time should I work out today", "I have a work out plan", "what is the plan for today",
                        "show me my plan for the week", "we need a plan B", "remind me to plan my trip tomorrow",
                        "add prove it to my list", "open debug folder", "I bought a puzzle for my kid yesterday",
                        "how much is 5 plus 3", "Write an email saying I can't figure it out",
                        'translate "why is the sky blue today" to French'):
            self.assertFalse(engine.should_think(message), message)

    def test_more_requests_that_do(self):
        engine = make_engine()
        for message in ("why does my PC keep freezing", "OK so why is the sky blue?", "Explain why ice floats",
                        "Help me debug this Python error", "plan a trip to Japan", "Can you plan my week",
                        "create a workout plan", "I need a meal plan", "What's the difference between TCP and UDP",
                        "Which is better, AMD or Intel?", "Should I buy a laptop or a desktop?",
                        "Help me figure out why the light flickers", "solve 3x + 5 = 20",
                        "A shirt costs 20 dollars with a 25% discount. What is the final price?",
                        "How long will it take to save 1000 dollars at 50 a week"):
            self.assertTrue(engine.should_think(message), message)

    def test_switched_off_spoken_or_unsupported(self):
        for name, value in (("reasoning_enabled", False), ("reply_will_be_spoken", True),
                            ("cannot_think", {"qwen3.5:2b"})):
            engine = make_engine()
            setattr(engine, name, value)
            self.assertFalse(engine.should_think("Why does ice float on water?"), name)


class RequestTests(unittest.TestCase):

    def ask(self, engine, *replies, message="Why does ice float on water?"):
        with mock.patch.object(engine_module.requests, "post", side_effect=list(replies)) as post:
            answer = engine.respond(message)
        return answer, [(c.kwargs["json"]["think"], c.kwargs["timeout"]) for c in post.call_args_list]

    def test_reasons_and_never_shows_the_thinking(self):
        engine = make_engine()
        answer, calls = self.ask(engine, reply("It is less dense.", thinking="SECRET"))
        self.assertEqual("It is less dense.", answer)
        self.assertEqual([(True, THINK_TIMEOUT_SECONDS)], calls)
        self.assertNotIn("SECRET", str(engine.conversation))
        answer, _calls = self.ask(make_engine(), reply("<think>SECRET</think>\nDone."))
        self.assertEqual("Done.", answer)

    def test_ordinary_message_is_unchanged(self):
        _answer, calls = self.ask(make_engine(), reply("Paris."), message="What is the capital of France?")
        self.assertEqual([(False, engine_module.REPLY_TIMEOUT_SECONDS)], calls)

    def test_falls_back_when_slow_empty_or_unfinished(self):
        for first in (requests.exceptions.ReadTimeout(), reply(""), reply("<think>still going"),
                      reply("", 500, "out of memory")):
            answer, calls = self.ask(make_engine(), first, reply("Quick answer."))
            self.assertEqual("Quick answer.", answer)
            self.assertEqual([True, False], [think for think, _timeout in calls])

    def test_thinking_left_in_any_reply_is_removed(self):
        for content, message in (("<think>SECRET</think>\nDone.", "What is the capital of France?"),
                                 ("SECRET\n</think>\n\nDone.", "What is the capital of France?")):
            engine = make_engine()
            answer, _calls = self.ask(engine, reply(content), message=message)
            self.assertEqual("Done.", answer)
            self.assertNotIn("SECRET", str(engine.conversation))
            with mock.patch.object(engine_module.requests, "post", return_value=reply(content)):
                self.assertEqual("Done.", engine.complete("rules", "write it"))

    def test_an_answer_about_the_tags_is_kept(self):
        text = "Reasoning models wrap it in `<think>` and `</think>` tags."
        answer, _calls = self.ask(make_engine(), reply(text), message="What are think tags?")
        self.assertEqual(text, answer)

    def test_reasoning_does_not_lengthen_the_longest_wait(self):
        clock = mock.Mock(side_effect=[1000.0, 1000.0 + THINK_TIMEOUT_SECONDS])
        with mock.patch.object(engine_module.time, "monotonic", clock):
            _answer, calls = self.ask(make_engine(), requests.exceptions.ReadTimeout(), reply("Quick."))
        self.assertEqual(engine_module.REPLY_TIMEOUT_SECONDS, sum(timeout for _think, timeout in calls))

    def test_model_that_rejects_think_is_asked_only_once(self):
        engine = make_engine()
        rejected = reply("", 400, '"tiny" does not support thinking')
        self.ask(engine, rejected, reply("One."))
        _answer, calls = self.ask(engine, reply("Two."))
        self.assertEqual([False], [think for think, _timeout in calls])
        engine.model = "another:1b"                 # a switched model gets its own chance
        self.assertTrue(engine.should_think("Why does ice float on water?"))


class SettingTests(unittest.TestCase):

    def test_off_by_default_and_saved(self):
        model_settings.reasoning_file().unlink(missing_ok=True)
        self.assertFalse(model_settings.load_reasoning())
        model_settings.save_reasoning(True)
        model_settings.save_model("qwen3.5:2b")
        self.assertTrue(model_settings.load_reasoning())
        model_settings.reasoning_file().unlink()


if __name__ == "__main__":
    unittest.main()
