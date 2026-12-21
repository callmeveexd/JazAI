"""The Brain page: Hindsight's memory map with the chat laid over it.

The map is drawn here (no Node.js, no web view). It opens the brain JazAI is
using; other brains can be ticked to see them together with it. Viewing never
changes any brain."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap, QRadialGradient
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
    """3D memory map: software-projected (no OpenGL needed), drag to rotate."""
    selection_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(300, 240)
        self.nodes, self.edges, self.banks = [], [], []
        self.bank_color = {}
        self.by_key = {}
        self.layout = None
        self.pos = {}
        self.degree = {}
        self.neighbors = {}
        self.center = (0.0, 0.0, 0.0)
        self.extent = 100.0
        self.yaw, self.pitch = 0.6, -0.35
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.auto_rotate = True
        self.hover = None
        self.selected = None
        self.show_time_links = False
        self.inset_right = 0
        self.message = "Loading the brain..."
        self.proj = {}
        self._drag = None
        self._sprites = {}
        self._signature = None
        self._last_tick = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, event):
        self._last_tick = time.monotonic()
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    # ---- data
    def set_message(self, text):
        self.message = text
        self.update()

    def set_graph(self, merged, current_bank=None):
        signature = (tuple(sorted(n["key"] for n in merged["nodes"])), len(merged["edges"]), current_bank)
        if signature == self._signature and self.pos:
            return                      # same memories: keep the picture exactly as it is
        self._signature = signature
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
        # Settle completely before showing anything, so the map never wobbles on screen.
        layout = brain_graph.ForceLayout(self.nodes, self.edges, previous=previous)
        layout.alpha = 1.0
        layout.settle(400 if len(self.nodes) <= 400 else 200)
        self.pos = layout.positions()
        self.selected = self.hover = None
        self.message = "" if self.nodes else (
            "No memories in this brain yet. Chat with JazAI and what it keeps will appear here.")
        self._measure()
        self.update()

    def set_time_links(self, on):
        self.show_time_links = on
        self.update()

    def set_auto_rotate(self, on):
        self.auto_rotate = on

    def _measure(self):
        if not self.pos:
            return
        pts = list(self.pos.values())
        n = len(pts)
        self.center = (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)
        self.extent = max(40.0, max(math.dist(p, self.center) for p in pts))

    def _tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self._last_tick)
        self._last_tick = now
        if self.auto_rotate and self.nodes and self._drag is None:
            self.yaw += 0.15 * dt
            self.update()

    # ---- projection
    def reset_view(self):
        self.yaw, self.pitch, self.zoom, self.pan = 0.6, -0.35, 1.0, QPointF(0, 0)
        self.update()

    def radius(self, key):
        return min(8.0, 3.2 + 0.9 * math.sqrt(self.degree.get(key, 0)))

    def project_all(self):
        left = 270
        usable_w = max(200, self.width() - self.inset_right - left)
        base = min(usable_w, self.height()) / (1.7 * self.extent) * self.zoom
        cx0 = left + usable_w / 2 + self.pan.x()
        cy0 = self.height() / 2 + self.pan.y()
        cam = self.extent * 4.0
        cyaw, syaw, cp, sp = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        ox, oy, oz = self.center
        out = {}
        for key, (x, y, z) in self.pos.items():
            x, y, z = x - ox, y - oy, z - oz
            x, z = x * cyaw + z * syaw, -x * syaw + z * cyaw
            y, z = y * cp - z * sp, y * sp + z * cp
            f = cam / max(1.0, cam - z)
            depth = (z / self.extent + 1.0) / 2.0   # 0 = far, 1 = near (roughly)
            out[key] = (cx0 + x * base * f, cy0 + y * base * f, f, max(0.0, min(1.0, depth)))
        self.proj = out
        return out

    def node_at(self, point):
        best, best_d, best_depth = None, 1e9, -1
        for key, (sx, sy, f, depth) in self.proj.items():
            d = math.hypot(sx - point.x(), sy - point.y())
            if d <= self.radius(key) * f + 4 and (depth > best_depth or (abs(depth - best_depth) < 0.02 and d < best_d)):
                best, best_d, best_depth = key, d, depth
        return best

    # ---- input
    def wheelEvent(self, event):
        self.zoom = max(0.25, min(8.0, self.zoom * (1.12 if event.angleDelta().y() > 0 else 1 / 1.12)))
        self.update()

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.RightButton, Qt.MiddleButton):
            self._drag = (event.position(), event.button(), self.yaw, self.pitch, QPointF(self.pan), False)

    def mouseMoveEvent(self, event):
        if self._drag:
            start, button, yaw0, pitch0, pan0, _ = self._drag
            delta = event.position() - start
            if abs(delta.x()) + abs(delta.y()) > 4:
                self._drag = (start, button, yaw0, pitch0, pan0, True)
                if button == Qt.LeftButton and not (event.modifiers() & Qt.ShiftModifier):
                    self.yaw = yaw0 + delta.x() * 0.01
                    self.pitch = max(-1.5, min(1.5, pitch0 + delta.y() * 0.01))
                else:
                    self.pan = QPointF(pan0.x() + delta.x(), pan0.y() + delta.y())
                self.update()
            return
        key = self.node_at(event.position())
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event):
        if self._drag:
            moved = self._drag[5]
            button = self._drag[1]
            self._drag = None
            if not moved and button == Qt.LeftButton:
                self.selected = self.node_at(event.position())
                self.selection_changed.emit(self.selected or "")
                self.update()

    def mouseDoubleClickEvent(self, event):
        self.reset_view()

    # ---- drawing
    def sprite(self, color, r):
        ratio = self.devicePixelRatioF()
        size = max(4, int(round(r * 2)) + 4)
        key = (color.name(), size, ratio)
        pm = self._sprites.get(key)
        if pm is None:
            pm = QPixmap(int(size * ratio), int(size * ratio))
            pm.setDevicePixelRatio(ratio)
            pm.fill(Qt.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.Antialiasing)
            c, rr = size / 2.0, size / 2.0 - 2
            grad = QRadialGradient(QPointF(c - rr * 0.35, c - rr * 0.35), rr * 1.5)
            solid = QColor(color)
            solid.setAlpha(255)
            grad.setColorAt(0.0, solid.lighter(165))
            grad.setColorAt(1.0, solid.darker(155))
            q.setPen(Qt.NoPen)
            q.setBrush(grad)
            q.drawEllipse(QPointF(c, c), rr, rr)
            q.end()
            if len(self._sprites) > 300:
                self._sprites.clear()
            self._sprites[key] = pm
        return pm, size

    def _draw_node(self, p, sx, sy, r, color):
        solid = QColor(color)
        solid.setAlpha(255)
        grad = QRadialGradient(QPointF(sx - r * 0.35, sy - r * 0.35), r * 1.5)
        grad.setColorAt(0.0, solid.lighter(165))
        grad.setColorAt(1.0, solid.darker(155))
        p.setPen(Qt.NoPen)
        p.setBrush(grad)
        p.drawEllipse(QPointF(sx, sy), r, r)

    def node_color(self, node):
        if len(self.banks) > 1:
            return _color(self.bank_color.get(node["bank"]))
        return _color(node["color"])

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0b0e14"))
        if not self.nodes or not self.pos:
            p.setPen(QColor("#8b93a7"))
            p.drawText(self.rect().adjusted(40, 0, -40, 0), Qt.AlignCenter | Qt.TextWordWrap, self.message)
            return
        proj = self.project_all()
        focus = self.selected or self.hover
        near = (self.neighbors.get(focus, set()) | {focus}) if focus else None
        for e in self.edges:
            if e["type"] == "temporal" and not self.show_time_links:
                continue
            a, b = proj.get(e["a"]), proj.get(e["b"])
            if a is None or b is None:
                continue
            lit = near is None or (e["a"] in near and e["b"] in near and focus in (e["a"], e["b"]))
            cross = e["type"] in ("same", "shared")
            fog = 0.35 + 0.65 * (a[3] + b[3]) / 2
            alpha = int(((170 if cross else 85) if lit else 12) * fog)
            pen = QPen(_color(e["color"], "#7a8499", alpha), 2.0 if cross else 1.0)
            if cross:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
        label_font = QFont(self.font())
        label_font.setPointSize(8)
        for key in sorted(proj, key=lambda k: proj[k][3]):          # far to near
            node = self.by_key[key]
            sx, sy, f, depth = proj[key]
            r = self.radius(key) * f
            dim = near is not None and key not in near
            p.setOpacity(0.2 if dim else 0.5 + 0.5 * depth)
            self._draw_node(p, sx, sy, r, self.node_color(node))
            p.setOpacity(1.0)
            if key == focus:
                p.setPen(QPen(QColor("#ffffff"), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(sx, sy), r + 1.5, r + 1.5)
            if not dim and (key == focus or (self.zoom > 2.2 and depth > 0.5)):
                p.setFont(label_font)
                p.setPen(QColor("#cfd6e6"))
                text = QFontMetrics(label_font).elidedText(node["label"], Qt.ElideRight, 150)
                p.drawText(QPointF(sx + r + 4, sy + 4), text)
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
        self.rotate_box = QCheckBox("Auto-rotate")
        self.rotate_box.setChecked(True)
        self.rotate_box.toggled.connect(self.view.set_auto_rotate)
        pl.addWidget(self.rotate_box)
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
        self.fit_picker()
        height = self.height() - 28 if self.chat_open else self.chat.sizeHint().height()
        self.chat.setGeometry(self.width() - 380 - 14, 14, 380, max(60, height))
        super().resizeEvent(event)

    def fit_picker(self):
        layout = self.picker.layout()
        layout.activate()
        self.picker.setGeometry(14, 14, 250, max(layout.sizeHint().height(), layout.minimumSize().height()) + 4)

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def toggle_chat(self):
        self.chat_open = not self.chat_open
        for w in self.chat_body:
            w.setVisible(self.chat_open)
        self.hide_button.setText("Hide" if self.chat_open else "Show chat")
        self.resizeEvent(None)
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
        self.status.setText(text + ". Drag to rotate, scroll to zoom, right-drag to move, double-click to reset.")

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
        self.fit_picker()
        QTimer.singleShot(0, self.fit_picker)
        QTimer.singleShot(250, self.fit_picker)

    def _toggle(self, bank_id, on):
        (self.picked.add if on else self.picked.discard)(bank_id)
        self.picked.add(self.current_bank)
        self.reload()
