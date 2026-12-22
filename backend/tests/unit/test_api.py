"""API tests over the synthetic filings (no SEC, no models: FAKE vectors from tests/synthetic.py). The job worker is not
started; tests drain the queue with run_one() so nothing runs in the background against the test database."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine import classifier as C
from app.jobs import handlers  # noqa: F401 - registers job handlers
from app.jobs.worker import run_one
from app.main import create_app
from app.models import Finding, FindingEvidence
from app.retrieval.embeddings import EmbeddingUnavailable
from app.engine.semantic import NliUnavailable
from app.sec.client import SecNotFound, SecUpstreamError
from synthetic import build_scenario

CIK = "0000000042"


def make_client(**kw) -> TestClient:
    s = Settings(_env_file=None, run_worker=False, llm_provider="none", **kw)
    return TestClient(create_app(s, start_worker=False), raise_server_exceptions=False)


@pytest.fixture
def client(engine):
    return make_client()


@pytest.fixture
def world(session, monkeypatch, engine):
    build_scenario(session, monkeypatch)
    return make_client()


def drain():
    n = 0
    while run_one():
        n += 1
    return n


def err(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error"} and body["error"]["code"] == code and body["error"]["message"]
    return body["error"]


# --- shape, auth, limits, error mapping ------------------------------------------------------------


def test_health_and_error_shapes(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"]["ok"] and r.json()["worker_running"] is False
    err(client.get("/api/findings/999"), 404, "not_found")
    e = err(client.get("/api/findings?page_size=1000"), 400, "validation")
    assert e["details"]["errors"]
    err(client.get("/api/nope"), 404, "not_found")
    err(client.post("/api/findings/1/reviews", json={"action": "explode"}), 400, "validation")


def test_bearer_token_required_except_health(engine):
    c = make_client(api_token="s3cret-token")
    assert c.get("/api/health").status_code == 200
    err(c.get("/api/dashboard"), 401, "unauthorized")
    err(c.get("/api/dashboard", headers={"Authorization": "Bearer wrong"}), 401, "unauthorized")
    assert c.get("/api/dashboard", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200


def test_mutating_requests_are_rate_limited(engine):
    c = make_client(rate_identity_burst=2, rate_identity_per_s=0.001)
    c.get("/api/health")  # receives the session cookie
    for _ in range(2):
        assert c.put("/api/settings", json={}).status_code == 200
    r = c.put("/api/settings", json={})
    e = err(r, 429, "rate_limited")
    assert int(r.headers["Retry-After"]) >= 1 and e["details"]["retry_after_s"] > 0
    assert c.get("/api/dashboard").status_code == 200  # reads are not limited


def test_upstream_and_model_errors_map_to_502_404_503(client, monkeypatch):
    from app.api.routers import sources
    from app.jobs import handlers as H

    class DownIndex:  # FAKE: company index whose SEC download fails
        def __init__(self, *a, **k):
            pass

        def search(self, *a, **k):
            raise SecUpstreamError("SEC returned HTTP 503 after retries")

    monkeypatch.setattr(sources, "CompanyIndex", DownIndex)
    err(client.get("/api/companies/search?q=apple"), 502, "upstream")

    def missing(*a, **k):  # FAKE: SEC 404 for an unknown CIK
        raise SecNotFound("SEC returned 404 for https://data.sec.gov/submissions/CIK0000000001.json")

    monkeypatch.setattr(H, "refresh_company", missing)
    r = client.post("/api/companies/1/refresh")
    assert r.status_code == 202 and r.json()["created"]
    assert client.post("/api/companies/0000000001/refresh").json()["created"] is False  # deduped while active
    drain()
    job = client.get(f"/api/jobs/{r.json()['job']['id']}").json()
    assert job["status"] == "failed" and "no submissions" in job["error"]
    err(client.get("/api/companies/0000000001/filings"), 404, "not_found")
    err(client.get("/api/companies/apple/filings"), 400, "validation")
    err(client.post("/api/companies/x1x2x3x4x5x6x7x8x9x/refresh"), 400, "validation")

    @client.app.get("/api/_test_embedding")
    def _e():
        raise EmbeddingUnavailable("Embedding model x could not be loaded")

    @client.app.get("/api/_test_nli")
    def _n():
        raise NliUnavailable("NLI model y could not be loaded")

    err(client.get("/api/_test_embedding"), 503, "unavailable")
    err(client.get("/api/_test_nli"), 503, "unavailable")


# --- the workflow ----------------------------------------------------------------------------------------


def _create(c, **extra):
    body = {"cik": CIK, "topic_key": "debt", "fiscal_year_from": 2023, "fiscal_year_to": 2024, "config": {"use_nli": False}, **extra}
    return c.post("/api/investigations", json=body)


def _run(c, inv_id):
    r = c.post(f"/api/investigations/{inv_id}/runs")
    assert r.status_code == 202, r.text
    run_id = r.json()["run"]["id"]
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "queued"
    # A queued run is visible as current_run while latest_run stays on the last succeeded run.
    inv = c.get(f"/api/investigations/{inv_id}").json()
    assert inv["current_run"]["id"] == run_id and inv["current_run"]["status"] == "queued"
    assert inv["latest_run"] is None or inv["latest_run"]["id"] != run_id
    listed = next(i for i in c.get("/api/investigations").json()["items"] if i["id"] == inv_id)
    assert listed["current_run"]["id"] == run_id
    drain()
    run = c.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "succeeded", run
    inv = c.get(f"/api/investigations/{inv_id}").json()
    assert inv["current_run"]["id"] == run_id == inv["latest_run"]["id"]
    return run


def test_full_workflow_review_rerun_and_report(world):
    c = world
    r = _create(c)
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["ready"] and len(inv["filings"]) == 2
    run1 = _run(c, inv["id"])

    items = c.get(f"/api/findings?investigation={inv['id']}").json()["items"]
    assert items and all(i["status"] == "unreviewed" and i["category"] != C.NOT_COMPARABLE for i in items)
    contra = next(i for i in items if i["category"] == C.POTENTIAL_CONTRADICTION)
    assert contra["sides"] == "both" and contra["subject_key"] and contra["subject_key"] == contra["subject_key"].lower()
    assert {i["sides"] for i in items} <= {"both", "earlier_only", "later_only"}

    d = c.get(f"/api/findings/{contra['id']}").json()
    for key in ("display_id", "company", "topic", "category", "earlier_claim", "later_claim", "earlier_period", "later_period", "evidence",
                "explanation", "contextual_reasons", "numeric_comparison", "confidence", "evidence_coverage", "status"):
        assert key in d, key
    assert d["confidence"]["note"].startswith("Heuristic") and d["is_latest_run"]
    ev = c.get(f"/api/findings/{contra['id']}/evidence").json()["items"]
    assert ev and all(e["reverified_now"] for e in ev if e["end_offset"] > e["start_offset"]) and ev[0]["accession_number"]

    # Review: confirm, stale write rejected, comment, undo, confirm again.
    url = f"/api/findings/{contra['id']}/reviews"
    r = c.post(url, json={"action": "status", "new_status": "confirmed", "expected_status": "unreviewed", "note": "Statements conflict"})
    assert r.status_code == 201 and r.json()["finding"]["status"] == "confirmed"
    e = err(c.post(url, json={"action": "status", "new_status": "rejected", "expected_status": "unreviewed"}), 409, "conflict")
    assert e["details"]["current_status"] == "confirmed"
    err(c.post(url, json={"action": "status", "new_status": "maybe", "expected_status": "confirmed"}), 400, "validation")
    err(c.post(url, json={"action": "comment"}), 400, "validation")
    assert c.post(url, json={"action": "comment", "note": "Asked IR for the June incident report"}).status_code == 201
    r = c.post(url, json={"action": "undo", "expected_status": "confirmed"})
    assert r.json()["finding"]["status"] == "unreviewed"
    r = c.post(url, json={"action": "status", "new_status": "confirmed", "expected_status": "unreviewed"})
    assert r.json()["finding"]["status"] == "confirmed"
    hist = c.get(url).json()["items"]
    assert [h["action"] for h in hist] == ["status", "comment", "undo", "status"]
    queue_ids = {i["id"] for i in c.get("/api/review-queue").json()["items"]}
    assert contra["id"] not in queue_ids and queue_ids

    # Second run: same fingerprints, decision carried over.
    run2 = _run(c, inv["id"])
    items2 = c.get(f"/api/findings?investigation={inv['id']}").json()["items"]
    assert {i["run_id"] for i in items2} == {run2["id"]}
    contra2 = next(i for i in items2 if i["fingerprint"] == contra["fingerprint"])
    assert contra2["status"] == "confirmed" and contra2["display_id"] == contra["display_id"]
    old_items = c.get(f"/api/findings?investigation={inv['id']}&run={run1['id']}").json()["items"]
    assert {i["run_id"] for i in old_items} == {run1["id"]}

    # A review sent to the superseded run-1 finding lands on the run-2 finding the lists show.
    other1 = next(i for i in old_items if i["status"] == "unreviewed")
    r = c.post(f"/api/findings/{other1['id']}/reviews", json={"action": "status", "new_status": "legitimate_change", "expected_status": "unreviewed"})
    body = r.json()
    assert r.status_code == 201 and body["resolved_to_latest_run"] and body["finding"]["run_id"] == run2["id"]
    assert body["finding"]["status"] == "legitimate_change"
    assert c.get(f"/api/findings/{other1['id']}").json()["latest_finding_id"] == body["finding"]["id"]

    led = c.get(f"/api/investigations/{inv['id']}/ledger").json()
    row = next(x for x in led["items"] if x["fingerprint"] == contra["fingerprint"])
    assert [a["run_number"] for a in row["appearances"]] == [1, 2] and row["status"] == "confirmed" and row["in_latest_run"]

    md = c.get(f"/api/investigations/{inv['id']}/report?format=md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    text = md.text
    assert "## Analyst-confirmed discrepancies (1)" in text and "## Unreviewed candidates" in text and "never an allegation of fraud" in text
    assert contra["display_id"] in text.split("## Other analyst decisions")[0]
    assert "accession 0000000042-24-000001" in text and "characters " in text
    html_r = c.get(f"/api/investigations/{inv['id']}/report?format=html")
    assert html_r.status_code == 200 and "default-src 'none'" in html_r.headers["content-security-policy"]

    dash = c.get("/api/dashboard").json()
    assert dash["investigations"] == 2 and dash["findings_by_status"].get("confirmed") == 1  # the fixture adds one investigation without runs


def test_report_escapes_filing_text(world, session):
    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    f = session.query(Finding).filter_by(category=C.POTENTIAL_CONTRADICTION).first()
    ev = session.query(FindingEvidence).filter_by(finding_id=f.id).first()
    ev.quote = 'Item text <script>alert("x")</script> and <img src=x onerror=alert(1)>'
    f.title = "Title with <b>markup</b>"
    session.commit()
    h = c.get(f"/api/investigations/{inv['id']}/report?format=html").text
    assert "<script>alert" not in h and "&lt;script&gt;" in h and "<img" not in h and "&lt;b&gt;markup" in h
    m = c.get(f"/api/investigations/{inv['id']}/report?format=md").text
    assert "<script>" not in m and "&lt;script&gt;" in m


def test_investigation_preconditions(world, session):
    c = world
    e = err(_create(c, fiscal_year_from=2024, fiscal_year_to=2024), 409, "conflict")
    assert "two annual reports" in e["message"]
    err(_create(c, topic_key="astrology"), 400, "validation")
    err(_create(c, topic_key="custom"), 400, "validation")
    err(_create(c, config={"top_k": 5}), 400, "validation")
    err(_create(c, config={"change_threshold": 3}), 400, "validation")
    inv = _create(c).json()
    from app.models import Filing

    f = session.query(Filing).filter_by(accession_number="0000000042-24-000001").one()
    f.status = "discovered"
    session.commit()
    e = err(c.post(f"/api/investigations/{inv['id']}/runs"), 409, "conflict")
    assert e["details"]["unprocessed"] == ["0000000042-24-000001"]
    f.status = "processed"
    session.commit()
    assert c.post(f"/api/investigations/{inv['id']}/runs").status_code == 202
    err(c.post(f"/api/investigations/{inv['id']}/runs"), 409, "conflict")  # one active run at a time
    drain()
    assert c.delete(f"/api/investigations/{inv['id']}").json()["archived"]
    listed = {i["id"] for i in c.get("/api/investigations").json()["items"]}
    assert inv["id"] not in listed and inv["id"] in {i["id"] for i in c.get("/api/investigations?include_archived=true").json()["items"]}
    err(c.post(f"/api/investigations/{inv['id']}/runs"), 409, "conflict")


def test_settings_overrides_and_secrets(world):
    c = world
    s = c.get("/api/settings").json()
    assert not any(s["secrets"].values()) and set(s["secrets"]) >= {"gemini_api_key_configured", "groq_api_key_configured", "api_token_configured"}
    assert s["ai"]["provider"] == "none" and s["ai"]["available"] is False
    assert "sk-" not in str(s)
    e = err(c.put("/api/settings", json={"anthropic_api_key": "sk-ant-abc"}), 400, "validation")
    assert e["details"]["keys"] == ["anthropic_api_key"]
    e = err(c.put("/api/settings", json={"change_threshold": 0.1, "llm_provider": "gemini", "llm_model_strong": "claude-opus-5-5"}), 400, "validation")
    assert "not a Google Gemini" in e["details"]["llm_model_strong"]
    assert next(i for i in c.get("/api/settings").json()["items"] if i["key"] == "change_threshold")["overridden"] is False  # nothing saved
    r = c.put("/api/settings", json={"change_threshold": 0.1, "use_nli": False})
    assert r.status_code == 200
    item = next(i for i in r.json()["items"] if i["key"] == "change_threshold")
    assert item["value"] == 0.1 and item["overridden"]
    inv = _create(c, config={}).json()
    run = _run(c, inv["id"])
    assert run["config_snapshot"]["change_threshold"] == 0.1 and run["config_snapshot"]["use_nli"] is False
    err(c.post("/api/findings/1/explain"), 503, "unavailable")
    # A model stored for one provider must never be sent to another: switching provider with it stored is refused...
    assert c.put("/api/settings", json={"llm_provider": "anthropic", "llm_model_strong": "claude-opus-5-5"}).status_code == 200
    e = err(c.put("/api/settings", json={"llm_provider": "gemini"}), 400, "validation")
    assert "stored earlier" in e["details"]["llm_model_strong"]
    # ...and allowed when the override is cleared in the same request; the provider default chain then applies.
    r = c.put("/api/settings", json={"llm_provider": "gemini", "llm_model_strong": None}).json()
    assert r["ai"]["models"]["strong"] == ["gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"] and r["ai"]["ignored_model_overrides"] == []
    # null clears any override, not only model chains: the environment value applies again.
    r = c.put("/api/settings", json={"llm_provider": None, "change_threshold": None, "use_nli": None})
    assert r.status_code == 200
    items = {i["key"]: i for i in r.json()["items"]}
    assert not items["llm_provider"]["overridden"] and items["llm_provider"]["value"] == "none"
    assert not items["change_threshold"]["overridden"] and not items["use_nli"]["overridden"]


def test_jobs_and_filing_endpoints(world):
    c = world
    jobs = c.get("/api/jobs").json()
    assert jobs["total"] == 0
    err(c.post("/api/jobs/12345/retry"), 404, "not_found")
    f = c.get("/api/filings/0000000042-24-000001").json()
    assert f["is_annual"] and f["document"]["sha256"] is None and "cache_path" not in f["document"] and "canonical_text" not in f["document"]
    secs = c.get("/api/filings/0000000042-24-000001/sections").json()["items"]
    assert secs[0]["item_code"] == "7"
    assert "term debt" in c.get(f"/api/sections/{secs[0]['id']}?with_text=true").json()["text"]
    claims = c.get("/api/claims?filing=0000000042-24-000001&q=term%20debt").json()
    assert claims["total"] >= 1 and all("term debt" in x["text"] for x in claims["items"])
    assert c.get("/api/claims?q=100%25").json()["total"] == 0  # % is a literal, not a wildcard
    facts = c.get("/api/filings/0000000042-24-000001/facts?concept=us-gaap:LongTermDebt").json()
    assert facts["total"] == 1 and facts["items"][0]["value_float"] == 70e6
    topics = {t["key"] for t in c.get("/api/topics").json()["items"]}
    assert {"debt", "legal", "cybersecurity", "custom"} <= topics
    err(c.post("/api/filings/ingest", json={"cik": CIK, "accessions": ["0000000042-99-999999"]}), 404, "not_found")
    r = c.post("/api/filings/ingest", json={"cik": CIK, "accessions": ["0000000042-24-000001", "0000000042-24-000001"]})
    assert r.status_code == 202 and len(r.json()["items"]) == 1 and r.json()["items"][0]["created"]
    again = c.post("/api/filings/ingest", json={"cik": CIK, "accessions": ["0000000042-24-000001"]}).json()
    assert again["items"][0]["created"] is False  # idempotent: the active job is returned
    err(c.post(f"/api/jobs/{again['items'][0]['job']['id']}/retry"), 409, "conflict")
    t = c.get("/api/documents/1/text?start=0&end=40").json()
    assert t["text"].startswith("As of September 30, 2023")
    err(c.get("/api/documents/1/text?start=0&end=50000"), 400, "validation")


def test_logs_redact_secrets_and_settings_never_return_them(engine):
    import json
    import logging

    from app.logging_setup import JsonFormatter

    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "calling with Bearer abcdefgh12345678 and sk-ant-api03-XYZXYZXYZXYZ", None, None)
    rec.data = {"api_key": "sk-ant-secret", "nested": {"Authorization": "Bearer zzz"}, "note": "plain"}
    out = json.loads(JsonFormatter().format(rec))
    assert "abcdefgh12345678" not in out["msg"] and "sk-ant-api03" not in out["msg"]
    assert out["data"]["api_key"] == "[REDACTED]" and out["data"]["nested"]["Authorization"] == "[REDACTED]" and out["data"]["note"] == "plain"
    c = make_client(anthropic_api_key="sk-ant-api03-REALLOOKINGKEY", api_token="tok-123456789")
    s = c.get("/api/settings", headers={"Authorization": "Bearer tok-123456789"})
    assert s.status_code == 200 and "REALLOOKINGKEY" not in s.text and "tok-123456789" not in s.text
    sec = s.json()["secrets"]
    assert sec["anthropic_api_key_configured"] and sec["api_token_configured"] and not sec["gemini_api_key_configured"]


def test_undo_walks_back_decisions_across_runs_and_skips_carry_over(world):
    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    f1 = next(i for i in c.get(f"/api/findings?investigation={inv['id']}").json()["items"] if i["category"] == C.POTENTIAL_CONTRADICTION)
    u1 = f"/api/findings/{f1['id']}/reviews"
    c.post(u1, json={"action": "status", "new_status": "needs_investigation", "expected_status": "unreviewed"})
    c.post(u1, json={"action": "status", "new_status": "confirmed", "expected_status": "needs_investigation"})
    _run(c, inv["id"])
    f2 = next(i for i in c.get(f"/api/findings?investigation={inv['id']}").json()["items"] if i["fingerprint"] == f1["fingerprint"])
    assert f2["status"] == "confirmed" and f2["id"] != f1["id"]
    u2 = f"/api/findings/{f2['id']}/reviews"
    # The run-2 finding's only own event is the system carry-over; undo reverts the analyst's last decision instead.
    r = c.post(u2, json={"action": "undo", "expected_status": "confirmed"}).json()
    assert r["finding"]["status"] == "needs_investigation"
    r = c.post(u2, json={"action": "undo", "expected_status": "needs_investigation"}).json()  # a second undo walks back, not a redo
    assert r["finding"]["status"] == "unreviewed"
    err(c.post(u2, json={"action": "undo", "expected_status": "unreviewed"}), 400, "validation")
    hist = c.get(u2).json()["items"]
    assert [h["action"] for h in hist] == ["status", "status", "carry_over", "undo", "undo"]
    assert [h["is_system"] for h in hist] == [False, False, True, False, False]


def test_review_queue_is_oldest_first_by_default(world):
    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    q = c.get("/api/review-queue").json()["items"]
    assert [i["seq"] for i in q] == sorted(i["seq"] for i in q)
    by_signal = c.get("/api/review-queue?sort=signal").json()["items"]
    assert [i["signal_score"] for i in by_signal] == sorted((i["signal_score"] for i in by_signal), reverse=True)


GEMINI_503 = {"error": {"code": 503, "message": "This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.",
                        "status": "UNAVAILABLE"}}  # captured from the real API on 2026-12-21


def test_explain_unavailable_is_503_with_reason_and_provider_failure_is_stored(world, monkeypatch):
    import httpx

    from app.api.routers import investigations as R
    from app.llm import registry

    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    f = c.get(f"/api/findings?investigation={inv['id']}").json()["items"][0]
    assert c.put("/api/settings", json={"llm_provider": "anthropic"}).status_code == 200
    e = err(c.post(f"/api/findings/{f['id']}/explain"), 503, "unavailable")
    assert "ANTHROPIC_API_KEY is not set" in e["message"]
    # Gemini with a key, but the service is overloaded: FAKE transport replaying the captured 503 body.
    calls = []

    def overloaded(request):
        calls.append(request.url.path)
        return httpx.Response(503, json=GEMINI_503)

    c.app.state.settings = c.app.state.settings.model_copy(update={"gemini_api_key": "test-key-not-real"})
    monkeypatch.setattr(R, "get_provider", lambda s: registry.build(s, transport=httpx.MockTransport(overloaded), sleep=lambda _: None))
    assert c.put("/api/settings", json={"llm_provider": "gemini"}).status_code == 200
    r = c.post(f"/api/findings/{f['id']}/explain")
    assert r.status_code == 200, r.text
    llm = r.json()["llm"]
    assert llm["status"] == "failed" and llm["error_kind"] == "unavailable"
    assert llm["usage"]["models_tried"] == ["gemini-3.5-flash-lite", "gemini-flash-lite-latest"] or llm["usage"]["models_tried"] == ["gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    assert len(calls) == 6  # 2 cheap-tier models x (1 + 2 retries)
    d = c.get(f"/api/findings/{f['id']}").json()
    assert d["status"] == "unreviewed" and d["category"] == f["category"]  # an AI failure changes nothing else
    assert c.get("/api/usage").json()["items"][0]["success"] is False
    st = c.get("/api/ai/status").json()
    assert st["provider"] == "gemini" and st["available"] and st["last_call"]["error_kind"] == "unavailable"
