"""SEC EDGAR HTTP client: declared User-Agent, throttling, retries, disk cache.

SEC fair-access rules: declare a User-Agent with contact information and stay
under 10 requests per second. This client throttles to SEC_MAX_RPS (default 5,
hard cap 9), retries 429/5xx/transport errors with exponential backoff that
honours Retry-After, and caches responses on disk keyed by URL.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..config import Settings, get_settings
from ..logging_setup import log

logger = logging.getLogger(__name__)

# Cache lifetime per kind of resource, in seconds. Archived filing documents never change.
CACHE_TTL = {
    "archive": None,  # forever
    "submissions": 12 * 3600,
    "companyfacts": 12 * 3600,
    "tickers": 24 * 3600,
}

ALLOWED_HOSTS = {"www.sec.gov", "data.sec.gov"}


class SecError(Exception):
    """Base error for SEC access."""


class SecNotFound(SecError):
    pass


class SecUpstreamError(SecError):
    """SEC unreachable or kept failing after retries."""


@dataclass
class SecResponse:
    url: str
    content: bytes
    content_type: str
    from_cache: bool
    fetched_at: datetime
    sha256: str
    cache_path: Path

    def json(self):
        return json.loads(self.content)


class RateLimiter:
    """Minimum-interval limiter shared by all threads of the process."""

    def __init__(self, rps: float) -> None:
        self.interval = 1.0 / rps
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> float:
        with self._lock:
            now = time.perf_counter()
            delay = max(0.0, self._next - now)
            self._next = max(now, self._next) + self.interval
        if delay:
            time.sleep(delay)
        return delay


class SecClient:
    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.cache_root = self.settings.cache_dir / "sec"
        self.cache_root.mkdir(parents=True, exist_ok=True)
        self.limiter = RateLimiter(self.settings.sec_max_rps)
        self._sleep = sleep
        self.request_count = 0
        self._http = httpx.Client(
            headers={
                "User-Agent": self.settings.sec_user_agent,
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=httpx.Timeout(self.settings.sec_timeout_s),
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    # -- cache --------------------------------------------------------------------------------
    def _paths(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha256(url.encode()).hexdigest()
        sub = self.cache_root / key[:2]
        sub.mkdir(exist_ok=True)
        return sub / f"{key}.bin", sub / f"{key}.json"

    def _read_cache(self, url: str, kind: str) -> SecResponse | None:
        body, meta = self._paths(url)
        if not (body.exists() and meta.exists()):
            return None
        info = json.loads(meta.read_text("utf-8"))
        ttl = CACHE_TTL.get(kind)
        fetched = datetime.fromisoformat(info["fetched_at"])
        if ttl is not None and (datetime.now(timezone.utc) - fetched).total_seconds() > ttl:
            return None
        content = body.read_bytes()
        return SecResponse(url, content, info.get("content_type", ""), True, fetched, info["sha256"], body)

    def _write_cache(self, url: str, content: bytes, content_type: str) -> SecResponse:
        body, meta = self._paths(url)
        digest = hashlib.sha256(content).hexdigest()
        tmp = body.with_suffix(".tmp")
        tmp.write_bytes(content)
        tmp.replace(body)
        now = datetime.now(timezone.utc)
        meta.write_text(
            json.dumps({"url": url, "fetched_at": now.isoformat(), "content_type": content_type, "sha256": digest}),
            "utf-8",
        )
        return SecResponse(url, content, content_type, False, now, digest, body)

    # -- fetch --------------------------------------------------------------------------------
    def get(self, url: str, *, kind: str = "archive", use_cache: bool = True) -> SecResponse:
        host = httpx.URL(url).host
        if host not in ALLOWED_HOSTS:
            raise SecError(f"Refusing to fetch non-SEC host: {host}")
        if use_cache:
            cached = self._read_cache(url, kind)
            if cached is not None:
                return cached

        attempts = self.settings.sec_max_retries + 1
        last_error: str = ""
        for attempt in range(attempts):
            self.limiter.wait()
            self.request_count += 1
            try:
                resp = self._http.get(url)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                retry_after = None
            else:
                if resp.status_code == 200:
                    if not resp.content:
                        last_error = "empty response body"
                        retry_after = None
                    else:
                        return self._write_cache(url, resp.content, resp.headers.get("content-type", ""))
                elif resp.status_code == 404:
                    raise SecNotFound(f"SEC returned 404 for {url}")
                elif resp.status_code in (403,) and attempt == 0:
                    # 403 from SEC usually means an undeclared or blocked User-Agent; retry once.
                    last_error = "403 Forbidden (check SEC_USER_AGENT)"
                    retry_after = None
                elif resp.status_code == 429 or resp.status_code >= 500 or resp.status_code == 403:
                    last_error = f"HTTP {resp.status_code}"
                    retry_after = resp.headers.get("retry-after")
                else:
                    raise SecError(f"SEC returned HTTP {resp.status_code} for {url}")
            if attempt + 1 < attempts:
                delay = min(30.0, 1.0 * (2**attempt))
                if retry_after:
                    try:
                        delay = max(delay, min(60.0, float(retry_after)))
                    except ValueError:
                        pass
                log(logger, logging.WARNING, "sec retry", url=url, attempt=attempt + 1, error=last_error, delay=delay)
                self._sleep(delay)
        raise SecUpstreamError(f"SEC request failed after {attempts} attempts: {last_error} ({url})")


_client: SecClient | None = None
_client_lock = threading.Lock()


def get_client() -> SecClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = SecClient()
        return _client


def set_client(client: SecClient | None) -> None:
    global _client
    with _client_lock:
        _client = client
