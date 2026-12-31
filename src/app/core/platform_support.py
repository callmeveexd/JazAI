"""Everything that differs between Windows, Linux and macOS lives here.

The rest of JazAI asks this module where its folders are, how to start a program without a
console window, how to stop a service, how to open a folder, and so on. On Windows every answer
is exactly what JazAI always used. Standard library only.
"""
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path


def system() -> str:
    """'windows', 'macos' or 'linux' (anything else Unix-like is treated as Linux)."""
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


# ------------------------------------------------------------------ folders
def local_base() -> Path:
    """Where per-user program data goes. LOCALAPPDATA wins when set (any system), so it can be
    redirected, which the tests rely on."""
    override = os.environ.get("LOCALAPPDATA")
    if override:
        return Path(override)
    home = Path.home()
    which = system()
    if which == "windows":
        return home / "AppData" / "Local"
    if which == "macos":
        return home / "Library" / "Application Support"
    xdg = os.environ.get("XDG_DATA_HOME", "")
    return Path(xdg) if xdg and os.path.isabs(xdg) else home / ".local" / "share"


def local_dir() -> Path:
    return local_base() / "JazAI"


def downloads_dir() -> Path:
    return Path.home() / "Downloads"


def documents_dir() -> Path:
    return Path.home() / "Documents"


# ------------------------------------------------------------------ programs
def exe_name(name: str) -> str:
    return name + ".exe" if system() == "windows" else name


def venv_bin(venv, name: str) -> Path:
    """<venv>/Scripts/name.exe on Windows, <venv>/bin/name elsewhere."""
    venv = Path(venv)
    if system() == "windows":
        return venv / "Scripts" / (name + ".exe")
    return venv / "bin" / name


def venv_python(venv, gui: bool = False) -> Path:
    """The venv's Python. gui=True is the one without a console window (pythonw on Windows)."""
    if system() == "windows":
        return venv_bin(venv, "pythonw" if gui else "python")
    return venv_bin(venv, "python")


def ollama_candidates() -> list:
    """Places Ollama may be installed, besides PATH."""
    which = system()
    if which == "windows":
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        return [
            local / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("PROGRAMFILES", "C:\\Program Files")) / "Ollama" / "ollama.exe",
            local / "Programs" / "JazAI" / "ollama" / "ollama.exe",   # installed by JazAI Setup
        ]
    own = local_dir() / "ollama" / "bin" / "ollama"
    if which == "macos":
        return [Path("/opt/homebrew/bin/ollama"), Path("/usr/local/bin/ollama"),
                Path("/Applications/Ollama.app/Contents/Resources/ollama"), own]
    return [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama"), Path.home() / ".local" / "bin" / "ollama", own]


def hindsight_candidates() -> list:
    if system() == "windows":
        return [Path(sys.executable).parent / "Scripts" / "hindsight-api.exe",
                Path(sys.prefix) / "Scripts" / "hindsight-api.exe"]
    return [Path(sys.executable).parent / "hindsight-api", Path(sys.prefix) / "bin" / "hindsight-api"]


_EDITORS_LINUX = ("gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma", "kwrite")
_CALC_LINUX = ("gnome-calculator", "kcalc", "galculator", "mate-calc", "xcalc")
_PAINT_LINUX = ("pinta", "kolourpaint", "krita", "gimp")
_FILES_LINUX = ("nautilus", "dolphin", "thunar", "nemo", "pcmanfm", "caja")


def _first_available(names) -> str:
    for name in names:
        if shutil.which(name):
            return name
    return names[0]


def default_targets() -> dict:
    """The starting 'open ...' list. Same four names on every system so spoken habits carry over."""
    which = system()
    if which == "windows":
        return {
            "apps": {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe",
                     "file explorer": "explorer.exe"},
            "folders": {"jazai": "%LOCALAPPDATA%\\JazAI", "downloads": "%USERPROFILE%\\Downloads",
                        "documents": "%USERPROFILE%\\Documents"},
            "sites": {},
        }
    folders = {"jazai": str(local_dir()), "downloads": str(downloads_dir()), "documents": str(documents_dir())}
    if which == "macos":
        apps = {"notepad": "TextEdit", "calculator": "Calculator", "paint": "Preview", "file explorer": "Finder"}
    else:
        apps = {"notepad": _first_available(_EDITORS_LINUX), "calculator": _first_available(_CALC_LINUX),
                "paint": _first_available(_PAINT_LINUX), "file explorer": _first_available(_FILES_LINUX)}
    return {"apps": apps, "folders": folders, "sites": {}}


# ------------------------------------------------------------------ processes
def no_window_flags() -> int:
    """Windows: do not flash a console window. Elsewhere 0, which every platform accepts."""
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if system() == "windows" else 0


def detached_kwargs() -> dict:
    """Popen options that let a helper outlive JazAI."""
    if system() == "windows":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)}
    return {"start_new_session": True}


def service_kwargs() -> dict:
    """Popen options for a background service JazAI starts and later stops (its own process group on Unix)."""
    if system() == "windows":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {"start_new_session": True}


def terminate_tree(process, timeout: float = 20) -> None:
    """Stop a process JazAI started, and the helpers it started, then wait for it."""
    if system() == "windows":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                       timeout=timeout, creationflags=no_window_flags())
    else:
        try:
            # Only a process that leads its own group is stopped as a group; never JazAI's own group.
            if os.getpgid(process.pid) == process.pid:
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except (OSError, AttributeError):
            process.terminate()
    process.wait(timeout=timeout)


def pid_running(pid: int) -> bool:
    if system() == "windows":
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                             creationflags=no_window_flags()).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ opening things
def open_path_command(path) -> list:
    """The command that opens a file or folder with the system's default program."""
    which = system()
    if which == "macos":
        return ["open", str(path)]
    return ["xdg-open", str(path)]


def open_path(path) -> None:
    if system() == "windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    command = open_path_command(path)
    if not shutil.which(command[0]):
        raise OSError("%s is needed to open folders and was not found." % command[0])
    subprocess.Popen(command, **detached_kwargs())


def open_in_editor(path):
    """Open a text file for editing. Returns the Popen. Raises OSError when nothing is available."""
    which = system()
    if which == "windows":
        return subprocess.Popen(["notepad.exe", str(path)])
    if which == "macos":
        return subprocess.Popen(["open", "-t", str(path)])
    for editor in _EDITORS_LINUX:
        if shutil.which(editor):
            return subprocess.Popen([editor, str(path)], **detached_kwargs())
    if shutil.which("xdg-open"):
        return subprocess.Popen(["xdg-open", str(path)], **detached_kwargs())
    raise OSError("No text editor was found. Open %s yourself." % path)


def open_folder(path):
    """Show a folder in the file manager. Raises OSError when it cannot."""
    which = system()
    if which == "windows":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if which == "macos" else "xdg-open", str(path)])


def start_app_command(target: str):
    """The command that starts a program named in the 'open ...' list, or None when it is not there."""
    which = system()
    if which == "macos":
        if shutil.which(target) or os.path.isfile(target):
            return [shutil.which(target) or target]
        return ["open", "-a", target]          # an application name such as TextEdit; open reports a missing one
    found = shutil.which(target) or (target if os.path.isfile(target) else None)
    return [found] if found else None


# ------------------------------------------------------------------ media and volume keys
WIN_KEYS = {"volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
            "next": 0xB0, "previous": 0xB1, "play_pause": 0xB3}


def key_command(key: str):
    """The command for a volume or media key on Linux or macOS. Raises OSError when the helper tool is missing."""
    which = system()
    if which == "macos":
        volume = "output volume of (get volume settings)"
        scripts = {
            "volume_up": "set volume output volume (%s + 6)" % volume,
            "volume_down": "set volume output volume (%s - 6)" % volume,
            "volume_mute": "set volume output muted (not (output muted of (get volume settings)))",
            "play_pause": 'tell application "Music" to playpause',
            "next": 'tell application "Music" to next track',
            "previous": 'tell application "Music" to previous track',
        }
        return ["osascript", "-e", scripts[key]]
    if key in ("play_pause", "next", "previous"):
        if not shutil.which("playerctl"):
            raise OSError("Media keys need the playerctl program (for example: sudo apt install playerctl).")
        return ["playerctl", {"play_pause": "play-pause", "next": "next", "previous": "previous"}[key]]
    if shutil.which("pactl"):
        sink = "@DEFAULT_SINK@"
        return {"volume_up": ["pactl", "set-sink-volume", sink, "+5%"],
                "volume_down": ["pactl", "set-sink-volume", sink, "-5%"],
                "volume_mute": ["pactl", "set-sink-mute", sink, "toggle"]}[key]
    if shutil.which("amixer"):
        return {"volume_up": ["amixer", "-q", "set", "Master", "5%+"],
                "volume_down": ["amixer", "-q", "set", "Master", "5%-"],
                "volume_mute": ["amixer", "-q", "set", "Master", "toggle"]}[key]
    raise OSError("Volume keys need pactl (PulseAudio or PipeWire) or amixer.")


# ------------------------------------------------------------------ hardware
def total_ram_bytes_macos(run=subprocess.run):
    try:
        out = run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout
        return int(out.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def cpu_name(run=subprocess.run) -> str:
    """A readable processor name on Linux and macOS ('' when unknown)."""
    which = system()
    try:
        if which == "macos":
            return run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=5).stdout.strip()
        if which == "linux":
            for line in Path("/proc/cpuinfo").read_text(errors="replace").splitlines():
                key, _, value = line.partition(":")
                if key.strip() in ("model name", "Model", "Hardware") and value.strip():
                    return value.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""
