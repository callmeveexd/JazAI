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

FILES = ("JazAI-Setup.ps1", "jazai_setup.py", "jazai_setup_gui.py", "components.lock.json", "TERMS.txt")
CARRIED = ("JazAI-Ollama-CPU-*.zip", "python-*-amd64.exe", "JazAI-[0-9]*.zip")
ACTIONS = ("menu", "install", "repair", "update", "diagnostics", "backup", "restore", "uninstall", "extras")
FLAGS = {"--yes": "-Yes", "--dry-run": "-DryRun",
         "--no-voice": "-NoVoice", "--remove-data": "-RemoveData", "--accept-terms": "-AcceptTerms",
         "--with-zim": "-WithZim"}


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def extract(destination: Path, source: Path | None = None) -> Path:
    source = source or bundle_dir()
    destination.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copy2(source / name, destination / name)
    for pattern in CARRIED:                                  # what this build carries (installers, app, trimmed Ollama)
        for extra in source.glob(pattern):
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
    items = list(args)
    position = 0
    while position < len(items):
        arg = items[position]
        if arg == "--offline-dir":
            if position + 1 >= len(items):
                raise SystemExit("--offline-dir needs a folder")
            command += ["-OfflineDir", items[position + 1]]
            position += 2
            continue
        if arg not in FLAGS:
            raise SystemExit("Unknown option %r. Options: %s, --offline-dir FOLDER" % (arg, ", ".join(FLAGS)))
        command.append(FLAGS[arg])
        position += 1
    return command


def find_pack(args):
    """A JazAI-Offline-Pack folder next to the setup program is used automatically."""
    if "--offline-dir" in args or not getattr(sys, "frozen", False):
        return None
    pack = Path(sys.executable).resolve().parent / "JazAI-Offline-Pack"
    return pack if (pack / "MANIFEST.json").is_file() else None


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    interactive = not args
    pack = find_pack(args)
    if pack is not None:
        if not args:
            args = ["install"]
        args += ["--offline-dir", str(pack)]
    folder = Path(tempfile.mkdtemp(prefix="JazAI-Setup-run-"))
    try:
        script = extract(folder)
        code = subprocess.run(build_command(script, args)).returncode
    except OSError as error:         # a full disk, or a virus scanner holding the unpacked files: say so, do not vanish
        print("JazAI Setup could not start: %s\nFree some disk space, then run it again." % error)
        code = 1
    except KeyboardInterrupt:
        code = 130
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
