"""LIVE (real Apple 10-Ks, local MiniLM and NLI): a debt investigation FY2023 -> FY2024 through the job queue."""
from __future__ import annotations

import pytest

from app.engine import classifier as C
from app.engine.run import start_run
from app.jobs import handlers  # noqa: F401
from app.jobs import queue
from app.jobs.worker import run_one
from app.models import Comparison, Filing, Finding, Investigation, InvestigationRun
from app.sec import client as client_mod
from app.sec.client import SecClient
from app.sec.ingest import refresh_company

pytestmark = pytest.mark.live
ACCS = ("0000320193-23-000106", "0000320193-24-000123")


def _prepare(session, live_settings):
    c = SecClient(live_settings)
    client_mod.set_client(c)
    try:
        refresh_company(session, c, "320193", fy_from=2022)
        session.commit()
        for acc in ACCS:
            f = session.query(Filing).filter_by(accession_number=acc).one()
            queue.enqueue(session, "fetch_filing", f"fetch:{acc}", {"filing_id": f.id, "process": True}, filing_id=f.id)
            session.commit()
        while run_one():
            pass
    finally:
        client_mod.set_client(None)
        c.close()
    session.expire_all()
    return [session.query(Filing).filter_by(accession_number=a).one() for a in ACCS]


def _run(session, filings, topic):
    inv = Investigation(company_id=filings[0].company_id, title=f"Apple {topic}", topic_key=topic, fiscal_year_from=2023, fiscal_year_to=2024,
                        filing_ids=[f.id for f in filings], config={})
    session.add(inv)
    session.commit()
    run = start_run(session, inv)
    session.commit()
    queue.enqueue(session, "run_investigation", f"run:{run.id}", {"run_id": run.id})
    session.commit()
    while run_one():
        pass
    session.expire_all()
    run = session.get(InvestigationRun, run.id)
    assert run.status == "succeeded", run.error
    return run, session.query(Finding).filter_by(run_id=run.id).all()


def test_apple_debt_investigation(session, live_settings):
    filings = _prepare(session, live_settings)
    assert all(f.status == "processed" for f in filings)
    run, findings = _run(session, filings, "debt")
    cats = [f.category for f in findings]
    assert C.NUMERICAL_INCONSISTENCY not in cats and C.POTENTIAL_CONTRADICTION not in cats
    # Commercial paper 6.0B -> 10.0B is a change with a borrowing explanation.
    cp = next(f for f in findings if f.numeric_comparison.get("concept") == "us-gaap:CommercialPaper")
    assert cp.category == C.MATERIAL_CHANGE
    debt = next(c for c in cp.checks if c["check"] == "debt_repayment")
    assert debt["found"] and "Possible new borrowing" in debt["note"]
    # Term debt decrease: repayments reconcile, and the principal sentence is attached, not duplicated.
    ltd = next(f for f in findings if f.numeric_comparison.get("concept") == "us-gaap:LongTermDebt")
    note = next(c for c in ltd.checks if c["check"] == "debt_repayment")["note"]
    assert note.startswith("Possible repayment") and "reconciles" in note
    principal_texts = [f for f in findings if f.later_claim_id and "aggregate principal amount" in (f.evidence[-1].quote if f.evidence else "")]
    assert not [f for f in principal_texts if f.category == C.MATERIAL_CHANGE and f.later_fact_id is None]
    for f in findings:
        assert len(f.checks) == 10 and f.status == "unreviewed" and f.signal in ("low", "medium", "high")
        assert all(e.verified for e in f.evidence if e.role in ("earlier", "later") and e.end_offset > e.start_offset)
        assert "fraud" not in (f.title + f.explanation).lower()
    # No numeric comparison between different measurement bases became a finding.
    for comp in session.query(Comparison).filter_by(run_id=run.id, kind="text_pair"):
        for p in (comp.numeric or {}).get("pairs", []):
            assert p["earlier"]["basis"] == p["later"]["basis"]
    assert run.counts["dropped_unverified"] == 0


def test_apple_cybersecurity_new_item_1c(session, live_settings):
    filings = _prepare(session, live_settings)
    run, findings = _run(session, filings, "cybersecurity")
    new = [f for f in findings if f.category == C.MATERIAL_CHANGE and f.alignment.get("new_disclosure")]
    assert new and any(f.evidence[0].label.endswith("Item 1C") for f in new)
    assert not [f for f in findings if f.category == C.POTENTIAL_CONTRADICTION]
