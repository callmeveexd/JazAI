"""Hardware check and model advisor for JazAI.

This module only RECOMMENDS. It never downloads, installs or switches models.

Run it from the repository root:
    set PYTHONPATH=src
    py -m app.core.model_advisor
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from app.core import platform_support as plat

GIB = 1024 ** 3

# Rules of thumb (documented in docs/model-advisor.md)
OVERHEAD_GB = 1.5          # context cache and runtime on top of the model download size
OS_RESERVE_GB = 3.0        # Windows and other open programs
JAZAI_SERVICES_GB = 1.5    # Hindsight memory service, its database and the JazAI window
GPU_RESERVE_GB = 1.0       # graphics memory kept free for the display
DISK_HEADROOM_GB = 5.0     # free disk space to keep after the download
SAFETY_MARGIN = 0.9        # a "comfortable" fit uses at most 90% of the budget


@dataclass(frozen=True)
class ModelEntry:
    tag: str
    params_b: float
    download_gb: float
    note: str = ""
    aliases: tuple = ()


# Sizes are the largest download size listed for each tag on https://ollama.com/library/qwen3.5
# (checked 2026-12-20). Edit or extend by creating %LOCALAPPDATA%\JazAI\config\model_catalog.json.
DEFAULT_CATALOG = [
    ModelEntry("qwen3.5:0.8b", 0.8, 1.3, "Smallest. Basic answers only."),
    ModelEntry("qwen3.5:2b", 2.0, 3.1, "JazAI's current default."),
    ModelEntry("qwen3.5:4b", 4.0, 4.0, ""),
    ModelEntry("qwen3.5:9b", 9.0, 7.6, "", ("qwen3.5:latest",)),
    ModelEntry("qwen3.5:27b", 27.0, 20.0, "Needs a large graphics card."),
    ModelEntry("qwen3.5:35b", 35.0, 22.0, "Mixture-of-experts model."),
    ModelEntry("qwen3.5:122b", 122.0, 81.0, "Workstation class."),
]


def catalog_override_path() -> Path:
    base = str(plat.local_base())
    return Path(base) / "JazAI" / "config" / "model_catalog.json"


def load_catalog(path=None):
    """Return (catalog, warnings). A valid override file replaces the default catalog."""
    path = Path(path) if path else catalog_override_path()
    if not path.is_file():
        return list(DEFAULT_CATALOG), []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        entries = []
        for item in data:
            entries.append(ModelEntry(
                tag=str(item["tag"]),
                params_b=float(item["params_b"]),
                download_gb=float(item["download_gb"]),
                note=str(item.get("note", "")),
                aliases=tuple(item.get("aliases", [])),
            ))
        if not entries:
            raise ValueError("the file contains no models")
        return entries, [f"Using your model list from {path}."]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return list(DEFAULT_CATALOG), [f"Ignored {path} ({error}); using the built-in model list."]


@dataclass
class Hardware:
    os_name: str = ""
    cpu_name: str = ""
    logical_cores: int = 0
    ram_total_gb: float = 0.0
    ram_available_gb: float | None = None
    disk_free_gb: float = 0.0
    disk_path: str = ""
    gpu_name: str | None = None
    gpu_vram_gb: float | None = None
    other_gpus: list = field(default_factory=list)


# ---------------------------------------------------------------- detection

def _ram_gb():
    """Return (total_gb, available_gb)."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.ullTotalPhys / GIB, status.ullAvailPhys / GIB
    if plat.system() == "macos":
        total = plat.total_ram_bytes_macos()
        return (total / GIB, None) if total else (0.0, None)
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.split()[0]) * 1024
        return values["MemTotal"] / GIB, values.get("MemAvailable", 0) / GIB
    except (OSError, KeyError, ValueError, IndexError):
        return 0.0, None


def _cpu_name():
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return plat.cpu_name() or platform.processor() or platform.machine()


def _models_dir() -> Path:
    custom = os.environ.get("OLLAMA_MODELS")
    return Path(custom) if custom else Path.home() / ".ollama" / "models"


def _disk_free_gb(path: Path):
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(probe).free / GIB, str(probe)
    except OSError:      # for example OLLAMA_MODELS on a drive that is not plugged in
        return 0.0, str(probe)


def parse_nvidia_smi(output: str):
    """Parse 'name, memory_MiB' lines. Returns (name, vram_gb) of the largest card, or (None, None)."""
    best = (None, None)
    for line in output.splitlines():
        name, _, mem = line.rpartition(",")
        try:
            vram = float(mem.strip()) / 1024.0
        except ValueError:
            continue
        if best[1] is None or vram > best[1]:
            best = (name.strip(), vram)
    return best


def _nvidia(run):
    exe = shutil.which("nvidia-smi")
    if not exe and os.name == "nt":
        candidate = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        if candidate.is_file():
            exe = str(candidate)
    if not exe:
        return None, None
    try:
        result = run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, errors="replace", timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            return None, None
        return parse_nvidia_smi(result.stdout)
    except (OSError, subprocess.SubprocessError):
        return None, None


def _other_gpus(run):
    if os.name != "nt":
        return []
    try:
        result = run(
            ["powershell.exe", "-NoProfile", "-Command",
             "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }"],
            capture_output=True, text=True, errors="replace", timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        names = [n.strip() for n in result.stdout.splitlines() if n.strip()]
    except (OSError, subprocess.SubprocessError):
        return []
    return [n for n in names if "nvidia" not in n.lower() and "basic display" not in n.lower()]


def detect_hardware(run=subprocess.run) -> Hardware:
    total, available = _ram_gb()
    disk_free, disk_path = _disk_free_gb(_models_dir())
    gpu_name, gpu_vram = _nvidia(run)
    return Hardware(
        os_name=f"{platform.system()} {platform.release()}",
        cpu_name=_cpu_name(),
        logical_cores=os.cpu_count() or 0,
        ram_total_gb=total,
        ram_available_gb=available,
        disk_free_gb=disk_free,
        disk_path=disk_path,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram,
        other_gpus=_other_gpus(run),
    )


def installed_models(url="http://127.0.0.1:11434/api/tags", timeout=3):
    """Names of models already in Ollama, or None if Ollama cannot be reached."""
    try:
        import requests
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return {item["name"] for item in response.json().get("models", [])}
    except Exception:
        return None


# ------------------------------------------------------------- recommendation

@dataclass
class Fit:
    entry: ModelEntry
    needed_gb: float
    where: str      # "graphics card", "memory (CPU)", "graphics card + memory"
    speed: str      # "fast", "ok", "slow", "very slow"
    margin: str     # "comfortable" or "tight"
    disk_ok: bool


@dataclass
class Advice:
    hardware: Hardware
    recommended: Fit | None
    alternatives: list
    current: dict | None
    warnings: list


def ram_budget_gb(hw: Hardware) -> float:
    return max(0.0, min(hw.ram_total_gb * 0.75,
                        hw.ram_total_gb - OS_RESERVE_GB - JAZAI_SERVICES_GB))


def gpu_budget_gb(hw: Hardware) -> float:
    return max(0.0, (hw.gpu_vram_gb or 0.0) - GPU_RESERVE_GB)


def evaluate(hw: Hardware, entry: ModelEntry):
    """Return a Fit, or None if the model does not fit this computer."""
    needed = entry.download_gb + OVERHEAD_GB
    disk_ok = hw.disk_free_gb >= entry.download_gb + DISK_HEADROOM_GB
    gpu = gpu_budget_gb(hw)
    ram = ram_budget_gb(hw)
    if gpu >= needed:
        margin = "comfortable" if needed <= gpu * SAFETY_MARGIN else "tight"
        return Fit(entry, needed, "graphics card", "fast", margin, disk_ok)
    if ram >= needed:
        margin = "comfortable" if needed <= ram * SAFETY_MARGIN else "tight"
        p = entry.params_b
        if p <= 2:
            speed = "ok"
        elif p <= 4:
            speed = "ok" if hw.logical_cores >= 8 else "slow"
        elif p <= 9:
            speed = "slow"
        else:
            speed = "very slow"
        where = "graphics card + memory" if gpu > 0 else "memory (CPU)"
        return Fit(entry, needed, where, speed, margin, disk_ok)
    return None


def _find(catalog, tag):
    if not tag:
        return None
    wanted = tag.strip().lower()
    for entry in catalog:
        if wanted == entry.tag.lower() or wanted in [a.lower() for a in entry.aliases]:
            return entry
    return None


def advise(hw: Hardware, catalog=None, current_model=None, extra_warnings=None) -> Advice:
    catalog = sorted(catalog or DEFAULT_CATALOG, key=lambda e: e.params_b)
    warnings = list(extra_warnings or [])

    if hw.ram_total_gb <= 0:
        warnings.append("Could not read the computer's memory size, so the advice may be wrong.")
    if hw.ram_available_gb is not None and hw.ram_available_gb < 2.0:
        warnings.append("Less than 2 GB of memory is free right now. Close other programs before loading a model.")
    if hw.gpu_vram_gb is None and hw.other_gpus:
        warnings.append("Found a graphics card that is not NVIDIA (" + ", ".join(hw.other_gpus) +
                        "). JazAI cannot size its memory, so this advice assumes the model runs on the CPU.")

    fits = [f for f in (evaluate(hw, e) for e in catalog) if f]
    good = [f for f in fits if f.disk_ok and f.margin == "comfortable" and f.speed in ("fast", "ok")]
    recommended = max(good, key=lambda f: f.entry.params_b) if good else None
    if recommended is None and fits:
        usable = [f for f in fits if f.disk_ok] or fits
        recommended = min(usable, key=lambda f: f.entry.params_b)
        warnings.append("No model fits comfortably. The smallest one that fits is suggested, "
                        "and it may be slow or use most of the memory.")
    if not fits:
        warnings.append("No model in the list fits this computer's memory.")
    for f in fits:
        if not f.disk_ok:
            warnings.append(f"Not enough free disk space for {f.entry.tag} "
                            f"(needs about {f.entry.download_gb + DISK_HEADROOM_GB:.0f} GB free on {hw.disk_path}).")

    if (recommended and recommended.where != "graphics card" and hw.ram_available_gb is not None
            and hw.ram_available_gb < recommended.needed_gb):
        warnings.append(f"Only {hw.ram_available_gb:.1f} GB of memory is free right now, and "
                        f"{recommended.entry.tag} needs about {recommended.needed_gb:.1f} GB. "
                        "Close other programs before switching.")

    alternatives = sorted([f for f in fits if f is not recommended],
                          key=lambda f: f.entry.params_b, reverse=True)

    current = None
    if current_model:
        entry = _find(catalog, current_model)
        if entry is None:
            current = {"tag": current_model, "status": "unknown",
                       "message": f"{current_model} is not in the model list, so it cannot be assessed."}
        else:
            fit = evaluate(hw, entry)
            if fit is None:
                current = {"tag": entry.tag, "status": "too_large",
                           "message": f"{entry.tag} is larger than this computer can comfortably hold "
                                      "after Windows and JazAI's own services take their share of memory. "
                                      "It may load slowly, use the disk as memory, or fail to load."}
            elif fit.margin == "tight" or fit.speed in ("slow", "very slow"):
                current = {"tag": entry.tag, "status": "heavy",
                           "message": f"{entry.tag} runs on this computer but is a heavy fit "
                                      f"({fit.speed}, {fit.margin})."}
            elif recommended and recommended.entry.params_b >= entry.params_b * 1.5:
                current = {"tag": entry.tag, "status": "upgrade_possible",
                           "message": f"{entry.tag} runs well. This computer could handle "
                                      f"{recommended.entry.tag} for better answers."}
            else:
                current = {"tag": entry.tag, "status": "good_fit",
                           "message": f"{entry.tag} is a good fit for this computer."}

    return Advice(hw, recommended, alternatives, current, warnings)


# ------------------------------------------------------------------ reporting

def format_report(advice: Advice, installed=None) -> str:
    hw = advice.hardware
    lines = ["JazAI model advisor (recommendations only; nothing is downloaded or changed)", ""]
    lines.append("Your computer")
    lines.append(f"  System:   {hw.os_name}")
    lines.append(f"  CPU:      {hw.cpu_name} ({hw.logical_cores} logical cores)")
    free = f", {hw.ram_available_gb:.1f} GB free now" if hw.ram_available_gb is not None else ""
    lines.append(f"  Memory:   {hw.ram_total_gb:.1f} GB total{free}")
    if hw.gpu_name:
        lines.append(f"  Graphics: {hw.gpu_name}, {hw.gpu_vram_gb:.1f} GB video memory")
    elif hw.other_gpus:
        lines.append("  Graphics: " + ", ".join(hw.other_gpus) + " (memory size not detected)")
    else:
        lines.append("  Graphics: no supported graphics card detected")
    lines.append(f"  Disk:     {hw.disk_free_gb:.0f} GB free on {hw.disk_path}")
    lines.append("")

    def describe(f: Fit):
        tag = f.entry.tag
        marker = ""
        if installed is not None:
            marker = "  [already installed]" if tag in installed else ""
        return (f"{tag}  (about {f.entry.download_gb:.1f} GB download, runs on {f.where}, "
                f"{f.speed}, {f.margin} fit){marker}")

    if advice.recommended:
        lines.append("Recommended: " + describe(advice.recommended))
    else:
        lines.append("Recommended: none")
    if advice.alternatives:
        lines.append("Also possible:")
        for f in advice.alternatives:
            lines.append("  " + describe(f))
    if advice.current:
        lines.append("")
        lines.append("Current model: " + advice.current["message"])
    if advice.warnings:
        lines.append("")
        lines.append("Notes:")
        for w in advice.warnings:
            lines.append("  - " + w)
    lines.append("")
    lines.append("To try a model yourself: ollama pull <model name>. "
                 "Switching models from inside JazAI is not built yet.")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Recommend a local model for this computer.")
    parser.add_argument("--current", default="qwen3.5:2b", help="model JazAI uses now")
    parser.add_argument("--json", action="store_true", help="print machine-readable output")
    args = parser.parse_args(argv)

    catalog, catalog_notes = load_catalog()
    hw = detect_hardware()
    advice = advise(hw, catalog, args.current, catalog_notes)
    if args.json:
        print(json.dumps(asdict(advice), indent=2, default=str))
    else:
        print(format_report(advice, installed_models()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
