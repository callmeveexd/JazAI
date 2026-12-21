"""The program inside JazAI-Setup-X.Y.Z.exe.

It carries the setup files, unpacks them to a temporary folder and runs JazAI-Setup.ps1,
which installs Python if needed and then runs the Install Manager. Double-click it to install;
pass an action to do something else, for example:  JazAI-Setup.exe diagnostics --dry-run
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FILES = ("JazAI-Setup.ps1", "jazai_setup.py", "jazai_setup_gui.py", "components.lock.json")
ACTIONS = ("menu", "install", "repair", "update", "diagnostics", "backup", "restore", "uninstall")
FLAGS = {"--yes": "-Yes", "--dry-run": "-DryRun", "--with-node": "-WithNode",
         "--no-voice": "-NoVoice", "--remove-data": "-RemoveData"}


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def extract(destination: Path, source: Path | None = None) -> Path:
    source = source or bundle_dir()
    destination.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copy2(source / name, destination / name)
    for extra in source.glob("JazAI-Ollama-CPU-*.zip"):     # the trimmed Ollama, when this build carries one
        shutil.copy2(extra, destination / extra.name)
    return destination / "JazAI-Setup.ps1"


def build_command(script: Path, args: list[str]) -> list[str]:
    """Translate exe arguments into JazAI-Setup.ps1 arguments. Anything unknown is refused."""
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    action = "install"
    if args and not args[0].startswith("-"):
        action, args = args[0], args[1:]
    if action not in ACTIONS:
        raise SystemExit("Unknown action %r. Choose one of: %s" % (action, ", ".join(ACTIONS)))
    command += ["-Action", action]
    for arg in args:
        if arg not in FLAGS:
            raise SystemExit("Unknown option %r. Options: %s" % (arg, ", ".join(FLAGS)))
        command.append(FLAGS[arg])
    return command


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    interactive = not args
    folder = Path(tempfile.mkdtemp(prefix="JazAI-Setup-run-"))
    try:
        script = extract(folder)
        code = subprocess.run(build_command(script, args)).returncode
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if interactive:
        print("\nPress Enter to close this window.")
        try:
            input()
        except EOFError:
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
