"""Cross-year claim alignment.

Pair score = weighted dense cosine + subject agreement + instrument overlap + claim-type
match + unit compatibility. Pairs are assigned one-to-one greedily above a threshold;
a pair is ambiguous when another candidate for either side scores within a small margin.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

import numpy as np

from ..claims.lexicon import SUBJECT_PATTERNS
from ..models import Claim

CANONICAL_SUBJECTS = {label for _, label in SUBJECT_PATTERNS}
# "section": the same statement often appears in both Item 7 and the notes; prefer the same Item.
WEIGHTS = {"dense": 0.55, "subject": 0.15, "instruments": 0.1, "type": 0.1, "unit": 0.05, "section": 0.05}
ALIGN_THRESHOLD = 0.62
AMBIGUITY_MARGIN = 0.03


@dataclass
class Alignment:
    earlier_id: int
    later_id: int
    score: float
    components: dict
    identical: bool = False
    ambiguous: bool = False
    alternatives: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _tokens(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", s.lower())}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def subject_score(a: Claim, b: Claim) -> float:
    if a.subject == b.subject:
        return 1.0
    if a.subject in CANONICAL_SUBJECTS and b.subject in CANONICAL_SUBJECTS:
        return 0.0  # two different known topics
    return _jaccard(_tokens(a.subject), _tokens(b.subject))


def instrument_score(a: Claim, b: Claim) -> float:
    ia = set((a.scope or {}).get("instruments") or [])
    ib = set((b.scope or {}).get("instruments") or [])
    if not ia and not ib:
        return 0.5
    return _jaccard(ia, ib)


def type_score(a: Claim, b: Claim) -> float:
    if a.claim_type == b.claim_type:
        return 1.0
    if a.claim_type in (b.secondary_types or []) or b.claim_type in (a.secondary_types or []):
        return 0.5
    return 0.0


def unit_score(a: Claim, b: Claim) -> float:
    ua = {n["unit_kind"] for n in (a.numbers or [])}
    ub = {n["unit_kind"] for n in (b.numbers or [])}
    if not ua and not ub:
        return 0.5
    if ua & ub:
        return 1.0
    return 0.3 if (not ua or not ub) else 0.0


def pair_score(a: Claim, b: Claim, va: np.ndarray | None, vb: np.ndarray | None) -> tuple[float, dict]:
    if a.text_hash == b.text_hash:
        return 1.0, {"identical_text": True}
    dense = float(va @ vb) if va is not None and vb is not None else 0.0
    comp = {
        "dense": round(dense, 4),
        "subject": round(subject_score(a, b), 3),
        "instruments": round(instrument_score(a, b), 3),
        "type": type_score(a, b),
        "unit": unit_score(a, b),
        "section": 1.0 if a.section_code == b.section_code else 0.0,
    }
    score = sum(WEIGHTS[k] * comp[k] for k in WEIGHTS)
    if va is None or vb is None:
        comp["dense_missing"] = True
    return round(score, 4), comp


def align(
    earlier: list[Claim],
    later: list[Claim],
    vectors: dict[int, np.ndarray],
    *,
    threshold: float = ALIGN_THRESHOLD,
    margin: float = AMBIGUITY_MARGIN,
) -> tuple[list[Alignment], list[Claim], list[Claim]]:
    """Return (alignments, unmatched earlier claims, unmatched later claims)."""
    scores: dict[tuple[int, int], tuple[float, dict]] = {}
    for a in earlier:
        for b in later:
            scores[(a.id, b.id)] = pair_score(a, b, vectors.get(a.id), vectors.get(b.id))
    ordered = sorted(((s, comp, ai, bi) for (ai, bi), (s, comp) in scores.items() if s >= threshold), key=lambda x: -x[0])
    used_a: set[int] = set()
    used_b: set[int] = set()
    out: list[Alignment] = []
    for s, comp, ai, bi in ordered:
        if ai in used_a or bi in used_b:
            continue
        used_a.add(ai)
        used_b.add(bi)
        out.append(Alignment(ai, bi, s, comp, identical=bool(comp.get("identical_text"))))
    # Ambiguity: another candidate for either side within the margin. An alternative counts only if
    # its other side is free or was itself assigned at a lower score (identical text is never ambiguous).
    assigned_score_a = {al.earlier_id: al.score for al in out}
    assigned_score_b = {al.later_id: al.score for al in out}
    for al in out:
        if al.identical:
            continue
        alts = []
        for (ai, bi), (s, _) in scores.items():
            if (ai == al.earlier_id) == (bi == al.later_id) or s < threshold or s < al.score - margin:
                continue
            other_score = assigned_score_b.get(bi) if ai == al.earlier_id else assigned_score_a.get(ai)
            if other_score is not None and other_score >= s:
                continue  # that statement already has an equal or better partner
            alts.append({"earlier_id": ai, "later_id": bi, "score": s})
        if alts:
            al.ambiguous = True
            al.alternatives = sorted(alts, key=lambda x: -x["score"])[:3]
    unmatched_a = [a for a in earlier if a.id not in used_a]
    unmatched_b = [b for b in later if b.id not in used_b]
    return out, unmatched_a, unmatched_b
