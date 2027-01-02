"""The stripped-down page for a PC or phone on your network. It needs the access key; plain HTTP, so home network only."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import secrets
import socket
import time

from aiohttp import web

from app.core import companion
from jazai_raz import DESCRIPTION, VERSION, config, held, pclink, purpose

MAX_FAILS, FAIL_WINDOW, LOCK_FOR = 5, 600.0, 900.0

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JazAI Raz</title><link rel="stylesheet" href="/style.css"></head><body>
<header><h1>JazAI Raz</h1><p id="about">%s</p></header>
<form id="login"><input id="key" type="password" placeholder="Access key" autocomplete="current-password"><button>Open</button></form>
<main id="app" hidden>
  <p id="status"></p>
  <div id="chat" aria-live="polite"></div>
  <form id="ask"><input id="text" maxlength="1000" placeholder="Ask JazAI" autocomplete="off"><button>Send</button></form>
  <form id="pair"><input id="code" inputmode="numeric" maxlength="6" placeholder="6-digit code from a companion"><button>Pair</button></form>
  <details><summary>What this Raz does</summary><div id="uses"></div></details>
</main>
<script src="/app.js"></script></body></html>
""" % DESCRIPTION

STYLE = """body{font:16px system-ui,sans-serif;background:#0f1114;color:#e8ecf0;max-width:640px;margin:auto;padding:16px}
h1{color:#46bec8;margin:0}#about,#status{color:#8b949e}form{display:flex;gap:8px;margin:12px 0}
input{flex:1;padding:10px;border-radius:8px;border:1px solid #30363d;background:#161b22;color:inherit;min-width:0}
button{padding:10px 16px;border:0;border-radius:8px;background:#46bec8;color:#06222a;font-weight:600}
label{display:block;margin:10px 0}label small{display:block;color:#8b949e;margin-left:28px}input[type=checkbox]{flex:none;width:18px;height:18px;vertical-align:middle;margin-right:8px}
summary{cursor:pointer;color:#8b949e}
#chat p{white-space:pre-wrap;padding:8px 12px;border-radius:10px;background:#161b22}#chat p.me{background:#1d3a40}
"""

SCRIPT = """"use strict";
const $ = id => document.getElementById(id);
async function call(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || r.status);
  return data;
}
function line(text, who) { const p = document.createElement("p"); p.textContent = text; p.className = who; $("chat").append(p); p.scrollIntoView(); return p; }
async function refresh() {
  try {
    const s = await call("/api/status");
    $("login").hidden = true; $("app").hidden = false;
    const alone = s.uses.some(u => u.key === "home" && u.on) ? "the Pi answers." : "nobody answers (Home base is off).";
    $("status").textContent = s.name + ". " + (s.pc === "on" ? "PC is on: it answers." : s.pc === "off" ? "PC is off: " + alone : "No PC paired: " + alone)
      + " Companions connected: " + s.companions + (s.held ? ". Waiting for the PC's memory: " + s.held : "")
      + (s.code ? ". To pair with the PC at " + s.pc_found + ", type " + s.code + " in JazAI there: Settings > Internet Access > Companion." : "");
    if (!$("uses").childElementCount) s.uses.forEach(u => {
      const l = document.createElement("label"), c = document.createElement("input"), d = document.createElement("small");
      c.type = "checkbox"; c.checked = u.on; c.disabled = !u.ready; c.dataset.key = u.key;
      d.textContent = u.what + (u.ready ? "" : " Not ready yet."); l.append(c, u.name, d); $("uses").append(l);
      c.onchange = async () => {
        try { const a = await call("/api/uses", {uses: [...$("uses").querySelectorAll("input:checked")].map(x => x.dataset.key)}); if (a.restart) alert("Saved. Home base changes after Raz restarts."); }
        catch (err) { c.checked = !c.checked; alert(err.message); }
        refresh();
      };
    });
  } catch (e) { $("login").hidden = false; $("app").hidden = true; }
}
$("login").onsubmit = async e => { e.preventDefault(); try { await call("/login", {key: $("key").value}); $("key").value = ""; refresh(); } catch (err) { alert(err.message); } };
$("ask").onsubmit = async e => {
  e.preventDefault(); const text = $("text").value.trim(); if (!text) return; $("text").value = "";
  line(text, "me"); const wait = line("...", "");
  try { const a = await call("/api/ask", {text}); wait.textContent = a.reply + (a.source === "pc" ? "" : "  (from the Pi)"); } catch (err) { wait.textContent = err.message; }
  refresh();
};
$("pair").onsubmit = async e => { e.preventDefault(); try { const a = await call("/api/pair", {code: $("code").value}); alert(a.status); $("code").value = ""; } catch (err) { alert(err.message); } };
refresh(); setInterval(() => { if (!$("app").hidden) refresh(); }, 20000);
"""


def host_allowed(host_header, names=None) -> bool:
    """Only an address or this Pi's own name: a web page elsewhere cannot borrow your browser by pointing its name here."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        host = host[1:].split("]")[0]
    elif host.count(":") == 1:
        host = host.split(":")[0]
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    mine = names if names is not None else {"localhost", socket.gethostname().lower()}
    return host in mine or (host.endswith(".local") and host[:-6] in mine)


class Page:
    def __init__(self, brain, server, load=config.load, clock=time.time, line=None, save=config.save, memories=held):
        self.line, self._save, self._held = line, save, memories
        self.brain, self.server, self._load, self._clock = brain, server, load, clock
        self._secret = secrets.token_bytes(32)      # sign-ins end when Raz restarts
        self._fails = {}

    def _ticket(self):
        key = config.web_key(self._load())
        return hmac.new(self._secret, key.encode(), hashlib.sha256).hexdigest()

    def signed_in(self, request):
        return hmac.compare_digest(request.cookies.get("raz", ""), self._ticket())

    def locked(self, who):
        now = self._clock()
        times = [t for t in self._fails.get(who, []) if now - t < max(FAIL_WINDOW, LOCK_FOR)]
        self._fails[who] = times
        return len(times) >= MAX_FAILS and now - times[-1] < LOCK_FOR

    @web.middleware
    async def guard(self, request, handler):
        if not host_allowed(request.host):
            return web.json_response({"error": "open Raz by its address or name"}, status=421)
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if (origin and origin != "http://" + request.host) or request.content_type != "application/json":
                return web.json_response({"error": "not from the Raz page"}, status=403)
        if request.path.startswith("/api/") and not self.signed_in(request):
            return web.json_response({"error": "sign in first"}, status=401)
        answer = await handler(request)
        answer.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        answer.headers["X-Content-Type-Options"] = "nosniff"
        answer.headers["Referrer-Policy"] = "no-referrer"
        answer.headers["Cache-Control"] = "no-store"
        return answer

    async def _body(self, request):
        try:
            data = await request.json()
        except (ValueError, UnicodeDecodeError, RecursionError):
            data = None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text='{"error": "bad request"}', content_type="application/json")
        return data

    async def login(self, request):
        who = request.remote or ""
        if self.locked(who):
            return web.json_response({"error": "too many wrong keys: wait 15 minutes"}, status=429)
        given = str((await self._body(request)).get("key") or "")
        if not hmac.compare_digest(given.encode("utf-8", "replace"), config.web_key(self._load()).encode()):
            self._fails.setdefault(who, []).append(self._clock())
            return web.json_response({"error": "that is not the key (on the Pi: jazai-raz key)"}, status=401)
        self._fails.pop(who, None)
        answer = web.json_response({"ok": True})
        answer.set_cookie("raz", self._ticket(), httponly=True, samesite="Strict", max_age=30 * 24 * 3600)
        return answer

    async def status(self, request):
        s = self._load()
        pc = "none"
        if s["pc_token"]:
            pc = "on" if s["pc_host"] and await pclink.reachable(s["pc_host"], s["pc_port"]) else "off"
        uses = s.get("uses", purpose.DEFAULT_USES)
        return web.json_response({
            "name": s.get("name", "JazAI Raz"), "held": self._held.count(),
            "uses": [{"key": k, "name": n, "what": w, "ready": r, "on": k in uses} for k, (n, w, r) in purpose.USES.items()],
            "code": self.line.code if self.line else "", "pc_found": self.line.pc_found if self.line else "",
            "version": VERSION, "pc": pc, "model": s["model"], "companions": self.server.connections if self.server else 0})

    async def ask(self, request):
        text = str((await self._body(request)).get("text") or "").strip()[:companion.MAX_SAY_CHARS]
        if not text:
            return web.json_response({"error": "nothing to ask"}, status=400)
        try:
            reply = await companion.in_thread(self.brain.ask, text)
        except Exception as error:
            return web.json_response({"error": str(error)}, status=502)
        return web.json_response({"reply": reply, "source": self.brain.last_source})

    async def uses(self, request):
        chosen = (await self._body(request)).get("uses")
        if not isinstance(chosen, list):
            return web.json_response({"error": "bad request"}, status=400)
        s = self._load()
        before, s["uses"] = s["uses"], purpose.working(purpose.USES, chosen)
        self._save(s)
        return web.json_response({"ok": True, "restart": ("home" in before) != ("home" in s["uses"])})

    async def pair(self, request):
        code = str((await self._body(request)).get("code") or "").strip()
        answer = await companion.in_thread(self.server.submit_code, code) if self.server else {"status": "off"}
        words = {"paired": "Paired.", "waiting": "Noted: it pairs when the companion asks.", "invalid": "That is not a 6-digit code.", "off": "The companion link is off."}
        return web.json_response({"status": words.get(answer.get("status"), answer.get("status"))})

    def app(self):
        app = web.Application(middlewares=[self.guard], client_max_size=8 * 1024)

        def text(body, kind):
            async def handler(request):
                return web.Response(text=body, content_type=kind, charset="utf-8")
            return handler

        app.router.add_get("/", text(PAGE, "text/html"))
        app.router.add_get("/style.css", text(STYLE, "text/css"))
        app.router.add_get("/app.js", text(SCRIPT, "application/javascript"))
        app.router.add_post("/login", self.login)
        app.router.add_get("/api/status", self.status)
        app.router.add_post("/api/ask", self.ask)
        app.router.add_post("/api/pair", self.pair)
        app.router.add_post("/api/uses", self.uses)
        return app


async def serve(page, port, host="0.0.0.0"):
    runner = web.AppRunner(page.app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    while True:
        await asyncio.sleep(3600)
