#!/usr/bin/env python3
"""Turns the SVG drawings in art/ into firmware/JazAI_Companion/art.h.

    python tools/make_art.py            write art.h
    python tools/make_art.py --check    fail if art.h is out of date

One SVG file is one animation. <g class="frame" data-ms="..."> groups are its key pictures, and every frame must
hold the same shapes (by id), in the same order. An optional <g class="voice"> holds how some shapes look at full
loudness. data-blink="1" makes a shape blink. See art/README.md.
"""
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "art"
OUT = ROOT / "firmware" / "JazAI_Companion" / "art.h"
ORDER = ["idle", "listening", "thinking", "speaking", "sleepy", "happy", "wake"]
POINTS = 48          # every outline becomes this many points, so that any two can flow into each other
MID = 233.0          # the middle of the 466 x 466 drawing
UNIT = 4             # stored in quarter pixels


class ArtError(ValueError):
    pass


def _mul(a, b):
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3],
            a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def transform(text):
    m = (1, 0, 0, 1, 0, 0)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.split(r"[\s,]+", args.strip())]
        if name == "translate":
            n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            n = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "matrix":
            n = tuple(v)
        elif name == "rotate":
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            px, py = (v[1], v[2]) if len(v) > 2 else (0, 0)
            n = (c, s, -s, c, px - c * px + s * py, py - s * px - c * py)
        else:
            raise ArtError("transform '%s' is not supported" % name)
        m = _mul(m, n)
    return m


def path_points(d):
    """The outline of a path as many short straight pieces."""
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d)
    out, i, cmd = [], 0, None
    cur = start = (0.0, 0.0)
    last_c = last_q = None
    need = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "Z": 0}
    closed = False
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd.upper() not in need:
                raise ArtError("path command '%s' is not supported (turn arcs into curves first)" % cmd)
        elif cmd is None or cmd.upper() == "Z":
            raise ArtError("the path is not readable")
        up = cmd.upper()
        if up == "Z":
            cur, closed = start, True
            continue
        if closed or (up == "M" and out):
            raise ArtError("one shape must be one outline: split it into separate paths")
        v = [float(x) for x in tokens[i:i + need[up]]]
        i += need[up]
        ox, oy = cur if cmd.islower() else (0.0, 0.0)
        c2 = q = None
        if up == "H":
            end = (v[0] + ox, cur[1])
        elif up == "V":
            end = (cur[0], v[0] + oy)
        else:
            pts = [(v[k] + ox, v[k + 1] + oy) for k in range(0, len(v), 2)]
            end = pts[-1]
        if up == "M":
            start = end
            out.append(end)
            cmd = "l" if cmd == "m" else "L"
        elif up in "LHV":
            out.append(end)
        else:
            mirror = lambda p: (2 * cur[0] - p[0], 2 * cur[1] - p[1]) if p else cur
            if up in "CS":
                c1 = pts[0] if up == "C" else mirror(last_c)
                c2 = pts[-2]
                ctrl = [cur, c1, c2, end]
            else:
                q = pts[0] if up == "Q" else mirror(last_q)
                ctrl = [cur, q, end]
            for k in range(1, 13):
                t, p = k / 12.0, ctrl
                while len(p) > 1:
                    p = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(p, p[1:])]
                out.append(p[0])
        cur, last_c, last_q = end, c2, q
    if len(out) < 3:
        raise ArtError("a shape needs an area")
    return out


def resample(pts, n=POINTS):
    loop = pts + [pts[0]]
    lengths = [math.dist(a, b) for a, b in zip(loop, loop[1:])]
    total = sum(lengths)
    if total <= 0:
        return [pts[0]] * n
    out, k, done = [], 0, 0.0
    for i in range(n):
        want = total * i / n
        while done + lengths[k] < want:
            done += lengths[k]
            k += 1
        f = (want - done) / lengths[k] if lengths[k] else 0
        a, b = loop[k], loop[k + 1]
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    return out


def rgb565(text):
    m = re.fullmatch(r"#([0-9A-Fa-f]{6})", (text or "").strip())
    if not m:
        raise ArtError("colours are written #RRGGBB, not %r" % text)
    v = int(m.group(1), 16)
    return ((v >> 16 & 0xF8) << 8) | ((v >> 8 & 0xFC) << 3) | (v & 0xFF) >> 3


def _style(el, name):
    m = re.search(r"(?:^|;)\s*%s\s*:\s*([^;]+)" % name, el.get("style", ""))
    return m.group(1).strip() if m else el.get(name)


def shapes_of(group, base):
    found = []

    def walk(el, matrix, fill):
        matrix = _mul(matrix, transform(el.get("transform")))
        fill = _style(el, "fill") or fill
        tag = el.tag.split("}")[-1]
        if tag == "g":
            for child in el:
                walk(child, matrix, fill)
            return
        if tag != "path":
            raise ArtError("only paths are drawn: convert <%s> to a path" % tag)
        pts = [(matrix[0] * x + matrix[2] * y + matrix[4], matrix[1] * x + matrix[3] * y + matrix[5])
               for x, y in path_points(el.get("d", ""))]
        ints = []
        for x, y in resample(pts):
            for c in (x, y):
                v = int(round((c - MID) * UNIT))
                if not -32000 < v < 32000:
                    raise ArtError("a shape is far outside the drawing")
                ints.append(v)
        found.append({"id": el.get("id", ""), "color": rgb565(fill), "blink": el.get("data-blink") == "1", "points": ints})

    walk(group, base, None)
    return found


def read(path):
    root = ET.parse(path).getroot()
    box = [float(x) for x in root.get("viewBox", "").split()]
    if box != [0, 0, 466, 466]:
        raise ArtError("the drawing must use viewBox=\"0 0 466 466\"")
    frames, voice = [], {}
    for g in root:
        if g.get("class") == "frame":
            frames.append((int(g.get("data-ms", "0")), shapes_of(g, (1, 0, 0, 1, 0, 0))))
        elif g.get("class") == "voice":
            voice = {s["id"]: s["points"] for s in shapes_of(g, (1, 0, 0, 1, 0, 0))}
    loop = int(root.get("data-loop-ms", "0"))
    if not frames:
        raise ArtError("there is no <g class=\"frame\">")
    times = [t for t, _ in frames]
    if times[0] != 0 or times != sorted(set(times)) or not times[-1] < loop < 65536:
        raise ArtError("frame times start at 0, go up, and end before data-loop-ms")
    ids = [s["id"] for s in frames[0][1]]
    if len(set(ids)) != len(ids) or "" in ids:
        raise ArtError("every shape needs its own id")
    for at, shapes in frames:
        if [s["id"] for s in shapes] != ids:
            raise ArtError("the frame at %d ms does not hold the same shapes as the first one" % at)
    if set(voice) - set(ids):
        raise ArtError("the voice picture has a shape the frames do not have")
    return {"loop": loop, "times": times, "ring": rgb565(root.get("data-ring")),
            "shapes": [{"id": i, "color": frames[0][1][n]["color"], "blink": frames[0][1][n]["blink"],
                        "voice": voice.get(i), "points": [v for _, s in frames for v in s[n]["points"]]}
                       for n, i in enumerate(ids)]}


def header(art=ART):
    lines = ["#pragma once", "// Made by tools/make_art.py from the drawings in art/. Do not edit: change the SVG files and run it again.",
             "#include \"art_types.h\"", "", "#define ART_POINTS %d" % POINTS, "#define ART_UNIT %d" % UNIT, ""]

    def numbers(name, kind, values):
        lines.append("static const %s %s[] = {" % (kind, name))
        for i in range(0, len(values), 24):
            lines.append("  " + ",".join(str(v) for v in values[i:i + 24]) + ",")
        lines.append("};")

    table = []
    for name in ORDER:
        try:
            a = read(art / (name + ".svg"))
        except (ArtError, ET.ParseError, OSError) as exc:
            raise ArtError("%s.svg: %s" % (name, exc)) from None
        shapes = []
        for n, s in enumerate(a["shapes"]):
            key = "art_%s_%d" % (name, n)
            numbers(key, "int16_t", s["points"])
            voice = "nullptr"
            if s["voice"]:
                voice = key + "_v"
                numbers(voice, "int16_t", s["voice"])
            shapes.append("  {0x%04X, %d, %s, %s},   // %s" % (s["color"], s["blink"], key, voice, re.sub(r"[^\w-]", "", s["id"])))
        numbers("art_%s_ms" % name, "uint16_t", a["times"])
        lines.append("static const ArtShape art_%s_shapes[] = {" % name)
        lines.extend(shapes)
        lines.append("};")
        table.append("  {\"%s\", %d, 0x%04X, %d, art_%s_ms, %d, art_%s_shapes}," %
                     (name, a["loop"], a["ring"], len(a["times"]), name, len(a["shapes"]), name))
    lines += ["", "// In the same order as enum Look in rig.h.", "static const ArtAnim ART[] = {"] + table + ["};",
              "static const int ART_COUNT = sizeof(ART) / sizeof(ART[0]);", ""]
    return "\n".join(lines)


def main(argv):
    try:
        text = header()
    except ArtError as exc:
        print(exc)
        return 1
    if "--check" in argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("art.h is out of date: run python tools/make_art.py")
            return 1
        print("art.h is up to date.")
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print("Wrote %s (%d KB of source)." % (OUT, len(text) // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
