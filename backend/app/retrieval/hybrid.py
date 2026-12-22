"""Hybrid retrieval over one filing's claims: dense (MiniLM cosine) + BM25 (FTS5) fused with
reciprocal rank fusion, then metadata boosts (claim type, canonical subject, section) and a
relevance floor. Every hit carries the components that ranked it, for the "why matched" view.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..claims.extractor import EXTRACTOR_VERSION
from ..models import Claim, ClaimEmbedding, Filing
from .embeddings import EmbeddingUnavailable, embed, from_blob, model_name
from .topics import Topic, fts_query

RRF_K = 60
DENSE_FLOOR = 0.30  # cosine; below this a claim must have keyword + metadata support to be kept
DENSE_STRONG = 0.45  # cosine at which a claim is kept on semantics alone
STOP = set("""a an the and or of to in on for by with as at from that this these those is are was were be been being it its
their our we company company's which who whom whose has have had not no can could may might will would should also such
other than into over under within during including include includes certain any all each more most less""".split())


@dataclass
class Hit:
    claim_id: int
    score: float
    dense: float | None
    dense_rank: int | None
    bm25_rank: int | None
    boosts: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _vectors(session: Session, claim_ids: list[int]) -> tuple[list[int], np.ndarray | None]:
    if not claim_ids:
        return [], None
    rows = session.execute(
        select(ClaimEmbedding.claim_id, ClaimEmbedding.dim, ClaimEmbedding.vector).where(
            ClaimEmbedding.claim_id.in_(claim_ids), ClaimEmbedding.model == model_name()
        )
    ).all()
    if not rows:
        return [], None
    ids = [r[0] for r in rows]
    mat = np.vstack([from_blob(r[2], r[1]) for r in rows])
    return ids, mat


def claim_vectors(session: Session, claim_ids: list[int]) -> dict[int, np.ndarray]:
    ids, mat = _vectors(session, claim_ids)
    return {} if mat is None else {cid: mat[i] for i, cid in enumerate(ids)}


def to_tsquery_text(match: str) -> str | None:
    """The FTS5 expression this module builds ("a" OR "b c" OR "d"*) as PostgreSQL to_tsquery text (a | b <-> c | d:*)."""
    parts = []
    for phrase, star in re.findall(r'"([^"]+)"(\*?)', match):
        toks = [t for t in re.findall(r"[a-z0-9]+", phrase.lower())]
        if not toks:
            continue
        parts.append(" <-> ".join(toks) + (":*" if star and len(toks) == 1 else ""))
    return " | ".join(f"({p})" for p in parts) if parts else None


def _bm25(session: Session, filing_id: int, match: str | None, limit: int = 200) -> list[int]:
    if not match:
        return []
    params = {"q": match, "fid": filing_id, "lim": limit, "ver": EXTRACTOR_VERSION}
    if session.get_bind().dialect.name == "postgresql":
        from ..schema_extras import PG_FTS_EXPR

        params["q"] = to_tsquery_text(match)
        if not params["q"]:
            return []
        expr = PG_FTS_EXPR.replace("subject", "c.subject").replace(" text)", " c.text)")
        sql = (f"SELECT c.id FROM claims c WHERE {expr} @@ to_tsquery('english', :q) AND c.filing_id = :fid "
               f"AND c.pipeline_version = :ver ORDER BY ts_rank_cd({expr}, to_tsquery('english', :q)) DESC LIMIT :lim")
        try:
            with session.begin_nested():  # a failed statement must not abort the caller's transaction
                rows = session.execute(text(sql), params).all()
        except Exception:  # noqa: BLE001 - a query the parser rejects degrades to dense only, as on SQLite
            return []
        return [r[0] for r in rows]
    try:
        rows = session.execute(
            text(
                "SELECT f.rowid FROM claims_fts f JOIN claims c ON c.id = f.rowid "
                "WHERE claims_fts MATCH :q AND c.filing_id = :fid AND c.pipeline_version = :ver ORDER BY bm25(claims_fts) LIMIT :lim"
            ),
            params,
        ).all()
    except Exception:  # noqa: BLE001 - malformed MATCH from custom text degrades to dense only
        return []
    return [r[0] for r in rows]


def keyword_match_for_text(s: str, max_terms: int = 10) -> str | None:
    words = []
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", s.lower()):
        w = w.strip("-")
        if w in STOP or w in words or len(w) < 4:
            continue
        words.append(w)
        if len(words) >= max_terms:
            break
    return " OR ".join(f'"{w}"' for w in words) if words else None


def search_filing(
    session: Session,
    filing: Filing,
    *,
    query: str,
    match: str | None,
    topic: Topic | None = None,
    sections: tuple[str, ...] | None = None,
    k: int = 40,
    dense_floor: float = DENSE_FLOOR,
    query_vec: np.ndarray | None = None,
) -> tuple[list[Hit], dict]:
    """Ranked claims of one filing for a query. Returns (hits, trace)."""
    claims = {c.id: c for c in session.scalars(select(Claim).where(Claim.filing_id == filing.id, Claim.pipeline_version == EXTRACTOR_VERSION))}
    trace: dict = {"filing_id": filing.id, "claims_searched": len(claims), "dense": "ok", "match": match}
    if not claims:
        return [], trace
    dense_scores: dict[int, float] = {}
    ids, mat = _vectors(session, list(claims))
    if mat is not None and query.strip():
        try:
            qv = query_vec if query_vec is not None else embed([query])[0]
            sims = mat @ qv
            for cid, s in zip(ids, sims):
                dense_scores[cid] = float(s)
        except EmbeddingUnavailable as exc:
            trace["dense"] = f"unavailable: {exc}"
    else:
        trace["dense"] = "no vectors for this filing" if mat is None else "no query"
    strong = max(DENSE_STRONG, dense_floor)
    dense_order = sorted(dense_scores, key=lambda c: -dense_scores[c])
    dense_rank = {cid: i + 1 for i, cid in enumerate(dense_order)}
    bm = _bm25(session, filing.id, match)
    bm_rank = {cid: i + 1 for i, cid in enumerate(bm)}
    trace["bm25_hits"] = len(bm)

    hits: list[Hit] = []
    for cid in set(dense_order[: max(k * 3, 120)]) | set(bm):
        c = claims.get(cid)
        if c is None:
            continue
        if sections and c.section_code not in sections and not (c.section_code.startswith("8") and "8" in sections):
            continue
        d = dense_scores.get(cid)
        score = 0.0
        reasons = []
        if cid in dense_rank:
            score += 1.0 / (RRF_K + dense_rank[cid])
        if cid in bm_rank:
            score += 1.0 / (RRF_K + bm_rank[cid])
            reasons.append(f"keyword rank {bm_rank[cid]}")
        boosts = {}
        if topic is not None:
            if c.claim_type in topic.claim_types or any(t in topic.claim_types for t in (c.secondary_types or [])):
                boosts["claim_type"] = 0.006
                reasons.append(f"claim type {c.claim_type}")
            if c.subject in topic.subjects:
                boosts["subject"] = 0.012
                reasons.append(f"subject '{c.subject}'")
            if c.section_code in topic.sections:
                boosts["section"] = 0.003
        score += sum(boosts.values())
        # Relevance floor: strong semantics alone, or weaker semantics backed by keyword and metadata.
        supported = cid in bm_rank and (boosts.get("subject") or boosts.get("claim_type"))
        if d is None:
            keep = bool(supported)
        else:
            keep = d >= strong or (d >= dense_floor and (supported or boosts.get("subject")))
        if not keep:
            continue
        if d is not None:
            reasons.insert(0, f"semantic similarity {d:.2f}")
        hits.append(Hit(cid, round(score, 6), None if d is None else round(d, 4), dense_rank.get(cid), bm_rank.get(cid), boosts, reasons))
    hits.sort(key=lambda h: -h.score)
    trace["kept"] = len(hits[:k])
    trace["below_floor"] = max(0, len(set(dense_order[: max(k * 3, 120)]) | set(bm)) - len(hits))
    return hits[:k], trace


def search_topic(session: Session, filing: Filing, topic: Topic, k: int = 40) -> tuple[list[Hit], dict]:
    return search_filing(session, filing, query=topic.query, match=fts_query(topic), topic=topic, sections=topic.sections, k=k)


def find_counterpart(session: Session, filing: Filing, claim: Claim, vec: np.ndarray | None, k: int = 5) -> tuple[list[Hit], dict]:
    """Filing-wide search for a statement (all sections, relaxed floor): the second search before an omission."""
    return search_filing(
        session, filing, query=claim.text, match=keyword_match_for_text(claim.text), topic=None, sections=None,
        k=k, dense_floor=0.5, query_vec=vec,
    )
