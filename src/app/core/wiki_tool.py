"""The one tool the AI model is given: search the Kiwix catalog for what the user asked for.

It only searches. JazAI then lists what the catalog really has and asks before anything is downloaded, so the model
cannot download, and cannot name a file that does not exist. Only words from the user's own message are sent."""
from __future__ import annotations

import json
import re

from app.core import zim_library

NAME = "search_wiki"
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": "Search the Kiwix catalog for an offline wiki the user is asking to get. JazAI asks the user before "
                   "downloading. Not for answering questions.",
    "parameters": {"type": "object", "required": ["topic"], "properties": {
        "topic": {"type": "string", "description": "One to four words from the user's message, e.g. first aid"},
        "language": {"type": "string", "description": "Only if the user named one, e.g. english"}}}}}

# The tool is offered only for messages that speak of such a thing, so ordinary chat stays as quick as before.
_ABOUT = re.compile(r"\b(?:wikis?|wikipedia|zims?|kiwix|offline|encyclop(?:a)?edias?)\b", re.I)
_LEFT_OUT = {"a", "an", "the", "wiki", "wikis", "zim", "zims", "kiwix", "offline", "file", "files", "archive", "download",
             "for", "about", "on", "of", "in", "me"}


def wanted(message: str) -> bool:
    return bool(_ABOUT.search(message or ""))


def _words(text: str) -> list:
    return re.findall(r"[^\W_]+", re.sub(r"['\u2019]s\b", "", text.lower()))       # "pokémon" is one word


def _asked_in(word: str, message: str) -> bool:
    """"in french" or "french version" names the language to search in; "french cooking" is the topic."""
    return bool(re.search(r"\bin %s\b|\b%s (?:language|version|edition|wiki|wikipedia|zim)s?\b|\b%s(?: please)?[\s.!?]*$"
                          % (word, word, word), message.lower()))


def query(message: str, calls) -> str | None:
    """The words to search for from the model's tool calls, or None. A word the user did not write is dropped."""
    said = set(_words(message))
    for call in calls if isinstance(calls, list) else []:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or function.get("name") != NAME:
            continue
        given = function.get("arguments")
        if isinstance(given, str):              # some models send the arguments as text
            try:
                given = json.loads(given)
            except ValueError:
                continue
        if not isinstance(given, dict) or not isinstance(given.get("topic"), str):
            continue
        words = [w for w in _words(given["topic"]) if w in said and w not in _LEFT_OUT]
        named = str(given.get("language") or "").lower()
        if named not in zim_library.LANGUAGES or named not in said or named in words:
            named = next((w for w in zim_library.LANGUAGES
                          if w in said and (w not in words or _asked_in(w, message))), "")
        words = [w for w in words if w != named][:4]
        if named:
            if not words and not any(w in _words(given["topic"]) for w in zim_library.LANGUAGES):
                continue
            words.append(named)
        if words:
            return " ".join(words)[:60]
    return None
