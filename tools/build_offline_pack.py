"""Builds what the one-file installer needs to install JazAI with no downloads except the voice models.

    py tools/build_offline_pack.py

Run it on your Windows PC, once per JazAI release (it needs internet and, for the model, the model already pulled with Ollama).
It does four things:
  1. Fetches the Python 3.14 and 3.13 installers into ../JazAI-Releases and pins them in setup/components.lock.json.
     (3.13 is new: it has no vendor checksum list, so the first download is trusted and its SHA-256 is printed. Compare it
     with the file on python.org if you like.)
  2. Downloads the Python packages JazAI needs (main app: Python 3.14; voice: Python 3.13) into a wheels folder.
  3. Copies the AI model from Ollama's model folder, splitting files larger than 1.8 GB into .partNN pieces.
  4. Writes MANIFEST.json with a SHA-256 for every wheel. The installer checks it before using the pack.
Result: ../JazAI-Releases/JazAI-Offline-Pack. Put that folder next to JazAI-Setup-X.Y.Z.exe and it is used automatically.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "setup" / "components.lock.json"
PART = 1800 * 1024 * 1024


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, target):
    print("Downloading %s" % url)
    partial = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as response, open(partial, "wb") as out:
        shutil.copyfileobj(response, out, 1024 * 1024)
    partial.replace(target)


def latest_python_313():
    with urllib.request.urlopen("https://www.python.org/ftp/python/", timeout=30) as response:
        listing = response.read().decode("utf-8", "replace")
    versions = sorted({(3, 13, int(m.group(1))) for m in re.finditer(r'href="3\.13\.(\d+)/"', listing)}, reverse=True)
    for major, minor, patch in versions:
        version = "%d.%d.%d" % (major, minor, patch)
        url = "https://www.python.org/ftp/python/%s/python-%s-amd64.exe" % (version, version)
        try:
            request = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(request, timeout=30):
                return version, url
        except OSError:
            continue
    sys.exit("Could not find a Python 3.13 installer on python.org.")


def step_python(lock, releases):
    entry = lock["python"]
    target = releases / entry["file"]
    if not target.is_file():
        download(entry["url"], target)
    if sha256_file(target).lower() != entry["sha256"].lower():
        sys.exit("%s does not match the checksum pinned for Python %s." % (target.name, entry["version"]))
    print("Python %s installer OK" % entry["version"])
    pinned = lock.get("python313") or {}
    if pinned.get("sha256") and (releases / pinned["file"]).is_file() and sha256_file(releases / pinned["file"]).lower() == pinned["sha256"].lower():
        print("Python %s installer OK" % pinned["version"])
        return
    version, url = latest_python_313()
    name = "python-%s-amd64.exe" % version
    target = releases / name
    download(url, target)
    digest = sha256_file(target)
    print("Python %s installer SHA-256 %s (compare with python.org if you like)" % (version, digest))
    lock["python313"] = {"version": version, "url": url, "file": name, "sha256": digest}


def pip_download(version, requirements, destination):
    destination.mkdir(parents=True, exist_ok=True)
    command = ["py", "-" + version, "-m", "pip", "download", "--disable-pip-version-check", "-r", str(requirements), "-d", str(destination)]
    print("> " + " ".join(command))
    if subprocess.run(command).returncode != 0:
        sys.exit("pip could not download the packages for Python %s. Is Python %s installed (py -%s)?" % (version, version, version))


def copy_model(tag, pack):
    if "/" in tag:
        print("Model %s is not a library model; not copied." % tag)
        return
    name, _, variant = tag.partition(":")
    models = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
    manifest_rel = Path("manifests") / "registry.ollama.ai" / "library" / name / (variant or "latest")
    manifest = models / manifest_rel
    if not manifest.is_file():
        sys.exit("Model %s is not in %s. Run:  ollama pull %s   and try again." % (tag, models, tag))
    data = json.loads(manifest.read_text(encoding="utf-8"))
    digests = [data["config"]["digest"]] + [layer["digest"] for layer in data["layers"]]
    out = pack / "models"
    (out / "blobs").mkdir(parents=True, exist_ok=True)
    (out / manifest_rel).parent.mkdir(parents=True, exist_ok=True)
    for digest in digests:
        blob = "sha256-" + digest.split(":")[1]
        source = models / "blobs" / blob
        if not source.is_file():
            sys.exit("Ollama is missing %s; run ollama pull %s again." % (blob, tag))
        if sha256_file(source) != digest.split(":")[1]:
            sys.exit("%s does not match its checksum; run ollama pull %s again." % (blob, tag))
        size = source.stat().st_size
        print("Copying %s (%d MB)" % (blob[:19], size >> 20))
        if size <= PART:
            shutil.copyfile(source, out / "blobs" / blob)
            continue
        with open(source, "rb") as reader:
            number = 1
            while True:
                chunk = reader.read(PART)
                if not chunk:
                    break
                (out / "blobs" / ("%s.part%02d" % (blob, number))).write_bytes(chunk)
                number += 1
    shutil.copyfile(manifest, out / manifest_rel)


def write_manifest(pack):
    files = {}
    for sub in ("wheels", "voice-wheels"):
        for path in sorted((pack / sub).rglob("*")):
            if path.is_file():
                files[path.relative_to(pack).as_posix()] = sha256_file(path)
    (pack / "MANIFEST.json").write_text(json.dumps({"version": 1, "files": files}, indent=1) + "\n", encoding="utf-8")
    return len(files)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--releases", default=str(ROOT.parent / "JazAI-Releases"))
    parser.add_argument("--no-model", action="store_true")
    parser.add_argument("--no-wheels", action="store_true")
    args = parser.parse_args(argv)
    releases = Path(args.releases)
    releases.mkdir(parents=True, exist_ok=True)
    pack = releases / "JazAI-Offline-Pack"
    lock = json.loads(LOCK.read_text(encoding="utf-8-sig"))

    step_python(lock, releases)
    LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")

    if not args.no_wheels:
        shutil.rmtree(pack / "wheels", ignore_errors=True)
        shutil.rmtree(pack / "voice-wheels", ignore_errors=True)
        pip_download("3.14", ROOT / "requirements.txt", pack / "wheels")
        voice = ROOT / "voice" / "requirements.txt"
        if voice.is_file():
            pip_download("3.13", voice, pack / "voice-wheels")
    if not args.no_model:
        shutil.rmtree(pack / "models", ignore_errors=True)
        copy_model(lock["model"]["default"], pack)
    count = write_manifest(pack)
    total = sum(p.stat().st_size for p in pack.rglob("*") if p.is_file())
    print("\nOffline pack: %s  (%d checked files, %.2f GB)" % (pack, count, total / 1024 ** 3))
    print("Next: build the installer (tools\\build_installer.ps1) and keep the folder %s next to the setup exe." % pack.name)


if __name__ == "__main__":
    main()
