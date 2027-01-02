"""Puts a few files in the top folder of a FAT32 partition inside an image file, without mounting anything.
Only what that needs: read a file, add or replace a file."""
from __future__ import annotations

import struct

END = 0x0FFFFFF8


class FatError(Exception):
    pass


def first_partition(file) -> int:
    """Where the first partition starts, in bytes. A Raspberry Pi card starts with a FAT32 one."""
    file.seek(0)
    sector = file.read(512)
    if len(sector) < 512 or sector[510:] != b"\x55\xaa" or sector[450] not in (0x0B, 0x0C):
        raise FatError("This does not look like a Raspberry Pi OS image.")
    return struct.unpack_from("<I", sector, 454)[0] * 512


def _checksum(short: bytes) -> int:
    total = 0
    for byte in short:
        total = ((total >> 1) + ((total & 1) << 7) + byte) & 255
    return total


class Fat32:
    def __init__(self, file, offset):
        self.f, self.offset = file, offset
        boot = self._read(0, 512)
        size, self.per, reserved, self.copies = struct.unpack_from("<HBHB", boot, 11)
        self.sectors_per_fat = struct.unpack_from("<I", boot, 36)[0]
        if size != 512 or not self.per or self.copies not in (1, 2) or not self.sectors_per_fat or struct.unpack_from("<H", boot, 22)[0]:
            raise FatError("The first partition of this image is not FAT32.")
        self.root = struct.unpack_from("<I", boot, 44)[0]
        self.info = struct.unpack_from("<H", boot, 48)[0]
        self.fat_at = reserved * 512
        self.data_at = self.fat_at + self.copies * self.sectors_per_fat * 512
        self.cluster = self.per * 512
        total = struct.unpack_from("<I", boot, 32)[0] * 512
        self.count = (total - self.data_at) // self.cluster
        self.fat = list(struct.unpack("<%dI" % (self.sectors_per_fat * 128), self._read(self.fat_at, self.sectors_per_fat * 512)))

    def _read(self, at, size):
        self.f.seek(self.offset + at)
        data = self.f.read(size)
        if len(data) != size:
            raise FatError("The image is cut off.")
        return data

    def _write(self, at, data):
        self.f.seek(self.offset + at)
        self.f.write(data)

    def _at(self, cluster):
        return self.data_at + (cluster - 2) * self.cluster

    def _chain(self, cluster):
        out = []
        while 2 <= cluster < self.count + 2:
            out.append(cluster)
            if len(out) > self.count:
                raise FatError("The image's file table is damaged.")
            cluster = self.fat[cluster] & 0x0FFFFFFF
        return out

    def _take(self, number):
        free = []
        for cluster in range(2, self.count + 2):
            if not self.fat[cluster] & 0x0FFFFFFF:
                free.append(cluster)
                if len(free) == number:
                    break
        if len(free) < number:
            raise FatError("There is no room left on the card's start partition.")
        for here, after in zip(free, free[1:] + [0x0FFFFFFF]):
            self.fat[here] = (self.fat[here] & 0xF0000000) | after
        return free

    def _folder(self):
        return bytearray(b"".join(self._read(self._at(c), self.cluster) for c in self._chain(self.root)))

    def _entries(self, folder):
        """(name, first slot, last slot, first cluster, size) of every file."""
        long, start = "", None
        for slot in range(0, len(folder), 32):
            entry = folder[slot:slot + 32]
            if entry[0] == 0:
                return
            if entry[0] == 0xE5:
                long, start = "", None
            elif entry[11] == 0x0F:
                if start is None or entry[0] & 0x40:
                    long, start = "", slot
                long = (entry[1:11] + entry[14:26] + entry[28:32]).decode("utf-16-le", "replace").split("\0")[0].rstrip("\uffff") + long
            else:
                base, ext = entry[:8].decode("latin-1").rstrip(), entry[8:11].decode("latin-1").rstrip()
                short = base + ("." + ext if ext else "")
                if not entry[11] & 0x08:
                    high, low, size = struct.unpack_from("<H", entry, 20)[0], *struct.unpack_from("<HI", entry, 26)
                    yield long or short, slot if start is None else start, slot, high << 16 | low, size, bytes(entry[:11])
                long, start = "", None

    def read(self, name):
        """The file's bytes, or None."""
        for found, _a, _b, cluster, size, _short in self._entries(self._folder()):
            if found.lower() == name.lower():
                return b"".join(self._read(self._at(c), self.cluster) for c in self._chain(cluster))[:size]
        return None

    def put(self, name, data):
        """Adds the file, or replaces it."""
        folder = self._folder()
        taken = set()
        for found, first, last, cluster, _size, short in list(self._entries(folder)):
            if found.lower() == name.lower():
                for c in self._chain(cluster):
                    self.fat[c] &= 0xF0000000
                for slot in range(first, last + 32, 32):
                    folder[slot] = 0xE5
            else:
                taken.add(short)
        clusters = self._take(-(-len(data) // self.cluster)) if data else []
        for i, cluster in enumerate(clusters):
            self._write(self._at(cluster), data[i * self.cluster:(i + 1) * self.cluster].ljust(self.cluster, b"\0"))
        for n in range(1, 1000):
            short = (("JZ%05d~" % n)[:8] + "   ").encode()
            if short not in taken:
                break
        wide = name.encode("utf-16-le")
        wide += b"\0\0" if len(wide) % 26 else b""
        parts = [wide[i:i + 26].ljust(26, b"\xff") for i in range(0, len(wide), 26)]
        new = b""
        for number in range(len(parts), 0, -1):
            part = parts[number - 1]
            new += (bytes([number | (0x40 if number == len(parts) else 0)]) + part[:10] + b"\x0f\0" + bytes([_checksum(short)])
                    + part[10:22] + b"\0\0" + part[22:])
        first = clusters[0] if clusters else 0
        day = (2026 - 1980) << 9 | 1 << 5 | 1
        new += short + b"\x20\0\0" + struct.pack("<HHHHHHHI", 0, day, day, first >> 16, 0, day, first & 0xFFFF, len(data))
        self._place(folder, new)

    def _place(self, folder, new):
        run, size = 0, len(new)
        for slot in range(0, len(folder), 32):
            if folder[slot] == 0:
                at = slot - run
                break
            run = run + 32 if folder[slot] == 0xE5 else 0
            if run >= size:
                at = slot + 32 - size
                break
        else:
            at = len(folder) - run
        while at + size > len(folder):
            last = self._chain(self.root)[-1]
            more = self._take(1)[0]
            self.fat[last] = (self.fat[last] & 0xF0000000) | more
            folder.extend(bytes(self.cluster))
        folder[at:at + size] = new
        for i, cluster in enumerate(self._chain(self.root)):
            self._write(self._at(cluster), folder[i * self.cluster:(i + 1) * self.cluster])

    def save(self):
        """Writes the file tables. Nothing counts until this is done."""
        table = struct.pack("<%dI" % len(self.fat), *self.fat)
        for copy in range(self.copies):
            self._write(self.fat_at + copy * self.sectors_per_fat * 512, table)
        if self.info not in (0, 0xFFFF):
            sector = bytearray(self._read(self.info * 512, 512))
            if sector[:4] == b"RRaA":
                free = sum(1 for c in range(2, self.count + 2) if not self.fat[c] & 0x0FFFFFFF)
                struct.pack_into("<II", sector, 488, free, 0xFFFFFFFF)
                self._write(self.info * 512, sector)
        self.f.flush()
