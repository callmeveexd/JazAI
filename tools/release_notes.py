"""Prints the CHANGELOG.md section for one release, for pasting into the GitHub release page.

    py tools/release_notes.py 0.1.9
"""
import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def section(text, version):
    """The body under '## [version]' (up to the next '## ['), or None."""
    pattern = re.compile(r"^## \[%s\][^\n]*\n(.*?)(?=^## \[|\Z)" % re.escape(version), re.S | re.M)
    match = pattern.search(text)
    return match.group(1).strip() if match else None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        sys.exit("usage: py tools/release_notes.py <version>")
    body = section(CHANGELOG.read_text(encoding="utf-8-sig"), argv[0].lstrip("v"))
    if not body:
        sys.exit("CHANGELOG.md has no section for %s." % argv[0])
    print(body)


if __name__ == "__main__":
    main()
