# Separate GPL-3.0-or-later helper process; not imported by JazAI's main application.
import argparse
import json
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True)
    ap.add_argument("--limit", type=int, default=1000)
    a = ap.parse_args()
    try:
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
