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

_PATTERNS = [
    ("importer", r".*\b(?:get|install|add|set ?up|command for|command to get)\b.*\bzim (?:import(?:er)?|reader|support)\b.*"),
    ("guide", r"(?:pull up|find|get|show|give|open|bring up)(?: me)? (?:a |the |some )?guide (?:on how to |how to |on |to |for |about )(?P<q>.+)"),
    ("guide", r"(?:put together|make|write|create|give me)(?: me)? (?:a |an )?(?P<q>(?:[\w'-]+ ){1,4}guide(?: (?:on|to|for|about) .+)?)"),
    ("howto", r"how (?:do (?:i|you|we) |to |can i )(?P<q>(?:start|light|build|make|put together|treat|purify|filter|tie|cook|fix|repair|disassemble|solder|unclog|survive|find|splint|grow|preserve) (?!.*\b(?:you|your|jazai)\b).+)"),
    ("guide", r"(?:search|check) (?:my |the )?(?:zim(?: files?| archives?)?|library|offline files) (?:for|about) (?P<q>.+)"),
]


_VERB = r"(?:find|get|grab|fetch|download|pull|search for|i want|i need)(?: me)?(?: a| an| the| that| my)?(?: latest)?"
_WORDS = r"(?:[\w'-]+ ?)"
_LANG = "|".join(zim_library.LANGUAGES)
_ZIM = (r"%s(?: (?P<pre>%s{0,4}?))??(?: ?kiwix)? ?\.?zim(?: file| archive)?(?: (?:for|about|on|of) (?P<post>%s{1,5}?))?"
        r"(?: (?:in )?(?P<lang>%s))?(?: from kiwix)?" % (_VERB, _WORDS, _WORDS, _LANG))
_FROM = r"%s (?P<pre>%s{1,4}?) from kiwix" % (_VERB, _WORDS)
_EMPTY = {"a", "an", "the", "my", "that", "it", "this", "latest", "another", "new", "kiwix", "zim", "some", "one"}
_NOT_A_TOPIC = {"make", "making", "build", "rid", "of", "script", "folder", "guide", "how", "open", "ending", "and", "all",
                "files", "extracts", "delete", "remove"}


def normalise(text: str, name: str = "JazAI") -> str:
    """Lower case without the name, politeness and commas, so that spoken and typed requests read the same."""
    t = " ".join(re.sub(r"[,;:!?]+", " ", text.lower()).split()).strip(" .")
    names = "|".join({"jazai", re.escape(name.lower())})
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:%s) )?" % names, "", t)
    lead = r"^(?:(?:ok|okay|now|so|go ahead and|go|please|can you|could you|will you|would you) )+"
    t = re.sub(lead, "", t)
    return re.sub(r"(?: (?:please|for me|thanks|thank you|now))+$", "", t)


def catalog_request(t: str):
    """"grab ifixit english zim" -> the words to search the catalog for, "" if none were given, None if it is not one."""
    match = re.fullmatch(_ZIM, t) or re.fullmatch(_FROM, t)
    if not match:
        return None
    found = match.groupdict()
    words = ((found.get("pre") or "") + " " + (found.get("post") or "")).split()
    if _NOT_A_TOPIC & set(words):
        return None
    words = [w for w in words if w not in _EMPTY]
    if words and words[-1] == "in":
        words.pop()
    return " ".join(words + ([found["lang"]] if words and found.get("lang") else []))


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


def parse(text: str, name: str = "JazAI"):
    raw = " ".join((text or "").split())
    if not raw or len(raw.split()) > web_lookup.MAX_WORDS:
        return None
    t = normalise(raw, name)
    importer = _PATTERNS[0]
    if re.fullmatch(importer[1], t):
        return Request("importer")
    topic = catalog_request(t)
    if topic is not None:
        return Request("catalog", topic[:200]) if topic else Request("which")
    for kind, pattern in _PATTERNS[1:]:
        match = re.fullmatch(pattern, t)
        if match:
            query = match.group("q").strip(" ?!.,;:\"'")
            if not query or (kind == "howto" and not zim_library.archives()):
                return None             # for a how-to with nothing of yours to read from, the AI model answers as before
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
