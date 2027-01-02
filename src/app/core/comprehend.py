"""What the user wants from a message, worked out by fixed rules, as a very short hint for the model.

engine.respond puts the hint at the very end of the system message, so that Ollama can still reuse its prompt
cache. Only the typed message and whether there was an earlier reply are read: never memory or library text.
Ordinary messages get no hint. When in doubt a rule stays quiet.
"""
from __future__ import annotations

import re

MAX_HINT = 199
_LONG = 600             # longer than this is usually pasted text, whose questions are not the user's
_START = "\n\nFor this reply: "

_QUOTED = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|(?<!\w)\'[^\'\n]*\'(?!\w)')

_NUMBERS = {word: value for value, word in enumerate(
    "two three four five six seven eight nine ten".split(), 2)}
_COUNT = r"(\d{1,2}|%s)" % "|".join(_NUMBERS)
_KINDS = (r"(?:ideas|ways|examples|options|tips|reasons|names|things|suggestions|steps|facts|questions|words|items|"
          r"books|movies|songs|recipes|meals|gifts|points|jokes|animals|fruits|colou?rs|countries|cities)")
_LIST = re.compile(
    r"(?:\A|\b(?:give|tell|write|make|need|want|show|suggest|name)(?: me| us)? )(?:(?:a|the) )?(?:short )?"
    r"(?:list of|top) " + _COUNT + r"\b"
    r"|(?:\A|[.?!,:] |\bplease |\bcan you |\bcould you |\bthen )(?:list|name|suggest) (?:me |us )?" + _COUNT +
    r" (?:[a-z-]+ ){0,2}?[a-z]+s\b"
    r"|\b(?:give|tell|write|need|want|suggest)(?: me| us)? " + _COUNT + r" (?:[a-z-]+ ){0,2}?" + _KINDS + r"\b", re.I)

_FORMATS = (
    (r"\b(?:in|with|using) (?:just |only )?(?:one|a single|1) word\b|\bone[- ]word (?:answer|reply)\b",
     "Answer in one word."),
    (r"\b(?:in|with) (?:just |only )?(?:one|a single|1) sentence\b|\bone[- ]sentence (?:answer|reply|summary)\b",
     "Answer in one sentence."),
    (r"\A(?:please )?briefly\b|\bbriefly[.?!]*\Z|\b(?:explain|tell me|describe|summari[sz]e|answer) briefly\b"
     r"|\b(?:keep it (?:short|brief)|short answer|be (?:brief|concise)|in (?:brief|a few words)|tl;?dr)\b",
     "Keep it very short."),
    (r"\bstep[- ]by[- ]step\b", "Give numbered steps."),
)

# Said about the last reply, so only looked for when there is one.
_WRONG = re.compile(
    r"\A(?:(?:no|nope|ugh|hey)\b[,.!]* *)?(?:"
    r"(?:that(?:'s| is| was)|you(?:'re| are)|your (?:last )?(?:answer|reply|math) (?:is|was)|(?:that|this) answer is) "
    r"(?:just |totally |completely |still )?(?:wrong|incorrect|not (?:right|correct|true|what i (?:asked|meant|wanted|said)))\b"
    r"|(?:wrong|incorrect|(?:please )?try again)[.! ]*\Z"
    r"|(?:still )?(?:wrong|incorrect)[,.!]"
    r"|not what i (?:asked|meant|wanted|said)\b"
    r"|you (?:got (?:it|that) wrong|(?:didn't|did not) (?:answer|understand|listen|read))\b)"
    r"|\A(?:no|nope)[,.!]+ *i (?:meant|said|asked)\b", re.I)
_FRUSTRATED = re.compile(
    r"\A(?:ugh+|argh+)\b|\bi(?:'m| am) (?:so |really |very |getting )?(?:frustrated|annoyed|fed up)\b"
    r"|\byou(?:'re| are) (?:so )?(?:useless|not helping)\b|\b(?:this|that) is (?:so )?(?:useless|not helping)\b", re.I)

_VAGUE = re.compile(
    r"(?:(?:hey|hi|ok|so|please|can you|could you|would you|will you)[, ]+)*(?:"
    r"(?:help(?: me)?|fix|do|check|change|sort)(?: (?:it|this|that|them))?(?: out)?"
    r"|help me with (?:it|this|that|something)|i (?:need|want) help(?: with (?:it|this|that|something))?"
    r"|i (?:have|'ve got|got) a (?:problem|question)"
    r"|(?:it|this|that) (?:doesn't|does not|won't|isn't|is not) work(?:ing)?|it(?:'s| is) broken|something(?:'s| is) wrong)"
    r"(?:[ ,]+(?:please|for me))?[ .?!]*", re.I)

_FOLLOW_UP = re.compile(
    r"\A(?:(?:ok|okay|so|and|but|also)[, ]+)*(?:"
    r"(?:what|how) about\b|what do you mean\b|tell me more\b|(?:any )?more (?:details?|examples?)\b"
    r"|why(?: is that| not)?[ ?!.]*\Z"
    r"|(?:explain|repeat|say|do|try|shorten|expand(?: on)?|simplify) (?:it|that|this)\b"
    r"|make (?:it|that|them) \w+|(?:shorter|longer|simpler|again)\b[ .?!]*\Z"
    r"|(?:the )?(?:first|second|third|last|other) one\b)"
    r"|\A(?:and|but) (?:what|which|who|when|where|why|how|is|are|does|do|can)\b"
    r"|\A(?:fix|check|change|do) (?:it|this|that|them)[ .?!]*\Z", re.I)

_VERBS = (r"(?:tell|give|list|name|write|explain|show|say|translate|summari[sz]e|convert|calculate|compare|suggest|"
          r"count|spell|define|describe|draft)")
_ASKS = r"(?:what|who|when|where|why|how|which)"
_LEAD = re.compile(
    r"\A(?:(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|then|next|finally|lastly|also|and|but|so|ok|okay|hey|hi|please|"
    r"plus|can you|could you|would you|will you)\b[,:]? *)+", re.I)
_BETWEEN = re.compile(
    r"(?:,? and(?: then| also)?|,? then|,? also|,? plus) (?=(?:please )?(?:%s|%s)\b)" % (_ASKS, _VERBS), re.I)
# "Answer both, in order" says how to answer; it is not one of the requests.
_ABOUT_ANSWERING = re.compile(r"(?:(?:answer|do) (?:both|all|these|each)\b|.*\bin (?:this )?order\Z)", re.I)


def requests_in(message):
    """The separate questions or requests in a message, in order."""
    held = []

    def hold(match):
        held.append(match[0])
        return "\x00%d\x00" % (len(held) - 1)

    text = _QUOTED.sub(hold, " ".join(message.replace("\u2019", "'").split()))
    found = []
    for sentence in re.split(r"(?<=[.?!;:]) +", text):
        question = sentence.endswith("?")
        for part in _BETWEEN.split(sentence):
            part = _LEAD.sub("", part.strip(" .?!;:,"))
            if len(part.split()) < 3 or _ABOUT_ANSWERING.match(part):
                continue
            if question or re.match(_VERBS + r"\b", part, re.I):
                found.append(re.sub("\x00(\\d+)\x00", lambda m: held[int(m[1])], part))
    return found


def _restated(parts, room):
    """"they ask N things", with the start of each one while there is room."""
    head = "Answer all %d requests in order" % len(parts)
    if len(parts) <= 4:
        each = (room - len(head) - 2) // len(parts) - 7       # 7: ' (1) ""'
        if each >= 12:
            listed = ""
            for number, part in enumerate(parts, 1):
                part = part.replace('"', "'")
                if len(part) > each:
                    part = part[:each - 2].rstrip() + ".."
                listed += ' (%d) "%s"' % (number, part)
            return head + ":" + listed + "."
    return head + "."


def hint(message, conversation=()):
    """"" for an ordinary message, otherwise a short addition to the end of the system message."""
    if len(message) > _LONG or "```" in message:
        return ""
    text = " ".join(message.replace("\u2019", "'").split())
    said = _QUOTED.sub("\"\"", text)              # words in quotes are talked about, not asked for
    replied = any(m.get("role") == "assistant" for m in conversation)

    notes = []
    if replied and _WRONG.search(said):
        notes.append("The user says your last reply was wrong. Recheck it and give the corrected answer.")
    elif _FRUSTRATED.search(said):
        notes.append("The user is frustrated. No long apology; give the fix directly.")
    elif replied and len(said.split()) <= 12 and _FOLLOW_UP.search(said):
        notes.append("This follows your last reply; 'it' or 'that' means what was just discussed.")
    elif not replied and _VAGUE.fullmatch(said):
        notes.append("The request is unclear. Ask one short question about what they mean; do not guess.")

    for pattern, note in _FORMATS:
        if re.search(pattern, said, re.I):
            notes.append(note)
    wanted = _LIST.search(said)
    if wanted:
        word = next(group for group in wanted.groups() if group)
        count = _NUMBERS.get(word.lower()) or int(word)
        if 2 <= count <= 20:
            notes.append("List exactly %d items." % count)

    parts = requests_in(message)
    if len(parts) > 1:
        notes.append(_restated(parts, MAX_HINT - len(_START) - sum(len(note) + 1 for note in notes)))

    result = ""
    for note in notes:
        if len(_START) + len(result) + len(note) + 1 <= MAX_HINT:
            result += (" " if result else "") + note
    return _START + result if result else ""
