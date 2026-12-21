"""Google Gemini API (AI Studio key) through the REST generateContent method.

Request and response shapes were checked against live calls on 2026-12-21 (see docs/AI_PROVIDER_EVALUATION.md):
JSON is constrained with generationConfig.responseMimeType + responseJsonSchema; usage is in usageMetadata
(promptTokenCount, candidatesTokenCount, thoughtsTokenCount); an invalid key is HTTP 400 with reason API_KEY_INVALID;
overload is 503 UNAVAILABLE; a retired model is 404 NOT_FOUND; limits are 429 RESOURCE_EXHAUSTED."""
from __future__ import annotations

import httpx

from .http_provider import HttpJsonProvider, body_json, parse_retry_after, short
from .provider import (AUTH, BAD_REQUEST, MALFORMED, MODEL_NOT_FOUND, QUOTA, RATE_LIMITED, REFUSAL, TRUNCATED, UNAVAILABLE,
                       CallResult, Limits)

REFUSAL_REASONS = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "LANGUAGE"}
THINKING_LEVEL = {"low": "low", "medium": "medium", "high": "high"}


class GeminiProvider(HttpJsonProvider):
    name = "gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta"

    def build_request(self, model: str, system: str, user: str, schema: dict, limits: Limits) -> tuple[str, dict, dict]:
        gen = {"responseMimeType": "application/json", "responseJsonSchema": schema, "maxOutputTokens": limits.max_output_tokens}
        if self.reasoning in THINKING_LEVEL:
            gen["thinkingConfig"] = {"thinkingLevel": THINKING_LEVEL[self.reasoning]}
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": gen}
        return f"{self.base_url}/models/{model}:generateContent", {"x-goog-api-key": self.api_key or ""}, body

    def parse(self, resp: httpx.Response, model: str) -> CallResult:
        data = body_json(resp)
        if resp.status_code != 200:
            return self._error(resp, data, model)
        usage = data.get("usageMetadata") or {}
        thoughts = usage.get("thoughtsTokenCount") or 0
        base = dict(model=data.get("modelVersion") or model, request_id=data.get("responseId"),
                    input_tokens=usage.get("promptTokenCount") or 0,
                    output_tokens=(usage.get("candidatesTokenCount") or 0) + thoughts, extra={"thinking_tokens": thoughts})
        cands = data.get("candidates") or []
        if not cands:
            reason = (data.get("promptFeedback") or {}).get("blockReason")
            return CallResult(ok=False, error=f"prompt blocked ({reason or 'no candidates'})", error_kind=REFUSAL, stop_reason=reason, **base)
        cand = cands[0]
        finish = cand.get("finishReason")
        if finish == "MAX_TOKENS":
            return CallResult(ok=False, error="output token limit reached before the JSON was complete", error_kind=TRUNCATED, stop_reason=finish, **base)
        if finish in REFUSAL_REASONS:
            return CallResult(ok=False, error=f"model declined ({finish})", error_kind=REFUSAL, stop_reason=finish, **base)
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought") and "text" in p)
        if finish not in (None, "STOP") or not text.strip():
            return CallResult(ok=False, error=f"no usable text (finishReason {finish})", error_kind=MALFORMED, stop_reason=finish, **base)
        return CallResult(ok=True, text=text, stop_reason=finish, **base)

    @staticmethod
    def _error(resp: httpx.Response, data: dict, model: str) -> CallResult:
        err = data.get("error") or {}
        status, message = err.get("status", ""), short(err.get("message") or data.get("_text"))
        details = err.get("details") or []
        reasons = {d.get("reason") for d in details if isinstance(d, dict)}
        code = resp.status_code

        def fail(kind, msg=None, retry=None):
            return CallResult(ok=False, model=model, error=f"HTTP {code} {status}: {msg or message}".strip(), error_kind=kind, retry_after_s=retry)

        if "API_KEY_INVALID" in reasons or code in (401, 403) or status in ("UNAUTHENTICATED", "PERMISSION_DENIED"):
            return fail(AUTH)
        if code == 404 or status == "NOT_FOUND":
            return fail(MODEL_NOT_FOUND)
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            retry = None
            per_day = False
            for d in details:
                if not isinstance(d, dict):
                    continue
                if d.get("@type", "").endswith("RetryInfo"):
                    retry = parse_retry_after(d.get("retryDelay"))
                for v in d.get("violations") or []:
                    qid = f"{v.get('quotaId', '')} {v.get('quotaMetric', '')}".lower()
                    per_day = per_day or "perday" in qid or "per_day" in qid
            return fail(QUOTA if per_day else RATE_LIMITED, retry=retry)
        if code >= 500 or status in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED"):
            return fail(UNAVAILABLE)
        return fail(BAD_REQUEST)
