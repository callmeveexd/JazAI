"""Work and memories between this PC and a paired JazAI Raz.

A Raz that may take jobs keeps one connection to the PC open. The PC sends it a sub task (instructions and a request),
Raz runs it on its own model and sends text back. Nothing else can travel this way: a job is never a command, and the
text that comes back is shown to you and not carried out.

  PC to Raz    {"type":"job","id":"...","instructions":"...","request":"..."}
  Raz to PC    {"type":"job_done","id":"...","text":"..."}   or   {"type":"job_failed","id":"...","message":"..."}
  Raz to PC    {"type":"memories","id":"...","items":[{"text":"...","when":1767312000}]}
  PC to Raz    {"type":"memories_kept","id":"..."}   or   {"type":"memories_held","id":"..."} (keep them, ask again later)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import secrets
import time

MAX_MESSAGE = 256 * 1024
MAX_JOB_CHARS = 40000
MAX_RESULT_CHARS = 40000
JOB_TIMEOUT = 900.0
MAX_MEMORIES = 20                       # in one message
MAX_MEMORY_CHARS = 1000
OLDEST_MEMORY = 60 * 24 * 3600


class NoHelper(Exception):
    """No Raz could do this. The PC does it itself."""


def proof(token_hash, nonce, address) -> str:
    """Only somebody who holds the token's hash can make this. The address is in it, so that another computer cannot
    pass the question on to the real PC and use its answer."""
    text = "jazai-proof|%s|%s" % (str(nonce or "")[:80], str(address or "").removeprefix("::ffff:"))
    return hmac.new(str(token_hash).encode(), text.encode("utf-8", "replace"), hashlib.sha256).hexdigest()


def clean_memories(items, now=None) -> list:
    """The usable ones, with a believable time (a Pi without a clock battery can be years off)."""
    now = time.time() if now is None else now
    out = []
    for item in items[:MAX_MEMORIES] if isinstance(items, list) else []:
        text = item.get("text") if isinstance(item, dict) else None
        if not isinstance(text, str) or not text.strip():
            continue
        when = item.get("when")
        usable = isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when)
        if not usable or not now - OLDEST_MEMORY <= when <= now + 60:
            when = now
        out.append({"text": text.strip()[:MAX_MEMORY_CHARS], "when": float(min(when, now))})
    return out


class Helpers:
    """The connected Raz devices. Everything here runs on the companion server's loop, except ready() and names()."""

    def __init__(self):
        self._all = {}                  # connection -> {"name", "jobs", "send", "work": {job id: future}}

    def join(self, connection, hello, send):
        if hello.get("role") != "raz":
            return
        uses = hello.get("uses") if isinstance(hello.get("uses"), list) else []
        self._all[connection] = {"name": str(hello.get("name") or "JazAI Raz")[:40], "jobs": "jobs" in uses, "send": send, "work": {}}

    def leave(self, connection):
        gone = self._all.pop(connection, None)
        for future in gone["work"].values() if gone else ():
            if not future.done():
                future.set_exception(NoHelper("%s disconnected" % gone["name"]))

    def knows(self, connection) -> bool:
        return connection in self._all

    def name(self, connection) -> str:
        return self._all[connection]["name"] if connection in self._all else "JazAI Raz"

    def ready(self) -> bool:
        return any(h["jobs"] for h in list(self._all.values()))

    def names(self) -> list:
        return [h["name"] for h in list(self._all.values())]

    def finished(self, connection, data):
        helper = self._all.get(connection)
        future = helper["work"].get(str(data.get("id"))) if helper else None
        if future is None or future.done():
            return
        text = data.get("text")
        if data.get("type") == "job_done" and isinstance(text, str) and text.strip():
            future.set_result(text.strip()[:MAX_RESULT_CHARS])
        else:
            future.set_exception(NoHelper(str(data.get("message") or "it sent no answer")[:300]))

    async def run(self, instructions, request) -> str:
        able = [h for h in self._all.values() if h["jobs"]]
        if not able:
            raise NoHelper("no Raz is connected")
        if len(instructions) + len(request) > MAX_JOB_CHARS:
            raise NoHelper("the job is too long for Raz")
        helper = min(able, key=lambda h: len(h["work"]))
        number = secrets.token_hex(8)
        future = helper["work"][number] = asyncio.get_running_loop().create_future()
        try:
            await helper["send"]("job", id=number, instructions=instructions, request=request)
            return await future
        except (ConnectionError, RuntimeError) as error:
            raise NoHelper(str(error) or "the connection was lost") from error
        finally:
            helper["work"].pop(number, None)


def either(server, local, check=lambda answer, request: answer, note=lambda text: None):
    """ask(instructions, request) for sub tasks: a paired Raz does it, and this PC does whatever Raz cannot.

    `server` returns the companion server (or None). After one failure the rest of the job stays on this PC."""
    state = {"raz": True}

    def ask(instructions, request):
        link = server()
        if state["raz"] and link is not None and link.helpers.ready():
            try:
                return check(link.run_job(instructions, request), request)
            except NoHelper as error:
                state["raz"] = False
                note("Raz could not finish that step (%s). This PC carries on." % error)
        return local(instructions, request)

    return ask
