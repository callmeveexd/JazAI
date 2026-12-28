"""Keeps JazAI's own traffic on this computer when Windows (or HTTP_PROXY) names a proxy server.

JazAI talks to Ollama, the memory service and the voice helper at 127.0.0.1. A proxy server cannot reach
those, so every request would fail. Internet requests (updates, online calendars) still use the proxy.
"""
from __future__ import annotations

import os
import urllib.request

LOCAL = ("localhost", "127.0.0.1", "::1")
_from_windows = {}          # the proxy variables that keep_local() wrote


def _windows_exceptions() -> list:
    """The addresses that Windows itself does not send to the proxy ("*.example.com;10.*;<local>")."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
            text = str(winreg.QueryValueEx(key, "ProxyOverride")[0])
    except (ImportError, OSError):
        return []
    names = [part.strip().lstrip("*") for part in text.split(";")]
    return [name for name in names if name and "*" not in name and "<" not in name and "," not in name]


def keep_local(environ=os.environ, system_proxies=urllib.request.getproxies, exceptions=_windows_exceptions) -> bool:
    """Call once at the start, before anything is started or connected: programs JazAI starts inherit it."""
    named = {name.lower() for name, value in environ.items() if value}
    from_environment = bool(named & {"http_proxy", "https_proxy", "all_proxy"})
    skip = [part.strip() for part in (environ.get("no_proxy") or environ.get("NO_PROXY") or "").split(",") if part.strip()]
    if "*" in skip:
        return False
    if not from_environment:
        # Python looks at the Windows settings only while no such variable is set. NO_PROXY is one of them,
        # so the proxy itself has to be written down too, or updates would stop working behind it.
        proxies = {kind: address for kind, address in system_proxies().items() if kind in ("http", "https") and address}
        if not proxies:
            return False
        for kind, address in proxies.items():
            environ[kind.upper() + "_PROXY"] = _from_windows[kind.upper() + "_PROXY"] = address
        skip += [name for name in exceptions() if name not in skip]
    skip += [name for name in LOCAL if name not in skip]
    environ["NO_PROXY"] = environ["no_proxy"] = ",".join(skip)
    return True


def for_ollama(environ=os.environ) -> dict:
    """The environment for Ollama. It never reads the Windows proxy setting and does not know SOCKS4, which is what Python
    calls a SOCKS proxy set in Windows: with it, Ollama would talk HTTP to that proxy and every model download would fail."""
    return {name: value for name, value in environ.items()
            if not (value.lower().startswith("socks4") and _from_windows.get(name.upper()) == value)}
