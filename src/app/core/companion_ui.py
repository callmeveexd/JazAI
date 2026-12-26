"""Spoken (or typed) requests to the companion device's own screen, recognised by plain rules, never by the AI model:

    "hey jaz open settings"      -> the device opens its settings page
    "hey jaz close settings"     -> the device closes it ("go back" and "done" work too after the name)
    "open settings"              -> also works without the name, because only the exact short phrase counts

Anything else (a longer sentence, a question that merely mentions settings) goes on to JazAI as usual.
The device only ever receives the fixed words "settings" or "close"; nothing the person said is passed along.
"""
from __future__ import annotations

import re

NAMES = ("jaz", "jazz", "jas", "jazai", "jaz ai", "jazz ai", "jas ai")
MAX_WORDS = 8

_OPEN = re.compile(
    r"^(?:open|show|go to|take me to|bring up|launch|display)(?: me)?(?: the| my| your)?"
    r"(?: companion| device| board)? settings(?: page| screen| menu)?$")
_CLOSE = re.compile(
    r"^(?:close|exit|leave|hide|dismiss)(?: the| my| your)?(?: companion| device| board)? settings(?: page| screen| menu)?$")
_OPEN_BARE = re.compile(r"^(?:settings|(?:the )?settings (?:page|screen|menu))$")
_CLOSE_BARE = re.compile(r"^(?:go back|back|done|exit|close|close it|that is all|that's all)$")


def _clean(text: str) -> str:
    text = re.sub(r"[^a-z0-9' ]+", " ", (text or "").lower())
    return " ".join(text.split())


def parse(text: str, names=()):
    """Returns {"action": "settings" | "close", "reply": "..."} or None."""
    words = _clean(text)
    if not words or len(words.split()) > MAX_WORDS:
        return None
    candidates = sorted({_clean(n) for n in list(NAMES) + [str(n) for n in names] if _clean(n)}, key=len, reverse=True)
    woke = False
    match = re.match(r"^(?:(?:hey|hi|ok|okay|yo) )?(?:" + "|".join(re.escape(n) for n in candidates) + r")\b ?", words)
    if match:
        woke = True
        words = words[match.end():]
    words = re.sub(r"^(?:please|can you|could you|would you|will you) ", "", words)
    words = re.sub(r" please$", "", words).strip()
    if not words:
        return None
    if _OPEN.match(words) or (woke and _OPEN_BARE.match(words)):
        return {"action": "settings", "reply": "Opening settings."}
    if _CLOSE.match(words) or (woke and _CLOSE_BARE.match(words)):
        return {"action": "close", "reply": "Closing settings."}
    return None
