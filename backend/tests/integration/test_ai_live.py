"""LIVE AI provider checks (marker ai_live): real API calls on the free tiers, with keys read from the project .env.
Run: AUDITOR_TEST_CACHE=<cache dir> .venv/Scripts/python -m pytest -m "ai_live" tests/integration/test_ai_live.py -v
Each test skips (not passes) when its key is missing. Inputs are public SEC text or a synthetic example."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.config import PROJECT_DIR, Settings
from app.engine import classifier as C
from app.llm import explain as X
from app.llm import registry
from app.llm.provider import EvidencePackage, EvidencePassage

pytestmark = pytest.mark.ai_live

E1 = "As of September 30, 2023, the Company had $6.0 billion of commercial paper outstanding."
E2 = "As of September 28, 2024, the Company had $10.0 billion of commercial paper outstanding."


def env_file_keys() -> dict[str, str]:
    p = Path(PROJECT_DIR) / ".env"
    if not p.exists():
        return {}
    return {k: v.strip().strip('"').strip("'") for k, v in re.findall(r"^([A-Z_]+)\s*=\s*(.*)$", p.read_text(encoding="utf-8"), re.M) if v.strip()}


KEYS = env_file_keys()


def live_settings(provider: str, **kw) -> Settings:
    key_attr = registry.SPECS[provider].key_attr
    if key_attr and not KEYS.get(key_attr.upper()):
        pytest.skip(f"{key_attr.upper()} not in .env")
    extra = {key_attr: KEYS[key_attr.upper()]} if key_attr else {}
    return Settings(_env_file=None, llm_provider=provider, **extra, **kw)


class _Finding:  # a plain finding-shaped object built from the synthetic package (not persisted)
    def __init__(self, category):
        from types import SimpleNamespace

        self.id, self.investigation_id, self.fingerprint, self.category, self.llm = None, None, "live", category, None
        self.title, self.explanation = "Commercial paper up", "Commercial paper rose 66.7 percent between fiscal year-ends."
        self.contextual_reasons = [{"text": "Possible new borrowing"}]
        self.numeric_comparison = {"earlier": 6.0e9, "later": 10.0e9, "relative_change": 0.667}
        self.evidence = [SimpleNamespace(role="earlier", label="FY2023 Item 7", quote=E1, verified=True),
                         SimpleNamespace(role="later", label="FY2024 Item 7", quote=E2, verified=True)]


@pytest.mark.parametrize("provider,category", [("gemini", C.MATERIAL_CHANGE), ("gemini", C.POTENTIAL_CONTRADICTION),
                                               ("groq", C.MATERIAL_CHANGE), ("groq", C.POTENTIAL_CONTRADICTION)])
def test_real_explanation_passes_validation(session, provider, category):
    s = live_settings(provider)
    f = _Finding(category)
    r = X.explain_finding(session, f, registry.build(s), s)
    print(provider, category, {k: r.get(k) for k in ("status", "model", "error_kind", "errors")}, r.get("usage"))
    if r["status"] == "failed" and r.get("error_kind") in ("unavailable", "rate_limited", "quota", "timeout", "network"):
        pytest.skip(f"provider temporarily unable: {r['errors']}")  # recorded in the output, not counted as a pass
    assert r["status"] == "ok", r
    assert r["quotes"] and all(q["text"] in (E1 + E2) or q["text"].strip() in (E1 + " " + E2) for q in r["quotes"])
    assert r["usage"]["input_tokens"] > 0 and r["usage"]["output_tokens"] > 0
    assert "fraud" not in r["summary"].lower()


@pytest.mark.parametrize("provider,bad", [("gemini", "AIzaInvalidKeyForTesting000000000000000"), ("groq", "gsk_invalid_key_for_testing")])
def test_real_invalid_key_is_auth(provider, bad):
    s = live_settings(provider)
    key_attr = registry.SPECS[provider].key_attr
    s = s.model_copy(update={key_attr: bad})
    models = registry.models_for(s, "cheap")[0]
    p = registry.build(s)
    r = registry.complete_with_chain(p, models, system="Reply with JSON.", user="Synthetic: say hello.",
                                     schema={"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"], "additionalProperties": False},
                                     limits=X.Limits(500, 200), fallbacks=False)
    assert not r.ok and r.error_kind == "auth" and r.extra["models_tried"] == models[:1], r


def test_real_mistral_without_plan_is_billing():
    s = live_settings("mistral")
    p = registry.build(s)
    r = p.complete_json(model="mistral-small-latest", system="Reply with JSON.", user="Synthetic: say hello.",
                        schema={"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"], "additionalProperties": False},
                        limits=X.Limits(500, 200))
    if r.ok:
        pytest.skip("this Mistral key now has a plan: generation works; update docs/AI_PROVIDER_EVALUATION.md")
    assert r.error_kind == "billing", r


@pytest.mark.live
def test_real_explain_endpoint_on_an_apple_finding(engine, live_settings):
    """Issue A proof: POST /findings/{id}/explain on a real Apple finding through the API, with Gemini."""
    from fastapi.testclient import TestClient

    from app.jobs import handlers  # noqa: F401
    from app.jobs.worker import run_one
    from app.main import create_app
    from app.sec import client as client_mod
    from app.sec.client import SecClient

    ai = live_settings_ai = None  # noqa: F841
    s = live_settings_for_app = live_settings.model_copy(update={"llm_provider": "gemini", "gemini_api_key": KEYS.get("GEMINI_API_KEY")})
    if not s.gemini_api_key:
        pytest.skip("GEMINI_API_KEY not in .env")
    sec = SecClient(live_settings)
    client_mod.set_client(sec)
    try:
        with TestClient(create_app(s, start_worker=False)) as api:
            api.post("/api/companies/320193/refresh?fy_from=2022")
            while run_one():
                pass
            api.post("/api/filings/ingest", json={"cik": "320193", "accessions": ["0000320193-23-000106", "0000320193-24-000123"], "process": True})
            while run_one():
                pass
            inv = api.post("/api/investigations", json={"cik": "320193", "topic_key": "debt", "fiscal_year_from": 2023, "fiscal_year_to": 2024}).json()
            api.post(f"/api/investigations/{inv['id']}/runs")
            while run_one():
                pass
            items = api.get(f"/api/findings?investigation={inv['id']}&page_size=200").json()["items"]
            target = next(i for i in items if (i["numeric_headline"] or {}).get("concept") == "us-gaap:CommercialPaper")
            r = api.post(f"/api/findings/{target['id']}/explain")
            assert r.status_code == 200, r.text
            llm = r.json()["llm"]
            print("APPLE EXPLAIN", {k: llm.get(k) for k in ("status", "model", "error_kind", "errors", "summary", "quotes", "advisory_category")}, llm.get("usage"))
            if llm["status"] == "failed" and llm.get("error_kind") in ("unavailable", "rate_limited", "quota", "timeout", "network"):
                pytest.skip(f"Gemini temporarily unable: {llm['errors']}")
            assert llm["status"] == "ok", llm
            d = api.get(f"/api/findings/{target['id']}").json()
            assert d["status"] == "unreviewed" and d["category"] == target["category"]
            again = api.post(f"/api/findings/{target['id']}/explain").json()["llm"]
            assert again.get("input_hash") == llm["input_hash"] and again.get("reused") is True
            assert again["usage"]["request_id"] == llm["usage"]["request_id"]  # the stored result, not a second call
    finally:
        client_mod.set_client(None)
        sec.close()


def test_real_gemini_with_groq_fallback_strong_tier(session):
    """The recommended configuration (AI_PROVIDER=gemini, AI_FALLBACK_PROVIDER=groq) on the tier that saw 503s."""
    s = live_settings("gemini", llm_fallback_provider="groq", llm_deadline_s=45)
    if not KEYS.get("GROQ_API_KEY"):
        pytest.skip("GROQ_API_KEY not in .env")
    s = s.model_copy(update={"groq_api_key": KEYS["GROQ_API_KEY"]})
    f = _Finding(C.POTENTIAL_CONTRADICTION)
    r = X.explain_finding(session, f, registry.build(s), s)
    print("FALLBACK", {k: r.get(k) for k in ("status", "provider", "model", "error_kind", "fallback_from")}, r.get("usage", {}).get("latency_ms"))
    assert r["status"] == "ok", r
    assert r["usage"]["latency_ms"] < 50_000


def test_real_switch_to_groq_when_gemini_model_is_missing(session):
    """Forces a real cross-provider switch: Gemini answers 404 for a model id that does not exist."""
    if not KEYS.get("GROQ_API_KEY"):
        pytest.skip("GROQ_API_KEY not in .env")
    s = live_settings("gemini", llm_fallback_provider="groq", llm_model_strong="gemini-0-does-not-exist")
    s = s.model_copy(update={"groq_api_key": KEYS["GROQ_API_KEY"]})
    r = X.explain_finding(session, _Finding(C.POTENTIAL_CONTRADICTION), registry.build(s), s)
    print("SWITCH", {k: r.get(k) for k in ("status", "provider", "model", "fallback_from")})
    assert r["fallback_from"]["provider"] == "gemini" and r["fallback_from"]["error_kind"] == "model_not_found"
    assert r["provider"] == "groq" and r["model"] in registry.SPECS["groq"].strong
    assert r["status"] == "ok", r
