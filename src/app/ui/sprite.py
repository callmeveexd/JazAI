"""The JazAI orb: an original animated character, drawn with Qt only.

It shows the same states as the status ring (ready, listening, thinking, speaking, offline).
SpriteWidget is the small version used in the Chat page header; SpriteWindow is a standalone,
frameless, always-on-top window you can drag anywhere on the desktop and leave running.
Settings (position, size, always on top) live in %LOCALAPPDATA%\\JazAI\\config\\sprite.json.
"""
import json
import math
import os
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QMenu, QPushButton, QTextEdit, QVBoxLayout, QWidget, QLabel
from app.core import platform_support as plat

STATES = ("ready", "listening", "thinking", "speaking", "offline")
COLORS = {"ready": "#42a5f5", "listening": "#ff9f43", "thinking": "#c792ea", "speaking": "#6fdc8c", "offline": "#5a6275"}
SIZES = {"Small": 110, "Medium": 160, "Large": 240}
DEFAULTS = {"x": None, "y": None, "size": 160, "on_top": True, "open": False, "header_view": "ring"}


# ---- settings
def settings_file():
    base = str(plat.local_base())
    return Path(base) / "JazAI" / "config" / "sprite.json"


def load_settings():
    data = dict(DEFAULTS)
    try:
        saved = json.loads(settings_file().read_text(encoding="utf-8-sig"))
        if isinstance(saved, dict):
            for key in DEFAULTS:
                if key in saved:
                    data[key] = saved[key]
    except (OSError, ValueError):
        pass
    if not isinstance(data["size"], int) or not 80 <= data["size"] <= 600:
        data["size"] = DEFAULTS["size"]
    if data["header_view"] not in ("ring", "orb"):
        data["header_view"] = "ring"
    for key in ("x", "y"):
        if not isinstance(data[key], int) or abs(data[key]) > 100000:
            data[key] = None
    data["on_top"] = bool(data["on_top"])
    data["open"] = bool(data["open"])
    return data


def save_settings(**changes):
    data = load_settings()
    data.update(changes)
    path = settings_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(temp, path)
    except OSError as error:
        print("Could not save sprite settings:", error)
    return data


# ---- drawing
def draw_orb(p, cx, cy, radius, state, t):
    """Draws your avatar, or the orb, with its face centred on (cx, cy)."""
    from app.ui import avatar           # it reads its settings from beside this module's
    if not avatar.draw(p, cx, cy, radius, state, t):
        draw_orb_only(p, cx, cy, radius, state, t)


def draw_orb_only(p, cx, cy, radius, state, t):
    """Draws the orb with its face centred on (cx, cy)."""
    if state not in STATES:
        state = "ready"
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    accent = QColor(COLORS[state])
    pulse = 0.5 + 0.5 * math.sin(t * (6.0 if state == "listening" else 2.0))
    beat = abs(math.sin(t * 9.0) * math.sin(t * 3.7))

    glow_alpha = {"ready": 30 + 25 * pulse, "listening": 60 + 90 * pulse, "thinking": 55,
                  "speaking": 50 + 70 * beat, "offline": 0}[state]
    if glow_alpha > 0:
        glow = QRadialGradient(QPointF(cx, cy), radius * 1.55)
        halo = QColor(accent)
        halo.setAlpha(int(glow_alpha))
        clear = QColor(accent)
        clear.setAlpha(0)
        glow.setColorAt(0.55, halo)
        glow.setColorAt(1.0, clear)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), radius * 1.55, radius * 1.55)

    body = QRadialGradient(QPointF(cx - radius * 0.3, cy - radius * 0.35), radius * 1.45)
    body.setColorAt(0.0, accent.lighter(150))
    body.setColorAt(1.0, accent.darker(175))
    p.setPen(QPen(accent.darker(120), max(1.0, radius * 0.03)))
    p.setBrush(body)
    p.drawEllipse(QPointF(cx, cy), radius, radius)

    ink = QColor("#10131c")
    # eyes
    phase = t % 4.2
    blink = max(0.0, 1.0 - abs(phase - 4.0) / 0.1) if 3.9 < phase < 4.1 else 0.0
    openness = 0.0 if state == "offline" else 1.0 - blink
    scale = 1.2 if state == "listening" else 1.0
    look_x = radius * 0.10 * math.sin(t * 1.5) if state == "thinking" else 0.0
    look_y = -radius * 0.08 if state == "thinking" else 0.0
    eye_w, eye_h = radius * 0.17 * scale, radius * 0.30 * scale
    for side in (-1, 1):
        ex, ey = cx + side * radius * 0.36 + look_x, cy - radius * 0.12 + look_y
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        if openness < 0.12:
            p.setPen(QPen(ink, max(1.5, radius * 0.045), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ex - eye_w * 0.8, ey), QPointF(ex + eye_w * 0.8, ey))
        else:
            p.drawEllipse(QPointF(ex, ey), eye_w * 0.5, eye_h * 0.5 * openness)
            p.setBrush(QColor(255, 255, 255, 190))
            p.drawEllipse(QPointF(ex - eye_w * 0.12, ey - eye_h * 0.14 * openness), eye_w * 0.13, eye_w * 0.13)
    # mouth
    my = cy + radius * 0.42
    p.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(ink, max(1.5, radius * 0.05), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    if state == "speaking":
        h = radius * (0.05 + 0.20 * beat)
        p.setBrush(ink)
        p.drawEllipse(QPointF(cx, my), radius * 0.17, h)
    elif state == "listening":
        p.drawEllipse(QPointF(cx, my), radius * 0.07, radius * 0.07)
    elif state in ("thinking", "offline"):
        p.drawLine(QPointF(cx - radius * 0.12, my), QPointF(cx + radius * 0.12, my))
    else:
        rect = QRectF(cx - radius * 0.22, my - radius * 0.14, radius * 0.44, radius * 0.28)
        p.drawArc(rect, 200 * 16, 140 * 16)
    # thinking dots
    if state == "thinking":
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            level = 0.5 + 0.5 * math.sin(t * 5.0 - i * 0.9)
            dot = QColor(255, 255, 255, int(70 + 150 * level))
            p.setBrush(dot)
            p.drawEllipse(QPointF(cx + (i - 1) * radius * 0.2, cy - radius * 0.72), radius * 0.05, radius * 0.05)


class _Animated(QWidget):
    """Shared timer rule: runs only while visible, fast when something is happening."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "ready"
        self._start = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)

    def interval(self):
        if self.state == "offline":
            return 0
        return 100 if self.state == "ready" else 40

    def _retime(self):
        ms = self.interval()
        if not self.isVisible() or ms == 0:
            self._timer.stop()
        else:
            self._timer.start(ms)

    def set_state(self, value):
        if value not in STATES:
            value = "ready"
        if value != self.state:
            self.state = value
            self._retime()
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._retime()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def now(self):
        return time.monotonic() - self._start


class SpriteWidget(_Animated):
    """The orb at header size."""

    def __init__(self, size=76, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event):
        p = QPainter(self)
        t = self.now()
        bob = 1.5 * math.sin(t * 1.6) if self.state != "offline" else 0.0
        draw_orb(p, self.width() / 2.0, self.height() / 2.0 + bob, self.width() * 0.34, self.state, t)
        p.end()


class QuickChat(QWidget):
    """Small chat panel that opens next to the orb, so you can talk to JazAI with the main window minimized."""
    submitted = Signal(str)
    talk_pressed = Signal()
    talk_released = Signal()
    WIDTH = 340

    def __init__(self):
        super().__init__(None)
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setObjectName("quickchat")
        self.setStyleSheet(
            "#quickchat { background: #151820; border: 1px solid #394252; border-radius: 10px; }"
            "QLabel { color: #9aa4b8; } QTextEdit, QLineEdit { background: #1d212c; color: #e8eaf0; border: 1px solid #2c3342; border-radius: 6px; padding: 4px; }"
            "QPushButton { background: #2a3142; color: #e8eaf0; border: 0; border-radius: 6px; padding: 6px 10px; } QPushButton:disabled { color: #6b7385; }"
            "QPushButton:pressed { background: #3a4560; }"
        )
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        self.status = QLabel("")
        self.reply = QTextEdit()
        self.reply.setReadOnly(True)
        self.reply.setFixedHeight(110)
        self.reply.setPlaceholderText("Replies show here.")
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask JazAI...")
        self.input.returnPressed.connect(self.send)
        self.talk = QPushButton("Hold to talk")
        self.talk.setEnabled(False)
        self.talk.pressed.connect(self.talk_pressed.emit)
        self.talk.released.connect(self.talk_released.emit)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send)
        row = QHBoxLayout()
        row.addWidget(self.talk)
        row.addWidget(self.send_button)
        layout.addWidget(self.status)
        layout.addWidget(self.reply)
        layout.addWidget(self.input)
        layout.addLayout(row)

    def send(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.submitted.emit(text)

    def set_reply(self, text):
        self.reply.setPlainText(str(text or ""))

    def set_status(self, state):
        self.status.setText({"thinking": "Thinking...", "listening": "Listening...", "speaking": "Speaking...",
                             "offline": "Offline"}.get(state, ""))

    def set_voice(self, ready):
        self.talk.setEnabled(bool(ready))
        self.talk.setText("Hold to talk" if ready else "Voice unavailable")

    def place_near(self, orb):
        self.adjustSize()
        g = orb.frameGeometry()
        screen = QApplication.screenAt(g.center()) or QApplication.primaryScreen()      # the monitor the orb is on
        area = screen.availableGeometry() if screen else None
        x = g.center().x() - self.width() // 2
        y = g.top() - self.height() - 6
        if area:
            if y < area.top():
                y = g.bottom() + 6
            x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
            y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
        self.move(int(x), int(y))

    def open(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)


class SpriteWindow(_Animated):
    """Standalone orb: frameless, always on top (optional), draggable, with a caption for the last reply."""
    hidden_by_user = Signal()
    activate_requested = Signal()
    popped = Signal(bool)       # True while the window is out, however it was opened or closed

    def showEvent(self, event):
        super().showEvent(event)
        self.popped.emit(not self.isHidden())

    def hideEvent(self, event):
        super().hideEvent(event)
        self.popped.emit(not self.isHidden())       # minimising is not popping in

    def __init__(self, parent=None):
        super().__init__(None)
        self.quick = QuickChat()
        self._press_at = None
        self._moved = False
        self._double = False
        self.config = load_settings()
        self.size_px = self.config["size"]
        self.caption = ""
        self.caption_until = 0.0
        self.setWindowTitle("JazAI")
        self._apply_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(False)
        self._resize()
        self._place()
        self._drag_from = None

    # layout
    def _apply_flags(self):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        if self.config["on_top"]:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _resize(self):
        self.resize(self.size_px, int(self.size_px * 1.5))

    def _place(self):
        x, y = self.config["x"], self.config["y"]
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        areas = [s.availableGeometry() for s in QApplication.screens()]         # it may have been left on another monitor
        if x is None or y is None or (areas and not any(a.adjusted(-40, -40, 40, 40).contains(x, y) for a in areas)):
            if area:
                x = area.right() - self.width() - 24
                y = area.bottom() - self.height() - 24
            else:
                x, y = 100, 100
        self.move(int(x), int(y))

    # content
    def say(self, text):
        raw = str(text or "").strip()
        text = " ".join(raw.split())
        if len(text) > 240:
            text = text[:237].rstrip() + "..."
        self.quick.set_reply(raw)
        self.caption = text
        self.caption_until = time.monotonic() + max(5.0, min(20.0, len(text) / 14.0 + 4.0)) if text else 0.0
        self._retime()
        self.update()

    def caption_alpha(self):
        if not self.caption:
            return 0.0
        left = self.caption_until - time.monotonic()
        if left <= 0:
            return 0.0
        return min(1.0, left)           # fades during the last second

    def interval(self):
        base = super().interval()
        if base == 0 and self.caption_alpha() > 0:
            return 100
        return base

    def paintEvent(self, _event):
        p = QPainter(self)
        t = self.now()
        w = self.width()
        bob = 3.0 * math.sin(t * 1.6) if self.state != "offline" else 0.0
        draw_orb(p, w / 2.0, self.size_px * 0.52 + bob, self.size_px * 0.34, self.state, t)
        alpha = 0.0 if self.quick.isVisible() else self.caption_alpha()
        if alpha > 0:
            font = QFont(self.font())
            font.setPointSize(max(8, int(self.size_px / 17)))
            p.setFont(font)
            box = QRectF(6, self.size_px * 1.0, w - 12, self.height() - self.size_px * 1.0 - 6)
            metrics = QFontMetrics(font)
            needed = metrics.boundingRect(0, 0, int(box.width() - 16), 1000, Qt.TextFlag.TextWordWrap, self.caption)
            height = min(box.height(), needed.height() + 16)
            card = QRectF(box.x(), box.y(), box.width(), height)
            p.setOpacity(alpha)
            p.setPen(QPen(QColor("#394252"), 1))
            p.setBrush(QColor(21, 24, 32, 230))
            p.drawRoundedRect(card, 9, 9)
            p.setPen(QColor("#e8eaf0"))
            p.drawText(card.adjusted(8, 8, -8, -8), Qt.TextFlag.TextWordWrap, self.caption)
            p.setOpacity(1.0)
        p.end()

    # input: drag to move, click for quick chat, double-click for the main window
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._press_at = event.globalPosition().toPoint()
            self._moved = False

    def mouseMoveEvent(self, event):
        if self._drag_from is not None and event.buttons() & Qt.MouseButton.LeftButton:
            here = event.globalPosition().toPoint()
            if self._press_at is not None and (here - self._press_at).manhattanLength() > 4:
                self._moved = True
            if self._moved:
                self.move(here - self._drag_from)
                if self.quick.isVisible():
                    self.quick.place_near(self)

    def mouseReleaseEvent(self, event):
        self._drag_from = None
        self.remember_position()
        if event.button() == Qt.MouseButton.LeftButton and not self._moved and not self._double:
            self.toggle_quick()
        self._double = False

    def mouseDoubleClickEvent(self, _event):
        self._double = True
        self.quick.hide()
        self.activate_requested.emit()

    def toggle_quick(self):
        if self.quick.isVisible():
            self.quick.hide()
        else:
            self.quick.place_near(self)
            self.quick.open()

    def remember_position(self):
        pos = self.pos()
        self.config = save_settings(x=pos.x(), y=pos.y())

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        for name, size in SIZES.items():
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(size == self.size_px)
            action.triggered.connect(lambda _c=False, s=size: self.set_size(s))
        menu.addSeparator()
        top = menu.addAction("Always on top")
        top.setCheckable(True)
        top.setChecked(self.config["on_top"])
        top.triggered.connect(self.set_on_top)
        chat = menu.addAction("Quick chat")
        chat.triggered.connect(self.toggle_quick)
        show_main = menu.addAction("Show JazAI window")
        show_main.triggered.connect(self.activate_requested.emit)
        menu.addSeparator()
        hide = menu.addAction("Hide sprite")
        hide.triggered.connect(self.hide_by_user)
        menu.exec(event.globalPos())

    def set_state(self, value):
        super().set_state(value)
        self.quick.set_status(self.state)

    def closeEvent(self, event):
        self.quick.close()
        super().closeEvent(event)

    def set_size(self, size):
        self.size_px = int(size)
        self.config = save_settings(size=self.size_px)
        self._resize()
        self.update()

    def set_on_top(self, on):
        self.config = save_settings(on_top=bool(on))
        was_visible = self.isVisible()
        self._apply_flags()
        if was_visible:
            self.show()

    def hide_by_user(self):
        self.remember_position()
        self.quick.hide()
        self.hide()
        self.hidden_by_user.emit()
