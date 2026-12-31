"""JazAI companion simulator: a round animated face that behaves like the ESP32 board.

Run it with JazAI open and the companion link switched on (Settings > Internet Access > Companion):

    py -m app.ui.companion_sim        (uses the saved pairing)

The first time it shows a 6-digit code on its face, like the real board does. Type that code
into JazAI, Settings > Internet Access > Companion > Pair. It talks to JazAI exactly as a real board would
(see docs/companion.md), using this computer's microphone and speakers through Qt.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import secrets
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

DEFAULT_URL = "ws://127.0.0.1:3920/ws"
MIC_RATE = 16000


def state_file() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        home = Path.home()
        if sys.platform.startswith("win"):
            base = str(home / "AppData" / "Local")
        elif sys.platform == "darwin":
            base = str(home / "Library" / "Application Support")
        else:
            xdg = os.environ.get("XDG_DATA_HOME", "")
            base = xdg if xdg and os.path.isabs(xdg) else str(home / ".local" / "share")
    return Path(base) / "JazAI" / "config" / "companion-sim.json"


def load_saved() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding="utf-8-sig"))
        return {"url": str(data.get("url") or DEFAULT_URL), "token": str(data.get("token") or "")}
    except (OSError, ValueError, AttributeError):
        return {"url": DEFAULT_URL, "token": ""}


def save_token(url: str, token: str) -> None:
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"url": url, "token": token}), encoding="utf-8")


# ---------------------------------------------------------------- connection
class CompanionLink(QObject):
    welcome = Signal(str)
    pairing = Signal()
    state = Signal(str)
    transcript = Signal(str)
    reply = Signal(str)
    error = Signal(str)
    speak_start = Signal(int)
    speak_audio = Signal(bytes)
    speak_end = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loop = None
        self._thread = None
        self._ws = None
        self.token = ""

    def connect_to(self, url, token="", code="", device="JazAI simulator"):
        self.close()
        self._thread = threading.Thread(target=self._run, args=(url, token, code, device), daemon=True)
        self._thread.start()

    def _run(self, url, token, code, device):
        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            loop.run_until_complete(self._session(url, token, code, device))
        except Exception as error:
            self.error.emit("Could not connect: %s" % error)
        finally:
            self.closed.emit()
            loop.close()

    async def _session(self, url, token, code, device):
        import aiohttp
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(url, max_msg_size=0, heartbeat=20) as ws:
                self._ws = ws
                hello = {"type": "hello", "device": device}
                hello.update({"token": token} if token else {"code": code})
                await ws.send_str(json.dumps(hello))
                async for message in ws:
                    if message.type == aiohttp.WSMsgType.BINARY:
                        self.speak_audio.emit(bytes(message.data))
                    elif message.type == aiohttp.WSMsgType.TEXT:
                        self._on_text(json.loads(message.data))
                    else:
                        break
        self._ws = None

    def _on_text(self, data):
        kind = data.get("type")
        if kind == "welcome":
            self.token = data.get("token") or self.token
            self.welcome.emit(str(data.get("name") or "JazAI"))
        elif kind == "pairing":
            self.pairing.emit()
        elif kind == "state":
            self.state.emit(str(data.get("value")))
        elif kind == "transcript":
            self.transcript.emit(str(data.get("text")))
        elif kind == "reply":
            self.reply.emit(str(data.get("text")))
        elif kind == "speak_start":
            self.speak_start.emit(int(data.get("rate") or 24000))
        elif kind == "speak_end":
            self.speak_end.emit()
        elif kind == "error":
            self.error.emit(str(data.get("message")))

    def _post(self, coro_factory):
        loop, ws = self._loop, self._ws
        if loop is None or ws is None or ws.closed:
            return
        asyncio.run_coroutine_threadsafe(coro_factory(ws), loop)

    def send(self, payload: dict):
        self._post(lambda ws: ws.send_str(json.dumps(payload)))

    def send_audio(self, data: bytes):
        self._post(lambda ws: ws.send_bytes(data))

    def wait(self, seconds):
        """A thread that still sends signals while Python shuts down can crash it."""
        if self._thread is not None:
            self._thread.join(seconds)

    def close(self):
        loop, ws = self._loop, self._ws
        if loop is not None and ws is not None:
            try:
                asyncio.run_coroutine_threadsafe(ws.close(), loop)
            except RuntimeError:
                pass


# ---------------------------------------------------------------- face
class FaceWidget(QWidget):
    """Round face. States: offline, idle, listening, thinking, speaking."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 320)
        self.state = "offline"
        self.level = 0.0                  # how loud the speech is right now, 0..1
        self.caption = ""
        self.pair_code = ""
        self._t0 = time.time()
        self._blink_at = self._t0 + 3.0
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def set_state(self, value):
        self.state = value
        self.timer.setInterval(100 if value in ("idle", "offline") else 40)    # calm face, calm CPU
        self.update()

    def set_level(self, level):
        self.level = max(self.level, min(1.0, level))

    def _tick(self):
        self.level *= 0.82
        if self.isVisible():
            self.update()

    def blinking(self, now):
        if now >= self._blink_at:
            if now - self._blink_at > 0.14:
                self._blink_at = now + 2.5 + (now * 7919) % 3.0
            return True
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        now = time.time()
        side = min(self.width(), self.height()) - 16
        c = QPointF(self.width() / 2, self.height() / 2)
        p.fillRect(self.rect(), QColor("#05070b"))
        face = QRectF(c.x() - side / 2, c.y() - side / 2, side, side)
        accent = {"listening": "#ff9f43", "thinking": "#c792ea", "speaking": "#6fdc8c", "offline": "#4a5163", "pairing": "#ffd166"}.get(self.state, "#42a5f5")
        p.setBrush(QColor("#0d1117"))
        ring = 3.0 + (3.0 * (0.5 + 0.5 * math.sin(now * 5)) if self.state == "listening" else 0.0)
        p.setPen(QPen(QColor(accent), ring))
        p.drawEllipse(face)
        r = side / 2
        eye_y = c.y() - r * 0.14
        eye_dx = r * 0.32
        eye_w, eye_h = r * 0.16, r * 0.22
        if self.state == "pairing":
            p.setPen(QColor(accent))
            f = QFont(self.font()); f.setBold(True); f.setPointSizeF(max(14.0, r * 0.2))
            p.setFont(f)
            code = self.pair_code
            p.drawText(QRectF(face.left(), c.y() - r * 0.2, face.width(), r * 0.4), Qt.AlignCenter, code[:3] + " " + code[3:])
            f2 = QFont(self.font()); f2.setPointSizeF(max(8.0, r * 0.06))
            p.setFont(f2)
            p.setPen(QColor("#9aa4b8"))
            p.drawText(QRectF(face.left() + r * 0.25, c.y() + r * 0.25, face.width() - r * 0.5, r * 0.5), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                       "Type this code into JazAI, Settings > Internet Access > Companion")
            return
        closed = self.state == "offline" or self.blinking(now)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent))
        for sign in (-1, 1):
            x = c.x() + sign * eye_dx
            if self.state == "thinking":
                p.drawEllipse(QPointF(x + math.sin(now * 3) * r * 0.04, eye_y - r * 0.03), eye_w * 0.8, eye_h * 0.8)
            elif closed:
                p.drawRoundedRect(QRectF(x - eye_w, eye_y - 2, eye_w * 2, 4), 2, 2)
            else:
                p.drawEllipse(QPointF(x, eye_y), eye_w, eye_h)
        mouth_y = c.y() + r * 0.38
        if self.state == "speaking":
            open_h = r * (0.04 + 0.22 * min(1.0, self.level * 1.8 + 0.12 * (0.5 + 0.5 * math.sin(now * 14))))
            p.drawRoundedRect(QRectF(c.x() - r * 0.22, mouth_y - open_h / 2, r * 0.44, open_h), open_h / 2, open_h / 2)
        elif self.state == "thinking":
            for i in range(3):
                glow = 0.35 + 0.65 * max(0.0, math.sin(now * 5 - i * 1.0))
                col = QColor(accent); col.setAlphaF(glow)
                p.setBrush(col)
                p.drawEllipse(QPointF(c.x() + (i - 1) * r * 0.16, mouth_y), r * 0.04, r * 0.04)
        else:
            pen = QPen(QColor(accent), max(3.0, r * 0.03), Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            curve = r * (0.04 if self.state in ("idle", "listening") else 0.0)
            p.drawArc(QRectF(c.x() - r * 0.2, mouth_y - r * 0.12 - curve, r * 0.4, r * 0.24 + curve), 200 * 16, 140 * 16)
        if self.state == "idle":
            p.setPen(QColor("#6b7488"))
            f = QFont(self.font()); f.setPointSizeF(max(8.0, r * 0.07))
            p.setFont(f)
            p.drawText(QRectF(face.left(), c.y() + r * 0.62, face.width(), r * 0.2), Qt.AlignCenter, time.strftime("%H:%M"))
        if self.caption:
            p.setPen(QColor("#9aa4b8"))
            f = QFont(self.font()); f.setPointSizeF(max(8.0, r * 0.055))
            p.setFont(f)
            p.drawText(QRectF(face.left() + r * 0.2, face.top() + r * 0.12, face.width() - r * 0.4, r * 0.2), Qt.AlignCenter | Qt.TextWordWrap, self.caption)


# ---------------------------------------------------------------- audio (Qt Multimedia, loaded only when used)
class Mic:
    def __init__(self, on_data):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        fmt = QAudioFormat()
        fmt.setSampleRate(MIC_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            raise RuntimeError("No microphone found.")
        self.source = QAudioSource(device, fmt)
        self.on_data = on_data
        self.io = None

    def start(self):
        self.io = self.source.start()
        if self.io is None:
            raise RuntimeError("Windows did not let JazAI use the microphone.")
        self.io.readyRead.connect(self._read)

    def _read(self):
        if self.io is None:                 # stopped while this was on its way
            return
        data = bytes(self.io.readAll())
        if data:
            self.on_data(data)

    def stop(self):
        self.source.stop()
        self.io = None


class Speaker:
    """JazAI sends a sentence faster than it plays, so what the sound card has no room for yet waits here."""

    def __init__(self):
        self.sink = None
        self.io = None
        self.waiting = bytearray()
        self.timer = QTimer()
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._pump)

    def start(self, rate):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        self.stop()
        fmt = QAudioFormat()
        fmt.setSampleRate(rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            raise RuntimeError("No speaker found.")
        self.sink = QAudioSink(device, fmt)
        self.sink.setBufferSize(rate * 2 * 4)
        self.io = self.sink.start()

    def write(self, data):
        if self.io is not None:
            self.waiting += data
            self._pump()

    def _pump(self):
        if self.io is not None and self.waiting:
            room = min(len(self.waiting), self.sink.bytesFree()) & ~1       # whole samples only
            if room > 0:
                taken = self.io.write(bytes(self.waiting[:room]))
                if taken > 0:
                    del self.waiting[:taken]
        if self.io is not None and self.waiting:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def stop(self):
        self.waiting.clear()
        self.timer.stop()
        if self.sink is not None:
            self.sink.stop()
        self.sink = self.io = None


def rms(data: bytes) -> float:
    count = len(data) // 2
    if count == 0:
        return 0.0
    import array
    samples = array.array("h")
    samples.frombytes(data[: count * 2])
    step = max(1, count // 200)
    total = sum(samples[i] * samples[i] for i in range(0, count, step))
    return math.sqrt(total / len(range(0, count, step))) / 32768.0


# ---------------------------------------------------------------- window
class SimulatorWindow(QWidget):
    def __init__(self, url=DEFAULT_URL, token="", code=""):
        super().__init__()
        self.setWindowTitle("JazAI companion (simulator)")
        self.resize(460, 600)
        self.setStyleSheet("QWidget { background: #05070b; color: #d6dbe8; } QLineEdit, QPushButton { background: #151a24; "
                           "border: 1px solid #2c3442; border-radius: 6px; padding: 8px; } QPushButton:pressed { background: #223048; }")
        self.url, self.token = url, token
        self.code = code or ("" if token else "%06d" % secrets.randbelow(1000000))
        self.face = FaceWidget()
        self.status = QLabel("Connecting...")
        self.status.setAlignment(Qt.AlignCenter)
        self.talk = QPushButton("Hold to talk")
        self.talk.pressed.connect(self.begin_talk)
        self.talk.released.connect(self.end_talk)
        self.line = QLineEdit()
        self.line.setPlaceholderText("Or type here and press Enter")
        self.line.returnPressed.connect(self.say)
        layout = QVBoxLayout(self)
        layout.addWidget(self.face, 1)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        row.addWidget(self.line, 1)
        row.addWidget(self.talk)
        layout.addLayout(row)
        self.mic = None
        self.speaker = Speaker()
        self.audio_note = ""
        self.link = CompanionLink(self)
        self.link.welcome.connect(self.on_welcome)
        self.link.pairing.connect(self.on_pairing)
        self.link.state.connect(self.on_state)
        self.link.transcript.connect(lambda t: self.set_caption('"%s"' % t if t else "I did not catch that."))
        self.link.reply.connect(lambda t: self.set_caption(t))
        self.link.error.connect(self.on_error)
        self.link.speak_start.connect(self.on_speak_start)
        self.link.speak_audio.connect(self.on_speak_audio)
        self.link.closed.connect(self.on_closed)
        self.link.connect_to(url, token, self.code)

    def set_caption(self, text):
        self.face.caption = text[:140]

    def on_pairing(self):
        self.face.pair_code = self.code
        self.face.set_state("pairing")
        self.status.setText("Waiting for you to type the code into JazAI")

    def on_welcome(self, name):
        if self.link.token and self.link.token != self.token:
            self.token = self.link.token
            try:
                save_token(self.url, self.token)
            except OSError:
                pass
        self.setWindowTitle("%s companion (simulator)" % name)
        self.status.setText("Connected to %s" % name)

    def on_state(self, value):
        self.face.set_state(value)
        if value == "idle":
            self.status.setText("Ready")

    def on_error(self, message):
        self.status.setText(message)
        if message.startswith("Not paired") and self.token:       # JazAI forgot this device: pair again
            self.token = ""
            self.code = "%06d" % secrets.randbelow(1000000)
            try:
                save_token(self.url, "")
            except OSError:
                pass
            QTimer.singleShot(500, lambda: self.link.connect_to(self.url, "", self.code))

    def on_closed(self):
        self.face.set_state("offline")
        self.status.setText("Disconnected. Check that JazAI is open and the companion link is on.")

    def on_speak_start(self, rate):
        try:
            self.speaker.start(rate)
        except Exception as error:
            self.audio_note = str(error)
            self.status.setText("Cannot play sound: %s" % error)

    def on_speak_audio(self, data):
        self.face.set_level(rms(data) * 4)
        self.speaker.write(data)

    def begin_talk(self):
        self.speaker.stop()
        try:
            if self.mic is None:
                self.mic = Mic(self.link.send_audio)
        except Exception as error:
            self.status.setText("No microphone: %s (type instead)" % error)
            return
        self.link.send({"type": "listen_start"})
        try:
            self.mic.start()
        except Exception as error:
            self.link.send({"type": "stop"})
            self.status.setText("No microphone: %s (type instead)" % error)

    def end_talk(self):
        if self.mic is not None and self.mic.io is not None:
            self.mic.stop()
            self.link.send({"type": "listen_end"})

    def say(self):
        text = self.line.text().strip()
        if text:
            self.line.clear()
            self.speaker.stop()
            self.link.send({"type": "say", "text": text})

    def closeEvent(self, event):
        self.link.close()
        self.link.wait(2)
        self.speaker.stop()
        super().closeEvent(event)


def main(argv=None):
    parser = argparse.ArgumentParser(description="JazAI companion simulator")
    parser.add_argument("--url", default=None, help="WebSocket address (default ws://127.0.0.1:3920/ws)")
    parser.add_argument("--code", default="", help="use this 6-digit pairing code instead of a random one")
    args = parser.parse_args(argv)
    saved = load_saved()
    url = args.url or saved["url"]
    token = "" if args.code else saved["token"]
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = SimulatorWindow(url, token, args.code)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
