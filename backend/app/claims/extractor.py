"""Structured claim extraction from processed filing sections.

Every claim is a verbatim sentence with exact offsets into the document's canonical
text, plus structured fields derived deterministically. Drafts that fail validation
are rejected and counted, never stored.
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import Claim, EvidencePassage, FilingDocument, FilingSection, Filing, FinancialFact
from ..processing.html import parse_document
from ..processing.numbers import find_amounts
from ..processing.pipeline import PIPELINE_VERSION, containing_section, load_content
from .lexicon import (
    BOILERPLATE_RES,
    CLAIM_TYPES,
    COMPILED_BASIS,
    COMPILED_INSTRUMENTS,
    COMPILED_SEGMENTS,
    COMPILED_SUBJECTS,
    COMPILED_TYPES,
    CONDITION_RE,
    CONDITIONAL_RE,
    mask_month_may,
    ESTIMATE_RE,
    EXPECTATION_RE,
    FORWARD_RE,
    GEOGRAPHY_RE,
    OBLIGATION_VERB_RE,
    OPINION_RE,
    PREDICATE_VERB_RE,
    SECTION_PRIOR,
    SPANNING_RE,
)
from .sentences import split_sentences
from .temporal import claim_period, is_multi_period, number_period, period_mentions, respectively_periods

logger = logging.getLogger(__name__)

EXTRACTOR_VERSION = "c10"  # c10: c9 with word boundaries, so "Other income, net decreased" keeps its net basis. Earlier, c9: ", net" marks a net basis only as a label suffix, not before "net sales" ("In 2022, net sales were"). Earlier, c8: a sentence of 30-39 characters must end like a sentence (c7 let headings such as "Credit Facilities and Commercial Paper" in). Earlier, c7: claim-type patterns for share repurchases, dividends paid, goodwill impairment, letters of credit, "cash and cash equivalents", cash flow, off-balance sheet arrangements; sentences of 30-39 characters kept with a figure or a strong topic signal. Earlier, c6: "\u00a5X, or $Y" marks $Y as a translation, never compared for a change. Earlier, c5: "by $X" is a change only after a verb of change ("exceeded ... by $450 million" is a level). Earlier, c4: the month May is not the modal "may"; figures after "compared to" take the following period; "at the end of <year>"; "per share" basis; "X or Y" shares the role of X. Earlier, c3: c3: "a $X decrease" is a change figure; "for fiscal years 2025, 2024, and 2023" respectively lists. Earlier, c2: incident-occurrence risk pattern; "in <Month> <year>" dates resolve to that month (future if scheduled after the period end)
TARGET_ITEMS = {"1", "1A", "1C", "3", "7", "7A", "8", "I-1", "I-2", "I-3", "II-1", "II-1A"}
# expectation: management states what it expects ("expects", "anticipates");
# forward_looking: a plan, target or projection ("will", "plans to", "projected").
MODALITIES = ["conditional", "expectation", "forward_looking", "estimate", "opinion", "fact"]
FUTURE_MODALITIES = ("expectation", "forward_looking")
AUDIT_BOILERPLATE = re.compile(r"present fairly, in all material respects|we conducted our audits?|in our opinion, the (consolidated )?financial statements|critical audit matter", re.I)
LEADING_NP_STRIP = re.compile(
    r"^(?:(?:the company['\u2019]s|the company|we|our|its|the|a|an|in addition,?|additionally,?|however,?|further,?|furthermore,?|"
    r"moreover,?|therefore,?|accordingly,?|for example,?|for instance,?|as a result,?|in particular,?|from time to time,?|"
    r"if|when|while|although|because|unless|"
    r"there (?:can|could) be no assurance(?: that)?)\s+"
    r"|\(\d{1,2}\)\s*"
    r"|as of \w+ \d{1,2}, \d{4}(?:,? and \w+ \d{1,2}, \d{4})?,\s*|as of [^,]+,\s*|during [^,]+,\s*)",
    re.I,
)
GENERIC_SUBJECTS = {"", "company", "we", "it", "they", "this", "these", "such", "each", "certain", "company's", "company\u2019s",
                    "also", "company also", "the company also", "we also", "these and other impacts", "this risk"}
OBJECT_STOP = re.compile(r"[,;:]|\b(which|that|including|and the|due to|because|as a result)\b", re.I)


def normalize_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def text_hash(text: str) -> str:
    return hashlib.sha256(normalize_for_hash(text).encode()).hexdigest()


def classify_modality(text: str) -> str:
    text = mask_month_may(text)
    if CONDITIONAL_RE.search(text):
        return "conditional"
    if EXPECTATION_RE.search(text):
        return "expectation"
    if FORWARD_RE.search(text):
        return "forward_looking"
    if ESTIMATE_RE.search(text):
        return "estimate"
    if OPINION_RE.search(text):
        return "opinion"
    return "fact"


def type_scores(text: str, section_code: str) -> dict[str, float]:
    scores: dict[str, float] = {}
    for t, pats in COMPILED_TYPES.items():
        s = sum(w for rx, w in pats if rx.search(text))
        s += SECTION_PRIOR.get(section_code, {}).get(t, 0.0) if s > 0 or t == "risk_disclosure" else 0.0
        if s > 0:
            scores[t] = s
    return scores


def find_subject(text: str) -> tuple[str, bool]:
    """(subject, from_lexicon)."""
    for rx, label in COMPILED_SUBJECTS:
        if rx.search(text):
            return label, True
    m = PREDICATE_VERB_RE.search(text)
    head = text[: m.start()] if m and m.start() > 3 else text
    head = head.strip(" ,;:")
    if "," in head:
        # "While these arrangements lower costs, they ..." -> the clause after the last comma holds the subject.
        head = head.rsplit(",", 1)[1].strip()
    for _ in range(4):
        head = LEADING_NP_STRIP.sub("", head)
    words = head.split()
    if m and " ".join(words).lower().strip(" ,.") in GENERIC_SUBJECTS:
        # "The Company is exposed to credit risk ..." -> the topic is what follows the verb.
        tail = text[m.end():].lstrip()
        tail = re.sub(r"^\s*(?:also |been |be |not |also |subject to |exposed to |to |in |on |a |an |the )+", "", tail, flags=re.I)
        tail = re.sub(r"^(?:[$\u20ac\u00a3]?\s*[\d.,]+%?\s*(?:thousand|million|billion|trillion)?\s+)(?:of\s+)?(?:the\s+)?", "", tail, flags=re.I)
        tail = OBJECT_STOP.split(tail, maxsplit=1)[0]
        words = tail.split()
    if not words:
        words = text.split()[:8]
    return " ".join(words[:8]).strip(" ,;:.").lower() or text[:60].lower(), False


def find_predicate(text: str) -> str | None:
    m = PREDICATE_VERB_RE.search(text)
    if not m:
        return None
    tail = text[m.start():]
    words = tail.split()
    out = []
    for w in words[:10]:
        if re.search(r"\d", w) and out:
            break
        out.append(w)
    return " ".join(out).strip(" ,;:.") or None


def find_scope(text: str) -> dict:
    instruments = sorted({label for rx, label in COMPILED_INSTRUMENTS if rx.search(text)})
    segments: set[str] = set()
    for rx in COMPILED_SEGMENTS[:2]:
        for m in rx.finditer(text):
            segments.add(m.group(1) if m.groups() else m.group(0))
    geographies = sorted({m.group(0) for m in GEOGRAPHY_RE.finditer(text)})
    basis = [b for b, rx in COMPILED_BASIS if rx.search(text)]
    return {"instruments": instruments, "segments": sorted(segments), "geographies": geographies, "basis": basis}


CHANGE_BEFORE_RE = re.compile(
    r"\b(increased|decreased|grew|declined|rose|fell|dropped|up|down|higher|lower|increase of|decrease of|growth of|"
    r"decline of|change of|improved|reduced)\s+(?:by\s+)?(?:approximately\s+|about\s+)?[$\u20ac\u00a3]?\s*$",
    re.I,
)
# "by $X" is a change only after a verb of change ("would increase our earnings before income taxes by $5 million",
# "partially offset by $200 million"); "exceeded our floating rate debt by approximately $450 million" is a level.
BY_CHANGE_RE = re.compile(
    r"\b(?:increas\w*|decreas\w*|grew|grow\w*|declin\w*|rose|rise[sn]?|fell|fall\w*|dropped|improv\w*|reduc\w*|lower\w*|"
    r"rais\w*|chang\w*|offset|driven)\s+(?:[\w'()/,-]+\s+){0,6}?by\s+(?:approximately\s+|about\s+)?[$\u20ac\u00a3]?\s*$",
    re.I,
)


CHANGE_AFTER_RE = re.compile(r"^\s*(?:net\s+)?(?:increase|decrease|decline|reduction|rise|growth|drop|improvement|change)s?\b", re.I)


OR_RESTATED_RE = re.compile(r"([$\u20ac\u00a3\u00a5]?\d[\d,]*(?:\.\d+)?\s*(?:%|percent\b|billion\b|million\b|thousand\b)?)\s*,?\s*or\s+"
                            r"(?:approximately\s+|about\s+)?[$\u20ac\u00a3\u00a5]?\s*$", re.I)
# "\u00a55.0 billion, or $33.4 million": the second figure translates the first into another currency at that year's rate.
TRANSLATION_GAP_RE = re.compile(r"^\s*,?\s*or\s+(?:approximately\s+|about\s+)?$", re.I)


def number_role(text: str, start: int, end: int | None = None) -> str:
    """level (an amount at/for a period) or change (a delta between periods): "increased $X" and "a $X decrease".
    A figure introduced by "or" restates the figure before it ("increased $1.2 billion, or 5%"; "$2,183 or $4.92 per
    share") and takes that figure's role."""
    m = OR_RESTATED_RE.search(text[max(0, start - 60): start])
    if m:
        off = max(0, start - 60)
        return number_role(text, off + m.start(1), off + m.end(1))
    window = text[max(0, start - 40): start]
    if CHANGE_BEFORE_RE.search(window) or BY_CHANGE_RE.search(text[max(0, start - 90): start]):
        return "change"
    if end is not None and CHANGE_AFTER_RE.search(text[end: end + 30]):
        return "change"
    return "level"


FORWARD_BASIS = [
    ("per_share", re.compile(r"^\S*\s+per\s+(?:diluted\s+|basic\s+)?(?:common\s+)?share\b", re.I)),
    ("current", re.compile(r"^\S*\s+(?:of which \S+ )?(?:is |was |are |were )?(?:payable|due) within (?:the next )?(?:12|twelve) months|^\S*\s+(?:is |was )?(?:classified as )?current\b", re.I)),
    ("net", re.compile(r"^\S*\s+(?:\w+\s+){0,2}net of\b|^\S*,? net\b(?!\s+(?:sales|revenues?|income|loss(?:es)?|earnings|cash|interest|proceeds|increase|decrease|change|operating)\b)", re.I)),
    ("fair_value", re.compile(r"^\S*\s+(?:\w+\s+){0,3}(?:at|in) fair value\b", re.I)),
]


def number_basis(text: str, start: int, end: int | None = None) -> str:
    """Basis of one figure. A qualifier right after the figure ("$10.9 billion payable within 12 months")
    overrides the nearest qualifier before it ("aggregate principal amount of ... $97.3 billion")."""
    if end is not None:
        after = text[end - 1: end + 60]
        for b, rx in FORWARD_BASIS:
            if rx.search(after):
                return b
    window = text[max(0, start - 70): start]
    best, best_pos = "unspecified", -1
    for b, rx in COMPILED_BASIS:
        for m in rx.finditer(window):
            if m.start() > best_pos:
                best, best_pos = b, m.start()
    return best


@dataclass
class ClaimDraft:
    section: FilingSection
    para_start: int
    para_end: int
    start: int
    end: int
    text: str
    claim_type: str
    secondary_types: list[str]
    subject: str
    predicate: str | None
    numbers: list[dict]
    unit: str | None
    currency: str | None
    period: dict
    scope: dict
    conditions: list[str]
    modality: str
    confidence: float
    components: dict = field(default_factory=dict)


def is_boilerplate(text: str) -> bool:
    return any(rx.search(text) for rx in BOILERPLATE_RES) or bool(AUDIT_BOILERPLATE.search(text))


def build_claim(
    sentence: str,
    start: int,
    end: int,
    section: FilingSection,
    para: tuple[int, int],
    *,
    filing_fy: int | None,
    period_end: date | None,
    fact_spans: list[tuple],
) -> ClaimDraft | None:
    if not (30 <= len(sentence) <= 1500) or not re.search(r"[a-z]{3}", sentence):
        return None
    if is_boilerplate(sentence):
        return None
    sec_code = section.item_code
    scores = type_scores(sentence, sec_code)
    amounts = [a for a in find_amounts(sentence) if a.unit_kind in ("currency", "percent", "basis_points")]
    spanning = bool(SPANNING_RE.search(sentence))
    best_type, best_score = (max(scores.items(), key=lambda kv: kv[1]) if scores else (None, 0.0))
    obligation_verb = bool(OBLIGATION_VERB_RE.search(sentence))
    keep = bool(amounts) or best_score >= 1.5 or spanning or (obligation_verb and best_score >= 1.0)
    if len(sentence) < 40 and not ((amounts or best_score >= 2.0) and sentence.rstrip().endswith((".", ";"))):
        # A short sentence is a claim only with a figure or a strong topic signal ("Revenue was $4.9 billion in 2025."),
        # and only when it ends like a sentence: "Commercial Paper and Long-Term Debt" is a heading.
        keep = False
    if not keep or best_type is None:
        return None
    modality = classify_modality(sentence)
    if modality in FUTURE_MODALITIES and best_score < 2.0:
        claim_type = "forward_looking"
    else:
        claim_type = best_type
    secondary = sorted({t for t, s in scores.items() if t != claim_type and s >= 1.0})
    if modality in FUTURE_MODALITIES and claim_type != "forward_looking" and "forward_looking" not in secondary:
        secondary.append("forward_looking")
    subject, subject_from_lexicon = find_subject(sentence)
    period = claim_period(sentence, modality=modality, filing_fy=filing_fy, period_end=period_end)
    mentions = period_mentions(sentence, filing_fy=filing_fy, period_end=period_end)
    numbers = []
    resp = respectively_periods(sentence, filing_fy=filing_fy, period_end=period_end)
    by_kind: dict[str, int] = {}
    prev_amt = None
    for a in amounts:
        gs, ge = start + a.start, start + a.end
        linked = next((f for f in fact_spans if f[1] >= gs - 2 and f[2] <= ge + 2), None)
        k = by_kind.get(a.unit_kind, 0)
        by_kind[a.unit_kind] = k + 1
        if linked is not None and linked[4] is not None:
            # Tagged figure: the inline XBRL context is the authoritative period.
            np = {"kind": "duration" if linked[3] else "point", "end": linked[4].isoformat(),
                  **({"start": linked[3].isoformat()} if linked[3] else {}), "resolved_from": "xbrl"}
        elif is_multi_period(sentence, a.end):
            np = {"kind": "multiple", "text": sentence[a.end:a.end + 40].strip(), "resolved_from": "ambiguous"}
        elif len(resp) >= 2:
            np = resp[k % len(resp)].as_dict()
        else:
            np = number_period(sentence, a.start, mentions, period).as_dict()
        numbers.append({
            "raw": a.raw, "value": a.value, "number": a.number, "scale": a.scale, "currency": a.currency,
            "unit_kind": a.unit_kind, "negative": a.negative, "tolerance": a.tolerance, "start": gs, "end": ge,
            "basis": number_basis(sentence, a.start, a.end), "role": number_role(sentence, a.start, a.end), "period": np, "fact_id": linked[0] if linked else None,
        })
        if (prev_amt is not None and a.unit_kind == "currency" and prev_amt.unit_kind == "currency" and a.currency
                and prev_amt.currency and a.currency != prev_amt.currency and TRANSLATION_GAP_RE.match(sentence[prev_amt.end:a.start])):
            # A translation moves with the exchange rate; the figure in its own currency is the one compared.
            numbers[-1]["role"] = "translation"
        prev_amt = a
    # "$88.4 billion and $90.8 billion" share the basis named before the first figure.
    for prev, cur in zip(numbers, numbers[1:]):
        if cur["basis"] == "unspecified" and prev["basis"] != "unspecified" and cur["unit_kind"] == prev["unit_kind"]:
            gap = sentence[prev["end"] - start:cur["start"] - start]
            if re.fullmatch(r"\s*(?:,\s*)?(?:and|or)?\s*", gap):
                cur["basis"] = prev["basis"]
    unit = numbers[0]["unit_kind"] if numbers else None
    currency = next((n["currency"] for n in numbers if n["currency"]), None)
    conditions = [m.group(0).strip() for m in CONDITION_RE.finditer(sentence)][:3]
    components = {
        "type_score": round(best_score, 2),
        "subject_from_lexicon": subject_from_lexicon,
        "numbers_with_period": sum(1 for n in numbers if n["period"].get("resolved_from") in ("explicit", "xbrl", "respectively")),
        "section_confidence": section.confidence,
    }
    confidence = 0.45
    confidence += 0.15 if subject_from_lexicon else 0.0
    confidence += min(0.15, 0.05 * best_score)
    confidence += 0.1 if numbers and components["numbers_with_period"] else 0.0
    confidence += 0.1 * section.confidence
    return ClaimDraft(
        section=section, para_start=para[0], para_end=para[1], start=start, end=end, text=sentence,
        claim_type=claim_type, secondary_types=secondary, subject=subject, predicate=find_predicate(sentence),
        numbers=numbers, unit=unit, currency=currency, period=period.as_dict(), scope=find_scope(sentence),
        conditions=conditions, modality=modality, confidence=round(min(0.95, confidence), 2), components=components,
    )


def validate(draft: ClaimDraft, canonical: str) -> list[str]:
    errors = []
    if canonical[draft.start:draft.end] != draft.text:
        errors.append("text does not match source offsets")
    if not (draft.para_start <= draft.start and draft.end <= draft.para_end):
        errors.append("sentence outside its passage")
    for n in draft.numbers:
        if canonical[n["start"]:n["end"]] != n["raw"]:
            errors.append(f"number {n['raw']!r} not found at offsets")
    if draft.claim_type not in CLAIM_TYPES:
        errors.append("unknown claim type")
    if draft.modality not in MODALITIES:
        errors.append("unknown modality")
    if not draft.subject:
        errors.append("empty subject")
    return errors


def extract_claims(session: Session, filing: Filing, doc: FilingDocument, *, force: bool = False) -> dict:
    existing = session.scalar(
        select(Claim.id).where(Claim.document_id == doc.id, Claim.pipeline_version == EXTRACTOR_VERSION).limit(1)
    )
    if existing and not force:
        return {"claims": "skipped (already extracted)"}
    if existing and force:
        session.execute(delete(Claim).where(Claim.document_id == doc.id, Claim.pipeline_version == EXTRACTOR_VERSION))
        session.execute(delete(EvidencePassage).where(EvidencePassage.document_id == doc.id, EvidencePassage.pipeline_version == EXTRACTOR_VERSION))
        session.flush()
    canonical = doc.canonical_text or ""
    sections = list(session.scalars(select(FilingSection).where(FilingSection.document_id == doc.id, FilingSection.pipeline_version == PIPELINE_VERSION)))
    targets = [s for s in sections if s.item_code in TARGET_ITEMS]
    if not targets:
        return {"claims": 0, "claims_note": "no target sections detected"}
    facts = session.execute(
        select(FinancialFact.id, FinancialFact.start_offset, FinancialFact.end_offset, FinancialFact.period_start, FinancialFact.period_end).where(
            FinancialFact.document_id == doc.id, FinancialFact.start_offset.isnot(None)
        )
    ).all()
    fact_spans = [tuple(r) for r in facts]
    period_end = filing.report_date
    parsed = parse_document(load_content(doc))
    if parsed.canonical_text != canonical:
        raise RuntimeError("canonical text drifted between processing and claim extraction")

    drafts: list[ClaimDraft] = []
    rejected: Counter = Counter()
    for b in parsed.blocks:
        if b.kind != "paragraph":
            continue
        sec = containing_section(targets, b.start)
        if sec is None:
            continue
        for s, e, sent in split_sentences(b.text, base=b.start):
            d = build_claim(sent, s, e, sec, (b.start, b.end), filing_fy=filing.fiscal_year, period_end=period_end, fact_spans=fact_spans)
            if d is None:
                continue
            errs = validate(d, canonical)
            if errs:
                for err in errs:
                    rejected[err.split(" ")[0]] += 1
                continue
            drafts.append(d)

    passages: dict[tuple[int, int], EvidencePassage] = {}
    for d in drafts:
        key = (d.para_start, d.para_end)
        if key not in passages:
            p = EvidencePassage(document_id=doc.id, section_id=d.section.id, pipeline_version=EXTRACTOR_VERSION,
                                start_offset=d.para_start, end_offset=d.para_end, text=canonical[d.para_start:d.para_end])
            session.add(p)
            passages[key] = p
    session.flush()
    for d in drafts:
        session.add(Claim(
            company_id=filing.company_id, filing_id=filing.id, document_id=doc.id, section_id=d.section.id,
            passage_id=passages[(d.para_start, d.para_end)].id, pipeline_version=EXTRACTOR_VERSION,
            fiscal_year=filing.fiscal_year, filing_date=filing.filing_date, section_code=d.section.item_code,
            claim_type=d.claim_type, secondary_types=d.secondary_types, subject=d.subject[:300],
            predicate=(d.predicate or "")[:300] or None, text=d.text, text_hash=text_hash(d.text),
            start_offset=d.start, end_offset=d.end, numbers=d.numbers, unit=d.unit, currency=d.currency,
            period=d.period, scope=d.scope, conditions=d.conditions, modality=d.modality, confidence=d.confidence,
        ))
    session.flush()
    report = {
        "claims": len(drafts),
        "claims_rejected": dict(rejected),
        "claims_by_type": dict(Counter(d.claim_type for d in drafts)),
        "claims_by_modality": dict(Counter(d.modality for d in drafts)),
        "passages": len(passages),
        "claims_with_numbers": sum(1 for d in drafts if d.numbers),
        "numbers_linked_to_xbrl": sum(1 for d in drafts for n in d.numbers if n["fact_id"]),
        "numbers_total": sum(len(d.numbers) for d in drafts),
        "numbers_period_ambiguous": sum(1 for d in drafts for n in d.numbers if n["period"].get("resolved_from") == "ambiguous"),
        "numbers_period_filing_default": sum(1 for d in drafts for n in d.numbers if n["period"].get("resolved_from") == "filing_default"),
        "numbers_change_role": sum(1 for d in drafts for n in d.numbers if n["role"] == "change"),
    }
    log(logger, logging.INFO, "claims extracted", accession=filing.accession_number, **{k: v for k, v in report.items() if not isinstance(v, dict)})
    return report
