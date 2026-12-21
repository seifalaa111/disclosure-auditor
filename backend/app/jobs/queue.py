"""Persistent job queue stored in the database.

- enqueue() is idempotent: while a job with the same dedupe key is queued or running,
  the existing job is returned (enforced by a partial unique index as well).
- claim() atomically moves one due job to running.
- Failures are retried with exponential backoff until max_attempts; then status=failed
  with the error kept for the UI.
- On startup, jobs left in `running` by a crashed process are re-queued.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import IngestionJob

logger = logging.getLogger(__name__)

ACTIVE = ("queued", "running")


def now() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(
    session: Session,
    kind: str,
    dedupe_key: str,
    payload: dict,
    *,
    filing_id: int | None = None,
    run_id: int | None = None,
    max_attempts: int = 3,
) -> tuple[IngestionJob, bool]:
    """Return (job, created)."""
    existing = session.scalar(
        select(IngestionJob).where(IngestionJob.dedupe_key == dedupe_key, IngestionJob.status.in_(ACTIVE))
    )
    if existing is not None:
        return existing, False
    job = IngestionJob(
        kind=kind,
        dedupe_key=dedupe_key,
        payload=payload,
        filing_id=filing_id,
        run_id=run_id,
        max_attempts=max_attempts,
        status="queued",
        next_attempt_at=now(),
    )
    session.add(job)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(IngestionJob).where(IngestionJob.dedupe_key == dedupe_key, IngestionJob.status.in_(ACTIVE))
        )
        if existing is None:
            raise
        return existing, False
    return job, True


def claim(session: Session) -> IngestionJob | None:
    candidates = session.scalars(
        select(IngestionJob)
        .where(
            IngestionJob.status == "queued",
            or_(IngestionJob.next_attempt_at.is_(None), IngestionJob.next_attempt_at <= now()),
        )
        .order_by(IngestionJob.id)
        .limit(5)
    ).all()
    for job in candidates:
        res = session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job.id, IngestionJob.status == "queued")
            .values(status="running", started_at=now(), attempts=IngestionJob.attempts + 1)
        )
        session.commit()
        if res.rowcount == 1:
            session.refresh(job)
            return job
    return None


def complete(session: Session, job: IngestionJob, result: dict | None) -> None:
    job.status = "succeeded"
    job.result = result or {}
    job.error = None
    job.finished_at = now()
    session.commit()


def fail(session: Session, job: IngestionJob, error: str, *, retryable: bool = True) -> None:
    job.error = error[:4000]
    if retryable and job.attempts < job.max_attempts:
        job.status = "queued"
        job.next_attempt_at = now() + timedelta(seconds=min(300, 5 * 2 ** (job.attempts - 1)))
        log(logger, logging.WARNING, "job retry scheduled", job_id=job.id, attempts=job.attempts, error=error[:300])
    else:
        job.status = "failed"
        job.finished_at = now()
        log(logger, logging.ERROR, "job failed", job_id=job.id, kind=job.kind, error=error[:300])
    session.commit()


def recover_interrupted(session: Session) -> int:
    res = session.execute(
        update(IngestionJob).where(IngestionJob.status == "running").values(status="queued", next_attempt_at=now())
    )
    session.commit()
    return res.rowcount or 0


def retry(session: Session, job: IngestionJob) -> IngestionJob:
    """Manual retry of a failed job: creates a fresh job with the same dedupe key and payload."""
    new, _ = enqueue(
        session, job.kind, job.dedupe_key, job.payload, filing_id=job.filing_id, run_id=job.run_id, max_attempts=job.max_attempts
    )
    return new
