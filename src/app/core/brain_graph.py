"""Reads Hindsight's memory graph and prepares it for the Brain window.

Everything here is read-only: it only issues GET requests to the local Hindsight
service. Several brains (banks) can be combined into one view; combining never
changes any brain. Cross-brain links are drawn only where two brains hold the same
memory text or mention the same entity.
"""
from __future__ import annotations

import json
import math
import random
import re

import requests

DEFAULT_URL = "http://127.0.0.1:8888"
BANK_COLORS = ["#42a5f5", "#ff9f43", "#6fdc8c", "#c792ea", "#ff6b81", "#ffd166"]
LINK_COLORS = {"temporal": "#7a8499", "semantic": "#4cc9f0", "entity": "#ff69b4", "same": "#ffd700", "shared": "#ffd700"}
# How strongly each kind of link pulls its two memories together on the map.
LINK_PULL = {"temporal": 0.2, "semantic": 1.0, "entity": 0.8, "same": 1.6, "shared": 0.9}
_BANK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _get(base_url, path, timeout=60, params=None):
    response = requests.get(base_url.rstrip("/") + path, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def list_banks(base_url=DEFAULT_URL, timeout=20):
    """Return [{"id", "name", "count"}] for every brain Hindsight holds."""
    data = _get(base_url, "/v1/default/banks", timeout)
    banks = []
    for item in data.get("banks", []) or []:
        bank_id = item.get("bank_id")
        if not isinstance(bank_id, str) or not _BANK_ID.match(bank_id):
            continue
        name = item.get("display_alias") or item.get("name") or bank_id
        banks.append({"id": bank_id, "name": str(name), "count": int(item.get("fact_count") or 0)})
    return banks


def fetch_graph(bank_id, base_url=DEFAULT_URL, limit=300, timeout=90):
    if not _BANK_ID.match(bank_id or ""):
        raise ValueError("Not a valid brain id.")
    raw = _get(base_url, "/v1/default/banks/%s/graph" % bank_id, timeout, {"limit": int(limit)})
    return normalize_graph(bank_id, raw)


def _entities(value):
    """Entity names from whatever form Hindsight used (a list, a JSON list, or comma text)."""
    if isinstance(value, list):
        items = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            parsed = json.loads(text)
            items = parsed if isinstance(parsed, list) else [text]
        except ValueError:
            items = text.split(",")
    else:
        items = []
    names = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("name") or item.get("text") or ""
        name = str(item).strip().strip("'\"[]").strip()
        if name and name.lower() not in ("none", "null") and name not in names:
            names.append(name)
    return names


def _title(value):
    """Short name for a memory: the text up to the first " | " (what follows is dates and people)."""
    value = " ".join(str(value or "").split())
    head = value.split(" | ")[0].strip() or value
    return head[:80]


def normalize_graph(bank_id, raw):
    """Turn Hindsight's {"nodes": [{"data": ...}], "edges": [...]} into plain dicts.

    Node keys are "<bank>:<id>" so several brains can live in one picture.
    Self-links and duplicate links are dropped."""
    facts, tags = {}, {}
    for row in (raw or {}).get("table_rows", []) or []:
        if isinstance(row, dict) and row.get("id") and row.get("fact_type"):
            facts[row["id"]] = str(row["fact_type"])
        if isinstance(row, dict) and row.get("id") and isinstance(row.get("tags"), list):
            tags[row["id"]] = [str(tag) for tag in row["tags"]]
    nodes, seen = [], set()
    for entry in (raw or {}).get("nodes", []) or []:
        data = entry.get("data", entry) if isinstance(entry, dict) else {}
        node_id = data.get("id")
        if not node_id or node_id in seen:
            continue
        seen.add(node_id)
        text = str(data.get("text") or data.get("label") or "")
        nodes.append({
            "key": "%s:%s" % (bank_id, node_id), "bank": bank_id, "id": node_id,
            "label": _title(data.get("label") or text), "text": text,
            "context": str(data.get("context") or ""), "date": str(data.get("date") or ""),
            "entities": _entities(data.get("entities")), "color": str(data.get("color") or ""),
            "fact": str(data.get("fact_type") or facts.get(node_id) or "memory"),
            "tags": tags.get(node_id, []),
        })
    edges, pairs = [], set()
    for entry in (raw or {}).get("edges", []) or []:
        data = entry.get("data", entry) if isinstance(entry, dict) else {}
        a, b = data.get("source"), data.get("target")
        if a == b or a not in seen or b not in seen:
            continue
        kind = str(data.get("linkType") or data.get("type") or "semantic")
        pair = (min(a, b), max(a, b), kind)
        if pair in pairs:
            continue
        pairs.add(pair)
        try:
            weight = float(data.get("weight") or 1.0)
        except (TypeError, ValueError):
            weight = 1.0
        edges.append({"a": "%s:%s" % (bank_id, a), "b": "%s:%s" % (bank_id, b), "type": kind,
                      "weight": weight, "color": str(data.get("color") or LINK_COLORS.get(kind, "#7a8499"))})
    total = (raw or {}).get("total_units")
    return {"bank": bank_id, "nodes": nodes, "edges": edges, "total": total if isinstance(total, int) else len(nodes)}


def _norm_text(text):
    return re.sub(r"\s+", " ", text.strip().lower())


def merge_graphs(graphs, max_cross=300):
    """Combine graphs into one picture (read-only). Returns {"nodes", "edges", "banks"}.

    Adds a "same" link between identical memories in different brains and a "shared"
    link between memories in different brains that mention the same entity."""
    nodes, edges, banks = [], [], []
    for graph in graphs:
        banks.append(graph["bank"])
        nodes.extend(graph["nodes"])
        edges.extend(graph["edges"])
    cross = 0
    if len(banks) > 1:
        by_text, by_entity, linked = {}, {}, set()

        def add(a, b, kind):
            nonlocal cross
            pair = (min(a["key"], b["key"]), max(a["key"], b["key"]))
            if cross >= max_cross or a["bank"] == b["bank"] or pair in linked:
                return
            linked.add(pair)
            cross += 1
            edges.append({"a": a["key"], "b": b["key"], "type": kind, "weight": 1.0, "color": LINK_COLORS[kind]})

        def link(table, name, node, kind):
            # Only looks at other brains, and stops once there are enough links to draw:
            # comparing every pair can take many seconds.
            brains = table.setdefault(name, {})
            for bank, others in brains.items():
                if bank == node["bank"]:
                    continue
                for other in others:
                    if cross >= max_cross:
                        break
                    add(other, node, kind)
            brains.setdefault(node["bank"], []).append(node)

        for node in nodes:
            text = _norm_text(node["text"])
            if text:
                link(by_text, text, node, "same")
        for node in nodes:
            for name in node["entities"]:
                link(by_entity, name.lower(), node, "shared")
    return {"nodes": nodes, "edges": edges, "banks": banks}


class ForceLayout:
    """Small force-directed layout in 3D, pure Python (no numpy needed).

    Repulsion only looks at nearby memories (a 3D grid), so a few hundred memories
    stay smooth. Call step() repeatedly; alpha falls towards 0 as it settles.
    Positions are (x, y, z)."""

    def __init__(self, nodes, edges, previous=None, seed=7, repel=1.0, length=1.0):
        rng = random.Random(seed)
        self.keys = [n["key"] for n in nodes]
        self.index = {k: i for i, k in enumerate(self.keys)}
        count = max(1, len(self.keys))
        self.k = 60.0 * max(0.2, min(4.0, length))
        self.repel = max(0.1, min(5.0, repel))
        banks = sorted({n["bank"] for n in nodes})
        spread = self.k * count ** (1 / 3) * 1.2
        self.x, self.y, self.z = [], [], []
        for n in nodes:
            prev = previous.get(n["key"]) if previous else None
            if prev is not None:
                px, py, pz = (tuple(prev) + (0.0,))[:3] if len(prev) == 2 else prev
            else:
                angle = 2 * math.pi * banks.index(n["bank"]) / max(1, len(banks))
                cx = math.cos(angle) * spread * 0.6 if len(banks) > 1 else 0.0
                cz = math.sin(angle) * spread * 0.6 if len(banks) > 1 else 0.0
                px = cx + rng.uniform(-spread, spread) * 0.5
                py = rng.uniform(-spread, spread) * 0.5
                pz = cz + rng.uniform(-spread, spread) * 0.5
            self.x.append(px); self.y.append(py); self.z.append(pz)
        self.links = []
        self.degree = [0] * len(self.keys)
        for e in edges:
            i, j = self.index.get(e["a"]), self.index.get(e["b"])
            if i is None or j is None or i == j:
                continue
            self.links.append((i, j, LINK_PULL.get(e["type"], 0.8) * max(0.2, min(2.0, e["weight"]))))
            self.degree[i] += 1
            self.degree[j] += 1
        self.alpha = 0.3 if previous else 1.0

    def step(self):
        n = len(self.keys)
        if n == 0 or self.alpha < 0.02:
            self.alpha = 0.0 if n == 0 else self.alpha
            return False
        k = self.k
        cell = k * 2.5
        x, y, z = self.x, self.y, self.z
        grid = {}
        for i in range(n):
            grid.setdefault((int(x[i] // cell), int(y[i] // cell), int(z[i] // cell)), []).append(i)
        dx, dy, dz = [0.0] * n, [0.0] * n, [0.0] * n
        offsets = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
        for (gx, gy, gz), members in grid.items():
            near = []
            for ox, oy, oz in offsets:
                near.extend(grid.get((gx + ox, gy + oy, gz + oz), ()))
            for i in members:
                for j in near:
                    if j <= i:
                        continue
                    vx, vy, vz = x[i] - x[j], y[i] - y[j], z[i] - z[j]
                    d2 = vx * vx + vy * vy + vz * vz
                    if d2 > cell * cell:
                        continue
                    if d2 < 0.01:
                        vx, vy, vz, d2 = random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1), 1.0
                    force = self.repel * k * k / d2
                    dx[i] += vx * force; dy[i] += vy * force; dz[i] += vz * force
                    dx[j] -= vx * force; dy[j] -= vy * force; dz[j] -= vz * force
        for i, j, pull in self.links:
            vx, vy, vz = x[i] - x[j], y[i] - y[j], z[i] - z[j]
            d = math.sqrt(vx * vx + vy * vy + vz * vz) or 0.1
            force = pull * d / k
            dx[i] -= vx * force; dy[i] -= vy * force; dz[i] -= vz * force
            dx[j] += vx * force; dy[j] += vy * force; dz[j] += vz * force
        limit = k * 0.6 * self.alpha + 0.5
        for i in range(n):
            dx[i] -= x[i] * 0.01; dy[i] -= y[i] * 0.01; dz[i] -= z[i] * 0.01  # gentle pull to the middle
            d = math.sqrt(dx[i] * dx[i] + dy[i] * dy[i] + dz[i] * dz[i]) or 0.001
            move = min(d, limit)
            x[i] += dx[i] / d * move
            y[i] += dy[i] / d * move
            z[i] += dz[i] / d * move
        self.alpha *= 0.97
        return True

    def settle(self, iterations=120):
        for _ in range(iterations):
            if not self.step():
                break

    def positions(self):
        return {k: (self.x[i], self.y[i], self.z[i]) for k, i in self.index.items()}
