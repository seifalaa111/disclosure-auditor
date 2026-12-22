"""Deterministic numeric comparison: value comparison with tolerance, number pairing for aligned
text claims, and the XBRL fact track (same-period and consecutive-period checks).

Nothing here is semantic: two figures are compared only when unit, currency, measurement
basis, role (level vs change) and dimensions agree; periods decide which check applies.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Filing, FinancialFact
from .periods import FiscalCalendar, Period, from_claim_period, from_fact, same_period

DEFAULT_CHANGE_THRESHOLD = 0.05  # SAB 99 cites 5 percent as a rule-of-thumb starting point; configurable per run
ANNUAL_DAYS = (340, 380)
CATCH_ALL_RE = re.compile(r"(^|:)Other[A-Z]|Other$|OtherAdjustments$|Miscellaneous", re.I)


def compare_values(va: float, ta: float, vb: float, tb: float) -> dict:
    tol = max(ta or 0.0, tb or 0.0)
    diff = vb - va
    rel = (diff / abs(va)) if va else (math.inf if diff else 0.0)
    return {
        "earlier_value": va, "later_value": vb, "difference": diff, "relative_change": None if math.isinf(rel) else round(rel, 6),
        "tolerance": tol, "within_tolerance": abs(diff) <= tol + 1e-9,
        "direction": "increase" if diff > tol else ("decrease" if diff < -tol else "unchanged"),
    }


def number_key(n: dict) -> tuple:
    return (n.get("unit_kind"), n.get("currency") or "", n.get("basis") or "unspecified", n.get("role") or "level")


@dataclass
class NumberPair:
    relation: str  # same_period | within_period | change
    earlier: dict
    later: dict
    earlier_period: Period
    later_period: Period
    comparison: dict

    def as_dict(self) -> dict:
        return {"relation": self.relation, "earlier": _slim(self.earlier), "later": _slim(self.later),
                "earlier_period": self.earlier_period.as_dict(), "later_period": self.later_period.as_dict(), **self.comparison}


def _slim(n: dict) -> dict:
    return {k: n.get(k) for k in ("raw", "value", "unit_kind", "currency", "basis", "role", "start", "end", "fact_id", "tolerance")}


@dataclass
class NumberPairing:
    pairs: list[NumberPair] = field(default_factory=list)
    not_comparable: list[dict] = field(default_factory=list)  # reasons for figures that could not be paired

    def as_dict(self) -> dict:
        return {"pairs": [p.as_dict() for p in self.pairs], "not_comparable": self.not_comparable}


def _comparable_kinds(a: Period, b: Period) -> bool:
    if a.kind != b.kind or a.kind not in ("instant", "duration"):
        return False
    if a.kind == "duration" and a.start and b.start and a.end and b.end:
        la, lb = (a.end - a.start).days, (b.end - b.start).days
        return abs(la - lb) <= 10
    return True


LABEL_STOP = frozenset("""the and was were for of in on at to our its with from by as an is are which that this these those
fiscal year years total approximately about million billion thousand compared respectively also had has have been be
than while during including include includes related other new prior period ended ending end net""".split())
WORD_RE = re.compile(r"[a-z]{3,}")
SCALE_STEPS = (3, 6, 9)


def _labels(nums: list[dict], text: str | None, base: int) -> list[frozenset]:
    """The words just before each figure ("net sales were", "operating income was"), back to the previous figure or
    at most 60 characters: what the figure measures, used to pair figures when a sentence is reordered."""
    if not text:
        return [frozenset() for _ in nums]
    order = sorted(range(len(nums)), key=lambda i: nums[i].get("start") or 0)
    out: list[frozenset] = [frozenset()] * len(nums)
    prev_end = 0
    for i in order:
        start = (nums[i].get("start") or 0) - base
        if not 0 <= start <= len(text):
            return [frozenset() for _ in nums]
        lo = max(prev_end, start - 60)
        out[i] = frozenset(w for w in WORD_RE.findall(text[lo:start].lower()) if w not in LABEL_STOP)
        prev_end = max(prev_end, (nums[i].get("end") or start) - base)
    return out


def _by_label(A: list, ia: list[int], B: list, ib: list[int]) -> list[tuple[int, int]] | None:
    """The one-to-one pairing of equal-sized groups that maximises label overlap, when it beats the positional
    pairing; None when labels do not tell the figures apart better than their order does."""
    from itertools import permutations

    if len(ia) != len(ib) or len(ia) < 2 or len(ia) > 6:
        return None

    def sim(i: int, j: int) -> float:
        la, lb = A[i][2], B[j][2]
        return len(la & lb) / len(la | lb) if la and lb else 0.0

    positional = sum(sim(i, j) for i, j in zip(ia, ib))
    best, best_score = None, positional
    for perm in permutations(ib):
        score = sum(sim(i, j) for i, j in zip(ia, perm))
        if score > best_score + 1e-9:
            best, best_score = list(zip(ia, perm)), score
    return best


def _scale_convention_differs(na: dict, nb: dict) -> bool:
    """"$2,183 million" against "$2,183" written in a table in millions: the scales differ and the values differ by
    exactly a power of a thousand, which is a presentation convention, not a change."""
    if (na.get("scale") or 0) == (nb.get("scale") or 0):
        return False
    va, vb = abs(na.get("value") or 0), abs(nb.get("value") or 0)
    if not va or not vb:
        return False
    ratio = max(va, vb) / min(va, vb)
    return any(abs(ratio / 10 ** k - 1) <= 0.005 for k in SCALE_STEPS)


def _add(out: "NumberPairing", relation: str, na: dict, nb: dict, pa: Period, pb: Period, key: tuple) -> None:
    if _scale_convention_differs(na, nb):
        out.not_comparable.append({"key": list(key), "reason": f"scale convention differs ({na.get('raw')} vs {nb.get('raw')}): "
                                   "one figure states its scale, the other is written in a table's units"})
        return
    out.pairs.append(NumberPair(relation, na, nb, pa, pb,
                                compare_values(na["value"], na.get("tolerance") or 0, nb["value"], nb.get("tolerance") or 0)))


def pair_numbers(a_nums: list[dict], b_nums: list[dict], cal: FiscalCalendar, a_end: date | None, b_end: date | None, *,
                 a_text: str | None = None, b_text: str | None = None, a_base: int = 0, b_base: int = 0) -> NumberPairing:
    """Pair figures of two aligned claims.

    Within one key (unit, currency, basis, role): figures for the same period are paired (restatement check);
    the latest figure of each side is paired when the later side's period is later (change check). Positional
    pairing happens only inside one key and one period bucket with equal counts. With unequal counts for one period,
    figures pair only by equal value ("$94 and $63" restated inside "$94, $63 and $45"); a difference is then never
    attributed to a position. A figure dated inside the other side's fiscal year ("on May 18, 2024 ... $1,000" and
    "repayments in 2024 included $1,000") is paired as within_period only when the values agree: an event amount and a
    period total are not the same measure, so a difference between them is not comparable rather than a change.
    """
    out = NumberPairing()
    ga: dict[tuple, list] = defaultdict(list)
    gb: dict[tuple, list] = defaultdict(list)
    for n, lab in zip(a_nums, _labels(a_nums, a_text, a_base)):
        ga[number_key(n)].append((n, from_claim_period(n.get("period") or {}, cal, a_end), lab))
    for n, lab in zip(b_nums, _labels(b_nums, b_text, b_base)):
        gb[number_key(n)].append((n, from_claim_period(n.get("period") or {}, cal, b_end), lab))
    for key in set(ga) | set(gb):
        A, B = ga.get(key, []), gb.get(key, [])
        if not A or not B:
            side = A or B
            out.not_comparable.append({"key": list(key), "reason": "no figure with the same unit, basis and role on the other side",
                                       "figures": [x[0]["raw"] for x in side]})
            continue
        used_a, used_b = set(), set()
        # Same-period pairs.
        a_buckets = _buckets(A)
        b_buckets = _buckets(B)
        for pa, ia in a_buckets:
            for pb, ib in b_buckets:
                if same_period(pa, pb):
                    if len(ia) != len(ib):
                        matched = _match_by_value(A, ia, B, ib)
                        if matched is None:
                            out.not_comparable.append({"key": list(key), "reason": "different number of figures for the same period", "period": pa.label()})
                        else:
                            for i, j in matched:
                                _add(out, "same_period", A[i][0], B[j][0], pa, pb, key)
                        used_a.update(ia)
                        used_b.update(ib)
                        continue
                    # Several figures for one period: equal values pair first (a reordered sentence restates nothing),
                    # then what each figure measures, and only then their order.
                    order = (_match_by_value(A, ia, B, ib) if len(ia) > 1 else None) or _by_label(A, ia, B, ib) or list(zip(ia, ib))
                    for i, j in order:
                        _add(out, "same_period", A[i][0], B[j][0], pa, pb, key)
                        used_a.add(i)
                        used_b.add(j)
        # Within-period pairs: a dated figure inside the other side's fiscal-year span, same value.
        within = set()
        for pa, ia in a_buckets:
            for pb, ib in b_buckets:
                if any(i in used_a for i in ia) or any(j in used_b for j in ib):
                    continue
                if not (_inside(pa, pb) or _inside(pb, pa)):
                    continue
                inner, outer = (ia, ib) if _inside(pa, pb) else (ib, ia)
                if len(inner) > len(outer):
                    continue
                matched = _match_by_value(A, inner, B, outer) if inner is ia else _match_by_value(B, inner, A, outer)
                if matched is None:
                    continue
                for x, y in matched:
                    i, j = (x, y) if inner is ia else (y, x)
                    _add(out, "within_period", A[i][0], B[j][0], pa, pb, key)
                used_a.update(ia)
                used_b.update(ib)
                within.update({("a", id(ia)), ("b", id(ib))})
        # Change pair: each side's latest period (a comparative restated by the later filing does not count as its latest).
        if a_buckets and b_buckets:
            pa, ia = max(a_buckets, key=lambda x: x[0].end)
            pb, ib = max(b_buckets, key=lambda x: x[0].end)
            if ("a", id(ia)) in within or ("b", id(ib)) in within:
                continue  # the latest figures were already explained as one event inside the other side's year
            if pb.end > pa.end and _comparable_kinds(pa, pb):
                if len(ia) == len(ib):
                    for i, j in _by_label(A, ia, B, ib) or list(zip(ia, ib)):
                        _add(out, "change", A[i][0], B[j][0], pa, pb, key)
                else:
                    out.not_comparable.append({"key": list(key), "reason": "different number of figures; positions cannot be matched"})
            elif pb.end > pa.end:
                out.not_comparable.append({"key": list(key), "reason": f"periods not comparable ({pa.label()} vs {pb.label()})"})
    return out


def _match_by_value(X: list, ix: list[int], Y: list, iy: list[int]) -> list[tuple[int, int]] | None:
    """Pair every figure of the smaller group with a distinct figure of equal value (within rounding) in the other
    group; None when any figure of the smaller group has no equal counterpart."""
    small_is_x = len(ix) <= len(iy)
    small, big, S, Bg = (ix, iy, X, Y) if small_is_x else (iy, ix, Y, X)
    free = list(big)
    out = []
    for i in small:
        ni = S[i][0]
        j = next((j for j in free if compare_values(ni["value"], ni.get("tolerance") or 0, Bg[j][0]["value"],
                                                    Bg[j][0].get("tolerance") or 0)["within_tolerance"]), None)
        if j is None:
            return None
        free.remove(j)
        out.append((i, j) if small_is_x else (j, i))
    return out


def _inside(p: Period, q: Period) -> bool:
    """A dated figure (an instant) that falls inside a duration of fiscal-year length."""
    if p.kind != "instant" or q.kind != "duration" or not (p.end and q.start and q.end):
        return False
    days = (q.end - q.start).days
    return ANNUAL_DAYS[0] <= days <= ANNUAL_DAYS[1] and q.start <= p.end <= q.end


def _buckets(items: list[tuple]) -> list[tuple[Period, list[int]]]:
    buckets: list[tuple[Period, list[int]]] = []
    for i, (_, p, *_) in enumerate(items):
        if p.kind not in ("instant", "duration"):
            continue
        for bp, ix in buckets:
            if same_period(bp, p):
                ix.append(i)
                break
        else:
            buckets.append((p, [i]))
    return buckets


# --- XBRL fact track ---------------------------------------------------------------------------


@dataclass
class FactRow:
    id: int
    filing_id: int
    concept: str
    unit: str
    value: float
    tolerance: float
    tolerance_inferred: bool
    start: date | None
    end: date
    dims_key: str
    source: str
    start_offset: int | None
    end_offset: int | None
    decimals: int | None
    scale: int | None = None  # inline XBRL scale attribute: the displayed number times 10**scale is the value


def load_facts(session: Session, filings: list[Filing], concepts: tuple[str, ...]) -> dict[int, list[FactRow]]:
    """Facts per filing, one source per filing: inline XBRL when the filing has any, else companyfacts."""
    out: dict[int, list[FactRow]] = {}
    for f in filings:
        q = select(FinancialFact).where(FinancialFact.filing_id == f.id)
        if concepts and concepts != ("*",):
            q = q.where(FinancialFact.concept.in_(concepts))
        rows = list(session.scalars(q))
        has_inline = session.scalar(select(FinancialFact.id).where(FinancialFact.filing_id == f.id, FinancialFact.source == "inline").limit(1))
        src = "inline" if has_inline else "companyfacts"
        out[f.id] = [
            FactRow(r.id, f.id, r.concept, r.unit, r.value_float, r.tolerance or 0.0, bool(r.tolerance_inferred), r.period_start, r.period_end,
                    r.dims_key or "", r.source, r.start_offset, r.end_offset, r.decimals, r.scale_attr)
            for r in rows if r.source == src and r.period_end is not None
        ]
    return out


@dataclass
class FactComparison:
    check: str  # same_period | consecutive
    concept: str
    unit: str
    dims_key: str
    earlier: FactRow
    later: FactRow
    comparison: dict
    detectors: list[dict] = field(default_factory=list)

    def period(self) -> Period:
        return from_fact(self.later.start, self.later.end)


def is_annual(r: FactRow) -> bool:
    return r.start is None or ANNUAL_DAYS[0] <= (r.end - r.start).days <= ANNUAL_DAYS[1]


def same_period_checks(filings: list[Filing], facts: dict[int, list[FactRow]], *, dimensions: bool = True) -> tuple[list[FactComparison], dict]:
    """A later filing reports a value for a period an earlier filing already reported: compare."""
    order = {f.id: i for i, f in enumerate(sorted(filings, key=lambda f: (f.filing_date, f.id)))}
    groups: dict[tuple, dict[int, FactRow]] = defaultdict(dict)
    for fid, rows in facts.items():
        for r in rows:
            if not dimensions and r.dims_key:
                continue
            groups[(r.concept, r.unit, r.start, r.end, r.dims_key)][fid] = r
    out: list[FactComparison] = []
    stats = {"groups": len(groups), "multi_filing_groups": 0, "differences": 0, "within_tolerance": 0}
    for (concept, unit, _, _, dims), by_filing in groups.items():
        if len(by_filing) < 2:
            continue
        stats["multi_filing_groups"] += 1
        seq = sorted(by_filing.values(), key=lambda r: order[r.filing_id])
        for a, b in zip(seq, seq[1:]):
            cmp = compare_values(a.value, a.tolerance, b.value, b.tolerance)
            if cmp["within_tolerance"]:
                stats["within_tolerance"] += 1
                continue
            stats["differences"] += 1
            out.append(FactComparison("same_period", concept, unit, dims, a, b, cmp))
    return out, stats


def consecutive_checks(
    earlier: Filing, later: Filing, facts: dict[int, list[FactRow]], *, threshold: float = DEFAULT_CHANGE_THRESHOLD
) -> tuple[list[FactComparison], dict]:
    """Each filing's own current-period value (dimension-free), earlier vs later: change at or above threshold."""

    def own(f: Filing) -> dict[tuple, FactRow]:
        res = {}
        for r in facts.get(f.id, []):
            if r.dims_key or f.report_date is None or abs((r.end - f.report_date).days) > 7 or not is_annual(r):
                continue
            res[(r.concept, r.unit, r.start is None)] = r
        return res

    ea, la = own(earlier), own(later)
    out: list[FactComparison] = []
    stats = {"concepts_compared": 0, "at_or_above_threshold": 0}
    for key in sorted(set(ea) & set(la)):
        a, b = ea[key], la[key]
        stats["concepts_compared"] += 1
        cmp = compare_values(a.value, a.tolerance, b.value, b.tolerance)
        rel = cmp["relative_change"]
        if cmp["within_tolerance"] or rel is None or abs(rel) < threshold:
            continue
        stats["at_or_above_threshold"] += 1
        out.append(FactComparison("consecutive", key[0], key[1], "", a, b, cmp))
    return out, stats


def explanation_detectors(fc: FactComparison, later_filing: Filing, filings_between: list[Filing], split_ratio: float | None) -> list[dict]:
    """Deterministic explanations for a same-period difference (from the Apple calibration, SOLUTION_DESIGN 4a)."""
    found = []
    a, b = fc.earlier.value, fc.later.value
    unit = fc.unit.lower()
    if a and b and ("share" in unit or "/shares" in unit or "pure" == unit):
        ratio = b / a
        for n in range(2, 21):
            for r in (n, 1 / n):
                if abs(ratio - r) <= 0.005 * r:
                    disclosed = split_ratio is not None and abs(split_ratio - n) < 1e-6
                    found.append({"detector": "stock_split", "ratio": r, "split_disclosed": disclosed,
                                  "reason": f"Values differ by a factor of {n if r == n else f'1/{n}'}, consistent with a {n}-for-1 stock split"
                                  + ("" if disclosed else " (no split ratio found in the data; verify)"),
                                  "not_comparable": disclosed})
    if a and abs(a + b) <= max(fc.earlier.tolerance, fc.later.tolerance) + 1e-9 and a != 0:
        found.append({"detector": "sign_convention", "reason": "Sign presentation changed between filings; the economic value may be unchanged"})
    if later_filing.form.endswith("/A"):
        found.append({"detector": "amendment", "reason": "The later value comes from an amended filing"})
    for f in filings_between:
        if f.form.startswith("8-K") and f.items and "4.02" in f.items:
            found.append({"detector": "non_reliance", "reason": f"8-K Item 4.02 (non-reliance) filed on {f.filing_date.isoformat()}",
                          "filing_id": f.id, "accession": f.accession_number})
    if CATCH_ALL_RE.search(fc.concept.split(":")[-1]):
        found.append({"detector": "catch_all", "reason": "Catch-all line item; reclassification between line items is common"})
    if fc.earlier.tolerance_inferred or fc.later.tolerance_inferred:
        found.append({"detector": "inferred_precision", "reason": "Rounding tolerance inferred at filing level (no decimals attribute)"})
    return found
