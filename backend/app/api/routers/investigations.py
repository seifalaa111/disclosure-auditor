"""Investigations, runs, ledger, reports, findings, evidence and analyst reviews."""
from __future__ import annotations

import re

from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...jobs.upgrade import stale_filing_ids
from ... import settings_store
from ...engine import classifier as C
from ...engine.run import start_run
from ...jobs import queue
from ...llm.explain import explain_finding, get_provider
from ...models import Claim, Company, Filing, FilingDocument, Finding, Investigation, InvestigationRun
from ...reports.report import gather, to_html, to_markdown
from ...retrieval.topics import TOPICS
from ...review import service as review
from .. import serialize as S
from ..deps import DB, Page, get_app_settings, get_or_404, page_params, paginate
from ..errors import ApiError
from .sources import company_by_cik

router = APIRouter()
COMPARISON_FORMS = ("10-K", "10-KT")
ENGINE_CONFIG_KEYS = {"change_threshold", "point_threshold", "use_nli"}


def latest_run_ids():
    """Subquery: id of the latest succeeded run of every investigation."""
    ranked = (select(InvestigationRun.id, InvestigationRun.investigation_id,
                     func.row_number().over(partition_by=InvestigationRun.investigation_id, order_by=InvestigationRun.run_number.desc()).label("rn"))
              .where(InvestigationRun.status == "succeeded").subquery())
    return select(ranked.c.id).where(ranked.c.rn == 1)


def _active_run(session: Session, inv_id: int) -> InvestigationRun | None:
    return session.scalar(select(InvestigationRun).where(InvestigationRun.investigation_id == inv_id, InvestigationRun.status.in_(("queued", "running"))).limit(1))


def _comparison_filings(session: Session, inv: Investigation) -> list[Filing]:
    return [f for f in (session.get(Filing, i) for i in inv.filing_ids or []) if f is not None]


# --- investigations -------------------------------------------------------------------------------


class InvestigationCreate(BaseModel):
    cik: str = Field(min_length=1, max_length=13)
    topic_key: str = Field(min_length=1, max_length=60)
    topic_query: str | None = Field(None, max_length=400)
    fiscal_year_from: int = Field(ge=1993, le=2100)
    fiscal_year_to: int = Field(ge=1993, le=2100)
    title: str | None = Field(None, max_length=300)
    config: dict[str, Any] = Field(default_factory=dict)


@router.post("/investigations", status_code=201)
def create_investigation(req: InvestigationCreate, session: Session = DB):
    co = company_by_cik(session, req.cik)
    if req.fiscal_year_to < req.fiscal_year_from:
        raise ApiError(400, "validation", "fiscal_year_to is before fiscal_year_from")
    if req.topic_key != "custom" and req.topic_key not in TOPICS:
        raise ApiError(400, "validation", f"Unknown topic {req.topic_key!r}", {"topics": sorted(TOPICS) + ["custom"]})
    if req.topic_key == "custom" and not (req.topic_query and req.topic_query.strip()):
        raise ApiError(400, "validation", "A custom topic needs topic_query")
    bad = set(req.config) - ENGINE_CONFIG_KEYS
    if bad:
        raise ApiError(400, "validation", f"Unsupported config keys: {', '.join(sorted(bad))}", {"allowed": sorted(ENGINE_CONFIG_KEYS)})
    cfg, errors = settings_store.validate(req.config)
    if errors:
        raise ApiError(400, "validation", "Invalid config values", errors)
    filings = list(session.scalars(select(Filing).where(Filing.company_id == co.id, Filing.form.in_(COMPARISON_FORMS),
                                                         Filing.fiscal_year >= req.fiscal_year_from, Filing.fiscal_year <= req.fiscal_year_to)
                                   .order_by(Filing.fiscal_year, Filing.filing_date)))
    by_year: dict[int, Filing] = {}
    for f in filings:  # one original annual report per fiscal year (the earliest filed)
        by_year.setdefault(f.fiscal_year, f)
    chosen = [by_year[y] for y in sorted(by_year)]
    if len(chosen) < 2:
        raise ApiError(409, "conflict", f"Needs at least two annual reports in FY{req.fiscal_year_from}-FY{req.fiscal_year_to}; found {len(chosen)}",
                       {"found": [f.accession_number for f in chosen]})
    topic_label = TOPICS[req.topic_key].label if req.topic_key in TOPICS else "Custom question"
    inv = Investigation(company_id=co.id, title=(req.title or f"{co.name}: {topic_label}, FY{req.fiscal_year_from}-FY{req.fiscal_year_to}")[:300],
                        topic_key=req.topic_key, topic_query=(req.topic_query or None), fiscal_year_from=req.fiscal_year_from,
                        fiscal_year_to=req.fiscal_year_to, filing_ids=[f.id for f in chosen], config=cfg)
    session.add(inv)
    session.commit()
    return _investigation_detail(session, inv)


def _current_run(session: Session, inv_id: int) -> InvestigationRun | None:
    return session.scalar(select(InvestigationRun).where(InvestigationRun.investigation_id == inv_id)
                          .order_by(InvestigationRun.run_number.desc()).limit(1))


def _investigation_detail(session: Session, inv: Investigation) -> dict:
    latest = review.latest_run(session, inv.id)
    d = S.investigation(inv, latest, session.get(Company, inv.company_id), _current_run(session, inv.id))
    filings = _comparison_filings(session, inv)
    d["filings"] = [S.filing(f) for f in filings]
    stale = stale_filing_ids(session, [f.id for f in filings])
    d["unprocessed"] = [f.accession_number for f in filings if f.status != "processed" or f.id in stale]
    d["ready"] = not d["unprocessed"]
    d["runs"] = [S.run(r) for r in session.scalars(select(InvestigationRun).where(InvestigationRun.investigation_id == inv.id).order_by(InvestigationRun.run_number.desc()))]
    if latest:
        cats, stats = {}, {}
        for cat, st in session.execute(select(Finding.category, Finding.status).where(Finding.run_id == latest.id)):
            cats[cat] = cats.get(cat, 0) + 1
            stats[st] = stats.get(st, 0) + 1
        d["latest_counts"] = {"by_category": cats, "by_status": stats}
    return d


@router.get("/investigations")
def list_investigations(cik: str | None = None, include_archived: bool = False, page: Page = Depends(page_params), session: Session = DB):
    stmt = select(Investigation)
    if cik:
        stmt = stmt.where(Investigation.company_id == company_by_cik(session, cik).id)
    if not include_archived:
        stmt = stmt.where(Investigation.archived_at.is_(None))
    return paginate(session, stmt.order_by(Investigation.created_at.desc(), Investigation.id.desc()), page,
                    lambda i: S.investigation(i, review.latest_run(session, i.id), session.get(Company, i.company_id), _current_run(session, i.id)))


@router.get("/investigations/{inv_id}")
def get_investigation(inv_id: int, session: Session = DB):
    return _investigation_detail(session, get_or_404(session, Investigation, inv_id, "Investigation"))


@router.delete("/investigations/{inv_id}")
def archive_investigation(inv_id: int, session: Session = DB):
    inv = get_or_404(session, Investigation, inv_id, "Investigation")
    if inv.archived_at is None:
        inv.archived_at = datetime.now(timezone.utc)
        session.commit()
    return {"id": inv.id, "archived": True, "archived_at": inv.archived_at}


@router.post("/investigations/{inv_id}/runs", status_code=202)
def run_investigation(inv_id: int, session: Session = DB):
    inv = get_or_404(session, Investigation, inv_id, "Investigation")
    if inv.archived_at is not None:
        raise ApiError(409, "conflict", "Investigation is archived")
    active = _active_run(session, inv.id)
    if active is not None:
        raise ApiError(409, "conflict", f"Run {active.run_number} is already {active.status}", {"run": S.run(active)})
    cf = _comparison_filings(session, inv)
    stale = stale_filing_ids(session, [f.id for f in cf])
    unprocessed = [f.accession_number for f in cf if f.status != "processed" or f.id in stale]
    if unprocessed:
        raise ApiError(409, "conflict", "Some filings are not processed yet; ingest them first", {"unprocessed": unprocessed})
    run = start_run(session, inv)
    session.flush()
    job, _ = queue.enqueue(session, "run_investigation", f"run:{run.id}", {"run_id": run.id}, run_id=run.id, max_attempts=2)
    session.commit()
    return {"run": S.run(run), "job_id": job.id}


@router.get("/runs/{run_id}")
def get_run(run_id: int, session: Session = DB):
    return S.run(get_or_404(session, InvestigationRun, run_id, "Run"))


@router.get("/investigations/{inv_id}/ledger")
def ledger(inv_id: int, session: Session = DB):
    """Every finding fingerprint across all succeeded runs: where it appeared, its category per run, and its current status."""
    inv = get_or_404(session, Investigation, inv_id, "Investigation")
    runs = list(session.scalars(select(InvestigationRun).where(InvestigationRun.investigation_id == inv.id, InvestigationRun.status == "succeeded")
                                .order_by(InvestigationRun.run_number)))
    latest_id = runs[-1].id if runs else None
    rows: dict[str, dict] = {}
    run_no = {r.id: r.run_number for r in runs}
    for f in session.scalars(select(Finding).where(Finding.run_id.in_(list(run_no))).order_by(Finding.run_id)):
        e = rows.setdefault(f.fingerprint, {"fingerprint": f.fingerprint, "display_id": f"F-{f.seq:04d}", "appearances": []})
        e["appearances"].append({"run_number": run_no[f.run_id], "finding_id": f.id, "category": f.category, "status": f.status, "signal": f.signal})
        e.update(title=f.title, category=f.category, status=f.status, last_finding_id=f.id, in_latest_run=f.run_id == latest_id)
    items = sorted(rows.values(), key=lambda r: (not r["in_latest_run"], r["display_id"]))
    return {"investigation_id": inv.id, "runs": [S.run(r) for r in runs], "items": items}


@router.get("/investigations/{inv_id}/report")
def report(inv_id: int, format: Literal["md", "html"] = "md", run: int | None = None, session: Session = DB):
    inv = get_or_404(session, Investigation, inv_id, "Investigation")
    data = gather(session, inv, run)
    name = f"disclosure-review-{inv.id}-run{data['run'].run_number}"
    if format == "html":
        return HTMLResponse(to_html(data), headers={"Content-Disposition": f'inline; filename="{name}.html"',
                                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
    return PlainTextResponse(to_markdown(data), media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}.md"'})


# --- findings ---------------------------------------------------------------------------------------


@router.get("/findings")
def list_findings(investigation: int | None = None, run: int | None = None, category: str | None = None, status: str | None = None,
                  signal: str | None = None, include_not_comparable: bool = False, q: str | None = Query(None, max_length=200),
                  sort: Literal["signal", "seq", "category", "status"] = "signal", page: Page = Depends(page_params), session: Session = DB):
    stmt = select(Finding)
    if run is not None:
        r = get_or_404(session, InvestigationRun, run, "Run")
        if investigation is not None and r.investigation_id != investigation:
            raise ApiError(400, "validation", "run does not belong to that investigation")
        stmt = stmt.where(Finding.run_id == r.id)
    else:
        stmt = stmt.where(Finding.run_id.in_(latest_run_ids()))
        if investigation is not None:
            stmt = stmt.where(Finding.investigation_id == investigation)
        else:
            stmt = stmt.where(Finding.investigation_id.in_(select(Investigation.id).where(Investigation.archived_at.is_(None))))
    if category:
        stmt = stmt.where(Finding.category.in_(category.split(",")))
    elif not include_not_comparable:
        stmt = stmt.where(Finding.category != C.NOT_COMPARABLE)
    if status:
        stmt = stmt.where(Finding.status.in_(status.split(",")))
    if signal:
        stmt = stmt.where(Finding.signal.in_(signal.split(",")))
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Finding.title.like(like, escape="\\") | Finding.subject.like(like, escape="\\"))
    order = {"signal": (Finding.signal_score.desc(), Finding.seq), "seq": (Finding.seq,), "category": (Finding.category, Finding.signal_score.desc()),
             "status": (Finding.status, Finding.signal_score.desc())}[sort]
    return paginate(session, stmt.order_by(*order), page, S.finding_summary)


def _claim_brief(session: Session, claim_id: int | None) -> dict | None:
    if not claim_id:
        return None
    c = session.get(Claim, claim_id)
    if c is None:
        return None
    return {"id": c.id, "text": c.text, "subject": c.subject, "claim_type": c.claim_type, "modality": c.modality, "period": c.period,
            "section_code": c.section_code, "fiscal_year": c.fiscal_year, "filing_id": c.filing_id, "start_offset": c.start_offset, "end_offset": c.end_offset}


@router.get("/findings/{finding_id}")
def get_finding(finding_id: int, session: Session = DB):
    f = get_or_404(session, Finding, finding_id, "Finding")
    latest = review.latest_run(session, f.investigation_id)
    d = S.finding_detail(f, session.get(Company, f.company_id),
                         {"earlier": _claim_brief(session, f.earlier_claim_id), "later": _claim_brief(session, f.later_claim_id)})
    d["is_latest_run"] = latest is not None and latest.id == f.run_id
    if latest is not None and latest.id != f.run_id:
        newer = session.scalar(select(Finding.id).where(Finding.run_id == latest.id, Finding.fingerprint == f.fingerprint))
        d["latest_finding_id"] = newer
    return d


@router.get("/findings/{finding_id}/evidence")
def finding_evidence(finding_id: int, context_chars: int = Query(300, ge=0, le=2000), session: Session = DB):
    f = get_or_404(session, Finding, finding_id, "Finding")
    out = []
    for e in f.evidence:
        doc = session.get(FilingDocument, e.document_id)
        filing = session.get(Filing, e.filing_id)
        text = (doc.canonical_text or "") if doc else ""
        recheck = text[e.start_offset:e.end_offset] == e.quote if e.end_offset > e.start_offset else None
        out.append({**S.evidence(e), "accession_number": filing.accession_number if filing else None,
                    "form": filing.form if filing else None, "fiscal_year": filing.fiscal_year if filing else None,
                    "context_before": text[max(0, e.start_offset - context_chars):e.start_offset],
                    "context_after": text[e.end_offset:e.end_offset + context_chars], "reverified_now": recheck})
    return {"finding_id": f.id, "items": out}


class ReviewRequest(BaseModel):
    action: Literal["status", "comment", "undo"]
    new_status: str | None = None
    note: str | None = Field(None, max_length=review.MAX_NOTE)
    expected_status: str | None = None
    actor: str | None = Field(None, max_length=80)


_IDEM_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


@router.post("/findings/{finding_id}/reviews", status_code=201)
def post_review(finding_id: int, req: ReviewRequest, request: Request, response: Response, session: Session = DB):
    """Record a decision or comment. Send an Idempotency-Key header (8-64 characters, e.g. a UUID) so a retried or
    double-submitted request returns the original event (HTTP 200, replayed=true) instead of adding a second one.
    With per-analyst tokens the actor is the token's analyst; the body's actor is ignored."""
    key = request.headers.get("idempotency-key")
    if key is not None and not _IDEM_RE.match(key):
        raise ApiError(400, "validation", "Idempotency-Key must be 8-64 letters, digits, '-' or '_'")
    ident = getattr(request.state, "identity", None)
    actor = (ident.actor if ident is not None and ident.actor else None) or req.actor or "analyst"
    res = review.apply(session, finding_id, req.action, new_status=req.new_status, note=req.note,
                       expected_status=req.expected_status, actor=actor, request_id=key)
    if res.replayed:
        response.status_code = 200
    return {"event": S.review_event(res.event), "finding": S.finding_summary(res.finding), "requested_finding_id": res.requested_finding_id,
            "resolved_to_latest_run": res.resolved_to_latest, "not_in_latest_run": res.not_in_latest_run, "replayed": res.replayed}


@router.get("/findings/{finding_id}/reviews")
def get_reviews(finding_id: int, session: Session = DB):
    f = get_or_404(session, Finding, finding_id, "Finding")
    return {"finding_id": f.id, "status": f.status, "items": [S.review_event(e) for e in review.history(session, f)]}


@router.get("/review-queue")
def review_queue(investigation: int | None = None, sort: Literal["oldest", "signal"] = "oldest", page: Page = Depends(page_params), session: Session = DB):
    """Grouped by investigation, oldest first (UI spec screen G); sort=signal ranks by the heuristic signal instead."""
    stmt = (select(Finding).where(Finding.run_id.in_(latest_run_ids()), Finding.status.in_(("unreviewed", "needs_investigation")),
                                  Finding.category != C.NOT_COMPARABLE,
                                  Finding.investigation_id.in_(select(Investigation.id).where(Investigation.archived_at.is_(None)))))
    if investigation is not None:
        stmt = stmt.where(Finding.investigation_id == investigation)
    if sort == "signal":
        return paginate(session, stmt.order_by(Finding.signal_score.desc(), Finding.id), page, S.finding_summary)
    # Display numbers are assigned in order of first appearance, so seq order is oldest-first within an investigation.
    return paginate(session, stmt.order_by(Finding.investigation_id, Finding.seq), page, S.finding_summary)


@router.post("/findings/{finding_id}/explain")
def explain(finding_id: int, request: Request, refresh: bool = False, session: Session = DB):
    """Draft an advisory explanation with the configured AI provider. 503 with the reason when none can be called
    (no provider, missing key). Provider failures are returned as a stored `failed` result with an error_kind; the
    finding's category, explanation and review status never change. refresh=true ignores a cached result."""
    from ...llm import registry

    f = get_or_404(session, Finding, finding_id, "Finding")
    settings = settings_store.effective_settings(session, get_app_settings(request))
    ok, reason = registry.availability(settings)
    if not ok:
        raise ApiError(503, "unavailable", reason or "AI explanations are unavailable; the rules-based explanation stands",
                       {"provider": settings.llm_provider})
    result = explain_finding(session, f, get_provider(settings), settings, run_id=f.run_id, use_cache=not refresh)
    session.commit()
    return {"finding_id": f.id, "llm": result}