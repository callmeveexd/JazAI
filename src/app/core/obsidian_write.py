"""Save notes into one folder of your Obsidian vault.

JazAI only ever creates new files there. It never edits, renames or deletes anything in the vault,
and it writes only when you ask. Every file starts with a header that says JazAI made it.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from app.core import obsidian

DEFAULT_FOLDER = "JazAI"
MAX_NOTE_CHARS = 20000
HEADER = "---\ncreated_by: JazAI\n"
_BAD = '<>:"|?*[]#^'
_RESERVED = {"con", "prn", "aux", "nul"} | {"%s%d" % (p, n) for p in ("com", "lpt") for n in range(1, 10)}


def settings_file() -> Path:
    return obsidian.config_file().with_name("obsidian_write.json")


def clean_folder(name: str) -> str:
    """A folder inside the vault, as 'A/B'. Raises ValueError for anything that could lead elsewhere."""
    parts = [p.strip() for p in str(name or "").replace("\\", "/").strip().split("/") if p.strip()]
    if not parts:
        raise ValueError("Give a folder name.")
    if len(parts) > 4 or str(name).strip().startswith(("/", "\\")):
        raise ValueError("Use a folder inside the vault, such as JazAI or Work/JazAI.")
    for part in parts:
        if (part.startswith(".") or part.endswith(".") or len(part) > 60 or part.split(".")[0].lower() in _RESERVED
                or any(c in _BAD or ord(c) < 32 for c in part)):
            raise ValueError("\"%s\" cannot be used as a folder name." % part)
    return "/".join(parts)


def load_folder() -> str:
    try:
        return clean_folder(json.loads(settings_file().read_text(encoding="utf-8-sig"))["folder"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_FOLDER


def save_folder(name: str) -> str:
    folder = clean_folder(name)
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"folder": folder}), encoding="utf-8")
    temporary.replace(path)
    return folder


def is_jazai_note(raw: str) -> bool:
    """Used when reading the vault, so JazAI does not quote its own notes back as yours."""
    return raw.lstrip("\ufeff").replace("\r\n", "\n").startswith(HEADER)


# ------------------------------------------------------------ understanding text
_LEAD = r"^\s*(?:(?:hey|ok|okay)\s+)?(?:(?:%s)[\s,]+)?(?:(?:please|can you|could you)\s+)?"


def parse(text: str, name: str = "JazAI"):
    """('text', words) or ('last', '') for a request to save a note, otherwise None (ordinary chat)."""
    lead = _LEAD % "|".join({"jazai", re.escape(name.lower())})
    flags = re.I | re.S
    if re.match(lead + r"save (?:that|this|your (?:last )?answer) (?:(?:to|in|into) (?:obsidian|my notes|my vault)|as a note)\s*(?:please)?\s*[.!]?\s*$", text, flags):
        return ("last", "")
    # Only clear wordings: "write a note to my landlord about..." is a request to compose, not to save.
    match = re.match(lead + r"(?:(?:make|take|save|add) (?:me )?a note(?:\s*[:,-]|\s+(?:that|(?<!add a note )(?<!add me a note )of|saying)\b)|note down\b\s*[:,-]?)\s*(.+?)\s*$", text, flags)
    return ("text", match.group(1)) if match else None


# ------------------------------------------------------------ writing
def destination(vault: str, folder: str) -> Path:
    root = Path(vault).expanduser()
    if not root.is_dir():
        raise ValueError("That vault folder does not exist.")
    root = root.resolve()
    target = root.joinpath(*clean_folder(folder).split("/"))
    # A link or junction anywhere on the way would put the note somewhere else.
    if os.path.normcase(str(target.resolve())) != os.path.normcase(str(target)):
        raise ValueError("The notes folder is a link that leads elsewhere, so nothing was written.")
    return target


def _title(text: str) -> str:
    words = re.sub(r"[^\w\s'-]+", " ", text).split()
    return " ".join(words[:6])[:60].strip(" -'") or "Note"


def save_note(text: str, now: datetime | None = None) -> Path:
    """Write one new note and return its path."""
    body = str(text or "").strip()
    if not body:
        raise ValueError("There is nothing to save.")
    if len(body) > MAX_NOTE_CHARS:
        raise ValueError("That is too long for one note.")
    settings = obsidian.load_settings()
    if not settings["vault"]:
        raise ValueError("Choose your Obsidian vault first: Knowledge Library > Choose Obsidian Vault.")
    target = destination(settings["vault"], load_folder())
    target.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now()
    content = "%screated: %s\nverified: false\n---\n\n%s\n" % (HEADER, now.strftime("%Y-%m-%dT%H:%M"), body)
    stem = "%s %s" % (now.strftime("%Y-%m-%d %H%M"), _title(body))
    # Written beside and then renamed, so a power cut never leaves half a note. The dot hides it from Obsidian.
    temporary = target / (".jazai-%d.tmp" % os.getpid())
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        for number in range(1, 100):
            path = target / (stem + (".md" if number == 1 else " %d.md" % number))
            if path.exists():
                continue
            try:
                os.rename(temporary, path)      # on Windows this refuses to replace a file
            except FileExistsError:
                continue
            return path
        raise ValueError("There are too many notes with that name.")
    finally:
        temporary.unlink(missing_ok=True)
