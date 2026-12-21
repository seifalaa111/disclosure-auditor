"""Shared HTTP machinery for the REST adapters (Gemini, OpenAI-compatible, Ollama).

Each adapter only builds its request and parses its response into a CallResult with an error_kind. Retrying is done
here, the same way for every provider: retryable kinds (rate limited, unavailable, timeout, network) are retried at most
`max_retries` times, waiting Retry-After when the provider gives one and an exponential backoff otherwise. A wait longer
than `max_retry_wait_s` is not slept: the call returns at once so a request thread never blocks for minutes."""
from __future__ import annotations

import json
import logging
import random
import time
from typing import Any, Callable

import httpx

from .provider import NETWORK, RETRYABLE, TIMEOUT, CallResult, Limits

log = logging.getLogger(__name__)


class HttpJsonProvider:
    name = "http"
    base_url = ""

    def __init__(self, api_key: str | None, *, base_url: str | None = None, timeout_s: float = 60.0, max_retries: int = 2,
                 max_retry_wait_s: float = 20.0, reasoning: str = "low", transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key
        self.base_url = (base_url or self.base_url).rstrip("/")
        self.max_retries = max(0, max_retries)
        self.max_retry_wait_s = max_retry_wait_s
        self.reasoning = reasoning
        self._sleep = sleep
        self._client = httpx.Client(timeout=httpx.Timeout(timeout_s, connect=min(10.0, timeout_s)), transport=transport)

    # --- adapter hooks -------------------------------------------------------------------------------
    def build_request(self, model: str, system: str, user: str, schema: dict, limits: Limits) -> tuple[str, dict, dict]:
        raise NotImplementedError

    def parse(self, resp: httpx.Response, model: str) -> CallResult:
        raise NotImplementedError

    # --- common --------------------------------------------------------------------------------------
    supports_deadline = True

    def complete_json(self, *, model: str, system: str, user: str, schema: dict, limits: Limits, fallbacks: bool = False,
                      deadline: float | None = None) -> CallResult:
        """deadline: time.monotonic() value after which no new attempt starts and no request may still be running."""
        started = time.perf_counter()
        attempt = 0
        while True:
            attempt += 1
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining < 1.0:
                return CallResult(ok=False, model=model, error="time limit for this explanation reached", error_kind=TIMEOUT,
                                  attempts=attempt - 1, latency_ms=int((time.perf_counter() - started) * 1000))
            res = self._once(model, system, user, schema, limits, remaining)
            res.attempts = attempt
            res.latency_ms = int((time.perf_counter() - started) * 1000)
            if res.ok or res.error_kind not in RETRYABLE or attempt > self.max_retries:
                if not res.ok:
                    log.warning("ai call failed", extra={"data": {"provider": self.name, "model": model, "kind": res.error_kind,
                                                                  "attempts": attempt, "error": (res.error or "")[:200]}})
                return res
            wait = res.retry_after_s if res.retry_after_s is not None else min(8.0, 2 ** (attempt - 1)) + random.uniform(0, 0.5)
            if wait > self.max_retry_wait_s or (deadline is not None and time.monotonic() + wait > deadline - 1.0):
                res.error = f"{res.error} (retry would need a {wait:.0f} s wait; not waited)"
                return res
            self._sleep(wait)

    def _once(self, model: str, system: str, user: str, schema: dict, limits: Limits, remaining: float | None = None) -> CallResult:
        url, headers, body = self.build_request(model, system, user, schema, limits)
        try:
            if remaining is None:
                resp = self._client.post(url, headers=headers, json=body)
            else:
                t = self._client.timeout
                resp = self._client.post(url, headers=headers, json=body,
                                         timeout=httpx.Timeout(min(t.read or remaining, remaining), connect=min(t.connect or 10.0, remaining)))
        except httpx.TimeoutException:
            return CallResult(ok=False, model=model, error="request timed out", error_kind=TIMEOUT)
        except httpx.HTTPError as exc:  # connect errors, dropped connections (observed live: RemoteProtocolError)
            return CallResult(ok=False, model=model, error=f"network error ({type(exc).__name__})", error_kind=NETWORK)
        try:
            return self.parse(resp, model)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            from .provider import MALFORMED

            return CallResult(ok=False, model=model, error=f"unexpected response shape ({type(exc).__name__})", error_kind=MALFORMED)

    def close(self) -> None:
        self._client.close()


def body_json(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {"_raw": data}
    except (json.JSONDecodeError, ValueError):
        return {"_text": resp.text[:500]}


def parse_retry_after(value: str | None) -> float | None:
    """Retry-After in seconds ("12", "1.5") or Gemini-style durations ("12s", "1.5s"); dates are not used by these APIs."""
    if not value:
        return None
    v = str(value).strip().lower().removesuffix("s")
    try:
        return max(0.0, float(v))
    except ValueError:
        return None


def short(text: str | None, n: int = 240) -> str:
    return (text or "").replace("\n", " ")[:n]
