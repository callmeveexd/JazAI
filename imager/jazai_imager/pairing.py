"""Pairs a Raz with JazAI on this PC while its card is made, so there is no code to type later."""
from __future__ import annotations

import secrets

from jazai_imager import places

places.prepare()
from app.core import companion  # noqa: E402


def add(name, token, load=companion.load_settings, save=companion.save_settings) -> bool:
    """Returns True when JazAI's link was off or not open to the network, so a running JazAI must be restarted once."""
    settings = load()
    if settings.get("unreadable"):
        raise OSError("JazAI's companion settings are in use right now. Try again in a moment.")
    was_ready = settings["enabled"] and settings["network"]
    settings["devices"][secrets.token_hex(4)] = {"name": str(name)[:40], "hash": companion.hash_token(token)}
    settings.update(enabled=True, network=True)
    save(settings)
    return not was_ready
