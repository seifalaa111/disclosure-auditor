"""FastAPI application factory. Run: uvicorn app.main:app --host 127.0.0.1 --port 8020"""
from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .api import errors, identity
from .api.routers import investigations, ops, sources
from .config import Settings, get_settings
from .logging_setup import configure_logging, register_secrets

log = logging.getLogger(__name__)
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(settings: Settings | None = None, *, start_worker: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    run_worker = settings.run_worker if start_worker is None else start_worker

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if run_worker:
            from .jobs.worker import Worker

            app.state.worker = Worker()
            app.state.worker.start()
            log.info("job worker started")
        try:
            yield
        finally:
            w = getattr(app.state, "worker", None)
            if w is not None:
                w.stop()

    try:
        configure_logging()
    except Exception:  # noqa: BLE001 - logging setup must never stop the app
        pass
    register_secrets(settings.secret_values())
    app = FastAPI(title="Financial Disclosure Contradiction Auditor", version="1.0", docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.settings = settings
    app.state.worker = None
    app.state.rate_limiter = identity.TokenBuckets()
    # Signs the session cookie. A random per-process secret means cookies from before a restart are simply re-issued.
    app.state.session_secret = settings.session_secret or secrets.token_hex(32)
    register_secrets([app.state.session_secret])
    errors.install(app)

    def limited(wait: float, what: str):
        return errors.respond(429, "rate_limited", f"Too many {what} in a short time; try again in {max(1, round(wait))} s",
                              {"retry_after_s": round(wait, 1)}, headers={"Retry-After": str(max(1, round(wait)))})

    @app.middleware("http")
    async def guard(request: Request, call_next):
        cfg: Settings = request.app.state.settings
        path = request.url.path
        new_cookie = None
        if path.startswith("/api") and request.method != "OPTIONS":
            tokens = identity.parse_api_tokens(cfg.api_tokens)
            allowed, actor = identity.authenticate(request, cfg, tokens)
            if not allowed and path != "/api/health":
                return errors.respond(401, "unauthorized", "Missing or wrong bearer token")
            ident = identity.resolve(request, cfg, request.app.state.session_secret, actor)
            request.state.identity = ident
            new_cookie = ident.new_cookie
            if request.method in MUTATING:
                buckets = request.app.state.rate_limiter
                wait = buckets.take(ident.key, cfg.rate_identity_per_s, cfg.rate_identity_burst)
                if wait:
                    return limited(wait, "changes")
                # Ceiling per client address: new cookies cannot be minted to get around the per-identity limit.
                wait = buckets.take(f"ceiling:{ident.address}", cfg.rate_global_per_s, cfg.rate_global_burst)
                if wait:
                    return limited(wait, "requests from this address")
                if path.endswith("/explain"):  # each call spends provider quota
                    wait = buckets.take(f"ai:{ident.key}", 0.2, 6)
                    if wait:
                        return limited(wait, "AI explanation requests")
        response = await call_next(request)
        if new_cookie:
            response.set_cookie(identity.COOKIE, new_cookie, httponly=True, samesite="strict", path="/api",
                                secure=request.url.scheme == "https", max_age=60 * 60 * 24 * 30)
        return response

    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key"], allow_credentials=False)
    for r in (ops.router, sources.router, investigations.router):
        app.include_router(r, prefix="/api")
    return app


app = create_app()
