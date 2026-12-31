"""Requests answered from your own .zim files and Knowledge Library, recognised by plain rules (never by the AI model).

  pull up a guide how to x / find a guide on x / search my zim files for x    -> the article's own text, with its source
  put together a x guide, and practical "how do I start x" (only if you have .zim files) -> the same
  find a zim for x                                                           -> the Kiwix catalog, to pick one to download
  how do I get the zim importer                                               -> where the setting is
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core import web_lookup, zim_library

_LEAD = web_lookup._LEAD
_PATTERNS = [
    ("importer", r".*\b(?:get|install|add|set ?up|command for|command to get)\b.*\bzim (?:import(?:er)?|reader|support)\b.*"),
    ("catalog", r"(?:find|get|search for|download) (?:me )?(?:a |the )?\.?zim(?: file| archive)? (?:for|about|on) (?P<q>.+)"),
    ("guide", r"(?:pull up|find|get|show|give|open|bring up)(?: me)? (?:a |the |some )?guide (?:on how to |how to |on |to |for |about )(?P<q>.+)"),
    ("guide", r"(?:put together|make|write|create|give me)(?: me)? (?:a |an )?(?P<q>(?:[\w'-]+ ){1,4}guide(?: (?:on|to|for|about) .+)?)"),
    ("howto", r"how (?:do (?:i|you|we) |to |can i )(?P<q>(?:start|light|build|make|put together|treat|purify|filter|tie|cook|fix|repair|survive|find|splint|grow|preserve) (?!.*\b(?:you|your|jazai)\b).+)"),
    ("guide", r"(?:search|check) (?:my |the )?(?:zim(?: files?| archives?)?|library|offline files) (?:for|about) (?P<q>.+)"),
]


@dataclass
class Request:
    kind: str           # guide | catalog | importer
    query: str = ""


@dataclass
class Found:
    text: str                   # what JazAI says
    title: str = ""
    body: str = ""              # the whole article, for the Browser page
    source: str = ""


def parse(text: str):
    raw = " ".join((text or "").split())
    if not raw or len(raw.split()) > web_lookup.MAX_WORDS:
        return None
    lowered = re.sub(_LEAD, "", raw.lower().strip(" ?!."))
    for kind, pattern in _PATTERNS:
        match = re.fullmatch(pattern, lowered)
        if match:
            query = (match.groupdict().get("q") or "").strip(" ?!.,;:\"'")
            if kind != "importer" and not query:
                return None
            if kind == "howto" and not zim_library.archives():
                return None             # nothing of yours to read from: the AI model answers as before
            return Request("guide" if kind == "howto" else kind, query[:200])
    return None


def keywords(query: str) -> str:
    """"put together a survival fire" -> "survival fire": search engines match words, not requests."""
    skip = {"guide", "start", "a", "an", "the", "how", "to", "put", "together", "make", "build", "do", "i", "my", "of", "and", "for", "on"}
    words = [w for w in re.findall(r"[\w'-]+", query) if w.lower() not in skip]
    return " ".join(words) or query


def answer(query: str, library=None) -> Found:
    words = keywords(query)
    files = zim_library.archives(library)
    problem = ""
    if files:
        try:
            hits = zim_library.search(words, files)
            for hit in hits[:3]:
                page = zim_library.read(hit["archive"], hit["path"])
                if page["text"]:
                    name = hit["archive"].replace("\\", "/").rsplit("/", 1)[-1]
                    return _found(page["title"], page["text"], name, [h["title"] for h in hits[1:4]])
        except zim_library.ZimError as error:
            problem = str(error)
    rows = library.search(words, 3) if library is not None else []
    if rows:
        return _found(rows[0]["title"], rows[0]["content"], rows[0]["source_title"], [r["title"] for r in rows[1:]])
    where = "your .zim files or Knowledge Library" if files else "your Knowledge Library, and you have no .zim files yet"
    return Found("I found nothing about \"%s\" in %s. %sSay \"find a zim for %s\" to search the Kiwix catalog. "
                 "Those words are sent to Kiwix, and nothing is downloaded until you choose it."
                 % (words, where, problem + " " if problem else "", words))


def _found(title, body, source, others) -> Found:
    more = "\nAlso found: " + ", ".join(others) + "." if others else ""
    return Found("%s:\n%s\nSource: %s. This is the source's own text, not checked by me, so treat it as unverified. "
                 "The whole article is on the Browser page.%s" % (title, web_lookup.lead(body, 900), source, more),
                 title, body, source)
