"""Builds JazAI's own small Ollama package (CPU only) and pins it in setup/components.lock.json.

    py tools/build_ollama_cpu.py              (downloads the official Windows zip once, about 1.8 GB)
    py tools/build_ollama_cpu.py --zip PATH   (use a copy you already downloaded)

The official standalone zip is mostly NVIDIA CUDA libraries. JazAI runs on the CPU, so this keeps
ollama.exe and the CPU libraries (the right one for each processor is picked at run time) and
drops the CUDA, ROCm and Vulkan folders. Ollama is MIT licensed; its licence is added to the package.

Output: ../JazAI-Releases/JazAI-Ollama-CPU-<version>.zip. Then build the installer (tools/build_installer.ps1)
and it carries this package inside the one setup file.
"""
import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "setup" / "components.lock.json"
OFFICIAL_URL = "https://github.com/ollama/ollama/releases/download/v%s/ollama-windows-amd64.zip"
LICENSE_URL = "https://raw.githubusercontent.com/ollama/ollama/v%s/LICENSE"
DROP_PREFIXES = ("lib/ollama/cuda", "lib/ollama/rocm", "lib/ollama/vulkan/", "lib/ollama/mlx")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
NOTE = """This is the Ollama %s Windows build used by JazAI, with the NVIDIA (CUDA), AMD (ROCm) and Vulkan
graphics libraries removed because JazAI runs on the CPU. Everything else is unchanged.
Ollama is MIT licensed (OLLAMA_LICENSE.txt). Source and official builds: https://github.com/ollama/ollama
"""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def keep(name):
    lowered = name.lower()
    return not any(lowered.startswith(prefix) for prefix in DROP_PREFIXES)


def strip(source, destination, version, license_text):
    """Write the CPU-only copy of the official zip. Returns the list of file names kept."""
    with zipfile.ZipFile(source) as zin:
        names = [i.filename for i in zin.infolist() if not i.is_dir() and keep(i.filename)]
        if "ollama.exe" not in names:
            raise SystemExit("ollama.exe is not in %s; this is not the Ollama Windows zip." % source)
        if not any(n.startswith("lib/ollama/ggml-cpu-") for n in names):
            raise SystemExit("No CPU libraries found in %s; the layout may have changed." % source)
        if any("cuda" in n.lower() for n in names):
            raise SystemExit("CUDA files are still present after stripping; refusing to continue.")
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
            for name in sorted(names):
                info = zipfile.ZipInfo(name, FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zout.writestr(info, zin.read(name))
            for name, text in (("OLLAMA_LICENSE.txt", license_text), ("README-JAZAI.txt", NOTE % version)):
                info = zipfile.ZipInfo(name, FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zout.writestr(info, text.encode("utf-8"))
    return names


def download(url, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    print("Downloading %s" % url)
    with urllib.request.urlopen(url, timeout=60) as response, open(partial, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = response.read(1024 * 1024)
            if not block:
                break
            out.write(block)
            done += len(block)
            if total and done % (64 << 20) < (1 << 20):
                print("  %d%%" % (done * 100 // total))
    partial.replace(target)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", help="an already downloaded ollama-windows-amd64.zip")
    parser.add_argument("--out", default=str(ROOT.parent / "JazAI-Releases"))
    parser.add_argument("--no-lock", action="store_true", help="do not change components.lock.json")
    args = parser.parse_args(argv)

    lock = json.loads(LOCK.read_text(encoding="utf-8-sig"))
    version = lock["ollama"]["version"]
    out = Path(args.out)
    source = Path(args.zip) if args.zip else out / "_cache" / ("ollama-windows-amd64-%s.zip" % version)
    if not source.is_file():
        download(OFFICIAL_URL % version, source)
    official = sha256_file(source)
    pinned = (lock.get("ollama_cpu") or {}).get("official_sha256")
    if pinned and pinned.lower() != official:
        sys.exit("The official zip does not match the pinned checksum (%s). Not used." % official)
    print("Official zip SHA-256 %s" % official)

    with urllib.request.urlopen(LICENSE_URL % version, timeout=30) as response:
        license_text = response.read().decode("utf-8")
    if "MIT License" not in license_text[:200]:
        sys.exit("Unexpected Ollama licence text; not packaging.")

    name = "JazAI-Ollama-CPU-%s.zip" % version
    target = out / name
    names = strip(source, target, version, license_text)
    digest = sha256_file(target)
    print("Kept %d files. %s is %.1f MB, SHA-256 %s" % (len(names), name, target.stat().st_size / 1048576, digest))

    if not args.no_lock:
        lock["ollama_cpu"] = {"version": version, "file": name, "sha256": digest, "size": target.stat().st_size,
                              "official_sha256": official, "source": OFFICIAL_URL % version,
                              "note": "Official Windows zip without the CUDA, ROCm and Vulkan folders."}
        LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        print("Pinned it in setup/components.lock.json")


if __name__ == "__main__":
    main()
