"""Regression tests for the 0.1.12 memory, reply and library fixes."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from app.core import brain_copy, brain_graph, model_advisor, model_settings, persona  # noqa: E402
from app.core import engine as engine_module  # noqa: E402
from app.core import knowledge_library  # noqa: E402

requests = engine_module.requests
BANK = "jazai-" + "0" * 32


class Service(BaseHTTPRequestHandler):
    """A stand-in memory service: configuration answers at once, the rest when told to."""

    def log_message(self, *_):
        pass

    def reply(self, data):
        body = json.dumps(data).encode()
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def do_GET(self):
        self.reply({"bank_id": BANK, "config": {}, "overrides": {}})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.endswith("/recall"):
            self.server.recalls += 1
            if self.server.recall_hangs:
                self.server.release.wait(90)
            self.reply({"results": []})
        else:
            self.server.saving.set()
            self.server.release.wait(90)
            self.reply({"success": True, "bank_id": BANK, "items_count": 1, "async": False})


@contextlib.contextmanager
def memory_service(recall_hangs=False):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    server.recall_hangs, server.recalls = recall_hangs, 0
    server.release, server.saving = threading.Event(), threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
            yield server, "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()


def real_engine(url):
    with patch.object(engine_module, "KnowledgeLibrary", Mock()):
        engine = engine_module.JazAIEngine(hindsight_url=url, bank_id=BANK)
    engine.memory_initialized = True
    return engine


class MemoryConnectionTests(unittest.TestCase):
    def save(self, engine, outcome):
        def work():
            try:
                engine.memory.retain(bank_id=BANK, content="x")
                outcome.append("saved")
            except Exception as error:
                outcome.append(error)
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread

    def test_a_lookup_does_not_wait_for_a_memory_that_is_being_saved(self):
        with memory_service() as (server, url):
            engine = real_engine(url)
            self.save(engine, [])
            self.assertTrue(server.saving.wait(30))
            answered = threading.Event()
            threading.Thread(target=lambda: (engine.recall("hi"), answered.set()), daemon=True).start()
            in_time = answered.wait(45)
            server.release.set()
            self.assertTrue(in_time, "the lookup waited behind the save")
            self.assertEqual(server.recalls, 1)
            engine.close()

    def test_a_service_that_hangs_holds_a_reply_up_only_briefly(self):
        self.assertLessEqual(engine_module.MEMORY_LOOKUP_TIMEOUT_SECONDS, 60)
        with memory_service(recall_hangs=True) as (_server, url), \
                patch.object(engine_module, "MEMORY_LOOKUP_TIMEOUT_SECONDS", 1), \
                contextlib.redirect_stdout(io.StringIO()):
            engine = real_engine(url)
            started = time.monotonic()
            self.assertEqual(engine.recall("hi"), "")
            self.assertLess(time.monotonic() - started, 45)
            engine.close()

    def test_closing_stops_a_call_that_is_still_waiting(self):
        with memory_service() as (server, url), patch.object(engine_module, "MEMORY_CLOSE_SECONDS", 2):
            engine = real_engine(url)
            outcome = []
            thread = self.save(engine, outcome)
            self.assertTrue(server.saving.wait(30))
            started = time.monotonic()
            engine.close()
            thread.join(30)
            self.assertLess(time.monotonic() - started, 45)
            while not engine.memory._loop.is_closed() and time.monotonic() - started < 45:
                time.sleep(0.05)
            self.assertIsInstance(outcome[0], ConnectionError)
            self.assertTrue(engine.memory._loop.is_closed())

    def test_the_answer_does_not_wait_for_the_facts_to_be_worked_out(self):
        engine = reply_engine()
        engine.observation_enabled = engine.memory_initialized = True
        engine.memory = Mock()
        engine.bank_id = BANK
        with patch.object(requests, "post", return_value=answer({"message": {"content": "Hi"}})):
            engine.respond("I like tea")
        self.assertIs(engine.memory.retain.call_args.kwargs["retain_async"], True)

    def test_the_answer_is_shown_before_the_message_is_saved(self):
        # When the memory service hangs, saving takes up to 300 seconds to give up.
        engine = reply_engine()
        engine.observation_enabled = engine.memory_initialized = True
        engine.bank_id = BANK
        order = []
        engine.memory = Mock(retain=lambda **_kwargs: order.append("saved"))
        with patch.object(requests, "post", return_value=answer({"message": {"content": "Hi"}})):
            self.assertEqual(engine.respond("I like tea", order.append), "Hi")
        self.assertEqual(order, ["Hi", "saved"])


def answer(body, status=200):
    response = requests.Response()
    response.status_code = status
    response.url = "http://127.0.0.1:11434/api/chat"
    response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return response


def reply_engine():
    engine = engine_module.JazAIEngine.__new__(engine_module.JazAIEngine)
    engine.system_prompt = "Test"
    engine.model = "qwen3.5:2b"
    engine.ollama_url = "http://127.0.0.1:11434/api/chat"
    engine.observation_enabled = False
    engine.conversation = []
    engine.recall = Mock(return_value="")
    engine.persona_settings = {}
    engine.reply_will_be_spoken = False
    engine.knowledge = Mock(context_for=Mock(return_value=""))
    return engine


class ReplyErrorTests(unittest.TestCase):
    def failure(self, **post):
        engine = reply_engine()
        with patch.object(requests, "post", **post), self.assertRaises(RuntimeError) as caught:
            engine.respond("Hello")
        self.assertEqual(engine.conversation, [])
        return str(caught.exception)

    def test_the_reason_ollama_gives_is_shown(self):
        text = self.failure(return_value=answer({"error": "model 'qwen3.5:2b' not found"}, 404))
        self.assertIn("not found", text)
        self.assertIn("model 'qwen3.5:2b'", text)

    def test_an_unreadable_error_page_still_gives_a_reason(self):
        self.assertIn("500", self.failure(return_value=answer(b"oops", 500)))

    def test_broken_or_unexpected_replies(self):
        for body in (b'{"message": {"cont', {"done": True}, {"message": None}, []):
            with self.subTest(body=body):
                self.assertIn("could not read", self.failure(return_value=answer(body)))

    def test_an_empty_reply_is_not_kept_as_an_answer(self):
        for content in ("", " \n", None):
            with self.subTest(content=content):
                self.assertIn("empty reply", self.failure(return_value=answer({"message": {"content": content}})))

    def test_ollama_stopped_or_stopping_midway(self):
        for error in (requests.exceptions.ConnectionError("refused"),
                      requests.exceptions.ChunkedEncodingError("cut off")):
            with self.subTest(error=error):
                self.assertIn("could not reach", self.failure(side_effect=error))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        environment = patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        environment.start()
        self.addCleanup(environment.stop)

    def test_a_style_of_the_wrong_kind_does_not_stop_the_app(self):
        path = persona.config_file()
        path.parent.mkdir(parents=True)
        for style in ([], {}, 5, None):
            path.write_text(json.dumps({"name": "Sam", "style": style}), encoding="utf-8")
            self.assertEqual(persona.load_settings()["style"], persona.DEFAULT_STYLE)

    def test_saving_waits_for_a_file_another_program_holds_for_a_moment(self):
        # Windows answers with "access denied" while an antivirus reads the file; simulated here.
        real, tries = Path.replace, []

        def busy(source, target):
            tries.append(1)
            if len(tries) % 3:
                raise PermissionError(13, "Access is denied")
            return real(source, target)

        with patch.object(Path, "replace", busy):
            model_settings.save_model("qwen3.5:4b")
            persona.save_settings({"name": "Sam"})
        self.assertEqual(model_settings.load_model(), "qwen3.5:4b")
        self.assertEqual(persona.load_settings()["name"], "Sam")

    def test_a_missing_models_drive_does_not_break_the_model_check(self):
        with patch.object(model_advisor.shutil, "disk_usage", side_effect=FileNotFoundError(3, "no such drive")):
            self.assertEqual(model_advisor._disk_free_gb(self.folder)[0], 0.0)

    def test_graphics_card_names_in_another_code_page(self):
        def run(_command, **options):
            text = b"Carte \x81 vid\x8do\r\n".decode("cp1252", options.get("errors") or "strict")
            return types.SimpleNamespace(stdout=text, returncode=0)
        with patch.object(model_advisor.os, "name", "nt"):
            names = model_advisor._other_gpus(run)
        self.assertEqual(len(names), 1)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "knowledge.sqlite3"

    def test_a_damaged_file_is_set_aside_and_jazai_opens(self):
        self.path.write_bytes(b"\0" * 5000 + b"junk")
        with contextlib.redirect_stdout(io.StringIO()):
            library = knowledge_library.KnowledgeLibrary(self.path)
        self.assertEqual(library.stats()["documents"], 0)
        source = library.add_source("t", "T")
        self.assertTrue(library.add_document(source, "a", "A", "fresh start"))
        kept = [p for p in self.path.parent.iterdir() if ".damaged-" in p.name]
        self.assertEqual(kept[0].read_bytes(), b"\0" * 5000 + b"junk")

    def test_a_file_that_cannot_be_opened_does_not_stop_jazai(self):
        self.path.mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            library = knowledge_library.KnowledgeLibrary(self.path)
            self.assertEqual(library.stats()["documents"], 0)
        self.assertTrue(self.path.is_dir())

    def test_search_finds_words_with_accents_and_other_alphabets(self):
        library = knowledge_library.KnowledgeLibrary(self.path)
        source = library.add_source("t", "T")
        library.add_document(source, "a", "Essen", "Alles \u00fcber K\u00e4se")
        library.add_document(source, "b", "Moscow", "\u041c\u043e\u0441\u043a\u0432\u0430")
        self.assertEqual([r["title"] for r in library.search("K\u00e4se")], ["Essen"])
        self.assertEqual([r["title"] for r in library.search("\u041c\u043e\u0441\u043a\u0432\u0430")], ["Moscow"])

    def test_the_archive_helper_works_with_the_windows_code_page(self):
        # On Windows the helper's output pipe uses cp1252; PYTHONIOENCODING simulates that.
        package = self.path.parent / "libzim"
        package.mkdir()
        (package / "__init__.py").write_text("")
        (package / "reader.py").write_text(
            "class Item:\n"
            "    mimetype = 'text/html'\n"
            "    content = ('<p>' + 'K\\u00e4se \\u65e5\\u672c\\u8a9e ' * 20 + '</p>').encode()\n"
            "class Entry:\n"
            "    is_redirect, path, title = False, 'a', '\\u65e5\\u672c\\u8a9e'\n"
            "    def get_item(self): return Item()\n"
            "class Archive:\n"
            "    all_entry_count = 1\n"
            "    def __init__(self, path): pass\n"
            "    def _get_entry_by_id(self, number): return Entry()\n", encoding="utf-8")
        archive = self.path.parent / "x.zim"
        archive.write_bytes(b"")
        library = knowledge_library.KnowledgeLibrary(self.path)
        with patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(self.path.parent)}):
            self.assertEqual(library.import_zim(archive), 1)
        found = library.search("\u65e5\u672c\u8a9e")[0]
        self.assertEqual(found["title"], "\u65e5\u672c\u8a9e")
        self.assertIn("K\u00e4se", found["content"])


class BrainTests(unittest.TestCase):
    def test_combining_large_brains_is_quick(self):
        names = ["e%d" % i for i in range(10)]
        graphs = [brain_graph.normalize_graph(bank, {"nodes": [
            {"data": {"id": str(i), "text": "%s %d" % (bank, i), "entities": names}} for i in range(700)]})
            for bank in ("a", "b", "c")]
        started = time.monotonic()
        merged = brain_graph.merge_graphs(graphs)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(len(merged["edges"]), 300)

    def test_a_copy_is_recognised_after_the_service_reworded_it(self):
        source = brain_graph.normalize_graph("work", {"nodes": [{"data": {"id": "1", "text": "Likes green tea"}}]})
        sent = []
        empty = brain_graph.normalize_graph(BANK, {})
        brain_copy.copy_memories(lambda *call: sent.append(call), BANK, "work",
                                 brain_copy.candidates(source, empty), "Work")
        here = brain_graph.normalize_graph(BANK, {
            "nodes": [{"data": {"id": "9", "text": "The user enjoys green tea | Involving: user"}}],
            "table_rows": [{"id": "9", "fact_type": "world", "tags": sent[0][3]}]})
        self.assertTrue(brain_copy.candidates(source, here)[0]["duplicate"])


if __name__ == "__main__":
    unittest.main()
