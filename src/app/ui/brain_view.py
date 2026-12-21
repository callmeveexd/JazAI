"""The Brain page: Hindsight's memory map with the chat laid over it.

The map is drawn here (no Node.js, no web view). It opens the brain JazAI is
using; other brains can be ticked to see them together with it. Viewing never
changes any brain."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QTextEdit, QVBoxLayout, QWidget)

from app.core import brain_graph


def _color(value, fallback="#42a5f5", alpha=255):
    c = QColor(value) if value else QColor(fallback)
    if not c.isValid():
        c = QColor(fallback)
    c.setAlpha(alpha)
    return c


class BrainMapView(QWidget):
    selection_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(300, 240)
        self.nodes, self.edges, self.banks = [], [], []
        self.bank_color = {}
        self.layout = None
        self.pos = {}
        self.degree = {}
        self.neighbors = {}
        self.scale, self.pan = 1.0, QPointF(0, 0)
        self.user_moved = False
        self.hover = None
        self.selected = None
        self.show_time_links = False
        self.inset_right = 0
        self.message = "Loading the brain..."
        self._drag = None
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    # ---- data
    def set_message(self, text):
        self.message = text
        self.update()

    def set_graph(self, merged, current_bank=None):
        previous = dict(self.pos)
        self.nodes, self.edges, self.banks = merged["nodes"], merged["edges"], merged["banks"]
        order = ([current_bank] if current_bank in self.banks else []) + [b for b in self.banks if b != current_bank]
        self.bank_color = {b: brain_graph.BANK_COLORS[i % len(brain_graph.BANK_COLORS)] for i, b in enumerate(order)}
        self.by_key = {n["key"]: n for n in self.nodes}
        self.degree = {n["key"]: 0 for n in self.nodes}
        self.neighbors = {n["key"]: set() for n in self.nodes}
        for e in self.edges:
            if e["a"] in self.degree and e["b"] in self.degree:
                self.degree[e["a"]] += 1
                self.degree[e["b"]] += 1
                self.neighbors[e["a"]].add(e["b"])
                self.neighbors[e["b"]].add(e["a"])
        self.layout = brain_graph.ForceLayout(self.nodes, self.edges, previous=previous)
        self.layout.settle(60 if not previous else 10)
        self.pos = self.layout.positions()
        self.selected = self.hover = None
        self.message = "" if self.nodes else (
            "No memories in this brain yet. Chat with JazAI and what it keeps will appear here.")
        if not previous or not self.user_moved:
            self.fit()
        self.timer.start()
        self.update()

    def set_time_links(self, on):
        self.show_time_links = on
        self.update()

    def _tick(self):
        if self.layout is None or not self.layout.step():
            self.timer.stop()
            return
        self.pos = self.layout.positions()
        if not self.user_moved:
            self.fit()
        self.update()

    # ---- view
    def fit(self):
        if not self.pos:
            return
        xs = [p[0] for p in self.pos.values()]
        ys = [p[1] for p in self.pos.values()]
        w, h = max(1.0, max(xs) - min(xs)), max(1.0, max(ys) - min(ys))
        left = 270
        usable = max(200, self.width() - self.inset_right - left)
        self.scale = max(0.05, min((usable - 60) / w, (self.height() - 100) / h, 5.0))
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        self.pan = QPointF(left + usable / 2 - cx * self.scale, self.height() / 2 - cy * self.scale)

    def to_screen(self, p):
        return QPointF(p[0] * self.scale + self.pan.x(), p[1] * self.scale + self.pan.y())

    def radius(self, key):
        return min(15.0, 5.0 + 1.6 * math.sqrt(self.degree.get(key, 0)))

    def node_at(self, point):
        best, best_d = None, 1e9
        for key, p in self.pos.items():
            s = self.to_screen(p)
            d = math.hypot(s.x() - point.x(), s.y() - point.y())
            if d <= self.radius(key) + 4 and d < best_d:
                best, best_d = key, d
        return best

    def resizeEvent(self, event):
        if not self.user_moved:
            self.fit()
        super().resizeEvent(event)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        point = event.position()
        before = QPointF((point.x() - self.pan.x()) / self.scale, (point.y() - self.pan.y()) / self.scale)
        self.scale = max(0.05, min(8.0, self.scale * factor))
        self.pan = QPointF(point.x() - before.x() * self.scale, point.y() - before.y() * self.scale)
        self.user_moved = True
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = (event.position(), QPointF(self.pan), False)

    def mouseMoveEvent(self, event):
        if self._drag and event.buttons() & Qt.LeftButton:
            start, pan0, _ = self._drag
            delta = event.position() - start
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._drag = (start, pan0, True)
                self.pan = QPointF(pan0.x() + delta.x(), pan0.y() + delta.y())
                self.user_moved = True
                self.update()
            return
        key = self.node_at(event.position())
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag:
            moved = self._drag[2]
            self._drag = None
            if not moved:
                self.selected = self.node_at(event.position())
                self.selection_changed.emit(self.selected or "")
                self.update()

    def mouseDoubleClickEvent(self, event):
        self.user_moved = False
        self.fit()
        self.update()

    # ---- drawing
    def node_color(self, node):
        if len(self.banks) > 1:
            return _color(self.bank_color.get(node["bank"]))
        return _color(node["color"])

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0f1218"))
        if not self.nodes:
            p.setPen(QColor("#8b93a7"))
            p.drawText(self.rect().adjusted(40, 0, -40, 0), Qt.AlignCenter | Qt.TextWordWrap, self.message)
            return
        focus = self.selected or self.hover
        near = (self.neighbors.get(focus, set()) | {focus}) if focus else None
        for e in self.edges:
            if e["type"] == "temporal" and not self.show_time_links:
                continue
            a, b = self.pos.get(e["a"]), self.pos.get(e["b"])
            if a is None or b is None:
                continue
            lit = near is None or (e["a"] in near and e["b"] in near and focus in (e["a"], e["b"]))
            cross = e["type"] in ("same", "shared")
            alpha = (150 if cross else 70) if lit else 12
            pen = QPen(_color(e["color"], "#7a8499", alpha), 2.0 if cross else 1.0)
            if cross:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(self.to_screen(a), self.to_screen(b))
        label_font = QFont(self.font())
        label_font.setPointSize(8)
        for node in self.nodes:
            key = node["key"]
            c = self.to_screen(self.pos[key])
            r = self.radius(key)
            dim = near is not None and key not in near
            fill = self.node_color(node)
            fill.setAlpha(60 if dim else 230)
            p.setPen(QPen(QColor("#ffffff") if key == focus else QColor(0, 0, 0, 0), 2))
            p.setBrush(fill)
            p.drawEllipse(c, r, r)
            if not dim and (key == focus or self.scale > 1.6):
                p.setFont(label_font)
                p.setPen(QColor("#cfd6e6"))
                text = QFontMetrics(label_font).elidedText(node["label"], Qt.ElideRight, 150)
                p.drawText(QPointF(c.x() + r + 4, c.y() + 4), text)
        if focus and focus in self.by_key:
            self._draw_card(p, self.by_key[focus])

    def _draw_card(self, p, node):
        lines = [node["text"] or node["label"]]
        if node["context"]:
            lines.append("Context: " + node["context"])
        if node["date"]:
            lines.append(node["date"][:10])
        if len(self.banks) > 1:
            lines.append("Brain: " + node["bank"])
        text = "\n".join(lines)
        font = QFont(self.font())
        font.setPointSize(9)
        p.setFont(font)
        box = QRectF(14, self.height() - 14, 360, 0)
        rect = QFontMetrics(font).boundingRect(0, 0, 340, 400, Qt.TextWordWrap, text)
        box = QRectF(14, self.height() - rect.height() - 34, 360, rect.height() + 20)
        p.setPen(QPen(QColor("#394252"), 1))
        p.setBrush(QColor(21, 24, 32, 235))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor("#e8eaf0"))
        p.drawText(box.adjusted(10, 10, -10, -10), Qt.TextWordWrap, text)


PANEL_CSS = """
QFrame#panel { background: rgba(21, 24, 32, 215); border: 1px solid #394252; border-radius: 10px; }
QFrame#panel QLabel, QFrame#panel QCheckBox { background: transparent; }
QFrame#panel QTextEdit { background: rgba(15, 18, 24, 170); border: 1px solid #2c3442; }
"""


class BrainPage(QWidget):
    """Brain map filling the page, with a brain picker (left) and the chat (right) on top of it."""

    def __init__(self, current_bank, base_url, chat_document, submit, run_task, parent=None):
        super().__init__(parent)
        self.current_bank = current_bank
        self.base_url = base_url
        self.submit = submit
        self.run_task = run_task
        self.available = []
        self.picked = {current_bank}
        self.graphs = {}
        self.loading = False
        self.setStyleSheet(PANEL_CSS)

        self.view = BrainMapView(self)
        self.view.selection_changed.connect(lambda _k: None)

        # brain picker
        self.picker = QFrame(self)
        self.picker.setObjectName("panel")
        pl = QVBoxLayout(self.picker)
        pl.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Brains")
        title.setStyleSheet("font-weight: bold;")
        pl.addWidget(title)
        self.boxes_layout = QVBoxLayout()
        pl.addLayout(self.boxes_layout)
        self.time_box = QCheckBox("Show time links")
        self.time_box.toggled.connect(self.view.set_time_links)
        pl.addWidget(self.time_box)
        self.status = QLabel("")
        self.status.setStyleSheet("color: #8b93a7; font-size: 12px;")
        self.status.setWordWrap(True)
        pl.addWidget(self.status)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.reload)
        pl.addWidget(refresh)
        self.picker.setFixedWidth(250)

        # chat on top of the map (shares the Chat page's conversation)
        self.chat = QFrame(self)
        self.chat.setObjectName("panel")
        cl = QVBoxLayout(self.chat)
        cl.setContentsMargins(10, 8, 10, 10)
        head = QHBoxLayout()
        head.addWidget(QLabel("Chat"))
        head.addStretch()
        self.hide_button = QPushButton("Hide")
        self.hide_button.setStyleSheet("padding: 4px 10px;")
        self.hide_button.clicked.connect(self.toggle_chat)
        head.addWidget(self.hide_button)
        cl.addLayout(head)
        self.chat_log = QTextEdit()
        self.chat_log.setDocument(chat_document)
        self.chat_log.setReadOnly(True)
        chat_document.contentsChanged.connect(lambda: QTimer.singleShot(0, self._scroll_chat))
        cl.addWidget(self.chat_log, 1)
        self.chat_line = QLineEdit()
        self.chat_line.setPlaceholderText("Type to JazAI...")
        self.chat_line.returnPressed.connect(self.send)
        cl.addWidget(self.chat_line)
        self.chat_body = [self.chat_log, self.chat_line]
        self.chat_open = True
        self.chat.setFixedWidth(380)
        self.picker.raise_()
        self.chat.raise_()

    def resizeEvent(self, event):
        self.view.setGeometry(self.rect())
        self.view.inset_right = 400 if self.chat_open else 0
        self.picker.setGeometry(14, 14, 250, self.picker.sizeHint().height())
        height = self.height() - 28 if self.chat_open else self.chat.sizeHint().height()
        self.chat.setGeometry(self.width() - 380 - 14, 14, 380, max(60, height))
        super().resizeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def toggle_chat(self):
        self.chat_open = not self.chat_open
        for w in self.chat_body:
            w.setVisible(self.chat_open)
        self.hide_button.setText("Hide" if self.chat_open else "Show chat")
        self.resizeEvent(None)
        self.view.user_moved = False
        self.view.fit()
        self.view.update()

    def _scroll_chat(self):
        bar = self.chat_log.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send(self):
        text = self.chat_line.text().strip()
        if text:
            self.chat_line.clear()
            self.submit(text)

    # ---- loading
    def reload(self, *_):
        if self.loading:
            return
        self.loading = True
        self.status.setText("Reading memories...")
        wanted = list(self.picked)
        base, current = self.base_url, self.current_bank

        def work(_progress=None):
            banks = brain_graph.list_banks(base)
            graphs = {}
            for bank_id in wanted:
                if any(b["id"] == bank_id for b in banks):
                    graphs[bank_id] = brain_graph.fetch_graph(bank_id, base)
            return banks, graphs

        self.run_task(work, self._loaded, self._failed)

    def _loaded(self, result):
        self.loading = False
        banks, graphs = result
        self.available = banks
        self._build_boxes()
        ordered = [graphs[b] for b in [self.current_bank] + sorted(self.picked - {self.current_bank}) if b in graphs]
        if not ordered:
            self.view.set_graph({"nodes": [], "edges": [], "banks": []}, self.current_bank)
            self.status.setText("This brain has no memories yet.")
            return
        merged = brain_graph.merge_graphs(ordered)
        self.view.set_graph(merged, self.current_bank)
        cross = sum(1 for e in merged["edges"] if e["type"] in ("same", "shared"))
        text = "%d memories" % len(merged["nodes"])
        if len(ordered) > 1:
            text += ", %d links between brains" % cross
        self.status.setText(text + ". Scroll to zoom, drag to move, double-click to fit.")

    def _failed(self, error):
        self.loading = False
        self.view.set_message("Could not read the brain from Hindsight yet (%s). It may still be starting; "
                              "press Refresh in a moment." % str(error)[:120])
        self.status.setText("Hindsight is not answering.")

    def _build_boxes(self):
        while self.boxes_layout.count():
            item = self.boxes_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        ordered = sorted(self.available, key=lambda b: (b["id"] != self.current_bank, b["name"]))
        colors = {b: brain_graph.BANK_COLORS[i % len(brain_graph.BANK_COLORS)]
                  for i, b in enumerate([self.current_bank] + [x["id"] for x in ordered if x["id"] != self.current_bank])}
        for bank in ordered:
            current = bank["id"] == self.current_bank
            label = ("This brain" if current else bank["name"]) + "  (%d)" % bank["count"]
            box = QCheckBox(label)
            box.setChecked(bank["id"] in self.picked)
            box.setEnabled(not current and bank["count"] > 0)
            if current:
                box.setChecked(True)
            box.setStyleSheet("QCheckBox { color: %s; }" % colors.get(bank["id"], "#e8eaf0"))
            box.toggled.connect(lambda on, b=bank["id"]: self._toggle(b, on))
            self.boxes_layout.addWidget(box)
        self.picker.layout().activate()
        self.picker.setGeometry(14, 14, 250, self.picker.sizeHint().height())

    def _toggle(self, bank_id, on):
        (self.picked.add if on else self.picked.discard)(bank_id)
        self.picked.add(self.current_bank)
        self.reload()
