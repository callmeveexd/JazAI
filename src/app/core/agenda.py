"""Calendar for JazAI: "what's on my calendar today?", "what's my next meeting?".

JazAI reads one calendar file (.ics) that you choose in Settings > Internet Access > Calendar. Every calendar app can export one
(Google Calendar, Outlook, Apple Calendar, Thunderbird). There is no account, no sign-in and no internet access:
the file is read on your computer each time you ask, so re-export it when you want newer events.

Like reminders and commands, questions are understood by plain rules, not by the AI model, and the text of an event
is only ever shown or spoken back; it is never treated as a command. Repeating events (daily, weekly, monthly,
yearly) are supported; very unusual repeat rules are shown on their first date only.
"""
from __future__ import annotations

import hashlib
import json
import re
import socket
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from urllib.parse import urljoin, urlparse

from app.core import safe_files
from app.core import platform_support as plat
from app.core.windows_zones import WINDOWS_ZONES

MAX_BYTES = 5 * 1024 * 1024
MAX_STEPS = 4000
MAX_LINES = 12
MAX_CACHED = 20
MAX_REDIRECTS = 5
TIMEOUT = 20
USER_AGENT = "JazAI-Calendar/1.0 (reads one calendar link you added; https://github.com/callmeveexd/JazAI)"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
BYDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


# ------------------------------------------------------------ settings
def settings_file() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI" / "config" / "calendar.json"


def load_file() -> str:
    try:
        value = json.loads(settings_file().read_text(encoding="utf-8-sig")).get("file", "")
        return value if isinstance(value, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def save_file(path: str) -> None:
    data = _config_to_change()
    data["file"] = path
    _write_config(data)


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
    zone: tzinfo | None = None              # the zone the event was written in, and its start on that zone's clock:
    wall: datetime | None = None            # a repeating event keeps its time there, also across summer time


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


def _to_local(value: datetime) -> datetime:
    """A time with a time zone as this computer's local time (without one). Windows cannot convert times before 1970
    or after 3000 (OSError 22), and one such event must not make the whole calendar unreadable."""
    try:
        return value.astimezone().replace(tzinfo=None)
    except (OSError, OverflowError, ValueError):
        try:
            return (value.astimezone(timezone.utc) + datetime.now().astimezone().utcoffset()).replace(tzinfo=None)
        except (OverflowError, ValueError):
            return value.replace(tzinfo=None)


def _zone(name: str):
    """The time zone a TZID means, or None. Outlook writes Windows names such as "Eastern Standard Time"."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(WINDOWS_ZONES.get(name, name))
    except Exception:
        return None                             # unknown name, or no time zone data


def source_time(value: str, params: dict):
    """(start on the event's own clock, its zone) for a time that names one, else (None, None)."""
    value = value.strip()
    zone = timezone.utc if value.endswith(("Z", "z")) else _zone(params["TZID"]) if params.get("TZID") else None
    if zone is None or params.get("VALUE") == "DATE":
        return None, None
    try:
        return datetime.strptime(value.rstrip("Zz")[:15], "%Y%m%dT%H%M%S"), zone
    except ValueError:
        return None, None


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
        return _to_local(stamp.replace(tzinfo=timezone.utc)), False
    zone = _zone(params["TZID"]) if params.get("TZID") else None
    if zone:
        return _to_local(stamp.replace(tzinfo=zone)), False
    return stamp, False                         # no zone, or one that is unknown here: your local time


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
            try:
                event = _finish(current)
            except (ValueError, OverflowError):
                event = None                    # impossible numbers in one event: leave out that event only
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
            if name == "DTSTART":
                current.setdefault("source", source_time(value, params))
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
                 exdates=current["exdates"], recurrence_id=rid[0] if rid else None,
                 wall=current["source"][0], zone=current["source"][1])


# ------------------------------------------------------------ repeating events
def _add_months(base: datetime, months: int):
    index = base.year * 12 + base.month - 1 + months
    year, month = divmod(index, 12)
    try:
        return base.replace(year=year, month=month + 1)
    except (ValueError, OverflowError):
        return None


def _number(text, default):
    return int(text) if re.fullmatch(r"[0-9]{1,6}", text or "") else default


def _numbers(text):
    return [int(part) for part in (text or "").split(",") if re.fullmatch(r"[+-]?[0-9]{1,3}", part.strip())]


def _days_in_month(first: datetime, rule: dict):
    """The days a rule such as BYDAY=2TU, BYDAY=MO,TU;BYSETPOS=-1 or BYMONTHDAY=-1 means in one month, in order."""
    following = _add_months(first, 1)
    if following is None:
        return []
    last = (following - timedelta(days=1)).day
    days = set(range(1, last + 1))
    if rule.get("BYMONTHDAY"):
        days &= {d if d > 0 else last + 1 + d for d in _numbers(rule["BYMONTHDAY"])}
    if rule.get("BYDAY"):
        wanted = set()
        for item in rule["BYDAY"].upper().split(","):
            m = re.fullmatch(r"([+-]?[0-9]{1,2})?(MO|TU|WE|TH|FR|SA|SU)", item.strip())
            if not m:
                continue
            matching = [d for d in range(1, last + 1) if (first.weekday() + d - 1) % 7 == BYDAY[m.group(2)]]
            nth = int(m.group(1) or 0)
            if not nth:
                wanted.update(matching)
            elif abs(nth) <= len(matching):
                wanted.add(matching[nth - 1 if nth > 0 else nth])
        days &= wanted
    ordered = sorted(days)
    if rule.get("BYSETPOS"):
        ordered = sorted({ordered[p - 1 if p > 0 else p] for p in _numbers(rule["BYSETPOS"]) if p and abs(p) <= len(ordered)})
    return ordered


def _candidates(event: Event, since: datetime | None = None):
    """The dates of a repeating event, in order. With `since`, long-past dates are skipped without visiting them."""
    rule = event.rrule
    freq = rule.get("FREQ", "").upper()
    interval = max(1, _number(rule.get("INTERVAL"), 1))
    base = event.start
    ahead = max(0, (since - base).days) if since is not None else 0
    if freq == "DAILY":
        allowed = {BYDAY[d[-2:]] for d in rule.get("BYDAY", "").upper().split(",") if d[-2:] in BYDAY}
        first = max(0, ahead // interval - 1)
        for k in range(first, first + MAX_STEPS):
            when = base + timedelta(days=k * interval)
            if not allowed or when.weekday() in allowed:
                yield when
    elif freq == "WEEKLY":
        days = sorted({BYDAY[d[-2:]] for d in rule.get("BYDAY", "").upper().split(",") if d[-2:] in BYDAY}) or [base.weekday()]
        monday = base - timedelta(days=base.weekday())
        first = max(0, ahead // (7 * interval) - 1)
        for k in range(first, first + MAX_STEPS):
            week = monday + timedelta(weeks=k * interval)
            for d in days:
                yield week + timedelta(days=d)
    elif freq in ("MONTHLY", "YEARLY"):
        by_day = bool(rule.get("BYDAY") or rule.get("BYMONTHDAY"))
        months = [m for m in sorted(set(_numbers(rule.get("BYMONTH")))) if 1 <= m <= 12] if freq == "YEARLY" else []
        if by_day and freq == "YEARLY" and not months and rule.get("BYDAY"):
            yield base                          # weekdays counted over a whole year: too unusual
            return
        size = interval * (12 if freq == "YEARLY" else 1)
        first = max(0, ahead // (31 * size) - 1)
        for k in range(first, first + MAX_STEPS):
            for month in months or [base.month if freq == "YEARLY" else None]:
                start = base.replace(day=1, month=month) if month else base.replace(day=1)
                start = _add_months(start, k * size)
                if start is None:
                    return
                for day in _days_in_month(start, rule) if by_day else [base.day]:
                    try:
                        yield start.replace(day=day)
                    except ValueError:
                        pass                    # the 31st of a shorter month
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
    duration = min(event.end - event.start, timedelta(days=366))
    length = max(duration, timedelta(minutes=1))
    until = None
    if event.rrule.get("UNTIL"):
        parsed = parse_when(event.rrule["UNTIL"], {})
        until = parsed[0] if parsed else None
        if parsed and parsed[1]:
            until = min(until, datetime.max - timedelta(days=1)) + timedelta(days=1)
    count = _number(event.rrule.get("COUNT"), None)
    if until and until < start - length:
        return found                            # it ended before the days you asked about
    seen = 0
    series, since = event, start - length
    if event.zone is not None:
        # repeat on the event's own clock; the margin covers the difference between that clock and yours
        series, since = replace(event, start=event.wall), since - timedelta(days=2)
    for candidate in _candidates(series, None if count is not None else since):
        if candidate < series.start:
            continue
        if event.zone is not None:
            candidate = _to_local(candidate.replace(tzinfo=event.zone))
        if (until and candidate > until) or (count is not None and seen >= count) or candidate >= end:
            break
        seen += 1
        if candidate in event.exdates:
            continue
        if candidate + length > start:
            found.append((candidate, candidate + duration))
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
        try:
            found = occurrences(event, start, end)
        except (ValueError, OverflowError):
            continue                            # dates beyond what Python can hold: leave out that event only
        for s, e in found:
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
    cached = _cache.get(str(file))              # one entry per calendar, so that two calendars do not push each other out
    if cached is None or cached[0] != key:
        cached = (key, parse_ics(file.read_text(encoding="utf-8-sig", errors="replace")))
        if len(_cache) >= MAX_CACHED:
            _cache.clear()
        _cache[str(file)] = cached
    return cached[1]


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
        "add", "delete", "remove", "change", "set", "connect", "share", "get", "fix", "open", "install", "advice", "grammar", "sample", "good", "dinner", "lunch", "breakfast", "eat", "food", "snack", "cook", "fridge"}
OPENERS = ("what", "what's", "whats", "show", "read", "tell", "do", "have", "any", "when", "list", "check", "am", "is", "are", "give")


def parse(message: str, now: datetime, name: str = ""):
    text = re.sub(r"[^\w\s']", " ", (message or "").lower())
    text = " ".join(text.split())
    for prefix in (("hey " + name.lower()), name.lower(), "hey", "ok", "okay", "please", "can you", "could you"):
        if prefix.strip() and text.startswith(prefix + " "):
            text = text[len(prefix):].strip()
    if re.search(r"\b(shopping|grocery|groceries|to do|todo) list\b", text):
        return None                                     # your lists are not on the calendar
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
    if "day after tomorrow" in text:
        return Query("range", midnight + 2 * day, midnight + 3 * day, "the day after tomorrow")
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


# ------------------------------------------------------------ calendars: files and online links
class SyncError(Exception):
    pass


@dataclass
class Source:
    id: str
    kind: str            # "file" or "url"
    value: str           # a path, or the secret link (never shown or logged)
    name: str


def _source_id(kind: str, value: str) -> str:
    return hashlib.sha256((kind + "\n" + value).encode("utf-8")).hexdigest()[:12]


def _read_config() -> dict:
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _config_to_change() -> dict:
    """Like _read_config, but raises OSError when the file is there and cannot be read: saving then would lose your calendars."""
    try:
        data = json.loads(safe_files.read_text(settings_file()))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError:
        safe_files.keep_damaged(settings_file())
        return {}


def _write_config(data: dict) -> None:
    safe_files.save_text(settings_file(), json.dumps(data, indent=2))


def load_sources() -> list[Source]:
    data = _read_config()
    sources = []
    legacy = data.get("file")
    if isinstance(legacy, str) and legacy:
        sources.append(Source(_source_id("file", legacy), "file", legacy, Path(legacy).name))
    for item in data.get("sources", []) if isinstance(data.get("sources"), list) else []:
        if isinstance(item, dict) and item.get("kind") in ("file", "url") and isinstance(item.get("value"), str) and item["value"]:
            if item["kind"] == "file" and item["value"] == legacy:
                continue
            name = str(item.get("name") or "Calendar")[:60]
            sources.append(Source(_source_id(item["kind"], item["value"]), item["kind"], item["value"], name))
    return sources


def _save_sources(sources: list[Source]) -> None:
    data = _config_to_change()
    legacy = data.get("file") if isinstance(data.get("file"), str) else ""
    data["sources"] = [{"kind": s.kind, "value": s.value, "name": s.name} for s in sources if not (s.kind == "file" and s.value == legacy)]
    _write_config(data)


def normalize_link(value: str) -> str:
    link = (value or "").strip().strip('"').strip("'")
    if link.lower().startswith("webcal://"):
        link = "https://" + link[len("webcal://"):]
    elif link.lower().startswith("webcals://"):
        link = "https://" + link[len("webcals://"):]
    parts = urlparse(link)
    if parts.scheme.lower() != "https" or not parts.hostname:
        raise ValueError("A calendar link must start with https:// or webcal://")
    if parts.username or parts.password:
        raise ValueError("That link contains a login, which is not supported.")
    return link


def add_link(value: str, name: str = "") -> Source:
    link = normalize_link(value)
    sources = load_sources()
    source = Source(_source_id("url", link), "url", link, (name or urlparse(link).hostname or "Online calendar")[:60])
    if any(s.id == source.id for s in sources):
        raise ValueError("That calendar is already added.")
    _save_sources(sources + [source])
    return source


def add_file(path: str) -> Source:
    sources = load_sources()
    source = Source(_source_id("file", path), "file", path, Path(path).name)
    if any(s.id == source.id for s in sources):
        raise ValueError("That calendar is already added.")
    _save_sources(sources + [source])
    return source


def remove_source(source_id: str) -> None:
    data = _config_to_change()
    if isinstance(data.get("file"), str) and _source_id("file", data["file"]) == source_id:
        data["file"] = ""
    data["sources"] = [s for s in (data.get("sources") or [])
                       if not (isinstance(s, dict) and _source_id(str(s.get("kind")), str(s.get("value"))) == source_id)]
    _write_config(data)
    cache_path(source_id).unlink(missing_ok=True)
    status = _read_status()
    if status.pop(source_id, None) is not None:
        _write_status(status)


def cache_dir() -> Path:
    return settings_file().parent / "calendar-cache"


def cache_path(source_id: str) -> Path:
    return cache_dir() / (source_id + ".ics")


def _status_file() -> Path:
    return settings_file().parent / "calendar-status.json"


def _read_status() -> dict:
    try:
        data = json.loads(_status_file().read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_status(data: dict) -> None:
    safe_files.save_text(_status_file(), json.dumps(data, indent=2))


def source_status(source: Source) -> str:
    """One line for Settings. Never contains the link."""
    if source.kind == "file":
        return "%s (file)" % source.name
    info = _read_status().get(source.id)
    if not info:
        return "%s (online) - not synced yet" % source.name
    when = str(info.get("at", ""))[11:16]
    if info.get("ok"):
        return "%s (online) - synced %s, %s events" % (source.name, when, info.get("events", 0))
    return "%s (online) - last sync failed: %s" % (source.name, info.get("message", "unknown problem"))


def download(url: str, getter=None, resolver=socket.getaddrinfo) -> bytes:
    """Fetch one calendar link safely: public https addresses only (re-checked after every redirect), 5 MB at most."""
    from app.core import teardown

    if getter is None:
        def getter(u):
            return teardown.safe_get(u, {"User-Agent": USER_AGENT, "Accept": "text/calendar,*/*;q=0.5"},
                                     timeout=TIMEOUT, resolver=resolver)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if urlparse(current).scheme != "https":
            raise SyncError("The calendar server tried to switch to an unencrypted address, so I stopped.")
        try:
            teardown.check_url(current, resolver)
        except teardown.TeardownError as error:
            raise SyncError(str(error))
        try:
            response = getter(current)
        except teardown.TeardownError as error:
            raise SyncError(str(error))
        except Exception as error:
            raise SyncError("Could not reach the calendar server (%s)." % type(error).__name__)
        status = int(response.status_code)
        try:
            if status in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                current = urljoin(current, response.headers["Location"])
                continue
            if status in (401, 403, 404, 410):
                raise SyncError("The calendar link was refused or no longer exists (error %d). Make a new link in your calendar app and add it again." % status)
            if status != 200:
                raise SyncError("The calendar server answered with error %d." % status)
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise SyncError("That calendar is larger than 5 MB.")
            return bytes(data)
        finally:
            try:
                response.close()
            except Exception:
                pass
    raise SyncError("The calendar link redirected too many times.")


def sync_source(source: Source, getter=None, resolver=socket.getaddrinfo, now: datetime | None = None) -> int:
    """Download an online calendar into the cache. Returns the number of events. Keeps the old copy if anything fails."""
    stamp = (now or datetime.now()).replace(microsecond=0).isoformat()
    try:
        data = download(source.value, getter, resolver)
        text = data.decode("utf-8-sig", errors="replace")
        if "BEGIN:VCALENDAR" not in text[:4000].upper():
            raise SyncError("That link did not return a calendar. Check that you copied the iCal / ICS link.")
        count = len(parse_ics(text))
        cache_dir().mkdir(parents=True, exist_ok=True)
        temporary = cache_path(source.id).with_suffix(".tmp")
        temporary.write_bytes(data)
        safe_files.replace(temporary, cache_path(source.id))
        result = {"at": stamp, "ok": True, "events": count}
        return count
    except SyncError as error:
        result = {"at": stamp, "ok": False, "message": str(error)}
        raise
    except Exception as error:                  # a full disk, a busy file: say so, and let the other calendars sync
        problem = SyncError("The calendar could not be saved (%s)." % type(error).__name__)
        result = {"at": stamp, "ok": False, "message": str(problem)}
        raise problem from error
    finally:
        status = _read_status()
        status[source.id] = result
        try:
            _write_status(status)
        except OSError as error:
            print("Could not save the calendar status:", error)


def sync_all(sources: list[Source] | None = None, getter=None, resolver=socket.getaddrinfo) -> list[tuple[str, bool, str]]:
    results = []
    for source in sources if sources is not None else load_sources():
        if source.kind != "url":
            continue
        try:
            count = sync_source(source, getter, resolver)
            results.append((source.name, True, "%d events" % count))
        except SyncError as error:
            results.append((source.name, False, str(error)))
    return results


def sync_due(minutes: int = 25) -> bool:
    """True when an online calendar has never synced or was last synced more than `minutes` ago."""
    status = _read_status()
    for source in load_sources():
        if source.kind != "url":
            continue
        info = status.get(source.id)
        try:
            if not info or datetime.now() - datetime.fromisoformat(info["at"]) > timedelta(minutes=minutes):
                return True
        except (KeyError, ValueError):
            return True
    return False


def gather_events(target):
    """(sources, events, problems) for a path string (older callers) or a list of Source."""
    if isinstance(target, str):
        sources = [Source(_source_id("file", target), "file", target, Path(target).name)] if target else []
    else:
        sources = list(target or [])
    events: list[Event] = []
    problems: list[str] = []
    for source in sources:
        try:
            if source.kind == "url":
                cached = cache_path(source.id)
                if not cached.is_file():
                    problems.append("%s has not synced yet. Open Settings > Internet Access > Calendar and press Sync now." % source.name)
                    continue
                events += load_events(str(cached))
            else:
                events += load_events(source.value)
        except FileNotFoundError:
            problems.append("I cannot find the calendar file %s any more. Add it again in Settings > Internet Access > Calendar." % source.name)
        except (OSError, ValueError) as error:
            problems.append("I could not read %s: %s" % (source.name, error))
    return sources, events, problems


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


def respond(query: Query, now: datetime, target) -> str:
    """Answer from a calendar file path (older callers) or from a list of Source (files and online links)."""
    sources, events, problems = gather_events(target)
    if not sources:
        return "I have no calendar yet. Open Settings > Internet Access > Calendar and add a calendar link or file from your calendar app."
    if problems and not events:
        return " ".join(problems)
    items = events_between(events, query.start, query.end)
    note = ("\n(Could not use: %s)" % "; ".join(p.split(".")[0] for p in problems)) if problems else ""
    return _answer(query, now, items) + note


def _answer(query: Query, now: datetime, items) -> str:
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
    if label in ("today", "tomorrow", "the day after tomorrow", "next week", "this week", "this weekend"):
        where_text = label
    elif label.startswith("the "):
        where_text = "in " + label
    else:
        where_text = "on " + label
    head = "You have %d event%s %s:" % (len(items), "" if len(items) == 1 else "s", where_text)
    more = ["...and %d more." % (len(items) - len(shown))] if len(items) > len(shown) else []
    return "\n".join([head] + lines + more)
