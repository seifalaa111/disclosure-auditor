"""Temporal reference extraction: which period does a statement or a figure refer to?

The period a claim refers to is independent of the filing it appears in: a FY2024 10-K
reports FY2023 comparatives and forward-looking FY2025 expectations. Types:
point (as-of date), fiscal_year, future, spanning, current (resolved to the filing's
period end), unknown.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], start=1)}
MONTH_ALT = "january|february|march|april|may|june|july|august|september|october|november|december"

AS_OF_RE = re.compile(rf"\b(?:as of|as at|at|on)\s+({MONTH_ALT})\s+(\d{{1,2}}),?\s+((?:19|20)\d\d)\b", re.I)
DATE_RE = re.compile(rf"\b({MONTH_ALT})\s+(\d{{1,2}}),?\s+((?:19|20)\d\d)\b", re.I)
YEAR_ENDED_RE = re.compile(rf"\b(?:fiscal )?years? ended\s+({MONTH_ALT})\s+(\d{{1,2}}),?\s+((?:19|20)\d\d)\b", re.I)
SCHEDULED_RE = re.compile(r"\b(scheduled|will|is expected|are expected|is set to|are set to|planned|anticipated to)\b", re.I)
END_OF_YEAR_RE = re.compile(r"\b(?:at|as of|as at)\s+(?:the\s+)?end\s+of\s+(?:fiscal\s+(?:year\s+)?)?((?:19|20)\d\d)\b", re.I)
COMPARATOR_RE = re.compile(r"\b(?:as\s+)?compared\s+(?:to|with)\b|\bversus\b|\bvs\.?(?=\s)", re.I)
MONTH_YEAR_RE = re.compile(rf"\b(?:in|during|since|as of)\s+({MONTH_ALT})\s+((?:19|20)\d\d)\b", re.I)
FISCAL_YEAR_RE = re.compile(r"\b(?:fiscal(?: year)?|FY)\s?((?:19|20)\d\d)\b", re.I)
DURING_YEAR_RE = re.compile(r"\b(?:during|in|for|throughout)\s+(?:calendar\s+)?((?:19|20)\d\d)\b", re.I)
RELATIVE_RE = re.compile(r"\b(this year|the current year|current fiscal year|during the year|the year|last year|the prior year|prior fiscal year|previous year)\b", re.I)
FUTURE_RE = re.compile(r"\b(next (12|twelve) months|over the next|in the coming|beyond|future periods?|thereafter|going forward)\b", re.I)
SPANNING_RE = re.compile(r"\b(never|to date|historically|since (its|our|the Company's) inception|at no time|has not ever|have not ever|has not experienced any|have not experienced any)\b", re.I)


@dataclass
class TemporalRef:
    kind: str  # point | fiscal_year | year_end | future | spanning | current | unknown
    start: str | None = None  # ISO date
    end: str | None = None  # ISO date
    fiscal_year: int | None = None
    text: str | None = None
    resolved_from: str | None = None  # explicit | relative | filing_default

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


def _d(month: str, day: str, year: str) -> date | None:
    try:
        return date(int(year), MONTHS[month.lower()], int(day))
    except (ValueError, KeyError):
        return None


def period_mentions(text: str, *, filing_fy: int | None, period_end: date | None) -> list[tuple[int, int, TemporalRef]]:
    """All period expressions with their character spans."""
    out: list[tuple[int, int, TemporalRef]] = []
    for m in YEAR_ENDED_RE.finditer(text):
        d = _d(*m.groups())
        if d:
            fy = filing_fy if (period_end and d == period_end) else d.year
            out.append((m.start(), m.end(), TemporalRef("fiscal_year", end=d.isoformat(), fiscal_year=fy, text=m.group(0), resolved_from="explicit")))
    taken = [(s, e) for s, e, _ in out]
    for m in DATE_RE.finditer(text):
        if any(s <= m.start() < e for s, e in taken):
            continue
        d = _d(*m.groups())
        if d:
            out.append((m.start(), m.end(), TemporalRef("point", end=d.isoformat(), text=m.group(0), resolved_from="explicit")))
    for m in MONTH_YEAR_RE.finditer(text):
        if any(s <= m.start() < e for s, e, _ in out):
            continue
        import calendar

        mo, yr = MONTHS[m.group(1).lower()], int(m.group(2))
        d = date(yr, mo, calendar.monthrange(yr, mo)[1])
        # A month after the period end is a subsequent event (past at filing) unless the sentence says it is still
        # to happen ("is scheduled in August 2024"), in which case it is a future reference.
        if period_end and d > period_end and SCHEDULED_RE.search(text):
            out.append((m.start(), m.end(), TemporalRef("future", end=d.isoformat(), text=m.group(0), resolved_from="explicit")))
            continue
        out.append((m.start(), m.end(), TemporalRef("point", end=d.isoformat(), text=m.group(0), resolved_from="explicit")))
    for m in END_OF_YEAR_RE.finditer(text):
        if any(s <= m.start() < e for s, e, _ in out):
            continue
        fy = int(m.group(1))
        if filing_fy and fy > filing_fy:
            ref = TemporalRef("future", fiscal_year=fy, text=m.group(0), resolved_from="explicit")
        elif filing_fy == fy and period_end:
            ref = TemporalRef("point", end=period_end.isoformat(), text=m.group(0), resolved_from="explicit")
        else:  # the end of an earlier fiscal year: the calendar knows its date
            ref = TemporalRef("year_end", fiscal_year=fy, text=m.group(0), resolved_from="explicit")
        out.append((m.start(), m.end(), ref))
    for rx in (FISCAL_YEAR_RE, DURING_YEAR_RE):
        for m in rx.finditer(text):
            if any(s <= m.start() < e for s, e, _ in out):
                continue
            fy = int(m.group(1))
            kind = "future" if filing_fy and fy > filing_fy else "fiscal_year"
            out.append((m.start(), m.end(), TemporalRef(kind, fiscal_year=fy, text=m.group(0), resolved_from="explicit")))
    for m in RELATIVE_RE.finditer(text):
        phrase = m.group(0).lower()
        fy = filing_fy
        if fy is not None and any(w in phrase for w in ("last", "prior", "previous")):
            fy -= 1
        out.append((m.start(), m.end(), TemporalRef("fiscal_year", fiscal_year=fy, text=m.group(0), resolved_from="relative")))
    for m in FUTURE_RE.finditer(text):
        out.append((m.start(), m.end(), TemporalRef("future", fiscal_year=(filing_fy + 1) if filing_fy else None, text=m.group(0), resolved_from="relative")))
    for m in SPANNING_RE.finditer(text):
        out.append((m.start(), m.end(), TemporalRef("spanning", end=period_end.isoformat() if period_end else None, text=m.group(0), resolved_from="explicit")))
    out.sort(key=lambda x: x[0])
    return out


def claim_period(text: str, *, modality: str, filing_fy: int | None, period_end: date | None) -> TemporalRef:
    """Claim-level reference: spanning beats explicit; forward modality without a date is future; else current."""
    mentions = period_mentions(text, filing_fy=filing_fy, period_end=period_end)
    kinds = [t.kind for _, _, t in mentions]
    if "spanning" in kinds:
        return next(t for _, _, t in mentions if t.kind == "spanning")
    explicit = [t for _, _, t in mentions if t.kind in ("point", "fiscal_year")]
    future = [t for _, _, t in mentions if t.kind == "future"]
    if modality in ("expectation", "forward_looking") and future:
        return future[0]
    if explicit:
        # The first explicit date in a statement is normally the one it is "as of".
        return explicit[0]
    if future:
        return future[0]
    if modality in ("expectation", "forward_looking"):
        return TemporalRef("future", fiscal_year=(filing_fy + 1) if filing_fy else None, resolved_from="filing_default")
    return TemporalRef(
        "current", end=period_end.isoformat() if period_end else None, fiscal_year=filing_fy, resolved_from="filing_default"
    )


def number_period(text: str, number_start: int, mentions: list[tuple[int, int, TemporalRef]], default: TemporalRef) -> TemporalRef:
    """Period of one figure: nearest preceding period phrase within the sentence, else the claim's period. In a
    comparative clause ("$2,458 in 2026, as compared to $2,183 in 2025") a figure after the comparator takes the period
    phrase that follows it, not the one before the comparator."""
    before = [(s, e, t) for s, e, t in mentions if e <= number_start and t.kind != "spanning"]
    after = [(s, e, t) for s, e, t in mentions if s >= number_start and t.kind in ("point", "fiscal_year", "year_end")]
    if before:
        e0, t0 = before[-1][1], before[-1][2]
        if after and COMPARATOR_RE.search(text[e0:number_start]) and after[0][0] - number_start < 80 \
                and not COMPARATOR_RE.search(text[number_start:after[0][0]]):
            return after[0][2]
        return t0
    if after and after[0][0] - number_start < 60:
        return after[0][2]
    return default


YEAR_LIST_RE = re.compile(r"\b(?:for|in|during|of|as of)\s+(?:the\s+)?(?:fiscal\s+)?(?:years?\s+)?((?:19|20)\d\d(?:\s*,\s*(?:and\s+)?(?:19|20)\d\d|\s+and\s+(?:19|20)\d\d)+)\b", re.I)
DATE_LIST_RE = re.compile(rf"(({MONTH_ALT})\s+\d{{1,2}},?\s+(?:19|20)\d\d(?:\s*,\s*(?:and\s+)?|\s+and\s+)){{1,}}({MONTH_ALT})\s+\d{{1,2}},?\s+(?:19|20)\d\d", re.I)
BOTH_RE = re.compile(r"^\s*(?:for|in)\s+(?:both|each of)\s+(?:fiscal\s+)?(19|20)\d\d", re.I)


def respectively_periods(text: str, *, filing_fy: int | None, period_end: date | None) -> list[TemporalRef]:
    """Ordered period list for "X and Y ..., respectively" constructions (dates or years)."""
    if not re.search(r"\brespectively\b", text, re.I):
        return []
    m = DATE_LIST_RE.search(text)
    if m:
        refs = []
        for dm in DATE_RE.finditer(m.group(0)):
            d = _d(*dm.groups())
            if d:
                refs.append(TemporalRef("point", end=d.isoformat(), text=dm.group(0), resolved_from="respectively"))
        if len(refs) >= 2:
            return refs
    m = YEAR_LIST_RE.search(text)
    if m:
        years = [int(y) for y in re.findall(r"(?:19|20)\d\d", m.group(1))]
        return [TemporalRef("fiscal_year", fiscal_year=y, text=str(y), resolved_from="respectively") for y in years]
    return []


def is_multi_period(text: str, number_end: int) -> bool:
    """"$2.0 billion for both 2024 and 2023": one figure stated for several periods."""
    return bool(BOTH_RE.match(text[number_end:number_end + 40]))
