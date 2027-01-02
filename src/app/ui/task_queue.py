"""Runs the tasks of one message strictly one after another: the next starts when the one before has finished,
including its search or question box.
A download runs in the background: the list only waits for it when the next task reads the files."""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from app.core import guide_lookup, task_list

_BUSY = ("subtask_stop", "web_busy", "teardown_busy", "home_action_busy")
_RULES = ("You do one task from the user's list and reply with the result only. You cannot run programs, open, download, "
          "send or change anything: if the task needs that, say you cannot do it. Never claim that you did.")
# A fixed rule's reply that says the task was not carried out.
_REFUSED = re.compile(r"(?:I (?:could not|couldn't|can't|cannot|did not|will not)|Okay, I will not|Could not"
                      r"|You can't divide|That number is too big|That has no real)", re.I)


class TaskQueue(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.waiting = []
        self.total = self.number = self.quiet = 0
        self.before = []
        self.told = False                       # said that the next task waits for a download
        self.handled = False
        self.last = ""
        self.report = []                        # [task, how it went], in order, for the summary
        self.value = None                       # (number, unit) from the task just before, for "that" and "it"
        self.reply_before = None
        self.generation = 0
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._check)

    def active(self) -> bool:
        return self.timer.isActive()

    def add(self, tasks: list):
        window = self.window
        if not self.active():
            self.waiting, self.total, self.number, self.last = [], 0, 0, ""
            self.report, self.value = [], None
        room = task_list.MAX_TASKS - len(self.waiting)
        self.waiting += tasks[:room]
        self.total += len(tasks[:room])
        listed = "\n".join("%d. %s" % (n, t) for n, t in enumerate(tasks[:room], 1))
        text = ("Added to the list:\n" + listed) if self.active() else ("%d tasks, in this order:\n%s" % (self.total, listed))
        if tasks[room:]:
            text += "\nThe list holds %d. Not added: %s." % (task_list.MAX_TASKS, ", ".join(tasks[room:]))
        window.say("JazAI", "#8fd694", text)
        if not self.active():
            self.timer.start()
            self.handled = False
            self.before = list(window.voice_workers)
            if not any(getattr(window, name, None) for name in _BUSY):
                self._next()                    # otherwise the timer starts it when that work has ended

    def stop(self) -> int:
        left = len(self.waiting)
        self.waiting = []
        self.generation += 1                    # a reply still being written is dropped
        self.timer.stop()
        return left

    def _next(self):
        window = self.window
        if not self.waiting:
            self.timer.stop()
            still = " The download is still running; I will say when it is saved." if self._downloading() else ""
            done = sum(how != "not done" for _task, how in self.report)
            first = ("All tasks on the list are finished." if done == len(self.report)
                     else "The list has ended: %d of %d tasks done." % (done, len(self.report)))
            listed = "".join("\n%d. %s: %s" % (n, how.capitalize(), task) for n, (task, how) in enumerate(self.report, 1))
            window.say("JazAI", "#8fd694", first + still + listed)
            return
        if self._downloading() and self._reads_files(self.waiting[0]):
            if not self.told:
                self.told = True
                window.say("JazAI", "#8fd694", "The next task reads the files, so it waits for the download. "
                                               "Say \"stop all tasks\" to drop it.")
            self.quiet = 0
            return
        self.told = False
        task = self.waiting.pop(0)
        self.number += 1
        self.quiet = 0
        self.before = list(window.voice_workers)
        self.handled = False
        page = window.pages.currentIndex()
        window.say("JazAI", "#8fd694", "Task %d of %d: %s" % (self.number, self.total, task))
        value, self.value = self.value, None
        follows = task_list.follow_up(task) is not None
        command = task_list.follow_up(task, value) if follows else None
        self.report.append([task, "not done"])
        self.reply_before = getattr(window, "last_command_reply", None)
        window.listing_tasks = True
        try:
            if command:
                window.say("JazAI", "#8fd694", "That is: %s" % command)
            # "that" with no number to fill in is never handed to a rule, which would have to guess
            handled = (not follows or command) and window.try_command(command or task_list.tidy(task))
            if handled:
                self.handled = True
            elif task_list.writes(task):
                self._write(task)
            elif follows:
                window.say("JazAI", "#8fd694",
                           "I did not do this one: the task before gave no single number to use.")
            else:
                window.say("JazAI", "#8fd694",
                           "I did not do this one: I have no built-in action for it. Send it by itself to chat about it.")
        except Exception as error:              # one task that fails must not lose the rest of the list
            window.say("JazAI", "#8fd694", "I could not do that: %s" % error)
        finally:
            window.listing_tasks = False
            window.change_page(page)

    def _write(self, task):
        window, generation = self.window, self.generation
        request = task if not self.last else "%s\n\nResult of the task before, if it helps:\n%s" % (task, self.last[:1500])

        def work(_progress):
            window.services_ready.wait(600)
            return window.engine.complete(_RULES, request)

        def done(answer):
            if generation != self.generation:
                return
            self.last = answer
            self.report[-1][1] = "answered"          # words from the model; nothing was carried out
            window.engine.note_exchange(task, answer)
            window.say("JazAI", "#8fd694", answer)

        def failed(error):
            if generation == self.generation:
                window.say("JazAI", "#8fd694", error)

        window.run_voice_task(work, done, failed)

    def status(self) -> str:
        """What the list is doing, for "continue" while it is still going."""
        if not self.waiting:
            return "I am still on task %d of %d." % (self.number, self.total)
        return "I am still on the list. Next: %s" % self.waiting[0]

    def _downloading(self) -> bool:
        return getattr(self.window, "zim_stop", None) is not None

    def _reads_files(self, task) -> bool:
        request = guide_lookup.parse(task_list.tidy(task), self.window.engine.persona_settings["name"])
        return request is not None and request.kind in ("guide", "search")

    def _busy(self) -> bool:
        window = self.window
        return (QApplication.activeModalWidget() is not None or window.answering()
                or any(getattr(window, name, None) for name in _BUSY)
                or any(worker not in self.before and worker is not getattr(window, "zim_worker", None)
                       for worker in window.voice_workers))

    def _check(self):
        if self.window.closing:
            self.stop()
            return
        self.quiet = 0 if self._busy() else self.quiet + 1
        if self.quiet >= 3:                     # quiet for a moment: a follow-up question box has had time to open
            if self.handled:                    # read only now: a search or a calendar answers after it has started
                self.last = reply = self.window.last_command_reply
                new = reply is not self.reply_before       # not one left over from an earlier task
                self.value = task_list.result_of(reply) if new else None
                self.report[-1][1] = "not done" if new and _REFUSED.match(reply or "") else "done"
                self.handled = False
            self._next()
