"""One comparable period form for claims, text numbers and XBRL facts.

Shapes in:
- claim/number periods from claims.temporal: point, fiscal_year, current, future, spanning,
  multiple, duration (XBRL-linked), each a dict;
- XBRL facts: (start, end) dates, start None for instants.

Shape out: Period(kind, start, end, approx). kind is one of instant, duration, future,
spanning, unknown. Fiscal years resolve to date ranges with the company's own 10-K period
ends (FiscalCalendar); when a year end is not known it is estimated by shifting a known
one and marked approx (52/53-week years move the end date by up to 7 days).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

APPROX_DAYS = 7  # 52/53-week fiscal years


@dataclass(frozen=True)
class Period:
    kind: str  # instant | duration | future | spanning | unknown
    start: date | None = None
    end: date | None = None
    approx: bool = False
    fiscal_year: int | None = None

    def label(self) -> str:
        if self.kind == "instant" and self.end:
            return f"as of {self.end.isoformat()}"
        if self.kind == "duration" and self.end:
            return f"{self.start.isoformat() if self.start else '?'} to {self.end.isoformat()}" + (" (approx.)" if self.approx else "")
        if self.kind == "future":
            return f"forward-looking (FY{self.fiscal_year} on)" if self.fiscal_year else "forward-looking"
        if self.kind == "spanning":
            return f"through {self.end.isoformat()}" if self.end else "spanning"
        return "unknown period"

    def as_dict(self) -> dict:
        return {
            "kind": self.kind, "start": self.start.isoformat() if self.start else None, "end": self.end.isoformat() if self.end else None,
            "approx": self.approx, "fiscal_year": self.fiscal_year, "label": self.label(),
        }


class FiscalCalendar:
    """Fiscal year -> period end date, from the company's annual filings (report_date per fiscal_year)."""

    def __init__(self, year_ends: dict[int, date]):
        self.year_ends = dict(sorted(year_ends.items()))

    def end_of(self, fy: int) -> tuple[date | None, bool]:
        if fy in self.year_ends:
            return self.year_ends[fy], False
        if not self.year_ends:
            return None, True
        ref_fy = min(self.year_ends, key=lambda y: abs(y - fy))
        ref = self.year_ends[ref_fy]
        try:
            return ref.replace(year=ref.year + (fy - ref_fy)), True
        except ValueError:  # 29 February
            return (ref - timedelta(days=1)).replace(year=ref.year + (fy - ref_fy)), True

    def year_range(self, fy: int) -> tuple[date | None, date | None, bool]:
        end, approx_end = self.end_of(fy)
        prev, approx_prev = self.end_of(fy - 1)
        if end is None:
            return None, None, True
        start = prev + timedelta(days=1) if prev else None
        return start, end, approx_end or approx_prev

    def fiscal_year_of(self, d: date) -> int | None:
        """Fiscal year whose period end is within APPROX_DAYS of d (instants and duration ends)."""
        for fy, end in self.year_ends.items():
            if abs((end - d).days) <= APPROX_DAYS:
                return fy
        return None


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def from_claim_period(p: dict, cal: FiscalCalendar, filing_period_end: date | None) -> Period:
    kind = (p or {}).get("kind")
    if kind == "point":
        return Period("instant", end=_d(p.get("end")))
    if kind == "duration":
        return Period("duration", start=_d(p.get("start")), end=_d(p.get("end")))
    if kind == "current":
        end = _d(p.get("end")) or filing_period_end
        return Period("instant", end=end) if end else Period("unknown")
    if kind == "fiscal_year":
        fy = p.get("fiscal_year")
        explicit_end = _d(p.get("end"))
        if explicit_end is not None:
            fy2 = cal.fiscal_year_of(explicit_end) or fy
            start, _, approx = cal.year_range(fy2) if fy2 else (None, None, True)
            return Period("duration", start=start, end=explicit_end, approx=approx, fiscal_year=fy2)
        if fy is None:
            return Period("unknown")
        start, end, approx = cal.year_range(int(fy))
        if end is None:
            return Period("unknown", fiscal_year=int(fy))
        return Period("duration", start=start, end=end, approx=approx, fiscal_year=int(fy))
    if kind == "year_end":
        fy = p.get("fiscal_year")
        _, end, approx = cal.year_range(int(fy)) if fy else (None, None, True)
        return Period("instant", end=end, approx=approx, fiscal_year=int(fy)) if end else Period("unknown", fiscal_year=fy)
    if kind == "future":
        return Period("future", fiscal_year=p.get("fiscal_year"))
    if kind == "spanning":
        return Period("spanning", end=_d(p.get("end")) or filing_period_end)
    return Period("unknown")


def from_fact(start: date | None, end: date | None) -> Period:
    if end is None:
        return Period("unknown")
    return Period("duration", start=start, end=end) if start else Period("instant", end=end)


def _close(a: date | None, b: date | None, tol: int) -> bool:
    return a is not None and b is not None and abs((a - b).days) <= tol


def same_period(a: Period, b: Period) -> bool:
    """True when two periods denote the same instant or the same span (approximate ends allowed +-7 days)."""
    if a.kind != b.kind or a.kind not in ("instant", "duration"):
        return False
    tol = APPROX_DAYS if (a.approx or b.approx) else 0
    if a.kind == "instant":
        return _close(a.end, b.end, tol)
    if not _close(a.end, b.end, tol):
        return False
    if a.start is None or b.start is None:
        return a.approx or b.approx  # a fiscal year whose start is unknown still names the same year end
    return _close(a.start, b.start, max(tol, 0))


def precedes(a: Period, b: Period) -> bool:
    return a.end is not None and b.end is not None and a.end < b.end - timedelta(days=APPROX_DAYS)
