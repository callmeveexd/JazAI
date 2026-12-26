"""Checks that need no board: the new faces exist, the sketch uses them, and the messages that drive them are ones
the PC side really sends."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
SKETCH = (FW / "JazAI_Companion.ino").read_text(encoding="utf-8")
FACES = (FW / "faces.h").read_text(encoding="utf-8")
RIG = (FW / "rig.h").read_text(encoding="utf-8")
IDLE = (FW / "idle.h").read_text(encoding="utf-8")
CONFIG = (FW / "config.h").read_text(encoding="utf-8")
COMPANION = (ROOT / "src" / "app" / "core" / "companion.py").read_text(encoding="utf-8")
DOC = (ROOT / "docs" / "companion.md").read_text(encoding="utf-8")


def braces_balance(text):
    code = re.sub(r'"(\\.|[^"\\])*"', '""', re.sub(r"//[^\n]*", "", text))
    return code.count("{") == code.count("}") and code.count("(") == code.count(")")


class Files(unittest.TestCase):
    def test_header_is_there_and_balanced(self):
        for text in (FACES, RIG, IDLE):
            self.assertTrue(braces_balance(text))
        self.assertTrue(braces_balance(SKETCH))

    def test_every_face_is_defined_and_used(self):
        for name in ("faceOffline", "faceReminder"):
            self.assertRegex(FACES, r"static void %s\(" % name)
            self.assertRegex(SKETCH, r"\b%s\(" % name)
        for look in ("LISTENING", "THINKING", "SPEAKING", "HAPPY", "WAKE"):
            self.assertIn("case LOOK_%s:" % look, RIG)
            self.assertIn("look = LOOK_%s;" % look, SKETCH)
        self.assertIn("case LOOK_SLEEPY:", RIG)
        self.assertIn("showFaceNow(LOOK_SLEEPY", IDLE)

    def test_sketch_does_not_define_what_the_header_defines(self):
        for name in ("center", "frown", "ring"):
            self.assertNotRegex(SKETCH, r"static void %s\(" % name)
            self.assertRegex(FACES, r"static void %s\(" % name)

    def test_include_comes_after_the_colours_it_needs(self):
        include = SKETCH.index('#include "faces.h"')
        for colour in ("C_BLACK", "C_WHITE", "C_DIM", "C_IDLE", "C_LISTEN", "C_THINK", "C_SPEAK", "C_ERROR", "C_WARM",
                       "C_AMBER", "C_CHEEK"):
            self.assertLess(SKETCH.index("#define %s " % colour), include, colour)
        self.assertLess(SKETCH.index("PenT<Arduino_Canvas> *gfx"), include)
        self.assertLess(SKETCH.index("const int CX"), include)

    def test_colours_the_header_uses_are_all_defined(self):
        defined = set(re.findall(r"#define (C_[A-Z]+) ", SKETCH))
        for colour in set(re.findall(r"\b(C_[A-Z]+)\b", FACES + RIG + IDLE)):
            self.assertIn(colour, defined, colour)


class Behaviour(unittest.TestCase):
    def test_pong_does_not_wake_the_screen(self):
        # the PC answers every ping; waking on that kept the screen from ever dimming or sleeping
        handler = SKETCH[SKETCH.index("void onText("):]
        self.assertLess(handler.index('"pong"'), handler.index("wakeScreen();"))

    def test_messages_are_handled_and_sent(self):
        for kind in ("alert", "happy"):
            self.assertIn('"%s"' % kind, SKETCH)
            self.assertIn('"%s"' % kind, COMPANION)
            self.assertIn('"type":"%s"' % kind, DOC.replace(" ", ""))

    def test_reminder_text_is_cleaned_before_drawing(self):
        self.assertRegex(SKETCH, r"asciiCopy\(alertText, sizeof\(alertText\)")

    def test_button_first_dismisses_the_reminder(self):
        press = SKETCH[SKETCH.index("if (!b) {"):]
        self.assertLess(press.index("reminderUntil = 0"), press.index("startListening()"))

    def test_the_idle_screen_and_offline_are_chosen_by_the_sketch(self):
        self.assertIn("drawIdleScreen(idleKind", SKETCH)
        self.assertIn("if (dimmed && !mayRest(now)) wakeScreen();", SKETCH)     # anything that happens ends it
        self.assertRegex(SKETCH, r"!paired && everPaired")
        self.assertIn("everPaired = true", SKETCH)

    def test_does_not_sleep_during_a_reminder_or_smile(self):
        self.assertRegex(SKETCH, r"!active\(reminderUntil, now\) && !active\(happyUntil, now\)")

    def test_time_settings_exist(self):
        for name in ("REMINDER_SHOW_MS", "HAPPY_SHOW_MS"):
            self.assertRegex(CONFIG, r"#define\s+%s\s+\d+" % name)
            self.assertIn(name, SKETCH)


class Drawing(unittest.TestCase):
    def test_no_big_pictures_and_no_slow_loops(self):
        self.assertNotIn("PROGMEM", FACES + RIG + IDLE)                       # the bell is calculated, not stored
        for call in re.findall(r"for \(int \w+ = 0; \w+ < (\d+);", FACES):
            self.assertLessEqual(int(call), 400)

    def test_arcs_use_arc_length_not_degrees_for_their_step(self):
        self.assertIn("0.0174533f", FACES)                       # degrees to radians before counting dots


if __name__ == "__main__":
    unittest.main()
