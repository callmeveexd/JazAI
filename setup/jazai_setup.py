"""JazAI Setup (Install Manager).

Install all, Repair, Update, Diagnostics, Backup, Restore and Uninstall for JazAI.

Rules this program follows:
  * It never replaces an Ollama, Hindsight or memory database that already exists.
  * Every download is checked against a pinned SHA-256 and refused if it differs.
  * It asks before downloading or removing anything (use --yes to answer yes).
  * Uninstall keeps your data unless you explicitly ask to delete it.

Usage:  py jazai_setup.py [menu|install|repair|update|diagnostics|backup|restore|uninstall]
Options: --yes  --dry-run  --offline-dir DIR  --remove-data  --file BACKUP.zip  --accept-terms
"""
import argparse
import base64
import errno
import hashlib
import http.client
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
HINDSIGHT_URL = "http://127.0.0.1:8888/openapi.json"


class SetupError(Exception):
    pass


def explain(error):
    """One line for a failure. A full disk gets said as that, not as a list of every file that could not be copied."""
    text = str(error)
    if getattr(error, "errno", None) == errno.ENOSPC or getattr(error, "winerror", None) == 112 or any(
            sign in text for sign in ("[Errno 28]", "[WinError 112]", "No space left on device")):
        return "The disk is full. Free some space and run setup again. Your settings and memory were not touched."
    return text


# ---------------------------------------------------------------- paths and logging
class Paths:
    def __init__(self):
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        self.local = Path(local)
        self.root = self.local / "Programs" / "JazAI"
        self.app = self.root / "app"
        self.previous = self.root / "app.previous"
        self.venv = self.root / "venv"
        self.data = self.local / "JazAI"
        self.logs = self.data / "logs"
        self.backups = Path.home() / "Documents" / "JazAI-Backups"

    @property
    def venv_python(self):
        return self.venv / "Scripts" / "python.exe"

    @property
    def venv_pythonw(self):
        return self.venv / "Scripts" / "pythonw.exe"


class Context:
    def __init__(self, yes=False, dry_run=False, offline_dir=None, remove_data=False, no_voice=False, model=None, accept_terms=False, with_zim=False):
        self.paths = Paths()
        self.yes = yes
        self.dry_run = dry_run
        self.offline_dir = Path(offline_dir) if offline_dir else None
        self.remove_data = remove_data
        self.no_voice = no_voice
        self.accept_terms = accept_terms
        self.with_zim = with_zim
        self.voice_chosen = False      # ticked in the extras window: step_voice does not ask a second time
        if model is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", model):
            raise SetupError("That is not a valid model name: %s" % model)
        self.model = model
        self.lock = load_lock()
        self._log_file = None

    def log(self, text=""):
        try:
            print(text, flush=True)
        except UnicodeEncodeError:      # output sent to a file in the Windows code page, and a name it cannot write
            print(text.encode("ascii", "backslashreplace").decode("ascii"), flush=True)
        try:
            self.paths.logs.mkdir(parents=True, exist_ok=True)
            if self._log_file is None:
                self._log_file = self.paths.logs / ("setup-%s.log" % datetime.now().strftime("%Y%m%d-%H%M%S"))
            with open(self._log_file, "a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except OSError:
            pass

    def ask(self, question, default=True):
        if self.dry_run:    # a dry run changes nothing, so it walks through every step without stopping to ask
            self.log("[dry run] would ask: %s" % question)
            return True
        if self.yes:
            self.log("%s -> yes (--yes)" % question)
            return True
        try:
            answer = input("%s [%s] " % (question, "Y/n" if default else "y/N")).strip().lower()
        except EOFError:   # nobody is there to answer: never assume yes
            return False
        if not answer:
            return default
        return answer in ("y", "yes")

    def choose_extras(self, items):
        """items: [(key, label, help, ticked)]. Returns the ticked keys, or None to leave things as they are."""
        if self.dry_run or self.yes:
            return {key for key, _, _, ticked in items if ticked}
        if os.name == "nt" and self.paths.venv_pythonw.is_file():
            chosen = extras_window(self, items)
            if chosen is not False:
                return chosen
        return {key for key, label, _, ticked in items if self.ask("Add %s?" % label, default=ticked)}

    def ask_terms(self, text):
        """Show the terms of use; True only when the user types AGREE."""
        print(text, flush=True)
        try:
            answer = input("Type AGREE to accept these terms, or press Enter to cancel: ")
        except EOFError:
            return False
        return answer.strip().upper() == "AGREE"


def load_lock(path=None):
    path = Path(path) if path else HERE / "components.lock.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise SetupError("Could not read %s: %s" % (path, error))


# ---------------------------------------------------------------- helpers
def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(ctx, entry):
    """Return a verified local copy of a pinned download (offline folder first)."""
    expected = (entry.get("sha256") or "").lower()
    if not expected:
        raise SetupError(
            "No pinned SHA-256 for %s yet, so it will not be downloaded. "
            "Fill it in components.lock.json (see the README)." % entry["file"]
        )
    carried = HERE / entry["file"]                  # a file carried inside the setup program itself
    if carried.is_file():
        if sha256_file(carried).lower() != expected:
            raise SetupError("%s (carried inside this setup) does not match its pinned SHA-256. It was not used." % carried.name)
        return carried
    if ctx.offline_dir:
        matches = [m for m in ctx.offline_dir.rglob(entry["file"]) if m.is_file()]
        local = matches[0] if matches else None
        if local:
            ctx.log("Checking %s from the offline folder..." % local.name)
            if sha256_file(local).lower() != expected:
                raise SetupError("%s does not match its pinned SHA-256. It was not used." % local)
            return local
    target_dir = Path(tempfile.gettempdir()) / "JazAI-Setup"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / entry["file"]
    if target.is_file() and sha256_file(target).lower() == expected:
        return target
    if ctx.dry_run:
        ctx.log("[dry run] would download %s" % entry["url"])
        return target
    ctx.log("Downloading %s ..." % entry["url"])
    partial = target.with_suffix(target.suffix + ".part")
    last = 0.0
    try:
        with urllib.request.urlopen(entry["url"], timeout=60) as response, open(partial, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if total and time.time() - last > 5:
                    last = time.time()
                    ctx.log("  %d%% (%d of %d MB)" % (done * 100 // total, done >> 20, total >> 20))
        if done < total:
            raise http.client.IncompleteRead(b"", total - done)
    except (OSError, http.client.HTTPException) as error:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass
        if explain(error) != str(error):
            raise SetupError(explain(error))
        raise SetupError("Could not download %s (%s). Check the internet connection and try again." % (entry["file"], error))
    if sha256_file(partial).lower() != expected:
        partial.unlink(missing_ok=True)
        raise SetupError("The download of %s did not match its pinned SHA-256 and was deleted." % entry["file"])
    partial.replace(target)
    return target


def run(ctx, command, env=None, cwd=None, check=True):
    ctx.log("> " + " ".join(str(part) for part in command))
    if ctx.dry_run:
        return 0
    if getattr(ctx, "capture_output", False):
        code = run_into_log(ctx, command, env, cwd)
    else:
        code = subprocess.run(command, env=env, cwd=cwd).returncode
    if check and code != 0:
        raise SetupError("Command failed (exit %d): %s" % (code, command[0]))
    return code


def run_into_log(ctx, command, env=None, cwd=None):
    """The setup window has no console: what pip and Ollama say (and why they failed) goes into its log."""
    last = ""
    with subprocess.Popen(command, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        for line in process.stdout:
            line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line).rstrip()
            # "ollama pull" redraws its progress line many times a second; one line per percent is enough.
            key = re.sub(r"(\d+%).*", r"\1", line)
            if line and key != last:
                last = key
                ctx.log("  " + line)
    return process.returncode


def url_ok(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 300
    except Exception:
        return False


def find_ollama(ctx):
    found = shutil.which("ollama")
    if found:
        return found
    for base in (ctx.paths.local / "Programs" / "Ollama", Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Ollama",
                 ctx.paths.root / "ollama"):          # the last one is JazAI's own trimmed copy
        candidate = base / "ollama.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def ensure_ollama_running(ctx):
    if url_ok(OLLAMA_URL):
        return
    exe = find_ollama(ctx)
    if not exe:
        raise SetupError("Ollama is not installed.")
    ctx.log("Starting Ollama...")
    if ctx.dry_run:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # Ollama keeps running after setup, and Windows cannot rename or remove the folder a program runs in.
    subprocess.Popen([exe, "serve"], creationflags=flags, cwd=str(Path.home()))
    for _ in range(40):
        if url_ok(OLLAMA_URL):
            return
        time.sleep(1)
    raise SetupError("Ollama did not start within 40 seconds.")


def safe_extract(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            target = (destination / name).resolve()
            if destination != target and destination not in target.parents:
                raise SetupError("The archive contains an unsafe path: %s" % name)
        zf.extractall(destination)


def ps_quote(value):
    """Text for a single-quoted PowerShell string. PowerShell treats curly quotes as quotes too (C:\\Users\\O'Brien)."""
    return re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", str(value))


def rename_with_retry(source, target, seconds=20, sleep=time.sleep):
    """Virus scanners and programs that are just closing can hold a folder for a few seconds."""
    deadline = time.time() + seconds
    while True:
        try:
            source.rename(target)
            return
        except OSError:
            if time.time() >= deadline:
                raise
            sleep(1)


def stop_own_ollama(ctx):
    """Stop only the Ollama copy inside JazAI's own folder. JazAI starts it again when it needs it."""
    folder = ctx.paths.root / "ollama"
    if os.name != "nt" or ctx.dry_run or not (folder / "ollama.exe").is_file():
        return
    script = ("Get-Process ollama -ErrorAction SilentlyContinue | Where-Object { $_.Path -and "
              "$_.Path.StartsWith('%s\\', [StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force" % ps_quote(folder))
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def stop_leftover_voice_helper(ctx):
    """JazAI 0.1.11 and older left the voice helper running, inside the app folder, when JazAI crashed or was ended.
    Does nothing while JazAI itself is open."""
    if os.name != "nt" or ctx.dry_run:
        return
    script = ("$all = @(Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%%'\" | Where-Object { $_.CommandLine }); "
              "$has = { param($p, $file) $p.CommandLine.IndexOf($file, [StringComparison]::OrdinalIgnoreCase) -ge 0 }; "
              "if (-not ($all | Where-Object { & $has $_ '%s' })) { $all | Where-Object { & $has $_ '%s' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } }"
              % (ps_quote(ctx.paths.app / "src" / "app" / "ui" / "chat_app.py"), ps_quote(ctx.paths.app / "voice" / "jazai_voice_helper.py")))
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def open_pipes():
    return os.listdir(r"\\.\pipe") if os.name == "nt" else []


def require_closed(ctx):
    """JazAI 0.1.12 and later do not keep the app folder busy, so Windows would let it be replaced under an open window.
    That window has a pipe (instance_name in chat_app.py), which goes away when JazAI has ended."""
    name = "JazAI-" + hashlib.sha256(str(ctx.paths.data).lower().encode("utf-8")).hexdigest()[:16]
    try:
        is_open = name in open_pipes()
    except OSError:
        return
    if is_open:
        raise SetupError("JazAI is open, so nothing was changed. Close it, wait a minute (it finishes its work first) and try again.")


IN_USE = ("JazAI's program folder is in use, so nothing was changed (%s). Close JazAI, and quit Ollama if it is running "
          "(or restart the computer), then try again.")


# ---------------------------------------------------------------- install steps
def step_system(ctx):
    ctx.log("[1/8] Checking this computer")
    if os.name == "nt":
        import platform
        if platform.machine().lower() not in ("amd64", "x86_64"):
            raise SetupError("JazAI needs 64-bit Windows.")
    free_gb = shutil.disk_usage(ctx.paths.local.anchor or str(ctx.paths.local)).free / 1024 ** 3
    ctx.log("  Free disk space: %.1f GB" % free_gb)
    # A full install needs the packages, models and memory; Repair and Update of a finished install only need working room.
    needed = 3 if ctx.paths.venv_python.is_file() and (ctx.paths.app / "VERSION").is_file() else 15
    if free_gb < needed:
        raise SetupError("At least %d GB of free disk space is needed (found %.1f GB)." % (needed, free_gb))
    if sys.version_info < (3, 14):
        ctx.log("  Warning: setup is running on Python %d.%d; JazAI is tested on 3.14." % sys.version_info[:2])


def find_bundled_ollama(ctx):
    """JazAI's trimmed Ollama package, carried inside the setup program (or in an offline folder).
    Returns a verified path, or None when this setup has no pinned package."""
    entry = ctx.lock.get("ollama_cpu") or {}
    expected = (entry.get("sha256") or "").lower()
    if not expected or not entry.get("file"):
        return None
    places = [HERE / entry["file"]]
    if ctx.offline_dir:
        places += [m for m in ctx.offline_dir.rglob(entry["file"]) if m.is_file()]
    for place in places:
        if place.is_file():
            if sha256_file(place).lower() != expected:
                raise SetupError("%s does not match its pinned SHA-256. It was not used." % place)
            return place
    return None


def install_bundled_ollama(ctx, archive):
    target = ctx.paths.root / "ollama"
    ctx.log("  Installing JazAI's own Ollama (CPU only, about 90 MB) into %s" % target)
    if ctx.dry_run:
        return
    staging = ctx.paths.root / "ollama.new"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    safe_extract(archive, staging)
    if not (staging / "ollama.exe").is_file():
        shutil.rmtree(staging, ignore_errors=True)
        raise SetupError("The Ollama package does not contain ollama.exe.")
    shutil.rmtree(target, ignore_errors=True)
    staging.replace(target)


# ---------------------------------------------------------------- offline pack (wheels, model)
def ollama_models_dir():
    custom = os.environ.get("OLLAMA_MODELS")
    return Path(custom) if custom else Path.home() / ".ollama" / "models"


def verified_pack(ctx):
    """The offline pack folder, after every file in its MANIFEST.json matched its SHA-256; None if there is no pack."""
    if getattr(ctx, "_pack", False) is not False:
        return ctx._pack
    ctx._pack = None
    folder = ctx.offline_dir
    manifest = folder / "MANIFEST.json" if folder else None
    if not manifest or not manifest.is_file():
        return None
    try:
        files = json.loads(manifest.read_text(encoding="utf-8-sig"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        raise SetupError("The offline pack's MANIFEST.json cannot be read. The pack was not used.")
    root = folder.resolve()
    ctx.log("Checking the offline pack (%d files)..." % len(files))
    for name, digest in files.items():
        path = (folder / name).resolve()
        if root not in path.parents:
            raise SetupError("The offline pack lists an unsafe path: %s" % name)
        if not path.is_file() or sha256_file(path).lower() != str(digest).lower():
            raise SetupError("The offline pack is damaged or incomplete (%s). It was not used." % name)
    ctx._pack = folder
    return folder


def offline_pip_args(ctx, name):
    pack = verified_pack(ctx)
    if pack and (pack / name).is_dir():
        ctx.log("  Installing from the offline pack (%s)." % name)
        return ["--no-index", "--find-links", str(pack / name)]
    return []


def import_offline_model(ctx, tag):
    """Copy a model from the offline pack into Ollama's model folder. True when the model is there afterwards."""
    pack = verified_pack(ctx)
    if not pack or "/" in tag:
        return False
    name, _, variant = tag.partition(":")
    manifest_rel = Path("manifests") / "registry.ollama.ai" / "library" / name / (variant or "latest")
    source = pack / "models" / manifest_rel
    if not source.is_file():
        return False
    destination = ollama_models_dir()
    target = destination / manifest_rel
    if target.is_file():
        return True
    if ctx.dry_run:
        ctx.log("[dry run] would copy model %s from the offline pack" % tag)
        return False
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
        digests = [data["config"]["digest"]] + [layer["digest"] for layer in data["layers"]]
    except (OSError, ValueError, KeyError, TypeError):
        raise SetupError("The model manifest in the offline pack cannot be read.")
    blobs = destination / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    for digest in digests:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(digest)):
            raise SetupError("The model manifest contains an unexpected checksum.")
        blob = "sha256-" + digest.split(":")[1]
        out = blobs / blob
        if out.is_file():
            continue
        whole = pack / "models" / "blobs" / blob
        parts = sorted((pack / "models" / "blobs").glob(blob + ".part*"))
        if not whole.is_file() and not parts:
            raise SetupError("The offline pack is missing a model file (%s)." % blob)
        ctx.log("  Copying %s (%d MB)..." % (blob[:19], (whole.stat().st_size if whole.is_file() else sum(p.stat().st_size for p in parts)) >> 20))
        temporary = blobs / (blob + ".tmp")
        try:
            with open(temporary, "wb") as handle:
                for piece in ([whole] if whole.is_file() else parts):
                    with open(piece, "rb") as reader:
                        shutil.copyfileobj(reader, handle, 1024 * 1024)
        except BaseException:
            temporary.unlink(missing_ok=True)       # gigabytes: do not leave them on a full disk
            raise
        if sha256_file(temporary) != digest.split(":")[1]:
            temporary.unlink(missing_ok=True)
            raise SetupError("A model file from the offline pack did not match its checksum (%s). Nothing was installed." % blob)
        temporary.replace(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return True



def step_ollama(ctx):
    ctx.log("[2/8] Ollama")
    existing = find_ollama(ctx)
    if existing:
        ctx.log("  Found existing Ollama: %s (left as is)" % existing)
        return
    bundled = find_bundled_ollama(ctx)
    if bundled is None and (ctx.lock.get("ollama_cpu") or {}).get("sha256") and (ctx.lock["ollama_cpu"].get("url")):
        bundled = fetch(ctx, ctx.lock["ollama_cpu"])
    if bundled is not None:
        install_bundled_ollama(ctx, bundled)
        if not ctx.dry_run and not find_ollama(ctx):
            raise SetupError("Ollama was installed but was not found afterwards.")
        return
    entry = ctx.lock["ollama"]
    if not ctx.ask("Ollama %s is not installed. Download and install it (about %.1f GB)?" % (entry["version"], entry.get("size", 0) / 1024 ** 3)):
        raise SetupError("Ollama is required.")
    installer = fetch(ctx, entry)
    run(ctx, [str(installer), "/SILENT"])
    if not ctx.dry_run and not find_ollama(ctx):
        raise SetupError("Ollama installed but was not found afterwards.")


RELEASE_PREFIX = "https://github.com/%s/releases/download/"


def release_entry_from_json(data, repo):
    """Turn GitHub's 'latest release' JSON into a lock-style entry, or None if it is not usable."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    match = re.fullmatch(r"v?(\d{1,4}\.\d{1,4}\.\d{1,4})", str(data.get("tag_name") or ""))
    if not match:
        return None
    version = match.group(1)
    names = {"JazAI-%s.zip" % version: None, "JazAI-%s.zip.sha256" % version: None}
    for asset in data.get("assets") or []:
        if isinstance(asset, dict) and asset.get("name") in names:
            url = asset.get("browser_download_url") or ""
            if url.startswith(RELEASE_PREFIX % repo):
                names[asset["name"]] = url
    if not all(names.values()):
        return None
    return {"version": version, "file": "JazAI-%s.zip" % version,
            "url": names["JazAI-%s.zip" % version], "sha_url": names["JazAI-%s.zip.sha256" % version]}


def latest_release_entry(ctx):
    """Newest published release with its published checksum, or None if it cannot be found."""
    repo = ctx.lock["app"]["repo"]
    try:
        request = urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % repo,
                                         headers={"Accept": "application/vnd.github+json", "User-Agent": "JazAI-setup"})
        with urllib.request.urlopen(request, timeout=15) as response:
            entry = release_entry_from_json(json.loads(response.read().decode("utf-8")), repo)
        if not entry:
            return None
        with urllib.request.urlopen(urllib.request.Request(entry["sha_url"], headers={"User-Agent": "JazAI-setup"}), timeout=15) as response:
            found = re.match(r"\s*([0-9a-fA-F]{64})\b", response.read(4096).decode("utf-8", "replace"))
        if not found:
            return None
        entry["sha256"] = found.group(1).lower()
        return entry
    except Exception as error:
        ctx.log("  Could not look up the newest release (%s)." % error)
        return None


def parse_version(text):
    match = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", (text or "").strip())
    return tuple(int(part) for part in match.groups()) if match else None


def installed_version(folder):
    try:
        return parse_version((folder / "VERSION").read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        return None


def recover_interrupted_update(ctx):
    """If the computer stopped between the two folder moves of an update, put the version that was running back."""
    if ctx.paths.app.exists() or ctx.dry_run:
        return
    for folder in (ctx.paths.root / "app.swap", ctx.paths.previous):
        if (folder / "src" / "app" / "ui" / "chat_app.py").is_file():
            rename_with_retry(folder, ctx.paths.app)
            swap_marker(ctx).unlink(missing_ok=True)
            ctx.log("  An update was interrupted; the version from before it was put back.")
            return


# While an update is under way the version that worked waits in app.swap, and this marker says so. It is only given
# up (to app.previous) once the new version's packages are in, so a failed or interrupted update can be taken back.
def swap_marker(ctx):
    return ctx.paths.root / "app.swap.pending"


def swap_pending(ctx):
    return (swap_marker(ctx).is_file() and ctx.paths.app.is_dir()
            and (ctx.paths.root / "app.swap" / "src" / "app" / "ui" / "chat_app.py").is_file())


def discard(folder):
    """Remove a folder in one move, so a file in use never leaves half of it under its own name."""
    if not folder.exists():
        return
    trash = folder.with_name("app.trash-%d" % time.time_ns())
    try:
        rename_with_retry(folder, trash)
    except OSError:
        trash = folder
    shutil.rmtree(trash, ignore_errors=True)


def commit_app(ctx):
    if ctx.dry_run or not swap_pending(ctx):
        return
    spare = ctx.paths.root / "app.swap"
    if installed_version(spare) == installed_version(ctx.paths.app) is not None:
        swap_marker(ctx).unlink(missing_ok=True)
        discard(spare)                  # reinstalling: keep the older version you can go back to
        return
    discard(ctx.paths.previous)
    try:
        rename_with_retry(spare, ctx.paths.previous)
        ctx.log("  Previous version kept at %s" % ctx.paths.previous)
    except OSError as error:
        ctx.log("  The previous version could not be kept (%s)." % error)
    swap_marker(ctx).unlink(missing_ok=True)


def _requirements(folder):
    try:
        return (folder / "requirements.txt").read_bytes()
    except OSError:
        return b""


def roll_back_app(ctx):
    """Put back the version that was installed before an update that could not be finished."""
    if ctx.dry_run or not swap_pending(ctx):
        return
    spare = ctx.paths.root / "app.swap"
    changed = _requirements(spare) != _requirements(ctx.paths.app)
    failed = ctx.paths.root / ("app.trash-%d" % time.time_ns())
    try:
        require_closed(ctx)             # the new version may have been opened while its packages installed
        rename_with_retry(ctx.paths.app, failed)
        try:
            rename_with_retry(spare, ctx.paths.app)
        except OSError:
            rename_with_retry(failed, ctx.paths.app)
            raise
    except (OSError, SetupError) as error:
        ctx.log("  The old version could not be put back yet (%s). Close JazAI and run Update again." % error)
        return
    swap_marker(ctx).unlink(missing_ok=True)
    shutil.rmtree(failed, ignore_errors=True)
    ctx.log("  The update did not finish, so the version you had was put back.")
    if changed and ctx.paths.venv_python.is_file():
        try:                                # pip may have replaced some packages before it failed
            build_venv(ctx)
        except (SetupError, OSError) as error:
            ctx.log("  Its Python packages could not all be put back (%s). Run Repair when you are online." % explain(error))


def step_app(ctx):
    ctx.log("[3/8] JazAI application files")
    entry = ctx.lock["app"]
    recover_interrupted_update(ctx)
    if not ctx.dry_run:
        for leftover in ctx.paths.root.glob("app.trash-*"):
            shutil.rmtree(leftover, ignore_errors=True)
    present = (ctx.paths.app / "src" / "app" / "ui" / "chat_app.py").is_file()
    installed, offered = installed_version(ctx.paths.app), parse_version(entry.get("version"))
    older = bool(present and installed and offered and installed < offered and not getattr(ctx, "repairing", False))
    if older and not getattr(ctx, "refresh_app", False):
        ctx.log("  JazAI %d.%d.%d is installed; this setup brings %s." % (installed + (entry["version"],)))
    elif present and not getattr(ctx, "refresh_app", False):
        ctx.log("  Already installed at %s" % ctx.paths.app)
        return
    if getattr(ctx, "refresh_app", False):
        newest = latest_release_entry(ctx)
        if newest and (parse_version(newest["version"]) or (0, 0, 0)) >= (offered or (0, 0, 0)):
            entry = newest
            if present and installed and installed > parse_version(entry["version"]):
                ctx.log("  JazAI %d.%d.%d is newer than the newest release (%s), so it was kept." % (installed + (entry["version"],)))
                return
        else:
            if present and installed and offered and installed >= offered:
                # Never put an older version over a newer one just because GitHub could not be asked.
                ctx.log("  Keeping the installed version. Try Update again later.")
                return
            ctx.log("  Using the version this setup was built for (%s)." % entry["version"])
    if present and not ctx.dry_run:
        require_closed(ctx)
    carried = (HERE / entry["file"]).is_file()
    if carried:
        ctx.log("  Using the copy carried inside this setup (%s)." % entry["file"])
    elif not ctx.ask("Download JazAI %s from GitHub?" % entry["version"]):
        raise SetupError("The application files are required.")
    if ctx.dry_run:
        ctx.log("[dry run] would %s and check its SHA-256" % (("unpack " + entry["file"]) if carried else ("download " + entry["url"])))
        return
    archive = fetch(ctx, entry)
    work = Path(tempfile.mkdtemp(prefix="jazai-app-"))
    try:
        install_app_from_zip(ctx, archive, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def install_app_from_zip(ctx, archive, work):
    extract = work / "x"
    extract.mkdir(parents=True, exist_ok=True)
    safe_extract(archive, extract)
    folders = [item for item in extract.iterdir() if item.is_dir()]
    if len(folders) != 1:
        raise SetupError("Unexpected archive layout.")
    source = folders[0]
    for needed in ("src/app/ui/chat_app.py", "requirements.txt"):
        if not (source / needed).is_file():
            raise SetupError("The download is missing %s, so nothing was changed." % needed)
    root = ctx.paths.root
    root.mkdir(parents=True, exist_ok=True)
    staging = root / "app.new"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        shutil.copytree(source, staging)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if ctx.paths.app.exists():
        require_closed(ctx)                 # it may have been opened again during the download
        # After an update that was cut off, app.swap holds the version that worked: that one stays, the unfinished one goes.
        pending = swap_pending(ctx)
        aside = root / ("app.trash-%d" % time.time_ns() if pending else "app.swap")
        if not pending:
            swap_marker(ctx).unlink(missing_ok=True)
            shutil.rmtree(aside, ignore_errors=True)
        try:
            ctx.paths.app.rename(aside)
        except OSError:
            stop_own_ollama(ctx)            # it may have been started from inside the app folder
            stop_leftover_voice_helper(ctx)
            try:
                rename_with_retry(ctx.paths.app, aside)
            except OSError as error:
                raise SetupError(IN_USE % error)
        try:
            if not pending:
                swap_marker(ctx).write_text("update under way\n", encoding="utf-8")
            rename_with_retry(staging, ctx.paths.app)
        except OSError as error:
            rename_with_retry(aside, ctx.paths.app)
            if not pending:
                swap_marker(ctx).unlink(missing_ok=True)
            raise SetupError("The new version could not be put in place, so the old one was put back (%s). Try again." % explain(error))
        if pending:
            shutil.rmtree(aside, ignore_errors=True)
        if not getattr(ctx, "hold_app", False):
            commit_app(ctx)
    else:
        swap_marker(ctx).unlink(missing_ok=True)
        rename_with_retry(staging, ctx.paths.app)
    ctx.log("  Installed to %s" % ctx.paths.app)


def step_venv(ctx):
    ctx.log("[4/8] Python packages")
    kept = ctx.paths.root / "venv.old"
    if getattr(ctx, "rebuild_venv", False) and ctx.paths.venv.exists() and not ctx.dry_run:
        shutil.rmtree(kept, ignore_errors=True)
        try:
            rename_with_retry(ctx.paths.venv, kept)     # all or nothing: deleting it in use would leave half of it
        except OSError as error:
            raise SetupError("JazAI's Python environment is in use, so it was not rebuilt (%s). Close JazAI and try again." % error)
        try:
            build_venv(ctx)
        except BaseException:
            shutil.rmtree(ctx.paths.venv, ignore_errors=True)
            if not ctx.paths.venv.exists():
                rename_with_retry(kept, ctx.paths.venv)
                ctx.log("  The rebuild did not finish; the old environment was put back.")
            raise
        shutil.rmtree(kept, ignore_errors=True)
        return
    build_venv(ctx)


def build_venv(ctx):
    # An environment that was interrupted while it was made has a python.exe but no pip. Never remade from inside itself.
    broken = not voice_environment_ready(ctx.paths.venv) and Path(sys.prefix).resolve() != ctx.paths.venv.resolve()
    if broken:
        run(ctx, [sys.executable, "-m", "venv", str(ctx.paths.venv)])
    requirements = ctx.paths.app / "requirements.txt"
    run(ctx, [str(ctx.paths.venv_python), "-m", "pip", "install", "--disable-pip-version-check",
              *offline_pip_args(ctx, "wheels"), "-r", str(requirements)])


def _venv_env(ctx):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ctx.paths.app / "src")
    return env


def recommended_model(ctx):
    """Ask the app's own model advisor. Returns (tag, download_gb) or the default."""
    default = ctx.lock["model"]["default"]
    if ctx.dry_run or not ctx.paths.venv_python.is_file():
        return default, None
    code = (
        "import json;"
        "from app.core.model_settings import fit_report;"
        "from app.core.model_advisor import load_catalog;"
        "r,t=fit_report();c=load_catalog()[0];"
        "g=[e.download_gb for e in c if e.tag==t];"
        "print(json.dumps({'tag':t,'gb':g[0] if g else None}))"
    )
    try:
        out = subprocess.run([str(ctx.paths.venv_python), "-c", code], env=_venv_env(ctx),
                             capture_output=True, text=True, timeout=120)
        data = json.loads(out.stdout.strip().splitlines()[-1])
        if data.get("tag"):
            return data["tag"], data.get("gb")
    except Exception as error:
        ctx.log("  Could not run the model advisor (%s); using the default." % error)
    return default, None


def saved_model_tag():
    """The model already chosen in JazAI (config\\model.json), if there is a valid one."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    try:
        data = json.loads((Path(base) / "JazAI" / "config" / "model.json").read_text(encoding="utf-8-sig"))
        tag = data.get("model")
        if isinstance(tag, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", tag):
            return tag
    except (OSError, ValueError, AttributeError):
        pass
    return None


def step_model(ctx):
    ctx.log("[5/8] AI model")
    default = ctx.lock["model"]["default"]
    tag = ctx.model or saved_model_tag() or default
    if import_offline_model(ctx, tag):
        ctx.log("  Model %s is ready from the offline pack." % tag)
    if ctx.model:
        ctx.log("  Using %s (from --model)." % tag)
    elif tag != default:
        ctx.log("  Keeping the model you chose: %s." % tag)
    else:
        ctx.log("  Using %s, which runs well on most computers. A larger model can be picked later in Settings > Model." % tag)
    ensure_ollama_running(ctx)
    installed = set()
    if not ctx.dry_run:
        try:
            with urllib.request.urlopen(OLLAMA_URL, timeout=10) as response:
                installed = {m["name"] for m in json.loads(response.read())["models"]}
        except Exception:
            pass
    if tag not in installed:
        if not ctx.ask("Download model %s?" % tag):
            raise SetupError("A model is required.")
        run(ctx, [find_ollama(ctx) or "ollama", "pull", tag])
    if not ctx.dry_run:
        code = "from app.core.model_settings import save_model; save_model(%r)" % tag
        run(ctx, [str(ctx.paths.venv_python), "-c", code], env=_venv_env(ctx))


# ---------------------------------------------------------------- optional extras
EXTRAS = (
    ("voice", "Voice", "Talk to JazAI and hear it answer. About 1 GB, and a second Python (3.13) if needed."),
    ("zim", ".zim file import", "Lets the Knowledge Library import .zim files you already have (libzim, GPL licence). No .zim file is downloaded."),
)


def extras_file(ctx) -> Path:
    return ctx.paths.data / "config" / "setup-extras.json"


def saved_extras(ctx) -> dict:
    try:
        data = json.loads(extras_file(ctx).read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_extras(ctx, data):
    if ctx.dry_run:
        return
    try:
        extras_file(ctx).parent.mkdir(parents=True, exist_ok=True)
        extras_file(ctx).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError:
        ctx.log("  Your choice of extras could not be saved.")


def extras_window(ctx, items):
    """The checkbox window, run with JazAI's own Python (it has the window toolkit). False: it could not be shown."""
    with tempfile.TemporaryDirectory() as folder:
        asked, answered = Path(folder) / "items.json", Path(folder) / "chosen.json"
        asked.write_text(json.dumps(items), encoding="utf-8")
        try:
            code = subprocess.run([str(ctx.paths.venv_pythonw), str(HERE / "jazai_setup_gui.py"), "--choose-extras",
                                   str(asked), str(answered)]).returncode
            if code != 0:
                return False
            chosen = json.loads(answered.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
    return None if chosen is None else set(chosen)


def step_extras(ctx, ask_again=False):
    """Decide which extras to add. Asked once; Repair and Update reuse the answer; Extras asks again."""
    saved = saved_extras(ctx)
    chosen = saved.get("chosen")
    chosen = set(chosen) if isinstance(chosen, list) else None
    flags = ctx.with_zim or ctx.no_voice
    if ask_again or (chosen is None and not flags):
        start = chosen if chosen is not None else {"voice"}
        answer = ctx.choose_extras([(key, label, text, key in start) for key, label, text in EXTRAS])
        if answer is not None:
            chosen = set(answer)
            ctx.with_zim, ctx.no_voice = "zim" in chosen, "voice" not in chosen
            ctx.voice_chosen = "voice" in chosen
        else:
            ctx.log("  No extras chosen. You can add them later with JazAI Setup > Extras.")
            ctx.no_voice = True
            return
    elif chosen is not None:
        ctx.with_zim = ctx.with_zim or "zim" in chosen
        ctx.voice_chosen = "voice" in chosen and not ctx.no_voice
        ctx.no_voice = ctx.no_voice or "voice" not in chosen
    else:
        return          # command-line options only: they decide, and nothing is remembered
    saved["chosen"] = sorted(chosen)
    save_extras(ctx, saved)


def step_zim(ctx):
    if not ctx.with_zim:
        return
    ctx.log("[optional] .zim file import (libzim, GPL-3.0-or-later, runs as a separate program)")
    python = str(ctx.paths.venv_python)
    requirements = ctx.paths.app / "requirements-knowledge-library.txt"
    if not ctx.dry_run and not requirements.is_file():
        ctx.log("  This version of JazAI has no .zim requirements. Skipped.")
        return
    try:
        run(ctx, [python, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
                  *offline_pip_args(ctx, "wheels"), "-r", str(requirements)])
    except (SetupError, OSError) as error:
        ctx.log("  .zim import was not added: %s" % error)
        ctx.log("  JazAI works without it. Run JazAI Setup > Extras to try again.")


def desktop_folder():
    if os.name != "nt":
        return Path.home() / "Desktop"
    # Sent as Base64 so that a user name with an umlaut or accent survives the console's code page.
    script = "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([Environment]::GetFolderPath('Desktop')))"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=60)
        folder = base64.b64decode(out.stdout.strip()).decode("utf-8")
    except (OSError, ValueError, subprocess.SubprocessError):
        folder = ""
    return Path(folder) if folder else Path.home() / "Desktop"


def find_voice_python(ctx):
    """Python 3.13 or 3.12 for the voice environment (the speech library does not support 3.14 yet)."""
    for version in ("3.13", "3.12"):
        try:
            out = subprocess.run(["py", "-" + version, "-c", "import sys;print(sys.executable)"],
                                 capture_output=True, text=True, timeout=30)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    for version in ("313", "312"):
        candidate = ctx.paths.local / "Programs" / "Python" / ("Python" + version) / "python.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def voice_environment_ready(venv):
    """Also used for JazAI's own environment. An environment that was interrupted while it was made has a python.exe but no pip."""
    return (venv / "Scripts" / "python.exe").is_file() and (venv / "Lib" / "site-packages" / "pip").is_dir()


def hearing_model_ready():
    """The hearing model is the last thing voice setup downloads. It is kept in the speech library's own cache."""
    home = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
    cache = Path(os.environ.get("HF_HUB_CACHE") or str(Path(home) / "hub"))
    try:
        return any(cache.glob("models--Systran--faster-whisper-base.en/snapshots/*/model.bin"))
    except OSError:
        return False


def voice_ready(ctx):
    models = ctx.paths.data / "voice" / "models"
    return (voice_environment_ready(ctx.paths.data / "voice" / "venv") and hearing_model_ready()
            and (models / "kokoro-v1.0.onnx").is_file() and (models / "voices-v1.0.bin").is_file())


def step_voice(ctx):
    ctx.log("[6/8] Voice (optional: talk to JazAI and hear it answer, all on this computer)")
    if ctx.no_voice:
        ctx.log("  Skipped (--no-voice).")
        return
    if voice_ready(ctx):
        ctx.log("  Already set up.")
        return
    helper = ctx.paths.app / "voice" / "jazai_voice_helper.py"
    requirements = ctx.paths.app / "voice" / "requirements.txt"
    if not ctx.dry_run and not (helper.is_file() and requirements.is_file()):
        ctx.log("  This version of JazAI has no voice files. Skipped.")
        return
    if not ctx.voice_chosen and not ctx.ask("Add voice? It downloads speech packages and models (about 1 GB) and a second Python (3.13) if needed."):
        ctx.log("  Skipped. You can add voice later with Repair.")
        return
    try:
        python = find_voice_python(ctx)
        if not python and (ctx.lock.get("python313") or {}).get("sha256"):
            installer = fetch(ctx, ctx.lock["python313"])
            if ctx.ask("Install Python 3.13 for voice (a separate copy for your account only)?"):
                run(ctx, [str(installer), "/quiet", "InstallAllUsers=0", "PrependPath=0", "Include_test=0"])
                python = find_voice_python(ctx)
        if not python:
            if not shutil.which("winget"):
                raise SetupError("Python 3.13 is needed for voice and winget is not available to install it.")
            if not ctx.ask("Install Python 3.13 with winget (from the Microsoft Store catalog) for voice?"):
                raise SetupError("Python 3.13 was not installed.")
            run(ctx, ["winget", "install", "--id", "Python.Python.3.13", "-e", "--silent",
                      "--accept-package-agreements", "--accept-source-agreements"])
            python = find_voice_python(ctx)
            if not python and not ctx.dry_run:
                raise SetupError("Python 3.13 was installed but could not be found. Open a new window and run Repair.")
            python = python or "python"
        venv = ctx.paths.data / "voice" / "venv"
        venv_python = venv / "Scripts" / "python.exe"
        if not voice_environment_ready(venv):
            run(ctx, [python, "-m", "venv", str(venv)])
        run(ctx, [str(venv_python), "-m", "pip", "install", "--disable-pip-version-check",
                  *offline_pip_args(ctx, "voice-wheels"), "-r", str(requirements)])
        run(ctx, [str(venv_python), str(helper), "--setup"])
    except (SetupError, OSError) as error:   # OSError covers a dropped connection or timeout while downloading
        ctx.log("  Voice was not set up: %s" % error)
        ctx.log("  JazAI works without it. Run Repair later to try again.")


def make_shortcut_icon(ctx):
    """JazAI.ico made from your app-icon.png, or None. An .ico file may hold the PNG as it is, behind a short header."""
    try:
        png = (ctx.paths.app / "src" / "app" / "branding" / "app-icon.png").read_bytes()
        if png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
            return None
        width, height = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        if not (0 < width <= 256 and 0 < height <= 256):
            return None
        # One picture; 256 is written as 0. Kept outside "app", which an update swaps out.
        header = (b"\0\0\1\0\1\0" + bytes((width % 256, height % 256, 0, 0)) + b"\1\0\x20\0"
                  + len(png).to_bytes(4, "little") + (22).to_bytes(4, "little"))
        icon = ctx.paths.root / "JazAI.ico"
        icon.write_bytes(header + png)
        return icon
    except OSError:
        return None


def icon_part(icon):
    return "$s.IconLocation='%s,0';" % ps_quote(icon) if icon else ""


def step_shortcut(ctx):
    ctx.log("[7/8] Desktop shortcut")
    if os.name != "nt" or ctx.dry_run:
        ctx.log("  [skipped: not on Windows or dry run]")
        return
    link = desktop_folder() / "JazAI.lnk"
    icon = make_shortcut_icon(ctx)
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='\"%s\"';$s.WorkingDirectory='%s';"
        # Not started inside app: programs JazAI opens inherit the folder, and it must be free when an update swaps it.
        % tuple(map(ps_quote, (link, ctx.paths.venv_pythonw, ctx.paths.app / "src" / "app" / "ui" / "chat_app.py", ctx.paths.root)))
    ) + icon_part(icon) + "$s.Save()"
    if run(ctx, ["powershell", "-NoProfile", "-Command", script], check=False) == 0:
        ctx.log("  Created %s" % link)
    else:       # for example Windows' Controlled folder access protecting the Desktop
        ctx.log("  The Desktop shortcut could not be made. Start JazAI Setup from the Start menu and choose Repair to try again.")
    install_setup_tools(ctx)


def start_menu_link():
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "JazAI Setup.lnk"


def install_setup_tools(ctx):
    """Keep a copy of this Install Manager so Repair, Update and Backup work after install."""
    tools = ctx.paths.root / "setup"
    tools.mkdir(parents=True, exist_ok=True)
    origin = ctx.paths.app / "setup"
    origin = origin if (origin / "jazai_setup.py").is_file() else HERE
    for name in ("jazai_setup.py", "jazai_setup_gui.py", "components.lock.json", "TERMS.txt"):
        source = origin / name
        if source.is_file() and source.resolve() != (tools / name).resolve():
            shutil.copy2(source, tools / name)
    if os.name != "nt":
        return
    link = start_menu_link()
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='\"%s\"';$s.WorkingDirectory='%s';"
        % tuple(map(ps_quote, (link, ctx.paths.venv_pythonw, tools / "jazai_setup_gui.py", tools)))
    ) + icon_part(make_shortcut_icon(ctx)) + "$s.Save()"
    run(ctx, ["powershell", "-NoProfile", "-Command", script], check=False)
    ctx.log("  Added 'JazAI Setup' to the Start menu (Repair, Update, Backup, Restore, Diagnostics).")


def packages_import(ctx):
    code = "import PySide6.QtWidgets, requests, aiohttp, hindsight_client; import app.core.engine, app.core.model_settings"
    try:
        return subprocess.run([str(ctx.paths.venv_python), "-c", code], env=_venv_env(ctx), capture_output=True,
                              timeout=600).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def step_verify(ctx):
    ctx.log("[8/8] Checking everything")
    problems = []
    if ctx.dry_run:
        ctx.log("  [dry run]")
        return
    if not (ctx.paths.venv / "Scripts" / "hindsight-api.exe").is_file():
        problems.append("hindsight-api.exe is missing from the JazAI environment")
    if not packages_import(ctx):
        problems.append("JazAI's Python packages do not import")
    if not find_ollama(ctx):
        problems.append("Ollama was not found")
    ctx.log("  Voice: %s" % ("ready" if voice_ready(ctx) else "not set up (optional)"))
    if problems:
        raise SetupError("Setup finished with problems:\n  - " + "\n  - ".join(problems) + "\nTry 'repair'.")
    ctx.log("  All checks passed.")


TERMS_FILE = HERE / "TERMS.txt"


def terms_text() -> str:
    # The Start menu copy made by JazAI 0.1.13's updater or setup has no TERMS.txt; the installed app beside it does.
    for path in (TERMS_FILE, TERMS_FILE.parent.parent / "app" / "setup" / "TERMS.txt"):
        try:
            return path.read_text(encoding="utf-8-sig")
        except OSError:
            pass
    raise SetupError("TERMS.txt is missing from this setup, so it cannot continue.")


def terms_version(text: str) -> int:
    found = re.search(r"^Terms version:\s*(\d+)", text, re.M)
    return int(found.group(1)) if found else 0


def terms_record(ctx) -> Path:
    return ctx.paths.data / "config" / "terms-accepted.json"


def terms_accepted(ctx, text: str) -> bool:
    try:
        data = json.loads(terms_record(ctx).read_text(encoding="utf-8-sig"))
        return int(data.get("terms_version", 0)) >= terms_version(text) > 0
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def ensure_terms(ctx):
    """Install and update need a yes to the terms of use. --yes does not count; --accept-terms does."""
    if ctx.dry_run:
        ctx.log("[dry run] you would be asked to read and agree to the terms of use (setup/TERMS.txt)")
        return
    text = terms_text()
    if terms_accepted(ctx, text):
        return
    if ctx.accept_terms:
        ctx.log("Terms of use accepted with --accept-terms (setup/TERMS.txt).")
    elif not ctx.ask_terms(text):
        raise SetupError("You need to agree to the terms of use to install or update JazAI. Nothing was changed.")
    record = terms_record(ctx)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"terms_version": terms_version(text), "accepted": datetime.now().isoformat(timespec="seconds"),
                                  "accepted_with": "setup --accept-terms" if ctx.accept_terms else "setup"}, indent=2) + "\n",
                      encoding="utf-8")


def install(ctx):
    ensure_terms(ctx)
    step_system(ctx)
    step_ollama(ctx)
    ctx.hold_app = True             # the old version is kept at hand until the new one's packages work
    try:
        step_app(ctx)
        step_venv(ctx)
        if swap_pending(ctx) and not ctx.dry_run and not packages_import(ctx):
            raise SetupError("The new version of JazAI does not start with the packages installed here. Try Repair, then Update again.")
    except BaseException:
        roll_back_app(ctx)
        raise
    finally:
        ctx.hold_app = False
    commit_app(ctx)
    for step in (step_model, step_extras, step_zim, step_voice, step_shortcut, step_verify):
        step(ctx)
    if ctx.dry_run:
        ctx.log("\nDry run finished. Nothing was changed.")
    else:
        ctx.log("\nJazAI is installed. Use the JazAI icon on your Desktop.")


def repair(ctx):
    ctx.log("Repair: rebuilding the Python environment and re-checking everything. Your data is not touched.")
    if not ctx.dry_run:
        require_closed(ctx)             # its environment must not be rebuilt under it
    running_from_env = Path(sys.prefix).resolve() == ctx.paths.venv.resolve()
    if running_from_env:
        ctx.log("Setup is running from JazAI's own environment, so it will reinstall missing packages instead of rebuilding it.")
        ctx.log("For a full rebuild run JazAI-Setup.ps1 repair from PowerShell.")
    elif ctx.paths.venv.exists() and ctx.ask("Delete and rebuild JazAI's Python environment?"):
        ctx.rebuild_venv = True         # step_venv swaps it, and keeps the old one if the rebuild fails
    ctx.repairing = True
    try:
        install(ctx)
    finally:
        ctx.repairing = ctx.rebuild_venv = False


def update(ctx):
    ctx.log("Update: downloading the newest JazAI files. Your data and settings are kept.")
    if not ctx.dry_run:
        require_closed(ctx)
    ctx.refresh_app = True
    try:
        install(ctx)
    finally:
        ctx.refresh_app = False


def extras(ctx):
    """Add or change optional parts of an installed JazAI. Unticking does not uninstall anything."""
    if not ctx.dry_run and not ctx.paths.venv_python.is_file():
        raise SetupError("JazAI is not installed yet. Choose Install first.")
    if not ctx.dry_run:
        require_closed(ctx)
    for step in (lambda c: step_extras(c, ask_again=True), step_zim, step_voice):
        step(ctx)
    ctx.log("\nDone. Unticked extras that were already installed stay installed.")


# ---------------------------------------------------------------- diagnostics, backup, restore, uninstall
def diagnostics(ctx):
    p = ctx.paths
    lines = ["JazAI diagnostics  %s" % datetime.now().isoformat(timespec="seconds"),
             "Python running setup: %s" % sys.version.split()[0],
             "App installed: %s" % (p.app / "src" / "app" / "ui" / "chat_app.py").is_file(),
             "Environment: %s" % p.venv_python.is_file(),
             "hindsight-api.exe: %s" % (p.venv / "Scripts" / "hindsight-api.exe").is_file(),
             "Ollama installed: %s" % bool(find_ollama(ctx)),
             "Ollama running: %s" % url_ok(OLLAMA_URL),
             "Hindsight running: %s" % url_ok(HINDSIGHT_URL),
             "App version: %s" % ((p.app / "VERSION").read_text(encoding="utf-8-sig").strip() if (p.app / "VERSION").is_file() else "unknown"),
             "Voice ready: %s" % voice_ready(ctx),
             "Free disk: %.1f GB" % (shutil.disk_usage(p.local.anchor or str(p.local)).free / 1024 ** 3)]
    model_file = p.data / "config" / "model.json"
    lines.append("Model setting: %s" % (model_file.read_text(encoding="utf-8-sig").replace("\n", " ") if model_file.is_file() else "not set"))
    pinned = [name for name in ("app", "python", "python313", "ollama", "ollama_cpu", "node") if (ctx.lock.get(name) or {}).get("sha256")]
    lines.append("Pinned checksums: %s" % ", ".join(pinned))
    report = "\n".join(lines)
    ctx.log(report)
    try:
        p.logs.mkdir(parents=True, exist_ok=True)
        (p.logs / "diagnostics.txt").write_text(report, encoding="utf-8")
        ctx.log("\nSaved to %s" % (p.logs / "diagnostics.txt"))
    except OSError:
        pass


BACKUP_PARTS = ("config", "data/knowledge")


def backup(ctx, prefix="JazAI-backup"):
    p = ctx.paths
    p.backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = p.backups / ("%s-%s.zip" % (prefix, stamp))
    counter = 1
    while target.exists():
        counter += 1
        target = p.backups / ("%s-%s-%d.zip" % (prefix, stamp, counter))
    count = 0
    partial = target.with_name(target.name + ".part")     # a half-written backup must never be the one Restore picks
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as zf:
            for part in BACKUP_PARTS:
                base = p.data / part
                for file in (base.rglob("*") if base.is_dir() else []):
                    if file.is_file():
                        zf.write(file, file.relative_to(p.data).as_posix())
                        count += 1
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    ctx.log("Backed up %d files to %s" % (count, target))
    ctx.log("Note: the memory database is managed by Hindsight and is not part of this backup.")
    return target


def restore(ctx, file=None):
    p = ctx.paths
    if file is None:
        found = sorted(p.backups.glob("JazAI-backup-*.zip"), key=lambda f: (f.stat().st_mtime, f.name)) if p.backups.is_dir() else []
        if not found:
            raise SetupError("No backups found in %s" % p.backups)
        file = found[-1]
    file = Path(file)
    if not file.is_file():
        raise SetupError("Backup not found: %s" % file)
    if not ctx.dry_run:
        require_closed(ctx)             # it has the Knowledge Library and settings open
    with zipfile.ZipFile(file) as zf:
        wanted = [n for n in zf.namelist() if not n.endswith("/") and n.startswith(tuple(part + "/" for part in BACKUP_PARTS))]
    if not wanted:
        raise SetupError("%s is not a JazAI backup, so nothing was changed." % file.name)
    if not ctx.ask("Restore settings and Knowledge Library from %s? Current ones are saved to a safety backup first." % file.name):
        return
    if ctx.dry_run:
        ctx.log("[dry run] would restore %d files from %s" % (len(wanted), file))
        return
    require_closed(ctx)
    backup(ctx, prefix="JazAI-before-restore")
    p.data.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="restore-", dir=p.data))
    try:
        safe_extract(file, work)        # unpacked whole first: a damaged backup or full disk changes nothing
        base = p.data.resolve()
        for name in wanted:
            source, target = work / name, p.data / name
            if base not in target.resolve().parents or not source.is_file():
                raise SetupError("The archive contains an unsafe path: %s" % name)
        for name in wanted:
            target = p.data / name
            target.parent.mkdir(parents=True, exist_ok=True)
            # A journal left by a crashed JazAI belongs to the file being replaced and would damage the restored one.
            for suffix in ("-wal", "-shm", "-journal"):
                if target.suffix in (".sqlite3", ".sqlite", ".db") and name + suffix not in wanted:
                    target.with_name(target.name + suffix).unlink(missing_ok=True)
            (work / name).replace(target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    ctx.log("Restored from %s" % file)


def uninstall(ctx):
    p = ctx.paths
    expected = p.local / "Programs" / "JazAI"
    if p.root.resolve() != expected.resolve():
        raise SetupError("Refusing to remove an unexpected folder: %s" % p.root)
    ctx.log("Uninstall removes the JazAI program files and Desktop shortcut.")
    ctx.log("It does not remove Python, an Ollama you installed yourself, your downloaded AI models, the Hindsight memory database or your data.")
    ctx.log("JazAI's own Ollama copy (inside the JazAI folder) is removed with it.")
    if not ctx.ask("Remove JazAI?", default=False):
        return
    left = False
    if not ctx.dry_run:
        require_closed(ctx)             # removing it while open would leave half of it
        stop_own_ollama(ctx)
        stop_leftover_voice_helper(ctx)
        for _ in range(5):
            shutil.rmtree(p.root, ignore_errors=True)
            left = p.root.exists()
            if not left:
                break
            time.sleep(1)
        for link in (desktop_folder() / "JazAI.lnk", start_menu_link()):
            link.unlink(missing_ok=True)
    if left:
        ctx.log("Some files in %s are in use and could not be removed. Close JazAI (or restart the computer) and run Uninstall again." % p.root)
        if ctx.remove_data:
            ctx.log("Your settings and Knowledge Library were kept.")
        return
    elif ctx.dry_run:
        ctx.log("[dry run] would remove %s and the shortcuts" % p.root)
    else:
        ctx.log("JazAI program files removed.")
    if ctx.remove_data:
        typed = "DELETE" if ctx.yes else ""
        if not typed:
            try:
                typed = input("Type DELETE to also delete settings and the Knowledge Library: ").strip()
            except EOFError:
                pass
        if typed != "DELETE":
            ctx.log("Your JazAI data was kept.")
        elif ctx.dry_run:
            ctx.log("[dry run] would delete %s" % p.data)
        else:
            shutil.rmtree(p.data, ignore_errors=True)
            if p.data.exists():
                ctx.log("Some files in %s are in use and could not be deleted." % p.data)
            else:
                ctx.log("Your JazAI data was deleted.")


# ---------------------------------------------------------------- menu and entry point
ACTIONS = {
    "install": install, "repair": repair, "update": update, "diagnostics": diagnostics,
    "backup": backup, "restore": restore, "uninstall": uninstall, "extras": extras,
}


# A file in use or a damaged backup is explained in one line, not with a traceback.
PROBLEMS = (SetupError, OSError, zipfile.BadZipFile, http.client.HTTPException)


def menu(ctx):
    items = [("Install all", "install"), ("Repair", "repair"), ("Update", "update"),
             ("Diagnostics", "diagnostics"), ("Backup", "backup"), ("Restore", "restore"), ("Uninstall", "uninstall"), ("Extras", "extras")]
    while True:
        print("\nJazAI Setup")
        for number, (label, _) in enumerate(items, 1):
            print("  %d. %s" % (number, label))
        print("  0. Exit")
        try:
            choice = input("Choose: ").strip()
        except EOFError:
            return
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            try:
                ACTIONS[items[int(choice) - 1][1]](ctx)
            except PROBLEMS as error:
                ctx.log("\nProblem: %s" % explain(error))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", nargs="?", default="menu", choices=["menu"] + list(ACTIONS))
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--offline-dir")
    parser.add_argument("--no-voice", action="store_true")
    parser.add_argument("--with-zim", action="store_true", help="add .zim file import (libzim, GPL)")
    parser.add_argument("--accept-terms", action="store_true", help="agree to the terms of use (setup/TERMS.txt) without being asked")
    parser.add_argument("--model", help="AI model to use instead of the default (for example qwen3.5:4b)")
    parser.add_argument("--remove-data", action="store_true")
    parser.add_argument("--file")
    args = parser.parse_args(argv)
    ctx = Context(args.yes, args.dry_run, args.offline_dir, args.remove_data, args.no_voice, args.model, accept_terms=args.accept_terms,
                  with_zim=args.with_zim)
    try:
        if args.action == "menu":
            menu(ctx)
        elif args.action == "restore":
            restore(ctx, args.file)
        else:
            ACTIONS[args.action](ctx)
    except PROBLEMS as error:
        ctx.log("\nProblem: %s" % explain(error))
        return 1
    except KeyboardInterrupt:
        ctx.log("\nCancelled. Run setup again to continue; Repair can fix anything left half-done.")
        return 130
    except Exception as error:   # never leave a raw traceback on screen
        ctx.log("\nUnexpected problem: %s: %s" % (type(error).__name__, error))
        ctx.log("Run Diagnostics, or open an issue at https://github.com/callmeveexd/JazAI/issues and attach the log below.")
        return 1
    finally:
        if getattr(ctx, "_log_file", None):
            print("Setup log: %s" % ctx._log_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
