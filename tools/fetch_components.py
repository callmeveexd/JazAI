"""Downloads the pinned files the setup exe carries, for the automated installer build.

    py tools/fetch_components.py --out ../JazAI-Releases

Fetches the app release zip and the Python installers named in setup/components.lock.json and
keeps each only if its SHA-256 matches the pin. Only https downloads from python.org and from
this project's GitHub releases are allowed. (The trimmed Ollama package is built by
tools/build_ollama_cpu.py.)

    py tools/fetch_components.py --out PARTS --look-in ..\\JazAI-Releases --all

is what tools/build_installer.ps1 runs: it copies the parts it can read from the --look-in folder (a file that
OneDrive keeps only in the cloud often cannot be read) and fetches the rest. --all adds the trimmed Ollama
package. Parts with no other source are taken out of the newest published JazAI-Setup file, which carries them;
that needs PyInstaller. Every part is still checked against its own pinned checksum."""
import argparse
import hashlib
import http.client
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "setup" / "components.lock.json"
NAMES = ("app", "python", "python313")
ALLOWED = ("https://www.python.org/ftp/python/", "https://github.com/callmeveexd/JazAI/releases/download/")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(entry, out, opener=urllib.request.urlopen):
    """Download one lock entry into out and verify it. Returns the path."""
    url, name, expected = entry.get("url", ""), entry.get("file", ""), (entry.get("sha256") or "").lower()
    if not url.startswith(ALLOWED):
        raise SystemExit("Refusing to download from %s" % url)
    if not name or "/" in name or "\\" in name or not expected:
        raise SystemExit("The lock file entry for %s is incomplete." % (name or url))
    target = Path(out) / name
    if target.is_file() and sha256_file(target) == expected:
        return target
    partial = target.with_suffix(target.suffix + ".part")
    print("Downloading", url)
    with opener(url, timeout=120) as response, open(partial, "wb") as handle:
        for block in iter(lambda: response.read(1024 * 1024), b""):
            handle.write(block)
    if sha256_file(partial) != expected:
        partial.unlink()
        raise SystemExit("%s does not match its pinned checksum; refusing it." % name)
    partial.replace(target)
    return target


def readable_copy(entry, folder, out):
    """Copy a part from another folder if it is there, can be read and is the right one."""
    source, target = Path(folder) / entry["file"], Path(out) / entry["file"]
    partial = target.with_suffix(target.suffix + ".part")
    try:
        if not source.is_file():
            return None
        with open(source, "rb") as reader, open(partial, "wb") as writer:
            for block in iter(lambda: reader.read(1024 * 1024), b""):
                writer.write(block)
        if sha256_file(partial) != entry["sha256"].lower():
            print("%s does not match its pinned checksum; not used." % source)
            partial.unlink()
            return None
    except OSError as error:
        print("%s cannot be read (%s). If it is in OneDrive it is probably only in the cloud. Getting a fresh copy instead." % (source, error))
        partial.unlink(missing_ok=True)
        return None
    partial.replace(target)
    return target


def published_setup(out, opener):
    """The newest published JazAI-Setup file, checked against the checksum on its release page."""
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8-sig"), re.M)
    for version in versions[:5]:
        name = "JazAI-Setup-%s.exe" % version
        url = "%sv%s/%s" % (ALLOWED[1], version, name)
        try:
            with opener(url + ".sha256", timeout=30) as response:
                found = re.match(r"\s*([0-9a-fA-F]{64})\b", response.read(4096).decode("utf-8", "replace"))
        except urllib.error.HTTPError as error:
            if error.code == 404:       # this release has no setup file (yet)
                continue
            raise
        if found:
            return fetch({"url": url, "file": name, "sha256": found.group(1)}, out, opener)
    raise SystemExit("No published JazAI-Setup file was found.")


def take_from_setup(entries, out, opener):
    from PyInstaller.archive.readers import CArchiveReader
    setup = published_setup(out, opener)
    archive = CArchiveReader(str(setup))
    for entry in entries:
        name = entry["file"]
        data = archive.extract(name) if name in archive.toc else b""
        if hashlib.sha256(data).hexdigest() != entry["sha256"].lower():
            raise SystemExit("%s does not carry the pinned %s. Build it with: py tools\\build_ollama_cpu.py --out \"%s\"" % (setup.name, name, out))
        (Path(out) / name).write_bytes(data)


def collect(lock, out, look_in=None, opener=urllib.request.urlopen):
    """Every part the setup file carries, from the nearest place that has it. Anything still missing stops the build."""
    left = []
    for name in NAMES + ("ollama_cpu",):
        entry = lock.get(name) or {}
        if not entry.get("sha256") or not entry.get("file"):
            continue
        target = Path(out) / entry["file"]
        if target.is_file() and sha256_file(target) == entry["sha256"].lower():
            print("OK", entry["file"])
            continue
        if look_in and readable_copy(entry, look_in, out):
            print("OK", entry["file"])
            continue
        try:
            if not entry.get("url"):
                raise OSError("no download address")
            fetch(entry, out, opener)
            print("OK", entry["file"])
        except (OSError, http.client.HTTPException) as error:
            if name == "app":           # no older setup file carries this version
                raise SystemExit("Could not download %s (%s). Publish the release first, or check the internet connection." % (entry["file"], error))
            left.append(entry)
    if left:
        print("Taking %s out of the newest published setup file..." % ", ".join(entry["file"] for entry in left))
        try:
            take_from_setup(left, out, opener)
        except (OSError, http.client.HTTPException) as error:
            raise SystemExit("Could not get %s (%s). Check the internet connection and run this again." % (", ".join(e["file"] for e in left), error))
        for entry in left:
            print("OK", entry["file"])


def main(argv=None, opener=urllib.request.urlopen):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "JazAI-Releases"))
    parser.add_argument("--look-in", help="use readable, matching copies from this folder first")
    parser.add_argument("--all", action="store_true", help="also get the trimmed Ollama package")
    args = parser.parse_args(argv)
    lock = json.loads(LOCK.read_text(encoding="utf-8-sig"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.all:
        collect(lock, out, args.look_in, opener)
        return
    for name in NAMES:
        if name not in lock:
            continue
        path = fetch(lock[name], out, opener)
        print("OK", path.name)


if __name__ == "__main__":
    main()
