"""Calendar for JazAI: "what's on my calendar today?", "what's my next meeting?".

JazAI reads one calendar file (.ics) that you choose in Settings > Calendar. Every calendar app can export one
(Google Calendar, Outlook, Apple Calendar, Thunderbird). There is no account, no sign-in and no internet access:
the file is read on your computer each time you ask, so re-export it when you want newer events.

Like reminders and commands, questions are understood by plain rules, not by the AI model, and the text of an event
is only ever shown or spoken back; it is never treated as a command. Repeating events (daily, weekly, monthly,
yearly) are supported; very unusual repeat rules are shown on their first date only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

MAX_BYTES = 5 * 1024 * 1024
MAX_STEPS = 4000
MAX_LINES = 12
MAX_REDIRECTS = 5
TIMEOUT = 20
USER_AGENT = "JazAI-Calendar/1.0 (reads one calendar link you added; https://github.com/callmeveexd/JazAI)"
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
    try:
        data = json.loads(target.read_text(encoding="utf-8-sig"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    data["file"] = path
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")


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


def _write_config(data: dict) -> None:
    target = settings_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2), encoding="utf-8")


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
    data = _read_config()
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
    data = _read_config()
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
    _status_file().parent.mkdir(parents=True, exist_ok=True)
    _status_file().write_text(json.dumps(data, indent=2), encoding="utf-8")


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
        import requests

        def getter(u):
            return requests.get(u, headers={"User-Agent": USER_AGENT, "Accept": "text/calendar,*/*;q=0.5"},
                                timeout=TIMEOUT, allow_redirects=False, stream=True)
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
    status = _read_status()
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
        temporary.replace(cache_path(source.id))
        status[source.id] = {"at": stamp, "ok": True, "events": count}
        return count
    except SyncError as error:
        status[source.id] = {"at": stamp, "ok": False, "message": str(error)}
        raise
    finally:
        _write_status(status)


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
                    problems.append("%s has not synced yet. Open Settings > Calendar and press Sync now." % source.name)
                    continue
                events += load_events(str(cached))
            else:
                events += load_events(source.value)
        except FileNotFoundError:
            problems.append("I cannot find the calendar file %s any more. Add it again in Settings > Calendar." % source.name)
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
        return "I have no calendar yet. Open Settings > Calendar and add a calendar link or file from your calendar app."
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
    if label in ("today", "tomorrow", "next week", "this week", "this weekend"):
        where_text = label
    elif label.startswith("the "):
        where_text = "in " + label
    else:
        where_text = "on " + label
    head = "You have %d event%s %s:" % (len(items), "" if len(items) == 1 else "s", where_text)
    more = ["...and %d more." % (len(items) - len(shown))] if len(items) > len(shown) else []
    return "\n".join([head] + lines + more)
