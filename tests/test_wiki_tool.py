"""The AI model may ask for a Kiwix search; JazAI lists the real archives and asks before downloading."""
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core import guide_lookup, wiki_tool
from app.core.engine import JazAIEngine
from app.ui import chat_app
import test_window

SAID = "could you hunt down something offline about beekeeping in english"


def call(**arguments):
    return [{"type": "function", "function": {"name": "search_wiki", "arguments": arguments}}]


class Words(unittest.TestCase):
    def test_only_the_users_words_are_searched(self):
        self.assertEqual(wiki_tool.query(SAID, call(topic="beekeeping", language="english")), "beekeeping english")
        self.assertEqual(wiki_tool.query(SAID, call(topic="beekeeping secretname offline wiki")), "beekeeping english")
        for bad in (call(topic="my bank password"), call(), call(topic=5), [{"function": {"name": "delete"}}], None, "x"):
            self.assertIsNone(wiki_tool.query(SAID, bad), bad)

    def test_a_language_word_in_the_topic_stays_in_the_topic(self):
        said = "something offline about french cooking"
        for arguments in (dict(topic="french cooking"), dict(topic="french cooking", language="french")):
            self.assertEqual(wiki_tool.query(said, call(**arguments)), "french cooking")
        self.assertEqual(wiki_tool.query("an offline wikipedia in french please", call(topic="french wikipedia")),
                         "wikipedia french")

    def test_accented_words_and_possessives_stay_whole(self):
        self.assertEqual(wiki_tool.query("an offline wiki about Pok\u00e9mon", call(topic="pok\u00e9mon")), "pok\u00e9mon")
        self.assertEqual(wiki_tool.query("a wiki about a beginner's garden", call(topic="beginner's garden")),
                         "beginner garden")

    def test_arguments_sent_as_text(self):
        calls = [{"function": {"name": "search_wiki", "arguments": '{"topic": "beekeeping"}'}}]
        self.assertEqual(wiki_tool.query(SAID, calls), "beekeeping english")
        calls[0]["function"]["arguments"] = "{broken"
        self.assertIsNone(wiki_tool.query(SAID, calls))

    def test_the_built_in_commands(self):
        for said, words in (("download wikipedia offline", "wikipedia"), ("get wikipedia in spanish", "wikipedia spanish"),
                            ("i want an offline wikipedia", "wikipedia"),
                            ("find me an offline wiki about cooking", "cooking"),
                            ("find a good wiki about bees", "bees")):
            request = guide_lookup.parse(said)
            self.assertEqual((request.kind, request.query), ("catalog", words), said)
        self.assertIsNone(guide_lookup.parse("download wikipedia"))
        for said in ("search my guides", "search the guides"):
            self.assertIsNone(guide_lookup.parse(said), said)
        self.assertEqual(guide_lookup.parse("search my survival guides").query, "survival")

    def test_ordinary_chat_is_not_offered_the_tool(self):
        self.assertTrue(wiki_tool.wanted(SAID))
        self.assertFalse(wiki_tool.wanted("how are you today"))


class Reply:
    def __init__(self, message, status=200, error=""):
        self.status_code, self._body = status, {"message": message, "error": error}

    def json(self):
        return self._body

    def raise_for_status(self):
        pass


def engine():
    e = JazAIEngine.__new__(JazAIEngine)
    e.observation_enabled, e.model, e.ollama_url, e.conversation = False, "m", "u", []
    e.system_prompt, e.persona_settings, e.reply_will_be_spoken = "s", chat_app.persona.load_settings(), False
    e.knowledge = mock.Mock(context_for=lambda _m: "")
    e.recall, e.allow_wiki_tool = lambda _m: "", True
    return e


class Engine(unittest.TestCase):
    def test_a_tool_call_becomes_a_search_in_our_own_words(self):
        e = engine()
        with mock.patch("app.core.engine.requests.post",
                        return_value=Reply({"content": "I downloaded it!", "tool_calls": call(topic="beekeeping")})) as post:
            answer = e.respond(SAID)
        self.assertIn("tools", post.call_args.kwargs["json"])
        self.assertEqual(e.wiki_request, "beekeeping english")
        self.assertNotIn("downloaded it", answer)

    def test_no_tool_for_chat_or_for_a_device(self):
        for said, allowed in (("hello there friend", True), (SAID, False)):
            e = engine()
            e.allow_wiki_tool = allowed
            with mock.patch("app.core.engine.requests.post", return_value=Reply({"content": "Hi."})) as post:
                e.respond(said)
            self.assertNotIn("tools", post.call_args.kwargs["json"])

    def test_a_model_without_tools_still_answers(self):
        replies = [Reply({}, 400, "m does not support tools"), Reply({"content": "Sorry."})]
        with mock.patch("app.core.engine.requests.post", side_effect=replies):
            self.assertEqual(engine().respond(SAID), "Sorry.")


    def test_a_tool_that_spoils_the_reply_is_taken_away(self):
        for first in (Reply({"content": ""}), Reply({}, 500, "error parsing tool call")):
            with mock.patch("app.core.engine.requests.post", side_effect=[first, Reply({"content": "Yes."})]) as post:
                self.assertEqual(engine().respond(SAID), "Yes.")
            self.assertNotIn("tools", post.call_args.kwargs["json"])

    def test_searches_switched_off(self):
        e = engine()
        with mock.patch("app.core.engine.requests.post", return_value=Reply({"tool_calls": call(topic="beekeeping")})), \
                mock.patch("app.core.zim_library.load_permissions", return_value={"search": False}):
            answer = e.respond(SAID)
        self.assertIn("switched off", answer)
        self.assertIsNone(e.wiki_request)


class Window(test_window.WindowTests):
    def test_the_search_follows_the_reply(self):
        window = self.window
        window.engine.wiki_request = "beekeeping english"
        with mock.patch.object(chat_app.JazAIWindow, "search_kiwix_catalog") as search:
            window.show_answer("Searching Kiwix.")
            for _ in range(5):
                QApplication.processEvents()
        search.assert_called_once_with(offer=True)
        self.assertEqual(window.knowledge_query.text(), "beekeeping english")
        self.assertIsNone(window.engine.wiki_request)


for _name in dir(test_window.WindowTests):          # only its set-up is wanted here, not its tests again
    if _name.startswith("test_") and _name not in Window.__dict__:
        setattr(Window, _name, None)
del _name

if __name__ == "__main__":
    unittest.main()
