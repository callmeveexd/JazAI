"""Runs the tasks of one message strictly one after another: the next starts when the one before has finished,
including its search, download or question box."""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from app.core import task_list

_BUSY = ("subtask_stop", "zim_stop", "web_busy", "teardown_busy", "home_action_busy")
_RULES = ("You do one task from the user's list and reply with the result only. You cannot run programs, open, download, "
          "send or change anything: if the task needs that, say you cannot do it. Never claim that you did.")


class TaskQueue(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.waiting = []
        self.total = self.number = self.quiet = 0
        self.before = []
        self.download = None                    # a download that was already running is not a task to wait for
        self.handled = False
        self.last = ""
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
            self.before, self.download = list(window.voice_workers), getattr(window, "zim_stop", None)
            if not any(getattr(window, name, None) for name in _BUSY if name != "zim_stop"):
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
            window.say("JazAI", "#8fd694", "All tasks on the list are finished.")
            return
        task = self.waiting.pop(0)
        self.number += 1
        self.quiet = 0
        self.before, self.download = list(window.voice_workers), getattr(window, "zim_stop", None)
        self.handled = False
        page = window.pages.currentIndex()
        window.say("JazAI", "#8fd694", "Task %d of %d: %s" % (self.number, self.total, task))
        window.listing_tasks = True
        try:
            handled = window.try_command(task_list.tidy(task))
            if handled:
                self.handled = True
            elif task_list.writes(task):
                self._write(task)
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
            window.engine.note_exchange(task, answer)
            window.say("JazAI", "#8fd694", answer)

        def failed(error):
            if generation == self.generation:
                window.say("JazAI", "#8fd694", error)

        window.run_voice_task(work, done, failed)

    def _busy(self) -> bool:
        window = self.window
        return (QApplication.activeModalWidget() is not None or window.answering()
                or any(getattr(window, name, None) for name in _BUSY if name != "zim_stop")
                or getattr(window, "zim_stop", None) not in (None, self.download)
                or any(worker not in self.before for worker in window.voice_workers))

    def _check(self):
        if self.window.closing:
            self.stop()
            return
        self.quiet = 0 if self._busy() else self.quiet + 1
        if self.quiet >= 3:                     # quiet for a moment: a follow-up question box has had time to open
            if self.handled:                    # read only now: a search or a calendar answers after it has started
                self.last = self.window.last_command_reply
            self._next()
