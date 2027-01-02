"""A small example bank: how people really ask things, and what a good short answer does.

Nothing is trained: when a message clearly has one of a few shapes, engine.respond adds ONE example to the
system message, at most MAX_HINT characters. Short ordinary messages get nothing. The built-in examples
(examples.json, written for JazAI) say how to answer, not what is true. The user can also import their own
from a file they choose; a copy stays in JazAI's folder on this computer. Nothing here uses the network.

The word and shape rules are guesses, tested only on made-up messages, not with a real model.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.core import comprehend
from app.core import platform_support as plat
from app.core.model_settings import replace_file

MAX_HINT = 320                      # characters added to the prompt, at most
MAX_FILE = 200_000                  # bytes of a file to import
MAX_IMPORTED = 200
_MESSAGE, _REPLY = 120, 110         # how much of an imported pair goes into the prompt
_MIN_WORDS, _LONGEST = 6, 1500      # shorter is ordinary; longer is usually pasted text

BUILT_IN = Path(__file__).with_name("examples.json")
_START = "\n\nStyle example only, do not answer it. Asked: \""
_MIDDLE = "\" A good reply "

_SLANG = set("pls plz u ur idk tbh ngl gonna wanna cuz coz rn thx kinda dunno wat wen shud 2moro lol".split())
_COMMON = set("""the and for you your are was but not with this that what how can have has had its it's i'm just
from they them then than when where why who which would could should will get got some any all about into out
does did don't doesn't been being there here please help want need know like really much very also""".split())

_BROKEN = re.compile(
    r"\b(?:(?:doesn't|does not|won't|will not|isn't|not|stopped|quit) (?:work(?:ing)?|open(?:ing)?|start(?:ing)?|"
    r"load(?:ing)?|turn(?:ing)? on|connect(?:ing)?)|keeps? (?:crashing|failing|freezing|dropping|disconnecting)"
    r"|is broken|error message)\b", re.I)
_COMPARE = re.compile(
    r"\bdifference between\b|\bwhich (?:one )?(?:is|would be) (?:better|best)\b|\b(?:vs\.?|versus)\s"
    r"|\bshould i (?:get|buy|use|choose|pick|take)\b[^.?!]* or \b|\bbetter\b[^.?!]* or \b", re.I)
_MISSING = re.compile(
    r"\bwhat [\w ]{0,20}should i (?:get|buy|use|choose|pick)\b|\b(?:can you |could you |please )?recommend\b"
    r"|\bhow (?:long|much) (?:will|would|does|is) it\b", re.I)
_FOLLOW_UP = re.compile(
    r"\b(?:i (?:already )?tried (?:that|this|it)|still (?:doesn't|does not|not|the same|does|happens|getting)"
    r"|that (?:worked|didn't work|did not work))\b", re.I)
_QUESTION = re.compile(r"\?|\b(?:any idea|anyone know|how (?:do|can|should) i|what (?:should|can|do) i)\b", re.I)


def _clean(text):
    """One line, no control characters or double quotes."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).replace('"', "'").split())


def _words(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'"))


def _topic(text):
    return {w for w in _words(text) if len(w) > 2 and w not in _COMMON}


def shape_of(message, conversation=()):
    """The one shape a message clearly has, or "". """
    text = message.replace("\u2019", "'")
    words = _words(text)
    if len(words) < _MIN_WORDS:
        return ""
    if any(m.get("role") == "assistant" for m in conversation) and _FOLLOW_UP.search(text):
        return "followup"
    if len(words) >= 45:
        own = sum(w in ("i", "i'm", "i've", "my", "me") for w in words)
        return "rambling" if own >= 3 and _QUESTION.search(text) else ""
    if _BROKEN.search(text):
        return "broken"
    if _COMPARE.search(text):
        return "comparison"
    if len(comprehend.requests_in(text)) >= 3:      # two are covered well enough by comprehend's hint
        return "several"
    if _MISSING.search(text):
        return "missing"
    if sum(w in _SLANG for w in words) >= 3:
        return "typos"
    return ""


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)
            and isinstance(row.get("message"), str) and isinstance(row.get("reply"), str)]


def user_file():
    return plat.local_dir() / "config" / "chat-examples.json"


def _own_match(message):
    """The user's imported pair that shares most words with the message; only a strong match counts."""
    asked = _topic(message)
    best, found = 0.0, None
    for row in _read(user_file())[:MAX_IMPORTED]:
        theirs = _topic(row["message"])
        shared = len(asked & theirs)
        if shared < 3:
            continue
        score = shared / len(asked | theirs)
        if score >= 0.5 and score > best:
            best, found = score, row
    return found


def _short(text, room):
    text = _clean(text)
    return text if len(text) <= room else text[:room - 2].rstrip() + ".."


def hint(message, conversation=()):
    """"" for most messages, otherwise one example for the end of the system message."""
    if len(message) > _LONGEST or "```" in message or len(_words(message)) < _MIN_WORDS:
        return ""
    own = _own_match(message)
    if own:
        result = _START + _short(own["message"], _MESSAGE) + _MIDDLE + "(manner only, not its facts): " \
            + _short(own["reply"], _REPLY)
    else:
        shape = shape_of(message, conversation)
        rows = [row for row in _read(BUILT_IN) if row.get("shape") == shape] if shape else []
        if not rows:
            return ""
        asked = _topic(message)
        best = max(rows, key=lambda row: len(asked & _topic(row["message"])))     # ties: the first
        result = _START + _clean(best["message"]) + _MIDDLE + _clean(best["reply"])
    return result[:MAX_HINT]


# ------------------------------------------------------------ the user's own examples
def parse(text):
    """Pairs from a JSON list of {"message", "reply"}, or from text with "Q:" and "A:" lines."""
    text = text.lstrip("\ufeff").strip()
    if text.startswith("["):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            raise ValueError("That file is not valid JSON.") from None
        pairs = [(row.get("message"), row.get("reply")) for row in data if isinstance(row, dict)]
    else:
        pairs, part = [], None
        for line in text.splitlines():
            if line[:2].upper() == "Q:":
                pairs.append([line[2:], ""])
                part = 0
            elif line[:2].upper() == "A:" and pairs:
                pairs[-1][1] = line[2:]
                part = 1
            elif part is not None:
                pairs[-1][part] += " " + line
    return [{"message": _clean(q)[:600], "reply": _clean(a)[:600]} for q, a in pairs
            if isinstance(q, str) and isinstance(a, str) and _clean(q) and _clean(a)]


def import_file(path):
    """Copies the pairs in a file the user chose, replacing any imported before. Returns how many."""
    with open(path, "rb") as source:
        raw = source.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError("That file is larger than %d KB." % (MAX_FILE // 1000))
    try:
        rows = parse(raw.decode("utf-8-sig"))[:MAX_IMPORTED]
    except UnicodeDecodeError:
        raise ValueError("That file is not UTF-8 text.") from None
    if not rows:
        raise ValueError("No examples found. Use lines starting with Q: and A:, or a JSON list.")
    target = user_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    replace_file(temporary, target)
    return len(rows)


def remove_imported():
    user_file().unlink(missing_ok=True)


def imported_count():
    return len(_read(user_file()))
