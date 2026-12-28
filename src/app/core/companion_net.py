"""Helpers for the companion link's network settings: the port, the addresses a board can use to reach this
computer, and what Tailscale says. Nothing here changes any setting by itself and nothing contacts the internet:
the only outside program it may run is `tailscale status --json` (a local query), and only when asked."""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import subprocess
from typing import Callable, Optional

MIN_PORT = 1024
MAX_PORT = 65535


def valid_port(value) -> Optional[int]:
    """The port as an int if it is 1024-65535, else None. (Ports below 1024 need special rights.)"""
    try:
        port = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return port if MIN_PORT <= port <= MAX_PORT else None


def classify(address: str) -> str:
    """'hotspot' (the Windows Mobile Hotspot range), 'tailnet' (Tailscale), 'lan' (home network), or 'other'."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "other"
    if ip.version != 4 or ip.is_loopback or ip.is_link_local:
        return "other"
    if ip in ipaddress.ip_network("192.168.137.0/24"):
        return "hotspot"
    if ip in ipaddress.ip_network("100.64.0.0/10"):
        return "tailnet"
    if ip.is_private:
        return "lan"
    return "other"


def local_addresses(resolver: Callable = socket.getaddrinfo, hostname: Callable = socket.gethostname) -> list:
    """IPv4 addresses of this computer (no loopback), without any extra library."""
    found = []
    try:
        for info in resolver(hostname(), None, socket.AF_INET):
            address = info[4][0]
            if address not in found and not address.startswith("127.") and not address.startswith("169.254."):
                found.append(address)
    except (OSError, UnicodeError):
        pass
    try:     # the address used to reach a private network; connecting a UDP socket sends nothing
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.settimeout(0.2)
        probe.connect(("10.255.255.255", 9))
        address = probe.getsockname()[0]
        probe.close()
        if address not in found and not address.startswith("127."):
            found.insert(0, address)
    except OSError:
        pass
    return found


def describe_addresses(addresses) -> list:
    """[(address, what it is for)] in a helpful order: home network first, hotspot, then Tailscale."""
    names = {"lan": "your home network", "hotspot": "this PC's Mobile Hotspot", "tailnet": "Tailscale (needs Tailscale on the board's network; not used by the board)", "other": "other"}
    order = {"lan": 0, "hotspot": 1, "tailnet": 2, "other": 3}
    rows = sorted(((a, classify(a)) for a in addresses), key=lambda row: order[row[1]])
    return [(a, names[kind]) for a, kind in rows]


def tailscale_exe() -> Optional[str]:
    found = shutil.which("tailscale")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            path = os.path.join(base, "Tailscale", "tailscale.exe")
            if os.path.exists(path):
                return path
    return None


def tailscale_status(run: Callable = subprocess.run, exe: Optional[str] = "", timeout: float = 5.0) -> dict:
    """{"installed": bool, "running": bool, "name": "pc.tailnet.ts.net" | "", "ips": [...], "note": "..."}"""
    exe = tailscale_exe() if exe == "" else exe
    if not exe:
        return {"installed": False, "running": False, "name": "", "ips": [], "note": "Tailscale is not installed on this computer."}
    try:
        result = run([exe, "status", "--json"], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(result.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"installed": True, "running": False, "name": "", "ips": [], "note": "Could not read Tailscale's status."}
    me = data.get("Self") or {}
    name = str(me.get("DNSName") or "").rstrip(".")
    ips = [str(x) for x in (me.get("TailscaleIPs") or []) if str(x).count(".") == 3]
    running = data.get("BackendState") == "Running"
    note = "Tailscale is connected." if running else "Tailscale is installed but not connected (state: %s)." % (data.get("BackendState") or "unknown")
    return {"installed": True, "running": running, "name": name, "ips": ips, "note": note}


def funnel_commands(remote_port: int) -> dict:
    """The commands to type in a PowerShell window; JazAI never runs them for you."""
    return {"on": "tailscale funnel --bg %d" % remote_port, "status": "tailscale funnel status", "off": "tailscale funnel reset"}
