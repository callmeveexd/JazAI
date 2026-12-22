"""Downloads the pinned files the setup exe carries, for the automated installer build.

    py tools/fetch_components.py --out ../JazAI-Releases

Fetches the app release zip and the Python installers named in setup/components.lock.json and
keeps each only if its SHA-256 matches the pin. Only https downloads from python.org and from
this project's GitHub releases are allowed. (The trimmed Ollama package is built by
tools/build_ollama_cpu.py.)"""
import argparse
import hashlib
import json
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


def main(argv=None, opener=urllib.request.urlopen):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "JazAI-Releases"))
    args = parser.parse_args(argv)
    lock = json.loads(LOCK.read_text(encoding="utf-8-sig"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        if name not in lock:
            continue
        path = fetch(lock[name], out, opener)
        print("OK", path.name)


if __name__ == "__main__":
    main()
