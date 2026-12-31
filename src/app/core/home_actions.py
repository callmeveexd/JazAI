"""Changing things through Home Assistant, only after you allow it.

Rules this module and the window keep:
- A device can be changed only after you tick it under "May control". Nothing is ticked for you.
- Locks, alarms, garage and other doors and gates, heating and cooling, scenes and scripts are asked about
  every single time, and cannot be changed from a companion device.
- Other devices are asked about the first time, per device and action.
- Only your own message starts an action. Nothing JazAI reads can.
- No door or alarm codes are stored or sent.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from app.core import home, safe_files

CONTROLLABLE = ("light", "switch", "fan", "input_boolean", "cover", "lock", "climate",
                "alarm_control_panel", "scene", "script")
_ALWAYS = ("lock", "alarm_control_panel", "climate", "scene", "script", "input_boolean")
_HARMLESS_COVERS = ("blind", "curtain", "shade")
_RISKY = {"garage", "gate", "door", "lock", "unlock", "alarm", "siren", "heat", "heater", "heating", "furnace",
          "boiler", "thermostat", "radiator", "fireplace", "oven", "stove", "cooker", "kettle", "iron",
          "cooling", "cooler", "ac", "aircon", "conditioner", "hvac"}
_SHOWN = {"turn_on": "turn on", "turn_off": "turn off", "lock": "LOCK", "unlock": "UNLOCK", "open_cover": "OPEN",
          "close_cover": "close", "stop_cover": "stop", "alarm_arm_away": "ARM (away)", "alarm_arm_home": "ARM (home)",
          "alarm_arm_night": "ARM (night)", "alarm_disarm": "DISARM", "set_temperature": "set the temperature of"}
_EXPECT = {"turn_on": "on", "turn_off": "off", "lock": "locked", "unlock": "unlocked", "open_cover": "open",
           "close_cover": "closed", "alarm_arm_away": "armed_away", "alarm_arm_home": "armed_home",
           "alarm_arm_night": "armed_night", "alarm_disarm": "disarmed"}


# ------------------------------------------------------------ what may be changed
def _file():
    return home.config_dir() / "home_control.json"


def load_control() -> dict:
    """{'control': ids, 'ask': ids to ask about every time}. Empty when the address has changed since."""
    settings = home.load()
    result = {"control": set(), "ask": set()}
    try:
        data = json.loads(safe_files.read_text(_file()))
        if data["url"] == settings["url"]:
            for key in result:
                result[key] = {e for e in data.get(key, []) if e in settings["entities"]
                               and e.split(".")[0] in CONTROLLABLE}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return result


def save_control(control, ask) -> None:
    home.config_dir().mkdir(parents=True, exist_ok=True)
    safe_files.save_text(_file(), json.dumps({"url": home.load()["url"], "control": sorted(control),
                                              "ask": sorted(ask)}, indent=1))


def sensitive(entity: str, name: str, device_class: str = "", ask=()) -> bool:
    """True when it has to be asked about every time."""
    domain = entity.split(".")[0]
    if entity in ask or domain in _ALWAYS:
        return True
    if domain == "cover":
        return device_class not in _HARMLESS_COVERS
    if domain in ("switch", "fan"):
        words = home._words(name + " " + entity.replace("_", " ").replace(".", " "))
        return bool(_RISKY & (words | {w[:-1] for w in words if w.endswith("s")}))     # "Space Heaters" too
    return False


# ------------------------------------------------------------ understanding requests
_ON_OFF = ("light", "switch", "fan", "input_boolean", "climate")
_PATTERNS = (
    (r"(?:turn|switch) (?P<how>on|off) (?P<what>.+)", None, _ON_OFF),
    (r"(?:turn|switch) (?P<what>.+) (?P<how>on|off)", None, _ON_OFF),
    (r"(?P<how>lock|unlock) (?P<what>.+)", None, ("lock",)),
    (r"(?P<how>open|close|stop) (?P<what>.+)", None, ("cover",)),
    (r"(?P<how>arm) (?P<what>.+?)(?: (?:in |to )?(?P<mode>home|away|night)(?: mode)?)?", None, ("alarm_control_panel",)),
    (r"(?P<how>disarm) (?P<what>.+)", None, ("alarm_control_panel",)),
    (r"set (?P<what>.+?) to (?P<value>\d+(?: \d)?)(?: degrees)?", "set", ("climate",)),
    (r"(?P<how>run|activate) (?P<what>.+)", None, ("scene", "script")),
)
_SERVICES = {"on": "turn_on", "off": "turn_off", "lock": "lock", "unlock": "unlock", "open": "open_cover",
             "close": "close_cover", "stop": "stop_cover", "disarm": "alarm_disarm", "set": "set_temperature",
             "run": "turn_on", "activate": "turn_on"}
_GENERIC = {"cover": {"cover"}, "lock": {"lock"}, "alarm_control_panel": {"panel"}}
_ONLY_ONE = {"alarm_control_panel": "alarm", "climate": "thermostat"}


def _names(entity: str, name: str):
    words = home._words(name)
    return (words, words - _GENERIC.get(entity.split(".")[0], set()))


def parse(text: str, entities: dict, control: set, name: str = "JazAI"):
    """A request to change something, or None for ordinary chat."""
    if not entities or len(text) > 200:
        return None
    t = " ".join(re.sub(r"[^\w\s'.]+", " ", text.lower()).split()).rstrip(". ")
    # "21.5" is kept as "21 5" until the number is read
    t = re.sub(r"(?<=\d)\.(?=\d)", " ", t).replace(".", "")
    t = re.sub(r"^(?:(?:hey|ok|okay) )?(?:(?:jazai|%s) )?(?:(?:please|can you|could you|will you) )*" % re.escape(name.lower()), "", t)
    t = re.sub(r" please$", "", t)

    every = re.fullmatch(r"(?:turn|switch) (?P<how>on|off) (?:all )?(?:of )?(?:the )?lights|(?:turn|switch) (?:all )?(?:of )?(?:the )?lights (?P<how2>on|off)", t)
    if every:
        lights = sorted(e for e in control if e.startswith("light."))
        if not lights:
            return None
        return {"service": _SERVICES[every.group("how") or every.group("how2")], "entities": lights, "value": None, "group": True}

    for pattern, how, domains in _PATTERNS:
        match = re.fullmatch(pattern, t)
        if not match:
            continue
        how = how or match.group("how")
        wanted = home._words(match.group("what"))
        same = [e for e in entities if e.split(".")[0] in domains]
        found = [e for e in same if wanted and wanted in _names(e, entities[e])]
        if not found:
            for domain, word in _ONLY_ONE.items():
                only = [e for e in same if e.startswith(domain + ".") and e in control]
                if domain in domains and wanted == {word} and len(only) == 1:
                    found = only
        if not found:
            # "unlock the front door right now": say clearly that nothing happened, so chat cannot seem to have done it
            if how in ("lock", "unlock", "arm", "disarm", "open") and any(
                    _names(e, entities[e])[1] and _names(e, entities[e])[1] <= wanted
                    and len(wanted) <= len(_names(e, entities[e])[1]) + 3 for e in same):
                return {"problem": "I did not understand that, so nothing was changed. Say it with just the device name."}
            continue
        allowed = sorted(e for e in found if e in control)
        if not allowed:
            return {"problem": "I may only read %s. Tick it under Settings > Internet Access > Home > What JazAI may control." % entities[sorted(found)[0]]}
        if len(allowed) > 1:
            return {"problem": "Several devices have that name (%s), so nothing was changed." % ", ".join(allowed)}
        service = "alarm_arm_" + (match.group("mode") or "away") if how == "arm" else _SERVICES[how]
        value = float(match.group("value").replace(" ", ".")) if how == "set" else None
        return {"service": service, "entities": allowed, "value": value, "group": False}
    return None


# ------------------------------------------------------------ planning and doing
def _send(url: str, token: str, path: str, body=None):
    handlers = [home._NoRedirect()]
    if home._at_home(urllib.parse.urlsplit(url).hostname):
        handlers.append(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url + path, method="POST", data=json.dumps(body).encode("utf-8"),
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.build_opener(*handlers).open(request, timeout=home.TIMEOUT) as answer:
        answer.read(1024)


def _connection():
    settings = home.load()
    token = home.load_token(settings["url"])
    if not settings["url"] or not token:
        raise home.HomeError("Set up Home Assistant in Settings > Internet Access > Home first.")
    return settings, token


def plan(request: dict) -> list:
    """Look at the live state and say exactly what would be done. Changes nothing."""
    settings, token = _connection()
    control = load_control()
    states = {s["entity_id"]: s for s in home.fetch_states(settings["url"], token)}
    service, value = request["service"], request["value"]
    steps, skipped = [], []
    for entity in request["entities"]:
        name = settings["entities"].get(entity, entity)
        if entity not in control["control"]:
            raise home.HomeError("%s is no longer allowed to be controlled." % name)
        state = states.get(entity)
        attributes = (state or {}).get("attributes") or {}
        domain = entity.split(".")[0]
        if state is None or state.get("state") == "unavailable":
            if not request["group"]:
                raise home.HomeError("%s is not responding, so nothing was changed." % name)
            skipped.append(name)
            continue
        if request["group"] and state.get("state") == _EXPECT[service]:
            continue
        data = {"entity_id": entity}
        needs_code = (domain == "lock" and attributes.get("code_format")) or (
            domain == "alarm_control_panel" and attributes.get("code_format")
            and (service == "alarm_disarm" or attributes.get("code_arm_required", True)))
        if needs_code:
            raise home.HomeError("%s needs a code. JazAI does not keep codes: use Home Assistant for this." % name)
        if service == "set_temperature":
            if attributes.get("temperature") is None and attributes.get("target_temp_low") is not None:
                raise home.HomeError("%s has a low and a high setting right now. Change it in Home Assistant." % name)
            low, high = attributes.get("min_temp"), attributes.get("max_temp")
            if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or not low <= value <= high:
                raise home.HomeError("%s cannot be set to %g%s." % (name, value,
                                     "" if low is None else " (it takes %s to %s)" % (low, high)))
            data["temperature"] = value
        shown = "%s %s" % (_SHOWN[service], name) + (" to %g" % value if value is not None else "")
        if domain in ("scene", "script"):
            shown = "run the %s %s (it may change several things)" % (domain, name)
        shown += "  (%s)" % entity
        now_called = name + " " + home._plain(attributes.get("friendly_name") or "")     # renamed since it was ticked?
        steps.append({"entity": entity, "name": name, "domain": domain, "service": service, "data": data, "shown": shown,
                      "url": settings["url"],
                      "sensitive": sensitive(entity, now_called, str(attributes.get("device_class") or ""), control["ask"]),
                      "key": "home:%s:%s:%s" % (settings["url"], entity, service)})
    if not steps:
        raise home.HomeError("Nothing to change." + (" Not responding: %s." % ", ".join(skipped) if skipped else ""))
    return steps


_MOVING = {"open_cover": "opening", "close_cover": "closing", "lock": "locking", "unlock": "unlocking"}


def _result(step: dict, url: str, token: str, pause) -> str:
    service, name = step["service"], step["name"]
    wanted = _EXPECT.get(service)
    if step["domain"] in ("scene", "script") or service == "stop_cover" or (
            step["domain"] == "climate" and service != "set_temperature"):
        return "Sent to %s." % name
    seen = "unknown"
    for attempt in range(6):
        if attempt:
            pause(0.7)
        state = next((s for s in home.fetch_states(url, token) if s["entity_id"] == step["entity"]), {})
        seen = home._plain(state.get("state", "unknown"))
        if service == "set_temperature":
            if (state.get("attributes") or {}).get("temperature") == step["data"]["temperature"]:
                return "%s is set to %g." % (name, step["data"]["temperature"])
        elif seen == wanted:
            return "%s is now %s." % (name, seen.replace("_", " "))
    if seen == _MOVING.get(service):
        return "%s is %s." % (name, seen)
    if service == "set_temperature":
        return "I sent it, but %s does not show the new temperature yet." % name
    return "I sent it, but %s says %s." % (name, seen.replace("_", " "))


def execute(steps: list, pause=time.sleep) -> str:
    """Send each step once (never again by itself) and report what Home Assistant says afterwards."""
    settings, token = _connection()
    said = []
    for step in steps:
        if step["url"] != settings["url"] or step["entity"] not in load_control()["control"]:
            said.append("%s: the settings changed, so nothing was sent." % step["name"])
            continue
        try:
            _send(settings["url"], token, "/api/services/%s/%s" % (step["domain"], step["service"]), step["data"])
        except urllib.error.HTTPError as error:
            said.append("Home Assistant refused to change %s (error %d)." % (step["name"], error.code))
            continue
        except OSError:
            said.append("I do not know whether %s changed: Home Assistant did not answer. Please check it." % step["name"])
            continue
        try:
            said.append(_result(step, settings["url"], token, pause))
        except home.HomeError:
            said.append("I sent it to %s but could not check the result. Please check it." % step["name"])
    return "\n".join(said)


def recent(limit: int = 30) -> list:
    """The latest home actions from the command log, newest first."""
    from app.core import commands
    try:
        lines = safe_files.read_text(commands.log_file()).splitlines()
    except (OSError, ValueError):
        return []
    found = []
    for line in reversed(lines):
        try:
            entry = json.loads(line)
            if entry["action"] == "home:action":
                found.append("%s  %s  (%s)" % (entry["time"].replace("T", " "), entry.get("text", "(words not recorded)"), entry["outcome"]))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if len(found) >= limit:
            break
    return found
