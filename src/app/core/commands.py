"""Safe local commands for JazAI (typed or spoken): open apps, folders and sites from a
list you control, tell the time, set timers, change volume, control media.

How it stays safe:
  * Commands are understood by plain rules, not by the AI model, so text the model
    writes or a web page says can never trigger one. Only what you type or say does.
  * Apps, folders and sites can only be ones you listed in commands.json. JazAI never
    runs an arbitrary path or command.
  * The first time an action is used, JazAI asks you to confirm. After you say Yes it
    remembers that one action and runs it without asking. Telling the time and timers
    never ask.
  * Every command is written to a log.
Files live in %LOCALAPPDATA%\\JazAI\\config (commands.json, command-approvals.json) and
%LOCALAPPDATA%\\JazAI\\logs\\commands.log.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core import safe_files
from app.core import platform_support as plat

MAX_TIMER_SECONDS = 24 * 3600

DEFAULT_TARGETS = plat.default_targets()

VK = plat.WIN_KEYS


def local_dir() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI"


def targets_file() -> Path:
    return local_dir() / "config" / "commands.json"


def approvals_file() -> Path:
    return local_dir() / "config" / "command-approvals.json"


def log_file() -> Path:
    return local_dir() / "logs" / "commands.log"


def _norm(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", text.lower())
    text = re.sub(r"\b(the|my|a|an|app|application|folder|website|site|please)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# ------------------------------------------------------------ settings files
def ensure_targets_file() -> Path:
    path = targets_file()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULT_TARGETS, indent=4), encoding="utf-8")
    return path


def load_targets() -> dict:
    """Defaults plus whatever the user listed. Bad entries are ignored."""
    result = {section: dict(values) for section, values in DEFAULT_TARGETS.items()}
    try:
        data = json.loads(targets_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    for section in result:
        entries = data.get(section)
        if not isinstance(entries, dict):
            continue
        result[section] = {}
        for name, value in entries.items():
            if not isinstance(name, str) or not isinstance(value, str) or not _norm(name):
                continue
            if section == "sites" and not re.match(r"^https?://", value, re.I):
                continue
            result[section][_norm(name)] = value
    return result


def load_approved() -> set:
    try:
        data = json.loads(approvals_file().read_text(encoding="utf-8-sig"))
        return {item for item in data if isinstance(item, str)}
    except (OSError, ValueError, TypeError):
        return set()


def save_approved(items) -> None:
    safe_files.save_text(approvals_file(), json.dumps(sorted(items), indent=4))


def log(entry: dict) -> None:
    try:
        path = log_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = dict(entry, time=datetime.now().isoformat(timespec="seconds"))
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def log_command(action: str, text: str, outcome: str, words: bool) -> None:
    """One line of the command log. With `words` False (Observation Lock) only the kind of action, the outcome and
    the time are written: no text, no name of what was asked for, and no error message that could repeat either."""
    if words:
        log({"action": action, "text": text, "outcome": outcome})
        return
    kind = action.split(":")[0]
    if kind in ("app", "folder", "site", "teardown"):       # what follows the colon is what you asked for
        action = kind
    log({"action": action, "outcome": outcome.split(":")[0]})


# ------------------------------------------------------------ understanding text
@dataclass
class Action:
    kind: str                 # app folder site time date timer volume media unknown
    key: str = ""             # what gets remembered once approved
    description: str = ""     # shown in the confirmation
    needs_confirm: bool = False
    value: str = ""           # path, url, or key name
    seconds: int = 0
    times: int = 1
    message: str = ""         # for "unknown"


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
          "forty five": 45, "fifty": 50, "sixty": 60, "a": 1, "an": 1,
          "seventy": 70, "eighty": 80, "ninety": 90}
_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


def _spoken_amounts(text: str) -> str:
    """"twenty five minutes", "half an hour", "two and a half minutes" and "an hour and a half" as one number each."""
    units = list(_WORDS)[:9]                                        # one ... nine
    text = re.sub(r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety) (%s)\b" % "|".join(units),
                  lambda m: str(_WORDS[m.group(1)] + _WORDS[m.group(2)]), text)
    unit = r"(second|sec|minute|min|hour|hr)s?\b"
    text = re.sub(r"\bhalf (?:an |a )" + unit, r"0.5 \1", text)

    def plus_half(number, name):
        value = _WORDS.get(number, number)
        return "%s %s" % (float(value) + 0.5, name)

    number = r"\b(\d+(?:\.\d+)?|%s)" % "|".join(sorted(_WORDS, key=len, reverse=True))
    text = re.sub(number + r" and a half " + unit, lambda m: plus_half(m.group(1), m.group(2)), text)
    return re.sub(number + " " + unit + r" and a half\b", lambda m: plus_half(m.group(1), m.group(2)), text)


def _timer_seconds(text: str):
    total, found = 0.0, False
    text = _spoken_amounts(text)
    pattern = r"(\d+(?:\.\d+)?|half|forty five|[a-z]+)\s*(?:and a half\s*)?(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b"
    for number, unit in re.findall(pattern, text):
        if number == "half":
            value = 0.5
        elif re.fullmatch(r"\d+(?:\.\d+)?", number):
            value = float(number)
        elif number in _WORDS:
            value = _WORDS[number]
        else:
            continue
        total += value * _UNITS[unit.rstrip("s")]
        found = True
    return int(min(total, 10 * MAX_TIMER_SECONDS)) if found else None     # an absurdly long number is still "too long"


def parse(text: str, targets: dict | None = None, name: str = "JazAI"):
    """Return an Action if the text is a command, otherwise None (ordinary chat)."""
    targets = targets if targets is not None else load_targets()
    raw = text.strip().replace("\u2019", "'")
    t = re.sub(r"[^\w\s.']+", " ", raw.lower())
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\bwhats\b", "what's", re.sub(r"\bwat\b", "what", t))
    # Length too: a search through one endless word takes half a minute and more, with the window frozen.
    if not t or len(t) > 2000 or len(t.split()) > 12:
        return None
    names = "|".join(sorted({re.escape("jazai"), re.escape(name.lower())}, key=len, reverse=True))
    t = re.sub(r"^(?:(?:hey|ok|okay|hi|hello|yo)\s+)?(?:(?:%s)\s+)?" % names, "", t)
    t = re.sub(r"^(please|can you|could you|will you)\s+", "", t)
    t = re.sub(r"\s+please$", "", t)

    if re.fullmatch(r"(what time is it|what is the time|what's the time|what time is it now|what time is it rn|what is the current time|what's the current time|tell me the time|the time|current time|do you have the time|do you know what time it is)( now| right now)?", t):
        return Action("time")
    if re.fullmatch(r"(what is |what's |tell me )?(the )?(today's |todays )?(date|day)( today| is it)?( today)?", t) or t in ("what day is today", "what day is it", "what day of the week is it", "what is today's date", "what's today's date",
                                                                                                          "what day is it today", "what year is it", "what month is it"):
        return Action("date")

    alarm = re.match(r"(?:(?:set|start|create|make) (?:me )?(?:a |an )?)?(?:count ?down\b|(?:[\w.]+ ){0,3}alarm\b)", t)
    if re.search(r"\btimer\b", t) or (alarm and _timer_seconds(t)):
        # "cancel the 5 minute timer" must not start another one
        if re.match(r"(cancel|stop|delete|remove|clear|end|turn off|don't|dont|do not)\b", t):
            return Action("unknown", message="I cannot cancel a timer yet. Closing JazAI stops its timers.")
        if re.match(r"how (much|long)\b|(is|did|has) (my|the) timer\b|what timers?\b.*\b(running|left|have)\b", t):
            return Action("unknown", message="I cannot tell how long a timer has left yet. I will tell you when it is done.")
        # A question or remark about timers ("how do i set a 5 minute timer in python") sets nothing.
        if (re.match(r"(how|what|why|write|code|explain|does|is|are|can i|could i|my|i (set|had|have|forgot|used|made|got|bought))\b", t)
                or re.search(r"\bin (python|javascript|java|html|arduino|bash|powershell)\b", t)):
            return None
        seconds = _timer_seconds(t)
        if seconds and 0 < seconds <= MAX_TIMER_SECONDS:
            return Action("timer", seconds=seconds, description="Set a timer")
        return Action("unknown", message="Tell me how long (up to 24 hours), like for example \"set a timer for 5 minutes\".")

    if re.fullmatch(r"(unmute|mute)( it| the sound| the volume| volume| sound)?", t) or t in ("toggle mute",):
        return Action("volume", key="volume", description="change the volume", needs_confirm=True,
                      value="volume_mute")
    t = re.sub(r"^(?:raise|increase) (?:the )?(?:volume|sound)$|^make it louder$", "volume up", t)
    t = re.sub(r"^(?:lower|decrease) (?:the )?(?:volume|sound)$|^make it quieter$", "volume down", t)
    m = re.fullmatch(r"(?:turn )?(?:the )?(?:volume |sound )?(up|down)(?: the)?(?: volume| sound)?(?: a (?:bit|little))?|volume (up|down)|turn (?:it|the volume|the sound) (up|down)|(louder|quieter)", t)
    if m:
        word = next(g for g in m.groups() if g)
        word = {"louder": "up", "quieter": "down"}.get(word, word)
        return Action("volume", key="volume", description="change the volume", needs_confirm=True,
                      value="volume_" + word, times=5)

    media = {"pause": "play_pause", "play": "play_pause", "resume": "play_pause", "pause music": "play_pause",
             "play music": "play_pause", "pause the music": "play_pause", "play the music": "play_pause",
             "resume music": "play_pause", "stop the music": "play_pause", "stop music": "play_pause",
             "next": "next", "next song": "next", "next track": "next", "skip": "next", "skip song": "next",
             "skip this song": "next", "previous": "previous", "previous song": "previous",
             "previous track": "previous", "last song": "previous", "go back a song": "previous",
             "go back a track": "previous", "skip this track": "next", "play next song": "next", "pause the song": "play_pause",
             "stop the song": "play_pause", "play some music": "play_pause"}
    if t in media:
        return Action("media", key="media", description="control media playback", needs_confirm=True, value=media[t])

    m = re.fullmatch(r"(open up|open|launch|start|go to|take me to|show me)\s+(.+?)(?: for me| now)?", t)
    listed = m and any(_norm(m.group(2)) in targets.get(section, {}) for section in ("apps", "folders", "sites"))
    if m and (listed or len(m.group(2).split()) <= 4):
        name = _norm(m.group(2))
        for section, kind, label in (("apps", "app", "open the app"), ("folders", "folder", "open the folder"),
                                     ("sites", "site", "open the website")):
            if name in targets.get(section, {}):
                return Action(kind, key="%s:%s" % (kind, name), needs_confirm=True,
                              description="%s \"%s\"" % (label, name), value=targets[section][name])
        if m.group(1) not in ("open", "open up", "launch"):
            return None                 # "show me an example", "start over" and "go to bed" are ordinary chat
        # "open to suggestions", "open your heart" and "launch was delayed" are talk, not a program to open
        if re.match(r"(?:to|into|up|your|with|about|a|an|and|on|for|in)\b|(?:\S+ )?(?:is|was|are)\b", m.group(2)):
            return None
        return Action("unknown", message="\"%s\" is not on my list. Add it to your commands list in Settings > Folder Access > Commands." % name)
    return None


# ------------------------------------------------------------ running
class WindowsRunner:
    """Starts programs and opens folders. Despite the name it also serves Linux and macOS (see platform_support)."""

    def start_app(self, path: str):
        if plat.system() == "windows":
            exe = shutil.which(path) or (path if os.path.isfile(path) else None)
            command = [exe] if exe else None
        else:
            command = plat.start_app_command(path)
        if not command:
            raise OSError("I could not find " + path)
        subprocess.Popen(command, **({} if plat.system() == "windows" else plat.detached_kwargs()))

    def open_folder(self, path: str):
        path = os.path.expandvars(path)
        if not os.path.isdir(path):
            raise OSError("That folder does not exist: " + path)
        plat.open_path(path)

    def open_url(self, url: str):
        import webbrowser
        if not re.match(r"^https?://", url, re.I):
            raise OSError("Only web addresses starting with http or https are allowed.")
        webbrowser.open(url)

    def press(self, key: str, times: int):
        if plat.system() != "windows":
            command = plat.key_command(key)
            for _ in range(times):
                subprocess.run(command, capture_output=True, timeout=10)
            return
        import ctypes
        code = VK[key]
        for _ in range(times):
            ctypes.windll.user32.keybd_event(code, 0, 0, 0)       # type: ignore[attr-defined]
            ctypes.windll.user32.keybd_event(code, 0, 2, 0)       # type: ignore[attr-defined]
            time.sleep(0.02)


def execute(action: Action, runner=None, now=None) -> str:
    """Do the action and return what JazAI should say. Timers are handled by the window."""
    runner = runner or WindowsRunner()
    if action.kind == "time":
        return "It is " + (now or datetime.now()).strftime("%I:%M %p").lstrip("0") + "."
    if action.kind == "date":
        return "Today is " + (now or datetime.now()).strftime("%A, %d %B %Y") + "."
    if action.kind == "timer":
        return "Timer set for " + describe_seconds(action.seconds) + "."
    if action.kind == "app":
        runner.start_app(os.path.expandvars(action.value))
        return "Opening it."
    if action.kind == "folder":
        runner.open_folder(action.value)
        return "Opening the folder."
    if action.kind == "site":
        runner.open_url(action.value)
        return "Opening the website."
    if action.kind == "volume":
        runner.press(action.value, 1 if action.value == "volume_mute" else action.times)
        return "Done."
    if action.kind == "media":
        runner.press(action.value, 1)
        return "Done."
    return action.message or "I can't do that."


def describe_seconds(seconds: int) -> str:
    parts = []
    for unit, size in (("hour", 3600), ("minute", 60), ("second", 1)):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append("%d %s%s" % (count, unit, "" if count == 1 else "s"))
    return " ".join(parts) or "0 seconds"
