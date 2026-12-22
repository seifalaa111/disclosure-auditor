"""Deterministic category decisions (SOLUTION_DESIGN section 6). The NLI score is an input
signal only; categories come from these rules, never from a model's free choice."""
from __future__ import annotations

from dataclasses import dataclass, field

from .numeric import NumberPairing

POTENTIAL_CONTRADICTION = "potential_contradiction"
MATERIAL_CHANGE = "material_change"
NUMERICAL_INCONSISTENCY = "numerical_inconsistency"
OMISSION = "omission"
NOT_COMPARABLE = "not_comparable"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"
CATEGORIES = [POTENTIAL_CONTRADICTION, MATERIAL_CHANGE, NUMERICAL_INCONSISTENCY, OMISSION, NOT_COMPARABLE, INSUFFICIENT_EVIDENCE]
CATEGORY_LABELS = {
    POTENTIAL_CONTRADICTION: "Potential Contradiction",
    MATERIAL_CHANGE: "Material Disclosure Change",
    NUMERICAL_INCONSISTENCY: "Numerical Inconsistency Candidate",
    OMISSION: "Omission or Withdrawal",
    NOT_COMPARABLE: "Not Comparable",
    INSUFFICIENT_EVIDENCE: "Insufficient Evidence",
}
FUTURE = ("expectation", "forward_looking")
MATERIAL_MODALITY_SHIFTS = {("conditional", "fact"), ("fact", "conditional"), ("expectation", "fact"), ("forward_looking", "fact")}


@dataclass
class Decision:
    outcome: str  # finding | stable | suppressed
    category: str | None
    reasons: list[str] = field(default_factory=list)
    numeric: dict = field(default_factory=dict)  # the deciding number pair, if any

    def as_dict(self) -> dict:
        return {"outcome": self.outcome, "category": self.category, "reasons": self.reasons, "numeric": self.numeric}


def _disjoint(a: list, b: list) -> bool:
    return bool(a) and bool(b) and not (set(a) & set(b))


def scope_conflict(a_scope: dict, b_scope: dict) -> str | None:
    for key, label in (("instruments", "instruments"), ("segments", "segments"), ("geographies", "geographies")):
        if _disjoint(a_scope.get(key) or [], b_scope.get(key) or []):
            return f"Different {label}: {', '.join(a_scope[key])} vs {', '.join(b_scope[key])}"
    return None


def one_sided_segment(a_scope: dict, b_scope: dict) -> str | None:
    """A figure for one segment or region ("Americas net sales") is not the consolidated figure ("net sales"), so
    figures are not compared when only one statement is limited to a segment."""
    sa, sb = a_scope.get("segments") or [], b_scope.get("segments") or []
    if bool(sa) != bool(sb):
        return f"Only one statement is limited to a segment or region ({', '.join(sa or sb)}); the other is not"
    return None


def classify_text_pair(
    *,
    identical: bool,
    ambiguous: bool,
    a_modality: str,
    b_modality: str,
    a_scope: dict,
    b_scope: dict,
    relation: str,
    pairing: NumberPairing,
    semantic: dict,
    threshold: float,
    use_nli: bool,
    a_has_numbers: bool,
    b_has_numbers: bool,
    point_threshold: float = 1.0,
) -> Decision:
    if identical:
        return Decision("stable", None, ["Identical statement in both filings"])
    if ambiguous:
        return Decision("finding", INSUFFICIENT_EVIDENCE, ["Alignment is ambiguous: another statement matches almost as well"])
    sc = scope_conflict(a_scope or {}, b_scope or {})
    if sc:
        return Decision("suppressed", NOT_COMPARABLE, [sc])
    both_fact = a_modality not in FUTURE + ("conditional",) and b_modality not in FUTURE + ("conditional",)

    # Numbers first: deterministic and exact.
    seg = one_sided_segment(a_scope or {}, b_scope or {}) if a_has_numbers and b_has_numbers else None
    if seg:
        return Decision("suppressed", NOT_COMPARABLE, [seg])
    if a_has_numbers and b_has_numbers and not pairing.pairs and pairing.not_comparable:
        return Decision("suppressed", NOT_COMPARABLE,
                        ["Figures differ in unit, currency, measurement basis, role or period: " + pairing.not_comparable[0]["reason"]])
    for p in pairing.pairs:
        if (p.relation == "same_period" and not p.comparison["within_tolerance"] and both_fact
                and (p.earlier.get("role") or "level") != "translation"):
            return Decision("finding", NUMERICAL_INCONSISTENCY,
                            [f"Same period ({p.earlier_period.label()}), values differ beyond rounding tolerance"], p.as_dict())
    # A currency translation ("\u00a55.0 billion, or $33.4 million") differs with the exchange rate, so it never makes a
    # numerical inconsistency or a change on its own; the figure in its own currency is compared.
    # A change between periods compares levels. Two stated increments ("increased $13.9 billion" one year, "increased
    # $847 million" the next) are not the same figure moving, so change-role figures never make a material change.
    changes = [p for p in pairing.pairs if p.relation == "change" and (p.earlier.get("role") or "level") == "level"
               and _material(p, threshold, point_threshold)]
    if changes:
        # Headline: the first qualifying figure in the sentence (normally the primary amount).
        p = min(changes, key=lambda x: x.earlier.get("start") or 0)
        reason = f"Change of {_change_text(p)} between {p.earlier_period.label()} and {p.later_period.label()}"
        if relation == "expectation_outcome":
            reason = "Earlier expectation, later outcome. " + reason
        numeric = p.as_dict()
        numeric["all_changes"] = [c.as_dict() for c in changes]
        return Decision("finding", MATERIAL_CHANGE, [reason], numeric)

    # Text: contradiction needs a temporal relation that allows one, factual statements, and a conflict signal.
    flip = bool(semantic.get("polarity_flip"))
    nli_c = semantic.get("nli_contradiction")
    nli_note = []
    if use_nli and nli_c is None and str(semantic.get("nli_status", "")).startswith("unavailable"):
        nli_note = ["The NLI model was unavailable, so only the rules were applied"]
    if relation in ("same", "b_spans_a", "a_spans_b") and both_fact:
        conflict = (flip or semantic.get("negation_parity_differs")) and bool(nli_c) if use_nli and nli_c is not None else flip
        if conflict and semantic.get("later_resolution"):
            # "identified a material weakness" then "... which has been remediated"; "$500 million outstanding" then
            # "... which we repaid in 2023": the later statement reports what happened next, not a conflicting fact.
            return Decision("finding", MATERIAL_CHANGE, ["The later statement describes a later development ("
                                                         + semantic["later_resolution"] + "), not a conflicting fact"] + nli_note)
        if conflict and relation == "b_spans_a" and semantic.get("later_event_after_earlier_period"):
            # Earlier "no incidents"; later "one incident, which occurred in November 2023", after the earlier period.
            return Decision("finding", MATERIAL_CHANGE, ["The later statement reports an event dated after the earlier "
                                                         "statement's period (" + semantic["later_event_after_earlier_period"]
                                                         + "), so both can be true"] + nli_note)
        if conflict:
            why = "Statements about a comparable period conflict"
            if relation != "same":
                why = "A time-spanning statement conflicts with a statement about a period it covers"
            reasons = [why]
            if flip:
                reasons.append("Polarity flip (absence versus occurrence)")
            if nli_c:
                reasons.append(f"NLI contradiction score {semantic['nli']['contradiction']:.2f}")
            return Decision("finding", POTENTIAL_CONTRADICTION, reasons + nli_note)
    if relation == "unknown" and (flip or nli_c):
        return Decision("finding", INSUFFICIENT_EVIDENCE, ["The statements may conflict but their reporting periods could not be determined"])
    if relation == "expectation_outcome" and flip:
        return Decision("finding", MATERIAL_CHANGE, ["Earlier expectation, later outcome differs in direction"])
    if relation in ("different", "expectation_outcome", "conditional") or not both_fact:
        shift = (a_modality, b_modality)
        if flip and relation != "conditional":
            return Decision("finding", MATERIAL_CHANGE, ["The statement's polarity changed between filings"])
        if shift in MATERIAL_MODALITY_SHIFTS:
            return Decision("finding", MATERIAL_CHANGE, [f"Modality changed from {a_modality} to {b_modality}"])
    return Decision("stable", None, ["Reworded or updated without a material change"])


def _change_text(p) -> str:
    """Relative change for amounts; percentage points for rates (2.31% to 5.28% is +2.97 points, not +128.6%)."""
    kind = p.earlier.get("unit_kind")
    if kind in ("percent", "basis_points"):
        pts = p.comparison["difference"] / (100.0 if kind == "basis_points" else 1.0)
        return f"{pts:+.2f} percentage points"
    return f"{p.comparison['relative_change'] * 100:+.1f}%"


def _material(p, threshold: float, point_threshold: float) -> bool:
    """Relative change for amounts; absolute percentage points for rates (5.28% -> 5.00% is 0.28 points)."""
    cmp = p.comparison
    if cmp["within_tolerance"]:
        return False
    if p.earlier.get("unit_kind") in ("percent", "basis_points"):
        points = abs(cmp["difference"]) / (100.0 if p.earlier.get("unit_kind") == "basis_points" else 1.0)
        return points >= point_threshold
    return cmp["relative_change"] is not None and abs(cmp["relative_change"]) >= threshold


def classify_fact_same_period(detectors: list[dict]) -> Decision:
    reasons = [d["reason"] for d in detectors]
    if any(d.get("not_comparable") for d in detectors):
        return Decision("suppressed", NOT_COMPARABLE, reasons or ["Different basis"])
    return Decision("finding", NUMERICAL_INCONSISTENCY, ["A later filing reports a different value for the same period"] + reasons)


def classify_fact_consecutive(rel_change: float) -> Decision:
    return Decision("finding", MATERIAL_CHANGE, [f"Change of {rel_change * 100:+.1f}% between consecutive fiscal years"])
