"""Companies, filing discovery and ingestion, filing details, jobs, claims, topics."""
from __future__ import annotations

import re
import threading

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...claims.extractor import EXTRACTOR_VERSION
from ...jobs import queue
from ...models import Claim, Company, Filing, FilingDocument, FilingSection, FinancialFact, FinancialTable, IngestionJob
from ...processing.pipeline import PIPELINE_VERSION
from ...retrieval.topics import TOPICS
from ...sec.client import get_client
from ...sec.company_index import CompanyIndex, normalize_cik
from ...sec.discovery import ANNUAL_FORMS
from .. import serialize as S
from ..deps import DB, Page, get_or_404, page_params, paginate
from ..errors import ApiError

router = APIRouter()
_index_lock = threading.Lock()


def _index(request: Request) -> CompanyIndex:
    with _index_lock:
        idx = getattr(request.app.state, "company_index", None)
        if idx is None:
            idx = request.app.state.company_index = CompanyIndex(get_client())
        return idx


def company_by_cik(session: Session, cik: str) -> Company:
    norm = parse_cik(cik)
    co = session.scalar(select(Company).where(Company.cik == norm))
    if co is None:
        raise ApiError(404, "not_found", f"Company {norm} is not known yet; search for it and refresh it first")
    return co


def filing_by_accession(session: Session, accession: str) -> Filing:
    f = session.scalar(select(Filing).where(Filing.accession_number == accession))
    if f is None:
        raise ApiError(404, "not_found", f"Filing {accession} is not known")
    return f


def current_document(session: Session, f: Filing) -> FilingDocument | None:
    return session.scalar(select(FilingDocument).where(FilingDocument.filing_id == f.id, FilingDocument.document_type == "primary")
                          .order_by(FilingDocument.id.desc()).limit(1))


# --- companies ------------------------------------------------------------------------------------


@router.get("/companies/search")
def search_companies(request: Request, q: str = Query(..., min_length=1, max_length=100), limit: int = Query(10, ge=1, le=25), session: Session = DB):
    matches = _index(request).search(q, limit=limit)
    known = {c.cik for c in session.scalars(select(Company).where(Company.cik.in_([m.cik for m in matches])))} if matches else set()
    return {"items": [{"cik": m.cik, "ticker": m.ticker, "name": m.name, "match": m.match, "known": m.cik in known} for m in matches]}


@router.get("/companies")
def list_companies(page: Page = Depends(page_params), session: Session = DB):
    return paginate(session, select(Company).order_by(Company.name), page, S.company)


@router.get("/companies/{cik}")
def get_company(cik: str, session: Session = DB):
    co = company_by_cik(session, cik)
    counts = {}
    for st, in session.execute(select(Filing.status).where(Filing.company_id == co.id)):
        counts[st] = counts.get(st, 0) + 1
    return {**S.company(co), "filing_status_counts": counts}


_CIK_RE = re.compile(r"^(?:CIK)?\d{1,10}$", re.I)


def parse_cik(cik: str) -> str:
    """Strict at the API boundary: up to 10 digits, optionally prefixed with CIK."""
    if not _CIK_RE.match(str(cik).strip()):
        raise ApiError(400, "validation", f"{cik!r} is not a CIK (up to 10 digits)")
    return normalize_cik(cik)


@router.post("/companies/{cik}/refresh", status_code=202)
def refresh(cik: str, fy_from: int | None = Query(None, ge=1993, le=2100), session: Session = DB):
    """Queue a refresh of the company's SEC submissions and facts. It runs as a job because large filers need tens of
    SEC requests (a cold JPMorgan refresh measured 21 s for all history, 10 s from FY2022). Poll GET /jobs/{id}."""
    norm = parse_cik(cik)
    job, created = queue.enqueue(session, "refresh_company", f"refresh:{norm}", {"cik": norm, "fy_from": fy_from}, max_attempts=3)
    session.commit()
    return {"job": S.columns(job), "created": created}


@router.get("/companies/{cik}/filings")
def company_filings(cik: str, forms: str | None = Query(None, description="Comma-separated, e.g. 10-K,8-K"),
                    fy_from: int | None = Query(None, ge=1993, le=2100), fy_to: int | None = Query(None, ge=1993, le=2100),
                    page: Page = Depends(page_params), session: Session = DB):
    """Filings already discovered for the company, with their local processing status. Reads the database only;
    POST /companies/{cik}/refresh fetches new filings from SEC."""
    norm = parse_cik(cik)
    co = session.scalar(select(Company).where(Company.cik == norm))
    if co is None:
        raise ApiError(404, "not_found", f"Company {norm} has not been fetched from SEC yet", {"refresh": f"/api/companies/{norm}/refresh"})
    stmt = select(Filing).where(Filing.company_id == co.id)
    if forms:
        stmt = stmt.where(Filing.form.in_([f.strip().upper() for f in forms.split(",") if f.strip()]))
    if fy_from:
        stmt = stmt.where(Filing.fiscal_year >= fy_from)
    if fy_to:
        stmt = stmt.where(Filing.fiscal_year <= fy_to)
    return {"company": S.company(co), **paginate(session, stmt.order_by(Filing.filing_date.desc()), page, S.filing)}


# --- ingestion and jobs --------------------------------------------------------------------------


class IngestRequest(BaseModel):
    cik: str = Field(min_length=1, max_length=13)
    accessions: list[str] = Field(min_length=1, max_length=40)
    process: bool = True


@router.post("/filings/ingest", status_code=202)
def ingest(req: IngestRequest, session: Session = DB):
    co = company_by_cik(session, req.cik)
    out, missing = [], []
    for acc in dict.fromkeys(a.strip() for a in req.accessions):
        f = session.scalar(select(Filing).where(Filing.accession_number == acc, Filing.company_id == co.id))
        if f is None:
            missing.append(acc)
            continue
        job, created = queue.enqueue(session, "fetch_filing", f"fetch:{acc}", {"filing_id": f.id, "process": req.process}, filing_id=f.id)
        if created and f.status in ("discovered", "failed"):
            f.status = "queued"
        out.append({"accession": acc, "job": S.columns(job), "created": created})
    if missing and not out:
        raise ApiError(404, "not_found", "None of the accessions belong to this company", {"missing": missing})
    session.commit()
    return {"items": out, "missing": missing}


@router.get("/jobs")
def list_jobs(status: str | None = None, kind: str | None = None, filing: str | None = None, page: Page = Depends(page_params), session: Session = DB):
    stmt = select(IngestionJob)
    if status:
        stmt = stmt.where(IngestionJob.status.in_(status.split(",")))
    if kind:
        stmt = stmt.where(IngestionJob.kind == kind)
    if filing:
        stmt = stmt.where(IngestionJob.filing_id == filing_by_accession(session, filing).id)
    return paginate(session, stmt.order_by(IngestionJob.id.desc()), page, S.columns)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, session: Session = DB):
    return S.columns(get_or_404(session, IngestionJob, job_id, "Job"))


@router.post("/jobs/{job_id}/retry", status_code=202)
def retry_job(job_id: int, session: Session = DB):
    job = get_or_404(session, IngestionJob, job_id, "Job")
    if job.status != "failed":
        raise ApiError(409, "conflict", f"Only failed jobs can be retried; this job is {job.status}")
    new = queue.retry(session, job)
    session.commit()
    return S.columns(new)


# --- filings --------------------------------------------------------------------------------------


@router.get("/filings")
def list_filings(cik: str | None = None, form: str | None = None, fiscal_year: int | None = None, status: str | None = None,
                 page: Page = Depends(page_params), session: Session = DB):
    stmt = select(Filing)
    if cik:
        stmt = stmt.where(Filing.company_id == company_by_cik(session, cik).id)
    if form:
        stmt = stmt.where(Filing.form.in_([x.strip().upper() for x in form.split(",")]))
    if fiscal_year:
        stmt = stmt.where(Filing.fiscal_year == fiscal_year)
    if status:
        stmt = stmt.where(Filing.status.in_(status.split(",")))
    return paginate(session, stmt.order_by(Filing.filing_date.desc()), page, lambda f: S.filing(f, f.company))


@router.get("/filings/{accession}")
def get_filing(accession: str, session: Session = DB):
    f = filing_by_accession(session, accession)
    doc = current_document(session, f)
    d = S.filing(f, f.company)
    d["document"] = S.columns(doc) if doc else None
    d["is_annual"] = f.form in ANNUAL_FORMS
    if doc:
        d["counts"] = {
            "sections": session.query(FilingSection).filter_by(document_id=doc.id, pipeline_version=PIPELINE_VERSION).count(),
            "tables": session.query(FinancialTable).filter_by(document_id=doc.id).count(),
            "facts": session.query(FinancialFact).filter_by(filing_id=f.id).count(),
            "claims": session.query(Claim).filter_by(filing_id=f.id, pipeline_version=EXTRACTOR_VERSION).count(),
        }
    return d


@router.get("/filings/{accession}/sections")
def filing_sections(accession: str, session: Session = DB):
    f = filing_by_accession(session, accession)
    doc = current_document(session, f)
    if doc is None:
        return {"items": []}
    rows = session.scalars(select(FilingSection).where(FilingSection.document_id == doc.id, FilingSection.pipeline_version == PIPELINE_VERSION)
                           .order_by(FilingSection.start_offset))
    return {"items": [{**S.columns(s), "length": s.end_offset - s.start_offset} for s in rows]}


@router.get("/sections/{section_id}")
def get_section(section_id: int, with_text: bool = False, session: Session = DB):
    sec = get_or_404(session, FilingSection, section_id, "Section")
    d = S.columns(sec)
    if with_text:
        doc = session.get(FilingDocument, sec.document_id)
        d["text"] = (doc.canonical_text or "")[sec.start_offset:sec.end_offset]
    return d


@router.get("/documents/{document_id}/text")
def document_text(document_id: int, start: int = Query(..., ge=0), end: int = Query(..., ge=1), session: Session = DB):
    """A slice of the canonical text (what offsets in evidence refer to). At most 20,000 characters."""
    if end <= start or end - start > 20_000:
        raise ApiError(400, "validation", "end must be greater than start and the slice at most 20000 characters")
    doc = get_or_404(session, FilingDocument, document_id, "Document")
    text = doc.canonical_text or ""
    return {"document_id": doc.id, "start": start, "end": min(end, len(text)), "length": len(text), "text": text[start:end]}


@router.get("/filings/{accession}/tables")
def filing_tables(accession: str, page: Page = Depends(page_params), session: Session = DB):
    f = filing_by_accession(session, accession)
    doc = current_document(session, f)
    if doc is None:
        return {"items": [], "page": page.page, "page_size": page.page_size, "total": 0, "pages": 1}
    from ...processing.pipeline import PIPELINE_VERSION
    # Only the current table extraction: older pipeline versions stay stored for provenance but are not listed twice.
    q = select(FinancialTable).where(FinancialTable.document_id == doc.id, FinancialTable.pipeline_version == PIPELINE_VERSION)
    return paginate(session, q.order_by(FinancialTable.ordinal), page, S.columns)


@router.get("/filings/{accession}/facts")
def filing_facts(accession: str, concept: str | None = None, page: Page = Depends(page_params), session: Session = DB):
    f = filing_by_accession(session, accession)
    stmt = select(FinancialFact).where(FinancialFact.filing_id == f.id)
    if concept:
        stmt = stmt.where(FinancialFact.concept == concept)
    return paginate(session, stmt.order_by(FinancialFact.concept, FinancialFact.period_end), page, S.columns)


# --- claims and topics ----------------------------------------------------------------------------


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/claims")
def list_claims(filing: str | None = None, section: str | None = None, type: str | None = None, modality: str | None = None,
                q: str | None = Query(None, max_length=200), page: Page = Depends(page_params), session: Session = DB):
    stmt = select(Claim).where(Claim.pipeline_version == EXTRACTOR_VERSION)
    if filing:
        stmt = stmt.where(Claim.filing_id == filing_by_accession(session, filing).id)
    if section:
        stmt = stmt.where(Claim.section_code == section)
    if type:
        stmt = stmt.where(Claim.claim_type == type)
    if modality:
        stmt = stmt.where(Claim.modality == modality)
    if q:
        stmt = stmt.where(or_(Claim.text.like(_like(q), escape="\\"), Claim.subject.like(_like(q), escape="\\")))
    return paginate(session, stmt.order_by(Claim.filing_id, Claim.start_offset), page, S.columns)


@router.get("/claims/{claim_id}")
def get_claim(claim_id: int, session: Session = DB):
    c = get_or_404(session, Claim, claim_id, "Claim")
    f = session.get(Filing, c.filing_id)
    return {**S.columns(c), "filing": {"accession_number": f.accession_number, "form": f.form, "fiscal_year": f.fiscal_year, "url": f.primary_document_url}}


@router.get("/topics")
def list_topics():
    return {"items": [t.as_dict() for t in TOPICS.values()] + [{"key": "custom", "label": "Custom question", "custom": True}]}
