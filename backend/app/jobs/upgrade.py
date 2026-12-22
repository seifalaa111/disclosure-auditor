"""Filings processed by an older claim extractor.

Claims are versioned (Claim.pipeline_version). Old versions stay in the database because earlier findings cite them,
but runs, search and indexing read only the current version. A processed filing with claims of an older version and
none of the current one is "stale": it must be re-processed before a run can use it, and the worker re-queues it at start.
"""
from __future__ import annotations

import logging

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from ..claims.extractor import EXTRACTOR_VERSION
from ..logging_setup import log
from ..models import Claim, Filing, FilingDocument
from . import queue

logger = logging.getLogger(__name__)


def stale_filing_ids(session: Session, filing_ids: list[int] | None = None) -> set[int]:
    old = exists().where(Claim.filing_id == Filing.id, Claim.pipeline_version != EXTRACTOR_VERSION)
    cur = exists().where(Claim.filing_id == Filing.id, Claim.pipeline_version == EXTRACTOR_VERSION)
    stmt = select(Filing.id).where(Filing.status == "processed", old, ~cur)
    if filing_ids is not None:
        if not filing_ids:
            return set()
        stmt = stmt.where(Filing.id.in_(filing_ids))
    return set(session.scalars(stmt))


def requeue_stale(session: Session) -> int:
    n = 0
    for fid in sorted(stale_filing_ids(session)):
        f = session.get(Filing, fid)
        doc = session.scalar(select(FilingDocument).where(FilingDocument.filing_id == fid))
        if doc is None:
            continue
        _, created = queue.enqueue(session, "process_filing", f"process:{f.accession_number}",
                                   {"filing_id": f.id, "document_id": doc.id, "reason": f"claim extractor {EXTRACTOR_VERSION}"},
                                   filing_id=f.id)
        if created:
            f.status, f.status_detail = "queued", f"re-processing for claim extractor {EXTRACTOR_VERSION}"
            n += 1
    session.commit()
    if n:
        log(logger, logging.WARNING, "re-queued filings processed by an older claim extractor", count=n, version=EXTRACTOR_VERSION)
    return n
