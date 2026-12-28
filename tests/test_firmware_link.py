"""The board's connection code, taken from the sketch itself, run on a computer against a pretend PC: a long answer, a PC
that goes to sleep, a full send buffer, very long and broken messages, and a board that has been on for weeks."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_firmware_devserial import arduinojson_dir

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
SKETCH = (FW / "JazAI_Companion.ino").read_text(encoding="utf-8")
NETSETUP = (FW / "netsetup.h").read_text(encoding="utf-8")
SERIAL = (FW / "devserial.h").read_text(encoding="utf-8")
FACES = (FW / "faces.h").read_text(encoding="utf-8")


def function(text, name):
    """The whole function `name`: up to its closing brace, which is on a line of its own unless it all fits on one line."""
    found = re.search(r"^[\w \*]+\b%s\([^;\n]*\{(?:.*\}(?:[ \t]*//.*)?$|.*\n(?:.*\n)*?\})" % name, text, re.M)
    assert found, name
    return found.group(0)


def body(name, text=SKETCH):
    return function(text, name)


@unittest.skipUnless(shutil.which("g++"), "needs g++")
class Link(unittest.TestCase):
    def test_the_connection_code_on_a_computer(self):
        include = arduinojson_dir()
        if not include:
            self.skipTest("ArduinoJson.h not found (set ARDUINOJSON_DIR to its src folder)")
        code = [function(FACES, "active")]
        code += [function(SKETCH, n) for n in ("readExact", "wsDrop", "netCanSend", "wsSend", "wsText")]
        code += re.findall(r"^static (?:uint8_t rxBuf|int speakRate).*$", SKETCH, re.M)
        code += [function(SKETCH, n) for n in ("wsPoll", "netTick", "expire")]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "link_code.h").write_text("\n".join(code), encoding="utf-8")
            exe = str(Path(d) / "link_test")
            build = subprocess.run(["g++", "-std=gnu++17", "-w", "-I", d, "-I", include, "-I", str(FW), "-o", exe,
                                    str(ROOT / "tests" / "firmware" / "link_test.cpp")], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.stdout.strip(), "OK", run.stdout)


class Wiring(unittest.TestCase):
    def test_a_secure_connection_cannot_hold_the_board_for_minutes(self):
        connect = body("wsConnectTo")
        self.assertIn("tlsNet.setHandshakeTimeout(", connect)             # the library waits two minutes by itself
        self.assertIn("tlsNet.connect(p.host, p.port, ", connect)         # and half a minute for the connection
        self.assertNotIn("tlsNet.setTimeout(", connect)                   # which this does not change
        self.assertIn("head.length() <", connect)

    def test_the_speaker_has_its_own_task(self):
        writers = [n for n in re.findall(r"^(?:static )?\w+ (\w+)\([^;\n]*\{", SKETCH, re.M) if "i2s.write(" in body(n)]
        self.assertEqual(writers, ["soundTask"])
        self.assertIn("soundStop();", body("startListening"))
        self.assertIn("soundWaiting()", body("ampTick"))                  # the amplifier stays on until the last word is out

    def test_passed_times_are_forgotten_every_round(self):
        loop = body("loop")
        for name in ("errorUntil", "reminderUntil", "happyUntil"):
            self.assertIn("expire(%s, " % name, loop)
        self.assertNotRegex(SKETCH, r"Until > now")
        self.assertNotRegex(SERIAL, r"millis\(\) < until")

    def test_no_picture_memory_does_not_mean_a_restart_loop(self):
        self.assertRegex(body("setup"), r"if \(!canvas->begin\(\)\) for \(;;\)")     # a second begin() aborts in the display library

    def test_the_reset_button_is_read_after_the_start(self):
        setup = body("setup")
        self.assertRegex(setup, r"!reset && millis\(\) - t0 < \d{4}")     # held from the start, BOOT means the flashing mode
        self.assertIn("as soon as **JazAI** appears", (FW / "README.md").read_text(encoding="utf-8"))

    def test_the_cable_cannot_hold_the_board(self):
        send = body("devSend", SERIAL)
        self.assertEqual(send.count("Serial.write("), 1)
        self.assertNotIn("Serial.print", send)
        self.assertNotIn("serializeJson(doc, Serial)", send)
        self.assertIn("Serial.setTxTimeoutMs(", body("setup"))

    def test_opening_the_settings_ends_listening_properly(self):
        self.assertIn("face = FACE_IDLE", body("openSettings", NETSETUP))

    def test_the_setup_page_does_not_stay_open_for_ever(self):
        loop = body("loop")
        self.assertIn("portalTick(millis())", loop)
        self.assertIn("ampTick(millis())", loop[:loop.index("return;")])
        self.assertIn("softAPgetStationNum()", body("portalTick", NETSETUP))
        self.assertIn("usedCount(nets, MAX_NETS)", body("portalTick", NETSETUP))   # a board with nothing saved keeps it open

    def test_held_steppers_do_not_wear_the_flash(self):
        repeats = body("repeats", NETSETUP)
        for name in ("ACT_LAYOUT_PREV", "ACT_IDLE_PREV", "ACT_SAVER_PREV"):
            self.assertNotIn(name, repeats)


if __name__ == "__main__":
    unittest.main()
