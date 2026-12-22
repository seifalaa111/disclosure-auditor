"""Single background worker thread that executes persisted jobs."""
from __future__ import annotations

import logging
import threading
import traceback
from typing import Callable

from ..db import session_factory
from ..logging_setup import log
from . import queue

logger = logging.getLogger(__name__)

Handler = Callable[..., dict | None]
HANDLERS: dict[str, Handler] = {}


class PermanentJobError(Exception):
    """Raised by handlers for failures that retrying cannot fix (for example a 404)."""


def handler(kind: str):
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return deco


def run_one(session_maker=None) -> bool:
    """Run at most one due job. Returns True if a job was processed."""
    sm = session_maker or session_factory()
    with sm() as session:
        job = queue.claim(session)
        if job is None:
            return False
        fn = HANDLERS.get(job.kind)
        if fn is None:
            queue.fail(session, job, f"No handler for job kind {job.kind}", retryable=False)
            return True
        log(logger, logging.INFO, "job start", job_id=job.id, kind=job.kind, attempt=job.attempts)
        try:
            result = fn(session, job)
        except PermanentJobError as exc:
            session.rollback()
            session.refresh(job)
            queue.fail(session, job, str(exc), retryable=False)
        except Exception as exc:  # noqa: BLE001 - every failure must be recorded on the job
            session.rollback()
            session.refresh(job)
            queue.fail(session, job, f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=4)}")
        else:
            queue.complete(session, job, result)
            log(logger, logging.INFO, "job done", job_id=job.id, kind=job.kind)
        return True


class Worker:
    def __init__(self, poll_interval: float = 1.0) -> None:
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        from . import handlers  # noqa: F401 - registers handlers

        with session_factory()() as s:
            n = queue.recover_interrupted(s)
            if n:
                log(logger, logging.WARNING, "re-queued interrupted jobs", count=n)
            from .upgrade import requeue_stale

            requeue_stale(s)
        self._thread = threading.Thread(target=self._loop, name="job-worker", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                worked = run_one()
            except Exception:  # noqa: BLE001
                logger.exception("worker loop error")
                worked = False
            if not worked:
                self._stop.wait(self.poll_interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
