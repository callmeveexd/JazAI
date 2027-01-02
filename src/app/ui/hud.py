"""Status ring for the Chat page: shows whether JazAI is ready, listening, thinking or speaking.

Pure QPainter, no extra packages. The animation timer only runs while the ring is visible, and
it slows down when nothing is happening.
"""
import math
import re
import time

from PySide6.QtCore import Qt, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from app.ui import sprite as sprite_config
from app.ui.sprite import SpriteWidget
from app.ui import avatar

STATES = ("ready", "listening", "thinking", "speaking", "offline")
LABELS = {"ready": "ONLINE", "listening": "LISTENING", "thinking": "THINKING", "speaking": "SPEAKING", "offline": "OFFLINE"}
COLORS = {"ready": "#42a5f5", "listening": "#ff9f43", "thinking": "#c792ea", "speaking": "#6fdc8c", "offline": "#4a5163"}
WORDS_PER_SECOND = 2.6
POPPED_STYLE = ("QPushButton { background-color: #90caf9; color: #0d1b2a; font-weight: bold; } "
                "QPushButton:hover { background-color: #bbdefb; }")


def speaking_seconds(text):
    """Roughly how long a reply takes to read aloud (the voice helper does not report when it ends)."""
    words = len(re.findall(r"\S+", text or ""))
    return max(1.0, min(120.0, words / WORDS_PER_SECOND + 0.8))


class StatusRing(QWidget):
    def __init__(self, size=76, parent=None):
        super().__init__(parent)
        self.state = "ready"
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._start = time.monotonic()

    def set_state(self, value):
        if value not in STATES:
            value = "ready"
        if value != self.state:
            self.state = value
            self._retime()
            self.update()

    def interval(self):
        if self.state == "offline":
            return 0
        return 110 if self.state == "ready" else 40

    def _retime(self):
        ms = self.interval()
        if not self.isVisible() or ms == 0:
            self._timer.stop()
        else:
            self._timer.start(ms)

    def showEvent(self, event):
        super().showEvent(event)
        self._retime()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event):
        t = time.monotonic() - self._start
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        c = w / 2.0
        accent = QColor(COLORS[self.state])
        radius = c - 8
        painter.setPen(QPen(QColor("#2a3040"), 4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(c - radius, c - radius, 2 * radius, 2 * radius))
        rect = QRectF(c - radius, c - radius, 2 * radius, 2 * radius)

        def arc(start_deg, span_deg, width, color=accent):
            pen = QPen(color, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(rect, int(-start_deg * 16), int(-span_deg * 16))

        if self.state == "ready":
            arc(t * 25, 250 + 20 * math.sin(t * 1.3), 4)
        elif self.state == "listening":
            pulse = 0.5 + 0.5 * math.sin(t * 6)
            arc(0, 360, 4 + 3 * pulse)
            glow = QColor(accent)
            glow.setAlpha(int(40 + 60 * pulse))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            r = radius * (0.35 + 0.2 * pulse)
            painter.drawEllipse(QRectF(c - r, c - r, 2 * r, 2 * r))
        elif self.state == "thinking":
            arc(t * 220, 80, 5)
            arc(-t * 150 + 120, 60, 4, QColor("#8f6fcf"))
            arc(t * 90 + 240, 40, 3, QColor("#e0b8ff"))
        elif self.state == "speaking":
            arc(0, 360, 3)
            painter.setPen(QPen(accent, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            bars = 18
            for i in range(bars):
                angle = 2 * math.pi * i / bars
                level = 0.5 + 0.5 * math.sin(t * 9 + i * 1.7) * math.sin(t * 3.1 + i)
                inner = radius * 0.28
                outer = inner + radius * 0.55 * level
                painter.drawLine(int(c + inner * math.cos(angle)), int(c + inner * math.sin(angle)),
                                 int(c + outer * math.cos(angle)), int(c + outer * math.sin(angle)))
        else:
            arc(0, 360, 2)
        if self.state in ("ready", "thinking", "offline"):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            r = 4 + (1.5 * math.sin(t * 2) if self.state == "ready" else 0)
            painter.drawEllipse(QRectF(c - r, c - r, 2 * r, 2 * r))
        painter.end()


def chip(text, color):
    label = QLabel(text)
    label.setStyleSheet("color: %s; background: #1b2030; border: 1px solid %s; border-radius: 9px; "
                        "padding: 2px 9px; font-size: 11px; font-weight: bold; letter-spacing: 1px;" % (color, color))
    return label


class HudHeader(QWidget):
    """The ring (or the orb), a title, and two chips: current state and the model in use."""
    state_changed = Signal(str)
    caption = Signal(str)
    sprite_requested = Signal()

    def __init__(self, model, title="JazAI Chat", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.ring = StatusRing()
        self.orb = SpriteWidget()
        self.stack = QStackedWidget()
        self.stack.setFixedSize(self.ring.size())
        self.stack.addWidget(self.ring)
        self.stack.addWidget(self.orb)
        row.addWidget(self.stack)
        column = QVBoxLayout()
        self.title = QLabel(title)
        self.title.setStyleSheet("font-size: 24px; font-weight: bold;")
        chips = QHBoxLayout()
        self.state_chip = chip(LABELS["ready"], COLORS["ready"])
        self.model_chip = chip(str(model).upper(), "#7a869a")
        chips.addWidget(self.state_chip)
        chips.addWidget(self.model_chip)
        chips.addStretch(1)
        self.view_button = QPushButton()
        self.view_button.setToolTip("Switch between the ring and the orb")
        self.view_button.clicked.connect(self.toggle_view)
        self.pop_button = QPushButton("Pop out")
        self.pop_button.setToolTip("Show or hide the orb as its own window on your desktop")
        self.pop_button.clicked.connect(self.sprite_requested.emit)
        chips.addWidget(self.view_button)
        chips.addWidget(self.pop_button)
        column.addWidget(self.title)
        column.addLayout(chips)
        row.addLayout(column, 1)
        self._token = 0
        self.view = "ring"
        self.set_view(sprite_config.load_settings()["header_view"])

    @property
    def state(self):
        return self.ring.state

    def set_state(self, value):
        self._token += 1
        if value not in STATES:
            value = "ready"
        self.ring.set_state(value)
        self.orb.set_state(value)
        color = COLORS[value]
        self.state_chip.setText(LABELS[value])
        self.state_chip.setStyleSheet(
            "color: %s; background: #1b2030; border: 1px solid %s; border-radius: 9px; "
            "padding: 2px 9px; font-size: 11px; font-weight: bold; letter-spacing: 1px;" % (color, color))
        self.state_changed.emit(value)

    def set_popped(self, popped):
        """While the orb is out, the button brings it back and is light blue."""
        self.pop_button.setText("Pop in" if popped else "Pop out")
        self.pop_button.setStyleSheet(POPPED_STYLE if popped else "")

    def set_model(self, model):
        self.model_chip.setText(str(model).upper())

    def speaking_for(self, text):
        """Show 'speaking' for about as long as the reply takes to say, unless something else happens first."""
        self.set_state("speaking")
        token = self._token

        def back():
            if self._token == token:
                self.set_state("ready")

        # With this widget as the timer's context, nothing fires after the window is closed.
        QTimer.singleShot(int(speaking_seconds(text) * 1000), self, back)

    def set_view(self, mode, remember=False):
        self.view = "orb" if mode == "orb" else "ring"
        self.stack.setCurrentWidget(self.orb if self.view == "orb" else self.ring)
        self.view_button.setText("Show ring" if self.view == "orb" else "Show avatar" if avatar.active() else "Show orb")
        if remember:
            sprite_config.save_settings(header_view=self.view)

    def toggle_view(self):
        self.set_view("ring" if self.view == "orb" else "orb", remember=True)

    def say(self, text):
        """The last reply, for the orb's caption."""
        self.caption.emit(str(text or ""))
