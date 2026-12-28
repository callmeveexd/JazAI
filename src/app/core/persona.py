"""Assistant name and speaking style.

Settings live in %LOCALAPPDATA%\\JazAI\\config\\persona.json. They only add a short style
block to the assistant's instructions. They never replace the memory and honesty rules,
and they never change what the assistant is allowed to do.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app.core.model_settings import replace_file

DEFAULT_NAME = "JazAI"

STYLES = {
    "friendly": ("Friendly", "Friendly and conversational. Explain things clearly when asked."),
    "concise": ("Concise and dry",
                "Calm, quick and efficient, with an occasional light, dry remark. "
                "Answer first, in one to three short sentences. Skip filler, greetings and "
                "restating the question. Offer detail only if asked or if something important is at stake."),
    "plain": ("Plain and brief",
              "Plain, neutral and short. No jokes. Give the answer and only what is needed to use it."),
}
DEFAULT_STYLE = "friendly"

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '\\-]{0,23}$")


def config_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "JazAI" / "config" / "persona.json"


def valid_name(text) -> bool:
    return isinstance(text, str) and bool(_NAME.fullmatch(text.strip()))


def load_settings() -> dict:
    result = {"name": DEFAULT_NAME, "address_as": "", "style": DEFAULT_STYLE}
    try:
        data = json.loads(config_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    if valid_name(data.get("name")):
        result["name"] = data["name"].strip()
    address = data.get("address_as")
    if isinstance(address, str) and (address.strip() == "" or valid_name(address)):
        result["address_as"] = address.strip()
    if isinstance(data.get("style"), str) and data["style"] in STYLES:
        result["style"] = data["style"]
    return result


def save_settings(settings: dict) -> dict:
    name = (settings.get("name") or "").strip() or DEFAULT_NAME
    if not valid_name(name):
        raise ValueError("The name can use letters, numbers, spaces, ' and -, up to 24 characters.")
    address = (settings.get("address_as") or "").strip()
    if address and not valid_name(address):
        raise ValueError("What to call you can use letters, numbers, spaces, ' and -, up to 24 characters.")
    style = settings.get("style", DEFAULT_STYLE)
    if style not in STYLES:
        raise ValueError("Unknown style.")
    clean = {"name": name, "address_as": address, "style": style}
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(clean, indent=4), encoding="utf-8")
    replace_file(temporary, path)
    return clean


def prompt_block(settings: dict | None = None, will_be_spoken: bool = False) -> str:
    """Text appended to the assistant's instructions."""
    settings = settings or load_settings()
    lines = ["", "", "STYLE (these never override the memory and honesty rules above):"]
    if settings["name"] != DEFAULT_NAME:
        lines.append("- Your name is %s. If asked who you are, say so." % settings["name"])
    lines.append("- " + STYLES[settings["style"]][1])
    if settings["address_as"]:
        lines.append("- Address the user as \"%s\" occasionally, not in every reply." % settings["address_as"])
    if will_be_spoken:
        lines.append("- Your reply will be read aloud: use short plain sentences, no lists, no markdown, "
                     "no code unless asked, and keep it under about 60 words unless detail was requested.")
    return "\n".join(lines) + "\n"
