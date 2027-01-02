"""The line that stays open to the PC. Over it the PC hands Raz sub tasks, Raz hands over what it was told while the PC
was off, and reminders reach the boards that are connected to Raz. It finds the PC again when its address changes, for
example when you swap Wi-Fi for a cable."""
from __future__ import annotations

import asyncio
import json
import secrets

import aiohttp

from app.core import helper_link
from jazai_raz import config, find_pc, held, pclink

RETRY = (3, 5, 10, 20, 30, 60)
MEMORY_EVERY = 60.0
LOOK_EVERY = 20.0


class Line:
    def __init__(self, brain, boards=None, load=config.load, save=config.save, look=find_pc.look, knows_us=find_pc.knows_us,
                 memories=held, memory_every=MEMORY_EVERY):
        self.brain, self.boards = brain, boards
        self._load, self._save, self._look, self._knows_us, self._held = load, save, look, knows_us, memories
        self._memory_every = memory_every
        self.code = ""                  # shown on the web page while Raz waits to be paired
        self.pc_found = ""
        self.connected = False
        self._kept = None

    async def run(self):
        """For ever. Nothing in here may end the service."""
        fails = 0
        while True:
            try:
                s = self._load()
                if not s["pc_token"]:
                    fails = 0
                    await self._pair()
                elif await self._reach(s):
                    fails = 0
                else:
                    fails += 1
            except asyncio.CancelledError:
                raise
            except Exception as error:
                fails += 1
                print("The line to the PC stopped (%s); trying again." % (error or type(error).__name__), flush=True)
            await asyncio.sleep(RETRY[min(fails, len(RETRY) - 1)])

    # -- pairing
    async def _pair(self):
        """Shows a code for the first PC it finds. You type it into JazAI there; nothing pairs without that."""
        found = await self._look()
        if not found:
            self.pc_found = ""
            await asyncio.sleep(LOOK_EVERY)
            return
        host, port = found[0]

        def show(code):
            self.code, self.pc_found = code, host
            print("Found JazAI at %s. To pair, type %s there: Settings > Internet Access > Companion." % (host, code), flush=True)

        try:
            token = await pclink.pair(host, port, show, self._load()["name"])
        except (OSError, ValueError, asyncio.TimeoutError, pclink.PcError, aiohttp.ClientError):
            return                          # nobody typed it in time: a new code comes with the next round
        finally:
            self.code = ""
        s = self._load()
        s.update(pc_host=host, pc_port=port, pc_token=token)
        self._save(s)
        print("Paired with the PC at %s." % host, flush=True)

    # -- connected
    async def _reach(self, s) -> bool:
        if s["pc_host"] and await self._knows_us(s["pc_host"], s["pc_port"], s["pc_token"]):
            if await self._talk(s):
                return True
        for host, port in await self._look():
            if (host, port) != (s["pc_host"], s["pc_port"]) and await self._knows_us(host, port, s["pc_token"]):
                now = self._load()
                if now["pc_token"] != s["pc_token"]:
                    return False            # paired again or forgotten in the meantime
                now.update(pc_host=host, pc_port=port)
                self._save(now)
                print("The PC is at %s now." % host, flush=True)
                return await self._talk(now)
        return False

    async def _talk(self, s) -> bool:
        """True once the PC let Raz in, whatever happens after."""
        timeout = aiohttp.ClientTimeout(total=None, connect=pclink.CONNECT_TIMEOUT)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.ws_connect(pclink.url(s["pc_host"], s["pc_port"]), heartbeat=20, max_msg_size=1 << 20) as ws:
                    await ws.send_str(json.dumps({"type": "hello", "token": s["pc_token"], "role": "raz", "name": s["name"], "uses": s["uses"]}))
                    first = await ws.receive(timeout=10)
                    if first.type != aiohttp.WSMsgType.TEXT or json.loads(first.data).get("type") != "welcome":
                        return False
                    await self._stay(ws, s)
                    return True
        except (OSError, asyncio.TimeoutError, aiohttp.ClientError, ValueError, AttributeError):
            was, self.connected = self.connected, False
            return was

    async def _stay(self, ws, s):
        self.connected = True
        queue = asyncio.Queue(maxsize=8)
        tasks = [asyncio.create_task(self._work(ws, queue))]
        if "memory" in s["uses"]:
            tasks.append(asyncio.create_task(self._hand_over(ws)))
        tasks.append(asyncio.create_task(self._watch_settings(ws, s)))
        try:
            async for message in ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                data = json.loads(message.data)
                kind = data.get("type")
                if kind == "job":
                    try:
                        queue.put_nowait(data)
                    except asyncio.QueueFull:
                        await ws.send_str(json.dumps({"type": "job_failed", "id": data.get("id"), "message": "Raz has too much to do"}))
                elif kind in ("memories_kept", "memories_held") and self._kept and not self._kept.done():
                    self._kept.set_result(kind == "memories_kept")
                elif kind == "alert" and self.boards is not None:
                    self.boards.alert(data.get("text"))
        finally:
            self.connected = False
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _watch_settings(self, ws, s):
        """New choices (jazai-raz use ..., or the web page) start a new connection that tells the PC about them."""
        while True:
            await asyncio.sleep(5)
            now = self._load()
            if any(now[key] != s[key] for key in ("uses", "name", "pc_token", "pc_host", "pc_port")):
                await ws.close()
                return

    async def _work(self, ws, queue):
        """One job at a time: a Pi has no room for two."""
        while True:
            job = await queue.get()
            number = job.get("id")
            try:
                if "jobs" not in self._load()["uses"]:
                    raise RuntimeError("work for the PC is switched off on this Raz")
                text = await asyncio.to_thread(self.brain.job, str(job.get("instructions") or ""), str(job.get("request") or ""))
                answer = {"type": "job_done", "id": number, "text": text[:helper_link.MAX_RESULT_CHARS]}
            except Exception as error:
                answer = {"type": "job_failed", "id": number, "message": str(error)[:300]}
            await ws.send_str(json.dumps(answer))

    async def _hand_over(self, ws):
        while True:
            items = self._held.some()
            if not items:
                await asyncio.sleep(self._memory_every)
                continue
            self._kept = asyncio.get_running_loop().create_future()
            await ws.send_str(json.dumps({"type": "memories", "id": secrets.token_hex(4), "items": items}))
            try:
                kept = await asyncio.wait_for(self._kept, 60)
            except asyncio.TimeoutError:
                kept = False
            if kept:
                self._held.done(items)
            else:
                await asyncio.sleep(self._memory_every)     # conversation saving is off there, or its memory is not running
