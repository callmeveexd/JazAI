"""Checks sums that the model states in a reply, such as "17 × 24 = 398", and adds the right value.

Plain rules, no model. A wrong "correction" is far worse than a missed mistake, so only a statement that
stands clearly on its own is checked; anything that could mean something else is left alone.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from app.core import skill_math

MAX_NOTES = 3
MAX_LINE = 300

_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
# What may be a sum, read backwards from an "=".
_LEFT = re.compile(rf"(?:{_NUMBER}|[$£€()+\-*/×÷−x ])+$")
_RIGHT = re.compile(
    rf" *(?P<value>-?[$£€]?{_NUMBER})"
    r"(?=$|[.!,;:](?:\s|$)| +(?:in total|total)(?:[.!](?:\s|$)|$))")
# What may come straight before a sum. Other words can change what it means ("half of 2 + 4").
_LEAD = re.compile(
    r"(?:\A|[:.!?;]|(?<![\d)]),|\b(?:so|thus|therefore|hence|then|now|that's|that is|which is|answer is"
    r"|total is|result is|cost is|we get|we have|gives|means|because|since))\Z", re.I)
# Talk of other number systems, or of sums that are wrong on purpose: nothing near it is checked.
_ELSEWHERE = re.compile(
    r"\b(?:base[- ]?\d+|binary|octal|hex(?:adecimal)?|modul(?:o|ar)|mod|boolean|matri(?:x|ces)|vectors?|riddles?"
    r"|jokes?|1984|mistakes?|errors?|wrong(?:ly)?|incorrect(?:ly)?|false|myth|misconception|pretend|imagine"
    r"|fictional|concatenat\w*|string|clock|roman|left[- ]to[- ]right)\b", re.I)
_UNSURE_LINE = re.compile(
    r"[≈~|\\^<>≠\x00\"“”`]|\*\*|\b(?:not|never|no|if|whether|suppose|assume|about|approx\w*|around|roughly|nearly"
    r"|estimate\w*|round\w*|remainder|isn't|doesn't|can't)\b", re.I)
# Words before a sum that say something else is done to it: "Double it: 3 + 4 = 14".
_CHANGED = re.compile(r"\b(?:half|halve\w*|doubl\w*|tripl\w*|twice|each|multipl\w*|divid\w*|add\w*|subtract\w*|squar\w*"
                      r"|cub\w*|average|mean|percent\w*)\b|%", re.I)
_QUOTED = re.compile(r"`[^`\n]*`|\"[^\"]{0,500}\"|“[^”]{0,500}”|‘[^’\n]{0,300}’(?!\w)|(?<!\w)'[^'\n]{0,300}'(?!\w)")
_BOLD = re.compile(r"(?<![\w)])(\*\*|__)(?=\S)(.+?)(?<=\S)\1(?![\w(])")
_MARKER = re.compile(r"^\s*(?:(?:[-*•+]|\d{1,2}[.)]|#{1,6})\s+)?")


def _lines(text: str):
    """The lines of ordinary prose: no code blocks, block quotes or quoted words."""
    kept, fence = [], None
    for line in text.replace("\r", "").split("\n"):
        mark = re.match(r"\s*(?:(?:[-*•+]|\d{1,2}[.)])\s+)?(```|~~~)", line)
        if fence:
            if mark and mark.group(1) == fence:
                fence = None
            kept.append("\x00")
        elif mark:
            fence = mark.group(1)
            kept.append("\x00")
        elif line.startswith(("    ", "\t")) or line.lstrip().startswith(">"):
            kept.append("\x00")
        else:
            kept.append(line)
    return _QUOTED.sub(lambda m: "\x00" + "\n" * m.group(0).count("\n"), "\n".join(kept)).split("\n")


def _statements(text: str):
    """(sum as written, value as written) for each statement that stands on its own."""
    lines = [line.rstrip() for line in _lines(text)]
    filled = [i for i, line in enumerate(lines) if line.strip()]
    for place, index in enumerate(filled):
        raw = lines[index]
        before = lines[filled[place - 1]] if place else ""
        after = lines[filled[place + 1]] if place + 1 < len(filled) else ""
        # A sum carried over several lines cannot be read from one of them.
        if (len(raw) > MAX_LINE or before.endswith(("+", "-", "*", "×", "÷", "/", "=", "−"))
                or after.lstrip().startswith("=")
                or re.match(r"\s*[-+]\s", raw) and re.search(r"\d$", before)):
            continue
        line = _BOLD.sub(r"\2", _MARKER.sub("", raw))
        if _UNSURE_LINE.search(line):
            continue
        for sentence in re.split(r"(?<=[.!?;])\s+", line):
            if sentence.count("=") != 1:         # a chain of "=" is not something to pick apart
                continue
            head, tail = sentence.split("=")
            # Read from the whole line, so that the words before the sentence still count.
            start = line.index(sentence)
            head = line[:start] + head
            left = _LEFT.search(head.rstrip())
            right = _RIGHT.match(tail)
            if not left or not right:
                continue
            expression = left.group(0).strip()
            lead = head[:left.start()]
            if lead and not left.group(0).startswith(" ") and not lead.endswith(" "):
                continue                         # stuck to something before it: "v1.2 + 3", "2x + 3"
            if _LEAD.search(lead.rstrip()) and not _CHANGED.search(lead):
                yield expression, right.group("value")


def _check(expression: str, stated: str):
    """The note for a statement that is clearly wrong, or None."""
    if not re.match(r"[$£€(]|\d", expression) or expression.count("(") != expression.count(")"):
        return None
    # "2-3", "24/7" and "0x10" are ranges, ratios and codes more often than sums.
    for sign in re.finditer(r"[-−/x]", expression):
        at = sign.start()
        if expression[at - 1:at] != " " or expression[at + 1:at + 2] != " ":
            return None
    symbols = set(re.findall(r"[$£€]", expression + stated))
    if len(symbols) > 1 or not re.search(r"[\d)] ?[+\-*/×÷−x] ?[$£€(\d]", expression):
        return None
    plain = re.sub(r"[$£€,]", "", expression).replace("×", "*").replace("÷", "/").replace("−", "-")
    said_text = re.sub(r"[$£€,]", "", stated)
    try:
        value = skill_math._evaluate(plain)
        if value is None or not value.is_finite() or abs(value) > skill_math.MAX_AMOUNT:
            return None
        said = Decimal(said_text)
        places = len(said_text.partition(".")[2])
        off = abs(value - said)
        # Rounded or cut off at the last digit shown.
        if off < Decimal(1).scaleb(-places) and (off == 0 or value != value.quantize(Decimal(1).scaleb(-places))):
            return None
        # A large number rounded to tens, hundreds and so on.
        zeros = len(said_text) - len(said_text.rstrip("0")) if not places else 0
        if zeros and off * 2 <= Decimal(10) ** zeros and off * 200 < abs(value):
            return None
        shown = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        about = "about " if shown != value else ""
        number = format(abs(shown), ",f")
        if "." in number:
            number = number.rstrip("0").rstrip(".")
            if symbols and len(number.partition(".")[2]) == 1:
                number += "0"
    except Exception:                            # a check must never cost the reply
        return None
    right = ("-" if shown < 0 else "") + "".join(symbols) + number
    return "%s is %s%s, not %s." % (expression, about, right, stated)


def annotate(answer: str, request: str = "") -> str:
    """The reply, with a short note under it for each sum that is clearly wrong."""
    if "=" not in answer or _ELSEWHERE.search(answer) or _ELSEWHERE.search(request):
        return answer
    asked = re.sub(r"\s", "", request)
    notes = []
    for expression, stated in _statements(answer):
        # A sum that the message itself states may be repeated on purpose.
        if re.sub(r"\s", "", expression + "=" + stated) in asked:
            continue
        note = _check(expression, stated)
        if note and note not in notes and "math check: " + note not in answer:
            notes.append(note)
    if not notes:
        return answer
    return answer.rstrip() + "\n\n" + "\n".join("JazAI's math check: " + n for n in notes[:MAX_NOTES])
