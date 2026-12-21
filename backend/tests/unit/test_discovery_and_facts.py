"""Discovery parsing, fiscal-year mapping, precision inference and job-queue idempotency.

Inputs here are small hand-written JSON structures shaped like SEC responses (synthetic).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.jobs import queue
from app.models import Company, Filing, FinancialFact
from app.sec.companyfacts import infer_steps, store_companyfacts, value_step
from app.sec.company_index import normalize_cik
from app.sec.discovery import FilingRef, _rows, fiscal_year_map, upsert_company, upsert_filings, wanted


def block(**cols):
    n = len(cols["accessionNumber"])
    base = {k: [None] * n for k in ["reportDate", "acceptanceDateTime", "primaryDocument", "primaryDocDescription", "items"]}
    base["isInlineXBRL"] = [1] * n
    base.update(cols)
    return base


def test_normalize_cik():
    assert normalize_cik(320193) == "0000320193"
    assert normalize_cik("CIK0000320193") == "0000320193"


def test_rows_parse_and_8k_relevance():
    b = block(
        accessionNumber=["0000320193-24-000123", "0000320193-24-000100", "0000320193-24-000090"],
        form=["10-K", "8-K", "8-K"],
        filingDate=["2024-11-01", "2024-10-31", "2024-05-02"],
        reportDate=["2024-09-28", "2024-10-31", "2024-05-02"],
        primaryDocument=["aapl-20240928.htm", "a.htm", "b.htm"],
        items=["", "2.02,9.01", "2.03,9.01"],
    )
    refs = _rows(b, "0000320193")
    assert refs[0].primary_document_url == "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm"
    assert refs[0].index_url.endswith("/000032019324000123/0000320193-24-000123-index.htm")
    forms = {"10-K", "8-K"}
    assert wanted(refs[0], forms)
    assert not wanted(refs[1], forms)  # earnings release only
    assert wanted(refs[2], forms) and refs[2].relevant_items == ["2.03"]


def test_fiscal_year_map_uses_filing_focus_not_fact_period():
    facts = {
        "facts": {
            "us-gaap": {
                "LongTermDebt": {
                    "units": {
                        "USD": [
                            # A later 10-Q reports a value for the prior fiscal year end; fy is the filing's year.
                            {"end": "2025-09-27", "val": 90700000000, "accn": "A-26-6", "fy": 2026, "fp": "Q1", "form": "10-Q"},
                            {"end": "2025-09-27", "val": 90678000000, "accn": "A-25-79", "fy": 2025, "fp": "FY", "form": "10-K"},
                            {"end": "2024-09-28", "val": 96662000000, "accn": "A-25-79", "fy": 2025, "fp": "FY", "form": "10-K"},
                        ]
                    }
                }
            }
        }
    }
    m = fiscal_year_map(facts)
    assert m["A-25-79"] == (2025, "FY")
    assert m["A-26-6"] == (2026, "Q1")


def test_value_step_and_filing_level_precision():
    assert value_step(Decimal("90678000000")) == Decimal("1000000")
    assert value_step(Decimal("90700000000")) == Decimal("100000000")
    assert value_step(Decimal("6.11")) == Decimal("0.01")
    # A round value in a filing reported in millions must NOT get a 500M tolerance.
    steps = infer_steps([("A", "USD", Decimal("2000000000")), ("A", "USD", Decimal("2345000000")), ("A", "USD", Decimal("106572000000"))])
    assert steps[("A", "USD")] == Decimal("1000000")


def _company(session):
    c = upsert_company(
        session, {"cik": "320193", "name": "Apple Inc.", "tickers": ["AAPL"], "exchanges": ["Nasdaq"], "fiscalYearEnd": "0928"}
    )
    return c


def test_upsert_filings_is_idempotent_and_preserves_provenance(session):
    c = _company(session)
    ref = FilingRef("0000320193-24-000123", "10-K", date(2024, 11, 1), date(2024, 9, 28), None, "aapl-20240928.htm", "10-K", None, True, c.cik, 2024, "FY", "companyfacts")
    assert upsert_filings(session, c, [ref]) == (1, 0)
    assert upsert_filings(session, c, [ref]) == (0, 1)
    f = session.query(Filing).one()
    assert f.fiscal_year == 2024 and f.fiscal_year_source == "companyfacts"
    assert f.primary_document_url.endswith("aapl-20240928.htm")


def test_store_companyfacts_inferred_tolerance_and_no_duplicates(session):
    c = _company(session)
    ref = FilingRef("A-25-79", "10-K", date(2025, 10, 31), date(2025, 9, 27), None, "x.htm", None, None, True, c.cik, 2025, "FY", "companyfacts")
    upsert_filings(session, c, [ref])
    data = {"facts": {"us-gaap": {"LongTermDebt": {"units": {"USD": [
        {"end": "2025-09-27", "val": 90678000000, "accn": "A-25-79", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-10-31"},
        {"end": "2024-09-28", "val": 96662000000, "accn": "A-25-79", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-10-31"},
        {"end": "2024-09-28", "val": 96000000000, "accn": "OTHER", "fy": 2025, "fp": "Q1", "form": "10-Q", "filed": "2025-01-31"},
    ]}}}}}
    r1 = store_companyfacts(session, c, data)
    r2 = store_companyfacts(session, c, data)
    assert r1["inserted"] == 2 and r2["inserted"] == 0
    facts = session.query(FinancialFact).all()
    assert all(f.tolerance == 500000.0 and f.tolerance_inferred for f in facts)


def test_enqueue_deduplicates_active_jobs(session):
    j1, c1 = queue.enqueue(session, "fetch_filing", "fetch:A", {"filing_id": 1})
    session.commit()
    j2, c2 = queue.enqueue(session, "fetch_filing", "fetch:A", {"filing_id": 1})
    assert c1 and not c2 and j1.id == j2.id
    claimed = queue.claim(session)
    assert claimed.id == j1.id and claimed.status == "running" and claimed.attempts == 1
    queue.complete(session, claimed, {"ok": True})
    j3, c3 = queue.enqueue(session, "fetch_filing", "fetch:A", {"filing_id": 1})
    assert c3 and j3.id != j1.id  # finished jobs do not block a new one


def test_failed_job_retries_with_backoff_then_fails(session):
    job, _ = queue.enqueue(session, "x", "k", {}, max_attempts=2)
    session.commit()
    j = queue.claim(session)
    queue.fail(session, j, "boom")
    assert j.status == "queued" and j.next_attempt_at is not None
    j.next_attempt_at = None
    session.commit()
    j = queue.claim(session)
    queue.fail(session, j, "boom again")
    assert j.status == "failed" and "boom again" in j.error


def test_interrupted_jobs_are_requeued(session):
    job, _ = queue.enqueue(session, "x", "k2", {})
    session.commit()
    queue.claim(session)
    assert queue.recover_interrupted(session) == 1
    session.refresh(job)
    assert job.status == "queued"
