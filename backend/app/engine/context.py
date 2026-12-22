"""The ten required context checks (MEP 10, R-ENG-03).

Every check runs (or records why it could not) for every candidate, and returns
{check, label, performed, found, evidence, note}. Evidence items are sentences of the later
filing (claims, with exact offsets) or XBRL facts (with spans), so each one is verifiable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from ..claims.lexicon import mask_month_may
from ..models import Claim, Filing
from ..sec.discovery import RELEVANT_8K_ITEMS
from .numeric import FactRow
from .periods import Period

CHECKS = [
    ("business_change", "Business changes (acquisitions, divestitures)"),
    ("debt_repayment", "Debt repayments or new borrowing"),
    ("risk_exposure_change", "Change in risk exposure or wording strength"),
    ("revised_estimates", "Revised estimates"),
    ("accounting_changes", "Accounting changes (new standards)"),
    ("restatements", "Restatements and revisions"),
    ("period_differences", "Reporting-period differences"),
    ("changed_definitions", "Changed definitions or reclassification"),
    ("new_circumstances", "New circumstances between filings"),
    ("segment_changes", "Changes in subsidiaries or segments"),
]
LABELS = dict(CHECKS)

BUSINESS_RE = re.compile(r"\b(acqui(?:red|sition|sitions)(?! of (?:property|plant|equipment|marketable))|divest(?:ed|iture|itures)|dispos(?:ed of|al of)|merger|spin-?off|sold (?:its|the|our) \w+ business|exited)\b", re.I)
REPAY_TEXT_RE = re.compile(r"\b(repaid|repayments?|repay|matured|maturities of|redeemed|redemption|retired|extinguish\w*)\b", re.I)
ISSUE_TEXT_RE = re.compile(r"\b(issued|issuance|borrowed|borrowings under|drew down|new (?:notes|debt)|assumed)\b", re.I)
ESTIMATE_RE = re.compile(r"\b(changes? in (?:accounting )?estimates?|revised (?:its |the )?estimates?|re-?estimat\w*|updated (?:its |the )?estimates?|change in the estimated)\b", re.I)
ACCOUNTING_RE = re.compile(r"\b(ASU (?:No\. )?\d{4}-\d{2}|adopt(?:ed|ion of) (?:the )?(?:new )?(?:accounting )?(?:standard|guidance|pronouncement)|change in accounting principle|new accounting (?:standard|pronouncement)s?)\b", re.I)
RESTATE_RE = re.compile(r"\b(restat(?:ed|ement|ements)|revision of (?:previously|prior[- ]period)|immaterial (?:error|correction)|non-reliance|previously issued financial statements)\b", re.I)
DEFINITION_RE = re.compile(r"\b(definition of|defined as|redefin\w*|now (?:defines?|includes?|excludes?)|recast|reclassif(?:ied|ication|ications)|conform to the current (?:period|year)\S{0,2} presentation)\b", re.I)
SUBSEQUENT_RE = re.compile(r"\b(subsequent events?|subsequent to (?:the end of )?(?:the )?(?:fiscal )?(?:year|quarter|period))\b", re.I)
SEGMENT_RE = re.compile(r"\b(reportable segments?|segment (?:reporting|structure|information) (?:changed|was revised|were revised)|reorganiz\w*|realign\w*|recast\w* .{0,20}segment|subsidiar(?:y|ies)|deconsolidat\w*)\b", re.I)
INTENSITY_RE = re.compile(r"\b(significant(?:ly)?|material(?:ly)?|substantial(?:ly)?|severe(?:ly)?|adverse(?:ly)?|serious(?:ly)?|critical)\b", re.I)
HEDGE_RE = re.compile(r"\b(may|might|could|can|possible|potential(?:ly)?|from time to time)\b", re.I)

REPAYMENT_CONCEPTS = (
    "us-gaap:RepaymentsOfLongTermDebt", "us-gaap:RepaymentsOfDebt", "us-gaap:RepaymentsOfSeniorDebt",
    "us-gaap:RepaymentsOfCommercialPaper", "us-gaap:RepaymentsOfShortTermDebt", "us-gaap:RepaymentsOfLinesOfCredit",
)
ISSUANCE_CONCEPTS = (
    "us-gaap:ProceedsFromIssuanceOfLongTermDebt", "us-gaap:ProceedsFromIssuanceOfDebt", "us-gaap:ProceedsFromIssuanceOfSeniorLongTermDebt",
    "us-gaap:ProceedsFromIssuanceOfCommercialPaper", "us-gaap:ProceedsFromLinesOfCredit",
)
NET_CP_CONCEPTS = ("us-gaap:ProceedsFromRepaymentsOfCommercialPaper", "us-gaap:ProceedsFromRepaymentsOfShortTermDebt")
DEBT_WORDS = re.compile(r"\b(debt|notes|borrowings?|commercial paper|credit facilit|loans?|indebtedness)\b", re.I)


@dataclass
class ContextInput:
    earlier: Filing
    later: Filing
    later_claims: list[Claim]
    subject_terms: list[str]
    earlier_text: str | None = None
    later_text: str | None = None
    concept: str | None = None
    direction: str | None = None
    delta: float | None = None
    period_a: Period | None = None
    period_b: Period | None = None
    later_facts: list[FactRow] = field(default_factory=list)
    filings_between: list[Filing] = field(default_factory=list)


def _ev_claim(c: Claim, subject_related: bool) -> dict:
    return {"kind": "sentence", "claim_id": c.id, "filing_id": c.filing_id, "section": c.section_code,
            "start": c.start_offset, "end": c.end_offset, "quote": c.text, "subject_related": subject_related}


def _subject_related(text: str, terms: list[str]) -> bool:
    t = text.lower()
    return any(re.search(rf"\b{re.escape(term)}", t) for term in terms) if terms else False


def _search(ci: ContextInput, rx: re.Pattern, *, require_subject: bool, limit: int = 3) -> tuple[list[dict], bool]:
    related, other = [], []
    for c in ci.later_claims:
        if not rx.search(c.text):
            continue
        rel = _subject_related(c.text, ci.subject_terms)
        (related if rel else other).append(_ev_claim(c, rel))
    ev = (related + ([] if require_subject else other))[:limit]
    return ev, bool(related) or (not require_subject and bool(other))


def _result(name: str, performed: bool, found: bool, evidence: list[dict], note: str) -> dict:
    return {"check": name, "label": LABELS[name], "performed": performed, "found": found, "evidence": evidence, "note": note}


def check_business_change(ci: ContextInput) -> dict:
    ev, found = _search(ci, BUSINESS_RE, require_subject=True)
    return _result("business_change", True, found, ev,
                   "Acquisition or divestiture language near the subject" if found else "No acquisition or divestiture language near the subject")


def _own_period_fact(ci: ContextInput, concepts: tuple[str, ...]) -> list[FactRow]:
    end = ci.later.report_date
    return [r for r in ci.later_facts if r.concept in concepts and not r.dims_key and r.start is not None and end and abs((r.end - end).days) <= 7]


def check_debt_repayment(ci: ContextInput) -> dict:
    debt_like = bool(ci.concept and DEBT_WORDS.search(ci.concept.split(":")[-1].replace("Debt", " debt ").replace("Paper", " paper "))) or \
        any(DEBT_WORDS.search(t) for t in ci.subject_terms)
    if not debt_like:
        return _result("debt_repayment", False, False, [], "Not a debt subject")
    repay = _own_period_fact(ci, REPAYMENT_CONCEPTS)
    issue = _own_period_fact(ci, ISSUANCE_CONCEPTS)
    net_cp = _own_period_fact(ci, NET_CP_CONCEPTS)
    evidence = []
    for r in repay + issue + net_cp:
        evidence.append({"kind": "xbrl_fact", "fact_id": r.id, "filing_id": r.filing_id, "concept": r.concept, "value": r.value,
                         "start": r.start_offset, "end": r.end_offset, "period": {"start": r.start.isoformat(), "end": r.end.isoformat()}})
    repaid = sum(abs(r.value) for r in repay)
    issued = sum(abs(r.value) for r in issue)
    note_parts = []
    found = False
    if ci.direction == "decrease":
        if repaid > 0:
            found = True
            note_parts.append(f"Possible repayment: repayments of {_fmt(repaid)} and issuance of {_fmt(issued)} reported for the later period")
            if ci.delta is not None and repaid > issued:
                net = repaid - issued
                gap = abs(abs(ci.delta) - net) / max(abs(ci.delta), 1)
                note_parts.append(f"net repayment {_fmt(net)} vs decrease {_fmt(abs(ci.delta))} ({'reconciles within 25%' if gap <= 0.25 else 'does not fully reconcile'})")
        text_ev, text_found = _search(ci, REPAY_TEXT_RE, require_subject=True, limit=2)
    elif ci.direction == "increase":
        if issued > 0:
            found = True
            note_parts.append(f"Possible new borrowing: issuance of {_fmt(issued)} and repayments of {_fmt(repaid)} reported for the later period")
        text_ev, text_found = _search(ci, ISSUE_TEXT_RE, require_subject=True, limit=2)
    else:
        text_ev, text_found = _search(ci, REPAY_TEXT_RE, require_subject=True, limit=2)
    for r in net_cp:
        if (ci.direction == "increase" and r.value > 0) or (ci.direction == "decrease" and r.value < 0):
            found = True
            note_parts.append(f"Net commercial paper {'issuance' if r.value > 0 else 'repayment'} of {_fmt(abs(r.value))}")
    evidence += text_ev
    found = found or text_found
    if not note_parts:
        if text_found:
            note_parts.append("Possible repayment: repayment language found near the subject" if ci.direction == "decrease" else
                              "Possible new borrowing: borrowing language found near the subject" if ci.direction == "increase" else
                              "Repayment or borrowing language found near the subject")
        else:
            note_parts.append("No repayment or borrowing found in the retrieved data")
    return _result("debt_repayment", True, found, evidence, "; ".join(note_parts))


def check_risk_exposure_change(ci: ContextInput) -> dict:
    if not ci.earlier_text or not ci.later_text:
        return _result("risk_exposure_change", False, False, [], "Not a text pair")
    ia, ib = len(INTENSITY_RE.findall(ci.earlier_text)), len(INTENSITY_RE.findall(ci.later_text))
    ha, hb = len(HEDGE_RE.findall(mask_month_may(ci.earlier_text))), len(HEDGE_RE.findall(mask_month_may(ci.later_text)))
    found = ia != ib or (ha > 0) != (hb > 0)
    note = f"Intensity words {ia} -> {ib}; hedging words {ha} -> {hb}"
    return _result("risk_exposure_change", True, found, [], note)


def check_revised_estimates(ci: ContextInput) -> dict:
    ev, found = _search(ci, ESTIMATE_RE, require_subject=True)
    return _result("revised_estimates", True, found, ev, "Revised-estimate language near the subject" if found else "No revised-estimate language near the subject")


def check_accounting_changes(ci: ContextInput) -> dict:
    ev, found = _search(ci, ACCOUNTING_RE, require_subject=True)
    elsewhere = sum(1 for c in ci.later_claims if ACCOUNTING_RE.search(c.text)) - len(ev)
    note = "New accounting standard language near the subject" if found else "No new-standard language near the subject"
    if elsewhere > 0:
        note += f" ({elsewhere} mention(s) elsewhere in the filing, not linked to this subject)"
    return _result("accounting_changes", True, found, ev, note)


def check_restatements(ci: ContextInput) -> dict:
    ev, found = _search(ci, RESTATE_RE, require_subject=False)
    for f in ci.filings_between:
        if f.form.startswith("8-K") and f.items and "4.02" in f.items:
            ev.append({"kind": "filing", "filing_id": f.id, "accession": f.accession_number, "form": f.form, "items": f.items,
                       "filed": f.filing_date.isoformat()})
            found = True
    return _result("restatements", True, found, ev, "Restatement, revision or non-reliance evidence" if found else "No restatement language or 8-K Item 4.02 found")


def check_period_differences(ci: ContextInput) -> dict:
    a, b = ci.period_a, ci.period_b
    if a is None or b is None:
        return _result("period_differences", False, False, [], "Periods not available")
    notes = []
    if a.kind != b.kind:
        notes.append(f"Different period types ({a.kind} vs {b.kind})")
    if a.kind == b.kind == "duration" and a.start and b.start and a.end and b.end:
        la, lb = (a.end - a.start).days + 1, (b.end - b.start).days + 1
        if abs(la - lb) > 5:
            notes.append(f"Period lengths differ ({la} vs {lb} days, for example a 53-week year)")
    ea, eb = ci.earlier.report_date, ci.later.report_date
    if ea and eb and abs((ea.replace(year=2000) - eb.replace(year=2000)).days) > 7:
        notes.append(f"Fiscal year end moved ({ea.isoformat()} vs {eb.isoformat()})")
    if a.approx or b.approx:
        notes.append("A fiscal-year range was estimated (+-7 days)")
    return _result("period_differences", True, bool([n for n in notes if not n.startswith("A fiscal-year range")]), [],
                   "; ".join(notes) or f"Comparable periods ({a.label()} vs {b.label()})")


def check_changed_definitions(ci: ContextInput) -> dict:
    ev, found = _search(ci, DEFINITION_RE, require_subject=True)
    return _result("changed_definitions", True, found, ev,
                   "Definition or reclassification language near the subject" if found else "No definition or reclassification language near the subject")


def check_new_circumstances(ci: ContextInput) -> dict:
    ev = []
    for f in ci.filings_between:
        if f.form.startswith("8-K") and f.items and any(it.strip() in RELEVANT_8K_ITEMS for it in f.items.split(",")):
            ev.append({"kind": "filing", "filing_id": f.id, "accession": f.accession_number, "form": f.form, "items": f.items,
                       "filed": f.filing_date.isoformat()})
    sub_ev, sub_found = _search(ci, SUBSEQUENT_RE, require_subject=True, limit=2)
    ev += sub_ev
    found = bool(ev)
    return _result("new_circumstances", True, found, ev[:5],
                   f"{sum(1 for e in ev if e['kind'] == 'filing')} relevant 8-K filings between the two reports" + ("; subsequent-event language near the subject" if sub_found else ""))


def check_segment_changes(ci: ContextInput) -> dict:
    ev, found = _search(ci, SEGMENT_RE, require_subject=True)
    return _result("segment_changes", True, found, ev, "Segment or subsidiary change language near the subject" if found else "No segment or subsidiary change near the subject")


CHECK_FUNCS = [
    check_business_change, check_debt_repayment, check_risk_exposure_change, check_revised_estimates, check_accounting_changes,
    check_restatements, check_period_differences, check_changed_definitions, check_new_circumstances, check_segment_changes,
]


def run_checks(ci: ContextInput) -> list[dict]:
    out = [fn(ci) for fn in CHECK_FUNCS]
    assert [c["check"] for c in out] == [name for name, _ in CHECKS]
    return out


GENERIC_TERMS = {"with", "from", "that", "this", "other", "total", "company", "future", "payments", "amount", "amounts", "during",
                 "including", "related", "certain", "these", "those", "which", "outstanding", "statement", "within"}


def subject_terms_for(subject: str, topic_keywords: tuple[str, ...] = ()) -> list[str]:
    """Words that make a sentence 'about the subject': subject words plus whole-word topic keywords (no prefixes)."""
    terms = {w for w in re.findall(r"[a-z][a-z\-]{3,}", subject.lower()) if w not in GENERIC_TERMS}
    for k in topic_keywords:
        if k.endswith("*"):
            continue
        k = k.strip().lower()
        if len(k) >= 4 and k not in GENERIC_TERMS:
            terms.add(k)
    return sorted(terms)


def _fmt(v: float) -> str:
    a = abs(v)
    if a >= 1e9:
        return f"${v / 1e9:,.1f} billion"
    if a >= 1e6:
        return f"${v / 1e6:,.0f} million"
    return f"{v:,.0f}"


def between(filings: list[Filing], a: date, b: date) -> list[Filing]:
    return [f for f in filings if a < f.filing_date <= b]
