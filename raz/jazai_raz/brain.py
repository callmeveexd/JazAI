"""Who answers: your PC when it is on, otherwise the small model on the Pi."""
from __future__ import annotations

import threading
from collections import OrderedDict

import requests

from app.core import companion, persona
from jazai_raz import config, held, pclink

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
KEEP_MESSAGES = 10
KEEP_REPLIES = 8


def _flat(text):
    return " ".join(str(text or "").split())


class Brain(companion.Backend):
    """What the board server and the web page both talk to."""

    role = "raz"

    def __init__(self, load=config.load, link=pclink, post=requests.post, memories=held):
        self._load, self._link, self._post, self._held = load, link, post, memories
        self._model = threading.Lock()     # one request at a time: two at once on a Pi would both take for ever
        self._lock = threading.Lock()
        self._history = []
        self._heard = OrderedDict()        # transcript -> the PC's finished answer
        self._spoken = OrderedDict()       # reply -> (rate, sound) made by the PC
        self.last_source = ""

    def assistant_name(self):
        return "JazAI"

    def _keep(self, box, key, value):
        with self._lock:
            box[key] = value
            while len(box) > KEEP_REPLIES:
                box.popitem(last=False)

    def _from_pc(self, exchange):
        self.last_source = "pc"
        if exchange.audio and exchange.rate:
            self._keep(self._spoken, _flat(exchange.reply), (exchange.rate, exchange.audio))

    def transcribe(self, pcm16):
        s = self._load()
        if not s["pc_token"]:
            raise RuntimeError("hearing needs your PC, and Raz is not paired with it yet")
        try:
            done = self._link.hear(s["pc_host"], s["pc_port"], s["pc_token"], bytes(pcm16))
        except pclink.PcOffline:
            raise RuntimeError("hearing needs your PC to be on; type instead") from None
        if done.transcript:
            self._from_pc(done)
            self._keep(self._heard, done.transcript.strip(), done.reply)
        return done.transcript

    def ask(self, text):
        with self._lock:
            ready = self._heard.pop(text.strip(), None)
        if ready is not None:
            return ready
        s = self._load()
        if s["pc_token"]:
            try:
                done = self._link.say(s["pc_host"], s["pc_port"], s["pc_token"], text)
                self._from_pc(done)
                return done.reply
            except pclink.PcOffline:
                pass
        uses = s.get("uses", ["home"])
        if "home" not in uses:
            raise RuntimeError("your PC is off, and answering without it is switched off on this Raz (Home base)")
        reply = self.ask_local(text, s["model"])
        if "memory" in uses:
            try:
                self._held.add(text)
            except OSError as error:
                print("Could not keep that for the PC's memory:", error, flush=True)
        return reply

    def job(self, instructions, request):
        """A sub task from the PC. Not part of any conversation here, and nothing of it is kept."""
        return self._ask_model(self._load()["model"], [{"role": "system", "content": instructions}, {"role": "user", "content": request}], 840)

    def _ask_model(self, model, messages, timeout):
        try:
            with self._model:
                answer = self._post(OLLAMA_URL, json={"model": model, "messages": messages, "stream": False, "think": False}, timeout=timeout)
            answer.raise_for_status()
            reply = str(answer.json()["message"]["content"]).strip()
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            raise RuntimeError("the model on the Pi did not answer (is Ollama running, and was %s downloaded?): %s" % (model, error)) from None
        if not reply:
            raise RuntimeError("the model on the Pi sent an empty answer")
        return reply

    def ask_local(self, text, model):
        system = ("You are JazAI, a helpful assistant running on a small Raspberry Pi while the person's PC is off. "
                  "Answer briefly. You have no long-term memory here and cannot control the PC; say so if asked. "
                  "If you do not know something, say so.") + persona.prompt_block(persona.load_settings(), False)
        with self._lock:
            history = list(self._history)
        messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": text}]
        reply = self._ask_model(model, messages, 300)
        with self._lock:
            self._history = (history + [{"role": "user", "content": text}, {"role": "assistant", "content": reply}])[-KEEP_MESSAGES:]
        self.last_source = "pi"
        return reply

    def synthesize(self, text):
        """Speech comes from the PC with its answer. It is handed out once, for the first sentence asked for."""
        piece = _flat(text)
        with self._lock:
            for reply in list(self._spoken):
                if piece and reply.startswith(piece):
                    return self._spoken.pop(reply)
        return None
