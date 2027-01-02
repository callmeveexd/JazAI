"""Short follow-ups to built-in answers, as in conversation: "again", "and 20% of that?", "make it 10 minutes",
"what about the ifixit one", "no, i meant ...", and the answer to a question JazAI has just asked.

Plain rules only. A follow-up is turned into the full request it stands for, which then goes the usual way (with its
usual confirmations). The context is one message deep, kept in memory only, expires after a few minutes and is
separate for this computer and a companion device. Anything doubtful is left unchanged for the AI model.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime

from app.core import (agenda, cannot, commands, guide_lookup, help_tools, home, home_actions, obsidian_write, reminders,
                      skill_app, skill_daily, skill_math, subtasks, task_list, teardown, web_lookup)

EXPIRES = 180.0     # seconds
_now = time.monotonic

_AGAIN = (r"(?:(?:and|now|ok|okay) )?(?:again|once more|one more time|same again|(?:do|run) (?:that|it) again"
          r"|(?:can you )?(?:repeat|say) that(?: again)?)(?: please)?")
_LEAD = r"(?:(?:and|now|then|ok|okay|so)[, ]+)*(?:(?:what|how) about )?"
_CORRECTION = r"(?:(?:no|sorry|oh|wait)[,.]? +)*i meant? (?P<x>.+)"
_ONE_NUMBER = r"(?:\d+(?:\.\d+)?|a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|forty five|forty|fifty|sixty|ninety)"
_PART = _ONE_NUMBER + r" ?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_DURATION = r"(?:%s|half an hour)(?:(?: and| ,)? %s)*" % (_PART, _PART)
_MAKE_IT = (r"(?:(?:actually|no|wait|sorry)[, ]+)*(?:make (?:it|that|the timer)|change (?:it|that|the timer) to) "
            r"(?P<x>.+?)(?: instead)?")
_NEVER_MIND = r"(?:never ?mind|cancel|forget it|forget about it|nothing|no thanks|stop)"
# Not an answer to "what should I ...?": a question, a new request or small talk.
_NOT_AN_ANSWER = (r"(?:what|whats|what's|why|how|who|when|where|which|can|could|would|will|is|are|do|does|did|tell|"
                  r"write|explain|give|show|open|play|set|remind|search|find|i|i'm|im|you|yes|yeah|no|nope|ok|okay|sure|"
                  r"thanks|thank|hi|hey|hello|lol|cool|nice|great|good|idk|maybe|that|this|it|never)\b")
_NOT_A_TOPIC = {"it", "that", "this", "them", "those", "you", "your", "me", "my", "i", "we", "one", "the other",
                "him", "her", "his", "today", "tomorrow", "tonight", "yesterday", "now", "then", "weather"}
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_SEARCH_ASK = {"search": "search the web for ", "search for": "search the web for ", "google": "search the web for ",
               "search the web": "search the web for ", "search the web for": "search the web for ",
               "look up": "search the web for ", "search wikipedia": "search wikipedia for ",
               "search wikipedia for": "search wikipedia for "}


class Alarm:
    """One running timer, so that "make it 10 minutes" can silence the one it replaces."""
    cancelled = False


@dataclass
class Context:
    kind: str                   # read | action | timer | catalog | search | reminder | ask
    said: str = ""              # the full request, as the rules read it
    number: tuple | None = None # (value, unit) of a sum or conversion
    math: bool = False
    seconds: int = 0
    alarm: Alarm | None = None
    started: float = 0.0
    prefix: str = ""            # search: what goes before a new topic; ask timer/search: what goes before the answer
    want: str = ""              # ask: timer | search | remind
    what: str = ""
    when: str = ""
    listed: object = None       # catalog: the list that was there before this search
    at: float = 0.0


@dataclass
class Turn:
    meant: str | None = None    # the request the message stands for
    reply: str | None = None    # or an answer given right here
    replaces: Context | None = None
    context: Context | None = None  # kept after a reply


def _plain(text: str) -> str:
    text = " ".join(text.replace("\u2019", "'").split())
    return re.sub(r"[ .?!]+$", "", text)


# ------------------------------------------------------------ what a follow-up stands for
def resolve(context: Context | None, message: str, window) -> Turn:
    said = _plain(message)
    if not said or len(said) > 100 or "\n" in message:
        return Turn()
    low = said.lower()
    bare = re.sub(r"^(?:(?:please|can you|could you) )+|(?: please)+$", "", low)
    if re.fullmatch(r"(?:remind me|(?:set|make|create|add)(?: me)?(?: a)? reminder)", bare):
        return Turn(reply="What should I remind you about, and when?", context=Context("ask", want="remind"))
    if bare in _SEARCH_ASK:
        return Turn(reply="What should I search for?", context=Context("ask", want="search", prefix=_SEARCH_ASK[bare]))
    if context is None or _now() - context.at > EXPIRES:
        return Turn()
    if context.kind == "ask":
        return _answer(context, said, window)
    if re.fullmatch(_AGAIN, low):
        if context.kind == "read":
            return Turn(meant=context.said)
        return Turn(reply="I only repeat things that read or calculate, so I did not do that again. "
                          "Say it in full if you want it done.", context=context)
    if context.kind == "timer":
        found = re.fullmatch(_MAKE_IT, low) or re.fullmatch(_CORRECTION, low)
        if found and re.fullmatch(_DURATION, found["x"]):
            running = _now() - context.started < context.seconds
            return Turn(meant="set a timer for " + found["x"], replaces=context if running else None)
    if context.kind == "reminder":
        found = re.fullmatch(_MAKE_IT, low) or re.fullmatch(_CORRECTION, low)
        if found and reminders.extract_when(found["x"], datetime.now())[0] is not None:
            return Turn(reply="That reminder is already saved, and I did not change it. Say \"list my reminders\", "
                              "cancel the wrong one by its number, then ask again.", context=context)
    found = re.fullmatch(_CORRECTION, said, re.I)
    if found:
        meant = found["x"]
        if window.fixed_rule(meant):
            return Turn(meant=meant)
        if context.kind == "search" and _is_topic(meant):
            return Turn(meant=context.prefix + meant)
        return Turn()
    if context.kind == "catalog":
        return _from_list(context, low, window)
    if context.kind == "search":
        found = re.fullmatch(r"(?:and )?(?:what|how) about (.+)", said, re.I)
        if found and _is_topic(found[1]):
            return Turn(meant=context.prefix + found[1])
    if context.kind == "read":
        return _sum(context, said)
    return Turn()


def _is_topic(words: str) -> bool:
    parts = words.lower().split()
    return (0 < len(parts) <= 4 and not _NOT_A_TOPIC & set(parts) and words.lower() not in _NOT_A_TOPIC
            and re.fullmatch(r"[\w' -]+", words) is not None)


def _sum(context: Context, said: str) -> Turn:
    core = re.sub("^" + _LEAD, "", said, flags=re.I)
    if context.number and not re.fullmatch(r"take \S+", core, re.I):
        meant = task_list.follow_up(core, context.number)
        if meant and skill_math.answer(meant) is not None:
            return Turn(meant=meant)
    # "what about 15 times 8": a new sum, said as a follow-up
    if context.math and core != said and skill_math.answer(core) is not None:
        return Turn(meant=core)
    return Turn()


def _from_list(context: Context, low: str, window) -> Turn:
    """Only from the Kiwix list that the last search put on the screen."""
    listed = getattr(window, "zim_list", None)
    if not listed or listed is context.listed:
        return Turn()
    asking = re.match(r"(?:and )?(?:what|how) about ", low)
    rest = low[asking.end():] if asking else low
    found = re.fullmatch(r"(?:the )?(%s|last) one|number (\d{1,2})" % "|".join(_ORDINALS), rest)
    if found:
        if found[2]:
            number = int(found[2])
        else:
            number = len(listed) if found[1] == "last" else _ORDINALS.index(found[1]) + 1
        if not 1 <= number <= len(listed):
            return Turn(reply="The list has numbers 1 to %d." % len(listed), context=context)
        if not asking:
            return Turn(meant="download %d" % number)       # the download box still asks first
        matches = [number]
    else:
        named = re.fullmatch(r"(?:the )?([\w' -]+?) one", rest)
        if not named:
            return Turn()
        words = named[1].split()
        matches = [n for n, item in enumerate(listed, 1)
                   if all(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(w),
                                    ("%s %s" % (item["title"], item["name"])).lower()) for w in words)]
        if not matches:
            return Turn()
    lines = "\n".join("%d. %s [%s]" % (n, listed[n - 1]["title"], listed[n - 1]["name"]) for n in matches)
    return Turn(reply="%s\nSay \"download %d\" if you want it." % (lines, matches[0]), context=context)


def _answer(context: Context, said: str, window) -> Turn:
    """The message after a question from JazAI. Anything that does not clearly answer it is left as it is."""
    low = said.lower()
    if re.fullmatch(_NEVER_MIND, low):
        return Turn(reply="Okay, never mind.")
    if context.want == "timer":
        found = re.fullmatch(r"(?:for )?(%s)(?: please)?" % _DURATION, low)
        return Turn(meant="set a timer for " + found[1]) if found else Turn()
    if context.want == "search":
        if "?" in said or len(said.split()) > 10 or re.match(_NOT_AN_ANSWER, low) or window.fixed_rule(said):
            return Turn()
        return Turn(meant=context.prefix + said)
    return _reminder_answer(context, said, window)


def _reminder_answer(context: Context, said: str, window) -> Turn:
    now = datetime.now()
    words = re.sub(r"^(?:to|about|that) ", "", said, flags=re.I)
    if re.fullmatch(_DURATION, words.lower()):
        words = "in " + words
    due, left = reminders.extract_when(words, now)
    if due is not None and not left:                            # only a time
        if context.what:
            return Turn(meant="remind me to %s %s" % (context.what, words))
        return Turn(reply="What should I remind you about?",
                    context=Context("ask", want="remind", when=words))
    taken = window.fixed_rule(said) and cannot.answer(said) is None     # "call mom" is something to be reminded of
    if context.what or "?" in said or len(said.split()) > 12 or re.match(_NOT_AN_ANSWER, words.lower()) or taken:
        return Turn()
    if context.when:
        return Turn(meant="remind me to %s %s" % (words, context.when))
    if due is None:
        return Turn(reply="When should I remind you to %s?" % words,
                    context=Context("ask", want="remind", what=words))
    return Turn(meant="remind me to " + words)


# ------------------------------------------------------------ what was just done
def describe(said: str, reply: str, window, listed=None) -> Context | None:
    """What a follow-up to this handled request may refer to. Only parsers that change nothing are run."""
    name = window.engine.persona_settings["name"]
    now = datetime.now()
    action = Context("action", said)
    read = Context("read", said)
    if help_tools.asked(said, name):
        return read
    if subtasks.parse(said, name) is not None or obsidian_write.parse(said, name) is not None:
        return action
    reminder = reminders.parse(said, now, name)
    cleaned = skill_daily._clean(said, name)
    if reminder is None or reminder.kind != "add":
        if skill_daily._SHOW.fullmatch(cleaned):
            return read
        if any(p.fullmatch(cleaned) for p in (skill_daily._CLEAR, skill_daily._REMOVE) + skill_daily._ADD):
            return action
    if reminder is not None:
        if reminder.kind == "list":
            return read
        if reminder.kind == "add":
            return Context("reminder", said) if reply.startswith("Okay, I will remind you") else action
        return _unfinished_reminder(said, reply) or action
    if agenda.parse(said, now, name) is not None:
        return read
    states = home.load()["entities"]
    if home_actions.parse(said, states, home_actions.load_control()["control"], name) is not None:
        return action
    if home.parse(said, states, name) is not None:
        return read
    if teardown.parse(said) is not None:
        return action
    guide = guide_lookup.parse(said, name)
    if guide is not None:
        if guide.kind == "catalog":
            return Context("catalog", said, prefix="find a zim for ", listed=listed)
        if guide.kind == "guide":                       # your own files: nothing leaves the computer
            return Context("read", said) if not guide.query else Context("search", said, prefix="find a guide on ")
        return read if guide.kind == "learned" else action
    web = web_lookup.parse(said, name)
    if web is not None:
        if web.kind in ("wikipedia", "web"):
            return Context("search", said, prefix="search %s for " % ("wikipedia" if web.kind == "wikipedia" else "the web"))
        return action
    value = skill_math.answer(said, name)
    if value is not None:
        return Context("read", said, number=task_list.result_of(reply), math=True)
    if skill_app.answer(said, name) is not None or (cleaned and (skill_daily._date_answer(cleaned) is not None
                                                                or skill_daily._chance_answer(cleaned) is not None)):
        return read
    command = commands.parse(said, commands.load_targets(), name)
    if command is None:
        return None
    if command.kind in ("time", "date"):
        return read
    if command.kind == "timer":
        return Context("timer", said, seconds=command.seconds, started=_now(),
                       alarm=getattr(window, "last_alarm", None))
    if command.kind == "unknown":
        if reply.startswith("Tell me how long") and not re.search(r"\d", said):
            return Context("ask", want="timer")
        return None
    return action


def _unfinished_reminder(said: str, reply: str) -> Context | None:
    """"remind me to call mom" (no time) or "remind me at 5" (nothing to say): keep the half that was given."""
    given = re.search(r"\bremind(?:er| me)\b[,:]? *(?:(?:to|that|about|for|of) )?(.*)$", _plain(said), re.I)
    rest = given[1] if given else ""
    if reply.startswith("When should I remind you"):
        return Context("ask", want="remind", what=re.sub(r" ?\b(?:later|soon)$", "", rest))
    if reply.startswith("What should I remind you about"):
        return Context("ask", want="remind", when=rest)
    return None


# ------------------------------------------------------------ the window's side
def handle(window, message: str, device: bool) -> bool:
    """try_command, with follow-ups. Returns whether a built-in rule (or this module) took the message."""
    contexts = window.__dict__.setdefault("followups", {})
    context = contexts.pop(device, None)                # every message ends what the one before left
    queue = getattr(window, "task_queue", None)
    if queue is not None and queue.active():
        return window.try_command(message)
    turn = resolve(context, message, window)
    if turn.reply is not None:
        window.say("You", "#79b8ff", message)
        window.last_command_reply = turn.reply
        window.say("JazAI", "#8fd694", turn.reply)
        window.speak_reply(turn.reply.split("\n")[0])
        _keep(contexts, device, turn.context)
        return True
    listed = getattr(window, "zim_list", None)          # what was there before a new search
    handled = window.try_command(message) if turn.meant is None else window.try_command(message, turn.meant)
    if not handled or task_list.parse(message, window.known_action) is not None:
        return handled
    said = turn.meant
    if said is None:
        said = window.read_request(message)
    after = describe(said, getattr(window, "last_command_reply", "") or "", window, listed)
    old = turn.replaces
    if old is not None and old.alarm is not None and after is not None and after.kind == "timer":
        old.alarm.cancelled = True
        note = "I cancelled the %s timer it replaces." % commands.describe_seconds(old.seconds)
        window.last_command_reply += " " + note
        window.say("JazAI", "#8fd694", note)
    _keep(contexts, device, after)
    return handled


def _keep(contexts: dict, device: bool, context: Context | None) -> None:
    if context is not None:
        context.at = _now()
        contexts[device] = context
