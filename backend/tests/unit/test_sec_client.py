"""SEC client behaviour with a FAKE in-process HTTP transport (httpx.MockTransport).

These tests check throttling, retry and caching logic only. Real SEC access is
tested separately in tests/integration/test_sec_live.py.
"""
from __future__ import annotations

import time

import httpx
import pytest

from app.sec.client import RateLimiter, SecClient, SecError, SecNotFound, SecUpstreamError

URL = "https://data.sec.gov/submissions/CIK0000320193.json"


def make(tmp_settings, handler, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return SecClient(tmp_settings, transport=httpx.MockTransport(handler), sleep=sleeps.append), sleeps


def test_sends_declared_user_agent(tmp_settings):
    seen = {}

    def h(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, json={"ok": 1})

    c, _ = make(tmp_settings, h)
    c.get(URL, kind="submissions")
    assert seen["ua"] == tmp_settings.sec_user_agent
    assert "contact" in seen["ua"]


def test_retries_429_then_succeeds_and_honours_retry_after(tmp_settings):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "7"})
        return httpx.Response(200, json={"ok": 1})

    c, sleeps = make(tmp_settings, h)
    resp = c.get(URL, kind="submissions")
    assert resp.json() == {"ok": 1}
    assert calls["n"] == 3
    assert sleeps and all(s >= 7 for s in sleeps)


def test_gives_up_after_max_retries(tmp_settings):
    def h(req):
        return httpx.Response(503)

    c, sleeps = make(tmp_settings, h)
    with pytest.raises(SecUpstreamError):
        c.get(URL, kind="submissions")
    assert len(sleeps) == tmp_settings.sec_max_retries


def test_transport_error_is_retried(tmp_settings):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectTimeout("timeout")
        return httpx.Response(200, content=b"<html></html>")

    c, _ = make(tmp_settings, h)
    assert c.get("https://www.sec.gov/Archives/x.htm").content == b"<html></html>"


def test_404_is_not_retried(tmp_settings):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(404)

    c, _ = make(tmp_settings, h)
    with pytest.raises(SecNotFound):
        c.get(URL, kind="submissions")
    assert calls["n"] == 1


def test_cache_prevents_duplicate_download(tmp_settings):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(200, content=b"<html>doc</html>")

    c, _ = make(tmp_settings, h)
    a = c.get("https://www.sec.gov/Archives/edgar/data/1/2/a.htm")
    b = c.get("https://www.sec.gov/Archives/edgar/data/1/2/a.htm")
    assert calls["n"] == 1
    assert not a.from_cache and b.from_cache
    assert a.sha256 == b.sha256


def test_refuses_non_sec_hosts(tmp_settings):
    c, _ = make(tmp_settings, lambda r: httpx.Response(200))
    with pytest.raises(SecError):
        c.get("https://example.com/x")


def test_rate_limiter_spacing():
    rl = RateLimiter(20)  # 50 ms interval: 5 calls need at least 4 intervals
    t0 = time.perf_counter()
    for _ in range(5):
        rl.wait()
    assert time.perf_counter() - t0 >= 0.2 - 0.005


def test_rps_is_capped_below_sec_limit():
    from app.config import Settings

    assert Settings(sec_max_rps=50).sec_max_rps == 9.0


def test_job_requeued_after_upstream_5xx(tmp_settings, session):
    """FAKE transport: SEC keeps answering 502 -> the fetch job is re-queued with the error kept."""
    from datetime import date

    from app.jobs import handlers  # noqa: F401
    from app.jobs import queue
    from app.jobs.worker import run_one
    from app.models import Company, Filing, IngestionJob
    from app.sec import client as client_mod

    c, _ = make(tmp_settings, lambda r: httpx.Response(502))
    client_mod.set_client(c)
    try:
        co = Company(cik="0000000001", name="Test Co")
        session.add(co)
        session.flush()
        f = Filing(company_id=co.id, accession_number="0000000001-24-000001", form="10-K", filing_date=date(2024, 1, 1),
                   index_url="https://www.sec.gov/x", primary_document_url="https://www.sec.gov/Archives/edgar/data/1/1/x.htm")
        session.add(f)
        session.commit()
        job, _ = queue.enqueue(session, "fetch_filing", "fetch:t", {"filing_id": f.id})
        session.commit()
        run_one()
        session.expire_all()
        job = session.get(IngestionJob, job.id)
        assert job.status == "queued" and job.attempts == 1 and "HTTP 502" in job.error
        assert session.get(Filing, f.id).status == "failed"
    finally:
        client_mod.set_client(None)
