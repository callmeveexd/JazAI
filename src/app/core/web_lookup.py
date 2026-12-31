"""Spoken or typed requests that use the internet reader, recognised by plain rules (never by the AI model).

  look up x on wikipedia / search wikipedia for x / what does wikipedia say about x   -> a Wikipedia article
  search the internet for x / search the web for x / google x                         -> Wikipedia (the only search so far)
  read example.com/page / summarise https://example.com/page                           -> that one web page
  save that to my library                                                              -> keep the last page, unverified

Only these phrases start an internet lookup. JazAI never goes to the internet on its own to answer an ordinary
question. The answer is the first part of the page's own text with its source and date, cut at a sentence; the
language model does not write it, so the page cannot give JazAI instructions through it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core import web_research as wr

MAX_WORDS = 25
SUMMARY_CHARS = 700

_LEAD = r"^(?:(?:hey|ok|okay),?\s+)?(?:please,?\s+|can you\s+|could you\s+|will you\s+|would you\s+)*"
_VERB = r"(?:search|look\s?up|find|check|read up on)"
_PATTERNS = [
    ("wikipedia", r"what (?:does|do) wikipedia say(?:s)? about (?P<q>.+)"),
    ("wikipedia", _VERB + r" (?:on |in )?wikipedia (?:for |about |on )?(?P<q>.+)"),
    ("wikipedia", _VERB + r" (?P<q>.+?) (?:on|in|using|with) wikipedia"),
    ("wikipedia", r"(?:wikipedia|wiki) (?:article |page )?(?:on|about|for) (?P<q>.+)"),
    ("web", r"search (?:the )?(?:internet|web|net|online) for (?P<q>.+)"),
    ("web", r"(?:look\s?up|find|search for) (?P<q>.+?) (?:on the internet|on the web|online)"),
    ("web", r"google (?P<q>.+)"),
    ("read", r"(?:read|summari[sz]e|fetch|open and read) (?:the )?(?:web ?page |page |article |site |website |link )?(?:at |from )?(?P<q>\S+\.\S+)"),
    ("read", r"what does (?P<q>(?:https?://)?\S+\.\S+) say"),
    ("save", r"save (?:that|it|this)(?: page| article)?(?: to| in| into)? (?:my |the )?(?:knowledge )?library"),
]


@dataclass
class Request:
    kind: str          # wikipedia | web | read | save
    query: str = ""    # the thing to look up, or the address to read


def parse(text: str):
    raw = " ".join((text or "").split())
    if not raw or len(raw.split()) > MAX_WORDS or "\n" in (text or "").strip():
        return None
    lowered = raw.lower().strip(" ?!.")
    lowered = re.sub(_LEAD, "", lowered)
    for kind, pattern in _PATTERNS:
        match = re.fullmatch(pattern, lowered)
        if not match:
            continue
        if kind == "save":
            return Request("save")
        query = (match.groupdict().get("q") or "").strip(" ?!.,;:\"'")
        query = re.sub(r"^(?:the |an? )", "", query) if kind != "read" else query
        if not query or len(query) > 200:
            return None
        if kind == "read":
            url = query.rstrip(".,;:!?)")
            if not re.match(r"^https?://", url, re.I):
                url = "https://" + url
            return Request("read", url)
        return Request(kind, query)
    return None


def lead(text: str, limit: int = SUMMARY_CHARS) -> str:
    """The first part of an article: whole paragraphs up to the limit, cut at a sentence end if it has to be cut."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", cut)]
    if ends and ends[-1] > limit * 0.5:
        return cut[: ends[-1]].strip()
    return cut.rsplit(" ", 1)[0].rstrip(" ,;:") + " ..."


@dataclass
class Outcome:
    text: str                   # what JazAI says
    page: object = None         # the PageText that was read (so "save that" can keep it)
    needs_host: str = ""        # a website to ask about before trying again


def _source_line(page) -> str:
    extra = ", " + page.license if page.license else ""
    return "Source: %s (read %s%s). Not checked by me, so treat it as unverified." % (page.url, page.fetched, extra)


def run(request: Request, fetcher) -> Outcome:
    """Do the lookup. Raises wr.WebError with a message that is safe to show."""
    if request.kind in ("wikipedia", "web"):
        found = fetcher.search_wikipedia(request.query, 3)
        if not found:
            return Outcome("I found nothing on Wikipedia for \"%s\"." % request.query)
        page = fetcher.wikipedia_article(found[0]["title"])
        note = "" if request.kind == "wikipedia" else "I can only search Wikipedia so far. "
        others = [r["title"] for r in found[1:]]
        more = ("\nOther articles: " + ", ".join(others) + ".") if others else ""
        return Outcome("%s%s\n%s\n%s%s" % (note, page.title + ":", lead(page.text), _source_line(page), more), page)
    if request.kind == "read":
        page = fetcher.fetch_page(request.query)
        body = lead(page.text, 900) or "That page has no readable text."
        return Outcome("%s:\n%s\n%s" % (page.title, body, _source_line(page)), page)
    raise wr.WebError("I do not know how to do that lookup.")


def hosts_needed(request: Request) -> list:
    """Websites that must be approved before this lookup (empty for the built-in Wikipedia)."""
    if request.kind == "read":
        try:
            host = wr.check_url(request.query).host
        except wr.WebError:
            return []
        return [] if host in wr.BUILTIN_HOSTS else [host]
    return []


def run_safe(request: Request, fetcher) -> Outcome:
    """run(), but every failure becomes a plain sentence (the worker thread must never show raw error text)."""
    try:
        return run(request, fetcher)
    except wr.NeedsApproval as error:
        return Outcome(str(error), needs_host=error.host)
    except wr.WebError as error:
        return Outcome(str(error) or "I could not look that up.")
    except Exception:
        return Outcome("I could not finish that lookup.")
