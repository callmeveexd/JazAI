"""Saves small settings files so that a crash or a busy file never loses what was there before.

On Windows another program (antivirus, backup, search) can hold a file open for a moment, and replacing
it then fails with "Access is denied". Trying again for up to half a second is enough in practice.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

TRIES = 6
PAUSE = 0.1


def _patiently(work):
    for attempt in range(TRIES):
        try:
            return work()
        except PermissionError:
            if attempt == TRIES - 1:
                raise
            time.sleep(PAUSE)


def read_text(path) -> str:
    return _patiently(lambda: Path(path).read_text(encoding="utf-8-sig"))


def replace(source, target) -> None:
    _patiently(lambda: os.replace(source, target))


def save_text(path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    _patiently(lambda: temporary.write_text(text, encoding="utf-8"))
    replace(temporary, path)


def keep_damaged(path) -> None:
    """Put an unreadable settings file aside (name.damaged) so that a new one can be started without losing it."""
    path = Path(path)
    try:
        os.replace(path, path.with_name(path.name + ".damaged"))
    except OSError:
        pass
