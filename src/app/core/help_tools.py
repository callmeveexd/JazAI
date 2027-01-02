"""".help tools": the actions JazAI understands by fixed rules, with a wording that works for each.

Every example in EXAMPLES is checked by tests/test_help_tools.py against the code that handles it.
"""
from __future__ import annotations

import re

from app.core import skill_app, skill_daily, skill_math

# (heading, note, examples)
EXAMPLES = (
    ("Time and timers", "", ("what time is it", "what day is it", "set a timer for 5 minutes")),
    ("Sums and units", "answered without the AI model",
     tuple(skill_math.EXAMPLES[i] for i in (0, 2, 7, 9, 11, 13, -1))),
    ("Lists, dates and chance", "",
     ("add milk to my shopping list", "what's on my shopping list", "clear my shopping list",
      "how many days until christmas", "what's the date in 45 days", "flip a coin", "roll 2d6")),
    ("About JazAI", "",
     tuple(skill_app.EXAMPLES[i] for i in (0, 1, 4, 9, 14)) + ("what version are you", "what's new in this version")),
    ("Volume and music", "asks the first time", ("volume up", "mute", "pause music", "next song")),
    ("Open things", "only what you listed in Settings > Folder Access > Commands", ("open notepad",)),
    ("Reminders", "", ("remind me to call mom at 5 pm", "list my reminders", "cancel reminder 1")),
    ("Calendar", "needs a calendar added in Settings", ("what's on my calendar today", "what's my next meeting")),
    ("Sub tasks", "the model splits one job into steps; it writes text and code but runs nothing",
     ("sub agent: write a small program that turns a button green", "break this down: plan a weekend repair", "stop tasks")),
    ("Guides and .zim files", "shows the source's own text; \"how do i\" needs a .zim file",
     ("pull up a guide how to tie a bowline", "search my zim files for knots", "how do i solder a wire",
      "grab ifixit english zim", "find a zim for first aid",
      "use kiwix to grab survival wikis", "download 1-3",
      "save wiki first aid", "what have you learned")),
    ("How you like answers", "learned only while conversation saving is on",
     ("what have you learned about me", "forget what you learned about me", "learn from my saved chats")),
    ("Practice", "the model answers questions made from your own wiki articles",
     ("practice from wiki", "stop practice", "show practice", "clear practice")),
    ("Internet", "off until you switch it on in Settings",
     ("look up the moon on wikipedia", "read example.com", "save that to my library", "how is example.com built")),
    ("Obsidian notes", "needs your vault", ("make a note: buy solder", "save that to my notes")),
    ("Home Assistant", "needs it connected; use your own device names",
     ("turn on the kitchen light", "is the front door locked", "home status")),
)

_THINGS = r"(?:features|commands|tools|abilities|capabilities)"
_ASK = re.compile(
    r"(?:(?:run|walk|go)(?: me)? (?:through|over) what you (?:can do(?: and (?:what you )?(?:can'?t|cannot)(?: do)?)?|(?:can'?t|cannot) do)"
    r"|what (?:can'?t|cannot) you do"
    r"|[./]help(?: tools?)?|(?:show me (?:the )?)?help tools?"
    r"|(?:show (?:me )?)?help|what " + _THINGS + r" do you have"
    r"|(?:can you |could you )?(?:what (?:all |else )?can you do(?: for me)?"
    r"|(?:(?:give|show|tell)(?: me)? )?(?:a |the )?(?:(?:full|complete|quick) )?(?:run ?down|list|overview|summary) of "
    r"(?:everything|all|what) (?:that )?you can do"
    r"|(?:tell|show) me (?:everything|what) you can do"
    r"|(?:list|show(?: me)?|what are) (?:all )?(?:of )?(?:your(?: available)?|(?:the )?available) " + _THINGS
    + r"|list (?:all )?(?:your )?" + _THINGS + r"))")


def asked(text: str, name: str = "JazAI") -> bool:
    t = " ".join(re.sub(r"[,!?]+", " ", (text or "").lower().replace("\u2019", "'")).split())
    for typed, meant in (("whats", "what's"), ("u", "you"), ("ur", "your")):
        t = re.sub(r"\b%s\b" % typed, meant, t)
    names = "|".join({"jazai", re.escape(name.lower())})
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:%s) )?" % names, "", t)
    return bool(_ASK.fullmatch(re.sub(r" please$", "", t).rstrip(" .")))


def text() -> str:
    lines = ["Here is what I understand. Type or say it like this:"]
    for heading, note, examples in EXAMPLES:
        lines.append("")
        lines.append(heading + (" (%s)" % note if note else ""))
        lines += ["  - " + example for example in examples]
    lines += ["", "What I can't do: run programs or code, change JazAI's settings from chat, or open folders and apps you have not "
              "listed. Anything else is ordinary chat with the AI model, which cannot do actions and can be wrong.",
              "Several at once, done in order: 40 digits of pi then find a zim for first aid"]
    return "\n".join(lines)
