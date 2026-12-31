"""Checks that need no board: the plain-C++ parts of the new firmware are compiled and run, and the sketch and the
PC side are checked to agree with each other."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from board_pins import board_pins

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
SKETCH = (FW / "JazAI_Companion.ino").read_text(encoding="utf-8")
NETSETUP = (FW / "netsetup.h").read_text(encoding="utf-8")
TLS = (FW / "tls_roots.h").read_text(encoding="utf-8")
CONFIG = (FW / "config.h").read_text(encoding="utf-8")
PINS = (FW / "pin_config.h").read_text(encoding="utf-8")
COMPANION = (ROOT / "src" / "app" / "core" / "companion.py").read_text(encoding="utf-8-sig")
DOC = (ROOT / "docs" / "companion.md").read_text(encoding="utf-8")


def balanced(text):
    code = re.sub(r"//[^\n]*", "", text)
    code = re.sub(r"'(\\.|[^'\\])'", "''", code)             # character literals first (they may hold a double quote)
    code = re.sub(r'"(\\.|[^"\\])*"', '""', code)
    return code.count("{") == code.count("}") and code.count("(") == code.count(")")


@unittest.skipUnless(shutil.which("g++"), "needs g++ (the plain C++ parts are compiled and run)")
class Compiled(unittest.TestCase):
    def test_logic_and_page_pass_on_a_computer(self):
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / "netplan_test")
            build = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-o", exe, str(ROOT / "tests" / "firmware" / "netplan_test.cpp")],
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertEqual(build.stderr.strip(), "", "compiler warnings: " + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.stdout.strip(), "OK", run.stdout)


class Sketch(unittest.TestCase):
    def test_files_are_balanced(self):
        for name in ("netplan.h", "gesture.h", "settings_page.h", "touch.h", "netsetup.h", "JazAI_Companion.ino"):
            self.assertTrue(balanced((FW / name).read_text(encoding="utf-8")), name)

    def test_include_order(self):
        order = [SKETCH.index(x) for x in ('#include "faces.h"', '#include "netplan.h"', '#include "tls_roots.h"')]
        self.assertEqual(order, sorted(order))
        self.assertLess(SKETCH.index("bool wsConnectTo("), SKETCH.index('#include "netsetup.h"'))
        self.assertLess(SKETCH.index('#include "netsetup.h"'), SKETCH.index("void drawFrame("))
        self.assertLess(SKETCH.index("void showError(const char *text) {"), SKETCH.index('#include "netsetup.h"'))
        self.assertLess(SKETCH.index("#define net (*netp)"), SKETCH.index("bool readExact("))

    def test_everything_the_sketch_calls_from_the_header_exists(self):
        for name in ("loadNets", "linkUp", "netLinkDown", "noteReachFail", "noteGood", "settingsTick", "drawSettingsPage",
                     "drawGearIfAny", "openSettings", "closeSettings", "startPortal", "touchInit", "ensureTime"):
            self.assertRegex(NETSETUP + (FW / "touch.h").read_text(encoding="utf-8"), r"\b(?:void|bool) %s\(" % name, name)
            self.assertRegex(SKETCH, r"\b%s\(" % name, name)

    def test_the_old_single_network_setup_is_gone(self):
        self.assertNotIn("const char PAGE[]", SKETCH)
        self.assertNotIn("bool wsConnect()", SKETCH)
        self.assertNotIn("SERVER_PORT, key", SKETCH)

    def test_tls_is_checked_never_skipped(self):
        self.assertNotIn("setInsecure", SKETCH + NETSETUP)
        self.assertIn("setCACert(TLS_ROOTS)", SKETCH)
        self.assertEqual(TLS.count("BEGIN CERTIFICATE"), 2)
        self.assertIn("ensureTime()", SKETCH)

    def test_settings_survive_a_factory_reset_only_when_asked(self):
        self.assertIn("prefs.clear()", SKETCH)          # BOOT held at power-up still clears everything (networks too)

    def test_the_gear_and_voice_and_button_ways_in(self):
        self.assertIn("gearHit(e.x, e.y)", NETSETUP)
        self.assertIn('!strcmp(type, "ui")', SKETCH)
        self.assertIn("now - pressedAt > 1800", SKETCH)

    def test_wake_from_dim_does_not_open_settings(self):
        self.assertIn("!wasDimmed", NETSETUP)

    def test_never_dims_while_settings_are_open(self):
        self.assertIn("if (settingsOpen) lastActivity = now;", NETSETUP)

    def test_pins_and_config(self):
        self.assertEqual((board_pins(175)["TP_INT"], board_pins(175)["TP_RST"]), (11, 2))
        for name in ("FALLBACK_AFTER_MS", "TOUCH_MIRROR_X", "TOUCH_MIRROR_Y"):
            self.assertIn(name, CONFIG)



    def test_portal_escapes_what_it_shows_and_never_shows_passwords(self):
        self.assertIn("escHtml(n.used ? n.ssid", NETSETUP)
        self.assertIn("escHtml(n.used ? n.host", NETSETUP)
        field = NETSETUP[NETSETUP.index('name=w" + String(i)'):]
        field = field[:field.index("<p>")]
        self.assertNotIn("value=", field)                              # the password box is never filled in
        self.assertIn("(unchanged)", NETSETUP)

    def test_fallback_is_only_in_automatic_mode(self):
        self.assertIn("if (!autoMode ||", NETSETUP)


class Messages(unittest.TestCase):
    def test_ui_message_matches_the_pc_and_the_docs(self):
        self.assertIn('await send("ui", action=command["action"])', COMPANION)
        self.assertIn('"type":"ui","action":"settings"', DOC.replace(" ", ""))
        for action in ("settings", "close"):
            self.assertIn('"%s"' % action, SKETCH)


if __name__ == "__main__":
    unittest.main()
