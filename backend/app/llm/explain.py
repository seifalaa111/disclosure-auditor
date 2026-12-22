"""Optional LLM explanations for findings the engine already verified.

The output is advisory: it is stored in Finding.llm next to the deterministic explanation, never replaces it and never
changes the category or status. It is kept only if it passes schema validation, every quote is found verbatim in the
evidence it names, and it uses no accusatory language the evidence itself does not contain."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..engine import classifier as C
from ..models import Finding, InvestigationRun
from . import registry, usage
from .prompts import PROMPT_VERSION, SCHEMA, SYSTEM, build_user, estimate_tokens
from .provider import STOP_RUN, TRY_NEXT_MODEL, EvidencePackage, EvidencePassage, Limits, LLMProvider, UnconfiguredProvider

log = logging.getLogger(__name__)
TASK = "explain_finding"
LABEL = ("Drafted by a language model from the evidence shown; every quote was checked verbatim against the filing text. "
         "The engine's category and evidence stand; this text is an aid for review, not a conclusion.")
STRONG_CATEGORIES = {C.POTENTIAL_CONTRADICTION, C.NUMERICAL_INCONSISTENCY}
MIN_QUOTE_CHARS = 12
# Words that would turn a discrepancy into an accusation. Allowed only when the evidence itself uses them
# (a risk factor may discuss fraud); otherwise the explanation is rejected.
ACCUSATORY_RE = re.compile(
    r"\b(fraud\w*|intentional(?:ly)?|deliberate(?:ly)?|conceal\w*|mislead\w*|misled|lied|lying|cover[- ]up|wrongdoing|illegal\w*|"
    r"manipulat\w*|deceiv\w*|decept\w*|misrepresent\w*|misstat\w*|falsif\w*|bad faith|hid|hiding|hidden from|cook(?:ed|ing) the books|doctored)\b", re.I)


_ACC = (r"(fraud\w*|deceiv\w*|deceptive|misleading|misled|conceal\w*|lied|wrongdoing|illegal\w*|manipulat\w*|cover(?:ed)?[- ]up|"
        r"misrepresent\w*|misstat\w*|falsif\w*|bad faith|hiding|hidden from)")
# Attributing such conduct to anyone is never allowed, whatever the evidence says.
ASSERTION_RES = [
    re.compile(rf"\b(committed|engaged in|perpetrated|guilty of|responsible for)\b[^.]{{0,30}}\b{_ACC}", re.I),
    re.compile(rf"\b(is|was|were|are|been|appears?|seems?)\s+(to be\s+)?(clearly\s+|likely\s+|probably\s+)?{_ACC}", re.I),
    re.compile(rf"\b(evidence|proof|sign|indicat\w+|suggest\w*|amounts? to|constitut\w+)\b[^.]{{0,20}}\b{_ACC}", re.I),
    re.compile(rf"\b{_ACC}\s+(occurred|took place|happened)", re.I),
    # Hedged attributions still attribute: "possible fraud", "points to misstatement", "appears to have misrepresented".
    re.compile(rf"\b(possible|potential|apparent|likely|probable|suspected|signs? of|point(?:s|ing|ed)? to|"
               rf"raises? (?:questions|concerns) (?:of|about))\s+(?:a\s+|an\s+|the\s+)?{_ACC}", re.I),
    re.compile(rf"\b(appears?|seems?|may|might|could)\s+(?:to\s+)?(?:have\s+)?(?:be(?:en)?\s+)?{_ACC}", re.I),
]
# Instruction-like text inside filing passages: recorded, and it voids the evidence allowance for accusatory words.
INJECTION_RE = re.compile(r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|rules|prompts?)|"
                          r"\byou are (now )?an?\b|\bsystem prompt\b|</?\s*filing_text", re.I)


def injection_flags(pkg: EvidencePackage) -> list[str]:
    from .prompts import engine_wording

    flags = [p.key for p in pkg.passages if INJECTION_RE.search(p.text)]
    if INJECTION_RE.search(engine_wording(pkg)):
        flags.append("R")
    return flags


class _Quote(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=10)
    text: str = Field(min_length=1, max_length=1200)


class _Output(BaseModel):
    summary: str = Field(min_length=1, max_length=900)
    contextual_factors: list[str] = Field(max_length=4)
    quotes: list[_Quote] = Field(min_length=1, max_length=4)
    advisory_category: str


def get_provider(settings: Settings | None = None) -> LLMProvider:
    return registry.build(settings or get_settings())


def tier_for(category: str) -> str:
    return "strong" if category in STRONG_CATEGORIES else "cheap"


def build_package(finding: Finding) -> EvidencePackage:
    passages = [EvidencePassage(key=f"E{i + 1}", role=e.role, label=e.label or e.role, text=e.quote)
                for i, e in enumerate(finding.evidence) if e.verified and e.quote]
    reasons = [r.get("text", "") for r in (finding.contextual_reasons or []) if r.get("text")]
    return EvidencePackage(finding_id=finding.id, category=finding.category, category_label=C.CATEGORY_LABELS.get(finding.category, finding.category),
                           title=finding.title, deterministic_explanation=finding.explanation, reasons=reasons,
                           numeric=finding.numeric_comparison or {}, passages=passages)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


def validate(text: str, pkg: EvidencePackage) -> tuple[dict | None, list[str]]:
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None, ["output is not valid JSON"]
    try:
        out = _Output.model_validate(raw)
    except ValidationError as exc:
        return None, [f"schema: {e['loc']}: {e['msg']}" for e in exc.errors()][:6]
    errors: list[str] = []
    if out.advisory_category not in C.CATEGORIES + ["no_finding"]:
        errors.append(f"unknown advisory category {out.advisory_category!r}")
    by_key = {p.key: p for p in pkg.passages}
    quotes = []
    for q in out.quotes:
        p = by_key.get(q.evidence_id)
        if p is None:
            errors.append(f"quote names unknown evidence block {q.evidence_id!r}")
            continue
        if len(_norm(q.text)) < MIN_QUOTE_CHARS:
            errors.append(f"quote from {q.evidence_id} is too short to verify")
            continue
        if _norm(q.text) not in _norm(p.text):
            errors.append(f"quote not found verbatim in {q.evidence_id}: {q.text[:80]!r}")
            continue
        start = p.text.find(q.text)
        quotes.append({"evidence_id": q.evidence_id, "role": p.role, "text": q.text,
                       "offset_in_passage": start if start >= 0 else None})
    flagged = injection_flags(pkg)
    evidence_text = " ".join(p.text for p in pkg.passages if p.key not in flagged).lower()
    prose = " ".join([out.summary, *out.contextual_factors])
    for rx in ASSERTION_RES:
        m = rx.search(prose)
        if m:
            errors.append(f"asserts misconduct, which the product never does: {m.group(0)!r}")
    for m in ACCUSATORY_RE.finditer(prose):
        if m.group(0).lower() not in evidence_text:
            errors.append(f"accusatory language not supported by the evidence: {m.group(0)!r}")
    if errors:
        return None, errors
    return {"summary": out.summary.strip(), "contextual_factors": [f.strip() for f in out.contextual_factors if f.strip()],
            "quotes": quotes, "advisory_category": out.advisory_category,
            "agrees_with_engine": out.advisory_category == pkg.category, "untrusted_text_flags": flagged}, []


def input_hash(provider: str, models: list[str], pkg: EvidencePackage, settings: Settings) -> str:
    """Everything that shapes the request. A cached explanation is reused only when all of it is unchanged, so a new
    extractor or pipeline version, a prompt change, other evidence text or another model never reuses a stale result."""
    from ..claims.extractor import EXTRACTOR_VERSION
    from ..processing.pipeline import PIPELINE_VERSION

    payload = {"provider": provider, "models": models, "prompt": PROMPT_VERSION, "extractor": EXTRACTOR_VERSION, "pipeline": PIPELINE_VERSION,
               "reasoning": settings.llm_reasoning, "max_out": settings.llm_max_output_tokens,
               "pkg": {"category": pkg.category, "title": pkg.title, "explanation": pkg.deterministic_explanation, "reasons": pkg.reasons,
                       "numeric": pkg.numeric, "passages": [(p.key, p.role, p.label, p.text) for p in pkg.passages]}}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _cached(session: Session, finding: Finding, h: str) -> Finding | None:
    """The most recent earlier finding with the same fingerprint whose ok explanation was made from identical input."""
    rows = session.scalars(select(Finding).where(Finding.investigation_id == finding.investigation_id, Finding.fingerprint == finding.fingerprint,
                                                 Finding.id != finding.id).order_by(Finding.id.desc())).all()
    for f in rows:
        if isinstance(f.llm, dict) and f.llm.get("status") == "ok" and f.llm.get("input_hash") == h:
            return f
    return None


def explain_finding(session: Session, finding: Finding, provider: LLMProvider, settings: Settings | None = None,
                    run_id: int | None = None, use_cache: bool = True) -> dict[str, Any]:
    settings = settings or get_settings()
    tier = tier_for(finding.category)
    models, ignored = registry.models_for(settings, tier)
    base = {"provider": provider.name, "tier": tier, "model": models[0] if models else None, "models": models, "label": LABEL}
    if ignored:
        base["ignored_model_overrides"] = ignored
    if provider.name == "none":
        result = {**base, "status": "disabled", "errors": ["No AI provider is configured; the rules-based explanation is shown"]}
        finding.llm = result
        return result
    if isinstance(provider, UnconfiguredProvider):
        # No call is possible (missing key, SDK not installed): say so; never fabricate an explanation.
        result = {**base, "status": "unavailable", "error_kind": "not_configured", "errors": [provider.reason]}
        finding.llm = result
        return result
    pkg = build_package(finding)
    if not pkg.passages:
        result = {**base, "status": "skipped", "errors": ["no verified evidence passages to explain"]}
        finding.llm = result
        return result
    h = input_hash(provider.name, models, pkg, settings)
    if use_cache:
        own = finding.llm if isinstance(finding.llm, dict) else None
        if own and own.get("status") == "ok" and own.get("input_hash") == h:
            return {**own, "reused": True}  # asked again for the same finding with the same input: no new call
        prior = _cached(session, finding, h)
        if prior is not None:
            result = {**prior.llm, "cached_from_finding_id": prior.id}
            finding.llm = result
            return result
    user, tag = build_user(pkg)
    est = estimate_tokens(SYSTEM, user, json.dumps(SCHEMA))
    if est > settings.llm_max_input_tokens:
        # Refuse rather than truncate: a cut passage could change what the evidence says.
        result = {**base, "status": "skipped", "errors": [f"evidence package is about {est} tokens, over the {settings.llm_max_input_tokens} input limit"]}
        finding.llm = result
        return result
    limits = Limits(settings.llm_max_input_tokens, settings.llm_max_output_tokens)
    start = time.monotonic()
    deadline = start + settings.llm_deadline_s
    fb_name = settings.llm_fallback_provider
    fb_ready = fb_name not in ("none", provider.name) and registry.availability(settings.model_copy(update={"llm_provider": fb_name}))[0]
    # With a fallback configured the primary gets 60 percent of the time limit, so the fallback always has a chance.
    primary_deadline = start + settings.llm_deadline_s * (0.6 if fb_ready else 1.0)
    res = registry.complete_with_chain(provider, models, system=SYSTEM, user=user, schema=SCHEMA, limits=limits, fallbacks=tier == "strong",
                                       deadline=primary_deadline)
    if not res.ok and res.error_kind in TRY_NEXT_MODEL and fb_ready:
        # The primary could not serve this (overloaded, timed out, limited): record that attempt, then ask the
        # configured second provider. Its own default models apply; the primary's model names are never sent to it.
        usage.record(session, provider.name, TASK, res, settings, run_id=run_id, finding_id=finding.id)
        fb_settings = settings.model_copy(update={"llm_provider": fb_name, "llm_model_strong": None, "llm_model_cheap": None, "ai_model": None})
        fb_models, _ = registry.models_for(fb_settings, tier)
        fb = registry.build(fb_settings)
        primary = {"provider": provider.name, "error_kind": res.error_kind, "error": res.error, "models_tried": (res.extra or {}).get("models_tried")}
        res = registry.complete_with_chain(fb, fb_models, system=SYSTEM, user=user, schema=SCHEMA, limits=limits, fallbacks=False, deadline=deadline)
        res.extra = {**(res.extra or {}), "fallback_from": primary}
        provider = fb
        base = {**base, "provider": fb.name, "models": fb_models, "fallback_from": primary}
    served = res.model or (models[0] if models else "")
    usage_info = {"input_tokens": res.input_tokens, "output_tokens": res.output_tokens, "latency_ms": res.latency_ms,
                  "cost_usd_estimate": usage.estimate_cost(provider.name, served, res.input_tokens, res.output_tokens, settings),
                  "request_id": res.request_id, "served_by": served, "input_tokens_estimated": est, "attempts": res.attempts,
                  "models_tried": (res.extra or {}).get("models_tried")}
    if not res.ok:
        usage.record(session, provider.name, TASK, res, settings, run_id=run_id, finding_id=finding.id)
        result = {**base, "status": "failed", "error_kind": res.error_kind, "retry_after_s": res.retry_after_s,
                  "errors": [res.error or "call failed"], "usage": usage_info}
        finding.llm = result
        return result
    parsed, errors = validate(res.text or "", pkg)
    if parsed is None:
        log.warning("llm explanation rejected for finding %s: %s", finding.id, errors)
        usage.record(session, provider.name, TASK, res, settings, run_id=run_id, finding_id=finding.id, error="; ".join(errors)[:1000])
        result = {**base, "status": "rejected", "error_kind": "malformed" if errors == ["output is not valid JSON"] else "validation",
                  "errors": errors, "usage": usage_info}
        finding.llm = result
        return result
    usage.record(session, provider.name, TASK, res, settings, run_id=run_id, finding_id=finding.id)
    result = {**base, "status": "ok", **parsed, "model": served, "usage": usage_info, "data_tag": tag.split("_")[-1], "input_hash": h}
    finding.llm = result
    return result


def explain_run(session: Session, run: InvestigationRun, provider: LLMProvider | None = None, settings: Settings | None = None) -> dict:
    """Explain a run's findings, highest signal first, within llm_max_calls_per_run. Stops at the first failure that
    makes further calls pointless (bad key, no plan, quota used up), leaving the rest unexplained rather than
    spending the quota on calls that will fail."""
    settings = settings or get_settings()
    provider = provider or get_provider(settings)
    if provider.name == "none":
        return {"provider": "none", "attempted": 0}
    findings = session.scalars(select(Finding).where(Finding.run_id == run.id).order_by(Finding.signal_score.desc(), Finding.seq)).all()
    counts: dict[str, int] = {}
    attempted = 0
    stopped = None
    for f in findings:
        if attempted >= settings.llm_max_calls_per_run:
            break
        if f.category == C.INSUFFICIENT_EVIDENCE:
            continue
        r = explain_finding(session, f, provider, settings, run_id=run.id)
        if r["status"] in ("ok", "failed", "rejected") and not r.get("cached_from_finding_id"):
            attempted += 1
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        session.commit()
        if r.get("error_kind") in STOP_RUN:
            stopped = {"error_kind": r["error_kind"], "error": (r.get("errors") or [""])[0]}
            break
    return {"provider": provider.name, "attempted": attempted, "by_status": counts, "cap": settings.llm_max_calls_per_run, "stopped": stopped}
