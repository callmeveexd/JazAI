"""Client for a local Kiwix server (kiwix-serve).

Why: importing a ZIM archive copies only a slice of it (the importer stops at
1,000 articles). kiwix-serve opens the whole archive, has its own full-text
index and answers in milliseconds, so JazAI can ask it directly instead.

kiwix-serve is a separate program (GPL), started only when the user chooses to.
This module only talks to it over HTTP on this computer, and:

  * only connects to 127.0.0.1 / localhost / ::1, unless told otherwise;
  * never installs or downloads anything, and never starts a server by itself;
  * uses the documented "public" endpoints: /catalog/v2/entries, /search and
    /raw (the /content and /suggest endpoints are private and may change);
  * treats everything it reads as data. Article text is plain text with scripts
    and styling removed. It is returned marked unverified and is never run.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_PORT = 8086
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
MAX_XML_BYTES = 4 * 1024 * 1024
MAX_PAGE_BYTES = 3 * 1024 * 1024
USER_AGENT = "JazAI-Kiwix/0.2"
BOOK_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,199}$")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class KiwixServerError(Exception):
    """Anything that goes wrong; the message is safe to show to the user."""


class KiwixUnavailable(KiwixServerError):
    """The server is not running (or not reachable on that address)."""


@dataclass
class Book:
    name: str
    title: str = ""
    summary: str = ""
    language: str = ""
    article_count: int = 0


@dataclass
class Hit:
    book: str
    title: str
    path: str
    snippet: str = ""
    trust: str = "unverified"


@dataclass
class Article:
    book: str
    path: str
    title: str
    text: str
    url: str = ""
    truncated: bool = False
    trust: str = "unverified"
    source: str = "kiwix-server"
    notes: list = field(default_factory=list)


# ---------------------------------------------------------------- small helpers

def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _children(node, name):
    return [c for c in node if _local(c.tag) == name]


def _child_text(node, name, default=""):
    for c in node:
        if _local(c.tag) == name:
            return "".join(c.itertext()).strip()
    return default


def _clean(text, limit=None):
    text = CONTROL.sub("", text or "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:limit] if limit else text


def _strip_tags(markup, limit=400):
    parser = _TextExtractor()
    try:
        parser.feed(markup or "")
        parser.close()
    except Exception:
        return _clean(re.sub(r"<[^>]*>", " ", markup or ""), limit)
    return _clean(parser.text(), limit)


def valid_book(name):
    return bool(BOOK_NAME.match(name or ""))


def valid_path(path):
    """A path inside a ZIM: relative, no '..', no scheme, no backslashes."""
    if not path or len(path) > 600 or CONTROL.search(path):
        return False
    if path.startswith("/") or "\\" in path or re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", path):
        return False
    return ".." not in path.split("/")


def _check_base(base_url, allow_remote=False):
    parts = urllib.parse.urlsplit(base_url or "")
    if parts.scheme != "http":
        raise KiwixServerError("The Kiwix server address must start with http://")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise KiwixServerError("The Kiwix server address must be just host and port.")
    host = (parts.hostname or "").lower()
    if host not in LOOPBACK and not allow_remote:
        raise KiwixServerError("JazAI only talks to a Kiwix server on this computer (127.0.0.1).")
    try:
        port = parts.port
    except ValueError:
        port = None
    if not port or not (0 < port < 65536):
        raise KiwixServerError("The Kiwix server address needs a port, for example http://127.0.0.1:%d" % DEFAULT_PORT)
    prefix = parts.path.rstrip("/")
    if prefix and not re.fullmatch(r"(/[A-Za-z0-9_.\-~]+)+", prefix):
        raise KiwixServerError("The Kiwix server address has an unusual path.")
    netloc = ("[%s]" % host if ":" in host else host) + ":%d" % port
    return "http://" + netloc + prefix, host


# ------------------------------------------------------------------ text extraction

class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "object", "embed", "canvas"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
             "ul", "ol", "table", "blockquote", "pre", "dd", "dt", "dl", "hr", "header", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.title, self._in_title, self._skip, self._h1 = [], "", False, 0, None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "h1" and self._h1 is None:
            self._h1 = []
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "h1" and isinstance(self._h1, list):
            self.title = self.title or _clean("".join(self._h1))
            self._h1 = False
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title = self.title or data.strip()
            return
        if isinstance(self._h1, list):
            self._h1.append(data)
        self.parts.append(data)

    def text(self):
        return "".join(self.parts)


class _ResultLinks(HTMLParser):
    """Fallback for servers that ignore format=xml: pulls links and nearby text
    out of the HTML result page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self._href, self._buf, self._last = [], None, [], None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if "/content/" in href:
                self._href, self._buf = href, []
        elif tag in ("li", "p", "div", "cite") and self._last is not None:
            self._last = self._last

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            item = {"href": self._href, "title": _clean("".join(self._buf), 200), "snippet": []}
            self.items.append(item)
            self._last, self._href = item, None

    def handle_data(self, data):
        if self._href is not None:
            self._buf.append(data)
        elif self._last is not None and len(" ".join(self._last["snippet"])) < 400:
            self._last["snippet"].append(data.strip())


def extract_text(markup, max_chars=12000):
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in parser.text().split("\n")]
    text = _clean("\n".join(ln for ln in lines))
    cut = len(text) > max_chars
    return parser.title, (text[:max_chars].rstrip() + "\n[cut: article continues]" if cut else text), cut


# ------------------------------------------------------------------------- the client

def _default_fetch(url, timeout, max_bytes):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy: local only
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.headers.get("Content-Type", ""), response.geturl(), response.read(max_bytes + 1)
    except urllib.error.HTTPError as error:
        try:
            body = error.read(2048)
        except Exception:
            body = b""
        return error.code, error.headers.get("Content-Type", "") if error.headers else "", url, body
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise KiwixUnavailable("Could not reach the Kiwix server (%s)." % type(error).__name__) from error


class KiwixClient:
    def __init__(self, base_url="http://127.0.0.1:%d" % DEFAULT_PORT, timeout=8.0, fetch=None, allow_remote=False):
        self.base, self._host = _check_base(base_url, allow_remote)
        self.timeout = timeout
        self._fetch = fetch or _default_fetch

    # -- plumbing
    def _get(self, path, params=None, max_bytes=MAX_XML_BYTES):
        url = self.base + path + ("?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote) if params else "")
        status, ctype, final, body = self._fetch(url, self.timeout, max_bytes)
        if urllib.parse.urlsplit(final or url).hostname not in (self._host, None):
            raise KiwixServerError("The Kiwix server sent me somewhere else; stopped.")
        if len(body) > max_bytes:
            raise KiwixServerError("That answer from Kiwix was too large; stopped.")
        return status, ctype or "", body

    # -- checks
    def ping(self):
        """True if a Kiwix server answers here."""
        try:
            status, _, body = self._get("/catalog/v2/root.xml", max_bytes=MAX_XML_BYTES)
        except KiwixServerError:
            return False
        return status == 200 and b"<feed" in body[:4096]

    # -- library
    def books(self, limit=200):
        status, _, body = self._get("/catalog/v2/entries", {"count": max(1, min(int(limit), 1000))})
        if status != 200:
            raise KiwixServerError("The Kiwix server answered %d when I asked for its library." % status)
        try:
            root = ET.fromstring(body)
        except ET.ParseError as error:
            raise KiwixServerError("The Kiwix library list was not readable.") from error
        out = []
        for entry in _children(root, "entry"):
            name = _child_text(entry, "name")
            if not name:
                for link in _children(entry, "link"):
                    found = re.search(r"/content/([^/?#]+)", link.attrib.get("href", ""))
                    if found:
                        name = urllib.parse.unquote(found.group(1))
                        break
            if not valid_book(name):
                continue
            try:
                count = int(_child_text(entry, "articleCount") or 0)
            except ValueError:
                count = 0
            out.append(Book(name, _clean(_child_text(entry, "title"), 200), _clean(_child_text(entry, "summary"), 400),
                            _child_text(entry, "language")[:12], count))
        return out

    # -- search
    def search(self, query, books=None, limit=8, max_books=3):
        """Full-text search. Returns Hit objects, best first, across up to max_books books."""
        query = _clean(query or "", 200).replace("\n", " ").strip()
        if not query:
            return []
        limit = max(1, min(int(limit), 50))
        names = [b for b in (books or []) if valid_book(b)]
        if not names:
            names = [b.name for b in self.books()][:max_books]
        hits, seen = [], set()
        for name in names[:max_books]:
            for hit in self._search_book(name, query, limit):
                if (hit.book, hit.path) not in seen:
                    seen.add((hit.book, hit.path))
                    hits.append(hit)
        return hits[: limit * max(1, min(len(names), max_books))]

    def _search_book(self, name, query, limit):
        params = {"books.name": name, "pattern": query, "pageLength": limit, "start": 0, "format": "xml"}
        status, ctype, body = self._get("/search", params)
        if status == 400:                                    # older servers call it "content"
            params["content"] = params.pop("books.name")
            status, ctype, body = self._get("/search", params)
        if status == 404:
            raise KiwixServerError("The book %r is not in this Kiwix server." % name)
        if status != 200:
            raise KiwixServerError("Kiwix search failed (HTTP %d)." % status)
        return self._parse_results(name, body)[:limit]

    def _parse_results(self, name, body):
        hits = []
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            root = None
        if root is not None and _local(root.tag) == "rss":
            for item in (i for i in root.iter() if _local(i.tag) == "item"):
                title = _clean(_child_text(item, "title"), 200)
                hit = self._make_hit(name, _child_text(item, "link"), title, _strip_tags(_child_text(item, "description")))
                if hit:
                    hits.append(hit)
            return hits
        parser = _ResultLinks()                              # HTML page instead of XML
        parser.feed(body.decode("utf-8", "replace"))
        for item in parser.items:
            hit = self._make_hit(name, item["href"], item["title"], _clean(" ".join(x for x in item["snippet"] if x), 400))
            if hit:
                hits.append(hit)
        return hits

    def _make_hit(self, name, link, title, snippet):
        path = urllib.parse.unquote(urllib.parse.urlsplit(link or "").path)
        found = re.search(r"/content/([^/]+)/(.+)$", path)
        if not found or found.group(1) != name:
            return None
        article_path = found.group(2)
        if not valid_path(article_path):
            return None
        return Hit(name, title or article_path.rsplit("/", 1)[-1], article_path, snippet)

    # -- articles
    def article(self, book, path, max_chars=12000):
        if not valid_book(book):
            raise KiwixServerError("That is not a valid book name.")
        if not valid_path(path):
            raise KiwixServerError("That is not a valid article path.")
        url_path = "/raw/%s/content/%s" % (urllib.parse.quote(book, safe=""), urllib.parse.quote(path, safe="/"))
        status, ctype, body = self._get(url_path, max_bytes=MAX_PAGE_BYTES)
        if status == 404:
            raise KiwixServerError("That article was not found.")
        if status != 200:
            raise KiwixServerError("Kiwix answered %d for that article." % status)
        if "html" not in ctype.lower():
            raise KiwixServerError("That entry is not a text article (it is %s)." % (ctype.split(";")[0] or "unknown"))
        title, text, cut = extract_text(body.decode("utf-8", "replace"), max_chars)
        return Article(book, path, title or path.rsplit("/", 1)[-1], text, self.base + url_path, cut)


def format_for_prompt(articles, max_chars=6000):
    """Plain text block for the language model. Labeled so it is read as reference text only."""
    blocks, used = [], 0
    for a in articles:
        head = ("Title: %s\nSource: Kiwix book %s, article %s\nVerification: %s\nPassage: " % (a.title, a.book, a.path, a.trust))
        room = max_chars - used - len(head)
        if room < 200:
            break
        body = a.text[:room]
        blocks.append(head + body)
        used += len(head) + len(body)
    return "\n\n".join(blocks)


# ------------------------------------------------------------- starting the server (on request)

def default_install_dir():
    """Where JazAI would keep its own copy of kiwix-serve (never downloaded automatically)."""
    try:
        from app.core import platform_support as plat
        return Path(plat.local_dir()) / "kiwix"
    except ImportError:
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / ".local" / "share") / "JazAI" / "kiwix"


def find_executable(explicit=None):
    """Path to kiwix-serve, or None. Looks only in the folder JazAI manages and on PATH."""
    if explicit:
        return str(explicit) if Path(explicit).is_file() else None
    for name in ("kiwix-serve.exe", "kiwix-serve"):
        candidate = default_install_dir() / name
        if candidate.is_file():
            return str(candidate)
    return shutil.which("kiwix-serve")


def _launch_kwargs():
    try:
        from app.core import platform_support as plat
        return dict(plat.service_kwargs())
    except ImportError:
        if os.name == "nt":
            return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        return {"start_new_session": True}


def port_in_use(port, host="127.0.0.1"):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


class ServerProcess:
    """Starts kiwix-serve for the ZIM files you name, on 127.0.0.1 only, and stops it again.

    Only stops a server this object started itself."""

    def __init__(self, exe, zims, port=DEFAULT_PORT, log_path=None, launch_kwargs=None):
        self.exe = [exe] if isinstance(exe, (str, os.PathLike)) else list(exe)
        self.zims = [str(z) for z in zims]
        self.port = int(port)
        self.log_path = log_path
        self._launch = launch_kwargs
        self.proc = None
        self._log = None
        if not self.exe or not (0 < self.port < 65536):
            raise KiwixServerError("Need the kiwix-serve program and a valid port.")
        if not self.zims or len(self.zims) > 16:
            raise KiwixServerError("Give between 1 and 16 .zim files.")
        for z in self.zims:
            if Path(z).suffix.lower() != ".zim" or not Path(z).is_file():
                raise KiwixServerError("Not a .zim file: %s" % z)

    def command(self):
        return self.exe + ["--address", "127.0.0.1", "--port", str(self.port), "--nolibrarybutton",
                           "--blockexternal", "--threads", "2"] + self.zims

    @property
    def client(self):
        return KiwixClient("http://127.0.0.1:%d" % self.port)

    def _probe(self):
        return KiwixClient("http://127.0.0.1:%d" % self.port, timeout=1.5).ping()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, wait=15.0):
        """Returns a ready KiwixClient. Reuses a Kiwix server already answering on this port."""
        client = self.client
        if self._probe():
            return client
        if port_in_use(self.port):
            raise KiwixServerError("Port %d is used by another program. Pick a different port." % self.port)
        kwargs = dict(self._launch if self._launch is not None else _launch_kwargs())
        if self.log_path:
            Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
            self._log = open(self.log_path, "ab")
        try:
            self.proc = subprocess.Popen(self.command(), stdin=subprocess.DEVNULL,
                                         stdout=self._log or subprocess.DEVNULL,
                                         stderr=self._log or subprocess.DEVNULL, **kwargs)
        except OSError as error:
            self._close_log()
            raise KiwixServerError("Could not start kiwix-serve (%s)." % type(error).__name__) from error
        end = time.monotonic() + float(wait)
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                code = self.proc.returncode
                self._close_log()
                raise KiwixServerError("kiwix-serve stopped right away (exit code %s)." % code)
            if self._probe():
                return client
            time.sleep(0.2)
        self.stop()
        raise KiwixServerError("kiwix-serve did not answer within %d seconds." % int(wait))

    def stop(self, timeout=5.0):
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout)
        self._close_log()

    def _close_log(self):
        if self._log:
            try:
                self._log.close()
            finally:
                self._log = None
