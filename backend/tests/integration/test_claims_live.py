"""LIVE: claims extracted from real Apple 10-Ks through the job pipeline, with provenance."""
from __future__ import annotations

import pytest

from app.claims.extractor import EXTRACTOR_VERSION
from app.jobs import handlers  # noqa: F401 - registers handlers
from app.jobs import queue
from app.jobs.worker import run_one
from app.models import Claim, EvidencePassage, Filing, FilingDocument, FilingSection, IngestionJob
from app.sec import client as client_mod
from app.sec.client import SecClient
from app.sec.ingest import refresh_company

pytestmark = pytest.mark.live
ACC24, ACC23 = "0000320193-24-000123", "0000320193-23-000106"


@pytest.fixture()
def live_client(live_settings):
    c = SecClient(live_settings)
    client_mod.set_client(c)
    yield c
    client_mod.set_client(None)
    c.close()


def _run_pipeline(session, accession):
    f = session.query(Filing).filter_by(accession_number=accession).one()
    queue.enqueue(session, "fetch_filing", f"fetch:{accession}", {"filing_id": f.id, "process": True}, filing_id=f.id)
    session.commit()
    while run_one():
        pass
    session.expire_all()
    return session.query(Filing).filter_by(accession_number=accession).one()


def test_job_pipeline_extracts_traceable_claims(session, live_client):
    refresh_company(session, live_client, "320193", fy_from=2023)
    session.commit()
    f = _run_pipeline(session, ACC24)
    jobs = session.query(IngestionJob).order_by(IngestionJob.id).all()
    assert [(j.kind, j.status) for j in jobs] == [("fetch_filing", "succeeded"), ("process_filing", "succeeded")]
    assert f.status == "processed"
    report = jobs[1].result["claims"]
    assert report["claims"] > 300 and report["claims_rejected"] == {}

    doc = session.query(FilingDocument).filter_by(filing_id=f.id).one()
    claims = session.query(Claim).filter_by(filing_id=f.id, pipeline_version=EXTRACTOR_VERSION).all()
    text = doc.canonical_text
    for c in claims:
        assert text[c.start_offset:c.end_offset] == c.text
        p = session.get(EvidencePassage, c.passage_id)
        assert p.start_offset <= c.start_offset and c.end_offset <= p.end_offset
        sec = session.get(FilingSection, c.section_id)
        assert sec.start_offset <= c.start_offset < sec.end_offset
        for n in c.numbers:
            assert text[n["start"]:n["end"]] == n["raw"]

    by_section = {c.section_code for c in claims}
    assert {"1A", "7", "8"} <= by_section
    debt = [c for c in claims if c.subject == "term debt principal" and c.section_code == "7"]
    assert len(debt) == 1
    nums = debt[0].numbers
    assert nums[0]["value"] == 97.3e9 and nums[0]["basis"] == "principal" and nums[0]["period"]["end"] == "2024-09-28"
    cp = [c for c in claims if c.subject == "commercial paper outstanding" and "respectively" in c.text and c.section_code == "8"]
    assert cp and [n["period"]["end"] for n in cp[0].numbers][:2] == ["2024-09-28", "2023-09-30"]
    assert sum(1 for c in claims for n in c.numbers if n["fact_id"]) > 20

    # Re-running the job does not duplicate claims.
    queue.enqueue(session, "process_filing", "process-again", {"filing_id": f.id, "document_id": doc.id}, filing_id=f.id)
    session.commit()
    run_one()
    assert session.query(Claim).filter_by(filing_id=f.id).count() == len(claims)


def test_prior_year_has_comparable_debt_claim(session, live_client):
    refresh_company(session, live_client, "320193", fy_from=2023)
    session.commit()
    f = _run_pipeline(session, ACC23)
    c = session.query(Claim).filter_by(filing_id=f.id, subject="term debt principal", section_code="7").one()
    assert c.numbers[0]["value"] == 106.6e9 and c.numbers[0]["period"]["end"] == "2023-09-30"
    assert c.fiscal_year == 2023 and c.claim_type == "debt_liability"
