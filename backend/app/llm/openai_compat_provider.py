"""Chat-completions adapters for providers that expose the OpenAI-compatible wire format: Groq, OpenRouter, Mistral.

JSON is requested with response_format {"type": "json_schema", "json_schema": {"name", "strict": true, "schema"}}.
Groq strict mode was checked live on 2026-12-21 (openai/gpt-oss-120b and -20b); Mistral's key returned 402 (no plan)
and OpenRouter had no key, so for those two only the error paths and request shape are tested (fake transport)."""
from __future__ import annotations

import httpx

from .http_provider import HttpJsonProvider, body_json, parse_retry_after, short
from .provider import (AUTH, BAD_REQUEST, BILLING, MALFORMED, MODEL_NOT_FOUND, QUOTA, RATE_LIMITED, REFUSAL, TIMEOUT, TRUNCATED,
                       UNAVAILABLE, CallResult, Limits)


class OpenAICompatProvider(HttpJsonProvider):
    name = "openai_compat"
    max_tokens_field = "max_tokens"

    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key or ''}"}

    def extra_body(self, model: str) -> dict:
        return {}

    def build_request(self, model: str, system: str, user: str, schema: dict, limits: Limits) -> tuple[str, dict, dict]:
        body = {"model": model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                self.max_tokens_field: limits.max_output_tokens,
                "response_format": {"type": "json_schema", "json_schema": {"name": "finding_explanation", "strict": True, "schema": schema}},
                **self.extra_body(model)}
        return f"{self.base_url}/chat/completions", self.headers(), body

    def parse(self, resp: httpx.Response, model: str) -> CallResult:
        data = body_json(resp)
        if resp.status_code != 200 or "error" in data:  # OpenRouter can return an error body with HTTP 200
            return self.error(resp, data, model)
        usage = data.get("usage") or {}
        base = dict(model=data.get("model") or model, request_id=data.get("id"), input_tokens=usage.get("prompt_tokens") or 0,
                    output_tokens=usage.get("completion_tokens") or 0,
                    extra={"reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")})
        choice = (data.get("choices") or [None])[0]
        if not choice:
            return CallResult(ok=False, error="response had no choices", error_kind=MALFORMED, **base)
        finish = choice.get("finish_reason")
        msg = choice.get("message") or {}
        if msg.get("refusal"):
            return CallResult(ok=False, error=f"model declined: {short(msg['refusal'], 120)}", error_kind=REFUSAL, stop_reason=finish, **base)
        if finish == "length":
            return CallResult(ok=False, error="output token limit reached before the JSON was complete", error_kind=TRUNCATED, stop_reason=finish, **base)
        if finish == "content_filter":
            return CallResult(ok=False, error="model declined (content filter)", error_kind=REFUSAL, stop_reason=finish, **base)
        if finish == "error":
            return CallResult(ok=False, error="provider reported an error mid-response", error_kind=UNAVAILABLE, stop_reason=finish, **base)
        text = msg.get("content")
        if isinstance(text, list):  # some providers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        if not text or not str(text).strip():
            return CallResult(ok=False, error=f"no text in response (finish_reason {finish})", error_kind=MALFORMED, stop_reason=finish, **base)
        return CallResult(ok=True, text=str(text), stop_reason=finish, **base)

    def error(self, resp: httpx.Response, data: dict, model: str) -> CallResult:
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        code = resp.status_code if resp.status_code != 200 else (err.get("code") if isinstance(err.get("code"), int) else 500)
        message = short(err.get("message") or data.get("message") or data.get("_text"))
        etype = str(err.get("type") or data.get("type") or err.get("code") or "")
        retry = parse_retry_after(resp.headers.get("retry-after"))

        def fail(kind):
            return CallResult(ok=False, model=model, error=f"HTTP {code}: {message}".strip(), error_kind=kind, retry_after_s=retry)

        if code in (401, 403):
            return fail(AUTH)
        if code == 402 or "billing" in etype:
            return fail(BILLING)
        if code == 404 or "model_not_found" in etype or "decommissioned" in etype or "does not exist" in message.lower():
            return fail(MODEL_NOT_FOUND)
        if code == 408:
            return fail(TIMEOUT)
        if code == 429:
            return fail(QUOTA if self.is_quota(resp, message) else RATE_LIMITED)
        if code in (400, 422) and ("json_validate_failed" in etype or "does not match the expected schema" in message.lower()):
            return fail(MALFORMED)
        if code >= 498:
            return fail(UNAVAILABLE)
        return fail(BAD_REQUEST)

    def is_quota(self, resp: httpx.Response, message: str) -> bool:
        return False


class GroqProvider(OpenAICompatProvider):
    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    max_tokens_field = "max_completion_tokens"

    def extra_body(self, model: str) -> dict:
        # gpt-oss models take reasoning_effort; others reject unknown values, so only send it to them.
        if model.startswith("openai/gpt-oss") and self.reasoning in ("low", "medium", "high"):
            return {"reasoning_effort": self.reasoning}
        return {}

    def is_quota(self, resp: httpx.Response, message: str) -> bool:
        # x-ratelimit-*-requests always refers to requests per day (Groq rate-limit docs).
        return resp.headers.get("x-ratelimit-remaining-requests") == "0"


class OpenRouterProvider(OpenAICompatProvider):
    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"

    def headers(self) -> dict:
        return {**super().headers(), "X-Title": "Financial Disclosure Contradiction Auditor"}

    def extra_body(self, model: str) -> dict:
        body = {"provider": {"require_parameters": True}}  # route only to endpoints that honour response_format
        if self.reasoning in ("low", "medium", "high"):
            body["reasoning"] = {"effort": self.reasoning}
        return body

    def is_quota(self, resp: httpx.Response, message: str) -> bool:
        return "per-day" in message.lower() or "per day" in message.lower()


class MistralProvider(OpenAICompatProvider):
    name = "mistral"
    base_url = "https://api.mistral.ai/v1"
