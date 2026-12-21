"""Ingestion service: company refresh, filing document download, company-facts storage."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import Company, Filing, FilingDocument
from .client import SecClient, SecNotFound
from .companyfacts import fetch_companyfacts, store_companyfacts
from .company_index import normalize_cik
from .discovery import COMPANYFACTS_URL, discover, upsert_company, upsert_filings

logger = logging.getLogger(__name__)


def refresh_company(session: Session, client: SecClient, cik: str, *, fy_from: int | None = None) -> tuple[Company, dict]:
    """Fetch submissions (and company facts for fiscal-year labels), persist company and filings."""
    cik = normalize_cik(cik)
    try:
        facts = fetch_companyfacts(client, cik)
    except SecNotFound:
        facts = None  # Some filers have no XBRL facts; fiscal years fall back to derived values.
    submissions, refs = discover(client, cik, fy_from=fy_from, companyfacts=facts)
    company = upsert_company(session, submissions)
    inserted, existing = upsert_filings(session, company, refs)
    return company, {"filings_inserted": inserted, "filings_existing": existing, "has_companyfacts": facts is not None}


def ingest_companyfacts(session: Session, client: SecClient, company: Company) -> dict:
    try:
        data = fetch_companyfacts(client, company.cik)
    except SecNotFound:
        return {"inserted": 0, "note": "no XBRL company facts published for this filer"}
    return store_companyfacts(session, company, data)


def fetch_filing_document(session: Session, client: SecClient, filing: Filing) -> FilingDocument:
    """Download (or reuse from cache) the primary document. Idempotent per (filing, url)."""
    if not filing.primary_document_url:
        raise ValueError(f"Filing {filing.accession_number} has no primary document")
    doc = session.scalar(
        select(FilingDocument).where(FilingDocument.filing_id == filing.id, FilingDocument.url == filing.primary_document_url)
    )
    resp = client.get(filing.primary_document_url, kind="archive")
    if not resp.content.lstrip()[:200].lower().startswith((b"<", b"\xef\xbb\xbf<")):
        raise ValueError("Primary document is not HTML/XML")
    if doc is None:
        doc = FilingDocument(filing_id=filing.id, url=filing.primary_document_url, document_type="primary")
        session.add(doc)
    elif doc.sha256 and doc.sha256 != resp.sha256:
        # Archived documents are immutable; a different hash means a corrupted cache or upstream change.
        log(logger, logging.WARNING, "document hash changed", accession=filing.accession_number, old=doc.sha256, new=resp.sha256)
    doc.sha256 = resp.sha256
    doc.byte_size = len(resp.content)
    doc.content_type = resp.content_type
    doc.cache_path = str(resp.cache_path)
    doc.fetched_at = resp.fetched_at
    filing.status = "fetched" if filing.status in ("discovered", "queued", "fetching", "failed") else filing.status
    filing.ingested_at = filing.ingested_at or datetime.now(timezone.utc)
    filing.last_error = None
    session.flush()
    return doc


__all__ = ["refresh_company", "ingest_companyfacts", "fetch_filing_document", "COMPANYFACTS_URL"]
