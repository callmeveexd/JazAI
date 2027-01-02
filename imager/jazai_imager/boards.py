"""Companion boards (ESP32-S3): puts JazAI's firmware on one over USB, then sends it the choices for that board.

Writing the chip is done by Espressif's esptool, a separate program under its own licence (GPL); it is started, never
imported. The choices go over the board's USB console (docs/companion.md)."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from jazai_imager import places

ESPRESSIF = 0x303A
# key: (name, what it shows, home screen, idle screen, battery saver)
PURPOSES = {
    "face": ("Face companion", "JazAI's face, to talk to.", "face", "dream", "auto"),
    "clock": ("Desk clock", "The time first, and JazAI when you press the button.", "clock", "clock", "auto"),
    "status": ("Status display", "Wi-Fi, JazAI and battery at a glance. Stays on.", "status", "orbit", "off"),
    "words": ("Captions", "What you said and the answer, in large letters.", "words", "dream", "auto"),
    "travel": ("Battery first", "The face, with a dark screen when idle and the battery saver always on.", "face", "off", "always"),
}
SCREENS = ("face", "clock", "status", "words")
IDLES = ("dream", "orbit", "clock", "off")
SAVERS = ("auto", "always", "off")


@dataclass
class Board:
    screen: str = "face"
    idle: str = "dream"
    saver: str = "auto"
    wifi_name: str = ""
    wifi_password: str = ""
    host: str = "auto"
    port: int = 3920


def ports(listing=None) -> list:
    """[(port, text)] with Espressif boards first."""
    if listing is None:
        from serial.tools import list_ports
        listing = list_ports.comports()
    rows = sorted(listing, key=lambda p: (p.vid != ESPRESSIF, p.device))
    return [(p.device, "%s%s" % (p.device, " (ESP32 board)" if p.vid == ESPRESSIF else " (%s)" % p.description)) for p in rows]


def problems(board: Board) -> list:
    out = []
    if not 1 <= len(board.wifi_name.encode()) <= 32:
        out.append("Type the name of your Wi-Fi.")
    if board.wifi_password and not 8 <= len(board.wifi_password.encode()) <= 63:
        out.append("A Wi-Fi password has 8 to 63 characters.")
    if board.host != "auto" and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,62}", board.host):
        out.append("Give only the address of the PC or Raz, for example 192.168.1.20, or leave it to find JazAI by itself.")
    return out


def check_firmware(path) -> str:
    """"" when it looks right, else what is wrong."""
    path = Path(path)
    try:
        with open(path, "rb") as file:
            data = file.read(32 * 1024 * 1024)
    except OSError as error:
        return "The firmware file cannot be read: %s" % error
    if len(data) < 200000 or data[0] != 0xE9:
        return "That is not a complete firmware file. Use JazAI_Companion.merged.bin from a JazAI release."
    note = path.with_name(path.name + ".sha256")
    if note.is_file() and hashlib.sha256(data).hexdigest() not in note.read_text(errors="replace").lower():
        return "The firmware file does not match its .sha256 file. Download it again."
    return ""


def esptool() -> list:
    packed = places.ROOT / "esptool.exe"
    return [str(packed)] if packed.is_file() else [sys.executable, "-m", "esptool"]


def flash(port, firmware, progress=lambda what, done, total: None, popen=subprocess.Popen):
    wrong = check_firmware(firmware)
    if wrong:
        raise ValueError(wrong)
    if not re.fullmatch(r"COM\d{1,3}|/dev/[\w./-]+", port):
        raise ValueError("Choose the board's port.")
    command = esptool() + ["--chip", "esp32s3", "--port", port, "--baud", "460800", "--before", "default-reset", "--after", "hard-reset",
                           "write-flash", "0x0", str(firmware)]
    process = popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    said = []
    for line in process.stdout:
        said = (said + [line.strip()])[-12:]
        found = re.search(r"(\d{1,3}(?:\.\d+)?)\s?%", line)
        if found:
            progress("Writing the board", int(float(found.group(1))), 100)
    if process.wait():
        raise OSError("The board was not written. Hold BOOT, tap the power button, release BOOT, then try again.\n\n" + "\n".join(said))


def messages(board: Board) -> list:
    """The console commands for these choices. The restart at the end makes the board use them."""
    wrong = problems(board)
    if wrong:
        raise ValueError(wrong[0])
    return [{"cmd": "net_set", "slot": 0, "kind": "home", "ssid": board.wifi_name, "pass": board.wifi_password, "host": board.host, "port": board.port},
            {"cmd": "mode", "value": "auto"},
            {"cmd": "layout", "to": board.screen}, {"cmd": "idle", "to": board.idle}, {"cmd": "power", "saver": board.saver},
            {"cmd": "reboot"}]


def _open_port(port):
    import serial
    return serial.Serial(port, 115200, timeout=0.3, write_timeout=5)


def ask(line, command, number, wait=5.0, clock=time.monotonic):
    line.write((json.dumps(dict(command, id=number)) + "\n").encode())
    end = clock() + wait
    while clock() < end:
        text = line.readline().decode("utf-8", "replace").strip()
        if not text.startswith("@"):
            continue                                        # the board's ordinary log
        try:
            answer = json.loads(text[1:])
        except ValueError:
            continue
        if answer.get("id") == number:
            return answer
    return None


def send(port, board, progress=lambda what, done, total: None, open_port=_open_port, wait=40.0, clock=time.monotonic, sleep=time.sleep):
    """Waits for the board to start, then sends the choices. Returns what the board says it is."""
    todo, end = messages(board), clock() + wait
    while True:
        line = None
        try:
            line = open_port(port)
            hello = ask(line, {"cmd": "hello"}, 1, 3.0, clock)
            if hello and hello.get("ok"):
                break
        except OSError:                                     # its port is away for a moment while it starts
            pass
        if line is not None:
            line.close()
        if clock() > end:
            raise OSError("The board does not answer. Is JazAI's firmware on it? Press its power button and try again.")
        progress("Waiting for the board to start", 0, 0)
        sleep(1)
    try:
        for number, command in enumerate(todo, 2):
            progress("Sending your choices", number - 1, len(todo))
            try:
                answer = ask(line, command, number, 5.0, clock)
            except OSError:
                answer = None
            if command["cmd"] == "reboot":
                break                                       # it may be gone before it answers
            if not answer or not answer.get("ok"):
                raise OSError("The board did not accept \"%s\": %s" % (command["cmd"], (answer or {}).get("error") or "no answer"))
    finally:
        line.close()
    return str(hello.get("board") or "board")
