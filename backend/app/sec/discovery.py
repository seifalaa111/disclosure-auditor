"""Filing discovery from the SEC submissions API and persistence of company and filing metadata."""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import Company, Filing
from .client import SecClient
from .company_index import normalize_cik

logger = logging.getLogger(__name__)

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SUBMISSIONS_PAGE_URL = "https://data.sec.gov/submissions/{name}"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"

ANNUAL_FORMS = {"10-K", "10-K/A", "10-K405", "10-KT", "10-KT/A"}
QUARTERLY_FORMS = {"10-Q", "10-Q/A"}
CURRENT_FORMS = {"8-K", "8-K/A"}

# 8-K items relevant to disclosure consistency (financial obligations, impairments, non-reliance, litigation/other).
RELEVANT_8K_ITEMS = {
    "2.03": "Creation of a direct financial obligation",
    "2.04": "Triggering events that accelerate a financial obligation",
    "2.05": "Costs associated with exit or disposal activities",
    "2.06": "Material impairments",
    "4.02": "Non-reliance on previously issued financial statements",
    "8.01": "Other events",
}


@dataclass
class FilingRef:
    accession_number: str
    form: str
    filing_date: date
    report_date: date | None
    acceptance_datetime: str | None
    primary_document: str | None
    primary_doc_description: str | None
    items: str | None
    is_inline_xbrl: bool
    cik: str
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    fiscal_year_source: str | None = None
    relevant_items: list[str] = field(default_factory=list)

    @property
    def acc_nodash(self) -> str:
        return self.accession_number.replace("-", "")

    @property
    def index_url(self) -> str:
        base = ARCHIVE_BASE.format(cik_int=int(self.cik), acc_nodash=self.acc_nodash)
        return f"{base}/{self.accession_number}-index.htm"

    @property
    def primary_document_url(self) -> str | None:
        if not self.primary_document:
            return None
        base = ARCHIVE_BASE.format(cik_int=int(self.cik), acc_nodash=self.acc_nodash)
        return f"{base}/{self.primary_document}"


def _d(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _rows(block: dict, cik: str) -> list[FilingRef]:
    out: list[FilingRef] = []
    n = len(block.get("accessionNumber", []))
    for i in range(n):
        form = block["form"][i]
        items = (block.get("items") or [""] * n)[i] or None
        relevant = [it for it in (items or "").split(",") if it.strip() in RELEVANT_8K_ITEMS]
        out.append(
            FilingRef(
                accession_number=block["accessionNumber"][i],
                form=form,
                filing_date=date.fromisoformat(block["filingDate"][i]),
                report_date=_d((block.get("reportDate") or [None] * n)[i]),
                acceptance_datetime=(block.get("acceptanceDateTime") or [None] * n)[i],
                primary_document=(block.get("primaryDocument") or [None] * n)[i] or None,
                primary_doc_description=(block.get("primaryDocDescription") or [None] * n)[i] or None,
                items=items,
                is_inline_xbrl=bool((block.get("isInlineXBRL") or [0] * n)[i]),
                cik=cik,
                relevant_items=[r.strip() for r in relevant],
            )
        )
    return out


def fiscal_year_map(companyfacts: dict) -> dict[str, tuple[int, str]]:
    """Map accession -> (fiscal year, fiscal period) using the filing's DEI focus as recorded in company facts.

    The `fy` field of a company fact is the fiscal year of the filing that reported it, not the fact's own
    period, which is exactly what is needed to label the filing.
    """
    votes: dict[str, Counter] = {}
    for taxonomy in companyfacts.get("facts", {}).values():
        for concept in taxonomy.values():
            for unit_vals in concept.get("units", {}).values():
                for v in unit_vals:
                    accn, fy, fp = v.get("accn"), v.get("fy"), v.get("fp")
                    if accn and fy and fp:
                        votes.setdefault(accn, Counter())[(int(fy), str(fp))] += 1
    return {accn: c.most_common(1)[0][0] for accn, c in votes.items()}


def wanted(ref: FilingRef, forms: set[str]) -> bool:
    if ref.form in CURRENT_FORMS and ref.form in forms:
        return bool(ref.relevant_items)
    return ref.form in forms


def fetch_submissions(client: SecClient, cik: str, *, since: date | None = None) -> tuple[dict, list[FilingRef]]:
    """Return (raw submissions JSON, all filing references) including older paged history when needed."""
    cik = normalize_cik(cik)
    data = client.get(SUBMISSIONS_URL.format(cik=cik), kind="submissions").json()
    refs = _rows(data["filings"]["recent"], cik)
    for page in data["filings"].get("files", []):
        page_to = _d(page.get("filingTo"))
        if since is not None and page_to is not None and page_to < since:
            continue
        page_data = client.get(SUBMISSIONS_PAGE_URL.format(name=page["name"]), kind="submissions").json()
        refs.extend(_rows(page_data, cik))
    return data, refs


def discover(
    client: SecClient,
    cik: str,
    *,
    forms: set[str] | None = None,
    fy_from: int | None = None,
    fy_to: int | None = None,
    companyfacts: dict | None = None,
) -> tuple[dict, list[FilingRef]]:
    forms = forms or (ANNUAL_FORMS | QUARTERLY_FORMS | CURRENT_FORMS)
    since = date(fy_from - 1, 1, 1) if fy_from else None
    data, refs = fetch_submissions(client, cik, since=since)
    fymap = fiscal_year_map(companyfacts) if companyfacts else {}
    out: list[FilingRef] = []
    for ref in refs:
        if not wanted(ref, forms):
            continue
        if ref.accession_number in fymap:
            ref.fiscal_year, ref.fiscal_period = fymap[ref.accession_number]
            ref.fiscal_year_source = "companyfacts"
        elif ref.form in ANNUAL_FORMS and ref.report_date:
            # Unsafe for January/February year-end filers; flagged as derived and replaced by DEI on processing.
            ref.fiscal_year, ref.fiscal_period, ref.fiscal_year_source = ref.report_date.year, "FY", "derived"
        elif ref.report_date:
            ref.fiscal_year, ref.fiscal_year_source = ref.report_date.year, "derived"
        if fy_from and ref.fiscal_year and ref.fiscal_year < fy_from:
            continue
        if fy_to and ref.fiscal_year and ref.fiscal_year > fy_to:
            continue
        out.append(ref)
    out.sort(key=lambda r: r.filing_date, reverse=True)
    return data, out


def upsert_company(session: Session, submissions: dict) -> Company:
    cik = normalize_cik(submissions["cik"])
    company = session.scalar(select(Company).where(Company.cik == cik))
    if company is None:
        company = Company(cik=cik, name=submissions.get("name") or cik)
        session.add(company)
    company.name = submissions.get("name") or company.name
    company.tickers = list(submissions.get("tickers") or [])
    company.exchanges = [e for e in (submissions.get("exchanges") or []) if e]
    company.sic = submissions.get("sic") or None
    company.sic_description = submissions.get("sicDescription") or None
    company.fiscal_year_end = submissions.get("fiscalYearEnd") or None
    company.state_of_incorporation = submissions.get("stateOfIncorporation") or None
    company.submissions_fetched_at = datetime.now(timezone.utc)
    session.flush()
    return company


def upsert_filings(session: Session, company: Company, refs: list[FilingRef]) -> tuple[int, int]:
    """Insert unseen filings; never overwrite stored provenance. Returns (inserted, existing)."""
    existing = {
        f.accession_number: f
        for f in session.scalars(
            select(Filing).where(Filing.accession_number.in_([r.accession_number for r in refs]))
        )
    }
    inserted = 0
    for ref in refs:
        row = existing.get(ref.accession_number)
        if row is not None:
            # Only fill in a fiscal year that was unknown or derived; DEI-sourced values win.
            if ref.fiscal_year and row.fiscal_year_source in (None, "derived") and ref.fiscal_year_source == "companyfacts":
                row.fiscal_year, row.fiscal_period, row.fiscal_year_source = (
                    ref.fiscal_year,
                    ref.fiscal_period,
                    ref.fiscal_year_source,
                )
            continue
        session.add(
            Filing(
                company_id=company.id,
                accession_number=ref.accession_number,
                form=ref.form,
                filing_date=ref.filing_date,
                report_date=ref.report_date,
                acceptance_datetime=ref.acceptance_datetime,
                fiscal_year=ref.fiscal_year,
                fiscal_period=ref.fiscal_period,
                fiscal_year_source=ref.fiscal_year_source,
                primary_document=ref.primary_document,
                primary_doc_description=ref.primary_doc_description,
                items=ref.items,
                is_inline_xbrl=ref.is_inline_xbrl,
                index_url=ref.index_url,
                primary_document_url=ref.primary_document_url,
                status="discovered",
            )
        )
        inserted += 1
    session.flush()
    log(logger, logging.INFO, "filings upserted", cik=company.cik, inserted=inserted, existing=len(existing))
    return inserted, len(existing)
