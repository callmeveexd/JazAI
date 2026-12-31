"""The Brain page: Hindsight's memory map with the chat laid over it.

The map is drawn here (no Node.js, no web view). It opens the brain JazAI is
using; other brains can be ticked to see them together with it. Viewing never
changes any brain."""
from __future__ import annotations

import html
import math
import time

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from app.ui import ui_text
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QSlider, QTabWidget, QTextEdit, QVBoxLayout,
                               QWidget)

from app.core import brain_copy, brain_graph
from app.ui.brain_copy_dialog import CopyDialog


FRAME_MS = 33


class MinimizeButton(QPushButton):
    """Small square button whose minus or plus is drawn in the exact middle (a text glyph sits off-centre)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.collapsed = False
        self.setFixedSize(26, 22)
        self.setToolTip("Minimize or restore this panel")

    def set_collapsed(self, collapsed):
        self.collapsed = bool(collapsed)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(QColor("#e8eaf0"), 2))
        cx, cy = self.width() // 2, self.height() // 2
        p.drawLine(cx - 5, cy, cx + 5, cy)
        if self.collapsed:
            p.drawLine(cx, cy - 5, cx, cy + 5)
        p.end()


def _color(value, fallback="#42a5f5", alpha=255):
    c = QColor(value) if value else QColor(fallback)
    if not c.isValid():
        c = QColor(fallback)
    c.setAlpha(alpha)
    return c


class BrainMapView(QWidget):
    """3D memory map: software-projected (no OpenGL needed), drag to rotate."""
    selection_changed = Signal(str)
    path_changed = Signal(list)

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
        self._signature = None
        self.hidden_facts, self.hidden_links = set(), set()
        self.query = ""
        self.match = None
        self.path = []
        self._focus_goal = None
        self._glide = None
        self.repel, self.length = 1.0, 1.0
        self.run_task = None            # set by the page: settles the layout on another thread, so the window never freezes
        self._layout_job = 0
        self._last_tick = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_MS)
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

    @staticmethod
    def _sign(merged, current_bank):
        return (tuple(sorted(n["key"] for n in merged["nodes"])), len(merged["edges"]), current_bank)

    def layout_task(self, current_bank=None):
        """A function that settles the layout for a graph, to be called on another thread (it touches no widget).
        It returns None when the picture would stay as it is."""
        signature, previous, repel, length = self._signature, dict(self.pos), self.repel, self.length

        def settle(merged):
            if self._sign(merged, current_bank) == signature and previous:
                return None
            return self._settled(merged["nodes"], merged["edges"], previous, repel, length)

        return settle

    @staticmethod
    def _settled(nodes, edges, previous, repel, length):
        # Settle completely before showing anything, so the map never wobbles on screen.
        layout = brain_graph.ForceLayout(nodes, edges, previous=previous, repel=repel, length=length)
        layout.alpha = 1.0
        layout.settle(400 if len(nodes) <= 400 else 200)
        return layout.positions()

    def set_graph(self, merged, current_bank=None, positions=None):
        signature = self._sign(merged, current_bank)
        if signature == self._signature and self.pos:
            return                      # same memories: keep the picture exactly as it is
        self._signature = signature
        self._layout_job += 1           # a "forces" layout still being worked out is for the old picture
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
        if positions is None or any(key not in positions for key in self.by_key):
            positions = self._settled(self.nodes, self.edges, previous, self.repel, self.length)
        self.pos = {key: positions[key] for key in self.by_key}
        read, self.selected, self.hover = self.selected, None, None
        if read is not None and self.is_visible(read):
            self.selected = read                # a refresh must not close the memory you are reading
        self.path = []
        self._glide = self._focus_goal = None
        self._update_match()
        self.message = "" if self.nodes else (
            "No memories in this brain yet. Chat with JazAI and what it keeps will appear here.")
        self._measure()
        if read is not None:
            self.selection_changed.emit(self.selected or "")
        self.update()

    # ---- exploring: filters, search, hubs, focus, path, forces
    def is_visible(self, key):
        node = self.by_key.get(key)
        return node is not None and node.get("fact", "memory") not in self.hidden_facts

    def edge_visible(self, e):
        if e["type"] in self.hidden_links or (e["type"] == "temporal" and not self.show_time_links):
            return False
        return self.is_visible(e["a"]) and self.is_visible(e["b"])

    def set_hidden_facts(self, hidden):
        self.hidden_facts = set(hidden)
        self.path = []
        if self.selected and not self.is_visible(self.selected):
            self.selected = None
            self.selection_changed.emit("")
        self.hover = None
        self._update_match()
        self.update()

    def set_hidden_links(self, hidden):
        self.hidden_links = set(hidden)
        self.path = []
        self.update()

    def set_query(self, text):
        self.query = (text or "").strip().lower()
        self._update_match()
        self.update()

    def _update_match(self):
        q = self.query
        if not q:
            self.match = None
            return
        self.match = {k for k, n in self.by_key.items() if self.is_visible(k) and (
            q in n["text"].lower() or q in n["label"].lower() or any(q in name.lower() for name in n["entities"]))}

    def first_match(self):
        if not self.match:
            return None
        return max(self.match, key=lambda k: (self.degree.get(k, 0), k))

    def hubs(self, limit=8):
        keys = [k for k in self.by_key if self.is_visible(k)]
        keys.sort(key=lambda k: (-self.degree.get(k, 0), k))
        return [(k, self.by_key[k]["label"], self.degree.get(k, 0)) for k in keys[:limit]]

    def visible_neighbors(self, key, limit=12):
        keys = [k for k in self.neighbors.get(key, ()) if self.is_visible(k)]
        keys.sort(key=lambda k: (-self.degree.get(k, 0), k))
        return keys[:limit]

    def focus_node(self, key):
        if not self.is_visible(key):
            return
        self.selected = key
        self.path = []
        self._focus_goal = key
        self.selection_changed.emit(key)
        self.update()

    def trace_path(self, a, b):
        """Shortest chain of links between two memories (only through what is currently shown)."""
        adjacent = {}
        for e in self.edges:
            if self.edge_visible(e):
                adjacent.setdefault(e["a"], []).append(e["b"])
                adjacent.setdefault(e["b"], []).append(e["a"])
        came, queue = {a: None}, [a]
        for node in queue:
            if node == b:
                break
            for other in adjacent.get(node, ()):
                if other not in came:
                    came[other] = node
                    queue.append(other)
        path = []
        if b in came:
            node = b
            while node is not None:
                path.append(node)
                node = came[node]
            path.reverse()
        self.path = path
        self.path_changed.emit(list(path))
        self.update()
        return path

    def set_forces(self, repel, length):
        self.repel, self.length = repel, length
        if not self.nodes:
            return
        self._layout_job += 1
        job, nodes, edges, previous = self._layout_job, self.nodes, self.edges, dict(self.pos)

        def work(_progress=None):
            layout = brain_graph.ForceLayout(nodes, edges, previous=previous, repel=repel, length=length)
            layout.alpha = 0.8
            layout.settle(250)
            return job, layout.positions()

        if self.run_task is None:
            self._forces_settled(work())
        else:
            self.run_task(work, self._forces_settled, None)

    def _forces_settled(self, result):
        job, end = result
        if job != self._layout_job:
            return                      # the sliders or the memories changed again meanwhile
        if self.isVisible():
            self._glide = {"start": dict(self.pos), "end": end, "n": 0}
        else:
            self.pos = end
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

    def view_center(self):
        left = 270
        usable_w = max(200, self.width() - self.inset_right - left)
        return left + usable_w / 2, self.height() / 2

    def _tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self._last_tick)
        self._last_tick = now
        changed = False
        if self._glide:
            self._glide["n"] += 1
            f = min(1.0, self._glide["n"] / 14.0)
            f = f * f * (3 - 2 * f)
            start, end = self._glide["start"], self._glide["end"]
            self.pos = {k: tuple(s + (e - s) * f for s, e in zip(start.get(k, end[k]), end[k])) for k in end}
            if f >= 1.0:
                self._glide = None
                self._measure()
            changed = True
        if self._focus_goal and self._drag is None:
            current = self.project_all().get(self._focus_goal)
            if current is None:
                self._focus_goal = None
            else:
                cx, cy = self.view_center()
                dx, dy = cx - current[0], cy - current[1]
                self.pan = QPointF(self.pan.x() + dx * 0.25, self.pan.y() + dy * 0.25)
                if self.zoom < 1.6:
                    self.zoom = min(1.6, self.zoom * 1.05)
                if abs(dx) < 1.0 and abs(dy) < 1.0 and self.zoom >= 1.59:
                    self._focus_goal = None
                changed = True
        if self.auto_rotate and self.nodes and self._drag is None:
            self.yaw += 0.15 * dt
            changed = True
        if changed:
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
            if not self.is_visible(key):
                continue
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
            self._focus_goal = None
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
                clicked = self.node_at(event.position())
                if clicked and self.selected and clicked != self.selected and (event.modifiers() & Qt.ShiftModifier):
                    self.trace_path(self.selected, clicked)         # shift-click a second memory: show the way between them
                else:
                    self.selected = clicked
                    self.path = []
                    self.selection_changed.emit(self.selected or "")
                    self.update()

    def mouseDoubleClickEvent(self, event):
        self.reset_view()

    # ---- drawing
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
        started = time.perf_counter()
        p = QPainter(self)
        try:
            self._paint(p)
        finally:
            p.end()
        # A big brain can take longer to draw than the time between two frames. Without this the window would only draw.
        self._pace(1000 * (time.perf_counter() - started))

    def _pace(self, milliseconds):
        wanted = max(FRAME_MS, min(1000, int(3 * milliseconds)))
        if abs(wanted - self.timer.interval()) > 10 or (wanted == FRAME_MS and self.timer.interval() != FRAME_MS):
            self.timer.setInterval(wanted)

    def _paint(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0b0e14"))
        if not self.nodes or not self.pos:
            p.setPen(QColor("#8b93a7"))
            p.drawText(self.rect().adjusted(40, 0, -40, 0), Qt.AlignCenter | Qt.TextWordWrap, ui_text.t(self.message))
            return
        proj = self.project_all()
        focus = self.selected or self.hover
        near = (self.neighbors.get(focus, set()) | {focus}) if focus else None
        path_set = set(self.path)
        path_pairs = {frozenset(pair) for pair in zip(self.path, self.path[1:])}
        match = self.match
        for e in self.edges:
            if not self.edge_visible(e):
                continue
            a, b = proj.get(e["a"]), proj.get(e["b"])
            if a is None or b is None:
                continue
            lit = near is None or (e["a"] in near and e["b"] in near and focus in (e["a"], e["b"]))
            on_path = frozenset((e["a"], e["b"])) in path_pairs
            if path_set:
                lit = on_path
            elif match is not None:
                lit = lit and (e["a"] in match or e["b"] in match)
            cross = e["type"] in ("same", "shared")
            fog = 0.35 + 0.65 * (a[3] + b[3]) / 2
            alpha = int(((170 if cross else 85) if lit else 12) * fog)
            pen = QPen(_color(e["color"], "#7a8499", alpha), 2.0 if cross else 1.0)
            if on_path:
                pen = QPen(QColor(255, 255, 255, 235), 3.0)
            elif cross:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
        label_font = QFont(self.font())
        label_font.setPointSize(8)
        for key in sorted(proj, key=lambda k: proj[k][3]):          # far to near
            if not self.is_visible(key):
                continue
            node = self.by_key[key]
            sx, sy, f, depth = proj[key]
            r = self.radius(key) * f
            dim = near is not None and key not in near
            if path_set:
                dim = key not in path_set
            elif match is not None:
                dim = key not in match
            p.setOpacity(0.2 if dim else 0.5 + 0.5 * depth)
            self._draw_node(p, sx, sy, r, self.node_color(node))
            p.setOpacity(1.0)
            if key == focus or key in path_set or (match is not None and key in match):
                p.setPen(QPen(QColor("#ffd166") if (match is not None and key in match and key != focus) else QColor("#ffffff"), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(sx, sy), r + 1.5, r + 1.5)
            if not dim and (key == focus or key in path_set or (self.zoom > 2.2 and depth > 0.5)
                            or (match is not None and key in match and len(match) <= 12)):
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
        box = QRectF(284, self.height() - rect.height() - 34, 360, rect.height() + 20)
        p.setPen(QPen(QColor("#394252"), 1))
        p.setBrush(QColor(21, 24, 32, 235))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor("#e8eaf0"))
        p.drawText(box.adjusted(10, 10, -10, -10), Qt.TextWordWrap, text)


PANEL_CSS = """
QFrame#panel { background: rgba(21, 24, 32, 215); border: 1px solid #394252; border-radius: 10px; }
QFrame#panel QLabel, QFrame#panel QCheckBox { background: transparent; }
QFrame#panel QTextEdit, QFrame#panel QListWidget, QFrame#panel QLineEdit { background: rgba(15, 18, 24, 170); border: 1px solid #2c3442; color: #e8eaf0; }
QFrame#panel QLabel, QFrame#panel QCheckBox { color: #e8eaf0; }
QFrame#panel QTabWidget::pane { border: 0; }
QFrame#panel QTabBar::tab { padding: 4px 9px; background: transparent; color: #8b93a7; }
QFrame#panel QTabBar::tab:selected { color: #e8eaf0; border-bottom: 2px solid #42a5f5; }
"""


class BrainPage(QWidget):
    """Brain map filling the page, with a brain picker (left) and the chat (right) on top of it."""

    def __init__(self, current_bank, base_url, chat_document, submit, run_task, parent=None, retain=None):
        super().__init__(parent)
        self.retain = retain  # retain(bank_id, content, context, tags); None turns copying off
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
        self.view.run_task = run_task
        self.reload_again = False
        self.hidden_facts, self.fact_boxes = set(), {}
        self.picker_collapsed = self.explore_collapsed = False
        self.view.selection_changed.connect(self._selection)
        self.view.path_changed.connect(self._path)

        # brain picker
        self.picker = QFrame(self)
        self.picker.setObjectName("panel")
        pl = QVBoxLayout(self.picker)
        pl.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Brains")
        title.setStyleSheet("font-weight: bold;")
        head_row = QHBoxLayout()
        head_row.addWidget(title)
        head_row.addStretch(1)
        self.picker_toggle = self._minimize_button(self.toggle_picker)
        head_row.addWidget(self.picker_toggle)
        pl.addLayout(head_row)
        self.picker_body = QWidget()
        bl = QVBoxLayout(self.picker_body)
        bl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.picker_body)
        self.boxes_layout = QVBoxLayout()
        bl.addLayout(self.boxes_layout)
        self.time_box = QCheckBox("Show time links")
        self.time_box.toggled.connect(self.view.set_time_links)
        bl.addWidget(self.time_box)
        self.rotate_box = QCheckBox("Auto-rotate")
        self.rotate_box.setChecked(True)
        self.rotate_box.toggled.connect(self.view.set_auto_rotate)
        bl.addWidget(self.rotate_box)
        self.status = QLabel("")
        self.status.setStyleSheet("color: #8b93a7; font-size: 12px;")
        self.status.setWordWrap(True)
        bl.addWidget(self.status)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.reload)
        bl.addWidget(refresh)
        self.copy_button = QPushButton("Copy memories to this brain...")
        self.copy_button.setToolTip("Pick memories from another brain and add copies here. It asks before copying and never changes the other brain.")
        self.copy_button.setEnabled(False)
        self.copy_button.setVisible(retain is not None)
        self.copy_button.clicked.connect(self.open_copy)
        bl.addWidget(self.copy_button)
        self.picker.setFixedWidth(250)
        self.build_explore()

        # chat on top of the map (shares the Chat page's conversation)
        self.chat = QFrame(self)
        self.chat.setObjectName("panel")
        cl = QVBoxLayout(self.chat)
        cl.setContentsMargins(10, 8, 10, 10)
        head = QHBoxLayout()
        head.addWidget(QLabel("Chat"))
        head.addStretch()
        self.hide_button = QPushButton("Minimize")
        self.hide_button.setStyleSheet("padding: 4px 10px;")
        self.hide_button.clicked.connect(self.toggle_chat)
        head.addWidget(self.hide_button)
        cl.addLayout(head)
        self.chat_log = QTextEdit()
        self.chat_log.setDocument(chat_document)
        self.chat_log.setReadOnly(True)
        self.scroll_timer = QTimer(self)        # belongs to the page, so it never fires for a page that is gone
        self.scroll_timer.setSingleShot(True)
        self.scroll_timer.timeout.connect(self._scroll_chat)
        chat_document.contentsChanged.connect(self.scroll_timer.start)
        cl.addWidget(self.chat_log, 1)
        self.chat_line = QLineEdit()
        self.chat_line.setPlaceholderText("Type to JazAI...")
        self.chat_line.returnPressed.connect(self.send)
        cl.addWidget(self.chat_line)
        self.chat_body = [self.chat_log, self.chat_line]
        self.chat_open = True
        self.chat.setFixedWidth(380)
        self.picker.raise_()
        self.explore.raise_()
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
        # Wrapped text needs more height than sizeHint() says, so ask for the height at this width.
        picker_h = max(layout.sizeHint().height(), layout.minimumSize().height(), layout.totalHeightForWidth(250)) + 4
        self.picker.setGeometry(14, 14, 250, picker_h)
        top = 14 + picker_h + 10
        if self.explore_collapsed:
            explore_h = self.explore.layout().sizeHint().height() + 4
        else:
            explore_h = max(240, self.height() - top - 14)
        self.explore.setGeometry(14, top, 250, explore_h)

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def toggle_chat(self):
        self.chat_open = not self.chat_open
        for w in self.chat_body:
            w.setVisible(self.chat_open)
        self.hide_button.setText("Minimize" if self.chat_open else "Show chat")
        self.resizeEvent(None)
        self.view.update()

    def _scroll_chat(self):
        bar = self.chat_log.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send(self):
        text = self.chat_line.text().strip()
        if text and self.submit(text) is not False:    # False: JazAI is busy, so the text stays here
            self.chat_line.clear()

    # ---- loading
    def reload(self, *_):
        if self.loading:
            self.reload_again = self.reload_again or self.picked != self.loading_banks
            return
        self.loading = True
        self.loading_banks = set(self.picked)
        self.status.setText("Reading memories...")
        wanted = list(self.picked)
        base = self.base_url
        here, settle = self.current_bank, self.view.layout_task(self.current_bank)

        def work(_progress=None):
            banks = brain_graph.list_banks(base)
            graphs = {}
            for bank_id in wanted:
                if any(b["id"] == bank_id for b in banks):
                    graphs[bank_id] = brain_graph.fetch_graph(bank_id, base)
            ordered = [graphs[b] for b in [here] + sorted(set(wanted) - {here}) if b in graphs]
            merged = brain_graph.merge_graphs(ordered) if ordered else None
            return banks, merged, settle(merged) if merged else None

        self.run_task(work, self._loaded, self._failed)

    def _loaded(self, result):
        self.loading = False
        banks, merged, positions = result
        self.available = banks
        self._build_boxes()
        if self.reload_again:           # other brains were ticked while this was being read
            self.reload_again = False
            self.reload()
            return
        if merged is None:
            self.view.set_graph({"nodes": [], "edges": [], "banks": []}, self.current_bank)
            self.refresh_explore()
            self.status.setText("This brain has no memories yet.")
            return
        tab = self.tabs.currentIndex()
        self.view.set_graph(merged, self.current_bank, positions)
        self.tabs.setCurrentIndex(tab)          # putting the inspector up to date does not switch to it
        self.refresh_explore()
        cross = sum(1 for e in merged["edges"] if e["type"] in ("same", "shared"))
        text = "%d memories" % len(merged["nodes"])
        if len(merged["banks"]) > 1:
            text += ", %d links between brains" % cross
        self.status.setText(text + ". Drag to rotate, scroll to zoom, right-drag to move, double-click to reset, shift-click a second memory to trace a path.")

    def _failed(self, error):
        self.loading = False
        self.reload_again = False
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
        self.copy_button.setEnabled(self.retain is not None and bool(self.other_brains()))

    # ---- copy memories from another brain into this one (always asks first)
    def other_brains(self):
        return [b for b in self.available if b["id"] != self.current_bank and b["count"] > 0]

    def open_copy(self, *_):
        if self.retain is None:
            return
        others = self.other_brains()
        if not others:
            self.status.setText("There is no other brain with memories to copy from.")
            return
        if len(others) == 1:
            chosen = others[0]
        else:
            names = ["%s (%d)" % (b["name"], b["count"]) for b in others]
            name, ok = QInputDialog.getItem(self, "Copy memories", "Copy from which brain?", names, 0, False)
            if not ok:
                return
            chosen = others[names.index(name)]
        self.status.setText("Reading %s..." % chosen["name"])
        base, here = self.base_url, self.current_bank

        def work(_progress=None):
            return chosen, brain_copy.candidates(brain_copy.read_brain(chosen["id"], base), brain_copy.read_brain(here, base))

        self.run_task(work, self._copy_loaded, self._copy_failed)

    def _copy_loaded(self, result):
        source, items = result
        self.status.setText("")
        if not items:
            self.status.setText("That brain has no memories to copy.")
            return
        dialog = CopyDialog(source["name"], items, self)
        try:
            if dialog.exec() != QDialog.Accepted:
                return
            chosen = dialog.ticked()
        finally:
            dialog.deleteLater()        # it belongs to this page, so it would stay in memory until JazAI closes
        if chosen and self.confirm_copy(source["name"], len(chosen)):
            self.start_copy(source, chosen)

    def confirm_copy(self, source_name, count):
        """The last question before anything is written. Replaced in tests."""
        words = "%d memory" % count if count == 1 else "%d memories" % count
        answer = QMessageBox.question(
            self, "Copy memories?",
            "Add copies of %s from \"%s\" to this brain?\n\nThe other brain is not changed. Copies are added to "
            "this brain and stay here until you remove them in Hindsight." % (words, source_name),
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        return answer == QMessageBox.Yes

    def start_copy(self, source, chosen):
        if self.retain is None:
            return
        self.status.setText("Copying %d memories..." % len(chosen))
        retain, here, name = self.retain, self.current_bank, source["name"]

        def work(_progress=None):
            return brain_copy.copy_memories(retain, here, source["id"], chosen, name)

        self.run_task(work, self._copy_done, self._copy_failed)

    def _copy_done(self, result):
        self.status.setText(brain_copy.summary(result))
        self.reload()

    def _copy_failed(self, error):
        self.status.setText("Could not copy: %s" % str(error)[:160])

    def _toggle(self, bank_id, on):
        (self.picked.add if on else self.picked.discard)(bank_id)
        self.picked.add(self.current_bank)
        self.reload()

    # ---- explore panel: Find / Filter / Inspect
    def build_explore(self):
        self.explore = QFrame(self)
        self.explore.setObjectName("panel")
        outer = QVBoxLayout(self.explore)
        outer.setContentsMargins(8, 6, 8, 8)
        head_row = QHBoxLayout()
        title = QLabel("Explore")
        title.setStyleSheet("font-weight: bold;")
        head_row.addWidget(title)
        head_row.addStretch(1)
        self.explore_toggle = self._minimize_button(self.toggle_explore)
        head_row.addWidget(self.explore_toggle)
        outer.addLayout(head_row)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)

        find = QWidget()
        fl = QVBoxLayout(find)
        fl.setContentsMargins(0, 8, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the brain...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search_changed)
        self.search.returnPressed.connect(self._search_enter)
        self.search_info = QLabel("")
        self.search_info.setStyleSheet("color: #8b93a7; font-size: 12px;")
        self.hub_list = self._list()
        self.hub_list.itemClicked.connect(self._item_clicked)
        fl.addWidget(self.search)
        fl.addWidget(self.search_info)
        fl.addWidget(QLabel("Top hubs (most linked)"))
        fl.addWidget(self.hub_list, 1)
        self.tabs.addTab(find, "Find")

        flt = QWidget()
        gl = QVBoxLayout(flt)
        gl.setContentsMargins(0, 8, 0, 0)
        gl.addWidget(QLabel("Kinds of memory"))
        self.fact_layout = QVBoxLayout()
        gl.addLayout(self.fact_layout)
        gl.addWidget(QLabel("Links"))
        self.link_boxes = {}
        for kind, label in (("semantic", "Similar meaning"), ("entity", "Same person or thing")):
            box = QCheckBox(label)
            box.setChecked(True)
            box.toggled.connect(self._links_changed)
            self.link_boxes[kind] = box
            gl.addWidget(box)
        gl.addWidget(QLabel("Forces"))
        self.repel_slider = self._slider("Repel", gl)
        self.length_slider = self._slider("Link length", gl)
        self.force_timer = QTimer(self)
        self.force_timer.setSingleShot(True)
        self.force_timer.setInterval(300)
        self.force_timer.timeout.connect(self._apply_forces)
        reset = QPushButton("Reset forces")
        reset.clicked.connect(self._reset_forces)
        gl.addWidget(reset)
        gl.addStretch(1)
        self.tabs.addTab(flt, "Filter")

        ins = QWidget()
        il = QVBoxLayout(ins)
        il.setContentsMargins(0, 8, 0, 0)
        self.inspector = QTextEdit()
        self.inspector.setReadOnly(True)
        self.inspector.setPlaceholderText("Click a memory to read it here. Shift-click a second one to trace the path between them.")
        self.path_label = QLabel("")
        self.path_label.setWordWrap(True)
        self.path_label.setStyleSheet("color: #ffd166; font-size: 12px;")
        self.neighbor_list = self._list()
        self.neighbor_list.itemClicked.connect(self._item_clicked)
        il.addWidget(self.inspector, 2)
        il.addWidget(self.path_label)
        il.addWidget(QLabel("Connected to"))
        il.addWidget(self.neighbor_list, 1)
        self.tabs.addTab(ins, "Inspect")

    def _list(self):
        widget = QListWidget()
        widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        widget.setTextElideMode(Qt.ElideRight)
        widget.setWordWrap(False)
        return widget

    def _minimize_button(self, slot):
        button = MinimizeButton()
        button.clicked.connect(slot)
        return button

    def toggle_picker(self):
        self.picker_collapsed = not self.picker_collapsed
        self.picker_body.setVisible(not self.picker_collapsed)
        self.picker_toggle.set_collapsed(self.picker_collapsed)
        self.fit_picker()
        QTimer.singleShot(0, self.fit_picker)

    def toggle_explore(self):
        self.explore_collapsed = not self.explore_collapsed
        self.tabs.setVisible(not self.explore_collapsed)
        self.explore_toggle.set_collapsed(self.explore_collapsed)
        self.fit_picker()
        QTimer.singleShot(0, self.fit_picker)

    def _slider(self, name, layout):
        row = QHBoxLayout()
        label = QLabel(name)
        label.setFixedWidth(78)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(4, 25)
        slider.setValue(10)
        slider.valueChanged.connect(lambda _v: self.force_timer.start())
        row.addWidget(label)
        row.addWidget(slider)
        layout.addLayout(row)
        return slider

    def refresh_explore(self):
        counts, colors = {}, {}
        for node in self.view.nodes:
            fact = node.get("fact", "memory")
            counts[fact] = counts.get(fact, 0) + 1
            colors.setdefault(fact, node["color"])
        while self.fact_layout.count():
            item = self.fact_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.fact_boxes = {}
        single = len(self.view.banks) <= 1
        for fact in sorted(counts):
            box = QCheckBox("%s  (%d)" % (fact.capitalize(), counts[fact]))
            box.setChecked(fact not in self.hidden_facts)
            if single and colors.get(fact):
                box.setStyleSheet("QCheckBox { color: %s; }" % colors[fact])
            box.toggled.connect(self._facts_changed)
            self.fact_boxes[fact] = box
            self.fact_layout.addWidget(box)
        self.view.set_hidden_facts(self.hidden_facts & set(counts))
        self.refresh_hubs()
        self._search_changed(self.search.text())

    def refresh_hubs(self):
        self.hub_list.clear()
        for key, label, degree in self.view.hubs():
            item = QListWidgetItem("%d  \u00b7  %s" % (degree, label))
            item.setToolTip(label)
            item.setData(Qt.UserRole, key)
            self.hub_list.addItem(item)

    def _facts_changed(self, _on=False):
        self.hidden_facts = {f for f, box in self.fact_boxes.items() if not box.isChecked()}
        self.view.set_hidden_facts(self.hidden_facts)
        self.refresh_hubs()
        self._search_changed(self.search.text())

    def _links_changed(self, _on=False):
        self.view.set_hidden_links({k for k, box in self.link_boxes.items() if not box.isChecked()})

    def _search_changed(self, text):
        self.view.set_query(text)
        if not text.strip():
            self.search_info.setText("")
        else:
            count = len(self.view.match or ())
            self.search_info.setText("%d memor%s match. Press Enter to jump to the best one." % (count, "y" if count == 1 else "ies"))

    def _search_enter(self):
        key = self.view.first_match()
        if key:
            self.view.focus_node(key)

    def _item_clicked(self, item):
        key = item.data(Qt.UserRole)
        if key:
            self.view.focus_node(key)

    def _selection(self, key):
        node = self.view.by_key.get(key)
        self.path_label.setText("")
        self.neighbor_list.clear()
        if node is None:
            self.inspector.clear()
            return
        parts = ["<p>%s</p>" % html.escape(node["text"] or node["label"]).replace("\n", "<br>")]
        facts = []
        if node.get("fact"):
            facts.append("Kind: " + html.escape(node["fact"]))
        if node["date"]:
            facts.append("Date: " + html.escape(node["date"][:10]))
        if node["context"]:
            facts.append("Context: " + html.escape(node["context"]))
        if node["entities"]:
            facts.append("About: " + html.escape(", ".join(node["entities"][:8])))
        if len(self.view.banks) > 1:
            facts.append("Brain: " + html.escape(node["bank"]))
        facts.append("Links: %d" % self.view.degree.get(key, 0))
        parts.append("<p style='color:#8b93a7'>" + "<br>".join(facts) + "</p>")
        self.inspector.setHtml("".join(parts))
        for other in self.view.visible_neighbors(key):
            item = QListWidgetItem(self.view.by_key[other]["label"])
            item.setToolTip(self.view.by_key[other]["label"])
            item.setData(Qt.UserRole, other)
            self.neighbor_list.addItem(item)
        self.tabs.setCurrentIndex(2)

    def _path(self, path):
        self.tabs.setCurrentIndex(2)
        if not path:
            self.path_label.setText("No path between them with what is shown now. Try showing more kinds of links.")
            return
        names = [self.view.by_key[k]["label"][:28] for k in path if k in self.view.by_key]
        self.path_label.setText("Path, %d step%s: %s" % (len(path) - 1, "" if len(path) == 2 else "s", "  >  ".join(names)))

    def _apply_forces(self):
        self.view.set_forces(self.repel_slider.value() / 10.0, self.length_slider.value() / 10.0)

    def _reset_forces(self):
        for slider in (self.repel_slider, self.length_slider):
            slider.blockSignals(True)
            slider.setValue(10)
            slider.blockSignals(False)
        self._apply_forces()
