"""Calendar for JazAI: "what's on my calendar today?", "what's my next meeting?".

JazAI reads one calendar file (.ics) that you choose in Settings > Calendar. Every calendar app can export one
(Google Calendar, Outlook, Apple Calendar, Thunderbird). There is no account, no sign-in and no internet access:
the file is read on your computer each time you ask, so re-export it when you want newer events.

Like reminders and commands, questions are understood by plain rules, not by the AI model, and the text of an event
is only ever shown or spoken back; it is never treated as a command. Repeating events (daily, weekly, monthly,
yearly) are supported; very unusual repeat rules are shown on their first date only.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
MAX_STEPS = 4000
MAX_LINES = 12
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
BYDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


# ------------------------------------------------------------ settings
def settings_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "JazAI" / "config" / "calendar.json"


def load_file() -> str:
    try:
        value = json.loads(settings_file().read_text(encoding="utf-8-sig")).get("file", "")
        return value if isinstance(value, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def save_file(path: str) -> None:
    target = settings_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"file": path}, indent=2), encoding="utf-8")


# ------------------------------------------------------------ reading .ics
@dataclass
class Event:
    summary: str
    start: datetime
    end: datetime
    all_day: bool = False
    location: str = ""
    uid: str = ""
    rrule: dict = field(default_factory=dict)
    exdates: set = field(default_factory=set)
    recurrence_id: datetime | None = None


def unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def split_property(line: str):
    head, sep, value = line.partition(":")
    if not sep:
        return None
    parts = head.split(";")
    params = {}
    for part in parts[1:]:
        key, _, val = part.partition("=")
        params[key.upper()] = val.strip('"')
    return parts[0].upper(), params, value


def unescape(value: str) -> str:
    return (value.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\"))


def clean(value: str, limit: int = 90) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]", " ", unescape(value))
    value = " ".join(value.split())
    return value if len(value) <= limit else value[: limit - 3].rstrip() + "..."


def parse_when(value: str, params: dict):
    """Returns (naive local datetime, is_all_day) or None."""
    value = value.strip()
    try:
        if params.get("VALUE") == "DATE" or (len(value) == 8 and value.isdigit()):
            return datetime.strptime(value[:8], "%Y%m%d"), True
        stamp = datetime.strptime(value.rstrip("Zz")[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        return None
    if value.endswith(("Z", "z")):
        return stamp.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None), False
    zone = params.get("TZID")
    if zone:
        try:
            from zoneinfo import ZoneInfo
            return stamp.replace(tzinfo=ZoneInfo(zone)).astimezone().replace(tzinfo=None), False
        except Exception:
            pass                                # no time zone data: treat as your local time
    return stamp, False


def parse_duration(value: str):
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
    if not m:
        return None
    sign = -1 if m.group(1) == "-" else 1
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    return sign * timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)


def parse_rrule(value: str) -> dict:
    rule = {}
    for part in value.split(";"):
        key, _, val = part.partition("=")
        rule[key.upper()] = val
    return rule


def parse_ics(text: str) -> list[Event]:
    events: list[Event] = []
    current: dict | None = None
    for line in unfold(text):
        if line.upper() == "BEGIN:VEVENT":
            current = {"exdates": set()}
            continue
        if line.upper() == "END:VEVENT":
            event = _finish(current)
            if event:
                events.append(event)
            current = None
            continue
        if current is None:
            continue
        prop = split_property(line)
        if not prop:
            continue
        name, params, value = prop
        if name in ("SUMMARY", "LOCATION", "UID", "RRULE", "DURATION"):
            current.setdefault(name, value)
        elif name in ("DTSTART", "DTEND", "RECURRENCE-ID"):
            current.setdefault(name, parse_when(value, params))
        elif name == "EXDATE":
            for item in value.split(","):
                when = parse_when(item, params)
                if when:
                    current["exdates"].add(when[0])
        elif name == "STATUS" and value.upper() == "CANCELLED":
            current["cancelled"] = True
    return events


def _finish(current):
    if not current or current.get("cancelled") or not current.get("DTSTART"):
        return None
    start, all_day = current["DTSTART"]
    if current.get("DTEND"):
        end = current["DTEND"][0]
    elif current.get("DURATION") and parse_duration(current["DURATION"]):
        end = start + parse_duration(current["DURATION"])
    else:
        end = start + (timedelta(days=1) if all_day else timedelta(0))
    if end < start:
        end = start
    rid = current.get("RECURRENCE-ID")
    return Event(summary=clean(current.get("SUMMARY", "")) or "(no title)", start=start, end=end, all_day=all_day,
                 location=clean(current.get("LOCATION", ""), 60), uid=current.get("UID", ""),
                 rrule=parse_rrule(current["RRULE"]) if current.get("RRULE") else {},
                 exdates=current["exdates"], recurrence_id=rid[0] if rid else None)


# ------------------------------------------------------------ repeating events
def _add_months(base: datetime, months: int):
    index = base.year * 12 + base.month - 1 + months
    year, month = divmod(index, 12)
    try:
        return base.replace(year=year, month=month + 1)
    except ValueError:
        return None


def _candidates(event: Event):
    rule = event.rrule
    freq = rule.get("FREQ", "").upper()
    interval = max(1, int(rule["INTERVAL"])) if rule.get("INTERVAL", "").isdigit() else 1
    base = event.start
    if freq == "DAILY":
        for k in range(MAX_STEPS):
            yield base + timedelta(days=k * interval)
    elif freq == "WEEKLY":
        days = sorted({BYDAY[d[-2:]] for d in rule.get("BYDAY", "").upper().split(",") if d[-2:] in BYDAY}) or [base.weekday()]
        monday = base - timedelta(days=base.weekday())
        for k in range(MAX_STEPS):
            week = monday + timedelta(weeks=k * interval)
            for d in days:
                yield week + timedelta(days=d)
    elif freq == "MONTHLY":
        for k in range(MAX_STEPS):
            when = _add_months(base, k * interval)
            if when is not None:
                yield when
    elif freq == "YEARLY":
        for k in range(MAX_STEPS):
            when = _add_months(base, 12 * k * interval)
            if when is not None:
                yield when
    else:
        yield base


def occurrences(event: Event, start: datetime, end: datetime):
    """(start, end) pairs of this event that overlap [start, end)."""
    length = max(event.end - event.start, timedelta(minutes=1))
    found = []
    if not event.rrule:
        if event.start < end and event.start + length > start:
            found.append((event.start, event.start + (event.end - event.start)))
        return found
    until = None
    if event.rrule.get("UNTIL"):
        parsed = parse_when(event.rrule["UNTIL"], {})
        until = parsed[0] + (timedelta(days=1) if parsed[1] else timedelta(0)) if parsed else None
    count = int(event.rrule["COUNT"]) if event.rrule.get("COUNT", "").isdigit() else None
    seen = 0
    for candidate in _candidates(event):
        if candidate < event.start:
            continue
        if (until and candidate > until) or (count is not None and seen >= count) or candidate >= end:
            break
        seen += 1
        if candidate in event.exdates:
            continue
        if candidate + length > start:
            found.append((candidate, candidate + (event.end - event.start)))
    return found


def events_between(events: list[Event], start: datetime, end: datetime):
    """Sorted list of (start, end, event) for everything that happens in [start, end)."""
    moved: dict[str, set] = {}
    for event in events:
        if event.recurrence_id is not None and event.uid:
            moved.setdefault(event.uid, set()).add(event.recurrence_id)
    out = []
    for event in events:
        if event.uid in moved and event.rrule:
            event.exdates |= moved[event.uid]
        for s, e in occurrences(event, start, end):
            out.append((s, e, event))
    out.sort(key=lambda item: (item[0], item[2].summary.lower()))
    return out


# ------------------------------------------------------------ files
_cache: dict = {}


def load_events(path: str) -> list[Event]:
    file = Path(path)
    stat = file.stat()
    if stat.st_size > MAX_BYTES:
        raise ValueError("That calendar file is larger than 5 MB.")
    key = (str(file), stat.st_mtime_ns, stat.st_size)
    if _cache.get("key") != key:
        _cache["key"] = key
        _cache["events"] = parse_ics(file.read_text(encoding="utf-8-sig", errors="replace"))
    return _cache["events"]


# ------------------------------------------------------------ questions
@dataclass
class Query:
    kind: str            # "range" or "next"
    start: datetime
    end: datetime
    label: str


KEYWORD = re.compile(r"\b(calendar|schedule|agenda|meetings?|appointments?|events?)\b")
WEAK = re.compile(r"\b(what do i have|do i have anything|anything on|anything scheduled|am i busy|am i free|have i got anything)\b")
TIME_WORD = re.compile(r"\b(today|tonight|tomorrow|this week|next week|weekend|this (morning|afternoon|evening)|" + "|".join(WEEKDAYS) + r")\b")
DENY = {"story", "stories", "poem", "joke", "write", "explain", "about", "history", "why", "essay", "code", "program",
        "make", "create", "build", "design", "define", "meaning", "word", "mean", "means", "export", "import", "sync",
        "add", "delete", "remove", "change", "set", "connect", "share", "get", "fix", "open", "install", "dinner", "lunch", "breakfast", "eat", "food", "snack", "cook", "fridge"}
OPENERS = ("what", "what's", "whats", "show", "read", "tell", "do", "have", "any", "when", "list", "check", "am", "is", "are", "give")


def parse(message: str, now: datetime, name: str = ""):
    text = re.sub(r"[^\w\s']", " ", (message or "").lower())
    text = " ".join(text.split())
    for prefix in (("hey " + name.lower()), name.lower(), "hey", "ok", "okay", "please", "can you", "could you"):
        if prefix.strip() and text.startswith(prefix + " "):
            text = text[len(prefix):].strip()
    words = text.split()
    if not 2 <= len(words) <= 14 or words[0] not in OPENERS or DENY & set(words):
        return None
    if not ((KEYWORD.search(text) and ("my" in words or "any" in words)) or (WEAK.search(text) and TIME_WORD.search(text))):
        return None
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day = timedelta(days=1)
    if re.search(r"\bnext (event|meeting|appointment)\b", text):
        return Query("next", now, now + timedelta(days=366), "next")
    if "next week" in text:
        monday = midnight + timedelta(days=7 - midnight.weekday())
        return Query("range", monday, monday + 7 * day, "next week")
    if "this week" in text:
        return Query("range", midnight, midnight + timedelta(days=7 - midnight.weekday()), "this week")
    if "weekend" in text:
        saturday = midnight + timedelta(days=(5 - midnight.weekday()) % 7)
        return Query("range", saturday, saturday + 2 * day, "this weekend")
    if "tomorrow" in text:
        return Query("range", midnight + day, midnight + 2 * day, "tomorrow")
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening))\b", text):
        return Query("range", midnight, midnight + day, "today")
    for index, weekday in enumerate(WEEKDAYS):
        if re.search(r"\b" + weekday + r"\b", text):
            ahead = (index - midnight.weekday()) % 7
            if ahead == 0 and re.search(r"\bnext " + weekday, text):
                ahead = 7
            first = midnight + ahead * day
            return Query("range", first, first + day, weekday.capitalize())
    return Query("range", now, now + 7 * day, "the next 7 days")


# ------------------------------------------------------------ answers
def clock(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def day_name(value: datetime, today: datetime) -> str:
    delta = (value.date() - today.date()).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    if 0 < delta < 7:
        return value.strftime("%A")
    return value.strftime("%A %d %B")


def line_for(start, end, event) -> str:
    when = "All day" if event.all_day else clock(start)
    where = " (%s)" % event.location if event.location else ""
    return "%s: %s%s" % (when, event.summary, where)


def respond(query: Query, now: datetime, path: str) -> str:
    if not path:
        return "I have no calendar yet. Open Settings > Calendar and choose a calendar file (.ics) exported from your calendar app."
    try:
        events = load_events(path)
    except FileNotFoundError:
        return "I cannot find the calendar file any more. Choose it again in Settings > Calendar."
    except (OSError, ValueError) as error:
        return "I could not read the calendar file: %s" % error
    items = events_between(events, query.start, query.end)
    if query.kind == "next":
        items = [i for i in items if i[1] >= now or i[0] >= now][:1]
        if not items:
            return "You have nothing coming up on your calendar."
        s, e, ev = items[0]
        return "Your next event is %s, %s%s." % (ev.summary, day_name(s, now).lower() if day_name(s, now) in ("Today", "Tomorrow") else day_name(s, now),
                                                   "" if ev.all_day else " at " + clock(s))
    label = query.label
    if not items:
        return "You have nothing on your calendar for %s." % label
    lines: list[str] = []
    last = None
    shown = items[:MAX_LINES]
    multi_day = (query.end - query.start) > timedelta(days=1)
    for s, e, ev in shown:
        if multi_day and s.date() != last:
            last = s.date()
            lines.append(day_name(s, now) + ":")
        lines.append(("  " if multi_day else "") + line_for(s, e, ev))
    if label in ("today", "tomorrow", "next week", "this week", "this weekend"):
        where_text = label
    elif label.startswith("the "):
        where_text = "in " + label
    else:
        where_text = "on " + label
    head = "You have %d event%s %s:" % (len(items), "" if len(items) == 1 else "s", where_text)
    more = ["...and %d more." % (len(items) - len(shown))] if len(items) > len(shown) else []
    return "\n".join([head] + lines + more)
