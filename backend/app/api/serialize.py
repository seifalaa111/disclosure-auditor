"""Response shaping. Internal paths (cache_path) and bulk text (canonical_text) never leave through generic dumps."""
from __future__ import annotations

from typing import Any

from ..engine.naming import group_key
from ..engine.classifier import CATEGORY_LABELS
from ..models import Company, Filing, Finding, FindingEvidence, Investigation, InvestigationRun, ReviewEvent
from ..review.service import STATUS_LABELS

HIDDEN = {"cache_path", "canonical_text", "vector", "dedupe_key"}


def columns(obj, exclude: set[str] = frozenset()) -> dict[str, Any]:
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns if c.key not in HIDDEN and c.key not in exclude}


def company(c: Company) -> dict:
    return {**columns(c), "ticker": c.ticker}


def filing(f: Filing, company_obj: Company | None = None) -> dict:
    d = columns(f)
    if company_obj is not None:
        d["company"] = {"cik": company_obj.cik, "name": company_obj.name, "ticker": company_obj.ticker}
    return d


def run(r: InvestigationRun) -> dict:
    return columns(r)


def investigation(i: Investigation, latest: InvestigationRun | None = None, company_obj: Company | None = None,
                  current: InvestigationRun | None = None) -> dict:
    """latest_run is the newest succeeded run (its findings are the ones shown); current_run is the newest run of any
    status, so a queued, running or failed run is visible while latest_run still points at the last good one."""
    d = columns(i)
    d["archived"] = i.archived_at is not None
    d["latest_run"] = run(latest) if latest else None
    d["current_run"] = run(current) if current else None
    if company_obj is not None:
        d["company"] = {"cik": company_obj.cik, "name": company_obj.name, "ticker": company_obj.ticker}
    return d


def evidence(e: FindingEvidence) -> dict:
    return columns(e)


def review_event(e: ReviewEvent) -> dict:
    d = columns(e)
    d["is_system"] = e.actor == "system"
    return d


def _headline(nc: dict) -> dict:
    """Numeric headline for list views. Text-claim comparisons carry no XBRL unit, so the unit kind
    and the figures as written in the filing are passed along: a percentage must never render as dollars."""
    h = {k: nc.get(k) for k in ("concept", "unit", "earlier_value", "later_value", "relative_change", "difference", "within_tolerance")}
    e, l = nc.get("earlier") or {}, nc.get("later") or {}
    h["unit_kind"] = e.get("unit_kind") or l.get("unit_kind")
    h["currency"] = e.get("currency") or l.get("currency")
    h["earlier_raw"], h["later_raw"] = e.get("raw"), l.get("raw")
    return h


def _sides(f: Finding) -> str:
    e = f.earlier_claim_id is not None or f.earlier_fact_id is not None
    later = f.later_claim_id is not None or f.later_fact_id is not None
    return "both" if e and later else "earlier_only" if e else "later_only" if later else "none"


def finding_summary(f: Finding) -> dict:
    """List row: everything the ledger shows, without evidence bodies."""
    nc = f.numeric_comparison or {}
    return {
        "id": f.id, "display_id": f"F-{f.seq:04d}", "seq": f.seq, "run_id": f.run_id, "investigation_id": f.investigation_id,
        "company_id": f.company_id, "topic": f.topic, "category": f.category, "category_label": CATEGORY_LABELS.get(f.category, f.category),
        "subject": f.subject, "title": f.title, "earlier_period": f.earlier_period, "later_period": f.later_period,
        "earlier_filing_id": f.earlier_filing_id, "later_filing_id": f.later_filing_id,
        "signal": f.signal, "signal_score": f.signal_score, "signal_is_heuristic": True, "coverage_ratio": f.coverage_ratio,
        "status": f.status, "status_label": STATUS_LABELS.get(f.status, f.status), "fingerprint": f.fingerprint,
        "main_reason": next((r.get("text") for r in (f.contextual_reasons or []) if r.get("text")), None),
        "numeric_headline": _headline(nc) if nc else None,
        # Which filings hold the statement: both (a comparison), earlier_only (not repeated), later_only (new).
        "sides": _sides(f),
        # One subject across year pairs ("Commercial Paper" FY22-23 and "commercial paper" FY23-24 are one line).
        "subject_key": group_key(f.subject),
        "llm_status": (f.llm or {}).get("status"),
        "created_at": f.created_at,
    }


def finding_detail(f: Finding, company_obj: Company | None, claims: dict[str, Any]) -> dict:
    """The 15 MEP fields plus provenance. Confidence is reported as a heuristic signal with its components."""
    return {
        **finding_summary(f),
        "company": {"cik": company_obj.cik, "name": company_obj.name, "ticker": company_obj.ticker} if company_obj else None,
        "earlier_claim": claims.get("earlier"), "later_claim": claims.get("later"),
        "earlier_fact_id": f.earlier_fact_id, "later_fact_id": f.later_fact_id,
        "evidence": [evidence(e) for e in f.evidence],
        "explanation": f.explanation, "explanation_source": f.explanation_source,
        "contextual_reasons": f.contextual_reasons, "checks": f.checks,
        "numeric_comparison": f.numeric_comparison, "alignment": f.alignment,
        "confidence": {"signal": f.signal, "score": f.signal_score, "components": f.signal_components,
                       "note": "Heuristic ranking signal, not a calibrated probability"},
        "evidence_coverage": f.evidence_coverage,
        "llm": f.llm,
    }
