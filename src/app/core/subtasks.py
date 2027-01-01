"""Sub tasks: JazAI splits one job into a few steps, works on each with the local model, then puts them together.

  sub agent: write a small program that ...          break this down: plan a ...
  simulate a sub agent, task it with ...              stop tasks

Only your own message starts this (plain rules, not the model). The steps produce text and nothing else: they cannot
run code, open anything or use a command, so whatever the model writes is shown to you and never carried out.
"""
from __future__ import annotations

import re

MAX_STEPS = 4
MAX_TASK_CHARS = 2000
KEPT_CHARS = 1800          # of each earlier result, so the small model's memory window is not overrun

_WHO = r"(?:sub[ -]?agents?|sub[ -]?tasks?)\b"
_START = re.compile(
    r"^\s*(?:(?:hey|ok|okay)[\s,]+)?(?:(?:jazai|{name})[\s,:]+)?(?:(?:please|can you|could you)\s+)?(?:"
    r"(?:simulate|use|run|start|spawn|launch|create|make)\s+(?:a\s+|an\s+|some\s+|\d\s+)?" + _WHO
    # Something must lead into the job, so that "create a sub task list" stays ordinary chat.
    + r"(?:(?:\s*[:,-])?\s*(?<![\w])(?:and\s+)?(?:task\s+(?:it|them)\s+with|to|for|that)\s+|\s*[:,-]\s*)"
    r"|" + _WHO + r"\s*:\s*"
    r"|break\s+(?:this|it)\s+down\s*[:,-]\s*"
    r")(?!(?:me|us|to|for|that|it|them)\W*$)(?P<task>(?=.*\w).+?)\s*$")
_STOP = re.compile(r"\s*(?:(?:hey\s+|ok\s+)?jazai[\s,]+)?(?:please\s+)?(?:stop|cancel)\s+(?:(?:all|of|the|my|these|those)\s+)*"
                   r"(?:sub[ -]?)?(?:tasks?|agents?)(?:\s+list)?(?:[\s,]+please)?\s*[.!]?\s*", re.I)


def parse(text: str, name: str = "JazAI"):
    """The job to split up, or None for anything else."""
    if not text or len(text) > MAX_TASK_CHARS:
        return None
    match = re.match(_START.pattern.replace("{name}", re.escape(name)), text, re.I | re.S)
    return match.group("task") if match else None


def asks_to_stop(text: str) -> bool:
    return bool(_STOP.fullmatch(text or ""))


def steps_from(plan: str, task: str) -> list:
    """The numbered or dashed lines of the model's plan; the whole task as one step if there are none."""
    found = []
    for line in (plan or "").splitlines():
        match = re.match(r"\s*(?:\d{1,2}[.)]|[-*•])\s+(.+)", line)
        if match:
            step = match.group(1).strip(" *_`")[:300]
            if step:
                found.append(step)
    return found[:MAX_STEPS] or [task]


def run(task: str, ask, progress=lambda text: None, stopped=lambda: False):
    """ask(instructions, request) -> the model's text. Returns (steps, final answer), or (steps, None) if stopped."""
    progress("Planning the sub tasks...")
    steps = steps_from(ask("You plan work. Reply with only a numbered list of 2 to %d short steps. No other text."
                           % MAX_STEPS, task), task)
    progress("Sub tasks:\n" + "\n".join("%d. %s" % (n, step) for n, step in enumerate(steps, 1)))
    results = []
    for number, step in enumerate(steps, 1):
        if stopped():
            return steps, None
        progress("Working on sub task %d of %d: %s" % (number, len(steps), step))
        done = "".join("\n\nResult of step %d:\n%s" % (n, r[:KEPT_CHARS]) for n, r in enumerate(results, 1))
        results.append(ask("You are doing one step of a larger job. Do only this step, completely and briefly.",
                           "The job: %s\n\nYour step: %s%s" % (task, step, done)))
    if stopped():
        return steps, None
    if len(results) == 1:
        return steps, results[0]
    if any(len(r) > KEPT_CHARS for r in results):
        # Too long to hand back to the small model without cutting it: show every step's result whole instead.
        return steps, "\n\n".join("Step %d (%s):\n%s" % (n, s, r) for n, (s, r) in enumerate(zip(steps, results), 1))
    progress("Putting the results together...")
    parts = "".join("\n\nStep %d (%s):\n%s" % (n, s, r[:KEPT_CHARS]) for n, (s, r) in enumerate(zip(steps, results), 1))
    return steps, ask("Combine the step results into one finished answer to the job. Keep code complete. "
                      "Do not claim anything was run or tested.", "The job: %s%s" % (task, parts))
