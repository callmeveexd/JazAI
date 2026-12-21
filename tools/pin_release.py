"""Pins the installer to a finished release: py tools/pin_release.py 0.1.4
Reads ../JazAI-Releases/JazAI-<version>.zip and its .sha256 (made by make_release.py) and
rewrites the "app" block in setup/components.lock.json. Run it, then build the installer."""
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
version = sys.argv[1] if len(sys.argv) > 1 else sys.exit("usage: py tools/pin_release.py 0.1.4")
if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version):
    sys.exit("version must look like 0.1.4")
name = "JazAI-%s.zip" % version
sha_file = root.parent / "JazAI-Releases" / (name + ".sha256")
found = re.match(r"\s*([0-9a-fA-F]{64})\b", sha_file.read_text(encoding="utf-8")) if sha_file.is_file() else None
if not found:
    sys.exit("Could not read %s. Run tools/make_release.py first." % sha_file)
lock_path = root / "setup" / "components.lock.json"
lock = json.loads(lock_path.read_text(encoding="utf-8-sig"))
lock["app"].update({
    "version": version, "file": name, "sha256": found.group(1).lower(),
    "url": "https://github.com/%s/releases/download/v%s/%s" % (lock["app"]["repo"], version, name),
})
lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
print("Pinned the installer to JazAI", version, found.group(1)[:12] + "...")
