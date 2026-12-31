"""Swaps JazAI's program folder after JazAI has closed, then starts it again.

Run from a temporary copy by updater.launch_swap, because the folder it swaps is the one
JazAI normally runs from. Uses only the standard library.

  apply:    app.new (already downloaded and verified) becomes app; the old app is kept
            as app.previous. If installing the new packages fails, the old app comes back.
            The old app waits in app.swap until the new one is complete.
  rollback: app and app.previous trade places.
Your settings, memory and models live elsewhere and are never touched.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PIP_SECONDS = 3600      # a stalled pip must not keep JazAI closed for ever


def _logs(root: Path) -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(root.parent))) / "JazAI" / "logs"


def note_result(root: Path, mode: str, result: str):
    """JazAI has no window while this runs, so what went wrong is left for the reopened one to show (updater.take_failed_update)."""
    try:
        note = _logs(root) / "update-failed.txt"
        if result == "done":
            note.unlink(missing_ok=True)
        else:
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("%s\n%s\n" % (mode, result), encoding="utf-8")
    except OSError:
        pass


def log_to(root: Path, text: str):
    try:
        folder = _logs(root)
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "update.log", "a", encoding="utf-8") as handle:
            handle.write("%s %s\n" % (datetime.now().isoformat(timespec="seconds"), text))
    except OSError:
        pass


def pid_running(pid: int) -> bool:
    if os.name == "nt":
        # Compared as bytes: tasklist answers in the console's code page (its German "no tasks" text does not decode as cp1252).
        try:
            out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, timeout=30,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            return True         # unknown: keep waiting
        return str(pid).encode("ascii") in (out or b"")
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_exit(pid: int, seconds: float = 600, running=pid_running):
    # JazAI finishes the reply it is writing (up to 5 minutes) and stops its memory service before it exits.
    deadline = time.time() + seconds
    while pid and running(pid) and time.time() < deadline:
        time.sleep(0.5)
    return not (pid and running(pid))


def rename_with_retry(source: Path, target: Path, seconds: float = 40, sleep=time.sleep):
    """Windows can keep a folder locked for a few seconds after a program exits."""
    deadline = time.time() + seconds
    while True:
        try:
            source.rename(target)
            return
        except OSError:
            if time.time() >= deadline:
                raise
            sleep(1)


def install_packages(root: Path):
    python = root / "venv" / "Scripts" / "python.exe"
    if os.name != "nt" and not python.is_file():          # Linux and macOS keep it in bin
        python = root / "venv" / "bin" / "python"
    requirements = root / "app" / "requirements.txt"
    if not python.is_file() or not requirements.is_file():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(requirements)],
                              creationflags=flags, timeout=PIP_SECONDS).returncode == 0
    except (OSError, subprocess.SubprocessError) as error:
        log_to(root, "pip did not finish: %s" % type(error).__name__)
        return False


def relaunch(root: Path):
    pythonw = root / "venv" / "Scripts" / "pythonw.exe"
    if os.name != "nt" and not pythonw.is_file():
        pythonw = root / "venv" / "bin" / "python"
    script = root / "app" / "src" / "app" / "ui" / "chat_app.py"
    if pythonw.is_file() and script.is_file():
        # Not inside app: every program JazAI starts inherits this folder, and Windows cannot rename a folder that is in use.
        subprocess.Popen([str(pythonw), str(script)], cwd=str(root),
                         **({} if os.name == "nt" else {"start_new_session": True}))


def discard(folder: Path) -> bool:
    """Remove a folder in one move, so a file in use can never leave half of it behind."""
    if not folder.exists():
        return True
    trash = folder.with_name("app.trash-%d" % time.time_ns())
    try:
        folder.rename(trash)
    except OSError:
        return False
    shutil.rmtree(trash, ignore_errors=True)
    return True


def refresh_setup_tools(root: Path):
    """The Start menu's JazAI Setup is a copy; keep it at the same version as the app."""
    tools = root / "setup"
    if not tools.is_dir():
        return
    for name in ("jazai_setup.py", "jazai_setup_gui.py", "components.lock.json", "TERMS.txt"):
        try:
            fresh = (root / "app" / "setup" / name).read_bytes()
            if not (tools / name).is_file() or (tools / name).read_bytes() != fresh:
                (tools / name).write_bytes(fresh)
        except OSError:
            pass


def _requirements(folder: Path) -> bytes:
    try:
        return (folder / "requirements.txt").read_bytes()
    except OSError:
        return b""


def apply(root: Path, mode: str, packages=install_packages, launcher=relaunch, rename=rename_with_retry) -> str:
    app, previous, spare = root / "app", root / "app.previous", root / "app.swap"
    if mode not in ("apply", "rollback"):
        return "unknown mode"
    source = root / "app.new" if mode == "apply" else previous
    if not source.is_dir():
        launcher(root)
        return "nothing staged" if mode == "apply" else "no previous version"
    for leftover in root.glob("app.trash-*"):
        shutil.rmtree(leftover, ignore_errors=True)
    if app.is_dir():
        discard(spare)
    try:
        rename(app, spare)
    except OSError as error:
        launcher(root)          # nothing changed: just reopen the current version
        return "failed: could not move the current version (%s)" % error
    try:
        rename(source, app)
    except OSError as error:
        rename(spare, app)
        launcher(root)
        return ("failed: could not put the new version in place (%s)" if mode == "apply"
                else "failed: rollback was interrupted (%s)") % error
    if not packages(root):
        # the packages would not install: put the program that was running back
        changed = _requirements(app) != _requirements(spare)
        try:
            rename(app, source)
            try:
                rename(spare, app)
            except OSError:
                rename(source, app)
                raise
        except OSError as error:
            launcher(root)
            return "failed: packages did not install and the folders could not be swapped back (%s)" % error
        if changed:
            packages(root)      # pip may have replaced some packages before it failed
        if mode == "apply":
            discard(source)
            result = "failed: packages did not install, old version restored"
        else:
            result = "failed: packages did not install, nothing changed"
        launcher(root)
        return result
    # Only now is the older copy given up, so there is always a version to go back to.
    if discard(previous):
        try:
            rename(spare, previous)
        except OSError as error:
            log_to(root, "the old version could not be kept for going back (%s)" % error)
    refresh_setup_tools(root)
    launcher(root)
    return "done"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--mode", choices=("apply", "rollback"), default="apply")
    args = parser.parse_args(argv)
    root = Path(args.root)
    os.chdir(str(root))  # never sit inside the folder that is about to be renamed
    log_to(root, "%s: waiting for JazAI (pid %d) to close" % (args.mode, args.pid))
    if not wait_for_exit(args.pid):
        log_to(root, "JazAI did not close in time; nothing changed")
        note_result(root, args.mode, "JazAI did not close in time; nothing changed")
        return 1
    try:
        result = apply(root, args.mode, launcher=lambda _root: None)
    except Exception as error:      # never leave the user without a running JazAI
        result = "error: %s" % error
    log_to(root, "%s: %s" % (args.mode, result))
    note_result(root, args.mode, result)      # before JazAI reopens and looks for it
    try:
        relaunch(root)
    except OSError as error:
        log_to(root, "JazAI could not be reopened (%s)" % error)
    return 0 if result == "done" else 1


if __name__ == "__main__":
    code = main()
    if Path(__file__).resolve().parent.name.startswith("jazai-swap-"):
        shutil.rmtree(Path(__file__).resolve().parent, ignore_errors=True)
    sys.exit(code)
