# Separate GPL-3.0-or-later helper process; not imported by JazAI's main application.
import argparse
import json
import random
import re
import sys
from html.parser import HTMLParser


class Extractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        elif tag in ("p", "div", "br", "li", "h1", "h2", "h3"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip:
            self.skip -= 1
        elif tag in ("p", "div", "li", "h1", "h2", "h3"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def page_text(raw):
    parser = Extractor()
    parser.feed(raw.decode("utf-8", errors="replace"))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def find(archive, query, limit):
    """Search the whole archive: its full-text index if it has one, otherwise the titles."""
    from libzim.reader import Archive
    zim = Archive(archive)
    paths = []
    if zim.has_fulltext_index:
        from libzim.search import Query, Searcher
        paths = list(Searcher(zim).search(Query().set_query(query)).get_results(0, limit))
    if not paths:
        from libzim.suggestion import SuggestionSearcher
        paths = list(SuggestionSearcher(zim).suggest(query).get_results(0, limit))
    for path in paths:
        path = getattr(path, "path", path)       # full-text results are objects, title suggestions are text
        try:
            yield {"path": path, "title": zim.get_entry_by_path(path).title}
        except Exception:
            continue


def sample(archive, limit):
    """A few articles from anywhere in the archive."""
    from libzim.reader import Archive
    zim = Archive(archive)
    total = getattr(zim, "all_entry_count", None) or getattr(zim, "entry_count", 0)
    found = 0
    for i in random.sample(range(total), min(total, limit * 40)):
        try:
            entry = zim._get_entry_by_id(i)
            if entry.is_redirect or "html" not in str(entry.get_item().mimetype).lower():
                continue
            hit = {"path": entry.path, "title": entry.title}
        except Exception:
            continue
        yield hit
        found += 1
        if found >= limit:
            return


def _metadata(zim, name):
    try:
        return bytes(zim.get_metadata(name)).decode("utf-8", "replace")[:300]
    except Exception:
        return ""


def read(archive, path):
    from libzim.reader import Archive
    zim = Archive(archive)
    entry = zim.get_entry_by_path(path)
    for _ in range(5):
        if not entry.is_redirect:
            break
        entry = entry.get_redirect_entry()
    item = entry.get_item()
    if "html" not in str(item.mimetype).lower() and "text" not in str(item.mimetype).lower():
        raise ValueError("That entry is not a text page.")
    if item.size > 4_000_000:
        raise ValueError("That page is too large to show.")
    return {"path": entry.path, "title": entry.title, "text": page_text(bytes(item.content))[:200000],
            "license": _metadata(zim, "License"), "creator": _metadata(zim, "Creator")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True)
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--search")
    ap.add_argument("--read")
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args()
    try:
        if a.search is not None:
            for hit in find(a.archive, a.search, max(1, min(a.limit, 25))):
                print(json.dumps(hit), flush=True)
            return 0
        if a.sample:
            for hit in sample(a.archive, max(1, min(a.limit, 80))):
                print(json.dumps(hit), flush=True)
            return 0
        if a.read is not None:
            print(json.dumps(read(a.archive, a.read)), flush=True)
            return 0
        from libzim.reader import Archive
        zim = Archive(a.archive)
        total = getattr(zim, "all_entry_count", None) or getattr(zim, "entry_count", 0)
        limit = max(1, min(a.limit, 100000))
        count = 0
        for i in range(total):
            if count >= limit:
                break
            try:
                entry = zim._get_entry_by_id(i)
                if getattr(entry, "is_redirect", False):
                    continue
                item = entry.get_item()
                if "html" not in str(getattr(item, "mimetype", "")).lower():
                    continue
                raw = bytes(item.content)
            except Exception:
                continue
            if len(raw) > 2_000_000:
                continue
            parser = Extractor()
            parser.feed(raw.decode("utf-8", errors="replace"))
            text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
            if len(text) < 80:
                continue
            # Plain ASCII JSON: on Windows a pipe uses the old code page, which cannot hold every letter.
            print(json.dumps({"path": entry.path, "title": entry.title, "text": text[:250000]}), flush=True)
            count += 1
        print("Extracted %d HTML entries." % count, file=sys.stderr)
        return 0
    except ImportError:
        print("Install optional helper: py -m pip install -r requirements-knowledge-library.txt", file=sys.stderr)
        return 3
    except Exception as exc:
        print("ZIM import failed: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
