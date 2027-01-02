"""Reading what the user is looking for: common typos, polite lead-ins and "i need ..." are tidied so that a lookup
reaches its fixed rule. Only the rules see the tidied words; the chat, the log and the AI model get what was typed.

It is on purpose narrow. The tidied form is used only if the message as typed matches no rule and the tidied one
matches a rule that looks something up or controls what the exact words would. It never reaches reminders, notes, lists,
sub tasks or home control, never changes the words searched for, and leaves quoted text and long messages alone.
"""
from __future__ import annotations

import re
from datetime import datetime

from app.core import (agenda, commands, guide_lookup, help_tools, obsidian_write, reminders, skill_app, skill_daily,
                      skill_math, subtasks, teardown, web_lookup)

# Not inside a file name, address or path ("verison.txt").
_ALONE = r"(?<![\w./\\'-])(?:%s)(?![\w/\\'-]|\.\w)"
_TYPOS = (("tel be|tell be|tel me", "tell me"), ("serach|seach|saerch", "search"), ("wik", "wiki"),
          ("dowload|donwload|downlod", "download"), ("verison|verson|vesion", "version"),
          ("pls|plz|plse", "please"), ("ur(?= (?:on|running)\\b)", "you're"), ("ur", "your"), ("u", "you"))
_POLITE = r"(?:hey|hi|hello|yo|ok|okay|please|can you|could you|would you|will you)"
_WANT = (r"(?:i(?:'m| am|m) (?:looking|searching) for|i(?: really)? (?:need|want)|i(?:'d| would) like|"
         r"(?:help me )?(?:find|get|grab|give|show|fetch)(?: me)?)")
_ABOUT_SOMEBODY = {"my", "your", "our", "his", "her", "their", "to", "with", "tour", "tv"}


def _tidy(text: str, name: str):
    """(the message with typos and politeness removed, what is asked for if it began with "i need" or "find me")."""
    t = " ".join(text.replace("\u2019", "'").split())
    for typed, meant in _TYPOS:
        t = re.sub(_ALONE % typed, meant, t, flags=re.I)
    names = "|".join(sorted({"jazai", "jaz", re.escape(name.lower())}, key=len, reverse=True))
    t = re.sub(r"^(?:(?:%s|%s)\b[,!:]? *)+" % (_POLITE, names), "", t, flags=re.I)
    t = re.sub(r"(?:[ ,]+(?:please|for me|thanks|thank you))*[ .?!]*$", "", t, flags=re.I)
    want = re.match(_WANT + r" (.+)", t, re.I)
    return t, want[1] if want else None


def _wanted(body: str) -> list:
    """Wordings the rules know for "a first aid guide" and "the ifixit english wiki"."""
    found = [body, "find " + body]
    match = re.fullmatch(r"(?:(?:a|an|the|some) )?((?:[\w'-]+ ){1,4}?)(guide|wiki)", body, re.I)
    if match and not _ABOUT_SOMEBODY & set(match[1].lower().split()):
        topic = match[1].strip()
        found.insert(0, ("find a guide on %s" if match[2].lower() == "guide" else "find %s zim") % topic)
    return found


def _looks_up(text: str, original: str, name: str, wanted: bool) -> bool:
    """Whether a rule that is safe to reach by a reworded message takes it. Nothing is run."""
    now = datetime.now()
    lists = (skill_daily._CLEAR, skill_daily._SHOW, skill_daily._REMOVE) + skill_daily._ADD
    if (subtasks.parse(text, name) is not None or obsidian_write.parse(text, name) is not None
            or reminders.parse(text, now, name) is not None or agenda.parse(text, now, name) is not None
            or teardown.parse(text) is not None
            or any(p.fullmatch(skill_daily._clean(text, name)) for p in lists)):
        return False
    said = set(re.findall(r"\w+", original.lower()))

    def own_words(query):                   # what is searched for must be what was typed
        return set(re.findall(r"\w+", query.lower())) <= said

    guide = guide_lookup.parse(text, name)
    if guide is not None:
        return own_words(guide.query)
    web = web_lookup.parse(text, name)
    if web is not None:
        return web.kind != "save" and not (wanted and web.kind != "wikipedia") and own_words(web.query)
    if skill_app.answer(text, name) is not None:
        return True
    action = commands.parse(text, commands.load_targets(), name)
    if action is not None:
        return action.kind in (("time", "date") if wanted else
                               ("time", "date", "timer", "volume", "media", "app", "folder", "site"))
    # "i need help" is about the person, not a request for the command list
    return not wanted and (help_tools.asked(text, name) or skill_math.answer(text, name) is not None
                           or skill_daily.answer(text, name) is not None)


def request(message: str, known, name: str = "JazAI") -> str:
    """The words to give the rules: the message itself, unless only a tidied form of it matches a rule.
    known(text) says whether a fixed rule already takes the message as typed."""
    text = (message or "").strip()
    if not text or len(text) > 200 or "\n" in text or re.search(r'["\u201c\u201d`]', text) or known(text):
        return message
    tidied, body = _tidy(text, name)
    for candidate, wanted in [(tidied, False)] + [(c, True) for c in (_wanted(body) if body else [])]:
        if candidate and candidate != text and _looks_up(candidate, text, name, wanted):
            return candidate
    return message
