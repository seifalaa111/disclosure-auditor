"""Anthropic Messages API provider (official SDK). Structured JSON output via output_config.format; the SDK retries
429/5xx and connection errors itself (max_retries), so there is no retry loop here."""
from __future__ import annotations

import logging
import time

try:
    import anthropic
except ImportError:  # optional dependency: the app runs without it (AI_PROVIDER other than anthropic)
    anthropic = None

from .provider import (AUTH, BAD_REQUEST, MODEL_NOT_FOUND, NETWORK, NOT_CONFIGURED, RATE_LIMITED, REFUSAL, TRUNCATED,
                       UNAVAILABLE, CallResult, Limits)

log = logging.getLogger(__name__)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept the server-side `fallbacks` parameter (refusal fallback). Haiku 5.5 has none.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str | None = None, timeout_s: float = 60.0, max_retries: int = 2, client=None):
        # The key comes from settings/env only. Without one the SDK resolves credentials itself
        # (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile).
        # The SDK raises CredentialsError from the constructor when nothing resolves; that is recorded and every call
        # then fails closed with a stored reason instead of an exception reaching the API layer.
        self._client = client
        self.unavailable: str | None = None
        if client is None and anthropic is None:
            self.unavailable = "the anthropic package is not installed (pip install anthropic)"
        elif client is None:
            try:
                kw = {"api_key": api_key} if api_key else {}
                self._client = anthropic.Anthropic(timeout=timeout_s, max_retries=max_retries, **kw)
            except anthropic.AnthropicError as exc:
                self.unavailable = f"no usable Anthropic credentials ({type(exc).__name__})"

    def complete_json(self, *, model: str, system: str, user: str, schema: dict, limits: Limits, fallbacks: bool) -> CallResult:
        kwargs = dict(
            model=model,
            max_tokens=limits.max_output_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        )
        use_fallbacks = fallbacks and model in FALLBACK_MODELS
        started = time.perf_counter()
        if self.unavailable:
            return self._fail(started, model, self.unavailable, NOT_CONFIGURED)
        try:
            if use_fallbacks:
                resp = self._client.beta.messages.create(**kwargs, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                resp = self._client.messages.create(**kwargs)
        except anthropic.AuthenticationError:
            return self._fail(started, model, "authentication failed (check ANTHROPIC_API_KEY or sign-in)", AUTH)
        except anthropic.PermissionDeniedError:
            return self._fail(started, model, "permission denied for this model or workspace", AUTH)
        except anthropic.NotFoundError:
            return self._fail(started, model, f"model not found: {model}", MODEL_NOT_FOUND)
        except anthropic.BadRequestError as exc:
            return self._fail(started, model, f"request rejected: {exc.message}", BAD_REQUEST)
        except anthropic.RateLimitError:
            return self._fail(started, model, "rate limited after SDK retries", RATE_LIMITED)
        except anthropic.APIStatusError as exc:
            return self._fail(started, model, f"API error {exc.status_code}", UNAVAILABLE if exc.status_code >= 500 else BAD_REQUEST)
        except anthropic.APIConnectionError:
            return self._fail(started, model, "could not reach the API", NETWORK)
        except anthropic.AnthropicError as exc:  # e.g. CredentialsError when a sign-in expires between calls
            return self._fail(started, model, f"SDK error ({type(exc).__name__})", NOT_CONFIGURED if isinstance(exc, getattr(anthropic, "CredentialsError", ())) else UNAVAILABLE)
        latency = int((time.perf_counter() - started) * 1000)
        usage = getattr(resp, "usage", None)
        base = dict(model=getattr(resp, "model", model), latency_ms=latency, stop_reason=getattr(resp, "stop_reason", None),
                    input_tokens=getattr(usage, "input_tokens", 0) or 0, output_tokens=getattr(usage, "output_tokens", 0) or 0,
                    request_id=getattr(resp, "_request_id", None))
        if base["stop_reason"] == "refusal":
            details = getattr(resp, "stop_details", None)
            return CallResult(ok=False, error=f"model declined (category {getattr(details, 'category', None)})", error_kind=REFUSAL, **base)
        if base["stop_reason"] == "max_tokens":
            return CallResult(ok=False, error="output token limit reached before the JSON was complete", error_kind=TRUNCATED, **base)
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
        if text is None:
            from .provider import MALFORMED

            return CallResult(ok=False, error="response had no text block", error_kind=MALFORMED, **base)
        return CallResult(ok=True, text=text, **base)

    @staticmethod
    def _fail(started: float, model: str, error: str, kind: str) -> CallResult:
        log.warning("llm call failed: %s", error)
        return CallResult(ok=False, model=model, latency_ms=int((time.perf_counter() - started) * 1000), error=error, error_kind=kind)
