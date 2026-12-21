"""Who is calling, for authentication, review attribution and rate limiting.

Identity, strongest first:
1. A per-analyst bearer token (API_TOKENS="name:token,..."): the name is the review actor and the limit key. The
   client cannot choose another actor.
2. A signed session cookie (HttpOnly, SameSite=Strict, HMAC with SESSION_SECRET or a per-process random secret):
   tells browser sessions apart when every request arrives from the same address (the Vite dev proxy, a shared host).
3. The client address, used until a cookie is set.

The client address is the TCP peer. X-Forwarded-For is read only when the peer is listed in TRUSTED_PROXIES, and then
the right-most address that is not itself a trusted proxy is used, so a client cannot spoof its address by sending the
header. Minting new cookies does not escape the limits: every identity behind one address also draws from that
address's ceiling bucket."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import Request

from ..config import Settings

COOKIE = "da_session"


def parse_api_tokens(raw: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (raw or "").split(","):
        name, sep, token = part.strip().partition(":")
        if sep and name.strip() and len(token.strip()) >= 8:
            out[name.strip()[:80]] = token.strip()
    return out


@dataclass
class Identity:
    key: str  # rate-limit key
    kind: str  # user | session | address
    address: str
    actor: str | None = None  # set only for authenticated per-analyst tokens
    new_cookie: str | None = None


UNVERIFIED_FORWARDED = "forwarded-unverified"


def client_address(request: Request, trusted: set[str]) -> str:
    """The client's address for rate limiting. Only this function decides whether X-Forwarded-For is believed.

    ASGI servers can rewrite the peer address from X-Forwarded-For before the app sees it (uvicorn does so by
    default for requests from 127.0.0.1). `python -m app` starts uvicorn with that turned off. If it was left on, the
    peer seen here is copied from the header; with no trusted proxies configured, such requests share one bucket
    instead of getting a fresh one for every invented address."""
    peer = request.client.host if request.client else "unknown"
    chain = [a.strip() for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
    if not trusted and peer in chain:
        return UNVERIFIED_FORWARDED
    if peer not in trusted:
        return peer
    for addr in reversed(chain):
        if addr not in trusted:
            return addr
    return peer


def _sign(secret: str, sid: str) -> str:
    return hmac.new(secret.encode(), sid.encode(), hashlib.sha256).hexdigest()[:32]


def new_session_cookie(secret: str) -> str:
    sid = secrets.token_urlsafe(16)
    return f"{sid}.{_sign(secret, sid)}"


def verify_cookie(secret: str, value: str | None) -> str | None:
    if not value or "." not in value or len(value) > 120:
        return None
    sid, _, sig = value.rpartition(".")
    return sid if sid and hmac.compare_digest(sig, _sign(secret, sid)) else None


def authenticate(request: Request, settings: Settings, tokens: dict[str, str]) -> tuple[bool, str | None]:
    """(allowed, analyst name). With no token configured every caller is allowed and anonymous."""
    if not tokens and not settings.api_token:
        return True, None
    got = request.headers.get("authorization", "")
    presented = got[7:].encode() if got.startswith("Bearer ") else b""
    if not presented:
        return False, None
    for name, token in tokens.items():
        if hmac.compare_digest(presented, token.encode()):
            return True, name
    if settings.api_token and hmac.compare_digest(presented, settings.api_token.encode()):
        return True, None
    return False, None


def resolve(request: Request, settings: Settings, secret: str, actor: str | None) -> Identity:
    trusted = {a.strip() for a in settings.trusted_proxies.split(",") if a.strip()}
    addr = client_address(request, trusted)
    if actor:
        return Identity(key=f"user:{actor}", kind="user", address=addr, actor=actor)
    sid = verify_cookie(secret, request.cookies.get(COOKIE))
    if sid:
        return Identity(key=f"session:{sid}", kind="session", address=addr)
    return Identity(key=f"address:{addr}", kind="address", address=addr, new_cookie=new_session_cookie(secret))


class TokenBuckets:
    """Token buckets keyed by identity. take() returns 0 when allowed, else the seconds until a token is available."""

    def __init__(self, max_keys: int = 20000):
        self._state: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()
        self.max_keys = max_keys

    def take(self, key: str, rate: float, burst: int) -> float:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._state.get(key, (float(burst), now))
            tokens = min(float(burst), tokens + (now - last) * rate)
            if tokens >= 1:
                self._state[key] = (tokens - 1, now)
                wait = 0.0
            else:
                self._state[key] = (tokens, now)
                wait = (1 - tokens) / rate
            if len(self._state) > self.max_keys:  # drop idle keys (a full bucket carries no information)
                cutoff = now - 600
                self._state = {k: v for k, v in self._state.items() if v[1] >= cutoff}
            return wait
