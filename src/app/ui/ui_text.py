"""Your wording and app icon, from app/branding.

ui_text.toml holds lines of the form  "text as built" = "text you want".  Lines left the same change nothing:
with no edits, not one widget method is touched.
"""
import html
import re
import sys
import tomllib
from pathlib import Path

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (QAbstractButton, QGroupBox, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
                               QTabWidget, QTextEdit, QWidget)

FOLDER = Path(__file__).resolve().parents[1] / "branding"
ICON_SECTION = "App icon"

_exact = {}
_patterns = []
_filter = None


def load(path=None):
    """Read the wording file. Returns a problem to show, or None. A file with a mistake changes nothing."""
    _exact.clear()
    _patterns.clear()
    path = Path(path or FOLDER / "ui_text.toml")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))     # Notepad may add a mark at the start
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        return "%s has a mistake, so the built-in wording is used. %s" % (path.name, error)
    for section, lines in data.items():
        if section == ICON_SECTION or not isinstance(lines, dict):
            continue
        for old, new in lines.items():
            if not isinstance(new, str) or not new or new == old:
                continue
            if "{}" in old:
                parts = old.split("{}")
                if len("".join(parts).strip()) >= 3:        # "{}: {}" alone would match almost anything
                    _patterns.append((re.compile("(.*?)".join(map(re.escape, parts)) + r"\Z", re.S), new))
            else:
                _exact[old] = new
    return None


def t(text):
    """The wording to show for `text`; `text` itself when you have not changed it."""
    if not isinstance(text, str) or not (_exact or _patterns):
        return text
    if text in _exact:
        return _exact[text]
    for pattern, new in _patterns:
        found = pattern.match(text)
        if found:
            pieces = new.split("{}")
            values = list(found.groups()) + [""] * len(pieces)
            return pieces[0] + "".join(value + piece for value, piece in zip(values, pieces[1:]))
    return text


def markup(text):
    """The wording for `text`, to put inside HTML: a "<" or "&" you typed is shown as typed."""
    return html.escape(t(text), quote=False)


def _change(widget, getter, setter):
    old = getattr(widget, getter)()
    # Rewording a reworded text again would undo a swap of two words, or grow a line on every showing.
    if widget.property("jazai_" + setter) != old and t(old) != old:
        getattr(widget, setter)(old)                        # the setter rewords it


def apply(widget):
    """Reword one widget that is about to be shown."""
    if widget.isWindow():
        _change(widget, "windowTitle", "setWindowTitle")
    if widget.toolTip():
        _change(widget, "toolTip", "setToolTip")
    if isinstance(widget, (QLabel, QAbstractButton)):
        _change(widget, "text", "setText")
    if isinstance(widget, QGroupBox):
        _change(widget, "title", "setTitle")
    if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
        _change(widget, "placeholderText", "setPlaceholderText")
    if isinstance(widget, QMessageBox):
        _change(widget, "text", "setText")
        _change(widget, "informativeText", "setInformativeText")
    if isinstance(widget, QTabWidget):
        for i in range(widget.count()):
            old, key = widget.tabText(i), "jazai_tab%d" % i
            if widget.property(key) != old and t(old) != old:
                widget.setTabText(i, t(old))
                widget.setProperty(key, widget.tabText(i))
    if isinstance(widget, QMenu):
        for action in widget.actions():
            _change(action, "text", "setText")


class _Shown(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget):
            apply(watched)
        return False


_SETTERS = [(QLabel, "setText"), (QAbstractButton, "setText"), (QWidget, "setWindowTitle"), (QWidget, "setToolTip"),
            (QGroupBox, "setTitle"), (QLineEdit, "setPlaceholderText"), (QTextEdit, "setPlaceholderText"),
            (QPlainTextEdit, "setPlaceholderText"),
            (QMessageBox, "setText"), (QMessageBox, "setInformativeText"), (QAction, "setText")]
_original = {}


def _reworded(method, name):
    def setter(self, text, *rest):
        new = t(text)
        result = method(self, new, *rest)
        if new != text or self.property("jazai_" + name) is not None:
            self.setProperty("jazai_" + name, new)
        return result
    return setter


def set_icon(app, folder=None):
    """Use the picture named in [App icon], when it is there."""
    folder = Path(folder or FOLDER)
    try:
        data = tomllib.loads((folder / "ui_text.toml").read_text(encoding="utf-8-sig"))
        name = data.get(ICON_SECTION, {}).get("file", "")
    except (OSError, ValueError, AttributeError):
        name = "app-icon.png"
    path = folder / str(name)
    if not name or not path.is_file():
        return False
    icon = QIcon(str(path))
    if icon.isNull() or not icon.availableSizes():
        return False
    app.setWindowIcon(icon)
    if sys.platform == "win32":
        # Without its own name Windows shows Python's icon on the taskbar.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JazAI")
    return True


def install(app, folder=None):
    """Call once, before the first window. Returns a problem to show, or None."""
    global _filter
    folder = Path(folder or FOLDER)
    set_icon(app, folder)
    problem = load(folder / "ui_text.toml")
    if (_exact or _patterns) and _filter is None:
        _filter = _Shown()
        app.installEventFilter(_filter)
        for cls, name in _SETTERS:
            _original[cls, name] = cls.__dict__.get(name)
            setattr(cls, name, _reworded(getattr(cls, name), name))
    return problem


def uninstall(app):
    """Back to the built-in wording (for tests)."""
    global _filter
    if _filter is not None:
        app.removeEventFilter(_filter)
        _filter = None
    for (cls, name), method in _original.items():
        if method is None:
            delattr(cls, name)
        else:
            setattr(cls, name, method)
    _original.clear()
    _exact.clear()
    _patterns.clear()
