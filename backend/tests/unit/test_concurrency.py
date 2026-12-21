"""Issue C: analyst reviews while a run is active, and while an AI explanation is in flight. File-backed SQLite in WAL
mode (the engine fixture), real threads; the interleavings are forced with hooks, not left to timing luck."""
from __future__ import annotations

import json
import threading
import time

from app.engine import run as RUN
from test_api import _create, _run, drain, world  # noqa: F401 - fixture


def _setup(c):
    inv = _create(c).json()
    _run(c, inv["id"])
    f1 = c.get(f"/api/findings?investigation={inv['id']}").json()["items"][0]
    r = c.post(f"/api/findings/{f1['id']}/reviews", json={"action": "status", "new_status": "needs_investigation", "expected_status": "unreviewed"})
    assert r.status_code == 201
    return inv, f1


def _latest(c, inv, fp):
    items = c.get(f"/api/findings?investigation={inv['id']}").json()["items"]
    return next(i for i in items if i["fingerprint"] == fp)


def test_review_posted_while_run_holds_the_lock_in_persist_lands_on_the_new_run(world, monkeypatch):
    c = world
    inv, f1 = _setup(c)
    orig = RUN.persist
    entered = threading.Event()

    def slow_persist(rc):
        out = orig(rc)  # write lock taken, earlier decisions read, findings written, not committed yet
        entered.set()
        time.sleep(1.0)
        return out

    monkeypatch.setattr(RUN, "persist", slow_persist)
    assert c.post(f"/api/investigations/{inv['id']}/runs").status_code == 202
    t = threading.Thread(target=drain)
    t.start()
    assert entered.wait(30)
    started = time.perf_counter()
    r = c.post(f"/api/findings/{f1['id']}/reviews", json={"action": "status", "new_status": "confirmed", "expected_status": "needs_investigation"})
    waited = time.perf_counter() - started
    t.join(30)
    assert r.status_code == 201, r.text
    body = r.json()
    assert waited > 0.3  # it waited for the run's commit instead of racing it
    assert body["resolved_to_latest_run"] and body["finding"]["status"] == "confirmed"
    new = _latest(c, inv, f1["fingerprint"])
    assert new["id"] == body["finding"]["id"] and new["status"] == "confirmed" and new["run_id"] != f1["run_id"]
    hist = [h["action"] for h in c.get(f"/api/findings/{new['id']}/reviews").json()["items"]]
    assert hist == ["status", "carry_over", "status"]  # no decision lost: carried over, then the new one on top


def test_review_committed_just_before_persist_is_carried_over(world, monkeypatch):
    c = world
    inv, f1 = _setup(c)
    orig = RUN.persist
    results = []

    def review_then_persist(rc):
        t = threading.Thread(target=lambda: results.append(c.post(f"/api/findings/{f1['id']}/reviews", json={
            "action": "status", "new_status": "confirmed", "expected_status": "needs_investigation"})))
        t.start()
        t.join(10)
        assert not t.is_alive(), "review blocked while the run was between stages"
        return orig(rc)

    monkeypatch.setattr(RUN, "persist", review_then_persist)
    c.post(f"/api/investigations/{inv['id']}/runs")
    drain()
    assert results[0].status_code == 201 and results[0].json()["resolved_to_latest_run"] is False
    new = _latest(c, inv, f1["fingerprint"])
    assert new["status"] == "confirmed"
    hist = c.get(f"/api/findings/{new['id']}/reviews").json()["items"]
    assert [h["action"] for h in hist] == ["status", "status", "carry_over"] and hist[-1]["new_status"] == "confirmed"


def test_reviews_are_not_blocked_during_the_text_track(world, monkeypatch):
    """Regression: comparison rows used to keep SQLite's write lock until the next stage commit."""
    c = world
    inv, f1 = _setup(c)
    orig = RUN.text_track
    timing = {}

    def text_track_then_review(rc):
        orig(rc)
        t0 = time.perf_counter()
        th = threading.Thread(target=lambda: timing.setdefault("resp", c.post(f"/api/findings/{f1['id']}/reviews",
                                                                                json={"action": "comment", "note": "during the run"})))
        th.start()
        th.join(5)
        timing["s"] = time.perf_counter() - t0
        assert not th.is_alive(), "review was blocked by the running investigation"

    monkeypatch.setattr(RUN, "text_track", text_track_then_review)
    c.post(f"/api/investigations/{inv['id']}/runs")
    drain()
    assert timing["resp"].status_code == 201 and timing["s"] < 3


def test_review_during_a_slow_ai_explanation_is_not_overwritten(world, monkeypatch):
    from app.api.routers import investigations as R
    from app.llm.provider import CallResult

    c = world
    inv = _create(c).json()
    _run(c, inv["id"])
    f = c.get(f"/api/findings?investigation={inv['id']}").json()["items"][0]
    inside = threading.Event()

    class SlowProvider:  # FAKE: valid output after a delay, so a review can land mid-call
        name = "gemini"

        def complete_json(self, *, model, user, **_):
            inside.set()
            time.sleep(1.0)
            import re

            key, block = re.search(r'<filing_text_\w+ id="(E\d+)"[^>]*>\n(.*?)\n</filing_text', user, re.S).groups()
            text = json.dumps({"summary": "The statements differ between the two filings.", "contextual_factors": [],
                               "quotes": [{"evidence_id": key, "text": block[:60]}], "advisory_category": f["category"]})
            return CallResult(ok=True, text=text, model=model, input_tokens=10, output_tokens=10)

    c.app.state.settings = c.app.state.settings.model_copy(update={"gemini_api_key": "test-key-not-real"})
    c.put("/api/settings", json={"llm_provider": "gemini"})
    monkeypatch.setattr(R, "get_provider", lambda s: SlowProvider())
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("explain", c.post(f"/api/findings/{f['id']}/explain")))
    t.start()
    assert inside.wait(10)
    r = c.post(f"/api/findings/{f['id']}/reviews", json={"action": "status", "new_status": "confirmed", "expected_status": "unreviewed"})
    t.join(30)
    assert r.status_code == 201 and out["explain"].status_code == 200 and out["explain"].json()["llm"]["status"] == "ok", out["explain"].text
    d = c.get(f"/api/findings/{f['id']}").json()
    assert d["status"] == "confirmed" and d["llm"]["status"] == "ok"  # the explanation's write did not reset the decision
