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

_IMPORTER = r".*\b(?:get|install|add|set ?up|command for|command to get)\b.*\bzim (?:import(?:er)?|reader|support)\b.*"
_PATTERNS = [
    ("guide", r"(?:pull up|find|get|show|give|open|bring up)(?: me)? (?:a |the |some )?guide (?:on how to |how to |on |to |for |about )(?P<q>.+)"),
    ("guide", r"(?:put together|make|write|create|give me)(?: me)? (?:a |an )?(?P<q>(?!.*\b(?:study|style|to being|for (?:my|new|our))\b)(?:[\w'-]+ ){1,4}guide(?: (?:on|to|for|about) .+)?)"),
    ("howto", r"how (?:do (?:i|you|we) |to |can i )(?P<q>(?:start|light|build|make|put together|treat|purify|filter|tie|cook|fix|repair|disassemble|solder|unclog|survive|find|splint|grow|preserve) (?!.*\b(?:you|your|jazai|friends?|girlfriend|boyfriend|conversations?|happiness|confidence|therapist|money|sleep schedule|taste|someone|my code)\b).+)"),
    ("guide", r"(?:search|check) (?:my |the )?(?:zim(?: files?| archives?)?|library|offline files) (?:for|about) (?P<q>.+)"),
    ("guide", r"(?:search|look through)(?: for)? (?:my |the )?(?!(?:my|the|our|your|some|all|any) guides)(?P<q>(?:(?!for\b)[\w'-]+ ){1,3}?)guides"),
]


_VERB = r"(?:find|get|grab|fetch|download|pull|search for|look ?up|look for|i want|i need)(?: me)?(?: a| an| the| that| my)?(?: latest)?"
_WORDS = r"(?:[\w'-]+ ?)"
_LANG = "|".join(zim_library.LANGUAGES)
_ZIM = (r"%s(?: (?P<pre>%s{0,4}?))??(?: ?kiwix)? ?\.?zim(?: file| archive)?(?: (?:for|about|on|of) (?P<post>%s{1,5}?))?"
        r"(?: (?:in )?(?P<lang>%s))?(?: from kiwix)?" % (_VERB, _WORDS, _WORDS, _LANG))
_FROM = r"%s (?P<pre>%s{1,4}?) from kiwix" % (_VERB, _WORDS)
_WIKIS = (r"%s(?: (?P<pre>%s{1,4}?))?(?: kiwix)? (?:wikis?|zims|zim (?:files|archives))"
          r"(?: (?:for|about|on|of) (?P<post>%s{1,5}?))?(?: (?:in )?(?P<lang>%s))?(?: (?:from|on) kiwix)?"
          % (_VERB, _WORDS, _WORDS, _LANG))
_KIWIX = r"%s (?P<pre>%s{1,4}?) kiwix(?: files?| archives?| pages?)?" % (_VERB, _WORDS)    # "grab first aid kiwix"
_ANY = r"%s (?P<pre>%s{1,5}?)" % (_VERB, _WORDS)        # only after "use kiwix to"
# All of Wikipedia to keep, not one article: "download wikipedia offline", "get wikipedia in spanish".
_WHOLE = (r"%s (?:the )?(?P<a>offline )?wikipedia(?P<b> (?:for )?offline(?: use| reading)?)?(?: in (?P<lang>%s))?"
          % (_VERB, _LANG))
_USE_KIWIX = r"(?:i (?:want|need) (?:you )?to )?(?:use|using|open)(?: the)? kiwix(?: catalog)?(?: (?:to|and))+ "
_LEARNED = re.compile(
    r"what (?:wikis?|zims?|zim files|archives) (?:do (?:i|you) have|have (?:i|you) (?:got|downloaded|saved))"
    r"|(?:list|show)(?: me)? (?:my |the )?(?:wikis|zims|zim files|knowledge library|library)"
    r"|what (?:have you|did you) (?:learn(?:ed|t)?|saved?)(?: so far| today)?"
    r"|what(?:'s| is| do (?:i|you) have) in (?:my |the |your )?(?:knowledge )?library")
_PICK = re.compile(r"(?:download|grab|get) (?:(?:numbers?|#) ?)?"
                   r"(?P<n>all(?: of (?:them|those))?|\d{1,2}(?: ?(?:-|to|through|and|&)? ?\d{1,2})*)")
_EMPTY = {"a", "an", "the", "my", "that", "it", "this", "latest", "another", "new", "kiwix", "zim", "some", "one", "offline", "good"}
_NOT_A_TOPIC = {"make", "making", "build", "rid", "of", "script", "folder", "guide", "how", "open", "ending", "and", "all",
                "files", "extracts", "delete", "remove"}


# Words that show a sentence about somebody's wikis, not a topic to look up ("i need help with my wikis").
_NOT_BEFORE = {"to", "with", "our", "your", "their", "his", "her", "who", "out", "about", "on", "off", "from", "for",
               "help", "advice", "information"}
_CARDINALS = "one two three four five six seven eight nine ten".split()
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()


def _pick_words(t: str) -> str:
    """"yes download the first one" -> "download 1", "download them all" -> "download all"."""
    t = re.sub(r"^(?:yes|yeah|yep|sure) ", "", t).replace(" them all", " all")
    t = re.sub(r" (?:the )?(%s)(?: one)?$" % "|".join(_ORDINALS), lambda m: " %d" % (_ORDINALS.index(m[1]) + 1), t)
    return re.sub(r" number (%s)\b" % "|".join(_CARDINALS), lambda m: " number %d" % (_CARDINALS.index(m[1]) + 1), t)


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
    t = re.sub(r" and (?:then )?download (?:them|it|those)$", "", t)
    t = re.sub(r"^search (?:the )?kiwix(?: catalog| library)? for ", "use kiwix to find ", t)
    suffix = re.search(r" (?:using|with|through|via) (?:the )?kiwix$", t)
    if suffix:
        t = "use kiwix to " + re.sub("^" + _USE_KIWIX, "", t[:suffix.start()])
    if re.search(r" wikis? (?:on|in|from) wikipedia$", t):
        return None                                     # "look up x wikis on wikipedia" is a Wikipedia lookup
    prefix = re.match(_USE_KIWIX, t)
    if prefix:
        t = t[prefix.end():]
    whole = re.fullmatch(_WHOLE, t)
    if whole and any(whole.groupdict().values()):
        return "wikipedia" + (" " + whole["lang"] if whole["lang"] else "")
    match = re.fullmatch(_ZIM, t) or re.fullmatch(_WIKIS, t) or re.fullmatch(_FROM, t) \
        or re.fullmatch(_KIWIX, t) \
        or (prefix and re.fullmatch(_ANY, t))
    if not match:
        return None
    found = match.groupdict()
    words = ((found.get("pre") or "") + " " + (found.get("post") or "")).split()
    if _NOT_A_TOPIC & set(words) or _NOT_BEFORE & set((found.get("pre") or "").split()):
        return None
    words = [w for w in words if w not in _EMPTY]
    if words and words[-1] == "in":
        words.pop()
    return " ".join(words + ([found["lang"]] if words and found.get("lang") else []))


def picked_numbers(text: str, count: int) -> list:
    """"1-3 and 5" -> [1, 2, 3, 5]; "all" -> every number up to count. Numbers not on the list are kept, to say so."""
    if text.startswith("all"):
        return list(range(1, count + 1))
    found = []
    for low, high in re.findall(r"(\d{1,2})(?: ?(?:-|to|through) ?(\d{1,2}))?", text):
        first, last = int(low), int(high or low)
        found += range(min(first, last), max(first, last) + 1)
    return list(dict.fromkeys(found))


def learned(sources: list, files: list) -> str:
    """The answer to "what have you learned": read from your library and .zim folder, never from the AI model."""
    lines = []
    if files:
        names = [str(getattr(f, "name", f)) for f in files]
        lines.append(".zim archives (%d): %s" % (len(names), ", ".join(names[:12])))
    notes = sum(1 for kind, _title, _n in sources if "obsidian" in kind)
    shown = {str(getattr(f, "name", f))[:-len(".zim")] for f in files[:12]}      # an imported archive is listed once
    others = [(title, count) for kind, title, count in sources
              if "obsidian" not in kind and not (kind == "kiwix-zim" and title in shown)]
    if others:
        lines.append("In the Knowledge Library:\n" + "\n".join(
            "- %s (%d %s)" % (title, count, "article" if count == 1 else "articles") for title, count in others[:15]))
        if len(others) > 15:
            lines.append("...and %d more." % (len(others) - 15))
    if notes:
        lines.append("Plus notes read from your Obsidian vault.")
    if not lines:
        return "Nothing has been added yet. Type it like for example \"find zim for first aid\" or \"save wiki first aid\"."
    return "\n".join(lines) + "\nAll of it is marked unverified."


@dataclass
class Request:
    kind: str           # guide | catalog | which | pick | learned | importer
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
    if re.fullmatch(_IMPORTER, t):
        return Request("importer")
    if _LEARNED.fullmatch(t):
        return Request("learned")
    picked = _PICK.fullmatch(_pick_words(t))
    if picked:
        return Request("pick", picked.group("n"))
    topic = catalog_request(t)
    if topic is not None:
        return Request("catalog", topic[:200]) if topic else Request("which")
    for kind, pattern in _PATTERNS:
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
    return Found("I found nothing about \"%s\" in %s. %sTo search the Kiwix catalog, type it like for example \"find a zim for %s\". "
                 "Those words are sent to Kiwix, and nothing is downloaded until you choose it."
                 % (words, where, problem + " " if problem else "", words))


def _found(title, body, source, others) -> Found:
    more = "\nAlso found: " + ", ".join(others) + "." if others else ""
    return Found("%s:\n%s\nSource: %s. This is the source's own text, not checked by me, so treat it as unverified. "
                 "The whole article is on the Browser page.%s" % (title, web_lookup.lead(body, 900), source, more),
                 title, body, source)
