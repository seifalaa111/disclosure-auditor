"""Issue B: identity-based rate limiting, trusted proxies, per-analyst tokens, idempotent review submission."""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.api import identity
from app.config import Settings
from app.engine import classifier as C
from app.main import create_app
from test_api import _create, _run, err, world  # noqa: F401 - fixtures


def app_with(**kw):
    s = Settings(_env_file=None, run_worker=False, llm_provider="none", **kw)
    return create_app(s, start_worker=False)


def put(c, **headers):
    return c.put("/api/settings", json={}, headers=headers)


def test_session_cookie_is_httponly_strict_and_sessions_have_separate_buckets(engine):
    app = app_with(rate_identity_burst=3, rate_identity_per_s=0.001)
    a, b = TestClient(app), TestClient(app)
    r = a.get("/api/health")
    cookie = r.headers["set-cookie"]
    assert "da_session=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie.replace("Strict", "strict") and "Path=/api" in cookie
    b.get("/api/health")
    assert [put(a).status_code for _ in range(3)] == [200, 200, 200]
    assert put(a).status_code == 429
    assert put(b).status_code == 200  # the other analyst's session is not affected


def test_minting_cookies_does_not_escape_the_address_ceiling(engine):
    app = app_with(rate_identity_burst=100, rate_global_burst=4, rate_global_per_s=0.001)
    c = TestClient(app)
    codes = []
    for _ in range(6):
        fresh = identity.new_session_cookie(app.state.session_secret)  # a new valid identity on every request
        codes.append(c.put("/api/settings", json={}, cookies={identity.COOKIE: fresh}).status_code)
    assert codes == [200, 200, 200, 200, 429, 429]
    assert "from this address" in c.put("/api/settings", json={}).json()["error"]["message"]


def test_forged_cookie_is_not_an_identity(engine):
    app = app_with(rate_identity_burst=2, rate_identity_per_s=0.001)
    c = TestClient(app)
    good = identity.new_session_cookie(app.state.session_secret)
    sid = good.split(".")[0]
    assert identity.verify_cookie(app.state.session_secret, good) == sid
    assert identity.verify_cookie(app.state.session_secret, sid + ".0000") is None
    assert identity.verify_cookie("another-secret", good) is None
    r = c.get("/api/health", cookies={identity.COOKIE: sid + ".deadbeef"})
    assert "da_session=" in r.headers.get("set-cookie", "")  # replaced with a properly signed one


def test_forwarded_for_is_trusted_only_from_configured_proxies(engine):
    untrusted = TestClient(app_with(rate_identity_burst=100, rate_global_burst=2, rate_global_per_s=0.001))
    codes = [untrusted.put("/api/settings", json={}, headers={"X-Forwarded-For": f"203.0.113.{i}"},
                           cookies={identity.COOKIE: identity.new_session_cookie(untrusted.app.state.session_secret)}).status_code for i in range(3)]
    assert codes == [200, 200, 429]  # spoofed header ignored: all three share the peer's ceiling
    trusted = TestClient(app_with(rate_identity_burst=100, rate_global_burst=2, rate_global_per_s=0.001, trusted_proxies="testclient"))
    codes = [trusted.put("/api/settings", json={}, headers={"X-Forwarded-For": f"203.0.113.{i}"},
                         cookies={identity.COOKIE: identity.new_session_cookie(trusted.app.state.session_secret)}).status_code for i in range(3)]
    assert codes == [200, 200, 200]  # behind a trusted proxy each client address has its own ceiling


def test_client_address_rightmost_untrusted():
    class Req:
        def __init__(self, peer, xff):
            self.client = type("C", (), {"host": peer})()
            self.headers = {"x-forwarded-for": xff}

    assert identity.client_address(Req("10.0.0.5", "1.1.1.1"), set()) == "10.0.0.5"
    assert identity.client_address(Req("10.0.0.5", "6.6.6.6, 1.1.1.1"), {"10.0.0.5"}) == "1.1.1.1"  # left part is client-controlled
    assert identity.client_address(Req("10.0.0.5", "1.1.1.1, 10.0.0.4"), {"10.0.0.5", "10.0.0.4"}) == "1.1.1.1"


def test_per_analyst_tokens_fix_the_actor_and_separate_limits(world):
    app = world.app
    app.state.settings = app.state.settings.model_copy(update={"api_tokens": "alice:tok-alice-1234,bob:tok-bob-5678", "rate_identity_burst": 3,
                                                                "rate_identity_per_s": 0.001})
    alice = TestClient(app, headers={"Authorization": "Bearer tok-alice-1234"})
    bob = TestClient(app, headers={"Authorization": "Bearer tok-bob-5678"})
    err(TestClient(app).get("/api/dashboard"), 401, "unauthorized")
    inv = alice.post("/api/investigations", json={"cik": "0000000042", "topic_key": "debt", "fiscal_year_from": 2023, "fiscal_year_to": 2024,
                                                  "config": {"use_nli": False}}).json()
    alice.post(f"/api/investigations/{inv['id']}/runs")
    from test_api import drain

    drain()
    f = bob.get(f"/api/findings?investigation={inv['id']}").json()["items"][0]
    r = alice.post(f"/api/findings/{f['id']}/reviews", json={"action": "comment", "note": "checked", "actor": "mallory"})
    assert r.status_code == 201 and r.json()["event"]["actor"] == "alice"  # the body cannot choose another actor
    assert alice.put("/api/settings", json={}).status_code == 429  # alice has used her 3
    assert bob.put("/api/settings", json={}).status_code == 200  # bob is unaffected


def test_idempotency_key_replays_instead_of_duplicating(world):
    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    items = c.get(f"/api/findings?investigation={inv['id']}").json()["items"]
    f, g = items[0], items[1]
    url = f"/api/findings/{f['id']}/reviews"
    body = {"action": "status", "new_status": "confirmed", "expected_status": "unreviewed"}
    r1 = c.post(url, json=body, headers={"Idempotency-Key": "key-00000001"})
    r2 = c.post(url, json=body, headers={"Idempotency-Key": "key-00000001"})  # double-submit, e.g. key repeat or network retry
    assert r1.status_code == 201 and r2.status_code == 200 and r2.json()["replayed"] is True
    assert r1.json()["event"]["id"] == r2.json()["event"]["id"] and r2.json()["finding"]["status"] == "confirmed"
    c3 = c.post(url, json={"action": "comment", "note": "same note"}, headers={"Idempotency-Key": "key-00000002"})
    c4 = c.post(url, json={"action": "comment", "note": "same note"}, headers={"Idempotency-Key": "key-00000002"})
    assert c3.json()["event"]["id"] == c4.json()["event"]["id"]
    assert [h["action"] for h in c.get(url).json()["items"]] == ["status", "comment"]
    err(c.post(f"/api/findings/{g['id']}/reviews", json={"action": "comment", "note": "x"}, headers={"Idempotency-Key": "key-00000002"}), 409, "conflict")
    err(c.post(url, json={"action": "comment", "note": "x"}, headers={"Idempotency-Key": "bad key!"}), 400, "validation")
    # Without a key, a duplicate status change is still refused (it is already confirmed; nothing is appended).
    assert "already confirmed" in err(c.post(url, json=body), 400, "validation")["message"]
    assert len(c.get(url).json()["items"]) == 2


def test_concurrent_submissions_with_one_key_create_one_event(world):
    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    f = c.get(f"/api/findings?investigation={inv['id']}").json()["items"][0]
    url = f"/api/findings/{f['id']}/reviews"
    results = []

    def send():
        results.append(c.post(url, json={"action": "comment", "note": "parallel"}, headers={"Idempotency-Key": "parallel-key-1"}))

    threads = [threading.Thread(target=send) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r.status_code for r in results) == [200] * 5 + [201]
    assert len({r.json()["event"]["id"] for r in results}) == 1
    assert len(c.get(url).json()["items"]) == 1


def test_peer_rewritten_from_forwarded_header_is_not_a_fresh_identity():
    class Req:
        def __init__(self, peer, xff):
            self.client = type("C", (), {"host": peer})()
            self.headers = {"x-forwarded-for": xff}

    # What uvicorn's default proxy handling produces for a spoofed header from 127.0.0.1: the peer is copied from it.
    assert identity.client_address(Req("198.51.100.7", "198.51.100.7"), set()) == identity.UNVERIFIED_FORWARDED
    assert identity.client_address(Req("198.51.100.8", "10.9.9.9, 198.51.100.8"), set()) == identity.UNVERIFIED_FORWARDED
    assert identity.client_address(Req("127.0.0.1", ""), set()) == "127.0.0.1"
