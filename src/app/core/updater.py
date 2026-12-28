"""JazAI self-update from tagged GitHub releases.

  * Looks for a newer release at most once a day (or when you press Check). The request
    is a plain "latest release" lookup and sends nothing about you.
  * Only downloads release files from this project's own GitHub releases, and refuses
    anything whose SHA-256 does not match the checksum published with the release.
  * Never changes anything while JazAI is running: the new version is staged, then a
    small helper swaps the folders after JazAI closes and starts it again.
  * The old version is kept as app.previous so you can roll back.
Only the installed copy updates itself; a git/dev folder never does.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.core import apply_update

REPO = "callmeveexd/JazAI"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO
ASSET_PREFIX = "https://github.com/%s/releases/download/" % REPO
CHECK_EVERY = 24 * 3600


class UpdateError(Exception):
    pass


@dataclass
class Release:
    version: str
    zip_url: str
    sha_url: str
    notes: str = ""


def app_root() -> Path:
    # <install>/app/src/app/core/updater.py -> <install>/app
    return Path(__file__).resolve().parents[3]


def install_root(root: Path | None = None) -> Path:
    return (root or app_root()).parent


def installed_layout(root: Path | None = None) -> bool:
    root = root or app_root()
    return root.name == "app" and (root.parent / "venv" / "Scripts" / "pythonw.exe").is_file()


def parse_version(text):
    match = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", (text or "").strip())
    return tuple(int(part) for part in match.groups()) if match else None


def current_version(root: Path | None = None) -> str:
    try:
        text = ((root or app_root()) / "VERSION").read_text(encoding="utf-8-sig").strip()
        return text if parse_version(text) else "0.0.0"
    except OSError:
        return "0.0.0"


def local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "JazAI"


def state_file() -> Path:
    return local_dir() / "config" / "update-check.json"


def _load_state() -> dict:
    try:
        data = json.loads(state_file().read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    try:
        path = state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def _get_json(url, opener=None):
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "JazAI-updater"})
    with (opener or urllib.request.urlopen)(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def release_from_json(data: dict, current: str):
    """Return a Release if `data` describes a newer, well-formed release, else None."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    version = parse_version(data.get("tag_name"))
    if version is None or version <= (parse_version(current) or (0, 0, 0)):
        return None
    text = ".".join(str(part) for part in version)
    want_zip, want_sha = "JazAI-%s.zip" % text, "JazAI-%s.zip.sha256" % text
    urls = {}
    for asset in data.get("assets") or []:
        if isinstance(asset, dict) and asset.get("name") in (want_zip, want_sha):
            url = asset.get("browser_download_url") or ""
            if url.startswith(ASSET_PREFIX):
                urls[asset["name"]] = url
    if want_zip not in urls or want_sha not in urls:
        return None
    notes = data.get("body") if isinstance(data.get("body"), str) else ""
    return Release(text, urls[want_zip], urls[want_sha], notes[:3000])


def check_latest(current: str | None = None, force: bool = False, get_json=_get_json, now=time.time):
    """Returns (Release or None, message). Honors the once-a-day limit unless forced."""
    current = current or current_version()
    state = _load_state()
    last = state.get("last_check")
    last = last if isinstance(last, (int, float)) else 0
    if not force and 0 <= now() - last < CHECK_EVERY:       # a time in the future means the clock was wrong then
        cached = release_from_json(state.get("latest") or {}, current)
        return cached, ""
    try:
        data = get_json(API_LATEST)
    except Exception as error:
        return None, "Could not check for updates (%s)." % type(error).__name__
    slim = {k: data.get(k) for k in ("tag_name", "body", "draft", "prerelease", "assets")} if isinstance(data, dict) else {}
    _save_state({"last_check": now(), "latest": slim})
    release = release_from_json(slim, current)
    if release:
        return release, "JazAI %s is available." % release.version
    return None, "JazAI %s is up to date." % current


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _download(url: str, target: Path, opener=None, limit: int = 600 * 1024 * 1024):
    if not url.startswith(ASSET_PREFIX):
        raise UpdateError("Refusing to download from outside the JazAI releases page.")
    request = urllib.request.Request(url, headers={"User-Agent": "JazAI-updater"})
    size = 0
    with (opener or urllib.request.urlopen)(request, timeout=60) as response, open(target, "wb") as out:
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            size += len(block)
            if size > limit:
                raise UpdateError("The download was larger than expected.")
            out.write(block)


def safe_extract(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            target = (destination / name).resolve()
            if destination != target and destination not in target.parents:
                raise UpdateError("The update contains an unsafe path.")
        zf.extractall(destination)


def stage_update(release: Release, root: Path | None = None, opener=None, progress=lambda text: None) -> Path:
    """Download, verify and unpack the release into <install>/app.new. Changes nothing else."""
    root = root or app_root()
    if not installed_layout(root):
        raise UpdateError("Updates only apply to the installed copy of JazAI.")
    install = install_root(root)
    work = Path(tempfile.mkdtemp(prefix="jazai-update-"))
    try:
        progress("Downloading JazAI %s..." % release.version)
        archive, sha_file = work / "update.zip", work / "update.sha256"
        _download(release.sha_url, sha_file, opener, limit=4096)
        match = re.match(r"\s*([0-9a-fA-F]{64})\b", sha_file.read_text(encoding="utf-8", errors="replace"))
        if not match:
            raise UpdateError("The published checksum could not be read.")
        _download(release.zip_url, archive, opener)
        progress("Checking the download...")
        if sha256_file(archive).lower() != match.group(1).lower():
            raise UpdateError("The download did not match its published checksum, so it was discarded.")
        extract = work / "x"
        extract.mkdir()
        safe_extract(archive, extract)
        folders = [item for item in extract.iterdir() if item.is_dir()]
        if len(folders) != 1:
            raise UpdateError("The update has an unexpected layout.")
        source = folders[0]
        for needed in ("src/app/ui/chat_app.py", "requirements.txt", "VERSION"):
            if not (source / needed).is_file():
                raise UpdateError("The update is missing %s." % needed)
        if current_version(source) != release.version:
            raise UpdateError("The update's version does not match the release.")
        progress("Preparing...")
        staging = install / "app.new"
        shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(source, staging)
        return staging
    finally:
        shutil.rmtree(work, ignore_errors=True)


def refresh_setup_tools(root: Path | None = None) -> None:
    """An update made by JazAI 0.1.11 or older leaves the old JazAI Setup in the Start menu, which can put an older version back."""
    root = root or app_root()
    if installed_layout(root):
        apply_update.refresh_setup_tools(install_root(root))


def take_failed_update(root: Path | None = None) -> str:
    """What to tell the user when the last update or going back did not work; "" otherwise. Told once."""
    if not installed_layout(root):
        return ""
    note = local_dir() / "logs" / "update-failed.txt"
    try:
        mode, result = note.read_text(encoding="utf-8", errors="replace").split("\n")[:2]
        note.unlink()
    except (OSError, ValueError):
        return ""
    text = "%s did not work, so this is JazAI %s." % (
        "Going back to the previous version" if mode == "rollback" else "The update", current_version(root))
    if "could not move the current version" in result:
        text += (" Another program is using JazAI's program folder. Quit Ollama (its icon near the clock, or ollama.exe "
                 "in Task Manager) and close any window that shows that folder, or restart the computer, then try again.")
    elif "packages did not install" in result:
        text += " Its Python packages could not be installed. Check the internet connection and try again."
    return text + "\nDetails: " + result


def previous_available(root: Path | None = None) -> bool:
    root = root or app_root()
    return installed_layout(root) and (install_root(root) / "app.previous" / "src" / "app" / "ui" / "chat_app.py").is_file()


def launch_swap(mode: str = "apply", root: Path | None = None) -> None:
    """Start the helper that swaps folders once this program has exited. Call just before closing."""
    root = root or app_root()
    install = install_root(root)
    python = install / "venv" / "Scripts" / "pythonw.exe"
    source = Path(__file__).with_name("apply_update.py")
    copy = Path(tempfile.mkdtemp(prefix="jazai-swap-")) / "apply_update.py"
    shutil.copy2(source, copy)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([str(python), str(copy), "--root", str(install), "--pid", str(os.getpid()), "--mode", mode],
                     creationflags=flags, close_fds=True, cwd=str(install))
