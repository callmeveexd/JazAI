import os
import sys
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.core import knowledge_library  # noqa: E402
from app.core.local_traffic import keep_local  # noqa: E402

NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy")


class Rules(unittest.TestCase):
    def test_without_a_proxy_nothing_changes(self):
        env = {"PATH": "x"}
        self.assertFalse(keep_local(env, lambda: {}, lambda: []))
        self.assertEqual(env, {"PATH": "x"})

    def test_a_windows_proxy_stays_in_use_for_the_internet(self):
        env = {}
        self.assertTrue(keep_local(env, lambda: {"http": "http://proxy:8080", "https": "http://proxy:8080", "ftp": "f"},
                                   lambda: [".corp.example"]))
        self.assertEqual(env["HTTPS_PROXY"], "http://proxy:8080")
        self.assertEqual(env["NO_PROXY"], ".corp.example,localhost,127.0.0.1,::1")
        self.assertNotIn("FTP_PROXY", env)

    def test_existing_exceptions_are_kept_and_not_repeated(self):
        env = {"HTTP_PROXY": "http://proxy:1", "NO_PROXY": "intranet, 127.0.0.1"}
        self.assertTrue(keep_local(env, lambda: self.fail("not needed"), lambda: []))
        self.assertEqual(env["NO_PROXY"], "intranet,127.0.0.1,localhost,::1")
        self.assertEqual(env["HTTP_PROXY"], "http://proxy:1")
        keep_local(env, dict, list)
        self.assertEqual(env["NO_PROXY"].count("localhost"), 1)

    def test_a_star_already_means_everything(self):
        env = {"HTTP_PROXY": "http://proxy:1", "NO_PROXY": "*"}
        self.assertFalse(keep_local(env, dict, list))
        self.assertEqual(env["NO_PROXY"], "*")


class Real(unittest.TestCase):
    def test_a_local_service_is_reached_past_a_dead_proxy(self):
        class Hello(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"local")

            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Hello)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%d/" % server.server_port
        clean = {k: v for k, v in os.environ.items() if k not in NAMES}
        # urllib remembers the proxies of its first request for the whole process: later tests must not inherit the dead one
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(urllib.request, "_opener", None):
            os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = "http://127.0.0.1:9"
            with self.assertRaises(requests.exceptions.ProxyError):
                requests.get(url, timeout=30)       # Windows tries a closed port for two seconds
            keep_local()
            self.assertEqual(requests.get(url, timeout=30).text, "local")
            self.assertEqual(urllib.request.urlopen(url, timeout=30).read(), b"local")

    def test_the_program_does_it_first(self):
        text = (Path(__file__).resolve().parents[1] / "src/app/ui/chat_app.py").read_text(encoding="utf-8-sig")
        body = text[text.index("def main():"):]
        self.assertLess(body.index("keep_local()"), body.index("QApplication("))


class ZimHelper(unittest.TestCase):
    def test_a_helper_that_complains_a_lot_does_not_hang_the_import(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            helper = Path(folder, "zim_helper.py")
            helper.write_text("import sys, json\nsys.stderr.write('x' * 400000 + 'the reason'); sys.stderr.flush()\n"
                              "print(json.dumps({'path': 'a', 'title': 't', 'text': 'body text'}))\n"
                              "sys.exit(3 if 'bad' in sys.argv[2] else 0)\n", encoding="utf-8")
            library = knowledge_library.KnowledgeLibrary(Path(folder, "k.db"))
            for name, fine in (("good.zim", True), ("bad.zim", False)):
                Path(folder, name).write_bytes(b"z")
                out = []

                def run():
                    try:
                        out.append(library.import_zim(Path(folder, name)))
                    except RuntimeError as error:
                        out.append(str(error))
                with mock.patch.object(knowledge_library, "__file__", str(Path(folder, "knowledge_library.py"))):
                    worker = threading.Thread(target=run, daemon=True)
                    worker.start()
                    worker.join(90)
                self.assertFalse(worker.is_alive(), "the import hangs")
                if fine:
                    self.assertEqual(out, [1])
                else:
                    self.assertTrue(out[0].endswith("the reason"))


if __name__ == "__main__":
    unittest.main()
