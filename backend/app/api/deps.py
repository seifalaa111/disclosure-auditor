from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterator

from fastapi import Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import session_factory
from .errors import ApiError


def get_db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


@dataclass
class Page:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def page_params(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)) -> Page:
    return Page(page, page_size)


def paginate(session: Session, stmt, page: Page, serialize) -> dict:
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = session.scalars(stmt.offset(page.offset).limit(page.page_size)).all()
    return {"items": [serialize(r) for r in rows], "page": page.page, "page_size": page.page_size, "total": total,
            "pages": max(1, math.ceil(total / page.page_size)) if total else 1}


def get_or_404(session: Session, model, ident, what: str):
    obj = session.get(model, ident)
    if obj is None:
        raise ApiError(404, "not_found", f"{what} {ident} does not exist")
    return obj


DB = Depends(get_db)
