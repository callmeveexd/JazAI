"""Ask Home Assistant how things are. Read only: this module can only send GET requests.

Only the devices you tick are ever mentioned. The access token is kept outside the program folder, locked
to your Windows account, and is only sent to the address it was saved with. Nothing here is given to the
language model or saved to memory.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from app.core import safe_files

DOMAINS = ("light", "switch", "fan", "cover", "lock", "binary_sensor", "sensor", "climate", "input_boolean",
           "alarm_control_panel", "scene", "script")
MAX_REPLY_BYTES = 20 * 1024 * 1024
TIMEOUT = 8


class HomeError(Exception):
    pass


def config_dir() -> Path:
    try:
        from app.core import platform_support as plat          # Linux and macOS folders, once that package is in
        return Path(plat.local_dir()) / "config"
    except ImportError:
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home().joinpath("AppData", "Local")) / "JazAI" / "config"


def clean_url(text: str) -> str:
    """'http://host:8123'. Plain http only for addresses at home, so the token never crosses the internet in the open."""
    text = str(text or "").strip()
    if "://" not in text:
        text = "http://" + text
    try:
        parts = urllib.parse.urlsplit(text)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise HomeError("That is not a web address.")
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password or "\\" in text:
        raise HomeError("Use an address such as http://homeassistant.local:8123.")
    if parts.scheme == "http" and not _at_home(host):
        raise HomeError("For an address outside your home network use https.")
    shown = "[%s]" % host if ":" in host else host
    return "%s://%s%s" % (parts.scheme, shown, ":%d" % port if port else "")


def _at_home(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".home", ".home.arpa", ".ts.net"))
    return address.is_private or address.is_loopback or address in ipaddress.ip_network("100.64.0.0/10")


# ------------------------------------------------------------ settings and token
def load() -> dict:
    result = {"url": "", "entities": {}}
    try:
        data = json.loads(safe_files.read_text(config_dir() / "home.json"))
        result["url"] = clean_url(data["url"]) if data.get("url") else ""
        result["entities"] = {k: v for k, v in data.get("entities", {}).items()
                              if isinstance(k, str) and isinstance(v, str) and k.split(".")[0] in DOMAINS}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, HomeError):
        pass
    return result


def save(url: str, entities: dict, token: str = "") -> None:
    """A new address needs the token typed again, so a saved token is never sent somewhere else."""
    url = clean_url(url)
    if token.strip():
        stored = {"url": url, "token": base64.b64encode(_lock(token.strip().encode("utf-8"))).decode("ascii")}
    elif not load_token(url):
        raise HomeError("Paste the access token for this address.")
    else:
        stored = None
    config_dir().mkdir(parents=True, exist_ok=True)
    if stored:
        safe_files.save_text(config_dir() / "home.token", json.dumps(stored))
        if os.name != "nt":
            os.chmod(config_dir() / "home.token", 0o600)        # no Windows lock here: only you may read it
    safe_files.save_text(config_dir() / "home.json", json.dumps({"url": url, "entities": entities}, indent=1))


def load_token(url: str) -> str:
    try:
        stored = json.loads(safe_files.read_text(config_dir() / "home.token"))
        if stored["url"] != url:
            return ""
        return _unlock(base64.b64decode(stored["token"])).decode("utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def forget() -> None:
    for name in ("home.token", "home.json"):
        (config_dir() / name).unlink(missing_ok=True)


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    function = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("Windows could not lock or unlock the token.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def _lock(data: bytes) -> bytes:
    return _dpapi(data, True) if os.name == "nt" else data      # Linux and macOS: only the file's permissions


def _unlock(data: bytes) -> bytes:
    return _dpapi(data, False) if os.name == "nt" else data


# ------------------------------------------------------------ reading
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                                             # the token stays with the address you typed


def fetch_states(url: str, token: str) -> list:
    url = clean_url(url)
    handlers = [_NoRedirect()]
    if _at_home(urllib.parse.urlsplit(url).hostname):
        handlers.append(urllib.request.ProxyHandler({}))
    try:
        request = urllib.request.Request(url + "/api/states", method="GET",
                                         headers={"Authorization": "Bearer " + token})
        with urllib.request.build_opener(*handlers).open(request, timeout=TIMEOUT) as answer:
            body = answer.read(MAX_REPLY_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise HomeError("Home Assistant refused the token." if error.code in (401, 403)
                        else "Home Assistant answered with error %d." % error.code)
    except (OSError, ValueError):
        raise HomeError("I could not reach Home Assistant.")
    try:
        states = json.loads(body) if len(body) <= MAX_REPLY_BYTES else None
    except ValueError:
        states = None
    if not isinstance(states, list):
        raise HomeError("That address did not answer like Home Assistant.")
    return [s for s in states if isinstance(s, dict) and isinstance(s.get("entity_id"), str)]


def _plain(value, limit=80) -> str:
    return "".join(c for c in str(value) if c.isprintable())[:limit].strip()


def readable(states: list) -> list:
    """(entity id, friendly name) for everything that can be ticked."""
    found = []
    for state in states:
        entity = state["entity_id"]
        if entity.split(".")[0] in DOMAINS:
            name = _plain((state.get("attributes") or {}).get("friendly_name") or entity.split(".", 1)[1].replace("_", " "))
            found.append((entity, name or entity))
    return sorted(found, key=lambda pair: (pair[1].lower(), pair[0]))


# ------------------------------------------------------------ understanding questions
_SKIP = {"the", "my", "in", "of", "a"}
_KIND_WORDS = {"sensor", "lock", "contact"}
_GROUPS = {"lights": ("light",), "switches": ("switch", "input_boolean"), "fans": ("fan",),
           "doors": ("lock", "cover", "binary_sensor"), "windows": ("cover", "binary_sensor"), "locks": ("lock",)}


def _words(text: str) -> frozenset:
    return frozenset(re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))) - _SKIP


def parse(text: str, entities: dict, name: str = "JazAI"):
    """What is being asked, or None for ordinary chat. Only ticked devices can match."""
    if not entities or len(text) > 200:
        return None
    t = " ".join(re.sub(r"[^\w\s']+", " ", text.lower()).split())
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:jazai|%s) )?(?:(?:please|can you tell me|tell me) )?" % re.escape(name.lower()), "", t)
    if re.fullmatch(r"(home|house) status|(how is|how's) (the house|my home|the home)", t):
        return ("all", "", sorted(entities))
    match = re.fullmatch(r"(?:are|is) (?:any|any of the|all|all the|all of the|the|my) (lights|switches|fans|doors|windows|locks) (on|off|open|closed|locked|unlocked)", t) \
        or re.fullmatch(r"(?:which|what) (lights|switches|fans|doors|windows|locks) are (on|off|open|closed|locked|unlocked)", t)
    if match:
        group, state = match.groups()
        chosen = [e for e, n in entities.items() if e.split(".")[0] in _GROUPS[group]
                  and (group not in ("doors", "windows") or group[:-1] in _words(n + " " + e.replace("_", " ").replace(".", " ")))]
        return ("group", group + " " + state, sorted(chosen)) if chosen else None
    match = (re.fullmatch(r"(?:is|are) (?P<what>.+?) (?:turned |switched )?(?:on|off|open|closed|locked|unlocked)(?: or (?:on|off|open|closed|locked|unlocked))?", t)
             or re.fullmatch(r"(?:what is|what's|whats) (?P<what>.+?)(?: reading| set to| at)?", t))
    if not match:
        return None
    wanted = _words(match.group("what"))
    chosen = [e for e, n in entities.items() if wanted and wanted in (_words(n), _words(n) - _KIND_WORDS)]
    return ("one", "", sorted(chosen)) if chosen else None


# ------------------------------------------------------------ answering
def _describe(state: dict) -> str:
    domain = state["entity_id"].split(".")[0]
    value = _plain(state.get("state"))
    attributes = state.get("attributes") or {}
    if value in ("unavailable", "unknown", ""):
        return "not responding" if value == "unavailable" else "unknown"
    if domain == "binary_sensor":
        if attributes.get("device_class") in ("door", "window", "garage_door", "opening"):
            return "open" if value == "on" else "closed"
        return value
    if domain == "sensor":
        return (value + " " + _plain(attributes.get("unit_of_measurement") or "", 12)).strip()
    if domain == "climate":
        now = attributes.get("current_temperature")
        return "set to " + value + (", now %s degrees" % _plain(now, 8) if now is not None else "")
    return value.replace("_", " ")


def answer(request, entities: dict, states: list) -> str:
    kind, detail, chosen = request
    found = {s["entity_id"]: s for s in states}
    described = [(entities[e], _describe(found[e]) if e in found else "not found in Home Assistant") for e in chosen]
    if kind != "group":
        return "\n".join("%s is %s." % pair for pair in described)
    group, wanted = detail.split()
    matching = [n for n, d in described if d == wanted]
    # Never say "none" or "all" while something cannot be read.
    doubtful = [n for n, d in described if d in ("not responding", "unknown", "not found in Home Assistant")]
    if matching:
        text = "%s %s: %s." % (group.capitalize(), wanted, ", ".join(matching))
    else:
        text = "I see none of your %s %s (%d checked)." % (group, wanted, len(described) - len(doubtful))
    if doubtful:
        text += " I could not read: " + ", ".join(doubtful) + "."
    return text


def respond(request) -> str:
    """Reads the live state and answers. Raises HomeError."""
    settings = load()
    token = load_token(settings["url"])
    if not settings["url"] or not token:
        raise HomeError("Set up Home Assistant in Settings > Internet Access > Home first.")
    return answer(request, settings["entities"], fetch_states(settings["url"], token))
