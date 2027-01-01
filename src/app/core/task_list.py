"""One message holding several tasks: split so each one runs in order. Actions go to the fixed rules; writing and
explaining go to the AI model one task at a time. The model is never asked to act out an action."""
from __future__ import annotations

import re

MAX_TASKS = 8
_GREETING = (r"(?:(?:hey |ok |okay )?(?:good )?(?:morning|afternoon|evening|hi|hello)(?: there| jazai| jaz)?[,.!:]? *)?"
             r"(?:(?:hey |ok |okay )?(?:jazai|jaz)[,:]? *)?")
_HEAD = re.compile(
    r"^\s*" + _GREETING +
    r"(?:(?:here(?: are|'s| is)? )?(?:my |the |some )?(?:today'?s? )?tasks?(?: list)?(?: (?:for )?today| are)?"
    r"|do (?:these|the following)(?: tasks)?)\s*:\s*", re.I)
# "we are gonna test some tasks: ...": any short lead-in ending in "tasks:", unless it is a question.
_LOOSE = re.compile(r"^\s*(?!(?:what|how|why|which|who|does|is|are|should|do(?! (?:these|the following|my)\b)"
                    r"|(?:can|could)(?! you (?:please )?(?:do|run|complete|handle)\b))\b)[^:\n]{0,60}?"
                    r"\btasks?(?: (?:for )?(?:today|you|me)| list| are)*\s*:\s*", re.I)
_HARD = r"[;\n]|\b(?:and )?(?:then|after that)\b|(?<=[^\d\s][.?!])\s"
_COMMA = r",(?!\d{3}\b)"
# Free text follows these, so the rest of the message belongs to them.
_FREE = re.compile(r"(?:(?:please|can you|could you|will you),? +)*(?:remind me|(?:make|take|save|add) (?:me )?(?:a )?note"
                   r"|note down|note\s*:|(?:set|add|make|create)(?: me)?(?: a| another)? reminder|sub[ -]?agent"
                   r"|break (?:this|it) down|simulate (?:a )?sub)", re.I)
_WRITES = re.compile(r"(?:write|draft|explain|summari[sz]e|describe|brainstorm|suggest|plan|compare|translate|outline|code"
                     r"|tell me (?:about|why|how|a)|give me (?:\w+ )?(?:ideas|tips|steps)|what|why|how)\b", re.I)
_BOTH = re.compile(r"(can do) and ((?:what you )?(?:can'?t|cannot))", re.I)


def tidy(task: str) -> str:
    """A task reworded just enough for the rules: "run 40 digits of pi" -> "40 digits of pi", "wik" -> "wiki"."""
    task = re.sub(r"\bwik\b", "wiki", task, flags=re.I)
    task = re.sub(r"^(?:please |also |can you |could you )+", "", task, flags=re.I)
    return re.sub(r"^(?:run|generate|calculate|compute|work out) (?=(?:the )?(?:first )?\d+ (?:digits?|decimals?))", "",
                  task, flags=re.I)


def writes(task: str) -> bool:
    """A task the AI model can do by itself, because the result is only words."""
    return bool(_WRITES.match(tidy(task)))


def _split(text: str, pattern: str) -> list:
    held = _BOTH.sub("\\1 \0 \\2", text)                        # "what you can do and can't do" is one task
    tasks = []
    for part in re.split(pattern, held, flags=re.I):
        part = part.replace(" \0 ", " and ").strip()
        part = re.sub(r"^(?:[,;]\s*|(?:and|then|also|finally|first|next|\d{1,2}[.)]|[-*])[,]?\s+)+", "", part, flags=re.I)
        part = part.rstrip(" .,")
        if part:
            tasks.append(part)
    return tasks


_LIST_END = re.compile(r"\b(?:to|onto|on|from|off) (?:(?:my|the) )?(?:shopping|grocery|groceries|to[ -]?do) list\b", re.I)


def _listed(text: str, known) -> list:
    """The tasks under a heading. Commas and "and" separate them too, but not the items of one shopping list request."""
    tasks = []
    for part in _split(text, _HARD):
        pieces = _split(part, _COMMA)
        while pieces:
            end = 0
            if re.match(r"(?:please )?(?:add|put|remove)\b", pieces[0], re.I) and not known(tidy(pieces[0])):
                for n, piece in enumerate(pieces):
                    if _LIST_END.search(piece):
                        end = n
                        break
                    if n and known(tidy(piece)):
                        break
            task, pieces = ", ".join(pieces[:end + 1]), pieces[end + 1:]
            tasks += _soft(task, known)
    return tasks


def parse(message: str, known=lambda task: False) -> list | None:
    """The tasks in order, or None for an ordinary message. known(task) says whether a fixed rule handles the task.

    With a heading such as "tasks:" everything listed is a task. Without one, "then", ";" or new lines separate tasks
    that are each an action or a writing request; commas and "and" only when every part is an action."""
    text = (message or "").strip().replace("\u2019", "'")
    head = _HEAD.match(text)
    if head:
        tasks = _listed(text[head.end():], known)
        return tasks if len(tasks) >= 2 else None
    said = re.sub(r"^\s*" + _GREETING, "", text, flags=re.I)
    if _FREE.match(said):
        return None
    loose = _LOOSE.match(text)
    if loose:                   # less sure that this is a list, so at least one entry must be an action
        tasks = _listed(text[loose.end():], known)
        return tasks if len(tasks) >= 2 and any(known(tidy(t)) for t in tasks) else None
    text = said
    if len(text) > 600:
        return None
    tasks = _split(text, _HARD)
    if len(tasks) >= 2:
        # "what time is it, flip a coin then mute": the commas inside a step are split too when every piece is known
        tasks = [piece for task in tasks for piece in _soft(task, known)]
        if any(known(tidy(t)) for t in tasks) and all(known(tidy(t)) or writes(t) for t in tasks):
            return tasks
        return None
    tasks = _soft(text, known)
    return tasks if len(tasks) >= 2 else None


def _soft(text: str, known) -> list:
    """Split at commas and "and" only if every piece is an action by itself; otherwise leave the text whole."""
    pieces = _split(text, _COMMA + r"|\band\b")
    if len(pieces) >= 2 and all(known(tidy(p)) for p in pieces) and not any(
            re.fullmatch(r"(?:download|save|read) (?:them|it|those)", p, re.I) for p in pieces):
        return pieces
    return [text.rstrip(" .")]
