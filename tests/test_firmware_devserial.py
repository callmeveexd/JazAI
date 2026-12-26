"""Checks that need no board: the parsing and the rules are compiled and run, and the sketch is checked for the wiring."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
SKETCH = (FW / "JazAI_Companion.ino").read_text(encoding="utf-8-sig")
SERIAL = (FW / "devserial.h").read_text(encoding="utf-8")
PROTO = (FW / "devproto.h").read_text(encoding="utf-8")
NETSETUP = (FW / "netsetup.h").read_text(encoding="utf-8")
COMPANION = (ROOT / "src" / "app" / "core" / "companion.py").read_text(encoding="utf-8-sig")


def balanced(text):
    code = re.sub(r"//[^\n]*", "", text)
    code = re.sub(r"'(\\.|[^'\\])'", "''", code)
    code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
    return code.count("{") == code.count("}") and code.count("(") == code.count(")")


def arduinojson_dir():
    candidates = [os.environ.get("ARDUINOJSON_DIR", ""), str(ROOT / "tests" / "firmware"), "/tmp/aj",
                  str(Path.home() / "Documents" / "Arduino" / "libraries" / "ArduinoJson" / "src"),
                  str(Path.home() / "Arduino" / "libraries" / "ArduinoJson" / "src")]
    for c in candidates:
        if c and (Path(c) / "ArduinoJson.h").exists():
            return c
    return None


@unittest.skipUnless(shutil.which("g++"), "needs g++")
class Compiled(unittest.TestCase):
    def test_parsing_and_rules_pass_on_a_computer(self):
        include = arduinojson_dir()
        if not include:
            self.skipTest("ArduinoJson.h not found (set ARDUINOJSON_DIR to its src folder) - the GitHub build still compiles the sketch")
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / "devproto_test")
            build = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-I", include, "-I", str(FW), "-o", exe,
                                    str(ROOT / "tests" / "firmware" / "devproto_test.cpp")], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertEqual(build.stderr.strip(), "", "compiler warnings: " + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.stdout.strip(), "OK", run.stdout)


class Wiring(unittest.TestCase):
    def test_balanced(self):
        for name, text in (("devproto.h", PROTO), ("devserial.h", SERIAL), ("sketch", SKETCH), ("netsetup.h", NETSETUP)):
            self.assertTrue(balanced(text), name)

    def test_every_command_is_handled(self):
        names = re.findall(r'\{"(\w+)", (DC_\w+)\}', PROTO)
        self.assertGreaterEqual(len(names), 18)
        for name, enum in names:
            self.assertRegex(SERIAL, r"case %s\b" % enum, "%s (%s) has no handler" % (name, enum))
        self.assertEqual(len({n for n, _ in names}), len(names))

    def test_include_order_and_forward_declaration(self):
        order = [SKETCH.index(x) for x in ('#include "tls_roots.h"', '#include "devproto.h"', "void devEv(const char *ev, const char *text);",
                                           "void showError(const char *text) {", '#include "netsetup.h"', '#include "devserial.h"',
                                           "void drawFrame()", "void netTick()", "void loop()")]
        self.assertEqual(order, sorted(order))

    def test_hooks(self):
        self.assertIn("devSerialTick(millis())", SKETCH)
        self.assertLess(SKETCH.index("devSerialTick(millis())"), SKETCH.index("if (mode == MODE_PORTAL) { web.handleClient()"))
        self.assertIn("resolveTarget(target, now)", SKETCH)
        self.assertIn("wsConnectTo(target)", SKETCH)
        self.assertNotIn("wsConnectTo(nets[curNet])", SKETCH.split("void netTick()")[1])
        for ev in ('devEv("pair", pairCode)', 'devEv("paired", nullptr)', 'devEv("error", errorText)', 'devEv("boot", b)'):
            self.assertIn(ev, SKETCH)

    def test_a_saved_password_is_never_sent_back(self):
        self.assertNotRegex(SERIAL, r'\["pass"\]\s*=')
        self.assertIn('o["pass_set"]', SERIAL)

    def test_wiping_the_settings_needs_the_word(self):
        self.assertIn('"ERASE"', SERIAL)

    def test_only_a_listening_cable_is_written_to(self):
        self.assertIn("if (!Serial) return;", SERIAL)

    def test_blank_home_address_means_find_it_yourself(self):
        self.assertIn('strlcpy(p.host, "auto"', NETSETUP)
        self.assertIn('if (t.kind != NET_HOME', SERIAL)

    def test_discovery_message_is_the_same_on_both_sides(self):
        self.assertIn('"JAZAI-DISCOVER 1"', PROTO)
        self.assertIn('"JAZAI-HERE 1 "', PROTO)
        self.assertIn("DISCOVERY_PORT 3922", PROTO)
        discovery = (ROOT / "src" / "app" / "core" / "companion_discovery.py").read_text(encoding="utf-8")
        self.assertIn('b"JAZAI-DISCOVER 1"', discovery)
        self.assertIn('"JAZAI-HERE 1 %d"', discovery)
        self.assertIn("DISCOVERY_PORT = 3922", discovery)

    def test_the_server_starts_and_stops_discovery(self):
        self.assertIn("companion_discovery.start(", COMPANION)
        self.assertIn("self._discovery.close()", COMPANION)


if __name__ == "__main__":
    unittest.main()
