"""Run slow functions (file loading, analysis) in a background thread so the
user interface never freezes.

Usage::

    worker = Worker(job_id, pipeline.analyze, samples, sample_rate, params)
    worker.signals.finished.connect(on_finished)   # (job_id, result)
    worker.signals.failed.connect(on_failed)       # (job_id, message)
    thread_pool.start(worker)

Signals emitted from the worker thread are delivered to the GUI thread
automatically by Qt (queued connection).
"""

from __future__ import annotations

import traceback
from typing import Any, Callable

from ..audio_io import AudioError
from .qt_compat import QtCore, Signal


class WorkerSignals(QtCore.QObject):
    """Signals of a :class:`Worker` (QRunnable itself cannot emit signals)."""

    finished = Signal(int, object)  #: job id, return value
    failed = Signal(int, str)  #: job id, readable error message
    skipped = Signal(int)  #: job id; the job was outdated and did not run


class Worker(QtCore.QRunnable):
    """Calls ``fn(*args, **kwargs)`` on a thread-pool thread.

    ``should_run`` is an optional callable checked just before starting; if it
    returns False (e.g. because newer parameters arrived meanwhile), the job is
    skipped instead of wasting CPU time.
    """

    def __init__(
        self,
        job_id: int,
        fn: Callable[..., Any],
        *args: Any,
        should_run: Callable[[], bool] | None = None,
        **kwargs: Any,
    ):
        super().__init__()
        self.job_id = job_id
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.should_run = should_run
        self.signals = WorkerSignals()

    def run(self) -> None:
        if self.should_run is not None and not self.should_run():
            self.signals.skipped.emit(self.job_id)
            return
        try:
            result = self.fn(*self.args, **self.kwargs)
        except (AudioError, ValueError) as exc:
            # Expected problems: show the message as it is.
            self.signals.failed.emit(self.job_id, str(exc))
        except Exception as exc:  # noqa: BLE001 - report anything else, never crash
            traceback.print_exc()
            self.signals.failed.emit(self.job_id, f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(self.job_id, result)
