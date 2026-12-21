"""LIVE tests against the real SEC EDGAR API. Run with: pytest -m live

They retrieve real metadata and documents and persist them in a temporary database.
"""
from __future__ import annotations

import pytest

from app.models import Filing, FilingDocument, FinancialFact
from app.sec.client import SecClient
from app.sec.company_index import CompanyIndex
from app.sec.ingest import fetch_filing_document, ingest_companyfacts, refresh_company

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client(live_settings):
    c = SecClient(live_settings)
    yield c
    c.close()


def test_ticker_and_name_search(client):
    idx = CompanyIndex(client)
    hits = idx.search("AAPL")
    assert hits[0].cik == "0000320193" and hits[0].match == "ticker_exact"
    names = idx.search("microsoft")
    assert any(h.cik == "0000789019" for h in names)


def test_discover_and_persist_apple_10k(session, client):
    company, info = refresh_company(session, client, "320193", fy_from=2021)
    session.commit()
    assert company.name == "Apple Inc." and "AAPL" in company.tickers and company.fiscal_year_end
    tenks = session.query(Filing).filter(Filing.form == "10-K").all()
    years = {f.fiscal_year for f in tenks}
    assert {2022, 2023, 2024}.issubset(years)
    fy24 = next(f for f in tenks if f.fiscal_year == 2024)
    assert fy24.accession_number == "0000320193-24-000123"
    assert fy24.fiscal_year_source == "companyfacts"
    assert fy24.primary_document_url.endswith("aapl-20240928.htm")
    # Idempotent re-run.
    _, info2 = refresh_company(session, client, "320193", fy_from=2021)
    assert info2["filings_inserted"] == 0


def test_fetch_real_document_and_facts(session, client):
    company, _ = refresh_company(session, client, "320193", fy_from=2023)
    session.commit()
    fy24 = session.query(Filing).filter(Filing.accession_number == "0000320193-24-000123").one()
    doc = fetch_filing_document(session, client, fy24)
    session.commit()
    assert doc.byte_size > 500_000 and len(doc.sha256) == 64
    assert fy24.status == "fetched" and fy24.ingested_at is not None
    doc2 = fetch_filing_document(session, client, fy24)
    assert doc2.id == doc.id and session.query(FilingDocument).count() == 1
    res = ingest_companyfacts(session, client, company)
    session.commit()
    assert res["inserted"] > 500
    ltd = (
        session.query(FinancialFact)
        .filter(FinancialFact.concept == "us-gaap:LongTermDebt", FinancialFact.filing_id == fy24.id)
        .all()
    )
    assert any(abs(f.value_float - 96_662_000_000) < 1 for f in ltd)


def test_january_year_end_filer_fiscal_year(session, client):
    """Walmart's fiscal year ends in late January; the label must come from its own DEI focus, not the calendar."""
    company, _ = refresh_company(session, client, "104169", fy_from=2023)
    session.commit()
    tenks = {f.report_date: f for f in session.query(Filing).filter(Filing.form == "10-K", Filing.company_id == company.id)}
    jan24 = [f for d, f in tenks.items() if d and d.year == 2024 and d.month == 1]
    assert jan24, "expected the 10-K for the year ended January 2024"
    f = jan24[0]
    assert f.fiscal_year_source == "companyfacts"
    # Walmart calls the year ended 2024-01-31 "fiscal 2024".
    assert f.fiscal_year == 2024


def test_job_pipeline_fetch_and_failure_tracking(session, live_settings):
    """Persistent job runs through the worker against SEC; a real 404 is recorded as a permanent failure."""
    from app.jobs import queue
    from app.jobs import handlers  # noqa: F401 - registers handlers
    from app.jobs.worker import run_one
    from app.models import IngestionJob
    from app.sec import client as client_mod

    c = SecClient(live_settings)
    client_mod.set_client(c)
    try:
        refresh_company(session, c, "320193", fy_from=2024)
        session.commit()
        fy24 = session.query(Filing).filter(Filing.accession_number == "0000320193-24-000123").one()
        job, created = queue.enqueue(session, "fetch_filing", f"fetch:{fy24.accession_number}", {"filing_id": fy24.id})
        dup, created2 = queue.enqueue(session, "fetch_filing", f"fetch:{fy24.accession_number}", {"filing_id": fy24.id})
        session.commit()
        assert created and not created2 and dup.id == job.id
        assert run_one() is True
        session.expire_all()
        job = session.get(IngestionJob, job.id)
        assert job.status == "succeeded" and job.result["bytes"] > 500_000

        # A filing folder that does not exist: SEC answers 404, which is permanent.
        bad = Filing(
            company_id=fy24.company_id,
            accession_number="0000320193-24-999999",
            form="10-K",
            filing_date=fy24.filing_date,
            index_url=fy24.index_url,
            primary_document_url="https://www.sec.gov/Archives/edgar/data/320193/000032019324999999/x.htm",
        )
        session.add(bad)
        session.commit()
        bj, _ = queue.enqueue(session, "fetch_filing", "fetch:bad", {"filing_id": bad.id})
        session.commit()
        run_one()
        session.expire_all()
        bj = session.get(IngestionJob, bj.id)
        bad = session.get(Filing, bad.id)
        assert bj.status == "failed" and "404" in bj.error and bj.attempts == 1
        assert bad.status == "failed" and "404" in bad.last_error

        # A missing file inside an existing folder: SEC answered 502 at one time and 404 later on
        # 2026-12-21 for the same URL. Whichever it answers, the outcome must match the status.
        odd = Filing(
            company_id=fy24.company_id,
            accession_number="0000320193-24-999998",
            form="10-K",
            filing_date=fy24.filing_date,
            index_url=fy24.index_url,
            primary_document_url=fy24.primary_document_url.replace("aapl-20240928.htm", "does-not-exist.htm"),
        )
        session.add(odd)
        session.commit()
        oj, _ = queue.enqueue(session, "fetch_filing", "fetch:odd", {"filing_id": odd.id})
        session.commit()
        run_one()
        session.expire_all()
        oj = session.get(IngestionJob, oj.id)
        if "404" in (oj.error or ""):
            assert oj.status == "failed" and oj.attempts == 1
        else:
            assert oj.status == "queued" and oj.attempts == 1 and "HTTP 5" in oj.error and oj.next_attempt_at is not None
    finally:
        client_mod.set_client(None)
        c.close()
