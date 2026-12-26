"""The watch, the home screens and the memory card: drawn and run on a computer for both boards, plus wiring checks."""
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
SKETCH = (FW / "JazAI_Companion.ino").read_text(encoding="utf-8")
PINS = (FW / "pin_config.h").read_text(encoding="utf-8")
SD = (FW / "sdcard.h").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "build-firmware.yml").read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("g++"), "needs g++")
class Drawn(unittest.TestCase):
    def board(self, number):
        with tempfile.TemporaryDirectory() as d:
            exe = str(Path(d) / "layouts_test")
            build = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-DJAZAI_BOARD=%d" % number, "-I", str(FW), "-o", exe,
                                    str(ROOT / "tests" / "firmware" / "layouts_test.cpp")], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertEqual(build.stderr.strip(), "", "compiler warnings: " + build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.stdout.strip(), "OK", run.stdout[:2000])

    def test_the_round_board(self):
        self.board(175)

    def test_the_watch(self):
        self.board(206)

    def test_an_unknown_board_does_not_build(self):
        r = subprocess.run(["g++", "-fsyntax-only", "-x", "c++", "-DJAZAI_BOARD=1", str(FW / "pin_config.h")], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)


class Wiring(unittest.TestCase):
    def watch(self):
        block = PINS.split("#elif JAZAI_BOARD == 206", 1)[1].split("#else", 1)[0]
        return dict(re.findall(r"#define (\w+) +(\d+)", block))

    def test_watch_pins_match_waveshares_own_files(self):
        want = {"LCD_SDIO0": 4, "LCD_SDIO1": 5, "LCD_SDIO2": 6, "LCD_SDIO3": 7, "LCD_SCLK": 11, "LCD_CS": 12, "LCD_RESET": 8, "LCD_WIDTH": 410,
                "LCD_HEIGHT": 502, "LCD_COL_OFFSET": 22, "IIC_SDA": 15, "IIC_SCL": 14, "TP_INT": 38, "TP_RST": 9, "I2S_MCK_IO": 16, "I2S_BCK_IO": 41,
                "I2S_WS_IO": 45, "I2S_DI_IO": 42, "I2S_DO_IO": 40, "PA_PIN": 46, "SD_CLK_IO": 2, "SD_CMD_IO": 1, "SD_D0_IO": 3, "SD_CS_IO": 17}
        got = self.watch()
        for name, pin in want.items():
            self.assertEqual(int(got[name]), pin, name)

    def test_no_watch_pin_is_used_twice(self):
        pins = [int(v) for k, v in self.watch().items() if k not in ("LCD_WIDTH", "LCD_HEIGHT", "LCD_COL_OFFSET", "SCREEN_ROUND", "TOUCH_CST9217", "HAS_SD")]
        self.assertEqual(len(pins), len(set(pins)))

    def test_the_card_is_never_formatted_and_the_code_never_logged(self):
        self.assertIn("false /* never format */", SD)
        self.assertNotIn("format(", SD)
        self.assertIn('!strcmp(ev, "pair")', SD)

    def test_what_you_say_is_not_written_to_the_card(self):
        for name in ("heardText", "replyText", "caption", "token", "pass"):
            self.assertNotRegex(SD, r"sdLog\([^)]*%s" % name)
        self.assertEqual(sum((FW / f.name).read_text(encoding="utf-8").count("sdLog(") for f in FW.glob("*.*")), 3)   # the two versions and one caller

    def test_the_workflow_builds_both_boards(self):
        self.assertIn("175", WORKFLOW)
        self.assertIn("206", WORKFLOW)
        self.assertIn("JAZAI_BOARD", WORKFLOW)
        self.assertIn("SensorLib", WORKFLOW)

    def test_an_idle_screen_rests_even_when_the_pc_is_away(self):
        self.assertIn("(paired || !pairingShown)", SKETCH)          # also when it was never reached since power-up
        self.assertIn("quietFor(now) > plan.darkAfter", SKETCH)

    def test_brightness_and_saver_are_saved_and_reachable(self):
        net = (FW / "netsetup.h").read_text(encoding="utf-8")
        for key, default in (("bright", "BRIGHTNESS_DEFAULT"), ("saver", "SAVER_DEFAULT")):
            self.assertIn('prefs.putInt("%s"' % key, SKETCH)
            self.assertIn('prefs.getInt("%s", %s)' % (key, default), SKETCH)
        for action in ("ACT_BRIGHT_DOWN", "ACT_BRIGHT_UP", "ACT_SAVER_PREV", "ACT_SAVER_NEXT"):
            self.assertIn("case %s:" % action, net)
        self.assertNotRegex(SKETCH, r"setBrightness\((BRIGHTNESS|\d\d)")              # always the level you chose

    def test_the_panel_and_the_amplifier_rest(self):
        dark = SKETCH[SKETCH.index("static void screenDark()"):]
        self.assertIn("panelSleep();", dark[:120])
        wake = SKETCH[SKETCH.index("static void wakeScreen()"):SKETCH.index("static void setStatus(")]
        self.assertIn("panelWake();", wake)
        self.assertIn("digitalWrite(PA_PIN, LOW);           // the amplifier", SKETCH)
        start = SKETCH[SKETCH.index('"speak_start"'):]
        self.assertIn("ampStart();", start[:140])

    def test_full_speed_before_the_microphone_starts(self):
        loop = SKETCH[SKETCH.index("void loop() {"):]
        self.assertLess(loop.index("buttonTick();"), loop.index("saverTick(millis());"))
        self.assertLess(loop.index("saverTick(millis());"), loop.index("micTick();"))

    def test_idle_screen_setting_is_saved_and_reachable(self):
        net = (FW / "netsetup.h").read_text(encoding="utf-8")
        self.assertIn('prefs.putInt("idle", i)', SKETCH)
        self.assertIn('prefs.getInt("idle", IDLE_SCREEN_DEFAULT)', SKETCH)
        for action in ("ACT_IDLE_PREV", "ACT_IDLE_NEXT", "ACT_IDLE_SHOW"):
            self.assertIn("case %s:" % action, net)

    def test_layout_command_does_not_use_reserved_words(self):
        dev = (FW / "devserial.h").read_text(encoding="utf-8")
        self.assertIn('in["to"]', dev)


class Clock(unittest.TestCase):
    def test_the_pc_sends_its_time(self):
        from app.core import companion
        f = companion.clock_fields()
        self.assertLess(abs(f["now"] - time.time()), 5)
        self.assertLessEqual(abs(f["utc_offset"]), 14 * 3600)
        local, shown = time.localtime(f["now"]), time.gmtime(f["now"] + f["utc_offset"])
        self.assertEqual(local[:5], shown[:5])
        self.assertIsInstance(f["now"], int)

    def test_both_messages_carry_it(self):
        text = (ROOT / "src" / "app" / "core" / "companion.py").read_text(encoding="utf-8-sig")
        self.assertEqual(text.count("**clock_fields()"), 2)
        self.assertIn('if (!strcmp(type, "pong")) { takeTime(doc); return; }', SKETCH)


if __name__ == "__main__":
    unittest.main()
