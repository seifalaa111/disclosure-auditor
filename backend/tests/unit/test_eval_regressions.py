"""Decision-level regressions from the Phase 13 Costco evaluation (evaluation/real/costco). Each case is a real
sentence pair from the FY2024-FY2026 10-K filings that the engine at commit e7f4860 decided wrongly; the assertion
is on the final category, not on an intermediate extraction step. These fixes were made after the Costco labels
were seen, so Costco is a development set from that point on; the held-out check is a second company
(docs/EVALUATION_REPORT.md)."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.claims.extractor import build_claim, classify_modality
from app.engine import classifier as C
from app.engine.context import ContextInput, check_risk_exposure_change
from app.engine.numeric import pair_numbers
from app.engine.periods import FiscalCalendar
from app.engine.semantic import compare_text
from app.engine.temporal_relation import claim_periods, relation

# Costco's 52/53-week fiscal year ends on the Sunday nearest the end of August.
YE = {2023: date(2023, 9, 3), 2024: date(2024, 9, 1), 2025: date(2025, 8, 31), 2026: date(2026, 8, 30)}
CAL = FiscalCalendar(YE)
SEC = SimpleNamespace(id=1, item_code="7", confidence=0.95)


def claim(text: str, fy: int):
    d = build_claim(text, 0, len(text), SEC, (0, len(text)), filing_fy=fy, period_end=YE[fy], fact_spans=[])
    assert d is not None, text
    return SimpleNamespace(text=text, modality=d.modality, period=d.period, numbers=d.numbers, scope=d.scope, subject=d.subject)


def decide(ta: str, fya: int, tb: str, fyb: int):
    a, b = claim(ta, fya), claim(tb, fyb)
    pa, pb = claim_periods(a, b, CAL, YE[fya], YE[fyb])
    rel = relation(a, b, pa, pb, CAL)
    pairing = pair_numbers(a.numbers, b.numbers, CAL, YE[fya], YE[fyb])
    sem = compare_text(a.text, b.text, a.modality, b.modality, use_nli=False, run_nli=False)
    dec = C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                               b_scope=b.scope, relation=rel, pairing=pairing, semantic=sem, threshold=0.05, use_nli=False,
                               a_has_numbers=bool(a.numbers), b_has_numbers=bool(b.numbers), point_threshold=1.0)
    return dec, pairing, a, b


def test_month_may_is_not_the_modal_may():
    # 7981e7e90f: "On May 18, 2024, the Company paid ..." was read as conditional and the pair as a modality change.
    assert classify_modality("On May 18, 2024, the Company paid the $1,000 outstanding principal balance.") == "fact"
    assert classify_modality("We repaid the notes in May 2024.") == "fact"
    assert classify_modality("The Company may, from time to time, repurchase notes.") == "conditional"
    assert classify_modality("Notes due by May 15, 2026 may be redeemed early.") == "conditional"
    ci = ContextInput(earlier=None, later=None, later_claims=[], subject_terms=[],
                      earlier_text="On May 18, 2024, we paid the notes.", later_text="In 2024, we repaid the notes.")
    assert "hedging words 0 -> 0" in check_risk_exposure_change(ci)["note"]


def test_dated_event_restated_inside_the_fiscal_year_total_is_the_same_statement():
    # 7981e7e90f and 6bec714d1a (gold: same). A payment on a date inside FY2024 and "in 2024 ... repaid $1,000".
    dec, pairing, a, _ = decide(
        "On May 18, 2024, the Company paid the $1,000 outstanding principal balance and interest on the 2.750% Senior Notes "
        "using cash and cash equivalents and short-term investments.", 2024,
        "In 2024, the Company repaid the $1,000 outstanding principal balance on its 2.750% Senior Notes.", 2025)
    assert a.modality == "fact"
    assert dec.outcome == "stable" and dec.category is None, dec.reasons
    assert any(p.relation == "within_period" for p in pairing.pairs)
    dec, *_ = decide("On May 18, 2024, we paid the $1,000 outstanding principal balance on the 2.750% Senior Notes, using cash "
                     "and cash equivalents and short-term investments.", 2024,
                     "Repayments in 2024 included the $1,000 outstanding principal balance on our 2.750% Senior Notes.", 2025)
    assert dec.outcome == "stable", dec.reasons
    # b4c9b1f7e9 (gold: same): a per-share dividend dated in January 2024, restated as part of 2024.
    dec, *_ = decide("\u2022We paid a special cash dividend of $15 per share in January 2024; and", 2024,
                     "Dividends in 2024 included a special dividend of $15 per share, resulting in a payment of", 2025)
    assert dec.outcome == "stable", dec.reasons


def test_dated_event_with_a_different_period_total_is_not_comparable_not_a_change():
    # An event amount and a period total are different measures: a difference is never reported as a change.
    dec, pairing, *_ = decide("On May 18, 2024, we paid the $1,000 outstanding principal balance on the notes.", 2024,
                              "Repayments in 2024 totaled $1,077 of outstanding principal balance on the notes.", 2025)
    assert dec.category == C.NOT_COMPARABLE and not any(p.relation == "within_period" for p in pairing.pairs)


def test_comparative_clause_figures_take_the_following_period():
    # 91f3c5a095 (gold: change). "$2,183 ... as compared to $8,589 ... in 2024": the second pair of figures is FY2024.
    dec, pairing, a, b = decide(
        "Cash dividends declared in 2025 totaled $2,183 or $4.92 per share, as compared to $8,589 or $19.36 per share in 2024.", 2025,
        "Cash dividends declared in 2026 totaled $2,458, $5.54 per share, as compared to $2,183, $4.92 per share, in 2025.", 2026)
    fy = [(n["raw"], n["period"].get("fiscal_year"), n["basis"], n["role"]) for n in a.numbers]
    assert fy == [("$2,183", 2025, "unspecified", "level"), ("$4.92", 2025, "per_share", "level"),
                  ("$8,589", 2024, "unspecified", "level"), ("$19.36", 2024, "per_share", "level")]
    assert [n["period"].get("fiscal_year") for n in b.numbers] == [2026, 2026, 2025, 2025]
    assert dec.category == C.MATERIAL_CHANGE, dec.reasons
    # The change compares FY2025 with FY2026 ($2,183 to $2,458), never FY2024 with FY2025.
    change = [p for p in pairing.pairs if p.relation == "change"]
    assert {(p.earlier["raw"], p.later["raw"]) for p in change} == {("$2,183", "$2,458"), ("$4.92", "$5.54")}
    same = [p for p in pairing.pairs if p.relation == "same_period"]
    assert same and all(p.comparison["within_tolerance"] for p in same)


def test_balance_at_the_end_of_an_earlier_year_is_that_year_end():
    # dec0f2a1e2 (gold: change). "compared to $1,220 at the end of 2025": $1,220 is the FY2025 year-end balance.
    dec, pairing, _, b = decide("At August 31, 2025, we had borrowing capacity under these facilities of $1,220.", 2025,
                                "At August 30, 2026, we had borrowing capacity under these facilities of $2,118, compared to "
                                "$1,220 at the end of 2025.", 2026)
    assert b.numbers[1]["period"] == {"kind": "year_end", "fiscal_year": 2025, "text": "at the end of 2025", "resolved_from": "explicit"}
    assert dec.category == C.MATERIAL_CHANGE, dec.reasons
    assert [(p.relation, p.earlier["raw"], p.later["raw"]) for p in pairing.pairs] == [
        ("same_period", "$1,220", "$1,220"), ("change", "$1,220", "$2,118")]


def test_unequal_figure_counts_for_one_period_pair_by_value():
    # ae3216594c (gold: same). The later filing restates two of the three FY2024 tax items.
    dec, pairing, *_ = decide(
        "The Company's effective tax rate in 2024 included discrete tax benefits of $94 related to the portion of the special "
        "dividend payable through the Company's 401(k) plan, a net non-recurring tax benefit of $63 related to a transfer "
        "pricing settlement and certain true-ups of tax reserves, and $45 of excess tax benefits related to stock compensation.", 2024,
        "In 2024, tax benefits also included $94 related to the portion of the special dividend payable through the Company's "
        "401(k) plan and a net non-recurring tax benefit of $63 related to a transfer pricing settlement and certain true-ups of "
        "tax reserves.", 2025)
    assert dec.outcome == "stable", dec.reasons
    assert sorted((p.earlier["raw"], p.later["raw"]) for p in pairing.pairs) == [("$63", "$63"), ("$94", "$94")]
    # With no equal value for every restated figure, a position is never guessed.
    dec, *_ = decide("The Company's effective tax rate in 2024 included discrete tax benefits of $94 related to the special "
                     "dividend, a tax benefit of $63 related to a transfer pricing settlement, and $45 of excess tax benefits.", 2024,
                     "In 2024, tax benefits also included $94 related to the special dividend and a tax benefit of $70 related "
                     "to a transfer pricing settlement.", 2025)
    assert dec.category == C.NOT_COMPARABLE, dec.reasons


def test_restated_or_figure_keeps_the_role_of_the_figure_before_it():
    # "$2,183 or $4.92 per share" is one amount stated two ways, both levels; "increased $1.2 billion, or 5%" both changes.
    a = claim("Net sales increased $1.2 billion, or 5%, in 2025.", 2025)
    assert [n["role"] for n in a.numbers] == ["change", "change"]
    a = claim("Cash dividends declared in 2025 totaled $2,183 or $4.92 per share.", 2025)
    assert [n["role"] for n in a.numbers] == ["level", "level"]


def test_exceeded_by_an_amount_is_a_level_that_can_change():
    # Target 1aa4a11727 (Phase 13 held-out set; gold: change). "by approximately $450 million" after "exceeded" is the
    # size of the net position, a level; it was read as a delta and so never compared. Fixed after the Target scoring.
    from app.claims.extractor import number_role
    ye = {2023: date(2024, 2, 3), 2024: date(2025, 2, 1)}
    cal = FiscalCalendar(ye)
    ta = "As of February 3, 2024, our floating rate short-term investments exceeded our floating rate debt by approximately $450 million."
    tb = ("As of February 1, 2025, our floating rate short-term investments exceeded our floating rate debt obligations by "
          "approximately $1.7 billion.")
    a = build_claim(ta, 0, len(ta), SEC, (0, len(ta)), filing_fy=2023, period_end=ye[2023], fact_spans=[])
    b = build_claim(tb, 0, len(tb), SEC, (0, len(tb)), filing_fy=2024, period_end=ye[2024], fact_spans=[])
    assert a.numbers[0]["role"] == b.numbers[0]["role"] == "level"
    pairing = pair_numbers(a.numbers, b.numbers, cal, ye[2023], ye[2024])
    dec = C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                               b_scope=b.scope, relation="different", pairing=pairing, semantic={}, threshold=0.05, use_nli=False,
                               a_has_numbers=True, b_has_numbers=True, point_threshold=1.0)
    assert dec.category == C.MATERIAL_CHANGE, dec.reasons
    # A verb of change before "by" still makes a change figure.
    t = "A 1 percentage point increase in floating interest rates would increase our earnings before income taxes by $5 million."
    i = t.index("$5")
    assert number_role(t, i, i + 2) == "change"
    t = "Revenue increased by $3.1 billion in 2024."
    assert number_role(t, t.index("$3.1"), t.index("$3.1") + 4) == "change"
