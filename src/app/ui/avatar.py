"""Your own avatar in place of the orb: a picture you import, or a face you put together here.

Kept in an "avatar" folder beside sprite.json. It never leaves this computer. With no avatar chosen the orb is drawn
as before.
"""
import json
import math
import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QImage, QImageReader, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient)

from app.ui import sprite

KINDS = ("orb", "picture", "made")
FRAMES = {"circle": "Circle", "rounded": "Rounded square", "none": "No frame"}
SHAPES = {"circle": "Circle", "rounded": "Rounded square", "hexagon": "Hexagon"}
EYES = {"round": "Round", "bar": "Bars", "visor": "Visor"}
MOUTHS = {"smile": "Smile", "line": "Line", "wave": "Sound wave"}
TOPPERS = {"none": "Nothing", "antenna": "Antenna", "halo": "Halo"}
MADE = {"shape": "rounded", "color": "#3b4a6b", "eyes": "round", "eye_color": "#8be9fd", "mouth": "smile", "topper": "antenna"}
MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 4096
KEEP_SIDE = 512
MAX_FRAMES = 120
MAX_ANIMATION_PIXELS = 120_000_000     # all frames as decoded: more would freeze the window for seconds
FORMATS = ("png", "jpg", "jpeg", "bmp", "webp", "gif")
_cache = None       # (settings, frames); frames = [(milliseconds, QImage), ...]


def folder():
    return sprite.settings_file().parent / "avatar"


def _clean(data):
    data = data if isinstance(data, dict) else {}
    made = data.get("made") if isinstance(data.get("made"), dict) else {}
    out = dict(MADE)
    for key, choices in (("shape", SHAPES), ("eyes", EYES), ("mouth", MOUTHS), ("topper", TOPPERS)):
        if isinstance(made.get(key), str) and made[key] in choices:
            out[key] = made[key]
    for key in ("color", "eye_color"):
        if isinstance(made.get(key), str) and QColor(made[key]).isValid():
            out[key] = QColor(made[key]).name()
    picture = data.get("picture")
    if picture not in ("picture.png", "picture.gif"):          # only the copy kept here is ever opened
        picture = None
    kind = data.get("kind") if data.get("kind") in KINDS else "orb"
    frame = data.get("frame") if isinstance(data.get("frame"), str) and data["frame"] in FRAMES else "circle"
    return {"kind": kind, "frame": frame, "picture": picture, "made": out}


def settings():
    try:
        return _clean(json.loads((folder() / "avatar.json").read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return _clean({})


def save(data):
    global _cache
    data = _clean(data)
    path = folder() / "avatar.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp, path)
    _cache = None
    return data


def reload():
    global _cache
    _cache = None


def read_picture(path):
    """Frames of a picture file, scaled down. Raises ValueError with words for the person."""
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("That file is larger than 8 MB. Pick a smaller picture.")
    except OSError:
        raise ValueError("That file could not be opened.")
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    kind = bytes(reader.format()).decode("ascii", "replace").lower()
    size = reader.size()
    if kind not in FORMATS or not size.isValid():
        raise ValueError("That is not a picture JazAI can use. Use PNG, JPG, GIF, BMP or WebP.")
    if size.width() > MAX_SIDE or size.height() > MAX_SIDE:
        raise ValueError("That picture is wider or taller than %d pixels. Make it smaller first." % MAX_SIDE)
    if kind == "gif" and size.width() * size.height() * min(reader.imageCount(), MAX_FRAMES) > MAX_ANIMATION_PIXELS:
        raise ValueError("That animation is too big to play smoothly. Make it smaller or shorter first.")
    side = KEEP_SIDE if kind != "gif" else 256
    reader.setAutoTransform(True)                # phone photos say which way up they are
    frames = []
    while len(frames) < MAX_FRAMES:
        image = reader.read()
        if image.isNull():
            break
        delay = reader.nextImageDelay()
        if max(image.width(), image.height()) > side:
            image = image.scaled(QSize(side, side), Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        frames.append((delay if delay > 0 else 100, image))
        if kind != "gif" or not reader.supportsAnimation():    # only a GIF is kept animated
            break
    if not frames:
        raise ValueError("That picture is damaged and could not be read.")
    return kind, frames


def import_picture(path, frame="circle"):
    """Keep a copy of the picture and use it. A still picture is saved afresh, without the camera details."""
    kind, frames = read_picture(path)
    folder().mkdir(parents=True, exist_ok=True)
    name = "picture.gif" if kind == "gif" else "picture.png"
    temp = folder() / (name + ".tmp")
    if kind == "gif":
        temp.write_bytes(Path(path).read_bytes())
    elif not frames[0][1].save(str(temp), "PNG"):
        raise ValueError("The picture could not be saved.")
    os.replace(temp, folder() / name)
    data = settings()
    data.update(kind="picture", picture=name, frame=frame)
    return save(data)


def current():
    """(settings, frames) as drawn now. A missing or damaged picture falls back to the orb."""
    global _cache
    if _cache is None:
        data, frames = settings(), []
        if data["kind"] == "picture":
            try:
                frames = read_picture(folder() / (data["picture"] or "picture.png"))[1]
            except ValueError:
                data["kind"] = "orb"
        _cache = (data, frames)
    return _cache


def active():
    return current()[0]["kind"] != "orb"


def frame_at(frames, t):
    total = sum(delay for delay, _image in frames) / 1000.0
    left = t % total if total > 0 else 0.0
    for delay, image in frames:
        left -= delay / 1000.0
        if left < 0:
            return image
    return frames[-1][1]


def _shape(name, cx, cy, r):
    path = QPainterPath()
    if name == "rounded":
        path.addRoundedRect(QRectF(cx - r, cy - r, 2 * r, 2 * r), r * 0.35, r * 0.35)
    elif name == "hexagon":
        path.addPolygon(QPolygonF([QPointF(cx + r * 1.08 * math.cos(math.radians(a)), cy + r * 1.08 * math.sin(math.radians(a)))
                                   for a in range(-90, 270, 60)]))
        path.closeSubpath()
    else:
        path.addEllipse(QPointF(cx, cy), r, r)
    return path


def _glow(p, cx, cy, r, accent, alpha):
    if alpha <= 0:
        return
    glow = QRadialGradient(QPointF(cx, cy), r * 1.55)
    inner, outer = QColor(accent), QColor(accent)
    inner.setAlpha(int(alpha))
    outer.setAlpha(0)
    glow.setColorAt(0.55, inner)
    glow.setColorAt(1.0, outer)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(cx, cy), r * 1.55, r * 1.55)


def _face(p, cx, cy, r, look, state, t, beat):
    color = QColor(look["color"])
    body = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.35), r * 1.5)
    body.setColorAt(0.0, color.lighter(135))
    body.setColorAt(1.0, color.darker(150))
    eye = QColor(look["eye_color"])
    line = QPen(eye, max(1.5, r * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    if look["topper"] == "antenna":
        p.setPen(line)
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy - r * 1.25))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(eye)
        p.drawEllipse(QPointF(cx, cy - r * 1.3), r * 0.1, r * 0.1)
    p.setPen(QPen(color.darker(160), max(1.0, r * 0.04)))
    p.setBrush(body)
    p.drawPath(_shape(look["shape"], cx, cy, r))
    if look["topper"] == "halo":
        p.setPen(line)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy - r * 1.2), r * 0.5, r * 0.13)
    blink = state == "offline" or 3.9 < t % 4.2 < 4.1
    look_x = r * 0.08 * math.sin(t * 1.5) if state == "thinking" else 0.0
    ey = cy - r * 0.15
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(eye)
    if look["eyes"] == "visor":
        h = r * (0.08 if blink else 0.3)
        p.drawRoundedRect(QRectF(cx - r * 0.62, ey - h / 2, r * 1.24, h), h / 2, h / 2)
        p.setBrush(color.darker(190))
        if not blink:
            p.drawEllipse(QPointF(cx + r * 0.3 * math.sin(t * 1.5), ey), h * 0.3, h * 0.3)
    else:
        for side in (-1, 1):
            ex = cx + side * r * 0.36 + look_x
            if blink:
                p.drawRoundedRect(QRectF(ex - r * 0.14, ey - r * 0.025, r * 0.28, r * 0.05), r * 0.025, r * 0.025)
            elif look["eyes"] == "bar":
                p.drawRoundedRect(QRectF(ex - r * 0.07, ey - r * 0.2, r * 0.14, r * 0.4), r * 0.07, r * 0.07)
            else:
                p.drawEllipse(QPointF(ex, ey), r * 0.14, r * 0.14)
    my = cy + r * 0.42
    p.setPen(line)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if look["mouth"] == "wave":
        level = beat if state == "speaking" else 0.5 if state == "listening" else 0.12
        for i in range(-3, 4):
            h = r * 0.18 * level * (0.4 + abs(math.sin(t * 11 + i * 1.3))) + r * 0.02
            p.drawLine(QPointF(cx + i * r * 0.11, my - h), QPointF(cx + i * r * 0.11, my + h))
    elif state == "speaking":
        p.setBrush(eye)
        p.drawEllipse(QPointF(cx, my), r * 0.18, r * (0.04 + 0.17 * beat))
    elif look["mouth"] == "smile" and state in ("ready", "listening"):
        p.drawArc(QRectF(cx - r * 0.24, my - r * 0.18, r * 0.48, r * 0.3), 200 * 16, 140 * 16)
    else:
        p.drawLine(QPointF(cx - r * 0.18, my), QPointF(cx + r * 0.18, my))


def paint(p, cx, cy, radius, state, t, data, frames):
    """Draw an avatar the way draw_orb draws the orb: same place, same size, same states."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    accent = QColor(sprite.COLORS.get(state, sprite.COLORS["ready"]))
    pulse = 0.5 + 0.5 * math.sin(t * (6.0 if state == "listening" else 2.0))
    beat = abs(math.sin(t * 9.0) * math.sin(t * 3.7))
    glow = {"ready": 30 + 25 * pulse, "listening": 60 + 90 * pulse, "thinking": 55,
            "speaking": 50 + 70 * beat, "offline": 0}.get(state, 40)
    _glow(p, cx, cy, radius, accent, glow)
    r = radius * (1.0 + 0.04 * beat if state == "speaking" else 1.0)
    if state == "offline":
        p.setOpacity(0.45)
    if data["kind"] == "picture" and frames:
        image = frame_at(frames, t)
        side = min(image.width(), image.height())
        if data["frame"] == "none":                  # the whole picture, its own outline
            scale = 2.3 * r / max(image.width(), image.height())
            w, h = image.width() * scale, image.height() * scale
            p.drawImage(QRectF(cx - w / 2, cy - h / 2, w, h), image)
        else:
            clip = _shape(data["frame"], cx, cy, r)
            p.save()
            p.setClipPath(clip)
            p.drawImage(QRectF(cx - r, cy - r, 2 * r, 2 * r), image,
                        QRectF((image.width() - side) / 2, (image.height() - side) / 2, side, side))
            p.restore()
            p.setPen(QPen(accent, max(1.5, r * 0.07)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(clip)
    else:
        _face(p, cx, cy, r, data["made"], state, t, beat)
    if state == "thinking":
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            level = 0.5 + 0.5 * math.sin(t * 5.0 - i * 0.9)
            p.setBrush(QColor(255, 255, 255, int(70 + 150 * level)))
            p.drawEllipse(QPointF(cx + (i - 1) * radius * 0.22, cy + radius * 1.22), radius * 0.055, radius * 0.055)
    p.restore()


def draw(p, cx, cy, radius, state, t):
    """True when your avatar was drawn; False leaves it to the orb."""
    data, frames = current()
    if data["kind"] == "orb":
        return False
    paint(p, cx, cy, radius, state, t, data, frames)
    return True
