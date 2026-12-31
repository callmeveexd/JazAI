"""Agreement to the terms of use (setup/TERMS.txt) inside the app.

Setup asks before it installs or updates. These are the same question for the two ways the app is updated without
setup: "Update now", and the first start after JazAI 0.1.13's updater, which could not ask. The agreement is saved
in the same file and form that setup uses (setup/jazai_setup.py), so nobody is asked twice.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from app.core import platform_support as plat
from app.core import safe_files


def record_file() -> Path:
    return plat.local_base() / "JazAI" / "config" / "terms-accepted.json"


def version_of(text: str) -> int:
    found = re.search(r"^Terms version:\s*(\d+)", text, re.M)
    return int(found.group(1)) if found else 0


def accepted(text: str) -> bool:
    try:
        data = json.loads(record_file().read_text(encoding="utf-8-sig"))
        return int(data.get("terms_version", 0)) >= version_of(text) > 0
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def to_agree(app_folder) -> str | None:
    """The terms of the JazAI in `app_folder` if they still need a yes, else None (also when it has none).
    Raises OSError or ValueError when they are there and cannot be read."""
    try:
        text = (Path(app_folder) / "setup" / "TERMS.txt").read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    return None if accepted(text) else text


def record(text: str, how: str) -> None:
    try:
        safe_files.save_text(record_file(), json.dumps({"terms_version": version_of(text),
                                                        "accepted": datetime.now().isoformat(timespec="seconds"),
                                                        "accepted_with": how}, indent=2) + "\n")
    except OSError as error:                # the yes counts now; JazAI asks again next time
        print("Could not save your agreement to the terms:", error)
