"""Provider-independent AI layer. FAKE transports only (httpx.MockTransport, labelled): no network, no keys.
Error bodies marked CAPTURED were recorded from the real APIs on 2026-12-21 (docs/AI_PROVIDER_EVALUATION.md)."""
from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.engine import classifier as C
from app.llm import explain as X
from app.llm import registry
from app.llm.gemini_provider import GeminiProvider
from app.llm.ollama_provider import OllamaProvider
from app.llm.openai_compat_provider import GroqProvider, MistralProvider, OpenRouterProvider
from app.llm.prompts import SCHEMA, SYSTEM
from app.llm.provider import Limits
from app.models import ModelUsage

LIM = Limits(6000, 2000)
GOOD = json.dumps({"summary": "Commercial paper rose between the two year-ends.", "contextual_factors": [],
                   "quotes": [{"evidence_id": "E1", "text": "$6.0 billion of commercial paper outstanding"}], "advisory_category": C.MATERIAL_CHANGE})

# CAPTURED (2026-12-21)
GEMINI_BAD_KEY = {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT",
                            "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID", "domain": "googleapis.com"}]}}
GEMINI_503 = {"error": {"code": 503, "message": "This model is currently experiencing high demand. Spikes in demand are usually temporary. "
                                                "Please try again later.", "status": "UNAVAILABLE"}}
GEMINI_RETIRED = {"error": {"code": 404, "message": "This model models/gemini-2.5-flash-lite is no longer available to new users.", "status": "NOT_FOUND"}}
GROQ_BAD_KEY = {"error": {"message": "Invalid API Key", "type": "invalid_request_error", "code": "invalid_api_key"}}
MISTRAL_402 = {"object": "error", "message": "You need a subscription to access this API.", "type": "billing_no_api_budget_configured",
               "param": None, "code": "2314", "raw_status_code": 402}
# Documented shape (Gemini 429 with QuotaFailure + RetryInfo details), not captured: no quota was exhausted while testing.
GEMINI_429_DAY = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded",
                            "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                         "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
                                        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "43s"}]}}
GEMINI_429_MIN = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Rate limit",
                            "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                         "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
                                        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "3s"}]}}


def gemini_ok(text=GOOD, finish="STOP", thought=True):
    parts = ([{"text": "thinking...", "thought": True}] if thought else []) + [{"text": text}]
    return {"candidates": [{"content": {"parts": parts}, "finishReason": finish}],
            "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 40, "thoughtsTokenCount": 15}, "modelVersion": "gemini-helium",
            "responseId": "resp-1"}


class Recorder:  # FAKE transport: replays queued responses, records requests
    def __init__(self, *responses):
        self.queue, self.requests = list(responses), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]
        if isinstance(item, Exception):
            raise item
        status, body, headers = item if len(item) == 3 else (*item, {})
        return httpx.Response(status, json=body, headers=headers)


def make(cls, rec, **kw):
    sleeps = []
    p = cls("test-key-not-real", transport=httpx.MockTransport(rec), sleep=sleeps.append, **kw)
    return p, sleeps


def call(p, model="m"):
    return p.complete_json(model=model, system=SYSTEM, user="u", schema=SCHEMA, limits=LIM)


# --- Gemini ----------------------------------------------------------------------------------------------


def test_gemini_request_shape_and_parse_skips_thought_parts():
    rec = Recorder((200, gemini_ok()))
    p, _ = make(GeminiProvider, rec)
    r = call(p, "gemini-helium")
    req = rec.requests[0]
    body = json.loads(req.content)
    assert req.url.path == "/v1beta/models/gemini-helium:generateContent" and req.headers["x-goog-api-key"] == "test-key-not-real"
    assert body["generationConfig"]["responseMimeType"] == "application/json" and body["generationConfig"]["responseJsonSchema"] == SCHEMA
    assert body["generationConfig"]["maxOutputTokens"] == 2000 and body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert body["systemInstruction"]["parts"][0]["text"] == SYSTEM
    assert r.ok and r.text == GOOD and r.input_tokens == 120 and r.output_tokens == 55 and r.request_id == "resp-1"


@pytest.mark.parametrize("status,body,kind", [
    (400, GEMINI_BAD_KEY, "auth"), (503, GEMINI_503, "unavailable"), (404, GEMINI_RETIRED, "model_not_found"),
    (429, GEMINI_429_DAY, "quota"), (429, GEMINI_429_MIN, "rate_limited"), (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad"}}, "bad_request"),
])
def test_gemini_error_classification(status, body, kind):
    p, _ = make(GeminiProvider, Recorder((status, body)), max_retries=0)
    r = call(p)
    assert not r.ok and r.error_kind == kind


@pytest.mark.parametrize("payload,kind", [
    (gemini_ok(finish="MAX_TOKENS"), "truncated"), (gemini_ok(finish="SAFETY"), "refusal"),
    ({"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}}, "refusal"), (gemini_ok(text="  "), "malformed"),
])
def test_gemini_finish_reasons_fail_closed(payload, kind):
    p, _ = make(GeminiProvider, Recorder((200, payload)))
    assert call(p).error_kind == kind


def test_retry_honours_retry_after_and_then_succeeds():
    rec = Recorder((429, GEMINI_429_MIN), (200, gemini_ok()))
    p, sleeps = make(GeminiProvider, rec)
    r = call(p)
    assert r.ok and r.attempts == 2 and sleeps == [3.0]


def test_long_retry_after_is_not_slept_and_retries_are_bounded():
    p, sleeps = make(GeminiProvider, Recorder((429, GEMINI_429_DAY)), max_retry_wait_s=20)
    r = call(p)
    assert r.error_kind == "quota" and sleeps == [] and r.attempts == 1  # quota is not retried at all
    rec = Recorder((503, GEMINI_503))
    p, sleeps = make(GeminiProvider, rec, max_retries=2)
    r = call(p)
    assert r.error_kind == "unavailable" and r.attempts == 3 and len(rec.requests) == 3 and len(sleeps) == 2


def test_network_errors_and_timeouts_are_classified():
    for exc, kind in [(httpx.RemoteProtocolError("Server disconnected without sending a response."), "network"),  # seen live
                      (httpx.ReadTimeout("timed out"), "timeout"), (httpx.ConnectError("refused"), "network")]:
        p, _ = make(GeminiProvider, Recorder(exc), max_retries=0)
        assert call(p).error_kind == kind


def test_non_json_error_body_is_handled():
    def html(request):
        return httpx.Response(502, text="<html>Bad gateway</html>")

    p = GeminiProvider("k", transport=httpx.MockTransport(html), max_retries=0)
    r = call(p)
    assert r.error_kind == "unavailable" and "Bad gateway" in r.error


# --- OpenAI-compatible: Groq, OpenRouter, Mistral ------------------------------------------------------


def oa_ok(text=GOOD, finish="stop"):
    return {"id": "req-9", "model": "openai/gpt-oss-120b", "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 208, "completion_tokens": 103, "completion_tokens_details": {"reasoning_tokens": 62}}}


def test_groq_request_shape_strict_schema_and_reasoning_effort():
    rec = Recorder((200, oa_ok()))
    p, _ = make(GroqProvider, rec)
    r = call(p, "openai/gpt-oss-120b")
    req = rec.requests[0]
    body = json.loads(req.content)
    assert str(req.url) == "https://api.groq.com/openai/v1/chat/completions" and req.headers["authorization"] == "Bearer test-key-not-real"
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA and body["max_completion_tokens"] == 2000 and body["reasoning_effort"] == "low"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert r.ok and r.input_tokens == 208 and r.output_tokens == 103 and r.request_id == "req-9"


def test_groq_errors_daily_quota_vs_minute_limit():
    p, _ = make(GroqProvider, Recorder((401, GROQ_BAD_KEY)), max_retries=0)
    assert call(p).error_kind == "auth"
    p, _ = make(GroqProvider, Recorder((429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "7", "x-ratelimit-remaining-requests": "42"})), max_retries=0)
    r = call(p)
    assert r.error_kind == "rate_limited" and r.retry_after_s == 7.0
    p, _ = make(GroqProvider, Recorder((429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "600", "x-ratelimit-remaining-requests": "0"})), max_retries=0)
    assert call(p).error_kind == "quota"
    p, _ = make(GroqProvider, Recorder((400, {"error": {"message": "Generated JSON does not match the expected schema. Please adjust your prompt.",
                                                        "type": "invalid_request_error", "code": "json_validate_failed"}})), max_retries=0)
    assert call(p).error_kind == "malformed"


def test_mistral_402_is_billing_and_openrouter_error_in_200_body():
    p, _ = make(MistralProvider, Recorder((402, MISTRAL_402)), max_retries=0)
    r = call(p, "mistral-small-latest")
    assert r.error_kind == "billing" and "subscription" in r.error
    rec = Recorder((200, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day", "metadata": {"error_type": "rate_limit_exceeded"}}}))
    p, _ = make(OpenRouterProvider, rec, max_retries=0)
    r = call(p, "z-ai/glm-5.3:free")
    body = json.loads(rec.requests[0].content)
    assert r.error_kind == "quota" and body["provider"] == {"require_parameters": True} and rec.requests[0].headers["x-title"]


@pytest.mark.parametrize("finish,msg,kind", [("length", {}, "truncated"), ("content_filter", {}, "refusal"), ("stop", {"refusal": "I can't help"}, "refusal")])
def test_openai_compat_finish_reasons(finish, msg, kind):
    payload = oa_ok(finish=finish)
    payload["choices"][0]["message"].update(msg)
    p, _ = make(GroqProvider, Recorder((200, payload)))
    assert call(p).error_kind == kind


def test_ollama_request_shape_and_missing_model():
    rec = Recorder((200, {"model": "llama3.1:8b", "message": {"role": "assistant", "content": GOOD}, "done": True, "done_reason": "stop",
                          "prompt_eval_count": 300, "eval_count": 80}))
    p = OllamaProvider(None, base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(rec))
    r = call(p, "llama3.1:8b")
    body = json.loads(rec.requests[0].content)
    assert str(rec.requests[0].url) == "http://127.0.0.1:11434/api/chat" and body["format"] == SCHEMA and body["stream"] is False
    assert r.ok and r.input_tokens == 300 and r.output_tokens == 80
    p = OllamaProvider(None, transport=httpx.MockTransport(Recorder((404, {"error": "model 'x' not found, try pulling it first"}))), max_retries=0)
    assert call(p, "x").error_kind == "model_not_found"


# --- registry: selection, switching, chains ------------------------------------------------------------


def test_provider_selection_and_availability_without_network():
    s = Settings(_env_file=None, llm_provider="gemini")
    assert registry.availability(s) == (False, "Google Gemini (AI Studio) is selected but GEMINI_API_KEY is not set")
    assert isinstance(registry.build(s), registry.UnconfiguredProvider)
    s = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="k")
    assert registry.availability(s)[0] and isinstance(registry.build(s), GeminiProvider)
    assert isinstance(registry.build(Settings(_env_file=None, llm_provider="groq", ai_api_key="generic-key")), GroqProvider)  # AI_API_KEY fallback
    assert isinstance(registry.build(Settings(_env_file=None, llm_provider="ollama")), OllamaProvider)  # no key needed
    for name in ("openrouter", "mistral"):
        assert registry.build(Settings(_env_file=None, llm_provider=name, ai_api_key="k")).name == name


def test_models_for_ignores_another_providers_model_and_supports_chains():
    s = Settings(_env_file=None, llm_provider="gemini", llm_model_strong="claude-opus-5-5")
    chain, ignored = registry.models_for(s, "strong")
    assert chain == ["gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"] and ignored == ["claude-opus-5-5"]
    s = Settings(_env_file=None, llm_provider="groq", llm_model_cheap="openai/gpt-oss-20b, openai/gpt-oss-120b")
    assert registry.models_for(s, "cheap")[0] == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    s = Settings(_env_file=None, llm_provider="gemini", ai_model="gemini-3.5-flash-lite")
    assert registry.models_for(s, "strong")[0] == registry.models_for(s, "cheap")[0] == ["gemini-3.5-flash-lite"]


def test_chain_moves_to_next_model_only_for_avoidable_failures():
    rec = Recorder((503, GEMINI_503), (200, gemini_ok()))
    p, _ = make(GeminiProvider, rec, max_retries=0)
    r = registry.complete_with_chain(p, ["gemini-3.8-flash", "gemini-helium"], system=SYSTEM, user="u", schema=SCHEMA, limits=LIM, fallbacks=False)
    assert r.ok and r.extra["models_tried"] == ["gemini-3.8-flash", "gemini-helium"]
    rec = Recorder((400, GEMINI_BAD_KEY))
    p, _ = make(GeminiProvider, rec, max_retries=0)
    r = registry.complete_with_chain(p, ["a", "b"], system=SYSTEM, user="u", schema=SCHEMA, limits=LIM, fallbacks=False)
    assert r.error_kind == "auth" and r.extra["models_tried"] == ["a"]  # a bad key fails every model: do not burn calls


# --- explain: unavailable, quota stop, caching -------------------------------------------------------------


def test_explain_unconfigured_provider_says_unavailable_without_calling(session):
    from test_llm import _finding

    f = _finding(session)
    s = Settings(_env_file=None, llm_provider="gemini")
    r = X.explain_finding(session, f, registry.build(s), s)
    assert r["status"] == "unavailable" and "GEMINI_API_KEY" in r["errors"][0] and "summary" not in r
    session.flush()
    assert session.query(ModelUsage).count() == 0


def _real_findings(session, monkeypatch):
    from synthetic import build_scenario

    from app.engine.run import execute_run, start_run
    from app.models import Finding

    inv = build_scenario(session, monkeypatch)
    run = start_run(session, inv)
    session.commit()
    execute_run(session, run)
    return inv, run, session.query(Finding).filter_by(run_id=run.id).all()


def test_explain_run_stops_at_quota_and_skips_the_rest(session, monkeypatch):
    _, run, findings = _real_findings(session, monkeypatch)
    rec = Recorder((429, GEMINI_429_DAY))
    p, _ = make(GeminiProvider, rec)
    s = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="k")
    out = X.explain_run(session, run, p, s)
    assert out["stopped"]["error_kind"] == "quota" and out["attempted"] == 1
    assert len(rec.requests) == 2  # one finding, two models in its chain, then stop; nothing else is called
    assert len([f for f in findings if f.category != C.INSUFFICIENT_EVIDENCE]) > 1


def test_explanation_cache_reused_only_for_identical_input(session, monkeypatch):
    from app.engine.run import execute_run, start_run
    from app.models import Finding, FindingEvidence

    inv, run1, findings = _real_findings(session, monkeypatch)
    target = next(f for f in findings if f.category == C.POTENTIAL_CONTRADICTION)
    quote = next(e.quote for e in target.evidence if e.verified and e.quote)
    text = json.dumps({"summary": "The two statements differ.", "contextual_factors": [], "quotes": [{"evidence_id": "E1", "text": quote[:60]}],
                       "advisory_category": C.POTENTIAL_CONTRADICTION})
    rec = Recorder((200, gemini_ok(text=text)))
    p, _ = make(GeminiProvider, rec)
    s = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="k")
    r1 = X.explain_finding(session, target, p, s, run_id=run1.id)
    session.commit()
    assert r1["status"] == "ok", r1
    run2 = start_run(session, inv)
    session.commit()
    execute_run(session, run2)
    t2 = session.query(Finding).filter_by(run_id=run2.id, fingerprint=target.fingerprint).one()
    r2 = X.explain_finding(session, t2, p, s, run_id=run2.id)
    assert r2["cached_from_finding_id"] == target.id and len(rec.requests) == 1  # same input: no second call
    # Changed evidence text (as after a re-processing) changes the hash: the stale explanation is not reused.
    ev = session.query(FindingEvidence).filter_by(finding_id=t2.id).first()
    ev.quote = ev.quote + " (amended)"
    session.flush()
    session.expire(t2, ["evidence"])
    X.explain_finding(session, t2, p, s, run_id=run2.id)
    assert len(rec.requests) == 2
    # Another model also invalidates it.
    s2 = s.model_copy(update={"llm_model_strong": "gemini-3.8-flash"})
    t2.llm = None
    X.explain_finding(session, t2, p, s2, run_id=run2.id)
    assert len(rec.requests) == 3


def test_exact_secret_values_are_redacted_from_logs():
    import logging

    from app.logging_setup import JsonFormatter, register_secrets

    weird_key = "Zq8xL2mN4pR6tV8wY0aC2eG4iK6mO8qS0uW2yA4cE6gI8kM0oQ2sU4wY"  # not shaped like any known key
    register_secrets([weird_key])
    for text in [f"key={weird_key}", "x-goog-api-key: abcdefghijkl", "Groq gsk_ABCDEFGHIJKLMNOP", "AIzaSyA1234567890abcdefghijklmnop"]:
        rec = logging.LogRecord("t", logging.WARNING, __file__, 1, text, None, None)
        out = json.loads(JsonFormatter().format(rec))["msg"]
        assert "[REDACTED]" in out and weird_key not in out and "gsk_ABCDEFGH" not in out and "AIzaSyA123" not in out


def test_deadline_bounds_retries_and_chain():
    import time as _t

    calls = []

    def slow_503(request):
        calls.append(_t.monotonic())
        return httpx.Response(503, json=GEMINI_503)

    p = GeminiProvider("k", transport=httpx.MockTransport(slow_503), max_retries=5, sleep=lambda s: _t.sleep(min(s, 0.2)))
    deadline = _t.monotonic() + 3.0
    r = registry.complete_with_chain(p, ["a", "b", "c"], system=SYSTEM, user="u", schema=SCHEMA, limits=LIM, fallbacks=False, deadline=deadline)
    assert not r.ok and _t.monotonic() < deadline + 0.5
    assert len(calls) < 18  # far fewer than 3 models x 6 attempts


def test_fallback_provider_used_after_overload_but_never_after_bad_key(session, monkeypatch):
    from test_llm import _finding

    from app.llm.provider import CallResult

    class Down:  # FAKE primary
        name = "gemini"

        def __init__(self, kind):
            self.kind, self.calls = kind, 0

        def complete_json(self, *, model, **_):
            self.calls += 1
            return CallResult(ok=False, model=model, error="down", error_kind=self.kind)

    class Up:  # FAKE fallback, returns a valid explanation quoting the evidence
        name = "groq"

        def __init__(self):
            self.models = []

        def complete_json(self, *, model, user, **_):
            self.models.append(model)
            return CallResult(ok=True, model=model, input_tokens=5, output_tokens=5, text=json.dumps({
                "summary": "Commercial paper rose.", "contextual_factors": [],
                "quotes": [{"evidence_id": "E1", "text": "$6.0 billion of commercial paper outstanding"}], "advisory_category": C.MATERIAL_CHANGE}))

    up = Up()
    monkeypatch.setattr(registry, "build", lambda s, name=None, **k: up)
    s = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="k", groq_api_key="k2", llm_fallback_provider="groq",
                 llm_model_cheap="gemini-3.5-flash-lite")
    r = X.explain_finding(session, _finding(session), Down("unavailable"), s)
    assert r["status"] == "ok" and r["provider"] == "groq" and r["fallback_from"]["provider"] == "gemini"
    assert up.models == ["openai/gpt-oss-20b"]  # the primary's model name is never sent to the fallback
    session.flush()
    assert [u.provider for u in session.query(ModelUsage).order_by(ModelUsage.id)] == ["gemini", "groq"]
    up.models.clear()
    r = X.explain_finding(session, _finding(session), Down("auth"), s)
    assert r["status"] == "failed" and r["error_kind"] == "auth" and up.models == []


def test_broad_model_patterns_reject_other_providers_families():
    g, o = registry.SPECS["groq"], registry.SPECS["ollama"]
    assert g.model_ok("openai/gpt-oss-20b") and g.model_ok("llama-3.3-70b-versatile")
    assert not g.model_ok("gemini-3.5-flash-lite") and not g.model_ok("claude-opus-5-5") and not g.model_ok("mistral-small-latest")
    assert o.model_ok("llama3.1:8b") and not o.model_ok("gemini-helium")
    assert registry.SPECS["gemini"].model_ok("gemma-4-31b-it") and not registry.SPECS["gemini"].model_ok("openai/gpt-oss-20b")
