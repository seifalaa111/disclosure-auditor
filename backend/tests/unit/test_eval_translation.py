"""Currency translations ("\u00a55.0 billion, or $33.4 million"). Found in the Starbucks held-out set
(evaluation/real/starbucks, engine a62da17): the yen credit facilities were unchanged, but the dollar translation moved
about 6% with the exchange rate and four pairs (two facilities, each in Item 7 and Item 8) became material changes.
The fix was made after those labels were seen, so Starbucks is a development set from c6 on; its held-out number stays
the a62da17 result (docs/EVALUATION_REPORT.md)."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.claims.extractor import build_claim
from app.engine import classifier as C
from app.engine.numeric import pair_numbers
from app.engine.periods import FiscalCalendar
from app.engine.semantic import compare_text
from app.engine.temporal_relation import claim_periods, relation

# Starbucks' 52/53-week fiscal year ends on the Sunday closest to the end of September.
YE = {2024: date(2024, 9, 29), 2025: date(2025, 9, 28), 2026: date(2026, 9, 27)}
CAL = FiscalCalendar(YE)
SEC = SimpleNamespace(id=1, item_code="8", confidence=0.95)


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
    return C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                                b_scope=b.scope, relation=rel, pairing=pairing, semantic=sem, threshold=0.05, use_nli=False,
                                a_has_numbers=bool(a.numbers), b_has_numbers=bool(b.numbers), point_threshold=1.0), a


def test_translated_figure_is_marked_and_the_own_currency_figure_is_compared():
    # 31357efd89 and 9b0ea92921 (gold: same).
    dec, a = decide("\u2022A \u00a55.0 billion, or $33.4 million, credit facility is currently set to mature on December 30, 2025.", 2025,
                    "\u2022A \u00a55.0 billion, or $31.5 million, credit facility is currently set to mature on December 30, 2026.", 2026)
    roles = {(n["currency"], n["role"]) for n in a.numbers if n["unit_kind"] == "currency"}
    assert roles == {("JPY", "level"), ("USD", "translation")}
    assert dec.category != C.MATERIAL_CHANGE, dec.reasons


def test_translated_figure_never_makes_a_numerical_inconsistency():
    # Same date, same yen amount, a different dollar translation: a rate difference, not two values for one fact.
    dec, _ = decide("As of October 1, 2023, we had \u00a55.0 billion, or $33.5 million, of borrowings outstanding under these credit facilities.", 2024,
                    "As of October 1, 2023, we had \u00a55.0 billion, or $34.0 million, of borrowings outstanding under these credit facilities.", 2025)
    assert dec.category != C.NUMERICAL_INCONSISTENCY, dec.reasons


def test_a_change_in_the_own_currency_figure_is_still_found():
    dec, _ = decide("\u2022A \u00a55.0 billion, or $33.4 million, credit facility is currently set to mature on December 30, 2025.", 2025,
                    "\u2022A \u00a58.0 billion, or $50.4 million, credit facility is currently set to mature on December 30, 2026.", 2026)
    assert dec.category == C.MATERIAL_CHANGE, dec.reasons


def test_same_currency_restatement_keeps_its_role():
    # "$2,183 or $4.92 per share" is not a translation: both figures are dollars.
    a = claim("Net income was $2,183, or $4.92 per diluted share, in 2025.", 2025)
    assert all(n["role"] == "level" for n in a.numbers if n["unit_kind"] == "currency")


def test_short_heading_is_not_a_claim_but_a_short_sentence_with_a_figure_is():
    # c7 regression found in the Target and Starbucks rescores: section headings of 30-39 characters became claims.
    for heading in ("Credit Facilities and Commercial Paper", "Commercial Paper and Long-Term Debt", "Available-for-Sale Debt Securities"):
        assert build_claim(heading, 0, len(heading), SEC, (0, len(heading)), filing_fy=2025, period_end=YE[2025], fact_spans=[]) is None
    short = "Revenue was $4.9 billion in 2025."
    assert build_claim(short, 0, len(short), SEC, (0, len(short)), filing_fy=2025, period_end=YE[2025], fact_spans=[]) is not None
