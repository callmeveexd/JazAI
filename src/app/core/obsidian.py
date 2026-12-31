"""Read an Obsidian vault into the Knowledge Library (read only).

JazAI only reads your vault. It never creates, changes or deletes a note.
Each note is split into passages by heading and stored in the Knowledge Library
as unverified source material, so JazAI can quote your notes without treating
them as instructions or as facts it has checked.

What is read:
  - Markdown files (.md) of at most 2 MB inside the vault folder.
What is skipped:
  - hidden folders (names starting with a dot, such as .obsidian and .trash),
  - folders you excluded (the folder named JazAI is skipped by default),
  - files that are links pointing outside the vault, and anything that is not .md.

Settings live in %LOCALAPPDATA%\\JazAI\\config\\obsidian.json.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

SOURCE_KIND = "obsidian-vault"
DEFAULT_EXCLUDE = ("JazAI",)
MAX_NOTE_BYTES = 2 * 1024 * 1024
MAX_NOTES = 20000
MAX_CHUNK = 3000
SYNC_EVERY_SECONDS = 30 * 60


def config_file() -> Path:
    try:
        from app.core import platform_support as plat          # Linux and macOS folders, once that package is in
        return Path(plat.local_dir()) / "config" / "obsidian.json"
    except ImportError:
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home().joinpath("AppData", "Local")) / "JazAI" / "config" / "obsidian.json"


def load_settings() -> dict:
    result = {"vault": "", "exclude": list(DEFAULT_EXCLUDE), "seen": {}, "last_sync": 0}
    try:
        data = json.loads(config_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    if isinstance(data.get("vault"), str):
        result["vault"] = data["vault"]
    if isinstance(data.get("exclude"), list):
        result["exclude"] = [x.strip() for x in data["exclude"] if isinstance(x, str) and x.strip()]
    if isinstance(data.get("seen"), dict):
        result["seen"] = {k: v for k, v in data["seen"].items()
                          if isinstance(k, str) and isinstance(v, list) and len(v) == 2}
    if isinstance(data.get("last_sync"), (int, float)):
        result["last_sync"] = data["last_sync"]
    return result


def save_settings(settings: dict) -> dict:
    clean = {
        "vault": str(settings.get("vault") or ""),
        "exclude": [x.strip() for x in settings.get("exclude", []) if isinstance(x, str) and x.strip()],
        "seen": settings.get("seen") or {},
        "last_sync": settings.get("last_sync") or 0,
    }
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(clean, indent=1), encoding="utf-8")
    temporary.replace(path)
    return clean


def sync_due(settings=None, now=None) -> bool:
    settings = settings or load_settings()
    if not settings.get("vault"):
        return False
    return (now or time.time()) - settings.get("last_sync", 0) >= SYNC_EVERY_SECONDS


# ---------------------------------------------------------------- reading

def iter_notes(vault, exclude=()):
    """Yield (relative posix path, absolute path, [mtime, size]) for each readable note."""
    vault = Path(vault).resolve()
    skip = {x.strip().strip("/\\").lower() for x in exclude if x and x.strip()}
    count = 0
    for folder, dirs, files in os.walk(vault, followlinks=False):
        here = Path(folder)
        relative_dir = here.relative_to(vault).as_posix()
        relative_dir = "" if relative_dir == "." else relative_dir
        kept = []
        for name in sorted(dirs):
            if name.startswith("."):
                continue
            relative = (relative_dir + "/" + name).strip("/").lower()
            if name.lower() in skip or relative in skip:
                continue
            kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            if not name.lower().endswith(".md") or name.startswith("."):
                continue
            path = here / name
            try:
                resolved = path.resolve()
                resolved.relative_to(vault)          # a link pointing outside the vault is skipped
                info = resolved.stat()
            except (OSError, ValueError):
                continue
            if info.st_size > MAX_NOTE_BYTES or not resolved.is_file():
                continue
            count += 1
            if count > MAX_NOTES:
                return
            relative = (relative_dir + "/" + name).strip("/")
            yield relative, resolved, [int(info.st_mtime), int(info.st_size)]


_FRONT = re.compile(r"\A---\s*\n.*?\n(?:---|\.\.\.)\s*(?:\n|\Z)", re.S)
_COMMENT = re.compile(r"%%.*?%%", re.S)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_EMBED = re.compile(r"!\[\[[^\]]*\]\]")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_WIKI = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")
_LINK = re.compile(r"\[([^\]]+)\]\([^)\s]*\)")
_BLOCK_ID = re.compile(r"[ \t]+\^[A-Za-z0-9-]+[ \t]*$", re.M)
_HEADING = re.compile(r"^(#{1,3})[ \t]+(.+?)[ \t#]*$")


def clean_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    text = _FRONT.sub("", text, count=1)
    text = _COMMENT.sub("", text)
    text = _HTML_COMMENT.sub("", text)
    text = _EMBED.sub("", text)
    text = _IMAGE.sub("", text)

    def wiki(match):
        target, alias = match.group(1), match.group(2)
        label = (alias or target).strip()
        if not alias:
            label = label.split("#", 1)[0].strip() or label
        return label

    text = _WIKI.sub(wiki, text)
    text = _LINK.sub(r"\1", text)
    text = _BLOCK_ID.sub("", text)
    return text


def _split_long(text: str):
    """Split a long section at blank lines into pieces of at most MAX_CHUNK characters."""
    if len(text) <= MAX_CHUNK:
        return [text]
    pieces, current = [], ""
    for paragraph in re.split(r"\n\s*\n", text):
        while len(paragraph) > MAX_CHUNK:
            cut = paragraph.rfind(" ", 0, MAX_CHUNK)
            cut = cut if cut > MAX_CHUNK // 2 else MAX_CHUNK
            if current:
                pieces.append(current)
                current = ""
            pieces.append(paragraph[:cut])
            paragraph = paragraph[cut:].lstrip()
        if current and len(current) + len(paragraph) + 2 > MAX_CHUNK:
            pieces.append(current)
            current = ""
        current = (current + "\n\n" + paragraph) if current else paragraph
    if current:
        pieces.append(current)
    return pieces


def chunk_note(raw: str, note_title: str):
    """Return [(title, text)] passages for one note, split by headings."""
    sections, heading, lines = [], "", []

    def flush():
        body = "\n".join(lines).strip()
        if body:
            sections.append((heading, body))

    for line in clean_markdown(raw).split("\n"):
        match = _HEADING.match(line)
        if match:
            flush()
            lines = []
            heading = match.group(2).strip()
        else:
            lines.append(line)
    flush()
    out = []
    for heading, body in sections:
        title = f"{note_title} > {heading}" if heading else note_title
        for piece in _split_long(body):
            if piece.strip():
                out.append((title[:500], piece.strip()))
    return out


# ------------------------------------------------------- library bookkeeping

def _source_id(library, vault_name, create=True):
    with library._session() as db:
        row = db.execute("SELECT id FROM sources WHERE kind=? AND title=?",
                         (SOURCE_KIND, vault_name)).fetchone()
    if row:
        return row["id"]
    if not create:
        return None
    return library.add_source(
        SOURCE_KIND, vault_name, "", "Your own notes",
        "Imported from your Obsidian vault. Not verified by JazAI.")


def _delete_note(library, source_id, relative):
    prefix = relative.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "#%"
    with library._session() as db:
        ids = [r["id"] for r in db.execute(
            "SELECT id FROM documents WHERE source_id=? AND external_id LIKE ? ESCAPE '\\'",
            (source_id, prefix)).fetchall()]
        for doc_id in ids:
            db.execute("DELETE FROM docs_fts WHERE rowid=?", (doc_id,))
            db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    return len(ids)


def import_vault(library, vault, exclude=DEFAULT_EXCLUDE, seen=None, progress=None):
    """Add new and changed notes to the library and drop deleted ones.

    Returns (summary dict, new 'seen' map). Never writes to the vault.
    """
    vault = Path(vault).expanduser()
    if not vault.is_dir():
        raise ValueError("That vault folder does not exist.")
    vault = vault.resolve()
    seen = dict(seen or {})
    source_id = _source_id(library, vault.name or str(vault))
    now_seen, stats = {}, {"notes": 0, "passages": 0, "changed": 0, "unchanged": 0, "removed": 0}
    notes = list(iter_notes(vault, exclude))
    for number, (relative, path, signature) in enumerate(notes, 1):
        stats["notes"] += 1
        if seen.get(relative) == signature:
            now_seen[relative] = signature
            stats["unchanged"] += 1
            continue
        try:
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            if relative in seen:                       # keep what was imported before
                now_seen[relative] = seen[relative]
            continue                                   # unreadable right now; try again next time
        if raw.lstrip("\ufeff").startswith("---\ncreated_by: JazAI\n"):
            continue                                   # JazAI's own note, not yours
        _delete_note(library, source_id, relative)
        title = Path(relative).stem
        for index, (passage_title, text) in enumerate(chunk_note(raw, title)):
            if library.add_document(source_id, f"{relative}#{index}", passage_title, text):
                stats["passages"] += 1
        now_seen[relative] = signature
        stats["changed"] += 1
        if progress and number % 50 == 0:
            progress(f"Read {number} of {len(notes)} notes...")
    for relative in set(seen) - set(now_seen):
        _delete_note(library, source_id, relative)
        stats["removed"] += 1
    return stats, now_seen


def forget_vault(library, vault=None):
    """Remove every imported note from the library. The vault itself is not touched."""
    with library._session() as db:
        rows = db.execute("SELECT id FROM sources WHERE kind=?", (SOURCE_KIND,)).fetchall()
        removed = 0
        for row in rows:
            ids = [r["id"] for r in db.execute(
                "SELECT id FROM documents WHERE source_id=?", (row["id"],)).fetchall()]
            for doc_id in ids:
                db.execute("DELETE FROM docs_fts WHERE rowid=?", (doc_id,))
            db.execute("DELETE FROM documents WHERE source_id=?", (row["id"],))
            db.execute("DELETE FROM sources WHERE id=?", (row["id"],))
            removed += len(ids)
    return removed


def sync(library, progress=None):
    """Run the saved vault settings. Returns a stats dict, or None when no vault is chosen."""
    settings = load_settings()
    if not settings["vault"]:
        return None
    stats, seen = import_vault(library, settings["vault"], settings["exclude"], settings["seen"], progress)
    # Reading takes a while, and the settings can change meanwhile: never write the old ones back over them.
    latest = load_settings()
    if latest["vault"] != settings["vault"]:           # removed or switched: what was just read must go
        forget_vault(library)
        latest.update({"seen": {}, "last_sync": 0})
        save_settings(latest)
        return None
    latest["seen"] = seen
    # skipped folders changed: due again at once, which takes out what is now skipped
    latest["last_sync"] = time.time() if latest["exclude"] == settings["exclude"] else 0
    save_settings(latest)
    return stats


def describe(stats) -> str:
    if not stats:
        return "No Obsidian vault chosen."
    text = f"{stats['notes']} notes read ({stats['changed']} new or changed, {stats['unchanged']} unchanged"
    if stats["removed"]:
        text += f", {stats['removed']} removed since last time"
    return text + f"); {stats['passages']} passages added."
