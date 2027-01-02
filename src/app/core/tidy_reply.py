"""Tidies a model reply for the chat window: no greeting, closing offer or talk about its rules, no raw LaTeX.

Plain rules, no model. Changing what a reply means is far worse than leaving some filler in it, so code,
quoted words and anything the user asked to have written stay exactly as they are.
"""
from __future__ import annotations

import re

from app.core import verify_math

# The user wants a piece of text, or talks about this very wording: nothing in the reply is touched.
_LEAVE_ALONE = re.compile(
    r"\b(?:write|draft|compose|rewrite|reword|rephrase|proofread|translate|polish|edit|improve|say|reply|respond"
    r"|greet(?:ing)?s?|e-?mails?|letter|message|text|story|poem|speech|toast|card|invit\w+|script|dialog(?:ue)?"
    r"|conversation|role[- ]?play|pretend|act as|caption|post|tweet|bio|note|announcement|shorter|longer|formal"
    r"|casual|friendlier|another (?:one|version)|latex|system prompt|instructions?|rules|guidelines)\b", re.I)
_SMALL_TALK = re.compile(
    r"\W*(?:(?:hi|hello|hey|yo|thanks|thank you|thx|bye|goodbye|good (?:morning|afternoon|evening|night))"
    r"(?: (?:there|jazai|so much|very much|a lot))?\b\W*)+", re.I)
# The reply is itself a letter or an email, whatever was asked.
_IS_LETTER = re.compile(
    r"(?m)^[ \t*]*(?:Subject:|Dear |(?:Hi|Hello|Hey) [A-Z][\w ]*,[ \t*]*$"
    r"|(?:Best regards|Kind regards|Warm regards|Sincerely|Best|Cheers),[ \t*]*$)")

_NAME = r"(?:,? (?-i:[A-Z])\w+)?"
_OPENERS = [re.compile(r"\s*(?:" + pattern + r")(?=\s|\Z)[ \t]*\n*", re.I) for pattern in (
    r"(?:hello|hi|hey|greetings)(?: there)?" + _NAME + r"[!.]",
    r"(?:(?:that(?:'s|’s| is) (?:a )?)?(?:great|good|excellent|interesting|fantastic) question)" + _NAME + r"[!.]",
    r"(?:(?:sure|certainly|absolutely|of course)[,!.] )?I(?:'d| would|’d)? (?:can )?(?:be (?:happy|glad) to )?"
    r"(?:(?:certainly|definitely|absolutely) )?help(?: you)?(?: out)?"
    r"(?: (?:to )?(?:figure|work) (?:(?:that|this|it) out|out(?: (?!(?:but|not|only|if|unless|except)\b)[a-z'-]+){1,6}))?"
    r"(?: with (?:that|this|it|(?:your|the|this|that)(?: (?!(?:but|not|only|if|unless|except)\b)[a-z'-]+){1,4}))?[!.]",
    r"(?:(?:okay|ok|alright|all right|sure|great|so)[,!.]? )?(?:(?-i:[A-Z])\w+[,!.] )?let(?:'|’)?s "
    r"(?:break (?:this|that|it) down|dive in(?:to (?:this|it))?|take a look|get started"
    r"|walk through (?:this|that|it))(?: step[- ]by[- ]step)?[.!:]",
)]
# "Sure!" answers a yes-or-no question, so it only goes after other requests.
_AGREEING = re.compile(r"\s*(?:sure(?: thing)?|certainly|absolutely|of course)" + _NAME + r"!(?=\s)\s*", re.I)
_YES_OR_NO = re.compile(r"\W*(?:is|are|am|was|were|do|does|did|can|could|will|would|should|shall|may|might|has|have"
                        r"|had|isn't|aren't|don't|doesn't|can't|won't)\b|[^\n]*\b(?:right|correct)\s*\?", re.I)
_TURNS_BACK = re.compile(r"(?:but|however|although|though|unfortunately|that said|just not)\b", re.I)

# No digits, code or quoted words in a sentence that is taken away.
_REST = r"[^.!?\n\x00\d:]*"
_OFFER = (
    r"(?:(?:please )?(?:let me know|feel free to (?:ask|reach out)(?: me)?) (?:if|whether) "
    r"(?:you(?:'d|’d| would)? (?:like|want|need) (?:(?:any |some )?(?:more |further )?"
    r"(?:help|assistance|details|information|examples|clarification)\b"
    r"|me to (?:help|explain|elaborate|clarify|walk you through|go over)\b)"
    r"|you have (?:any )?(?:other |more |further )?questions\b)"
    r"|let me know (?:how (?:else )?I can (?:help|assist)\b)"
    r"|(?:I )?hope (?:this|that) helps\b"
    r"|is there anything else (?:I can (?:help|assist)|you(?:'d|’d| would) like)\b"
    r"|how (?:else )?(?:can|may) I (?:help|assist)(?: you)?\b"
    r"|would you like (?:(?:any |some )?(?:more |further )?(?:help|assistance|details|information|examples)\b"
    r"|me to (?:help|explain|elaborate|clarify|walk you through)\b))")
_CLOSER = re.compile(
    r"(?:\A|(?<=\n)|(?<=[.!?])(?<![\n \t]\d\.)[ \t]+)"
    r"(?!" + _REST + r"\b(?:tell|send|share|paste|give me)\b)" + _OFFER + _REST + r"[.!?]+[ \t]*(?:[🙂😊👍][ \t]*)?\s*\Z",
    re.I)

_RULES = (r"(?:(?:your|the|my) app(?:'|’)?s (?:rules|instructions)|(?:the |my )?system (?:prompt|instructions)"
          r"|my (?:instructions|guidelines))")
# "As mentioned in your app's rules, ...": only those words go, the rest of the sentence stays.
_ACCORDING = re.compile(
    r"\A(?:as (?:(?:mentioned|stated|noted|described|outlined|specified) (?:in|by) |per )|according to |per )"
    + _RULES + r", *", re.I)
_SELF_TALK = re.compile(
    r"\bthere(?:'s|’s| is) no need (?:for me )?to (?:open|call) (?:any )?tools\b"
    r"|\b(?:as (?:mentioned|stated|noted|described|outlined|specified) in|as per|according to) " + _RULES +
    r"|\b(?:my (?:instructions|guidelines)|(?:the |my )?system prompt) (?:say|says|tell|tells|ask|asks|require|requires)\b"
    r"|\bI(?: was| am|'m| have been) (?:instructed|told) (?:not )?to (?:answer|reply|respond|be (?:short|brief)|greet)\b",
    re.I)

_FENCE = re.compile(r"(?ms)^[ \t]*(?:(?:[-*•+]|\d{1,2}[.)])[ \t]+)?(```|~~~).*?(?:^[ \t]*\1[^\n]*$|\Z)")
_BLOCK = re.compile(r"(?m)^(?:    |\t|[ \t]*>)[^\n]*$")

_MATH = re.compile(
    r"\$\$(?P<a>(?:(?!\n[ \t]*\n)[^$\x00])+?)\$\$"
    r"|\\\[(?P<b>(?:(?!\n[ \t]*\n)[^\x00])+?)\\\]"
    r"|\\\((?P<c>[^\n\x00]+?)\\\)"
    r"|(?<![\\$\w])\$(?P<d>(?=\S)[^$\n\x00]+?(?<=[^\s\\]))\$(?![\d$])")
_SYMBOLS = {"times": "×", "div": "÷", "cdot": "×", "pm": "±", "approx": "≈", "le": "≤", "leq": "≤", "ge": "≥",
            "geq": "≥", "neq": "≠", "pi": "π", "rightarrow": "→", "to": "→", "quad": " ", "qquad": " "}
_GROUP = r"\{([^{}]*)\}"


def _bracketed(value):
    return value if re.fullmatch(r"\w+(?:\.\d+)?", value) else "(%s)" % value


def _fraction(match):
    text, start, end = match.string, match.start(), match.end()
    top, bottom = match.group(1).strip(), match.group(2).strip()
    value = "%s/%s" % (_bracketed(top), _bracketed(bottom))
    before, after = text[:start].rstrip(), text[end:].lstrip()
    mixed = before[-1:].isdigit() and top.isdigit() and bottom.isdigit()
    if before[-1:].isalnum() and not mixed:
        return match.group(0)                    # left as LaTeX: it could be read two ways
    if before.endswith(("/", "÷", "^", "-")) or after[:1].isalnum() or after.startswith(("^", "(")):
        value = "(%s)" % value
    return (" " if mixed else "") + value


def _plain_math(latex):
    """The formula as plain text, or None when any part of it has no sure plain form."""
    text = re.sub(r"\\(?:left|right)(?![a-zA-Z])", "", latex)
    text = re.sub(r"\^(?:\{\\circ\}|\\circ(?![a-zA-Z]))", "°", text)
    text = re.sub(r"(\d)(?=\\(?:text|mathrm|textbf)\{[A-Za-z])", r"\1 ", text)
    text = re.sub(r"\\(?:text|mathrm|textbf|boxed)" + _GROUP, r"\1", text)
    text = re.sub(r"\\[,;:! ]", " ", text).replace("\\%", "%").replace("\\$", "$")
    text = re.sub(r"\\([a-zA-Z]+)", lambda m: _SYMBOLS.get(m.group(1), m.group(0)), text)
    text = re.sub(r"([\^_])\{(\w)\}(?!\w)", r"\1\2", text)
    text = re.sub(r"\^\{([^{}\\]*)\}(?=(\w?))",
                  lambda m: "^" + (m.group(1) if m.group(1).isdigit() and not m.group(2) else "(%s)" % m.group(1)), text)
    text = re.sub(r"\\sqrt" + _GROUP + r"(?=(\w?))",
                  lambda m: "√" + (m.group(1) if re.fullmatch(r"\w+", m.group(1)) and not m.group(2)
                                   else "(%s)" % m.group(1)), text)
    text = re.sub(r"\\frac" + _GROUP + _GROUP, _fraction, text)
    if re.search(r"[\\{}&]", text):
        return None
    return " ".join(text.split())


def _math(match):
    inner = next(group for group in match.groups() if group is not None)
    # Dollar signs and brackets also mean money and footnotes.
    if not (re.search(r"\\[a-zA-Z]", inner) or re.search(r"[\w)] *[=^] *[-\w({]", inner)):
        return match.group(0)
    plain = _plain_math(inner)
    return match.group(0) if plain is None else plain


def _without_self_talk(line):
    parts = re.split(r"((?<=[.!?])[ \t]+)", line)
    kept = []
    for index in range(0, len(parts), 2):
        sentence, space = parts[index], parts[index + 1] if index + 1 < len(parts) else ""
        lead = _ACCORDING.match(sentence)
        if lead:
            rest = sentence[lead.end():]
            sentence = rest[:1].upper() + rest[1:]
        elif _SELF_TALK.search(sentence) and not re.search(r"[\d\x00:]", sentence):
            continue
        kept.append(sentence + space)
    return "".join(kept).rstrip() if len(kept) * 2 < len(parts) else "".join(kept)


def _without_opening(text, request):
    while True:
        patterns = _OPENERS if _YES_OR_NO.match(request) else _OPENERS + [_AGREEING]
        match = next((m for m in (p.match(text) for p in patterns) if m), None)
        if not match:
            return text
        rest = text[match.end():]
        if not rest.strip() or _TURNS_BACK.match(rest):
            return text
        text = rest


def tidy(answer: str, request: str = "") -> str:
    """The reply without filler and raw LaTeX. Unchanged when in doubt, and never empty."""
    if ("\x00" in answer or _LEAVE_ALONE.search(request) or _SMALL_TALK.fullmatch(request)
            or _IS_LETTER.search(answer)):
        return answer
    kept = []

    def hide(match):
        kept.append(match.group(0))
        return "\x00%d\x00" % (len(kept) - 1)

    text = answer
    for pattern in (_FENCE, _BLOCK, verify_math._QUOTED):
        text = pattern.sub(hide, text)
    masked = text
    text = _MATH.sub(_math, text)
    text = "\n".join(_without_self_talk(line) for line in text.split("\n"))
    text = _without_opening(text.lstrip("\r\n"), request)
    while True:
        shorter = _CLOSER.sub("", text).rstrip()
        if shorter == text.rstrip() or not shorter:
            break
        text = shorter
    if text.rstrip() == masked.rstrip():
        return answer
    # Newest first: a quote may hold the marker of a code span hidden before it.
    for number in range(len(kept) - 1, -1, -1):
        text = text.replace("\x00%d\x00" % number, kept[number])
    text = text.rstrip()
    return text if re.search(r"\w", text) else answer
