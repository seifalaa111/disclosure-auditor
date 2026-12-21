"""One error shape for every API failure: {"error": {"code", "message", "details"}}."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import OperationalError
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..engine.semantic import NliUnavailable
from ..reports.report import ReportError
from ..retrieval.embeddings import EmbeddingUnavailable
from ..review.service import ReviewError
from ..sec.client import SecError, SecNotFound, SecUpstreamError

log = logging.getLogger(__name__)
HTTP_CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed", 409: "conflict",
              422: "validation", 429: "rate_limited", 502: "upstream", 503: "unavailable"}
REVIEW_STATUS = {"validation": 400, "not_found": 404, "conflict": 409}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def respond(status: int, code: str, message: str, details: dict | None = None, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=jsonable_encoder(body(code, message, details)), headers=headers)


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError):
        return respond(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return respond(exc.status_code, HTTP_CODES.get(exc.status_code, "error"), str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errors = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg", "")} for e in exc.errors()][:20]
        return respond(400, "validation", "Request did not validate", {"errors": errors})

    @app.exception_handler(ReviewError)
    async def _review(_: Request, exc: ReviewError):
        return respond(REVIEW_STATUS.get(exc.code, 400), exc.code, exc.message, exc.details)

    @app.exception_handler(ReportError)
    async def _report(_: Request, exc: ReportError):
        return respond(409, "conflict", str(exc))

    @app.exception_handler(SecNotFound)
    async def _sec404(_: Request, exc: SecNotFound):
        return respond(404, "not_found", str(exc))

    @app.exception_handler(SecUpstreamError)
    async def _sec5xx(_: Request, exc: SecUpstreamError):
        return respond(502, "upstream", f"SEC EDGAR did not answer successfully: {exc}")

    @app.exception_handler(SecError)
    async def _sec(_: Request, exc: SecError):
        return respond(502, "upstream", str(exc))

    @app.exception_handler(EmbeddingUnavailable)
    async def _emb(_: Request, exc: EmbeddingUnavailable):
        return respond(503, "unavailable", str(exc))

    @app.exception_handler(NliUnavailable)
    async def _nli(_: Request, exc: NliUnavailable):
        return respond(503, "unavailable", str(exc))

    @app.exception_handler(OperationalError)
    async def _db_busy(request: Request, exc: OperationalError):
        if "locked" in str(exc.orig).lower() or "busy" in str(exc.orig).lower():
            log.warning("database busy on %s %s", request.method, request.url.path)
            return respond(503, "busy", "The database is busy finishing a run; nothing was saved. Try again in a moment",
                           {"retry_after_s": 2}, headers={"Retry-After": "2"})
        log.exception("database error on %s %s", request.method, request.url.path)
        return respond(500, "internal", "Internal error; see the server log")

    @app.exception_handler(Exception)
    async def _any(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return respond(500, "internal", "Internal error; see the server log")
