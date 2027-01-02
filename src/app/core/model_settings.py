"""Saved model choice and safe model switching for JazAI.

The chosen model is stored in %LOCALAPPDATA%\\JazAI\\config\\model.json.
Switching never changes the saved model until the new one has been downloaded
(if needed) and has answered a test message, so a failure leaves JazAI on the
model it already uses.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests
from app.core import platform_support as plat

DEFAULT_MODEL = "qwen3.5:2b"
OLLAMA_BASE = "http://127.0.0.1:11434"
_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def config_file() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI" / "config" / "model.json"


def replace_file(temporary: Path, path: Path) -> None:
    """Put a new settings file in place. Windows refuses for a moment while an antivirus reads the old one."""
    for attempt in range(10):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.1)


def valid_tag(tag) -> bool:
    return isinstance(tag, str) and bool(_TAG.fullmatch(tag))


def load_settings() -> dict:
    """Return {"model": str, "previous": str or None}. Falls back to the default on any problem."""
    try:
        data = json.loads(config_file().read_text(encoding="utf-8-sig"))
        model = data.get("model")
        previous = data.get("previous")
        if valid_tag(model):
            return {"model": model, "previous": previous if valid_tag(previous) else None}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {"model": DEFAULT_MODEL, "previous": None}


def load_model() -> str:
    return load_settings()["model"]


def save_model(tag: str, previous: str | None = None) -> None:
    if not valid_tag(tag):
        raise ValueError("That is not a valid model name.")
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"model": tag, "previous": previous if valid_tag(previous) else None}, indent=4),
        encoding="utf-8",
    )
    replace_file(temporary, path)


def reasoning_file() -> Path:
    # Not in model.json, which is written anew on every model switch.
    return config_file().with_name("reasoning.json")


def load_reasoning() -> bool:
    """Whether the model reasons before questions that need it. Off unless switched on: on a computer without a
    graphics card it did not finish within the time limit, so it only added minutes."""
    try:
        return json.loads(reasoning_file().read_text(encoding="utf-8-sig"))["enabled"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def save_reasoning(enabled: bool) -> None:
    path = reasoning_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"enabled": bool(enabled)}), encoding="utf-8")
    replace_file(temporary, path)


# ------------------------------------------------------------------ Ollama

def installed_tags(base: str = OLLAMA_BASE, timeout: float = 5) -> set:
    try:
        response = requests.get(base + "/api/tags", timeout=timeout)
        response.raise_for_status()
        return {item["name"] for item in response.json().get("models", [])}
    except requests.RequestException as error:
        raise ConnectionError(f"Could not reach Ollama at {base}. Is it running? ({error})") from error


def pull_model(tag: str, progress=None, base: str = OLLAMA_BASE) -> bool:
    """Download a model through Ollama, reporting progress as text."""
    with requests.post(base + "/api/pull", json={"model": tag, "stream": True},
                       stream=True, timeout=(10, 600)) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            data = json.loads(line)
            if "error" in data:
                raise RuntimeError(str(data["error"]))
            status = str(data.get("status", ""))
            total, done = data.get("total"), data.get("completed")
            if progress:
                if total and done is not None:
                    progress(f"Downloading {tag}: {done / total * 100:.0f}%")
                else:
                    progress(f"{tag}: {status}")
            if status == "success":
                return True
    raise RuntimeError("The download ended before Ollama reported success.")


def verify_model(tag: str, base: str = OLLAMA_BASE) -> bool:
    """Ask the model one tiny question to prove it loads and answers."""
    response = requests.post(
        base + "/api/chat",
        json={"model": tag, "messages": [{"role": "user", "content": "Reply with the single word OK."}],
              "stream": False, "options": {"num_predict": 64}},
        timeout=600,
    )
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise RuntimeError(str(data["error"]))
    if "message" not in data:
        raise RuntimeError("The model returned an unexpected reply.")
    return True


def switch_model(tag: str, progress=None, base: str = OLLAMA_BASE) -> dict:
    """Download (if needed), test and then save a new model. Nothing is saved unless every step works."""
    def say(text):
        if progress:
            progress(text)

    if not valid_tag(tag):
        raise ValueError("That is not a valid model name.")
    previous = load_model()
    if tag == previous:
        return {"model": tag, "previous": previous, "changed": False}

    say(f"Checking whether {tag} is installed...")
    if tag not in installed_tags(base):
        pull_model(tag, progress, base)
    say(f"Testing {tag} (the first start can take a while)...")
    verify_model(tag, base)
    save_model(tag, previous)
    say(f"Now using {tag}.")
    return {"model": tag, "previous": previous, "changed": True}


def fit_report(current: str | None = None):
    """Return (report text, recommended tag or None) for this computer."""
    from app.core.model_advisor import advise, detect_hardware, format_report, installed_models, load_catalog

    catalog, notes = load_catalog()
    advice = advise(detect_hardware(), catalog, current or load_model(), notes)
    recommended = advice.recommended.entry.tag if advice.recommended else None
    return format_report(advice, installed_models()), recommended
