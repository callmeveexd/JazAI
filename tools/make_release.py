"""Builds the two files a JazAI release needs: JazAI-X.Y.Z.zip and JazAI-X.Y.Z.zip.sha256.

Run from the JazAI repository (clean, on main):  py tools/make_release.py
The version comes from the VERSION file. Files go to ../JazAI-Releases by default.
Then upload both to a new GitHub release tagged vX.Y.Z (the page or `gh release create`).
"""
import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--out", default=str(root.parent / "JazAI-Releases"))
args = parser.parse_args()

version = (root / "VERSION").read_text(encoding="utf-8-sig").strip()
if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version):
    sys.exit("VERSION must look like 1.2.3")
if subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout.strip():
    sys.exit("The repository has uncommitted changes. Commit first so the release matches GitHub.")
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
name = "JazAI-%s.zip" % version
archive = out / name
subprocess.run(["git", "archive", "--format=zip", "--prefix=JazAI-%s/" % version, "-o", str(archive), "HEAD"], cwd=root, check=True)
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
(out / (name + ".sha256")).write_text("%s  %s\n" % (digest, name), encoding="utf-8")
print("Built", archive)
print("SHA-256", digest)
print("Upload %s and %s.sha256 to a new release tagged v%s." % (name, name, version))
