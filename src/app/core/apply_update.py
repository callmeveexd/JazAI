"""Swaps JazAI's program folder after JazAI has closed, then starts it again.

Run from a temporary copy by updater.launch_swap, because the folder it swaps is the one
JazAI normally runs from. Uses only the standard library.

  apply:    app.new (already downloaded and verified) becomes app; the old app is kept
            as app.previous. If installing the new packages fails, the old app comes back.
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


def log_to(root: Path, text: str):
    try:
        folder = Path(os.environ.get("LOCALAPPDATA", str(root.parent))) / "JazAI" / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "update.log", "a", encoding="utf-8") as handle:
            handle.write("%s %s\n" % (datetime.now().isoformat(timespec="seconds"), text))
    except OSError:
        pass


def pid_running(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_exit(pid: int, seconds: float = 90, running=pid_running):
    deadline = time.time() + seconds
    while pid and running(pid) and time.time() < deadline:
        time.sleep(0.5)
    return not (pid and running(pid))


def install_packages(root: Path):
    python = root / "venv" / "Scripts" / "python.exe"
    requirements = root / "app" / "requirements.txt"
    if not python.is_file() or not requirements.is_file():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(requirements)],
                          creationflags=flags).returncode == 0


def relaunch(root: Path):
    pythonw = root / "venv" / "Scripts" / "pythonw.exe"
    script = root / "app" / "src" / "app" / "ui" / "chat_app.py"
    if pythonw.is_file() and script.is_file():
        subprocess.Popen([str(pythonw), str(script)], cwd=str(root / "app"))


def apply(root: Path, mode: str, packages=install_packages, launcher=relaunch) -> str:
    app, new, previous = root / "app", root / "app.new", root / "app.previous"
    spare = root / "app.swap"
    shutil.rmtree(spare, ignore_errors=True)
    if mode == "apply":
        if not new.is_dir():
            return "nothing staged"
        shutil.rmtree(previous, ignore_errors=True)
        app.rename(previous)
        new.rename(app)
    elif mode == "rollback":
        if not previous.is_dir():
            return "no previous version"
        app.rename(spare)
        previous.rename(app)
        spare.rename(previous)
    else:
        return "unknown mode"
    if not packages(root):
        # new packages would not install: put the old program back
        if mode == "apply":
            shutil.rmtree(spare, ignore_errors=True)
            app.rename(spare)
            previous.rename(app)
            shutil.rmtree(spare, ignore_errors=True)
            result = "failed: packages did not install, old version restored"
        else:
            app.rename(spare)
            previous.rename(app)
            spare.rename(previous)
            result = "failed: packages did not install, nothing changed"
        launcher(root)
        return result
    launcher(root)
    return "done"


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--mode", choices=("apply", "rollback"), default="apply")
    args = parser.parse_args(argv)
    root = Path(args.root)
    log_to(root, "%s: waiting for JazAI (pid %d) to close" % (args.mode, args.pid))
    if not wait_for_exit(args.pid):
        log_to(root, "JazAI did not close in time; nothing changed")
        return 1
    try:
        result = apply(root, args.mode)
    except OSError as error:
        result = "error: %s" % error
    log_to(root, "%s: %s" % (args.mode, result))
    return 0 if result == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
