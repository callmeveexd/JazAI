"""Reads one board's pins out of firmware/JazAI_Companion/pin_config.h: the shared #defines plus its BoardDef line."""
import re
from pathlib import Path

PINS = (Path(__file__).resolve().parents[1] / "firmware" / "JazAI_Companion" / "pin_config.h").read_text(encoding="utf-8")
FIELDS = ["id", "name", "device", "LCD_WIDTH", "LCD_HEIGHT", "LCD_COL_OFFSET", "round", "LCD_SCLK", "LCD_RESET", "TP_INT", "TP_RST",
          "cst9217", "I2S_BCK_IO", "I2S_DI_IO", "I2S_DO_IO", "PWR_BUTTON_PIN", "has_sd", "SD_CLK_IO", "SD_CMD_IO", "SD_D0_IO", "SD_CS_IO"]


def board_pins(number):
    pins = {name: int(value) for name, value in re.findall(r"^#define (\w+) +(\d+)", PINS, re.M) if name != "JAZAI_BOARD"}
    line = re.search(r"BOARD_%d = \{(.*?)\};" % number, PINS, re.S).group(1)
    values = [v.strip() for v in re.sub(r'"[^"]*"', '""', line).split(",")]
    assert len(values) == len(FIELDS), "BoardDef and FIELDS differ"
    pins.update({n: int(v) for n, v in zip(FIELDS, values) if n.isupper() or n[:3] in ("LCD", "I2S") and v.isdigit()})
    return {n: v for n, v in pins.items() if v >= 0}
