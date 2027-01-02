"""The JazAI Imager: what goes on a card, putting it into an image, which disks it may touch, and setting up boards."""
import io
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "imager"))

from jazai_imager import boards, card, crypt512, disks, fat32, image, pairing, places  # noqa: E402

MB = 1024 * 1024


def raz(**changes):
    values = dict(user="vee", password="long enough", wifi_name='Caf\u00e9 "5G"', wifi_password="secret123")
    return card.Raz(**dict(values, **changes))


def small_fat32(size=40 * MB, files=(("user-data", b"#cloud-config\n"), ("config.txt", b"x" * 3000))):
    """A FAT32 partition of 512 byte clusters made by hand, behind a partition table: what a Pi image starts with."""
    start, sectors, per_fat = 8192, size // 512, 640
    f = io.BytesIO(bytes(start * 512 + size))
    table = bytearray(512)
    table[450] = 0x0C
    struct.pack_into("<II", table, 454, start, sectors)
    table[510:] = b"\x55\xaa"
    f.write(table)
    boot = bytearray(512)
    struct.pack_into("<HBHB", boot, 11, 512, 1, 32, 2)
    struct.pack_into("<II", boot, 32, sectors, per_fat)
    struct.pack_into("<IH", boot, 44, 2, 1)
    f.seek(start * 512)
    f.write(boot)
    f.write(b"RRaA" + bytes(508))
    for copy in range(2):
        f.seek((start + 32 + copy * per_fat) * 512)
        f.write(struct.pack("<III", 0x0FFFFFF8, 0x0FFFFFFF, 0x0FFFFFFF))
    fat = fat32.Fat32(f, start * 512)
    for name, data in files:
        fat.put(name, data)
    fat.save()
    return f


class Card(unittest.TestCase):
    def test_password_form_is_the_one_linux_uses(self):
        # both from "openssl passwd -6"
        self.assertEqual(crypt512.crypt("Hello world!", "saltstring"),
                         "$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJuesI68u4OTLiBFdcbYEdFCoEOfaS35inz1")
        self.assertEqual(crypt512.crypt("hunter2 \u00dcn\u00ef", "abcdefgh"),
                         "$6$abcdefgh$O.IvjuBfJWaXBH0xQEs.dVEYAj6BjZ5EBmc1v1Z04Vb/WWVuKnTDTH/eDOwesCt.JZdGTEt8k.mtTLFnQhW801")

    def test_no_password_is_written_as_typed(self):
        made = card.files(raz(), "t" * 43, "w" * 16)
        self.assertEqual(set(made), {"user-data", "network-config", "jazai-raz.json", "jazai-raz.tgz", "jazai-raz-firstboot.sh"})
        for data in made.values():
            self.assertNotIn(b"long enough", data)
            self.assertNotIn(b"secret123", data)
        self.assertIn(card.wifi_key('Caf\u00e9 "5G"', "secret123").encode(), made["network-config"])

    def test_wifi_key(self):                       # from the Wi-Fi standard's own examples
        self.assertEqual(card.wifi_key("IEEE", "password"), "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e")

    def test_choices_decide_what_is_on_the_card(self):
        made = card.files(raz(uses=["jobs", "face"], links=["usb", "bluetooth"]))
        setup = json.loads(made["jazai-raz.json"])
        self.assertEqual((setup["uses"], setup["links"], setup["user"]), (["jobs"], ["usb"], "vee"))
        self.assertNotIn("pc_token", setup)
        self.assertIn(b"enable_usb_gadget: true", made["user-data"])
        self.assertNotIn(b"wifis", made["network-config"])
        self.assertNotIn(b"enable_usb_gadget", card.files(raz())["user-data"])

    def test_what_is_wrong_is_said(self):
        for changes in ({"user": "root"}, {"user": "Vee"}, {"user": "a b"}, {"password": "short"}, {"uses": ["face"]}, {"links": []},
                        {"wifi_name": ""}, {"wifi_password": "1234567"}, {"country": "USA"}, {"wifi_name": "a\nb"}, {"hostname": "-x"}):
            self.assertTrue(card.problems(raz(**changes)), changes)
        self.assertEqual(card.problems(raz()), [])
        self.assertEqual(card.problems(raz(links=["ethernet"], wifi_name="", wifi_password="")), [])

    def test_raz_itself_is_packed_ready_to_run(self):
        with tarfile.open(fileobj=io.BytesIO(card.payload())) as tar:
            names = tar.getnames()
            self.assertNotIn(b"\r", tar.extractfile("raz/setup.sh").read())
        for needed in ("raz/jazai_raz/link.py", "raz/jazai_raz/purpose.py", "src/app/core/companion.py", "src/app/core/helper_link.py"):
            self.assertIn(needed, names)
        self.assertFalse([n for n in names if "__pycache__" in n])

    def test_yaml_reads_back(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        net = yaml.safe_load(card.network_config(raz(wifi_name='x: "#\\ \U0001f600')))
        self.assertEqual(list(net["network"]["wifis"]["wlan0"]["access-points"]), ['x: "#\\ \U0001f600'])
        user = yaml.safe_load(card.user_data(raz(links=["usb"])))
        self.assertEqual((user["users"][0]["name"], user["rpi"]), ("vee", {"enable_usb_gadget": True}))


class Fat(unittest.TestCase):
    def test_add_replace_and_read_back(self):
        f = small_fat32()
        fat = fat32.Fat32(f, fat32.first_partition(f))
        big = os.urandom(300000)
        fat.put("jazai-raz-firstboot.sh", b"one")
        fat.put("jazai-raz.tgz", big)
        fat.put("jazai-raz-firstboot.sh", b"two, longer" * 200)
        fat.put("empty", b"")
        fat.save()
        fat = fat32.Fat32(f, fat32.first_partition(f))
        self.assertEqual(fat.read("jazai-raz.tgz"), big)
        self.assertEqual(fat.read("JAZAI-RAZ-firstboot.sh"), b"two, longer" * 200)
        self.assertEqual((fat.read("empty"), fat.read("config.txt"), fat.read("nothing")), (b"", b"x" * 3000, None))

    def test_a_full_partition_is_reported(self):
        f = small_fat32()
        with self.assertRaises(fat32.FatError):
            fat32.Fat32(f, fat32.first_partition(f)).put("big", bytes(45 * MB))

    def test_other_files_are_refused(self):
        for data in (b"", b"PK" * 400, bytes(512)):
            with self.assertRaises(fat32.FatError):
                fat32.first_partition(io.BytesIO(data))


class Image(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        space = mock.patch.object(image.shutil, "disk_usage", return_value=SimpleNamespace(free=10 ** 11))
        space.start()
        self.addCleanup(space.stop)

    def made(self):
        source = self.folder / "os.img.xz"
        source.write_bytes(lzma.compress(small_fat32().getvalue(), preset=0))
        return image.make(source, self.folder / "raz.img", card.files(raz(), "t" * 43))

    def test_from_the_download_to_a_checked_card(self):
        made = self.made()
        with open(made, "rb") as f:
            self.assertIn(b"vee", fat32.Fat32(f, fat32.first_partition(f)).read("user-data"))
        target = self.folder / "card"
        target.write_bytes(b"old" * 20 * MB)
        disk = disks.Disk(str(target), "card", 60 * MB)
        disks.write(made, disk, look=lambda: [disk], hold=disks._Plain)
        self.assertEqual(target.read_bytes()[:made.stat().st_size], made.read_bytes())

    def test_a_card_that_lies_or_changed_is_caught(self):
        made = self.made()
        target = self.folder / "card"
        target.write_bytes(bytes(60 * MB))
        disk = disks.Disk(str(target), "card", 60 * MB)
        for look in (lambda: [], lambda: [disks.Disk(str(target), "another", 60 * MB)]):
            with self.assertRaisesRegex(OSError, "changed"):
                disks.write(made, disk, look=look, hold=disks._Plain)
        real = disks._full_read
        with mock.patch.object(disks, "_full_read", lambda f, n: real(f, n)[:-1] + b"?"):
            with self.assertRaisesRegex(OSError, "did not keep"):
                disks.write(made, disk, look=lambda: [disk], hold=disks._Plain)
        self.assertEqual(target.read_bytes()[:disks.HEAD], bytes(disks.HEAD))      # it does not pass for a finished card
        small = disks.Disk(str(target), "card", 1 * MB)
        with self.assertRaisesRegex(OSError, "too small"):
            disks.write(made, small, look=lambda: [small], hold=disks._Plain)

    def test_an_image_that_cannot_set_itself_up_is_refused_and_removed(self):
        source = self.folder / "old.img"
        source.write_bytes(small_fat32(files=()).getvalue())
        with self.assertRaisesRegex(ValueError, "November 2025"):
            image.make(source, self.folder / "raz.img", {})
        self.assertFalse((self.folder / "raz.img").exists())

    def test_a_wrong_download_is_deleted(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value = answer
        answer.headers, answer.iter_content = {"Content-Length": "3"}, lambda size: [b"bad"]
        with self.assertRaisesRegex(ValueError, "deleted"):
            image.download(self.folder / "d", get=lambda *a, **k: answer)
        self.assertEqual(list((self.folder / "d").iterdir()), [])


class Disks(unittest.TestCase):
    def test_only_cards_are_offered(self):
        good = {"number": 2, "name": "SD Reader", "serial": "1", "size": 64 * 10 ** 9, "bus": "USB", "boot": False, "system": False, "locked": False, "letters": "E"}
        for change in ({"bus": "NVMe"}, {"bus": "SATA"}, {"boot": True}, {"system": True}, {"system": None}, {"locked": True}, {"letters": "EC"},
                       {"size": 0}, {"size": 4 * 10 ** 12}, {"number": None}):
            self.assertEqual(disks.choose([dict(good, **change)], {"C"}), [], change)
        self.assertEqual([d.path for d in disks.choose([good, "x"], {"C"})], [r"\\.\PhysicalDrive2"])
        self.assertEqual(len(disks.choose(good)), 1)
        self.assertEqual(disks.choose([good])[0].label(), "SD Reader, 64 GB (E:)")


class Pairing(unittest.TestCase):
    def test_adds_a_device_and_keeps_the_rest(self):
        saved = []
        before = {"enabled": False, "network": False, "devices": {"a": {"name": "board", "hash": "h"}}, "port": 3920}
        self.assertTrue(pairing.add("Shelf", "t" * 43, lambda: before, saved.append))
        self.assertEqual((len(saved[0]["devices"]), saved[0]["enabled"], saved[0]["network"]), (2, True, True))
        self.assertNotIn("t" * 43, json.dumps(saved))
        self.assertFalse(pairing.add("Two", "u" * 43, lambda: before, saved.append))
        with self.assertRaises(OSError):
            pairing.add("x", "y", lambda: {"unreadable": "busy"}, saved.append)


class FakeLine:
    """A board on the USB console: answers each command, with its ordinary log in between."""
    def __init__(self, refuse=""):
        self.got, self.out, self.refuse = [], [], refuse

    def write(self, data):
        command = json.loads(data)
        self.got.append(command)
        answer = {"id": command["id"], "ok": command["cmd"] != self.refuse, "board": "1.75C"}
        if not answer["ok"]:
            answer["error"] = "no"
        self.out += [b"wifi log\n", b"@{broken\n", b"@" + json.dumps(answer).encode() + b"\n"]

    def readline(self):
        return self.out.pop(0) if self.out else b""

    def close(self):
        pass


class Boards(unittest.TestCase):
    def test_each_purpose_is_something_the_firmware_knows(self):
        for name, _what, screen, idle, saver in boards.PURPOSES.values():
            self.assertTrue(screen in boards.SCREENS and idle in boards.IDLES and saver in boards.SAVERS, name)
        firmware = ROOT / "firmware" / "JazAI_Companion"
        known = (firmware / "devproto.h").read_text(encoding="utf-8")
        for message in boards.messages(boards.Board(wifi_name="x")):
            self.assertIn('{"%s", DC_' % message["cmd"], known)

    def test_the_longest_choices_fit_the_boards_line(self):
        longest = boards.Board(wifi_name="\u00e9" * 16, wifi_password="p" * 63, host="h" * 39, port=65535)
        limit = 400
        self.assertLess(max(len(json.dumps(dict(m, id=99))) for m in boards.messages(longest)), limit)

    def test_choices_are_sent(self):
        line = FakeLine()
        self.assertEqual(boards.send("COM3", boards.Board("clock", "clock", "off", "Home", "password1"), open_port=lambda p: line), "1.75C")
        self.assertEqual([c["cmd"] for c in line.got], ["hello", "net_set", "mode", "layout", "idle", "power", "reboot"])
        self.assertEqual(line.got[3]["to"], "clock")
        with self.assertRaisesRegex(OSError, "idle"):
            boards.send("COM3", boards.Board(wifi_name="Home"), open_port=lambda p: FakeLine("idle"))

    def test_firmware_is_checked_and_esptool_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "fw.bin"
            file.write_bytes(b"MZ" * 200000)
            self.assertIn("not a complete", boards.check_firmware(file))
            file.write_bytes(b"\xe9" + bytes(300000))
            self.assertEqual(boards.check_firmware(file), "")
            seen, steps = [], []
            start = lambda command, **k: seen.append(command) or SimpleNamespace(stdout=["Writing at 0x1 [==] 40.5% 1/2\n", "done\n"], wait=lambda: 0)
            boards.flash("COM4", file, lambda what, done, total: steps.append(done), popen=start)
            self.assertEqual((seen[0][-3:], steps), (["write-flash", "0x0", str(file)], [40]))
            with self.assertRaises(ValueError):
                boards.flash("COM4 & calc", file, popen=start)
            Path(tmp, "fw.bin.sha256").write_text("00  fw.bin")
            self.assertIn("does not match", boards.check_firmware(file))


class Window(unittest.TestCase):
    def test_purpose_and_ticks_follow_each_other(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication
            from jazai_imager import ui
        except ImportError:
            self.skipTest("PySide6 is not installed")
        app = QApplication.instance() or QApplication([])
        window = ui.Window(tempfile.gettempdir())
        page = window.raz
        self.assertEqual(page.values().uses, ["jobs", "home", "memory"])
        page.purpose.setCurrentIndex(page.purpose.findData("helper"))
        self.assertEqual(page.values().uses, ["jobs"])
        page.uses["memory"].setChecked(True)
        self.assertEqual(page.purpose.currentData(), "custom")
        self.assertFalse(page.uses["face"].isEnabled())
        page.start()
        self.assertIn("login name", page.status.text())
        self.assertIsNone(page.work)
        window.board.purpose.setCurrentIndex(window.board.purpose.findData("clock"))
        self.assertEqual(window.board.values().screen, "clock")
        window.board.start()
        self.assertIn("Plug the board in", window.board.status.text())
        window.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
