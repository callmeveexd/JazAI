"""Copy memories from another brain into this one.

Viewing brains together never changes anything. Copying is the one step that does,
so it works like this: you pick the memories, JazAI shows the exact count and asks
you to confirm, and only then are copies added to THIS brain. The other brain is
never written to, and nothing is moved or deleted. Memories already in this brain
(same text) are left out, so running it twice does not duplicate anything.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date

from app.core import brain_graph

MAX_PER_RUN = 200          # copy at most this many in one go
FETCH_LIMIT = 1000         # how many memories to read from each brain
STOP_AFTER_FAILURES = 3    # give up early if the memory service keeps refusing
TAGS = ["jazai", "copied-memory"]
_BANK_ID = brain_graph._BANK_ID


def norm(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def copy_tag(text):
    """Marks a copy with the memory it came from. The memory service rewords what it stores,
    so the text alone does not show that a memory was copied before."""
    return "copy-" + hashlib.sha256(norm(text).encode("utf-8", "replace")).hexdigest()[:16]


def read_brain(bank_id, base_url=brain_graph.DEFAULT_URL):
    """Read one brain (read-only)."""
    return brain_graph.fetch_graph(bank_id, base_url, limit=FETCH_LIMIT)


def candidates(source_graph, dest_graph):
    """Memories in the source brain, each marked 'duplicate' when this brain already holds the same text."""
    have = {norm(n.get("text") or n.get("label")) for n in dest_graph.get("nodes", [])}
    copied = {tag for n in dest_graph.get("nodes", []) for tag in n.get("tags") or []}
    items = []
    for node in source_graph.get("nodes", []):
        text = str(node.get("text") or node.get("label") or "").strip()
        if not text:
            continue
        items.append({"key": node["key"], "label": node.get("label") or text[:80], "text": text,
                      "context": node.get("context") or "", "date": node.get("date") or "",
                      "duplicate": norm(text) in have or copy_tag(text) in copied})
    return items


def build_item(candidate, source_name, today=None):
    """What gets stored: the memory text, plus a note saying where it came from."""
    today = today or date.today().isoformat()
    context = "Copied from the brain called %s on %s." % (source_name, today)
    if candidate.get("date"):
        context += " Originally recorded %s." % str(candidate["date"])[:10]
    if candidate.get("context"):
        context += " Original context: %s" % candidate["context"]
    return {"content": candidate["text"], "context": context[:1000], "tags": TAGS + [copy_tag(candidate["text"])]}


def copy_memories(retain, dest_bank, source_bank, chosen, source_name, today=None, progress=None):
    """Add copies of the chosen memories to dest_bank. retain(bank_id, content, context, tags) does the writing.

    Returns {"copied", "skipped", "failed", "left_over", "error"}. Never touches the source brain."""
    for bank in (dest_bank, source_bank):
        if not isinstance(bank, str) or not _BANK_ID.match(bank):
            raise ValueError("Not a valid brain id.")
    if dest_bank == source_bank:
        raise ValueError("Choose a different brain to copy from.")
    seen, todo, skipped = set(), [], 0
    for item in chosen:
        key = norm(item.get("text"))
        if not key or item.get("duplicate") or key in seen:
            skipped += 1
            continue
        seen.add(key)
        todo.append(item)
    left_over = max(0, len(todo) - MAX_PER_RUN)
    todo = todo[:MAX_PER_RUN]
    copied = failed = streak = 0
    error = ""
    for number, item in enumerate(todo, 1):
        entry = build_item(item, source_name, today)
        try:
            retain(dest_bank, entry["content"], entry["context"], entry["tags"])
            copied += 1
            streak = 0
        except Exception as problem:  # the memory service said no; keep going a little, then stop
            failed += 1
            streak += 1
            error = str(problem)[:160]
            if streak >= STOP_AFTER_FAILURES:
                left_over += len(todo) - number
                break
        if progress:
            progress(number, len(todo))
    return {"copied": copied, "skipped": skipped, "failed": failed, "left_over": left_over, "error": error}


def summary(result):
    parts = ["Copied %d %s into this brain." % (result["copied"], "memory" if result["copied"] == 1 else "memories")]
    if result["skipped"]:
        parts.append("%d already here or repeated, left out." % result["skipped"])
    if result["failed"]:
        parts.append("%d could not be copied (%s)." % (result["failed"], result["error"] or "unknown reason"))
    if result["left_over"]:
        parts.append("%d more were not copied; run it again for them." % result["left_over"])
    parts.append("The other brain was not changed.")
    return " ".join(parts)
