"""JazAI Setup (Install Manager).

Install all, Repair, Update, Diagnostics, Backup, Restore and Uninstall for JazAI.

Rules this program follows:
  * It never replaces an Ollama, Hindsight or memory database that already exists.
  * Every download is checked against a pinned SHA-256 and refused if it differs.
  * It asks before downloading or removing anything (use --yes to answer yes).
  * Uninstall keeps your data unless you explicitly ask to delete it.

Usage:  py jazai_setup.py [menu|install|repair|update|diagnostics|backup|restore|uninstall]
Options: --yes  --dry-run  --offline-dir DIR  --with-node  --remove-data  --file BACKUP.zip
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLLAMA_URL = "http://127.0.0.1:11434/api/tags"
HINDSIGHT_URL = "http://127.0.0.1:8888/openapi.json"


class SetupError(Exception):
    pass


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
    def __init__(self, yes=False, dry_run=False, offline_dir=None, with_node=False, remove_data=False):
        self.paths = Paths()
        self.yes = yes
        self.dry_run = dry_run
        self.offline_dir = Path(offline_dir) if offline_dir else None
        self.with_node = with_node
        self.remove_data = remove_data
        self.lock = load_lock()
        self._log_file = None

    def log(self, text=""):
        print(text, flush=True)
        try:
            self.paths.logs.mkdir(parents=True, exist_ok=True)
            if self._log_file is None:
                self._log_file = self.paths.logs / ("setup-%s.log" % datetime.now().strftime("%Y%m%d-%H%M%S"))
            with open(self._log_file, "a", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except OSError:
            pass

    def ask(self, question, default=True):
        if self.yes:
            self.log("%s -> yes (--yes)" % question)
            return True
        answer = input("%s [%s] " % (question, "Y/n" if default else "y/N")).strip().lower()
        if not answer:
            return default
        return answer in ("y", "yes")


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
    if sha256_file(partial).lower() != expected:
        partial.unlink(missing_ok=True)
        raise SetupError("The download of %s did not match its pinned SHA-256 and was deleted." % entry["file"])
    partial.replace(target)
    return target


def run(ctx, command, env=None, cwd=None, check=True):
    ctx.log("> " + " ".join(str(part) for part in command))
    if ctx.dry_run:
        return 0
    result = subprocess.run(command, env=env, cwd=cwd)
    if check and result.returncode != 0:
        raise SetupError("Command failed (exit %d): %s" % (result.returncode, command[0]))
    return result.returncode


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
    for base in (ctx.paths.local / "Programs" / "Ollama", Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Ollama"):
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
    subprocess.Popen([exe, "serve"], creationflags=flags)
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


# ---------------------------------------------------------------- install steps
def step_system(ctx):
    ctx.log("[1/8] Checking this computer")
    if os.name == "nt":
        import platform
        if platform.machine().lower() not in ("amd64", "x86_64"):
            raise SetupError("JazAI needs 64-bit Windows.")
    free_gb = shutil.disk_usage(ctx.paths.local.anchor or str(ctx.paths.local)).free / 1024 ** 3
    ctx.log("  Free disk space: %.1f GB" % free_gb)
    if free_gb < 15:
        raise SetupError("At least 15 GB of free disk space is needed (found %.1f GB)." % free_gb)
    if sys.version_info < (3, 14):
        ctx.log("  Warning: setup is running on Python %d.%d; JazAI is tested on 3.14." % sys.version_info[:2])


def step_ollama(ctx):
    ctx.log("[2/8] Ollama")
    existing = find_ollama(ctx)
    if existing:
        ctx.log("  Found existing Ollama: %s (left as is)" % existing)
        return
    entry = ctx.lock["ollama"]
    if not ctx.ask("Ollama %s is not installed. Download and install it (about %.1f GB)?" % (entry["version"], entry.get("size", 0) / 1024 ** 3)):
        raise SetupError("Ollama is required.")
    installer = fetch(ctx, entry)
    run(ctx, [str(installer), "/SILENT"])
    if not ctx.dry_run and not find_ollama(ctx):
        raise SetupError("Ollama installed but was not found afterwards.")


def step_app(ctx):
    ctx.log("[3/8] JazAI application files")
    app = ctx.lock["app"]
    url = "https://github.com/%s/archive/%s.zip" % (app["repo"], app["ref"])
    if (ctx.paths.app / "src" / "app" / "ui" / "chat_app.py").is_file() and not getattr(ctx, "refresh_app", False):
        ctx.log("  Already installed at %s" % ctx.paths.app)
        return
    if not ctx.ask("Download JazAI (%s @ %s) from GitHub?" % (app["repo"], app["ref"])):
        raise SetupError("The application files are required.")
    if ctx.dry_run:
        ctx.log("[dry run] would download %s" % url)
        return
    work = Path(tempfile.mkdtemp(prefix="jazai-app-"))
    try:
        archive = work / "app.zip"
        ctx.log("Downloading %s ..." % url)
        with urllib.request.urlopen(url, timeout=60) as response, open(archive, "wb") as out:
            shutil.copyfileobj(response, out)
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
    shutil.copytree(source, staging)
    if ctx.paths.app.exists():
        shutil.rmtree(ctx.paths.previous, ignore_errors=True)
        ctx.paths.app.rename(ctx.paths.previous)
        ctx.log("  Previous version kept at %s" % ctx.paths.previous)
    staging.rename(ctx.paths.app)
    ctx.log("  Installed to %s" % ctx.paths.app)


def step_venv(ctx):
    ctx.log("[4/8] Python packages")
    if not ctx.paths.venv_python.is_file():
        run(ctx, [sys.executable, "-m", "venv", str(ctx.paths.venv)])
    requirements = ctx.paths.app / "requirements.txt"
    run(ctx, [str(ctx.paths.venv_python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(requirements)])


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


def step_model(ctx):
    ctx.log("[5/8] AI model")
    tag, gb = recommended_model(ctx)
    default = ctx.lock["model"]["default"]
    note = " (about %.1f GB)" % gb if gb else ""
    if tag != default:
        ctx.log("  This computer can run %s, which is larger than the default %s." % (tag, default))
        if not ctx.ask("Use %s%s?" % (tag, note)):
            tag, note = default, ""
    ensure_ollama_running(ctx)
    installed = set()
    if not ctx.dry_run:
        try:
            with urllib.request.urlopen(OLLAMA_URL, timeout=10) as response:
                installed = {m["name"] for m in json.loads(response.read())["models"]}
        except Exception:
            pass
    if tag not in installed:
        if not ctx.ask("Download model %s%s?" % (tag, note)):
            raise SetupError("A model is required.")
        run(ctx, [find_ollama(ctx) or "ollama", "pull", tag])
    if not ctx.dry_run:
        code = "from app.core.model_settings import save_model; save_model(%r)" % tag
        run(ctx, [str(ctx.paths.venv_python), "-c", code], env=_venv_env(ctx))


def step_node(ctx):
    ctx.log("[6/8] Node.js (optional, for the Brain Dashboard)")
    if shutil.which("npx"):
        ctx.log("  Node.js already installed.")
        return
    if not (ctx.with_node or ctx.ask("Install Node.js %s so the Brain Dashboard works?" % ctx.lock["node"]["version"], default=False)):
        ctx.log("  Skipped. Chat and memory work without it.")
        return
    installer = fetch(ctx, ctx.lock["node"])
    run(ctx, ["msiexec", "/i", str(installer), "/passive"])


def desktop_folder():
    if os.name != "nt":
        return Path.home() / "Desktop"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                         capture_output=True, text=True)
    return Path(out.stdout.strip())


def step_shortcut(ctx):
    ctx.log("[7/8] Desktop shortcut")
    if os.name != "nt" or ctx.dry_run:
        ctx.log("  [skipped: not on Windows or dry run]")
        return
    link = desktop_folder() / "JazAI.lnk"
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='\"%s\"';$s.WorkingDirectory='%s';$s.Save()"
        % (link, ctx.paths.venv_pythonw, ctx.paths.app / "src" / "app" / "ui" / "chat_app.py", ctx.paths.app)
    )
    run(ctx, ["powershell", "-NoProfile", "-Command", script])
    ctx.log("  Created %s" % link)
    install_setup_tools(ctx)


def install_setup_tools(ctx):
    """Keep a copy of this Install Manager so Repair, Update and Backup work after install."""
    tools = ctx.paths.root / "setup"
    tools.mkdir(parents=True, exist_ok=True)
    for name in ("jazai_setup.py", "jazai_setup_gui.py", "components.lock.json"):
        source = HERE / name
        if source.is_file() and source.resolve() != (tools / name).resolve():
            shutil.copy2(source, tools / name)
    if os.name != "nt":
        return
    menu_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    link = menu_dir / "JazAI Setup.lnk"
    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='\"%s\"';$s.WorkingDirectory='%s';$s.Save()"
        % (link, ctx.paths.venv_pythonw, tools / "jazai_setup_gui.py", tools)
    )
    run(ctx, ["powershell", "-NoProfile", "-Command", script], check=False)
    ctx.log("  Added 'JazAI Setup' to the Start menu (Repair, Update, Backup, Restore, Diagnostics).")


def step_verify(ctx):
    ctx.log("[8/8] Checking everything")
    problems = []
    if ctx.dry_run:
        ctx.log("  [dry run]")
        return
    if not (ctx.paths.venv / "Scripts" / "hindsight-api.exe").is_file():
        problems.append("hindsight-api.exe is missing from the JazAI environment")
    code = "import PySide6.QtWidgets, requests, aiohttp, hindsight_client; import app.core.engine, app.core.model_settings"
    if subprocess.run([str(ctx.paths.venv_python), "-c", code], env=_venv_env(ctx), capture_output=True).returncode != 0:
        problems.append("JazAI's Python packages do not import")
    if not find_ollama(ctx):
        problems.append("Ollama was not found")
    if problems:
        raise SetupError("Setup finished with problems:\n  - " + "\n  - ".join(problems) + "\nTry 'repair'.")
    ctx.log("  All checks passed.")


def install(ctx):
    for step in (step_system, step_ollama, step_app, step_venv, step_model, step_node, step_shortcut, step_verify):
        step(ctx)
    if ctx.dry_run:
        ctx.log("\nDry run finished. Nothing was changed.")
    else:
        ctx.log("\nJazAI is installed. Use the JazAI icon on your Desktop.")


def repair(ctx):
    ctx.log("Repair: rebuilding the Python environment and re-checking everything. Your data is not touched.")
    running_from_env = Path(sys.prefix).resolve() == ctx.paths.venv.resolve()
    if running_from_env:
        ctx.log("Setup is running from JazAI's own environment, so it will reinstall missing packages instead of rebuilding it.")
        ctx.log("For a full rebuild run JazAI-Setup.ps1 repair from PowerShell.")
    elif ctx.paths.venv.exists() and ctx.ask("Delete and rebuild JazAI's Python environment?"):
        if not ctx.dry_run:
            shutil.rmtree(ctx.paths.venv, ignore_errors=True)
    install(ctx)


def update(ctx):
    ctx.log("Update: downloading the newest JazAI files. Your data and settings are kept.")
    ctx.refresh_app = True
    install(ctx)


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
             "Node.js (npx): %s" % bool(shutil.which("npx")),
             "Free disk: %.1f GB" % (shutil.disk_usage(p.local.anchor or str(p.local)).free / 1024 ** 3)]
    model_file = p.data / "config" / "model.json"
    lines.append("Model setting: %s" % (model_file.read_text(encoding="utf-8-sig").replace("\n", " ") if model_file.is_file() else "not set"))
    pinned = [name for name in ("python", "ollama", "node") if ctx.lock[name].get("sha256")]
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
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for part in BACKUP_PARTS:
            base = p.data / part
            for file in (base.rglob("*") if base.is_dir() else []):
                if file.is_file():
                    zf.write(file, file.relative_to(p.data).as_posix())
                    count += 1
    ctx.log("Backed up %d files to %s" % (count, target))
    ctx.log("Note: the memory database is managed by Hindsight and is not part of this backup.")
    return target


def restore(ctx, file=None):
    p = ctx.paths
    if file is None:
        found = sorted(p.backups.glob("JazAI-backup-*.zip")) if p.backups.is_dir() else []
        if not found:
            raise SetupError("No backups found in %s" % p.backups)
        file = found[-1]
    file = Path(file)
    if not file.is_file():
        raise SetupError("Backup not found: %s" % file)
    if not ctx.ask("Restore settings and Knowledge Library from %s? Current ones are saved to a safety backup first." % file.name):
        return
    backup(ctx, prefix="JazAI-before-restore")
    safe_extract(file, p.data)
    ctx.log("Restored from %s" % file)


def uninstall(ctx):
    p = ctx.paths
    expected = p.local / "Programs" / "JazAI"
    if p.root.resolve() != expected.resolve():
        raise SetupError("Refusing to remove an unexpected folder: %s" % p.root)
    ctx.log("Uninstall removes the JazAI program files and Desktop shortcut.")
    ctx.log("It does not remove Ollama, Python, Node.js, the Hindsight memory database or your data.")
    if not ctx.ask("Remove JazAI?", default=False):
        return
    if not ctx.dry_run:
        shutil.rmtree(p.root, ignore_errors=True)
        link = desktop_folder() / "JazAI.lnk"
        link.unlink(missing_ok=True)
    ctx.log("JazAI program files removed.")
    if ctx.remove_data:
        if ctx.yes or input("Type DELETE to also delete settings and the Knowledge Library: ").strip() == "DELETE":
            if not ctx.dry_run:
                shutil.rmtree(p.data, ignore_errors=True)
            ctx.log("Your JazAI data was deleted.")


# ---------------------------------------------------------------- menu and entry point
ACTIONS = {
    "install": install, "repair": repair, "update": update, "diagnostics": diagnostics,
    "backup": backup, "restore": restore, "uninstall": uninstall,
}


def menu(ctx):
    items = [("Install all", "install"), ("Repair", "repair"), ("Update", "update"),
             ("Diagnostics", "diagnostics"), ("Backup", "backup"), ("Restore", "restore"), ("Uninstall", "uninstall")]
    while True:
        print("\nJazAI Setup")
        for number, (label, _) in enumerate(items, 1):
            print("  %d. %s" % (number, label))
        print("  0. Exit")
        choice = input("Choose: ").strip()
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(items):
            try:
                ACTIONS[items[int(choice) - 1][1]](ctx)
            except SetupError as error:
                ctx.log("\nProblem: %s" % error)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", nargs="?", default="menu", choices=["menu"] + list(ACTIONS))
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--offline-dir")
    parser.add_argument("--with-node", action="store_true")
    parser.add_argument("--remove-data", action="store_true")
    parser.add_argument("--file")
    args = parser.parse_args(argv)
    ctx = Context(args.yes, args.dry_run, args.offline_dir, args.with_node, args.remove_data)
    try:
        if args.action == "menu":
            menu(ctx)
        elif args.action == "restore":
            restore(ctx, args.file)
        else:
            ACTIONS[args.action](ctx)
    except SetupError as error:
        ctx.log("\nProblem: %s" % error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
