"""Claim indexing: one normalized vector per claim (FTS5 is kept in sync by database triggers)."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..claims.extractor import EXTRACTOR_VERSION
from ..models import Claim, ClaimEmbedding, Filing
from .embeddings import EmbeddingUnavailable, claim_text, embed, model_name, to_blob

logger = logging.getLogger(__name__)


def index_filing_claims(session: Session, filing: Filing, *, force: bool = False) -> dict:
    name = model_name()
    claims = list(session.scalars(select(Claim).where(Claim.filing_id == filing.id, Claim.pipeline_version == EXTRACTOR_VERSION)))
    if not claims:
        return {"indexed": 0, "claims": 0}
    have = {
        cid: m for cid, m in session.execute(
            select(ClaimEmbedding.claim_id, ClaimEmbedding.model).where(ClaimEmbedding.claim_id.in_([c.id for c in claims]))
        ).all()
    }
    todo = [c for c in claims if force or have.get(c.id) != name]
    if not todo:
        return {"indexed": 0, "claims": len(claims), "model": name}
    try:
        vecs = embed([claim_text(c.subject, c.text) for c in todo])
    except EmbeddingUnavailable as exc:
        log(logger, logging.WARNING, "embeddings unavailable; keyword retrieval only", error=str(exc))
        return {"indexed": 0, "claims": len(claims), "embeddings_unavailable": str(exc)}
    for c, v in zip(todo, vecs):
        row = session.get(ClaimEmbedding, c.id)
        if row is None:
            session.add(ClaimEmbedding(claim_id=c.id, model=name, dim=int(v.shape[0]), vector=to_blob(v)))
        else:
            row.model, row.dim, row.vector = name, int(v.shape[0]), to_blob(v)
    session.flush()
    return {"indexed": len(todo), "claims": len(claims), "model": name, "dim": int(vecs.shape[1])}
