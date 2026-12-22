"""Checks that need no board: the firmware folder is complete, the pins are Waveshare's 1.75C pins, and the
device speaks the messages the PC side understands."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware" / "JazAI_Companion"
COMPANION = (ROOT / "src" / "app" / "core" / "companion.py").read_text(encoding="utf-8")


def text(name):
    return (FW / name).read_text(encoding="utf-8")


class Folder(unittest.TestCase):
    def test_sketch_name_matches_folder(self):
        self.assertTrue((FW / "JazAI_Companion.ino").is_file())

    def test_files_present(self):
        for name in ("pin_config.h", "config.h", "README.md", "es7210.cpp", "es7210.h", "audio_hal.h",
                     "es8311.c", "es8311.h", "es8311_reg.h"):
            self.assertTrue((FW / name).is_file(), name)

    def test_workflow_builds_this_folder(self):
        flow = (ROOT / ".github" / "workflows" / "build-firmware.yml").read_text(encoding="utf-8")
        self.assertIn("firmware/JazAI_Companion", flow)
        self.assertIn("merged.bin", flow)

    def test_workflow_uses_valid_board_options_and_patched_gfx(self):
        flow = (ROOT / ".github" / "workflows" / "build-firmware.yml").read_text(encoding="utf-8")
        self.assertIn("PartitionScheme=app3M_fat9M_16MB", flow)   # default_16MB does not exist for ESP32-S3
        self.assertNotIn('lib install "GFX Library', flow)        # the registry copy does not build on core 3.3.x
        self.assertRegex(flow, r"git checkout --quiet [0-9a-f]{40}")


class Pins(unittest.TestCase):
    def define(self, name):
        match = re.search(r"#define\s+%s\s+(\d+)" % name, text("pin_config.h"))
        self.assertIsNotNone(match, name)
        return int(match.group(1))

    def test_pins_are_the_1_75c_pins(self):
        expected = {"LCD_SDIO0": 4, "LCD_SDIO1": 5, "LCD_SDIO2": 6, "LCD_SDIO3": 7, "LCD_SCLK": 38, "LCD_CS": 12,
                    "LCD_RESET": 1, "IIC_SDA": 15, "IIC_SCL": 14, "I2S_MCK_IO": 16, "I2S_BCK_IO": 9,
                    "I2S_WS_IO": 45, "I2S_DI_IO": 10, "I2S_DO_IO": 8, "PA_PIN": 46, "BUTTON_PIN": 0}
        for name, value in expected.items():
            self.assertEqual(self.define(name), value, name)

    def test_no_two_signals_share_a_pin(self):
        names = ("LCD_SDIO0", "LCD_SDIO1", "LCD_SDIO2", "LCD_SDIO3", "LCD_SCLK", "LCD_CS", "LCD_RESET", "IIC_SDA",
                 "IIC_SCL", "I2S_MCK_IO", "I2S_BCK_IO", "I2S_WS_IO", "I2S_DI_IO", "I2S_DO_IO", "PA_PIN")
        pins = [self.define(n) for n in names]
        self.assertEqual(len(pins), len(set(pins)))


class Protocol(unittest.TestCase):
    """Every message type the sketch sends or reacts to is one the PC side knows."""

    def test_sent_types_are_known_to_the_server(self):
        sketch = text("JazAI_Companion.ino")
        for kind in ("hello", "listen_start", "listen_end", "ping"):
            self.assertIn('\\"type\\":\\"%s\\"' % kind, sketch)
            self.assertTrue(('"%s"' % kind) in COMPANION, kind)

    def test_handled_types_are_sent_by_the_server(self):
        sketch = text("JazAI_Companion.ino")
        for kind in ("pairing", "welcome", "state", "transcript", "reply", "speak_start", "speak_end", "error"):
            self.assertIn('"%s"' % kind, sketch)
            self.assertIn('"%s"' % kind, COMPANION, kind)

    def test_port_and_path(self):
        self.assertIn("SERVER_PORT      3920", text("config.h"))
        self.assertIn("PORT = 3920", COMPANION)
        self.assertIn("GET /ws HTTP/1.1", text("JazAI_Companion.ino"))
        self.assertNotIn("Origin", text("JazAI_Companion.ino").split("GET /ws")[1].split("\\r\\n\\r\\n")[0])

    def test_microphone_frames_fit_the_send_buffer(self):
        sketch = text("JazAI_Companion.ino")
        self.assertIn("static uint8_t frame[2200]", sketch)
        self.assertIn("static int16_t mono[640]", sketch)   # 1280 bytes, under the 2000-byte limit


if __name__ == "__main__":
    unittest.main()
