"""What a Raz is for, and how it connects. The JazAI Imager and Raz itself both use these lists.

Each device has its own choices: a purpose is only a ready-made set of them. Standard library only."""
from __future__ import annotations

# key: (name, what it does, works today)
USES = {
    "jobs": ("Work for the PC", "Takes sub tasks from JazAI on your PC and sends the results back.", True),
    "home": ("Home base", "Answers by itself while the PC is off, and companion boards can connect to it.", True),
    "memory": ("Share memory", "What you tell it while the PC is off is kept on its card, then handed to the PC's memory.", True),
    "face": ("Face and voice", "Its own screen, microphone and speaker.", False),
}
LINKS = {
    "wifi": ("Wi-Fi", "Joins your home Wi-Fi and finds the PC by itself.", True),
    "ethernet": ("Ethernet cable", "To your router, or straight into the PC.", True),
    "usb": ("USB-C cable to the PC", "Power and network over one cable. Some PC ports are too weak for a Pi 4 or 5.", True),
    "bluetooth": ("Bluetooth", "Setup and short messages without Wi-Fi.", False),
}
PURPOSES = {
    "everything": ("Everything", ("jobs", "home", "memory")),
    "helper": ("Helper for the PC", ("jobs",)),
    "home": ("Home base", ("home", "memory")),
    "companion": ("Face and voice companion", ("face", "memory")),
}
DEFAULT_USES = ["home"]                         # what Raz did before it had purposes


def working(table, keys) -> list:
    """The known choices that work today, in the table's order."""
    keys = keys if isinstance(keys, (list, tuple)) else ()
    return [key for key, (_name, _what, ready) in table.items() if ready and key in keys]


def available(purpose) -> bool:
    """A ready-made purpose can be chosen when everything in it works today."""
    return all(USES[key][2] for key in PURPOSES[purpose][1])


def needs_model(uses) -> bool:
    return "jobs" in uses or "home" in uses


def purpose_of(uses) -> str:
    for key, (_name, wanted) in PURPOSES.items():
        if set(wanted) == set(uses):
            return key
    return "custom"
