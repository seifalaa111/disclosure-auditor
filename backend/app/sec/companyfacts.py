"""SEC XBRL company facts: fetch and persist per-filing facts with inferred precision.

Company facts do not carry the `decimals` attribute. Precision is therefore inferred
per (accession, unit) as the finest power of ten that divides every value that filing
reported in that unit (for example 10^6 for a 10-K reported in millions). The tolerance
is half of that step and is flagged `tolerance_inferred`. Inline XBRL facts parsed from
the document itself (Phase 6) carry real `decimals` and take precedence.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import Company, FinancialFact, Filing
from .client import SecClient
from .discovery import ANNUAL_FORMS, COMPANYFACTS_URL

logger = logging.getLogger(__name__)


def fetch_companyfacts(client: SecClient, cik: str) -> dict:
    return client.get(COMPANYFACTS_URL.format(cik=cik), kind="companyfacts").json()


def value_step(value: Decimal) -> Decimal:
    """Largest power of ten (between 1e-6 and 1e9) that divides the value exactly."""
    if value == 0:
        return Decimal(10) ** 9
    v = abs(value)
    step = Decimal(10) ** 9
    while step > Decimal("1e-6"):
        if v % step == 0:
            return step
        step /= 10
    return step


def infer_steps(rows: list[tuple[str, str, Decimal]]) -> dict[tuple[str, str], Decimal]:
    """(accession, unit) -> finest step across all values the filing reported in that unit."""
    steps: dict[tuple[str, str], Decimal] = {}
    for accn, unit, val in rows:
        s = value_step(val)
        key = (accn, unit)
        if key not in steps or s < steps[key]:
            steps[key] = s
    return steps


def _dims_key(dims: dict[str, str]) -> str:
    return "|".join(f"{k}={v}" for k, v in sorted(dims.items()))


def store_companyfacts(session: Session, company: Company, data: dict, *, forms: set[str] | None = None) -> dict:
    forms = forms or ANNUAL_FORMS
    filings = {
        f.accession_number: f
        for f in session.scalars(select(Filing).where(Filing.company_id == company.id, Filing.form.in_(forms)))
    }
    collected: list[tuple[str, str, str, dict]] = []  # (taxonomy:concept, unit, accn, raw fact)
    for taxonomy, concepts in data.get("facts", {}).items():
        for concept, obj in concepts.items():
            for unit, values in obj.get("units", {}).items():
                for v in values:
                    if v.get("form") in forms and v.get("accn") in filings:
                        collected.append((f"{taxonomy}:{concept}", unit, v["accn"], v))

    numeric: list[tuple[str, str, Decimal]] = []
    for _, unit, accn, v in collected:
        try:
            numeric.append((accn, unit, Decimal(str(v["val"]))))
        except (InvalidOperation, KeyError):
            continue
    steps = infer_steps(numeric)

    existing = set(
        session.execute(
            select(
                FinancialFact.filing_id,
                FinancialFact.concept,
                FinancialFact.unit,
                FinancialFact.period_start,
                FinancialFact.period_end,
            ).where(FinancialFact.company_id == company.id, FinancialFact.source == "companyfacts")
        ).all()
    )
    inserted = skipped = 0
    seen: set[tuple] = set()
    for concept, unit, accn, v in collected:
        try:
            val = Decimal(str(v["val"]))
        except (InvalidOperation, KeyError):
            skipped += 1
            continue
        filing = filings[accn]
        start = date.fromisoformat(v["start"]) if v.get("start") else None
        end = date.fromisoformat(v["end"])
        key = (filing.id, concept, unit, start, end)
        if key in existing or key in seen:
            continue
        seen.add(key)
        step = steps.get((accn, unit), Decimal(1))
        session.add(
            FinancialFact(
                company_id=company.id,
                filing_id=filing.id,
                source="companyfacts",
                concept=concept,
                unit=unit,
                value=str(val),
                value_float=float(val),
                decimals=None,
                tolerance=float(step / 2),
                tolerance_inferred=True,
                period_start=start,
                period_end=end,
                dims_key=_dims_key({}),
                dimensions={},
                fiscal_year=v.get("fy"),
                fiscal_period=v.get("fp"),
                form=v["form"],
                filed=date.fromisoformat(v["filed"]),
            )
        )
        inserted += 1
    company.facts_fetched_at = datetime.now(timezone.utc)
    session.flush()
    result = {"inserted": inserted, "skipped": skipped, "filings_matched": len({c[2] for c in collected})}
    log(logger, logging.INFO, "companyfacts stored", cik=company.cik, **result)
    return result
