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
_DONE = (r"(?:(?:once|when|after) (?:that(?:'s| is)|you(?:'re| are)) (?:done|finished)"
         r"|(?:once|when|after) you(?:'ve| have)? (?:done|finished) that)")
# "second", "next" and the like only order tasks after punctuation or "and": "wait a second" and "next week" do not.
_NTH = (r"(?:second(?:ly)?|third(?:ly)?|fourth(?:ly)?|fifth(?:ly)?|next|finally|lastly)"
        r"(?! (?:week|month|year|time|day|to|of|one|hand|track|song)\b)")
_HARD = (r"[;\n]|\b(?:and )?" + _DONE + r"\b|\b(?:and )?(?:then|after that)\b|\band also\b"
         r"|(?:[,.]|\band\b) *(?=" + _NTH + r"\b)|(?<=[^\d\s][.?!])\s")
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
    task = re.sub(r"^(?:and )?(?:lastly|last|finally),? +", "", task, flags=re.I)
    task = re.sub(r"^te(?:l|ll) (?:be|m)\b|^tel me\b", "tell me", task, flags=re.I)
    task = re.sub(r"^(?:please |also |can you |could you )+", "", task, flags=re.I)
    return re.sub(r"^(?:run|generate|calculate|compute|work out) (?=(?:the )?(?:first )?\d+ (?:digits?|decimals?))", "",
                  task, flags=re.I)


_REF = r"(?:that|this|it|the (?:result|answer|total|number)|that (?:result|answer|number))"
_NUM = r"(-?(?:\d[\d,]*(?:\.\d+)?|\.\d+))"
# What a later task may say about an earlier number, and the sum it means. {x} is the number, {0} comes from the task.
_FOLLOW = (
    (rf"add {_NUM}(?: (?:to|onto) {_REF})?", "{x} plus {0}"),
    (rf"(?:subtract|take away|take|minus) {_NUM}(?: (?:from )?{_REF})?", "{x} minus {0}"),
    (rf"(?:multiply|times)(?: {_REF})?(?: by)? {_NUM}", "{x} times {0}"),
    (rf"divide(?: {_REF})? by {_NUM}", "{x} divided by {0}"),
    (rf"(?:{_REF} )?(plus|minus|times|multiplied by|divided by) {_NUM}", "{x} {0} {1}"),
    (rf"{_NUM} (plus|minus|times) {_REF}", "{0} {1} {x}"),
    (rf"double {_REF}", "{x} times 2"),
    (rf"triple {_REF}", "{x} times 3"),
    (rf"(?:halve {_REF}|half (?:of )?{_REF})", "{x} divided by 2"),
    (rf"(?:square {_REF}|{_REF} squared)", "{x} squared"),
    (rf"(?:cube {_REF}|{_REF} cubed)", "{x} cubed"),
    (rf"(?:the )?square root of {_REF}", "square root of {x}"),
    (rf"{_NUM} ?(?:%|percent) (of|off|tip on) {_REF}", "{0}% {1} {x}"),
    (rf"(?:convert|change) {_REF} (?:to|into|in) ([a-z\u00b0/ ]+)", "{x} {unit} to {0}"),
)


def result_of(reply: str) -> tuple | None:
    """(number, unit) when a reply gives exactly one number: a sum or a unit conversion. Otherwise None."""
    number = r"(-?\d[\d,]*(?:\.\d+)?)"
    found = re.fullmatch(r"[^\n]+ = " + number, reply or "")
    if found:
        return found.group(1).replace(",", ""), ""
    found = re.fullmatch(r"-?\d[\d,]*(?:\.\d+)? ?[^\d\n=%]{1,30}? is " + number +
                         r" ?([^\d\n=%.]{1,30}?)(?: \(using 1024 per step\))?\.", reply or "")
    return (found.group(1).replace(",", ""), found.group(2)) if found else None


def follow_up(task: str, result: tuple | None = ("1", "unit")) -> str | None:
    """The task with "that" or "it" filled in from result, as an ordinary sum. None when it is not such a task or the
    result does not have what it needs. With no result given, only says whether the task is one."""
    said = re.sub(r"^(?:and )?(?:what(?:'s| is)|whats|calculate|work out) ", "", tidy(task).strip().rstrip(" .?!"),
                  flags=re.I)
    for pattern, sum_ in _FOLLOW:
        found = re.fullmatch(pattern, said, re.I)
        if found and result and (result[1] or "{unit}" not in sum_):
            number, unit = result
            if number.startswith("-") and "{unit}" not in sum_:
                number = "(%s)" % number                   # -3 squared is 9, not -(3 squared)
            return sum_.format(*found.groups(), x=number, unit=unit)
    return None


def asks_to_continue(text: str) -> bool:
    return bool(re.fullmatch(r"(?:ok(?:ay)? )?(?:please )?(?:continue|keep going|go on|carry on|next(?: task)?)(?: please)?[.!?]?",
                             (text or "").strip(), re.I))


def writes(task: str) -> bool:
    """A task the AI model can do by itself, because the result is only words."""
    return bool(_WRITES.match(tidy(task)))


def _split(text: str, pattern: str) -> list:
    held = _BOTH.sub("\\1 \0 \\2", text)                        # "what you can do and can't do" is one task
    tasks = []
    for part in re.split(pattern, held, flags=re.I):
        part = part.replace(" \0 ", " and ").strip()
        part = re.sub(r"^(?:[,;&]\s*|(?:and|then|also|after that|" + _DONE +
                      r"|finally|lastly|first(?:ly)?(?! aid\b)|second(?:ly)?(?! hand\b)|third(?:ly)?|fourth(?:ly)?"
                      r"|fifth(?:ly)?|next(?! (?:track|song|week|month|year)\b)|\d{1,2}[.)]|[-*])[,:]?\s+)+",
                      "", part, flags=re.I)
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
    if re.search(r"(?:^|:)\s*1\)\s", text):                  # "1) ... 2) ..." typed on one line
        text = re.sub(r"\s+(?=(?:[2-9]|1\d)\)\s)", "\n", text)
    tasks = _parse(text, lambda task: known(task) or follow_up(task) is not None)
    # the first task has nothing before it to follow
    return None if tasks and follow_up(tasks[0]) is not None else tasks


def _parse(text: str, known) -> list | None:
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
    pieces = _split(text, _COMMA + r"|\band\b| & ")
    if len(pieces) >= 2 and all(known(tidy(p)) for p in pieces) and not any(
            re.fullmatch(r"(?:download|save|read) (?:them|it|those)", p, re.I) for p in pieces):
        return pieces
    return [text.rstrip(" .")]
