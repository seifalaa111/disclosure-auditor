"""Temporal relation between two aligned claims: decides whether a disagreement can be a
contradiction (same period, or one statement spans the other's period) or only a change."""
from __future__ import annotations

from datetime import date

from ..models import Claim
from .periods import FiscalCalendar, Period, from_claim_period, same_period

FUTURE_MODALITIES = ("expectation", "forward_looking")
RELATIONS = ("same", "b_spans_a", "a_spans_b", "expectation_outcome", "conditional", "different", "unknown")


def claim_periods(a: Claim, b: Claim, cal: FiscalCalendar, a_end: date | None, b_end: date | None) -> tuple[Period, Period]:
    return from_claim_period(a.period or {}, cal, a_end), from_claim_period(b.period or {}, cal, b_end)


def _fy_of(p: Period, cal: FiscalCalendar) -> int | None:
    if p.fiscal_year:
        return p.fiscal_year
    return cal.fiscal_year_of(p.end) if p.end else None


def relation(a: Claim, b: Claim, pa: Period, pb: Period, cal: FiscalCalendar) -> str:
    if a.modality == "conditional" or b.modality == "conditional":
        return "conditional"
    if a.modality in FUTURE_MODALITIES and b.modality not in FUTURE_MODALITIES:
        fa = pa.fiscal_year if pa.kind == "future" else _fy_of(pa, cal)
        fb = _fy_of(pb, cal)
        if fa is not None and fb is not None and fa == fb:
            return "expectation_outcome"
        return "different"
    if pb.kind == "spanning" and pa.kind in ("instant", "duration", "spanning") and pa.end and pb.end and pa.end <= pb.end:
        return "b_spans_a"
    if pa.kind == "spanning" and pb.kind in ("instant", "duration") and pb.end and pa.end and pb.end <= pa.end:
        return "a_spans_b"
    if same_period(pa, pb):
        return "same"
    if pa.kind in ("instant", "duration") and pb.kind in ("instant", "duration"):
        return "different"
    if pa.kind == "future" and pb.kind == "future":
        return "different" if pa.fiscal_year != pb.fiscal_year else "same"
    return "unknown"


def allows_contradiction(rel: str) -> bool:
    return rel in ("same", "b_spans_a", "a_spans_b")
