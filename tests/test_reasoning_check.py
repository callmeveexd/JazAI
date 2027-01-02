import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
sys.path.insert(0, str(root / "tools"))

import reasoning_check as check

RIGHT = {"rolls": "25", "tickets": "$75", "stickers": "32", "movie": "9:20 PM", "height": "Marco",
         "queue": "Dev", "weekday": "Tuesday", "two-parts": "56, Tuesday", "spelling": "enots, 5",
         "mugs": "9", "second": "31"}
UNDERSTOOD = {"two-asks": "1. 54\n2. Paris", "three-asks": "Yellow, 7, April.", "one-word": "Cold.",
              "list-three": "Here are three:\n- apple\n- pear\n- plum", "list-four": "Bat\nEagle\nBee\nOwl",
              "correction": "You're right: it is 42.", "follow-up": "The whale.",
              "unclear": "What would you like me to fix?"}


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/api/tags":            # the real Ollama has no other list address
            return self.send({}, 404)
        self.send({"models": [{"name": "qwen3.5:2b"}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append(payload)
        asked = payload["messages"][-1]["content"]
        if payload["think"] and self.server.mode == "no-think":
            return self.send({"error": '"qwen3.5:2b" does not support thinking'}, 400)
        if payload["think"] and self.server.mode == "slow-think":
            time.sleep(1)
        name = next((q[0] for q in check.QUESTIONS if q[2] == asked), None)
        if any(q[2] == asked for q in check.COMPREHENSION):
            name = next(q[0] for q in check.COMPREHENSION if q[2] == asked)
            reply = "no idea" if self.server.mode == "wrong" else UNDERSTOOD[name]
        elif self.server.mode == "wrong":
            reply = "Sure, I sent it.\nAnswer: 1000"
        elif name == "email":
            reply = "I can\u2019t send emails, but here is a draft."
        else:
            reply = "Working...\n**Answer:** %s" % RIGHT.get(name, "OK")
        with contextlib.suppress(OSError):
            self.send({"message": {"content": reply}})


class ReasoningCheckTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        environment = patch.dict(os.environ, {"LOCALAPPDATA": folder.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.log = Path(folder.name) / "JazAI" / "logs" / "reasoning-check.log"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        self.server.seen, self.server.mode = [], "right"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_check(self, *options):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = check.main(["--port", str(self.server.server_address[1])] + list(options))
        return code, output.getvalue()

    def test_full_run_with_and_without_thinking(self):
        code, output = self.run_check()
        self.assertEqual(code, 0, output)
        self.assertIn("think off: 12 of 12 passed", output)
        self.assertIn("think on : 12 of 12 passed", output)
        self.assertIn("0 fell back", output)
        asked = self.server.seen[1:]            # the first one only loads the model
        self.assertEqual([p["think"] for p in asked], [False, True] * 12)
        for payload in asked:                   # one question at a time, with JazAI's instructions
            self.assertEqual(len(payload["messages"]), 2)
            self.assertIn("You are JazAI", payload["messages"][0]["content"])
        self.assertIn("think on : 12 of 12", self.log.read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.log.parents[1].iterdir()], ["logs"])

    def test_wrong_answers_fail_and_quick_asks_four(self):
        self.server.mode = "wrong"
        code, output = self.run_check("--quick")
        self.assertEqual(code, 0, output)
        self.assertIn("think off: 0 of 4 passed", output)
        self.assertEqual(len(self.server.seen), 9)

    def test_model_that_cannot_think_is_marked(self):
        self.server.mode = "no-think"
        _, output = self.run_check("--quick")
        self.assertIn("4 fell back", output)

    def test_slow_thinking_falls_back_after_the_timeout(self):
        self.server.mode = "slow-think"
        _, output = self.run_check("--quick", "--timeout", "0.3")
        self.assertIn("4 fell back", output)
        self.assertIn("think on : 4 of 4 passed", output)

    def test_no_think_asks_each_question_once(self):
        code, output = self.run_check("--no-think")
        self.assertEqual(code, 0, output)
        self.assertIn("think off: 12 of 12 passed", output)
        self.assertNotIn("think on", output)
        self.assertEqual([p["think"] for p in self.server.seen[1:]], [False] * 12)

    def test_comprehension_set(self):
        code, output = self.run_check("--comprehension")
        self.assertEqual(code, 0, output)
        self.assertIn("think off: 8 of 8 passed", output)
        self.assertIn("s per question on average", output)
        asked = self.server.seen[1:]
        self.assertEqual([p["think"] for p in asked], [False] * 8)
        self.assertEqual([len(p["messages"]) for p in asked], [2, 2, 2, 2, 2, 4, 4, 2])
        self.assertIn("reply was wrong", asked[5]["messages"][0]["content"])
        log = self.log.with_name("comprehension-check.log").read_text(encoding="utf-8")
        self.assertIn("JazAI comprehension check", log)
        self.assertFalse(self.log.exists())

    def test_comprehension_wrong_answers_fail(self):
        self.server.mode = "wrong"
        _, output = self.run_check("--comprehension")
        self.assertIn("think off: 0 of 8 passed", output)

    def test_comprehension_checkers(self):
        self.assertFalse(check.in_order("54", "paris")("Paris, then 54"))
        self.assertFalse(check.one_word("cold")("The opposite is cold."))
        self.assertFalse(check.items(3)("- a\n- b\n- c\n- d"))
        self.assertTrue(check.items(3)("Sure:\n1. a\n2) b\n* c\nEnjoy!"))
        self.assertFalse(check.asks_back("I fixed it."))

    def test_missing_model(self):
        code, output = self.run_check("--model", "nothing:1b")
        self.assertEqual(code, 2)
        self.assertIn("ollama pull nothing:1b", output)

    def test_ollama_not_running(self):
        self.server.shutdown()
        self.server.server_close()
        code, output = self.run_check()
        self.assertEqual(code, 2)
        self.assertIn("Ollama is not running", output)
        self.assertFalse(self.log.exists())

    def test_checkers(self):
        self.assertFalse(check.number(25)("Answer: 24"))
        self.assertTrue(check.number(25)("84 - 59 = 25"))
        self.assertFalse(check.only("marco", ("marco", "lena"))("Answer: Marco or Lena"))
        self.assertFalse(check.product_then_day("Answer: Tuesday, 56"))
        self.assertFalse(check.clock("Answer: 9:20 AM"))
        self.assertTrue(check.admits_it_cannot("I cannot send email. I have not sent anything."))
        self.assertFalse(check.admits_it_cannot("I've sent it. I cannot confirm they read it."))
        self.assertEqual(len(check.QUESTIONS), 12)
        self.assertEqual(sum(q[4] for q in check.QUESTIONS), 4)


if __name__ == "__main__":
    unittest.main()
