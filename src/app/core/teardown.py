"""Website teardown: "how is example.com built?" gives a short write-up of what a public page is made with.

What it does, and what it does not:
  * It reads ONE public page (the HTML and the response headers). It never runs the page's scripts
    and never logs in, so it only reports what the page itself reveals.
  * It only opens http/https addresses on ports 80 and 443, and refuses any address that is not on
    the public internet (your own computer, your home network, cloud metadata addresses), including
    after redirects.
  * The answer is built by fixed rules from a list of fingerprints, not written by the AI model, so a
    web page cannot give JazAI instructions through it.
  * Like opening a website, the first use asks you to confirm.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
TIMEOUT = 10
USER_AGENT = "JazAI-Teardown/1.0 (reads one public page; https://github.com/callmeveexd/JazAI)"


class TeardownError(Exception):
    pass


# ------------------------------------------------------------ understanding text
_DOMAIN = r"((?:https?://)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?::\d{2,5})?(?:/[^\s]*)?)"
_ASK = [
    r"how (?:is|was|does|did) {d} (?:built|made|put together|coded|work)",
    r"what (?:is|was) {d} (?:built|made) (?:with|using|on)",
    r"what (?:tech|technology|stack|framework|tools?)(?: stack)? (?:does|is) {d}(?: (?:use|using|built with))?",
    r"what (?:tech|technology|stack)(?: stack)? (?:does|is) {d}",
    r"(?:tear ?down|teardown|analy[sz]e|inspect|break down|take apart|look at|dissect)(?: the)?(?: website| site| page| web page)? {d}",
    r"(?:tear ?down|teardown|analy[sz]e|inspect) (?:the )?(?:website|site|page) (?:at )?{d}",
    r"(?:what|which) (?:is|are) {d} (?:running|using|made of)",
]


def parse(text: str):
    """Return the web address to look at if the text asks how a site is built, otherwise None."""
    raw = " ".join((text or "").split())
    if not raw or len(raw.split()) > 25:
        return None
    lowered = raw.lower().strip(" ?!.")
    lowered = re.sub(r"^(?:(?:hey|ok|okay)\s+)?(?:please\s+|can you\s+|could you\s+|will you\s+)+", "", lowered)
    for pattern in _ASK:
        match = re.search(pattern.format(d=_DOMAIN), lowered)
        if match:
            return normalize_url(match.group(1))
    return None


def normalize_url(value: str) -> str:
    value = value.strip().rstrip(".,;:!?)")
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    return value


# ------------------------------------------------------------ safe fetching
def _public(host: str, resolver=socket.getaddrinfo) -> bool:
    try:
        infos = resolver(host, None)
    except OSError:
        raise TeardownError("I could not find that website.")
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise TeardownError("I could not find that website.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%")[0])
        except ValueError:
            return False
        if not ip.is_global:
            return False
    return True


def check_url(url: str, resolver=socket.getaddrinfo) -> str:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise TeardownError("I can only look at web addresses that start with http or https.")
    if parts.username or parts.password or "\\" in parts.netloc:     # a backslash is read differently when connecting
        raise TeardownError("I will not open addresses that contain a login.")
    try:
        port = parts.port
    except ValueError:
        raise TeardownError("That web address does not look right.")
    if port not in (None, 80, 443):
        raise TeardownError("I only open the normal web ports (80 and 443).")
    if not _public(parts.hostname, resolver):
        raise TeardownError("That address is not on the public internet, so I will not open it.")
    return url


@dataclass
class Page:
    url: str
    status: int
    headers: dict
    html: str
    seconds: float
    size: int
    truncated: bool = False
    redirects: list = field(default_factory=list)


class _Reply:
    """What fetch() and the calendar download need from an answer."""

    def __init__(self, connection, response):
        from requests.structures import CaseInsensitiveDict
        self._connection, self._response = connection, response
        self.status_code = response.status
        self.headers = CaseInsensitiveDict(response.getheaders())

    def iter_content(self, size):
        packed = self.headers.get("Content-Encoding", "").lower() in ("gzip", "deflate")
        inflater = zlib.decompressobj(32 + zlib.MAX_WBITS) if packed else None
        while True:
            piece = self._response.read(size)
            if not piece:
                return
            if inflater is None:
                yield piece
                continue
            while piece:                        # a little at a time: the caller stops at its size limit
                out = inflater.decompress(piece, size)
                piece = inflater.unconsumed_tail
                if out:
                    yield out

    def close(self):
        self._response.close()
        self._connection.close()


def safe_get(url: str, headers: dict, timeout: float = TIMEOUT, resolver=socket.getaddrinfo):
    """One GET without following redirects. The name is looked up once and the connection goes to the address
    that was checked, so it cannot answer "public" to the check and "your own network" to the connection.
    Behind a proxy the proxy does the looking up, so the request goes through it as before."""
    import requests
    from app.core import web_research as wr

    if requests.utils.select_proxy(url, requests.utils.get_environ_proxies(url)):
        return requests.get(url, headers=headers, timeout=timeout, allow_redirects=False, stream=True)
    parts = urlparse(requests.utils.requote_uri(url))
    default = 443 if parts.scheme == "https" else 80
    port = parts.port or default
    host = parts.hostname if ":" in parts.hostname else parts.hostname.encode("idna").decode("ascii")
    try:
        addresses = wr.public_addresses(host, port, resolver)
    except wr.WebError as error:
        raise TeardownError(str(error))
    path = (parts.path or "/") + (";" + parts.params if parts.params else "") + ("?" + parts.query if parts.query else "")
    target = wr.Target(parts.scheme, host, port, path)
    connection = wr._Connection(target, addresses, wr.default_connect,
                                lambda sock, name: wr.default_tls_context().wrap_socket(sock, server_hostname=name), timeout)
    try:
        connection.putrequest("GET", path, skip_accept_encoding=True)
        for key, value in dict(headers, **{"Accept-Encoding": "gzip, deflate", "Connection": "close"}).items():
            connection.putheader(key, value)
        connection.endheaders()
        return _Reply(connection, connection.getresponse())
    except Exception:
        connection.close()
        raise


def fetch(url: str, getter=None, resolver=socket.getaddrinfo) -> Page:
    """Download one page safely. `getter` and `resolver` can be replaced (used by the tests)."""
    if getter is None:
        def getter(u):
            return safe_get(u, {"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"}, resolver=resolver)
    redirects = []
    started = time.monotonic()
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        check_url(current, resolver)
        try:
            response = getter(current)
        except TeardownError:
            raise
        except Exception as error:
            raise TeardownError("I could not reach that website (%s)." % type(error).__name__)
        status = int(response.status_code)
        if status in (301, 302, 303, 307, 308) and response.headers.get("Location"):
            redirects.append(current)
            current = urljoin(current, response.headers["Location"])
            try:
                response.close()
            except Exception:
                pass
            continue
        kind = response.headers.get("Content-Type", "")
        if status >= 400:
            raise TeardownError("The website answered with an error (%d)." % status)
        if kind and "html" not in kind.lower() and "xml" not in kind.lower():
            raise TeardownError("That address is not a web page (it is %s)." % kind.split(";")[0])
        data, truncated = b"", False
        for chunk in response.iter_content(65536):
            data += chunk
            if len(data) > MAX_BYTES:
                data, truncated = data[:MAX_BYTES], True
                break
        try:
            response.close()
        except Exception:
            pass
        charset = "utf-8"
        match = re.search(r"charset=([\w-]+)", kind, re.I)
        if match:
            charset = match.group(1)
        try:
            html = data.decode(charset, errors="replace")
        except LookupError:
            html = data.decode("utf-8", errors="replace")
        return Page(current, status, {k.lower(): v for k, v in response.headers.items()}, html,
                    time.monotonic() - started, len(data), truncated, redirects)
    raise TeardownError("That address redirects too many times.")


# ------------------------------------------------------------ recognising what it is made with
# (label, group, regexes searched in the HTML; "h:" prefix searches response headers instead)
FINGERPRINTS = [
    ("Next.js", "framework", [r"/_next/", r"__NEXT_DATA__", r"h:x-powered-by:next\.js"]),
    ("Nuxt", "framework", [r"/_nuxt/", r"window\.__NUXT__", r"id=\"__nuxt\""]),
    ("SvelteKit / Svelte", "framework", [r"/_app/immutable/", r"data-sveltekit", r"\bsvelte-[a-z0-9]{5,}\b"]),
    ("Astro", "framework", [r"astro-island", r"/_astro/", r"<meta name=\"generator\" content=\"astro"]),
    ("Gatsby", "framework", [r"id=\"___gatsby\"", r"/page-data/"]),
    ("Remix", "framework", [r"__remixContext", r"/build/_assets/"]),
    ("Angular", "framework", [r"\bng-version=", r"<app-root"]),
    ("Vue", "framework", [r"\bdata-v-[0-9a-f]{6,}", r"\bdata-vue-", r"__VUE__", r"vue(?:\.runtime)?(?:\.global)?(?:\.min)?\.js"]),
    ("React", "framework", [r"data-reactroot", r"react(?:-dom)?(?:\.production)?(?:\.min)?\.js", r"__REACT_DEVTOOLS", r"id=\"root\""]),
    ("Preact", "framework", [r"preact(?:\.min)?\.js", r"__PREACT"]),
    ("Alpine.js", "framework", [r"\bx-data=", r"alpinejs"]),
    ("htmx", "framework", [r"\bhx-(?:get|post|swap|target)=", r"htmx(?:\.min)?\.js"]),
    ("jQuery", "library", [r"jquery(?:[-.]\d[\d.]*)?(?:\.min)?\.js"]),
    ("Bootstrap", "styling", [r"bootstrap(?:\.bundle)?(?:\.min)?\.(?:css|js)", r"class=\"[^\"]*\bcol-(?:md|lg|sm)-\d"]),
    ("Tailwind CSS", "styling", [r"tailwind", r"class=\"[^\"]{0,200}\b(?:flex|grid) [^\"]{0,200}\bitems-center\b[^\"]{0,200}\bjustify-(?:between|center)\b"]),
    ("three.js (3D / WebGL)", "graphics", [r"three(?:\.module)?(?:\.min)?\.js", r"/three@", r"\bTHREE\.", r"@react-three"]),
    ("Babylon.js (3D)", "graphics", [r"babylon(?:\.js|js)"]),
    ("PixiJS (2D WebGL)", "graphics", [r"pixi(?:\.min)?\.js"]),
    ("p5.js", "graphics", [r"p5(?:\.min)?\.js"]),
    ("Lottie animations", "animation", [r"lottie(?:-player|\.min)?\.js", r"bodymovin"]),
    ("GSAP animation", "animation", [r"gsap(?:\.min)?\.js", r"ScrollTrigger", r"/gsap@"]),
    ("Framer Motion", "animation", [r"framer-motion", r"data-framer-"]),
    ("Lenis smooth scroll", "animation", [r"lenis"]),
    ("Locomotive Scroll", "animation", [r"locomotive-scroll"]),
    ("Splitting / text effects", "animation", [r"splitting(?:\.min)?\.js", r"splittype", r"split-type"]),
    ("WordPress", "cms", [r"/wp-content/", r"/wp-includes/", r"<meta name=\"generator\" content=\"wordpress"]),
    ("Shopify", "cms", [r"cdn\.shopify\.com", r"Shopify\.theme", r"h:x-shopid:"]),
    ("Webflow", "cms", [r"\bdata-wf-(?:page|site)=", r"webflow\.(?:js|com)"]),
    ("Wix", "cms", [r"static\.wixstatic\.com", r"wix-ui-"]),
    ("Squarespace", "cms", [r"static1\.squarespace\.com", r"Squarespace"]),
    ("Framer (site builder)", "cms", [r"framerusercontent\.com", r"<meta name=\"generator\" content=\"framer"]),
    ("Ghost", "cms", [r"<meta name=\"generator\" content=\"ghost"]),
    ("Drupal", "cms", [r"drupal-settings-json", r"<meta name=\"generator\" content=\"drupal"]),
    ("Joomla", "cms", [r"<meta name=\"generator\" content=\"joomla"]),
    ("Google Analytics / Tag Manager", "analytics", [r"googletagmanager\.com", r"google-analytics\.com", r"gtag\("]),
    ("Plausible", "analytics", [r"plausible\.io/js"]),
    ("Fathom", "analytics", [r"usefathom\.com"]),
    ("Segment", "analytics", [r"cdn\.segment\.com"]),
    ("Hotjar", "analytics", [r"static\.hotjar\.com"]),
    ("Meta Pixel", "analytics", [r"connect\.facebook\.net"]),
    ("Sentry", "analytics", [r"sentry-cdn\.com", r"browser\.sentry"]),
    ("Stripe", "payments", [r"js\.stripe\.com"]),
    ("PayPal", "payments", [r"paypal\.com/sdk"]),
    ("Google Fonts", "fonts", [r"fonts\.googleapis\.com", r"fonts\.gstatic\.com"]),
    ("Adobe Fonts", "fonts", [r"use\.typekit\.net"]),
    ("Cloudflare", "hosting", [r"h:server:cloudflare", r"h:cf-ray:", r"cdn-cgi/"]),
    ("Vercel", "hosting", [r"h:server:vercel", r"h:x-vercel-id:"]),
    ("Netlify", "hosting", [r"h:server:netlify", r"h:x-nf-request-id:"]),
    ("GitHub Pages", "hosting", [r"h:server:github\.com", r"h:x-github-request-id:"]),
    ("Amazon CloudFront", "hosting", [r"h:x-amz-cf-id:", r"h:via:.*cloudfront"]),
    ("Fastly", "hosting", [r"h:x-served-by:.*cache", r"h:x-fastly-request-id:"]),
    ("Akamai", "hosting", [r"h:server:akamai", r"h:x-akamai"]),
    ("Fly.io", "hosting", [r"h:fly-request-id:", r"h:server:fly"]),
]
GROUP_TITLES = [("framework", "Built with"), ("graphics", "Graphics"), ("animation", "Motion"), ("library", "Libraries"),
                ("styling", "Styling"), ("cms", "Site builder or CMS"), ("hosting", "Hosting and delivery"),
                ("analytics", "Tracking and monitoring"), ("payments", "Payments"), ("fonts", "Fonts")]
SECURITY_HEADERS = [("strict-transport-security", "HSTS"), ("content-security-policy", "Content-Security-Policy"),
                    ("x-content-type-options", "X-Content-Type-Options"), ("referrer-policy", "Referrer-Policy"),
                    ("permissions-policy", "Permissions-Policy")]


def _match(pattern: str, html: str, headers: dict) -> bool:
    if pattern.startswith("h:"):
        name, _, expression = pattern[2:].partition(":")
        value = headers.get(name, "")
        return bool(value) and bool(re.search(expression, value, re.I)) if expression else bool(value)
    return bool(re.search(pattern, html, re.I))


_META = r"<meta[^<>]{1,300}name=[\"']%s[\"'][^<>]{1,300}content=[\"'](.{0,2000}?)[\"']"


def analyze(page: Page) -> dict:
    html, headers = page.html, page.headers
    found = {}
    for label, group, patterns in FINGERPRINTS:
        hits = sum(1 for p in patterns if _match(p, html, headers))
        if hits:
            found.setdefault(group, []).append((label, hits))
    # Every search below is bounded: Python holds its global lock during a search, so a slow one on an odd page freezes all of JazAI.
    title = re.search(r"<title[^<>]*>(.*?)(</title>|\Z)", html, re.I | re.S)
    desc = re.search(_META % "description", html, re.I | re.S)
    generator = re.search(_META % "generator", html, re.I | re.S)
    scripts = re.findall(r"<script\b([^<>]*)>", html, re.I)
    external = [s for s in scripts if re.search(r"\bsrc=", s, re.I)]
    modules = [s for s in scripts if re.search(r"type=[\"']module[\"']", s, re.I)]
    return {
        "url": page.url, "status": page.status, "seconds": round(page.seconds, 2), "size": page.size, "truncated": page.truncated,
        "title": _text(title.group(1)) if title and title.group(2) else "", "description": _text(desc.group(1)) if desc else "",
        "generator": _text(generator.group(1)) if generator else "",
        "server": headers.get("server", ""), "powered_by": headers.get("x-powered-by", ""),
        "found": found, "redirects": len(page.redirects),
        "scripts": len(scripts), "external_scripts": len(external), "module_scripts": len(modules),
        "stylesheets": len(re.findall(r"<link[^<>]{1,300}rel=[\"']stylesheet[\"']", html, re.I)),
        "images": len(re.findall(r"<img\b", html, re.I)), "canvases": len(re.findall(r"<canvas\b", html, re.I)),
        "videos": len(re.findall(r"<video\b", html, re.I)), "svgs": len(re.findall(r"<svg\b", html, re.I)),
        "spa_shell": len(re.sub(r"<[^<>]+>", " ", re.sub(r"<(script|style)\b.*?(?:</\1>|\Z)", " ", html, flags=re.I | re.S)).split()) < 40 and bool(scripts),
        "security": [label for name, label in SECURITY_HEADERS if name in headers],
        "missing_security": [label for name, label in SECURITY_HEADERS if name not in headers],
        "compressed": headers.get("content-encoding", ""),
    }


def _text(value: str) -> str:
    value = re.sub(r"<[^>]+>", "", value[:5000])
    value = value.replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
    return " ".join(value.split())[:160]


def report(info: dict) -> str:
    """Plain-language write-up (a few short paragraphs)."""
    host = urlparse(info["url"]).hostname or info["url"]
    lines = []
    head = "Teardown of %s" % host
    if info["title"]:
        head += ': "%s"' % info["title"]
    lines.append(head)
    if info["description"]:
        lines.append(info["description"])
    found = info["found"]
    if not found and not info["generator"]:
        lines.append("I could not recognise a known framework or builder from the page itself. It looks like "
                     + ("a page that loads almost everything with scripts." if info["spa_shell"] else "mostly plain HTML and CSS."))
    for group, title in GROUP_TITLES:
        if group in found:
            names = ", ".join(sorted(n for n, _ in found[group]))
            lines.append("%s: %s." % (title, names))
    if info["generator"] and not any(info["generator"].lower().startswith(n.lower().split()[0]) for g in found.values() for n, _ in g):
        lines.append("It says it was generated by: %s." % info["generator"])
    if info["server"] or info["powered_by"]:
        lines.append("Server says: %s." % ", ".join(x for x in (info["server"], info["powered_by"]) if x))
    shape = []
    if info["external_scripts"] or info["scripts"]:
        shape.append("%d script%s (%d loaded from files%s)" % (info["scripts"], "" if info["scripts"] == 1 else "s", info["external_scripts"],
                                                              ", %d as modules" % info["module_scripts"] if info["module_scripts"] else ""))
    for key, word in (("stylesheets", "stylesheet"), ("images", "image"), ("canvases", "canvas element"), ("videos", "video"), ("svgs", "inline SVG")):
        if info[key]:
            shape.append("%d %s%s" % (info[key], word, "" if info[key] == 1 else "s"))
    if shape:
        lines.append("The page holds " + ", ".join(shape) + ".")
    if info["canvases"] and "graphics" not in found:
        lines.append("It draws on a canvas, so some of what you see is probably made by code (graphics or effects).")
    if info["spa_shell"]:
        lines.append("Its HTML has almost no text of its own, so the page is built in your browser by scripts after it loads.")
    lines.append("The page came back in %.1f seconds, %s%s." % (info["seconds"], _size(info["size"]),
                 " (cut off at the limit I read)" if info["truncated"] else ""))
    if info["missing_security"] and len(info["missing_security"]) < len(SECURITY_HEADERS):
        lines.append("Security headers present: %s. Not seen: %s." % (", ".join(info["security"]), ", ".join(info["missing_security"])))
    elif not info["security"]:
        lines.append("I saw none of the common security headers.")
    else:
        lines.append("It sends all the common security headers.")
    lines.append("This is only what the page's HTML and headers reveal. I did not run its scripts or open its other files, so the real stack may be bigger.")
    return "\n".join(lines)


def _size(n: int) -> str:
    return "%.0f KB" % (n / 1000) if n < 1_000_000 else "%.1f MB" % (n / 1_000_000)


def teardown(url: str, getter=None, resolver=socket.getaddrinfo) -> str:
    return report(analyze(fetch(url, getter, resolver)))
