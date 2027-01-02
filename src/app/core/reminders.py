"""Reminders for JazAI: "remind me to call mom at 5 pm", "remind me in 20 minutes to stretch".

Like the other commands, reminders are understood by plain rules, not by the AI model, so only
what you type or say can create one. They are kept in %LOCALAPPDATA%\\JazAI\\config\\reminders.json,
so a reminder survives closing JazAI; one that came due while JazAI was closed is announced as
missed the next time it starts. Nothing here talks to the internet or to any calendar.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from app.core import safe_files
from app.core import platform_support as plat

MAX_TEXT = 200
MAX_PENDING = 100
MAX_AHEAD = timedelta(days=366)
LATE_AFTER = timedelta(minutes=2)

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
MONTH_ABBR = {m[:3]: i + 1 for i, m in enumerate(MONTHS)}
MONTH_ABBR["sept"] = 9
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
                "thirty": 30, "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60,
                "seventy": 70, "eighty": 80, "ninety": 90}
UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800}
LIST_WORDS = set("what whats what's are is show list read check tell me all of my the any upcoming pending current do i have got how many "
                 "there reminder reminders waiting left set today please out loud".split())
PART_HOURS = {"morning": 9, "afternoon": 15, "evening": 18}

_NUM = r"(?:\d+(?:\.\d+)?|" + "|".join(sorted((re.escape(w) for w in NUMBER_WORDS), key=len, reverse=True)) + r")"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)\b"    # not the "min" in a typo such as "minuts"
_MONTH = r"(?:" + "|".join(MONTHS + sorted(MONTH_ABBR, key=len, reverse=True)) + r")"
_DAYWORD = r"(?:(?:the )?day after tomorrow|today|tonight|tomorrow|" + "|".join(WEEKDAYS) + r")"
RE_REL = re.compile(r"\bin\s+(?:about\s+|around\s+)?((?:(?:half an? hour|an hour and a half|" + _NUM + r"\s*(?:and a half\s*)?" + _UNIT
                    + r")(?:\s*(?:,|and)?\s*)?)+)", re.I)
# "twenty five minutes" as one number
RE_COMPOUND = re.compile(r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[ -](one|two|three|four|five|six|seven|eight|nine)"
                         r"(?=\s+" + _UNIT + r"\b)", re.I)
RE_REL_PART = re.compile(r"(" + _NUM + r")\s*(and a half\s*)?(" + _UNIT + r")", re.I)
RE_CLOCK_AMPM = re.compile(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.I)
RE_CLOCK_AT = re.compile(r"\bat\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)(?::(\d{2}))?\b(?!\s*(?:am|pm))", re.I)
RE_NOON = re.compile(r"\b(?:at\s+)?(noon|midnight)\b", re.I)
RE_DAY = re.compile(r"\b(?:(on|next|this|coming)\s+)?(" + _DAYWORD + r")\b", re.I)
RE_PART = re.compile(r"\b(?:(?:this|in the)\s+)?(morning|afternoon|evening)\b", re.I)
RE_DATE_A = re.compile(r"\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + _MONTH + r")\b", re.I)
RE_DATE_B = re.compile(r"\b(?:on\s+)?(" + _MONTH + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)


# ------------------------------------------------------------ storage
def reminders_file() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI" / "config" / "reminders.json"


def _iso(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()


def _from_iso(text):
    try:
        value = datetime.fromisoformat(text)
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class ReminderStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else reminders_file()

    def _load(self):
        """Raises OSError when the file is there but cannot be read, so that nothing is saved over it."""
        try:
            data = json.loads(safe_files.read_text(self.path))
        except FileNotFoundError:
            return []
        except ValueError:
            safe_files.keep_damaged(self.path)
            return []
        items = []
        for entry in data if isinstance(data, list) else []:
            if not isinstance(entry, dict):
                continue
            due = _from_iso(entry.get("due"))
            text = entry.get("text")
            ident = entry.get("id")
            if due is None or not isinstance(text, str) or not text.strip() or not isinstance(ident, str):
                continue
            items.append({"id": ident, "text": text[:MAX_TEXT], "due": _iso(due)})
        return items

    def _save(self, items):
        safe_files.save_text(self.path, json.dumps(items, indent=2))

    def pending(self):
        return sorted(self._load(), key=lambda r: (r["due"], r["id"]))

    def add(self, text: str, due: datetime) -> dict:
        items = self._load()
        if len(items) >= MAX_PENDING:
            raise ValueError("You already have %d reminders waiting. Cancel a few first." % MAX_PENDING)
        item = {"id": uuid.uuid4().hex[:8], "text": text.strip()[:MAX_TEXT], "due": _iso(due)}
        items.append(item)
        self._save(items)
        return item

    def due(self, now: datetime):
        return [r for r in self.pending() if _from_iso(r["due"]) <= now]

    def remove(self, ident: str) -> bool:
        items = self._load()
        kept = [r for r in items if r["id"] != ident]
        if len(kept) == len(items):
            return False
        self._save(kept)
        return True

    def clear(self) -> int:
        count = len(self._load())
        self._save([])
        return count


# ------------------------------------------------------------ understanding text
@dataclass
class Request:
    kind: str                  # add list cancel unknown
    text: str = ""
    due: datetime | None = None
    number: int = 0            # cancel reminder N
    everything: bool = False   # cancel all
    match: str = ""            # cancel the one that mentions this
    message: str = ""          # for unknown


def _clean_speech(text: str) -> str:
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _number(word: str):
    word = word.lower().strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return float(word)
    return NUMBER_WORDS.get(word)


def _relative_seconds(phrase: str):
    phrase = re.sub(r"half an? hour", "30 minutes", phrase, flags=re.I)
    phrase = re.sub(r"an hour and a half", "90 minutes", phrase, flags=re.I)
    total, found = 0.0, False
    for number, half, unit in RE_REL_PART.findall(phrase):
        value = _number(number)
        if value is None:
            continue
        unit_seconds = UNIT_SECONDS[unit.lower().rstrip("s")]
        total += value * unit_seconds + (0.5 * unit_seconds if half else 0)
        found = True
    # Absurd amounts ("in 99999999999 weeks") are cut to ten years, which is still refused as too far ahead.
    return int(min(total, 10 * 366 * 86400)) if found else None


def _weekday_date(now: datetime, word: str, qualifier: str):
    target = WEEKDAYS.index(word.lower())
    ahead = (target - now.weekday()) % 7
    if qualifier.lower() == "next" and ahead == 0:
        ahead = 7
    return (now + timedelta(days=ahead)).date(), ahead == 0


def _month_number(name: str):
    name = name.lower()
    return MONTHS.index(name) + 1 if name in MONTHS else MONTH_ABBR.get(name[:3])


def extract_when(text: str, now: datetime):
    """Find the time in `text`. Returns (due, remaining_text) / (None, text) when there is no time /
    (error_message, None) when there is one that cannot be used."""
    spans, rel_seconds = [], None
    text = RE_COMPOUND.sub(lambda m: str(NUMBER_WORDS[m.group(1).lower()] + NUMBER_WORDS[m.group(2).lower()]), text)
    m = RE_REL.search(text)
    if m:
        rel_seconds = _relative_seconds(m.group(1))
        if rel_seconds is not None:
            spans.append(m.span())
    h24 = None
    minute = 0
    guessed = False
    bad_time = "I did not understand that time."
    m = RE_CLOCK_AMPM.search(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return bad_time, None
        h24 = hour % 12 + (12 if m.group(3).lower() == "pm" else 0)
        spans.append(m.span())
    else:
        m = RE_NOON.search(text)
        if m:
            h24 = 12 if m.group(1).lower() == "noon" else 0
            spans.append(m.span())
        else:
            m = RE_CLOCK_AT.search(text)
            if m:
                word = m.group(1).lower()
                hour = int(word) if word.isdigit() else NUMBER_WORDS[word]
                minute = int(m.group(2) or 0)
                if hour > 23 or minute > 59:
                    return bad_time, None
                h24 = hour
                guessed = 1 <= hour <= 11
                spans.append(m.span())
    explicit_clock = h24 is not None
    day_word = day_qualifier = None
    m = RE_DAY.search(text)
    if m and not _overlaps(m.span(), spans):
        day_qualifier, day_word = (m.group(1) or ""), m.group(2).lower()
        spans.append(m.span())
    part = None
    m = RE_PART.search(text)
    if m and not _overlaps(m.span(), spans):
        part = m.group(1).lower()
        spans.append(m.span())
    date = None
    m = RE_DATE_A.search(text)
    if m and not _overlaps(m.span(), spans):
        date = (int(m.group(1)), _month_number(m.group(2)))
        spans.append(m.span())
    else:
        m = RE_DATE_B.search(text)
        if m and not _overlaps(m.span(), spans):
            date = (int(m.group(2)), _month_number(m.group(1)))
            spans.append(m.span())
    if not spans:
        return None, text
    # "on the 5th" has no month: setting it for today would be a wrong reminder.
    if (date is None and day_word is None and rel_seconds is None
            and re.search(r"\bon (?:the )?\d{1,2}(?:st|nd|rd|th)(?=\s*(?:$|[,.]|(?:at|to)\b))", text, re.I)):
        return "Which month? Say it like for example \"remind me on 5 march at 3 pm to call mom\".", None
    if re.search(r"\byesterday\b", text, re.I):
        return "That time has already passed.", None

    remaining = _remove_spans(text, spans)
    clock_given = explicit_clock or part is not None or day_word == "tonight"

    # base day
    base = None
    today_named = False
    if rel_seconds is not None and not (clock_given and rel_seconds % 86400 == 0):
        due = now + timedelta(seconds=rel_seconds)
        return _check(due, now, remaining)
    if rel_seconds is not None:
        base = (now + timedelta(seconds=rel_seconds)).date()
    elif date is not None:
        day, month = date
        if month is None or not 1 <= day <= 31:
            return "I did not understand that date.", None
        year = now.year
        for candidate_year in (year, year + 1):
            try:
                candidate = datetime(candidate_year, month, day).date()
            except ValueError:
                return "I did not understand that date.", None
            if candidate >= now.date():
                base = candidate
                break
    elif day_word in ("today", "tonight"):
        base, today_named = now.date(), True
    elif day_word == "tomorrow":
        base = (now + timedelta(days=1)).date()
    elif day_word and day_word.endswith("day after tomorrow"):
        base = (now + timedelta(days=2)).date()
    elif day_word in WEEKDAYS:
        base, today_named = _weekday_date(now, day_word, day_qualifier)

    # clock
    if explicit_clock:
        h, mi = h24, minute
        if day_word == "tonight" and guessed:
            h, guessed = h + 12, False
    elif part is not None:
        h, mi, guessed = PART_HOURS[part], 0, False
    elif day_word == "tonight":
        h, mi, guessed = 20, 0, False
    elif base is not None and not today_named:
        h, mi, guessed = 9, 0, False
    elif base is not None and day_word in WEEKDAYS:
        base, h, mi, guessed = base + timedelta(days=7), 9, 0, False     # "on monday", said on a Monday
    else:
        return "What time today? Say it like for example \"remind me to %s at 5 pm\"." % (remaining.strip() or "call mom"), None
    if not 0 <= h <= 23:
        return bad_time, None

    if base is None:                              # a clock time with no day: the next time it happens
        candidates = [h] if not guessed else ([h, (h + 12) % 24] if h < 12 else [h])
        options = sorted(datetime.combine(now.date(), datetime.min.time()).replace(hour=c, minute=mi) for c in candidates)
        due = next((o for o in options if o > now), None)
        if due is None:
            tomorrow = now.date() + timedelta(days=1)
            hh = _guess_hour(h) if guessed else h
            due = datetime.combine(tomorrow, datetime.min.time()).replace(hour=hh, minute=mi)
        return _check(due, now, remaining)
    hh = _guess_hour(h) if guessed and not part else h
    due = datetime.combine(base, datetime.min.time()).replace(hour=hh, minute=mi)
    if due <= now and today_named and day_word in WEEKDAYS:
        due += timedelta(days=7)                  # "on friday", said on Friday after that time
    return _check(due, now, remaining)


def _guess_hour(h):
    """No am/pm on a later day: 7 to 11 is morning, 12 is noon, 1 to 6 is afternoon or evening."""
    if h == 12 or h > 12:
        return h
    return h if 7 <= h <= 11 else h + 12


def _overlaps(span, spans):
    return any(span[0] < b and a < span[1] for a, b in spans)


def _remove_spans(text, spans):
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + " " + text[b:]
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^(?:to|that|about|of|for|and|then)\s+", "", text, flags=re.I)
    text = re.sub(r"\s+(?:in|on|at|for|by|to|and|then|this|next|every)$", "", text, flags=re.I)
    return text.strip(" ,.;:-")


def _check(due, now, remaining):
    if due <= now:
        return "That time has already passed.", None
    if due - now > MAX_AHEAD:
        return "I can only remind you up to a year ahead.", None
    return due, remaining


def _reword(body: str, now: datetime) -> str:
    """Other ways of asking for a reminder ("wake me at 7", "in 5 minutes remind me to stretch") as "remind me ..."."""
    body = re.sub(r"^(?:don'?t forget to remind me|don'?t let me forget|ping me|alert me)\b", "remind me", body, flags=re.I)
    body = re.sub(r"^i need a reminder\b", "set a reminder", body, flags=re.I)
    later = re.match(r"^((?:in|at|on|today|tonight|tomorrow)\b.*?)[,\s]+remind me (to|that|about) (.+)$", body, flags=re.I)
    if later:
        due, remaining = extract_when(later.group(1), now)
        if due is not None and not remaining:           # everything before "remind me" is the time
            return "remind me %s %s %s" % (later.group(2), later.group(3), later.group(1))
    wake = (re.match(r"^wake me(?: up)?\s+((?:at|in|tomorrow)\b.*)$", body, flags=re.I)
            or re.match(r"^(?:set|create|make)(?: me)?(?: an| the| my)? alarm (?:for|at) ((?:\d|noon|midnight).*)$", body, flags=re.I))
    if not wake or (body.lower().startswith("set") and re.search(r"\d\s*" + _UNIT + r"\b", wake.group(1), re.I)):
        return body                                     # "an alarm for 10 minutes" is a timer
    when = wake.group(1)
    if not re.match(r"in\b", when, re.I):               # getting up: "at 7" means in the morning
        when = re.sub(r"^(?:at )?", "at ", when, flags=re.I)
        when = re.sub(r"^at (1[01]|[1-9])(:\d\d)?(?!\d|:|\s*[ap]\.?m)", r"at \1\2 am", when, flags=re.I)
    return "remind me to wake up " + when


def parse(text: str, now: datetime | None = None, name: str = "JazAI"):
    """Return a Request if the text is about reminders, otherwise None (ordinary chat)."""
    now = now or datetime.now()
    raw = _clean_speech(text)
    if not raw or len(raw.split()) > 40:
        return None
    names = "|".join(sorted({re.escape("jazai"), re.escape(name.lower())}, key=len, reverse=True))
    body = re.sub(r"^(?:(?:hey|ok|okay)\s+)?(?:(?:%s)[,\s]+)?" % names, "", raw, flags=re.I)
    body = re.sub(r"^(?:please\s+|pls\s+|plz\s+|can you\s+|could you\s+|will you\s+|i (?:need|want) you to\s+(?=remind\b))+", "", body, flags=re.I)
    body = re.sub(r"\b(?:tomorow|tommorow|tommorrow|tomorrrow|tomarrow|tmrw|tmr)\b", "tomorrow", body, flags=re.I)
    body = _reword(body, now)
    if re.fullmatch(r"(?:cancel|delete) (?:my |the )?(?:wake[ -]?up )?alarm[.!]?", body, flags=re.I):
        return Request("cancel", match="wake up")
    lowered = re.sub(r"[^\w\s']+", " ", body.lower())
    lowered = re.sub(r"\s+", " ", lowered).strip()

    add = re.match(r"^(?:remind me\b[,:]?\s*(?:to |that |about |of )?|(?:set|add|make|create)(?: me)?(?: a| another)? reminder\b[,:]?\s*(?:to |for |that |about |of )?)(.*)$", body, flags=re.I)
    if add:
        rest = add.group(1).strip()
        if re.search(r"\bevery ?(?:day|morning|afternoon|evening|night|week|month|year|hour|weekday|" + "|".join(WEEKDAYS) + r")\b",
                     rest, re.I):
            return Request("unknown", message="I cannot repeat reminders yet, so nothing was set. Say it for one time, "
                                              'like for example "remind me to water the plants at 9 am tomorrow".')
        due, remaining = extract_when(rest, now)
        if due is None:
            vague = re.match(r"(?:in (?:\d|a (?:few|couple|bit|while))|later\b|soon\b|next (?:week|month)\b)", rest, re.I)
            if not vague and not re.match(r"^(?:remind me\s*[,:]?\s*to\b|(?:set|add|make|create)\b)", body, flags=re.I):
                return None                       # "remind me how to tie a tie" is an ordinary question
            return Request("unknown", message="When should I remind you? Say it like for example \"remind me to call mom in 20 minutes\".")
        if isinstance(due, str):
            return Request("unknown", message=due)
        if not remaining:
            return Request("unknown", message="What should I remind you about? Say it like for example \"remind me to call mom at 5 pm\".")
        return Request("add", text=remaining[:MAX_TEXT], due=due)

    if re.search(r"\breminders?\b", lowered):
        if re.match(r"^(?:cancel|delete|remove|clear|forget)\b", lowered):
            if re.search(r"\b(all|every|everything)\b", lowered) or re.fullmatch(r"(?:clear|cancel|delete) (?:my |the )?reminders", lowered):
                return Request("cancel", everything=True)
            # only a number that names the reminder: not the 5 in "my 5 pm reminder" or the 2 in "to buy 2 eggs"
            n = (re.search(r"\breminders? (?:(?:number|no) )?(\d{1,3})(?: please)?$", lowered)
                 or re.search(r"\b(?:number|no) (\d{1,3})\b", lowered)
                 or re.fullmatch(r"\w+ (\d{1,3})(?: (?:from|of) (?:my |the )?reminders?)?", lowered))
            if n:
                return Request("cancel", number=int(n.group(1)))
            tail = re.search(r"\breminders?\b\s*(?:to |about |for |that )?(.*)$", lowered)
            wanted = tail.group(1).strip() if tail else ""
            if wanted:
                return Request("cancel", match=wanted)
            return Request("unknown", message="Which reminder? Say its number, like for example \"cancel reminder 2\". To see them, say it like for example \"list my reminders\".")
        if set(lowered.split()) <= LIST_WORDS:
            return Request("list")
    return None


# ------------------------------------------------------------ answering
def describe_when(due: datetime, now: datetime) -> str:
    clock = due.strftime("%I:%M %p").lstrip("0")
    delta = due - now
    if due.date() == now.date():
        if delta < timedelta(hours=1):
            minutes = max(1, int(delta.total_seconds() // 60))
            return "in %d minute%s, at %s" % (minutes, "" if minutes == 1 else "s", clock)
        return "today at " + clock
    if due.date() == (now + timedelta(days=1)).date():
        return "tomorrow at " + clock
    if delta < timedelta(days=6):
        return "on %s at %s" % (due.strftime("%A"), clock)
    return "on %s at %s" % (due.strftime("%A %d %B").replace(" 0", " "), clock)


def respond(store: ReminderStore, request: Request, now: datetime | None = None) -> str:
    now = now or datetime.now()
    if request.kind == "unknown":
        return request.message
    if request.kind == "add":
        try:
            store.add(request.text, request.due)
        except ValueError as error:
            return str(error)
        return "Okay, I will remind you to %s %s." % (request.text, describe_when(request.due, now))
    items = store.pending()
    if request.kind == "list":
        if not items:
            return "You have no reminders waiting."
        lines = ["%d. %s, %s" % (i + 1, r["text"], describe_when(_from_iso(r["due"]), now)) for i, r in enumerate(items[:10])]
        more = " (and %d more)" % (len(items) - 10) if len(items) > 10 else ""
        return "You have %d reminder%s: %s%s" % (len(items), "" if len(items) == 1 else "s", "; ".join(lines), more)
    if request.kind == "cancel":
        if request.everything:
            count = store.clear()
            return "Cleared %d reminder%s." % (count, "" if count == 1 else "s") if count else "You have no reminders waiting."
        if request.number:
            if not 1 <= request.number <= len(items):
                return "You have %d reminder%s waiting, so there is no number %d." % (len(items), "" if len(items) == 1 else "s", request.number)
            item = items[request.number - 1]
            store.remove(item["id"])
            return "Cancelled the reminder to %s." % item["text"]
        found = [r for r in items if request.match in r["text"].lower()]
        if len(found) == 1:
            store.remove(found[0]["id"])
            return "Cancelled the reminder to %s." % found[0]["text"]
        if not found:
            return "I could not find a reminder about that. Say list my reminders to see them."
        return "More than one reminder matches. Say cancel reminder, then its number."
    return "I can't do that."


def alert_text(item: dict, now: datetime | None = None) -> str:
    now = now or datetime.now()
    due = _from_iso(item["due"])
    if due is not None and now - due > LATE_AFTER:
        return "Missed reminder: %s. It was due %s." % (item["text"], describe_when_past(due, now))
    return "Reminder: %s." % item["text"]


def describe_when_past(due: datetime, now: datetime) -> str:
    clock = due.strftime("%I:%M %p").lstrip("0")
    if due.date() == now.date():
        return "today at " + clock
    if due.date() == (now - timedelta(days=1)).date():
        return "yesterday at " + clock
    return "on %s at %s" % (due.strftime("%A %d %B").replace(" 0", " "), clock)
