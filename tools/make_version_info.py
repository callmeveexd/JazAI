"""Writes the Windows version resource for the setup exe (product name and version).

    py tools/make_version_info.py 0.1.10 version-info.txt

Used by tools/build_installer.ps1 (PyInstaller --version-file). Code-signing services that
certify open source projects require the product name to be the project name and the
product version to match the release."""
import re
import sys
from pathlib import Path

PRODUCT = "JazAI"
TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({a}, {b}, {c}, 0),
    prodvers=({a}, {b}, {c}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', 'JazAI open source project'),
         StringStruct('FileDescription', 'JazAI Setup'),
         StringStruct('FileVersion', '{a}.{b}.{c}.0'),
         StringStruct('InternalName', 'JazAI-Setup'),
         StringStruct('LegalCopyright', 'MIT License'),
         StringStruct('OriginalFilename', 'JazAI-Setup-{a}.{b}.{c}.exe'),
         StringStruct('ProductName', '{product}'),
         StringStruct('ProductVersion', '{a}.{b}.{c}')])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def render(version):
    match = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", version or "")
    if not match:
        raise ValueError("version must look like 0.1.10")
    a, b, c = match.groups()
    return TEMPLATE.format(a=int(a), b=int(b), c=int(c), product=PRODUCT)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        sys.exit("usage: py tools/make_version_info.py <version> <output file>")
    try:
        text = render(argv[0])
    except ValueError as error:
        sys.exit(str(error))
    Path(argv[1]).write_text(text, encoding="utf-8")
    print("Wrote", argv[1])


if __name__ == "__main__":
    main()
