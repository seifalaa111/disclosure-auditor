"""Evidence verification and coverage.

Every quote shown to an analyst is re-sliced from the stored canonical text at its offsets;
a quote that does not re-slice exactly is not verified, and a candidate whose required
evidence fails verification is dropped (logged), never shown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import Claim, Filing, FilingDocument
from .numeric import FactRow

MAX_CONTEXT = 420
SPAN_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def span_shows_value(raw: str, value: float, scale: int | None) -> bool:
    """The number displayed in an inline fact's span, times 10**scale, equals the tagged value (sign aside: filers
    show negatives in parentheses or flip them with ix:sign). Spans without digits ("two", a dash for nil) pass:
    there is no displayed number to compare. Measured on 24,952 stored facts: every span with digits matched."""
    m = SPAN_NUMBER_RE.search(raw)
    if not m:
        return True
    step = 10.0 ** (scale or 0)
    shown = float(m.group(0).replace(",", "")) * step
    return abs(shown - abs(value)) <= max(0.5 * step, 1e-9) + 1e-6 * abs(value)


@dataclass
class EvidenceItem:
    role: str  # earlier | later | context
    filing_id: int
    document_id: int
    section_id: int | None
    start: int
    end: int
    quote: str
    highlights: list[dict] = field(default_factory=list)
    label: str | None = None
    verified: bool = False
    source_url: str | None = None
    states_figures: bool = False  # a filing sentence that states the compared figures (attached to an XBRL finding)


def verify_slice(doc: FilingDocument, start: int, end: int, quote: str) -> bool:
    text = doc.canonical_text or ""
    return 0 <= start < end <= len(text) and text[start:end] == quote


def claim_evidence(role: str, c: Claim, doc: FilingDocument, filing: Filing, label: str | None = None) -> EvidenceItem:
    highlights = [{"start": n["start"], "end": n["end"], "kind": "number", "raw": n["raw"]} for n in (c.numbers or [])]
    item = EvidenceItem(role, filing.id, doc.id, c.section_id, c.start_offset, c.end_offset, c.text, highlights, label,
                        source_url=filing.primary_document_url)
    item.verified = verify_slice(doc, c.start_offset, c.end_offset, c.text) and all(
        (doc.canonical_text or "")[h["start"]:h["end"]] == h["raw"] for h in highlights)
    return item


def fact_evidence(role: str, r: FactRow, doc: FilingDocument | None, filing: Filing, section_id: int | None, label: str) -> EvidenceItem:
    """The table row or sentence around an inline fact span; facts without a span (company facts, hidden facts)
    are recorded unverified as text evidence, with the XBRL value stated in the label."""
    if doc is None or r.start_offset is None or r.end_offset is None or not doc.canonical_text:
        return EvidenceItem(role, filing.id, doc.id if doc else 0, None, 0, 0, f"{r.concept} = {r.value:,.0f} {r.unit}", [],
                            label + " (XBRL value without a text location)", False, filing.primary_document_url)
    text = doc.canonical_text
    s = text.rfind("\n", 0, r.start_offset) + 1
    e = text.find("\n", r.end_offset)
    e = len(text) if e == -1 else e
    if e - s > MAX_CONTEXT:
        s = max(s, r.start_offset - MAX_CONTEXT // 2)
        e = min(e, r.end_offset + MAX_CONTEXT // 2)
    quote = text[s:e]
    hl = [{"start": r.start_offset, "end": r.end_offset, "kind": "xbrl_fact", "raw": text[r.start_offset:r.end_offset], "concept": r.concept}]
    item = EvidenceItem(role, filing.id, doc.id, section_id, s, e, quote, hl, label, source_url=filing.primary_document_url)
    # The slice check alone would be circular (the quote was cut from this text); the span must also show the value.
    item.verified = verify_slice(doc, s, e, quote) and span_shows_value(hl[0]["raw"], r.value, r.scale)
    return item


def context_evidence(check_results: list[dict], docs: dict[int, FilingDocument], filings: dict[int, Filing], claims: dict[int, Claim]) -> list[EvidenceItem]:
    out = []
    for chk in check_results:
        if not chk.get("found"):
            continue
        for ev in chk.get("evidence", [])[:2]:
            if ev.get("kind") != "sentence":
                continue
            c = claims.get(ev["claim_id"])
            doc = docs.get(c.document_id) if c else None
            if c is None or doc is None:
                continue
            item = claim_evidence("context", c, doc, filings[c.filing_id], label=chk["label"])
            out.append(item)
    return out


def coverage(items: dict[str, bool]) -> tuple[list[dict], float]:
    rows = [{"item": k, "present": bool(v)} for k, v in items.items()]
    ratio = sum(1 for r in rows if r["present"]) / len(rows) if rows else 0.0
    return rows, round(ratio, 3)


def signal(components: dict[str, float]) -> tuple[str, float]:
    """Heuristic ranking score in [0, 1] from weighted components; not a probability."""
    weights = {"alignment": 0.3, "strength": 0.4, "coverage": 0.3}
    score = sum(weights[k] * max(0.0, min(1.0, components.get(k, 0.0))) for k in weights)
    label = "high" if score >= 0.75 else ("medium" if score >= 0.5 else "low")
    return label, round(score, 3)
