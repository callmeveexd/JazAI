"""Finds memory cards and writes an image to one. Everything on the card is erased, so only removable disks are ever
offered, never the one Windows runs from, and the card is looked up again right before the first byte is written."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from jazai_imager.image import CHUNK, Stopped, _nothing

SMALLEST, LARGEST = 7 * 1000 ** 3, 2100 * 1000 ** 3
BIG = 300 * 1000 ** 3                 # more likely somebody's backup drive than a card for a Pi
HEAD = 1024 * 1024                    # the partition table and everything before the first partition
_LIST = (
    "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "ConvertTo-Json -Compress @(Get-Disk | ForEach-Object { [pscustomobject]@{ number=$_.Number; name=[string]$_.FriendlyName; "
    "serial=[string]$_.SerialNumber; size=[int64]$_.Size; bus=[string]$_.BusType; boot=[bool]$_.IsBoot; system=[bool]$_.IsSystem; "
    "locked=[bool]$_.IsReadOnly; letters=[string](@(Get-Partition -DiskNumber $_.Number -ErrorAction SilentlyContinue | "
    "Where-Object DriveLetter | ForEach-Object DriveLetter) -join '') } })")


@dataclass(frozen=True)
class Disk:
    path: str
    name: str
    size: int
    serial: str = ""
    letters: str = ""
    number: int = -1

    def label(self):
        letters = ", ".join(letter + ":" for letter in self.letters)
        return "%s, %.0f GB%s" % (self.name.strip() or "Memory card", self.size / 1e9, " (%s)" % letters if letters else "")


def _letters_in_use():
    places = [os.environ.get("SystemDrive", "C:"), str(Path.home()), sys.executable, os.environ.get("LOCALAPPDATA", ""), os.environ.get("OneDrive", "")]
    return {p[0].upper() for p in places if len(p) > 1 and p[1] == ":"}


def choose(rows, in_use=frozenset()) -> list:
    """The disks that may be offered."""
    out = []
    for row in rows if isinstance(rows, list) else [rows]:
        if not isinstance(row, dict) or row.get("bus") not in ("USB", "SD", "MMC"):
            continue
        letters = str(row.get("letters") or "").upper()
        # Missing facts count as "no": a disk that Windows does not describe fully is left alone.
        if row.get("boot") is not False or row.get("system") is not False or row.get("locked") is not False or set(letters) & set(in_use):
            continue
        if not isinstance(row.get("number"), int) or not SMALLEST <= int(row.get("size") or 0) <= LARGEST:
            continue
        out.append(Disk(r"\\.\PhysicalDrive%d" % row["number"], str(row.get("name") or ""), int(row["size"]),
                        str(row.get("serial") or "").strip(), letters, row["number"]))
    return out


def find(run=subprocess.run) -> list:
    if sys.platform != "win32":
        return []                     # elsewhere: save the image as a file and use your system's own writer
    answer = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _LIST], capture_output=True, encoding="utf-8", errors="replace",
                 timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if answer.returncode:
        raise OSError("Windows did not list its disks: %s" % (answer.stderr or "").strip()[:300])
    return choose(json.loads(answer.stdout or "[]"), _letters_in_use())


class _Windows:
    """Takes the card's drive letters away from Windows while it is written."""
    LOCK, DISMOUNT, REFRESH = 0x90018, 0x90020, 0x70140

    def __init__(self, disk):
        self.disk, self.handles = disk, []
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateFileW.restype = ctypes.c_void_p
        self.k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        self.k.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                           ctypes.c_void_p, ctypes.c_void_p]
        self.k.CloseHandle.argtypes = [ctypes.c_void_p]

    def _open(self, path):
        handle = self.k.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            raise OSError("Windows did not open %s (error %d). Was the Imager started as administrator?" % (path, ctypes.get_last_error()))
        return handle

    def _control(self, handle, code):
        got = ctypes.c_uint32()
        return bool(self.k.DeviceIoControl(handle, code, None, 0, None, 0, ctypes.byref(got), None))

    def __enter__(self):
        try:
            for letter in self.disk.letters:
                handle = self._open("\\\\.\\%s:" % letter)
                self.handles.append(handle)
                if not self._control(handle, self.LOCK):
                    raise OSError("Drive %s: is in use. Close Explorer windows and programs that use the card, then try again." % letter)
                self._control(handle, self.DISMOUNT)
        except BaseException:
            self.__exit__()
            raise
        return self

    def refresh(self):
        handle = self._open(self.disk.path)
        self._control(handle, self.REFRESH)
        self.k.CloseHandle(handle)

    def __exit__(self, *_):
        for handle in self.handles:
            self.k.CloseHandle(handle)
        self.handles = []


class _Plain:
    """For a file as the target (tests, and nothing else)."""
    def __init__(self, disk):
        pass

    def __enter__(self):
        return self

    def refresh(self):
        pass

    def __exit__(self, *_):
        pass


def _full_write(file, data):
    view = memoryview(data)
    while view:
        view = view[file.write(view):]


def _full_read(file, size):
    out = bytearray()
    while len(out) < size:
        block = file.read(size - len(out))
        if not block:
            break
        out += block
    return bytes(out)


def write(image, disk, progress=_nothing, stopped=lambda: False, look=find, hold=None):
    """Writes the image and reads it back. The partition table goes on last: until everything else is right the card looks
    empty, so Windows does not start using it halfway and a card that was stopped does not pass for a finished one."""
    now = [d for d in look() if d.path == disk.path]
    if now != [disk]:
        raise OSError("The card changed since you chose it. Choose it again.")
    total = os.path.getsize(image)
    if total > disk.size:
        raise OSError("This card is too small: it needs at least %.0f GB." % (total / 1e9 + 1))
    hold = hold or (_Windows if sys.platform == "win32" else _Plain)
    with hold(disk) as held, open(image, "rb") as source, open(disk.path, "r+b", buffering=0) as card:
        head = source.read(HEAD)
        _full_write(card, bytes(HEAD))
        held.refresh()
        wanted, done = hashlib.sha256(), HEAD
        while block := source.read(CHUNK):
            if stopped():
                raise Stopped()
            wanted.update(block)
            _full_write(card, block)
            done += len(block)
            progress("Writing the card", done, total)
        os.fsync(card.fileno())
        card.seek(HEAD)
        got, done = hashlib.sha256(), HEAD
        while done < total:
            if stopped():
                raise Stopped()
            block = _full_read(card, min(CHUNK, total - done))
            if not block:
                break
            got.update(block)
            done += len(block)
            progress("Checking the card", done, total)
        if got.digest() != wanted.digest():
            raise OSError("The card did not keep what was written to it. Try another card or another reader.")
        card.seek(0)
        _full_write(card, head)
        os.fsync(card.fileno())
        card.seek(0)
        if _full_read(card, len(head)) != head:
            raise OSError("The start of the card could not be written. Try another card or another reader.")
        held.refresh()
