"""Run long jobs (scans, heat scans, moves) off the interface thread."""
from __future__ import annotations

import logging
import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal, Slot

log = logging.getLogger(__name__)


class Job(QObject):
    """Wraps a function f(progress, should_stop) -> result.

    progress(*args) is forwarded as the `progress` signal (args as a tuple).
    """

    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[Callable[..., None], Callable[[], bool]], Any]):
        super().__init__()
        self._fn = fn
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def run(self) -> None:
        try:
            result = self._fn(lambda *a: self.progress.emit(a), self._stop.is_set)
        except Exception as e:  # report, never crash the window
            log.exception("Background job failed")
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=4)}")
            return
        self.finished.emit(result)


class JobRunner(QObject):
    """Keeps one job at a time per owner and cleans its thread up afterwards.

    Callbacks always run on the interface thread: the job's signals are received by
    this object's slots (which live on the interface thread), never by bare lambdas.
    """

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.thread: QThread | None = None
        self.job: Job | None = None
        self._cb = (None, None, None)
        self._threads: dict[QThread, Job] = {}  # keep references until each thread has fully stopped
        self._active = False                     # a job is running and hasn't reported back yet

    @property
    def busy(self) -> bool:
        return self._active

    def start(self, fn, on_progress=None, on_done=None, on_fail=None) -> Job:
        if self.busy:
            raise RuntimeError("A job is already running")
        job = Job(fn)
        th = QThread()
        job.moveToThread(th)
        self._cb = (on_progress, on_done, on_fail)
        th.started.connect(job.run)
        job.progress.connect(self._progress)
        job.finished.connect(self._finished)
        job.failed.connect(self._failed)
        job.finished.connect(th.quit)
        job.failed.connect(th.quit)
        th.finished.connect(self._cleanup)
        self._threads[th] = job
        self.thread, self.job = th, job
        self._active = True
        th.start()
        return job

    @Slot(object)
    def _progress(self, args) -> None:
        if self._cb[0]:
            self._cb[0](args)

    @Slot(object)
    def _finished(self, result) -> None:
        self._active = False
        if self._cb[1]:
            self._cb[1](result)

    @Slot(str)
    def _failed(self, err: str) -> None:
        self._active = False
        if self._cb[2]:
            self._cb[2](err)
        else:
            log.error("Background job failed: %s", err)

    def stop(self) -> None:
        if self.job:
            self.job.stop()

    def wait(self, ms: int = 10000) -> None:
        for th in list(self._threads):
            th.wait(ms)

    @Slot()
    def _cleanup(self) -> None:
        th = self.sender()
        if isinstance(th, QThread):
            job = self._threads.pop(th, None)
            if job is not None:
                job.deleteLater()
            th.deleteLater()
            if th is self.thread:
                self.thread, self.job = None, None
