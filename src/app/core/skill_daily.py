"""Everyday requests answered by fixed rules: shopping and to-do lists, date questions, coin, dice, random numbers.

Only a whole message in one of the wordings below is answered; anything else is ordinary chat (None).
Lists are kept in <JazAI folder>/config/lists.json. Nothing here talks to the internet.
"""
from __future__ import annotations

import json
import os
import random
import re
from datetime import date, timedelta
from pathlib import Path

from app.core import safe_files
from app.core import platform_support as plat

MAX_MESSAGE = 500
MAX_ITEM = 100
MAX_ITEMS = 100
MAX_FILE = 1_000_000
MAX_DICE = 100
MAX_SIDES = 1000
MAX_NUMBER = 10 ** 12
MAX_OFFSET = 100_000

EXAMPLES: tuple[str, ...] = (
    "add milk to my shopping list",
    "put eggs, bread on my grocery list",
    "what's on my shopping list",
    "remove milk from my shopping list",
    "add call the bank to my to-do list",
    "show my to do list",
    "clear my shopping list",
    "clear my to do list",
    "how many days until christmas",
    "how many days until march 3",
    "what day of the week is july 4 2027",
    "what's the date in 45 days",
    "flip a coin",
    "roll a die",
    "roll 2d6",
    "pick a random number between 1 and 100",
)

_LIST = r"(?P<list>shopping|grocery|groceries|to[ -]?do) list"
_MINE = r"(?:(?:my|the) )?"
_ADD = (re.compile(r"add (?P<items>.+?) (?:to|onto) " + _MINE + _LIST, re.I),
        re.compile(r"put (?P<items>.+?) (?:on|onto) " + _MINE + _LIST, re.I))
_REMOVE = re.compile(r"(?:remove|delete|take(?: off)?|cross(?: off| out)?) (?P<items>.+?) (?:from|off|off of) " + _MINE + _LIST, re.I)
_SHOW = re.compile(r"(?:(?:show|read)(?: me)?(?: out)? " + _MINE + r"|list " + _MINE
                   + r"|(?:what(?:'s| is| do i have)|do i have anything) on " + _MINE + r"|(?:my )?)" + _LIST + r"(?: (?:for )?today)?", re.I)
_CLEAR = re.compile(r"(?:clear|empty) my " + _LIST, re.I)
_VAGUE = {"it", "that", "this", "them", "these", "those", "something", "anything"}

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
           "october", "november", "december"]
_MONTH = r"(?:" + "|".join(_MONTHS) + r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"
_HOLIDAYS = {"christmas": (12, 25), "xmas": (12, 25), "christmas day": (12, 25), "christmas eve": (12, 24),
             "new year": (1, 1), "new years": (1, 1), "new year's": (1, 1), "new year's day": (1, 1),
             "new years day": (1, 1), "new year's eve": (12, 31), "new years eve": (12, 31),
             "halloween": (10, 31), "valentine's day": (2, 14), "valentines day": (2, 14)}
_DATE_A = re.compile(r"(?P<month>" + _MONTH + r") (?P<day>\d{1,2})(?:st|nd|rd|th)?(?:,? (?P<year>\d{4}))?", re.I)
_DATE_B = re.compile(r"(?:the )?(?P<day>\d{1,2})(?:st|nd|rd|th)?(?: of)? (?P<month>" + _MONTH
                     + r")(?:,? (?P<year>\d{4}))?", re.I)
_UNTIL = re.compile(r"(?:how many days (?:(?:are )?(?:there |left )?)|how long (?:is it )?|days )(?:until|till|til|to|before) "
                    r"(?P<when>.+)", re.I)
_NEAR = re.compile(r"(?:what(?:'s| is| was| will be) (?:the date (?P<a>tomorrow|yesterday)|(?P<b>tomorrow|yesterday)(?:'s|s) date)"
                   r"|what (?:day|date) (?:is|was|will) (?:it )?(?:be )?(?P<c>tomorrow|yesterday))", re.I)
_WEEKDAY = re.compile(r"what day(?: of the week)? (?:is|was|will) (?P<when>.+?)(?: be| fall on| on)?", re.I)
_OFFSET = re.compile(r"(?:what(?:'s| is| will be) the date|what date (?:is it|will it be))(?: be)? "
                     r"(?:in (?P<a>\d{1,6}) (?P<ua>days?|weeks?)(?: from (?:now|today))?"
                     r"|(?P<b>\d{1,6}) (?P<ub>days?|weeks?) from (?:now|today))", re.I)

_COIN = re.compile(r"(?:(?:flip|toss) (?:a )?coin|coin (?:flip|toss)|heads or tails)", re.I)
_DICE = re.compile(r"roll (?:(?P<count>\d{1,4}|a|an|one|two|three|four|five|six|the) )?(?:die|dice)", re.I)
_NDN = re.compile(r"roll (?:an? )?(?P<count>\d{1,4})? ?d ?(?P<sides>\d{1,6})", re.I)
_RANDOM = re.compile(r"(?:(?:pick|choose|give me|generate) )?(?:(?:a )?random number|(?<= )a number) "
                     r"(?:between|from) (?P<low>-?\d{1,15}) (?:and|to) (?P<high>-?\d{1,15})", re.I)
_WORDS = {"a": 1, "an": 1, "the": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def _today() -> date:
    return date.today()


def lists_file() -> Path:
    return plat.local_dir() / "config" / "lists.json"


def _clean(text: str, name: str) -> str:
    text = text.replace("\u2019", "'").strip()
    if not text or len(text) > MAX_MESSAGE or "\n" in text:
        return ""
    text = re.sub(r"[ \t]+", " ", text)
    names = "|".join(re.escape(n) for n in sorted({"jazai", name}, key=len, reverse=True) if n)
    text = re.sub(r"^(?:(?:hey|ok|okay|hi|hello|yo) )?(?:%s)\b[,:]? *" % names, "", text, flags=re.I)
    text = re.sub(r"^whats\b", "what's", text, flags=re.I)
    text = re.sub(r"\bshop(?:ing|pping) list\b", "shopping list", text, flags=re.I)
    text = re.sub(r"^(?:(?:please|can you|could you|will you),? )+", "", text, flags=re.I)
    text = re.sub(r"[ .?!]+$", "", text)
    return re.sub(r",? please$", "", text, flags=re.I)


# ------------------------------------------------------------ lists
class _Damaged(Exception):
    pass


def _load() -> dict:
    """Raises OSError when the file cannot be opened, _Damaged when its contents are not our lists."""
    path = lists_file()
    try:
        if path.stat().st_size > MAX_FILE:
            raise _Damaged
        data = json.loads(safe_files.read_text(path))
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        raise _Damaged
    if not isinstance(data, dict) or not all(
            isinstance(v, list) and all(isinstance(i, str) for i in v) for v in data.values()):
        raise _Damaged
    return data


def _set_aside() -> str:
    """Rename a damaged file to a name not yet used, so no earlier copy is overwritten."""
    path = lists_file()
    number = 1
    while True:
        kept = path.with_name("%s.damaged%d" % (path.name, number))
        if not kept.exists():
            os.rename(path, kept)
            return kept.name
        number += 1


_ONE_THING = re.compile(r"mac and cheese|macaroni and cheese|salt and pepper|fish and chips|peanut butter and jelly", re.I)


def _split(items: str) -> list:
    """Commas and "and" separate items, except in a few names such as "mac and cheese"."""
    held = _ONE_THING.sub(lambda m: m.group(0).replace(" and ", "\0"), items)
    parts = [re.sub(r"^and ", "", p.strip(), flags=re.I) for p in re.split(r",| and ", held)]
    return [p.replace("\0", " and ").strip() for p in parts if p.strip()]


def _list_answer(action: str, kind: str, items: str = "") -> str:
    key = "todo" if kind.lower().startswith("to") else "shopping"
    label = "to-do list" if key == "todo" else "shopping list"
    note = ""
    try:
        try:
            data = _load()
        except _Damaged:
            if action != "add":
                return "Your saved lists file could not be read, so I left it as it is: %s" % lists_file()
            note = " The old lists file could not be read; I kept it as %s." % _set_aside()
            data = {}
        current = data.get(key, [])
        if action == "show":
            if not current:
                return "Your %s is empty." % label
            return "Your %s: %s" % (label, "; ".join("%d. %s" % (n, i) for n, i in enumerate(current, 1)))
        if action == "clear":
            if not current:
                return "Your %s is already empty." % label
            data[key] = []
            reply = "Cleared your %s." % label
        elif action == "add":
            new = []
            seen = {i.lower() for i in current}
            for item in _split(items):
                if len(item) > MAX_ITEM:
                    return "That item is too long. Keep each one under %d characters." % MAX_ITEM + note
                if item.lower() not in seen:
                    seen.add(item.lower())
                    new.append(item)
            if not new:
                return "That is already on your %s." % label + note
            if len(current) + len(new) > MAX_ITEMS:
                return "Your %s can hold %d items. Remove a few first." % (label, MAX_ITEMS) + note
            data[key] = current + new
            reply = "Added %s to your %s." % (", ".join(new), label)
        else:
            wanted = {i.lower() for i in _split(items)}
            gone = [i for i in current if i.lower() in wanted]
            if not gone:
                return "I could not find that on your %s." % label
            data[key] = [i for i in current if i.lower() not in wanted]
            reply = "Removed %s from your %s." % (", ".join(gone), label)
        safe_files.save_text(lists_file(), json.dumps(data, indent=2))
    except OSError:
        return "I could not open or save your lists just now, so nothing was changed."
    return reply + note


# ------------------------------------------------------------ dates
def _say(day: date) -> str:
    return "%s, %d %s %d" % (day.strftime("%A"), day.day, day.strftime("%B"), day.year)


def _find_date(words: str, today: date, past: bool = False):
    """A date, None when the words are not a date, or a message when the date does not exist.
    Without a year it is the next time that day comes (with past, the last time it came), today included."""
    words = words.lower()
    year = None
    holiday = re.fullmatch(r"(.+?)(?: (\d{4}))?", words)
    if holiday and holiday.group(1) in _HOLIDAYS:
        month, day = _HOLIDAYS[holiday.group(1)]
        year = holiday.group(2)
    else:
        match = _DATE_A.fullmatch(words) or _DATE_B.fullmatch(words)
        if not match:
            return None
        month = [m[:3] for m in _MONTHS].index(match.group("month")[:3]) + 1
        day, year = int(match.group("day")), match.group("year")
    step = -1 if past else 1
    years = [int(year)] if year else range(today.year, today.year + 9 * step, step)   # 29 February can be 8 years off
    for candidate in years:
        try:
            found = date(candidate, month, day)
        except ValueError:
            continue
        if year or (found <= today if past else found >= today):
            return found
    return "There is no such date."


def _date_answer(text: str):
    today = _today()
    match = _NEAR.fullmatch(text)
    if match:
        word = next(g for g in match.groups() if g).lower()
        ahead = word == "tomorrow"
        return "%s %s %s." % (word.capitalize(), "is" if ahead else "was", _say(today + timedelta(days=1 if ahead else -1)))
    match = _OFFSET.fullmatch(text)
    if match:
        count = int(match.group("a") or match.group("b"))
        unit = (match.group("ua") or match.group("ub")).lower()
        days = count * (7 if unit.startswith("week") else 1)
        if days > MAX_OFFSET:
            return "That is too far ahead for me."
        return "In %d %s it will be %s." % (count, unit.rstrip("s") + ("" if count == 1 else "s"),
                                            _say(today + timedelta(days=days)))
    until = _UNTIL.fullmatch(text)
    match = until or _WEEKDAY.fullmatch(text)
    if not match:
        return None
    past = not until and re.match(r"what day(?: of the week)? was ", text, re.I) is not None
    found = _find_date(match.group("when"), today, past)
    if found is None or isinstance(found, str):
        return found
    if not until:
        verb = "was" if past or found < today else "is"
        return "%d %s %d %s a %s." % (found.day, found.strftime("%B"), found.year, verb, found.strftime("%A"))
    days = (found - today).days
    if days == 0:
        return "That is today, %s." % _say(found)
    plural = "" if abs(days) == 1 else "s"
    if days < 0:
        return "That was %d day%s ago, on %s." % (-days, plural, _say(found))
    return "%d day%s until %s." % (days, plural, _say(found))


# ------------------------------------------------------------ chance
def _chance_answer(text: str):
    if _COIN.fullmatch(text):
        return random.choice(("Heads.", "Tails."))
    match = _DICE.fullmatch(text) or _NDN.fullmatch(text)
    if match:
        word = (match.group("count") or "1").lower()
        count = _WORDS[word] if word in _WORDS else int(word)
        sides = int(match.groupdict().get("sides") or 6)
        if not 1 <= count <= MAX_DICE or not 2 <= sides <= MAX_SIDES:
            return "I can roll 1 to %d dice with 2 to %d sides." % (MAX_DICE, MAX_SIDES)
        rolls = [random.randint(1, sides) for _ in range(count)]
        if count == 1:
            return "You rolled %d." % rolls[0]
        return "You rolled %s, total %d." % (", ".join(map(str, rolls)), sum(rolls))
    match = _RANDOM.fullmatch(text)
    if match:
        low, high = sorted((int(match.group("low")), int(match.group("high"))))
        if max(abs(low), abs(high)) > MAX_NUMBER:
            return "Those numbers are too large for me."
        return "Your number is %d." % random.randint(low, high)
    return None


def answer(text: str, name: str = "JazAI") -> str | None:
    """The reply, or None for ordinary chat."""
    text = _clean(text, name)
    if not text:
        return None
    match = _CLEAR.fullmatch(text)
    if match:
        return _list_answer("clear", match.group("list"))
    match = _SHOW.fullmatch(text)
    if match:
        return _list_answer("show", match.group("list"))
    for action, pattern in (("add", _ADD[0]), ("add", _ADD[1]), ("remove", _REMOVE)):
        match = pattern.fullmatch(text)
        if match:
            items = match.group("items").strip()
            if items.lower() in _VAGUE or not _split(items):
                return None                      # "add that to my list" needs the conversation
            if items.lower() in ("all", "everything"):
                return _list_answer("clear", match.group("list")) if action == "remove" else None
            return _list_answer(action, match.group("list"), items)
    return _date_answer(text) or _chance_answer(text)
