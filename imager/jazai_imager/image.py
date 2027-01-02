"""Gets the official Raspberry Pi OS Lite, checks it, and makes a Raz image from it."""
from __future__ import annotations

import hashlib
import lzma
import os
import shutil
from pathlib import Path

import requests

from jazai_imager import fat32

OS_NAME = "Raspberry Pi OS Lite (64-bit), 24 December 2026"
OS_URL = ("https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24/"
          "2026-12-24-raspios-trixie-arm64-lite.img.xz")
OS_SHA256 = "32c714792587ada27dc9fb56fce9fe6f5232705d2321635ee6866078427e8e34"
CHUNK = 4 * 1024 * 1024
ROOM = 4 * 1000 ** 3


class Stopped(Exception):
    """You pressed Stop."""


def _nothing(_what, _done, _total):
    pass


def sha256_of(path, progress=_nothing, stopped=lambda: False):
    digest, done, total = hashlib.sha256(), 0, os.path.getsize(path)
    with open(path, "rb") as file:
        while block := file.read(CHUNK):
            if stopped():
                raise Stopped()
            digest.update(block)
            done += len(block)
            progress("Checking the download", done, total)
    return digest.hexdigest()


def download(folder, progress=_nothing, stopped=lambda: False, url=OS_URL, sha256=OS_SHA256, get=requests.get) -> Path:
    """The image file, from the folder when it was fetched before. A file that is not exactly the known one is not used."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / url.rsplit("/", 1)[1]
    if target.is_file():
        if sha256_of(target, progress, stopped) == sha256:
            return target
        target.unlink()
    part = target.with_suffix(".part")
    with get(url, stream=True, timeout=60) as answer:
        answer.raise_for_status()
        total, done = int(answer.headers.get("Content-Length") or 0), 0
        with open(part, "wb") as file:
            for block in answer.iter_content(1 << 20):
                if stopped():
                    raise Stopped()
                file.write(block)
                done += len(block)
                progress("Downloading " + OS_NAME, done, total)
    if sha256_of(part, progress, stopped) != sha256:
        part.unlink()
        raise ValueError("The download is not the file Raspberry Pi published, so it was deleted. Try again.")
    part.replace(target)
    return target


def make(source, target, files, progress=_nothing, stopped=lambda: False):
    """Unpacks `source` (.img or .img.xz) to `target` and puts `files` on its start partition."""
    source, target = Path(source), Path(target)
    if shutil.disk_usage(target.parent).free < ROOM:
        raise OSError("There must be 4 GB free on the drive of %s." % target.parent)
    total = source.stat().st_size
    try:
        with open(source, "rb") as raw, open(target, "w+b") as out:
            file = lzma.open(raw) if source.suffix == ".xz" else raw
            while block := file.read(CHUNK):
                if stopped():
                    raise Stopped()
                out.write(block)
                progress("Unpacking", raw.tell(), total)
            if out.tell() % 512:
                out.write(bytes(512 - out.tell() % 512))
            progress("Adding your choices", 0, 0)
            disk = fat32.Fat32(out, fat32.first_partition(out))
            old = disk.read("user-data")
            if old is None:
                raise ValueError("This image does not set itself up on its first start. Use Raspberry Pi OS Lite (64-bit) "
                                 "from November 2025 or later.")
            for name, data in files.items():
                disk.put(name, data)
            disk.save()
    except lzma.LZMAError as error:
        target.unlink(missing_ok=True)
        raise ValueError("The image file is damaged: %s" % error) from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target
