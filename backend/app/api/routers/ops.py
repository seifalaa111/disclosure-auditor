"""Health, dashboard, settings, token usage."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from ... import settings_store
from ...models import Company, Filing, Finding, IngestionJob, Investigation, InvestigationRun, ModelUsage
from .. import serialize as S
from ..deps import DB, Page, get_app_settings, page_params, paginate
from ..errors import ApiError
from .investigations import latest_run_ids

router = APIRouter()


@router.get("/health")
def health(request: Request, session: Session = DB):
    settings = get_app_settings(request)
    try:
        session.execute(text("SELECT 1 FROM findings LIMIT 1"))
        db_ok, db_error = True, None
    except Exception as exc:  # noqa: BLE001
        db_ok, db_error = False, f"{type(exc).__name__}: schema missing or database unreachable (run alembic upgrade head)"
    worker = getattr(request.app.state, "worker", None)
    eff = settings_store.effective_settings(session, settings) if db_ok else settings
    return {"status": "ok" if db_ok else "degraded", "database": {"ok": db_ok, "error": db_error},
            "worker_running": bool(worker and worker._thread and worker._thread.is_alive()),
            "llm_provider": eff.llm_provider, "ai": _ai_brief(eff), "sec_user_agent_is_default": settings.sec_user_agent == settings_store.base_default_ua()}


def _count_by(session: Session, col, *where) -> dict[str, int]:
    return {k: v for k, v in session.execute(select(col, func.count()).where(*where).group_by(col))}


def _ai_brief(eff) -> dict:
    from ...llm import registry

    d = registry.describe(eff)
    return {k: d.get(k) for k in ("provider", "available", "reason", "models", "last_call", "degraded", "auto_explain")}


@router.get("/ai/status")
def ai_status(request: Request, session: Session = DB):
    """What the UI needs to say whether AI explanations are available and why not."""
    from ...llm import registry

    return registry.describe(settings_store.effective_settings(session, get_app_settings(request)))


@router.get("/dashboard")
def dashboard(session: Session = DB):
    latest = latest_run_ids()
    live_inv = select(Investigation.id).where(Investigation.archived_at.is_(None))
    in_scope = (Finding.run_id.in_(latest), Finding.investigation_id.in_(live_inv))
    recent_runs = session.scalars(select(InvestigationRun).order_by(InvestigationRun.id.desc()).limit(8)).all()
    inv_titles = {i.id: i.title for i in session.scalars(select(Investigation).where(Investigation.id.in_([r.investigation_id for r in recent_runs])))}
    usage = session.execute(select(func.count(), func.coalesce(func.sum(ModelUsage.input_tokens), 0), func.coalesce(func.sum(ModelUsage.output_tokens), 0),
                                   func.coalesce(func.sum(ModelUsage.cost_usd_estimate), 0.0))).one()
    return {
        "companies": session.scalar(select(func.count()).select_from(Company)),
        "filings_by_status": _count_by(session, Filing.status),
        "jobs_by_status": _count_by(session, IngestionJob.status),
        "investigations": session.scalar(select(func.count()).select_from(Investigation).where(Investigation.archived_at.is_(None))),
        "findings_by_category": _count_by(session, Finding.category, *in_scope),
        "findings_by_status": _count_by(session, Finding.status, *in_scope),
        "awaiting_review": session.scalar(select(func.count()).select_from(Finding).where(*in_scope, Finding.status.in_(("unreviewed", "needs_investigation")),
                                                                                         Finding.category != "not_comparable")),
        "recent_runs": [{**S.run(r), "investigation_title": inv_titles.get(r.investigation_id)} for r in recent_runs],
        "failed_jobs": [S.columns(j) for j in session.scalars(select(IngestionJob).where(IngestionJob.status == "failed").order_by(IngestionJob.id.desc()).limit(5))],
        "usage": {"calls": usage[0], "input_tokens": usage[1], "output_tokens": usage[2], "cost_usd_estimate": round(float(usage[3]), 4)},
    }


@router.get("/settings")
def get_settings_view(request: Request, session: Session = DB):
    return settings_store.describe(session, get_app_settings(request))


@router.put("/settings")
def put_settings(changes: dict[str, Any], request: Request, session: Session = DB):
    secretish = [k for k in changes if any(s in k.lower() for s in ("key", "token", "secret", "password"))]
    if secretish:
        raise ApiError(400, "validation", "Secrets cannot be set through the API; use the environment (.env)", {"keys": secretish})
    ok, errors = settings_store.validate(changes, settings_store.effective_settings(session, get_app_settings(request)))
    if errors:
        raise ApiError(400, "validation", "Some settings were rejected; nothing was saved", errors)
    settings_store.save(session, ok)
    return settings_store.describe(session, get_app_settings(request))


@router.get("/usage")
def usage(run: int | None = None, page: Page = Depends(page_params), session: Session = DB):
    stmt = select(ModelUsage)
    if run is not None:
        stmt = stmt.where(ModelUsage.run_id == run)
    return paginate(session, stmt.order_by(ModelUsage.id.desc()), page, S.columns)


@router.get("/usage/summary")
def usage_summary(session: Session = DB):
    rows = session.execute(select(ModelUsage.model, ModelUsage.task, func.count(), func.sum(ModelUsage.input_tokens), func.sum(ModelUsage.output_tokens),
                                  func.sum(ModelUsage.cost_usd_estimate), func.sum(case((ModelUsage.success.is_(True), 1), else_=0)))
                           .group_by(ModelUsage.model, ModelUsage.task)).all()
    items = [{"model": m, "task": t, "calls": n, "input_tokens": i or 0, "output_tokens": o or 0, "cost_usd_estimate": round(float(c or 0), 6),
              "succeeded": int(s or 0)} for m, t, n, i, o, c, s in rows]
    return {"items": items, "note": "Cost is an estimate from published per-token prices, not a bill"}
