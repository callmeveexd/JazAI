"""Turns the choices for one Raz into the files on its card. Raspberry Pi OS reads user-data and network-config on its
first start (cloud-init); the jazai-raz files set up Raz itself."""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import sys
import tarfile
from dataclasses import dataclass, field

from jazai_imager import crypt512, places

places.prepare()
from jazai_raz import purpose  # noqa: E402

GROUPS = "adm,dialout,cdrom,sudo,audio,video,plugdev,games,users,input,render,netdev,gpio,i2c,spi"
TAKEN = {"root", "daemon", "bin", "sys", "mail", "backup", "nobody", "sshd", "ollama", "www-data", "games", "man", "news", "proxy"}


@dataclass
class Raz:
    name: str = "JazAI Raz"
    hostname: str = "jazai-raz"
    user: str = ""
    password: str = ""
    uses: list = field(default_factory=lambda: ["jobs", "home", "memory"])
    links: list = field(default_factory=lambda: ["wifi", "ethernet"])
    wifi_name: str = ""
    wifi_password: str = ""
    country: str = "US"
    timezone: str = ""
    model: str = "auto"
    pair: bool = True


def hostname_from(name) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40].strip("-") or "jazai-raz"


def problems(raz: Raz) -> list:
    """What still has to be filled in or changed, in words for the person."""
    out = []
    if not all(text.isprintable() for text in (raz.name, raz.wifi_name, raz.wifi_password)):
        out.append("Names and passwords cannot hold line breaks or other invisible characters.")
    if not raz.name.strip():
        out.append("Give this Raz a name.")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?", raz.hostname):
        out.append("The network name can have small letters, digits and dashes only.")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", raz.user) or raz.user in TAKEN:
        out.append("Choose a login name of small letters and digits that starts with a letter (not \"root\").")
    if len(raz.password) < 8:
        out.append("Choose a login password of at least 8 characters.")
    if not purpose.working(purpose.USES, raz.uses):
        out.append("Tick at least one thing this Raz should do.")
    if not purpose.working(purpose.LINKS, raz.links):
        out.append("Tick at least one way to connect.")
    if "wifi" in raz.links:
        if not 1 <= len(raz.wifi_name.encode()) <= 32:
            out.append("Type the name of your Wi-Fi, or untick Wi-Fi.")
        if raz.wifi_password and not 8 <= len(raz.wifi_password.encode()) <= 63:
            out.append("A Wi-Fi password has 8 to 63 characters.")
        if not re.fullmatch(r"[A-Z]{2}", raz.country):
            out.append("Give your country as two letters, for example US.")
    return out


def wifi_key(name, password) -> str:
    """The key Wi-Fi really uses. It opens this one network only, unlike a password you may use elsewhere too."""
    return hashlib.pbkdf2_hmac("sha1", password.encode(), name.encode(), 4096, 32).hex()


def quoted(text) -> str:
    return json.dumps(str(text), ensure_ascii=False)


def this_timezone() -> str:
    """This PC's time zone in the form Linux uses, or "" when that is not known."""
    if sys.platform != "win32":
        return ""
    import winreg
    from app.core.windows_zones import WINDOWS_ZONES
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key:
            return WINDOWS_ZONES.get(winreg.QueryValueEx(key, "TimeZoneKeyName")[0].split("\0")[0], "")
    except OSError:
        return ""


def user_data(raz: Raz) -> str:
    q = quoted                  # a JSON text is also a correct YAML text, whatever is typed
    lines = ["#cloud-config", "# Made by the JazAI Imager", "hostname: " + q(raz.hostname), "manage_etc_hosts: true"]
    if raz.timezone:
        lines.append("timezone: " + q(raz.timezone))
    lines += ["enable_ssh: true", "ssh_pwauth: true", "users:", "  - name: " + q(raz.user), "    groups: " + q(GROUPS),
              "    shell: /bin/bash", "    lock_passwd: false", "    passwd: " + q(crypt512.crypt(raz.password))]
    if "usb" in raz.links:
        lines += ["rpi:", "  enable_usb_gadget: true"]
    lines += ["runcmd:", "  - [ bash, /boot/firmware/jazai-raz-firstboot.sh, install ]", ""]
    return "\n".join(lines)


def network_config(raz: Raz) -> str:
    q = quoted
    lines = ["network:", "  version: 2", "  renderer: NetworkManager"]
    if "ethernet" in raz.links:
        lines += ["  ethernets:", "    eth0:", "      dhcp4: true", "      optional: true"]
    if "wifi" in raz.links:
        lines += ["  wifis:", "    wlan0:", "      dhcp4: true", "      optional: true", "      regulatory-domain: " + q(raz.country),
                  "      access-points:", "        %s:" % q(raz.wifi_name)]
        lines += (["          password: " + q(wifi_key(raz.wifi_name, raz.wifi_password))] if raz.wifi_password
                  else ["          auth:", "            key-management: none"])
    return "\n".join(lines) + "\n"


def payload(raz_folder=None, src_folder=None) -> bytes:
    """Raz itself and the parts of JazAI it uses."""
    raz_folder, src_folder = raz_folder or places.RAZ, src_folder or places.SRC
    files = [(p, "raz/" + p.relative_to(raz_folder).as_posix()) for p in sorted(raz_folder.rglob("*"))]
    core = src_folder / "app" / "core"
    files += [(p, "src/app/core/" + p.relative_to(core).as_posix()) for p in sorted(core.rglob("*"))]
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path, name in files:
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            data = path.read_bytes()
            if path.suffix in (".sh", ".py", ".md", ".txt"):
                data = data.replace(b"\r\n", b"\n")           # a Windows copy of a script does not run on a Pi
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(data), 0o644
            tar.addfile(entry, io.BytesIO(data))
    return out.getvalue()


def files(raz: Raz, token="", web_key="") -> dict:
    """{file name: bytes} for the top of the card's start partition."""
    wrong = problems(raz)
    if wrong:
        raise ValueError(wrong[0])
    setup = {"v": 1, "user": raz.user, "name": raz.name.strip(), "uses": purpose.working(purpose.USES, raz.uses),
             "links": purpose.working(purpose.LINKS, raz.links), "model": raz.model, "web_key": web_key}
    if raz.model == "auto":
        del setup["model"]                                   # Raz picks one that fits its memory
    if token:
        setup["pc_token"] = token
    return {"user-data": user_data(raz).encode(), "network-config": network_config(raz).encode(),
            "jazai-raz.json": json.dumps(setup, indent=1).encode(), "jazai-raz.tgz": payload(),
            "jazai-raz-firstboot.sh": (places.RAZ / "firstboot.sh").read_bytes().replace(b"\r\n", b"\n")}


def new_key(size=32) -> str:
    return secrets.token_urlsafe(size)
