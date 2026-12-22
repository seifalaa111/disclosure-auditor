"""Analyst review state machine (SOLUTION_DESIGN section 7).

Statuses: unreviewed (initial), confirmed, rejected, legitimate_change, not_comparable, needs_investigation. Any status
may move to any other by an explicit analyst action. Every action appends an immutable ReviewEvent; the current status
is cached on the finding. Actions:
- status:  set new_status; requires expected_status (optimistic concurrency, 409 when stale).
- comment: note only, status unchanged.
- undo:    appends an event that reverts the latest analyst decision not already undone (across runs; carry-overs skipped).

A review addressed to a finding from a superseded run is recorded on the finding with the same fingerprint in the
investigation's latest succeeded run (the one the analyst's lists show), and the response says so. If the latest run
no longer contains that finding, the event is recorded on the original finding and flagged."""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from ..models import Finding, InvestigationRun, ReviewEvent

STATUSES = ("unreviewed", "confirmed", "rejected", "legitimate_change", "not_comparable", "needs_investigation")
STATUS_LABELS = {"unreviewed": "Unreviewed", "confirmed": "Confirmed discrepancy", "rejected": "Rejected (incorrect candidate)",
                 "legitimate_change": "Legitimate change", "not_comparable": "Not comparable", "needs_investigation": "Needs investigation"}
ACTIONS = ("status", "comment", "undo")
MAX_NOTE = 4000
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ReviewError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


@dataclass
class ReviewResult:
    event: ReviewEvent
    finding: Finding
    requested_finding_id: int
    resolved_to_latest: bool
    not_in_latest_run: bool
    replayed: bool = False


def latest_run(session: Session, investigation_id: int) -> InvestigationRun | None:
    return session.scalar(select(InvestigationRun).where(InvestigationRun.investigation_id == investigation_id, InvestigationRun.status == "succeeded")
                          .order_by(InvestigationRun.run_number.desc()).limit(1))


def _clean_note(note: str | None) -> str | None:
    if note is None:
        return None
    note = _CTRL.sub("", note).strip()
    if len(note) > MAX_NOTE:
        raise ReviewError("validation", f"Note is longer than {MAX_NOTE} characters")
    return note or None


INVESTIGATION_LOCK = text("UPDATE investigations SET archived_at = archived_at "
                          "WHERE id = (SELECT investigation_id FROM findings WHERE id = :id)")


def apply(session: Session, finding_id: int, action: str, *, new_status: str | None = None, note: str | None = None,
          expected_status: str | None = None, actor: str = "analyst", request_id: str | None = None) -> ReviewResult:
    if action not in ACTIONS:
        raise ReviewError("validation", f"Unknown action {action!r}; expected one of {', '.join(ACTIONS)}")
    note = _clean_note(note)
    actor = (_CTRL.sub("", actor or "").strip() or "analyst")[:80]
    if actor == "system":
        raise ReviewError("validation", "The actor name 'system' is reserved for automatic events")
    try:
        # Lock the finding's investigation before reading anything, so the latest-run resolution and the status check
        # below see every committed run and review. The engine's persist step takes the same lock first. On SQLite any
        # write takes the database lock; on PostgreSQL this row lock is what serialises a review with a run's persist.
        session.execute(INVESTIGATION_LOCK, {"id": finding_id})
        session.execute(text("UPDATE findings SET status = status WHERE id = :id"), {"id": finding_id})
        requested = session.scalar(select(Finding).where(Finding.id == finding_id).execution_options(populate_existing=True))
        if requested is None:
            raise ReviewError("not_found", f"Finding {finding_id} does not exist")
        if request_id:
            # Checked after taking the write lock, so two concurrent submissions with the same key cannot both pass.
            prior = session.scalar(select(ReviewEvent).where(ReviewEvent.request_id == request_id))
            if prior is not None:
                pf = session.get(Finding, prior.finding_id)
                if pf is None or pf.investigation_id != requested.investigation_id or pf.fingerprint != requested.fingerprint:
                    raise ReviewError("conflict", "This Idempotency-Key was already used for a different finding", {"request_id": request_id})
                session.rollback()
                return ReviewResult(prior, pf, finding_id, pf.id != finding_id, False, replayed=True)
        target, resolved, missing = requested, False, False
        latest = latest_run(session, requested.investigation_id)
        if latest is not None and requested.run_id != latest.id:
            newer = session.scalar(select(Finding).where(Finding.run_id == latest.id, Finding.fingerprint == requested.fingerprint)
                                   .execution_options(populate_existing=True))
            if newer is not None:
                target, resolved = newer, True
            else:
                missing = True
        current = target.status
        if action == "comment":
            if not note:
                raise ReviewError("validation", "A comment needs a note")
            ev = ReviewEvent(finding_id=target.id, action="comment", previous_status=current, new_status=None, note=note, actor=actor,
                             request_id=request_id)
        else:
            if expected_status is None:
                raise ReviewError("validation", "expected_status is required for status changes")
            if action == "status":
                if new_status not in STATUSES:
                    raise ReviewError("validation", f"Unknown status {new_status!r}; expected one of {', '.join(STATUSES)}")
                if new_status == current:
                    raise ReviewError("validation", f"Finding is already {new_status}")
                to = new_status
            else:  # undo
                last = undo_target(session, target)
                if last is None:
                    raise ReviewError("validation", "There is no analyst decision to undo")
                to = last.previous_status or "unreviewed"
            res = session.execute(update(Finding).where(Finding.id == target.id, Finding.status == expected_status).values(status=to)
                                  .execution_options(synchronize_session=False))
            if res.rowcount != 1:
                raise ReviewError("conflict", f"Status changed since you loaded it: it is now {current}, not {expected_status}",
                                  {"current_status": current, "finding_id": target.id})
            ev = ReviewEvent(finding_id=target.id, action=action, previous_status=current, new_status=to, note=note, actor=actor,
                             request_id=request_id)
        session.add(ev)
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(target)
    return ReviewResult(ev, target, finding_id, resolved, missing)


def undo_target(session: Session, finding: Finding) -> ReviewEvent | None:
    """The analyst decision an undo reverts. Decisions are a stack over the fingerprint's whole history (all runs):
    each status event pushes, each undo pops, so repeated undos walk back one decision at a time (an undo never acts
    as a redo). System carry-over events are not decisions and are skipped."""
    stack: list[ReviewEvent] = []
    for ev in history(session, finding):
        if ev.action == "status":
            stack.append(ev)
        elif ev.action == "undo" and stack:
            stack.pop()
    return stack[-1] if stack else None


def history(session: Session, finding: Finding) -> list[ReviewEvent]:
    """Every event for this finding's fingerprint across all runs of its investigation, oldest first."""
    ids = select(Finding.id).where(Finding.investigation_id == finding.investigation_id, Finding.fingerprint == finding.fingerprint)
    return list(session.scalars(select(ReviewEvent).where(ReviewEvent.finding_id.in_(ids)).order_by(ReviewEvent.created_at, ReviewEvent.id)))
