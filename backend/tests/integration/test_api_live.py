"""LIVE: the whole analyst workflow through the HTTP API on real Apple 10-Ks (real SEC, local MiniLM and NLI models).
The worker thread is not started; the test drains the job queue itself."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.jobs import handlers  # noqa: F401
from app.jobs.worker import run_one
from app.main import create_app
from app.sec import client as client_mod
from app.sec.client import SecClient

pytestmark = pytest.mark.live
ACCS = ["0000320193-23-000106", "0000320193-24-000123"]


def drain():
    while run_one():
        pass


@pytest.fixture
def api(engine, live_settings):
    c = SecClient(live_settings)
    client_mod.set_client(c)
    app = create_app(Settings(_env_file=None, run_worker=False, llm_provider="none", data_dir=live_settings.data_dir), start_worker=False)
    with TestClient(app) as tc:
        yield tc
    client_mod.set_client(None)
    c.close()


def test_analyst_workflow_on_apple(api):
    hits = api.get("/api/companies/search?q=AAPL").json()["items"]
    assert hits[0]["cik"] == "0000320193" and hits[0]["ticker"] == "AAPL"
    r = api.post("/api/companies/0000320193/refresh?fy_from=2022")
    assert r.status_code == 202
    drain()
    assert api.get(f"/api/jobs/{r.json()['job']['id']}").json()["status"] == "succeeded"
    listing = api.get("/api/companies/0000320193/filings?forms=10-K&fy_from=2022").json()
    accs = {f["accession_number"]: f for f in listing["items"]}
    assert set(ACCS) <= set(accs) and accs[ACCS[1]]["fiscal_year"] == 2024

    r = api.post("/api/filings/ingest", json={"cik": "320193", "accessions": ACCS, "process": True})
    assert r.status_code == 202 and len(r.json()["items"]) == 2
    drain()
    for acc in ACCS:
        f = api.get(f"/api/filings/{acc}").json()
        assert f["status"] == "processed" and f["counts"]["claims"] > 300 and f["counts"]["facts"] > 100, f
    assert api.get("/api/jobs?status=failed").json()["total"] == 0

    inv = api.post("/api/investigations", json={"cik": "320193", "topic_key": "debt", "fiscal_year_from": 2023, "fiscal_year_to": 2024}).json()
    assert inv["ready"] and [f["accession_number"] for f in inv["filings"]] == ACCS
    run1 = api.post(f"/api/investigations/{inv['id']}/runs").json()["run"]
    drain()
    assert api.get(f"/api/runs/{run1['id']}").json()["status"] == "succeeded"

    items = api.get(f"/api/findings?investigation={inv['id']}&page_size=200").json()["items"]
    cp = next(i for i in items if (i["numeric_headline"] or {}).get("concept") == "us-gaap:CommercialPaper")
    assert cp["category"] == "material_change" and cp["status"] == "unreviewed"
    assert not [i for i in items if i["category"] in ("numerical_inconsistency", "potential_contradiction")]
    ev = api.get(f"/api/findings/{cp['id']}/evidence").json()["items"]
    assert ev and all(e["reverified_now"] for e in ev if e["end_offset"] > e["start_offset"])

    r = api.post(f"/api/findings/{cp['id']}/reviews", json={"action": "status", "new_status": "legitimate_change", "expected_status": "unreviewed",
                                                           "note": "Commercial paper rose; issuance disclosed in Item 7"})
    assert r.status_code == 201

    run2 = api.post(f"/api/investigations/{inv['id']}/runs").json()["run"]
    drain()
    items2 = api.get(f"/api/findings?investigation={inv['id']}&page_size=200").json()["items"]
    cp2 = next(i for i in items2 if i["fingerprint"] == cp["fingerprint"])
    assert cp2["run_id"] == run2["id"] and cp2["status"] == "legitimate_change" and cp2["display_id"] == cp["display_id"]
    other = next(i for i in items if i["status"] == "unreviewed" and i["fingerprint"] != cp["fingerprint"])
    r = api.post(f"/api/findings/{other['id']}/reviews", json={"action": "status", "new_status": "needs_investigation", "expected_status": "unreviewed"}).json()
    assert r["resolved_to_latest_run"] and r["finding"]["run_id"] == run2["id"]

    md = api.get(f"/api/investigations/{inv['id']}/report?format=md").text
    assert "Commercial paper" in md and "## Other analyst decisions (2)" in md and "accession 0000320193-24-000123" in md
    html = api.get(f"/api/investigations/{inv['id']}/report?format=html").text
    assert html.startswith("<!DOCTYPE html>") and "<script" not in html
    dash = api.get("/api/dashboard").json()
    assert dash["filings_by_status"].get("processed", 0) >= 2 and dash["awaiting_review"] >= 1
