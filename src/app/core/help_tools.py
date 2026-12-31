"""".help tools": the actions JazAI understands by fixed rules, with a wording that works for each.

Every example in EXAMPLES is checked by tests/test_help_tools.py against the code that handles it.
"""
from __future__ import annotations

import re

# (heading, note, examples)
EXAMPLES = (
    ("Time and timers", "", ("what time is it", "what day is it", "set a timer for 5 minutes")),
    ("Volume and music", "asks the first time", ("volume up", "mute", "pause music", "next song")),
    ("Open things", "only what you listed in Settings > Commands", ("open notepad",)),
    ("Reminders", "", ("remind me to call mom at 5 pm", "list my reminders", "cancel reminder 1")),
    ("Calendar", "needs a calendar added in Settings", ("what's on my calendar today", "what's my next meeting")),
    ("Sub tasks", "the model splits one job into steps; it writes text and code but runs nothing",
     ("sub agent: write a small program that turns a button green", "break this down: plan a weekend repair", "stop tasks")),
    ("Guides and .zim files", "shows the source's own text; \"how do i\" needs a .zim file",
     ("pull up a guide how to tie a bowline", "search my zim files for knots", "how do i solder a wire",
      "grab ifixit english zim", "find a zim for first aid")),
    ("Internet", "off until you switch it on in Settings",
     ("look up the moon on wikipedia", "read example.com", "save that to my library", "how is example.com built")),
    ("Obsidian notes", "needs your vault", ("make a note: buy solder", "save that to my notes")),
    ("Home Assistant", "needs it connected; use your own device names",
     ("turn on the kitchen light", "is the front door locked", "home status")),
)

_ASK = re.compile(r"(?:[./]help(?: tools?)?|(?:show me (?:the )?)?help tools?|list (?:your )?tools|what can you do)")


def asked(text: str, name: str = "JazAI") -> bool:
    t = " ".join(re.sub(r"[,!?]+", " ", (text or "").lower()).split())
    names = "|".join({"jazai", re.escape(name.lower())})
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:%s) )?" % names, "", t)
    return bool(_ASK.fullmatch(re.sub(r" please$", "", t).rstrip(" .")))


def text() -> str:
    lines = ["Here is what I understand. Type or say it like this:"]
    for heading, note, examples in EXAMPLES:
        lines.append("")
        lines.append(heading + (" (%s)" % note if note else ""))
        lines += ["  - " + example for example in examples]
    lines += ["", "Anything else is ordinary chat with the AI model, which cannot do actions and can be wrong."]
    return "\n".join(lines)
