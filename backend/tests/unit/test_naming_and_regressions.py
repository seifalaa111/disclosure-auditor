"""Regressions found on real filings in the Phase 11 review (2026-12-22). The sentences are verbatim from
Apple's and Microsoft's 10-Ks; the expected values were read from those filings."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.claims.extractor import build_claim, number_role
from app.claims.temporal import YEAR_LIST_RE
from app.engine import classifier as C
from app.engine.naming import display_subject, excerpt, figure_subject, group_key, sentence_case
from app.engine.numeric import pair_numbers
from app.engine.periods import FiscalCalendar, Period
from app.engine.semantic import compare_text

SEC = SimpleNamespace(id=1, item_code="7", confidence=0.95)
MS_CAL = FiscalCalendar({2025: date(2025, 6, 30), 2026: date(2026, 6, 30)})
MS25, MS26 = date(2025, 6, 30), date(2026, 6, 30)
AAPL_CAL = FiscalCalendar({2022: date(2022, 9, 24), 2023: date(2023, 9, 30)})
A22, A23 = date(2022, 9, 24), date(2023, 9, 30)

FIN25 = ("Cash used in financing increased $13.9 billion to $51.7 billion for fiscal year 2025, primarily due to a $9.5 billion "
         "increase in cash used for repayments of debt, net of proceeds.")
FIN26 = ("Cash used in financing increased $847 million to $52.5 billion for fiscal year 2026, primarily due to a $6.0 billion "
         "decrease in cash used for repayments of debt, offset in part by a $3.9 billion increase in common stock repurchases.")
CP22 = "The weighted-average interest rate of the Company\u2019s Commercial Paper was 2.31% and 0.06% as of September 24, 2022 and September 25, 2021, respectively."
CP23 = "The weighted-average interest rate of the Company\u2019s commercial paper was 5.28% and 2.31% as of September 30, 2023 and September 24, 2022, respectively."


def _claim(text, fy, end):
    d = build_claim(text, 0, len(text), SEC, (0, len(text)), filing_fy=fy, period_end=end, fact_spans=[])
    assert d is not None
    return SimpleNamespace(text=text, modality=d.modality, period=d.period, numbers=d.numbers, scope=d.scope, subject=d.subject,
                           start_offset=0)


def _classify(a, b, pr):
    return C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                                b_scope=b.scope, relation="different", pairing=pr,
                                semantic=compare_text(a.text, b.text, a.modality, b.modality, use_nli=False, run_nli=False),
                                threshold=0.05, use_nli=False, a_has_numbers=True, b_has_numbers=True)


def test_stated_increments_are_change_figures_and_never_a_material_change():
    """Microsoft: "$13.9 billion to $847.0 million" was two stated increments compared as if they were the figure."""
    t = FIN26
    i = t.index("$6.0 billion")
    assert number_role(t, i, i + len("$6.0 billion")) == "change"  # "a $6.0 billion decrease in ..."
    a, b = _claim(FIN25, 2025, MS25), _claim(FIN26, 2026, MS26)
    roles_b = {n["raw"]: n["role"] for n in b.numbers}
    assert roles_b["$847 million"] == "change" and roles_b["$52.5 billion"] == "level"
    dec = _classify(a, b, pair_numbers(a.numbers, b.numbers, MS_CAL, MS25, MS26))
    # The levels moved $51.7B -> $52.5B (+1.5%), under the 5% threshold: no material change, and never 13.9B vs 847M.
    assert dec.category != C.MATERIAL_CHANGE
    pr = pair_numbers(a.numbers, b.numbers, MS_CAL, MS25, MS26)
    level = [p for p in pr.pairs if p.relation == "change" and p.earlier["role"] == "level"]
    assert level and level[0].earlier["value"] == 51.7e9 and level[0].later["value"] == 52.5e9


def test_rate_change_is_reported_in_percentage_points():
    a, b = _claim(CP22, 2022, A22), _claim(CP23, 2023, A23)
    dec = _classify(a, b, pair_numbers(a.numbers, b.numbers, AAPL_CAL, A22, A23))
    assert dec.category == C.MATERIAL_CHANGE
    assert "+2.97 percentage points" in dec.reasons[0] and "128" not in dec.reasons[0]


def test_figure_subject_names_what_the_figure_measures():
    i = CP23.index("5.28%")
    assert figure_subject(CP23, i, i + 5) == "Weighted-average interest rate of commercial paper"
    t = "The Company recognized $3.7 billion, $2.8 billion and $2.6 billion of interest expense on its term debt for 2023, 2022 and 2021, respectively."
    for raw in ("$3.7 billion", "$2.6 billion"):
        i = t.index(raw)
        assert figure_subject(t, i, i + len(raw)) == "Interest expense on term debt"
    t = "As of September 30, 2023 and September 24, 2022, the fair value of the Company\u2019s Notes, based on Level 2 inputs, was $90.8 billion and $98.8 billion, respectively."
    i = t.index("$98.8")
    assert figure_subject(t, i, i + 13) == "Fair value of Notes"
    i = FIN26.index("$52.5")
    assert figure_subject(FIN26, i, i + 13) == "Cash used in financing"
    t = "Cash paid for interest on our debt for fiscal years 2025, 2024, and 2023 was $1.6 billion, $1.7 billion, and $1.7 billion, respectively."
    i = t.index("$1.6")
    assert figure_subject(t, i, i + 12) == "Cash paid for interest on debt"
    # The subject is always a span of the sentence, never invented words.
    t = "Includes $3.6 billion of debt at face value."
    assert figure_subject(t, t.index("$3.6"), t.index("$3.6") + 12) == "Debt at face value"
    t = "The amount was $3.6 billion."
    assert figure_subject(t, t.index("$3.6"), t.index("$3.6") + 12) is None


def test_subjects_keep_the_filings_casing_and_reject_fragments():
    assert sentence_case("circuit Court granted Apple\u2019s motion") == "Circuit Court granted Apple\u2019s motion"
    c = SimpleNamespace(text="On June 7, 2023, the Company and Epic filed petitions with the Circuit Court requesting further review of the decision.",
                        subject="and epic")
    assert display_subject(c).startswith("The Company and Epic filed petitions with the Circuit Court")
    c = SimpleNamespace(text="The valuation techniques used to measure the fair value of the Company\u2019s debt instruments and all other financial "
                             "instruments, which generally have counterparties with high credit ratings, are based on quoted market prices.",
                        subject="which generally")
    assert not display_subject(c).lower().startswith("which")
    c = SimpleNamespace(text="Due to the Company\u2019s continuing involvement with the marketable securities, the Company accounted for its Repos as collateralized borrowings.",
                        subject="accounted for its repos as collateralized borrowings")
    assert display_subject(c) == "The Company accounted for its Repos as collateralized borrowings"
    c = SimpleNamespace(text="Gains and losses on term debt are generally offset by the corresponding losses and gains on the related hedging instrument.",
                        subject="term debt")
    assert display_subject(c) == "Term debt"  # lexicon label
    assert excerpt("On July 17, 2023, the Circuit Court granted Apple\u2019s motion to stay enforcement of the injunction pending appeal.") == \
        "The Circuit Court granted Apple\u2019s motion to stay enforcement of the injunction\u2026"
    assert group_key("Weighted-average interest rate of Commercial Paper") == group_key("weighted-average interest rate of commercial paper")


def test_fiscal_years_list_maps_respectively():
    t = "Cash paid for interest on our debt for fiscal years 2025, 2024, and 2023 was $1.6 billion, $1.7 billion, and $1.7 billion, respectively."
    assert YEAR_LIST_RE.search(t).group(1) == "2025, 2024, and 2023"
    c = _claim(t, 2025, MS25)
    fys = [n["period"].get("fiscal_year") for n in c.numbers if n.get("period")]
    assert fys == [2025, 2024, 2023]


def test_forward_looking_period_label_is_not_future_fy():
    assert Period("future", fiscal_year=2025).label() == "forward-looking (FY2025 on)"


# ---- A statement that moved into a table is not an omission (Apple FY2022 sentence, FY2023 table row) ----
from app.alignment.tables import match_rows  # noqa: E402

IR22 = ("A 100 basis point increase in market interest rates would cause interest expense on the Company\u2019s debt as of "
        "September 24, 2022 and September 25, 2021 to increase by $201 million and $186 million on an annualized basis, respectively.")
IR_CAPTION = ("The following table sets forth potential impacts on the Company\u2019s investment portfolio and term debt, including the "
              "effects of any associated derivatives, that would result from a hypothetical increase in relevant interest rates as of "
              "September 30, 2023 and September 24, 2022 (dollars in millions):")
IR_ROW = "Term debt | 100 basis points, all tenors | Increase in annual interest expense | $194 | $201"
PORT_ROW = "Investment portfolio | 100 basis points, all tenors | Decline in fair value | $3,089 | $4,022"


def _cell(raw, value):
    return {"raw": raw, "value": value, "percent": False, "nil_dash": False, "tolerance": 500000.0, "currency": "USD"}


def _ir_table(port_label="Investment portfolio"):
    text = PORT_ROW.replace("Investment portfolio", port_label) + "\n" + IR_ROW
    p_end = text.index("\n")
    rows = [
        {"row_index": 0, "label": port_label, "start": 0, "end": p_end, "cells": [_cell("$3,089", 3089e6), _cell("$4,022", 4022e6)]},
        {"row_index": 1, "label": "Term debt", "start": p_end + 1, "end": len(text), "cells": [_cell("$194", 194e6), _cell("$201", 201e6)]},
    ]
    return text, [SimpleNamespace(id=61, caption=IR_CAPTION, column_headers=[], rows=rows, start_offset=0, end_offset=len(text))]


def test_a_sentence_moved_into_a_table_is_found_there():
    a = _claim(IR22, 2022, A22)
    text, tables = _ir_table()
    m = match_rows(a, tables, text)
    assert m is not None and m.label == "Term debt" and m.cell == "$201" and m.figure == "$201 million"
    assert m.coverage >= 0.5


def test_a_shared_figure_in_an_unrelated_row_is_not_a_counterpart():
    a = _claim(IR22, 2022, A22)
    # Same figure, but the row is about something else: no counterpart.
    text, tables = _ir_table()
    tables[0].rows[1]["label"] = "Advertising expense"
    other = text.replace("Term debt | 100 basis points, all tenors | Increase in annual interest expense", "Advertising expense | Total | Expense")
    tables[0].caption = "Advertising costs (in millions):"
    tables[0].rows[1]["end"] = len(other)
    assert match_rows(a, tables, other) is None
    # No figure in common: no counterpart however similar the words.
    text, tables = _ir_table()
    tables[0].rows[1]["cells"] = [_cell("$194", 194e6), _cell("$199", 199e6)]
    assert match_rows(a, tables, text) is None


def test_a_shared_topic_is_not_a_counterpart():
    """Apple rewrote Item 7A in FY2023; unrelated term-debt sentences were paired on subject, type and section alone."""
    from app.engine.run import _weak

    al = lambda dense, ambiguous=False, identical=False, **kw: SimpleNamespace(identical=identical, ambiguous=ambiguous, components={"dense": dense, **kw})
    assert _weak(al(0.563, ambiguous=True))            # "Gains and losses on term debt are offset..." vs "Increases in interest rates will..."
    assert _weak(al(0.715, ambiguous=True))            # interest rate swaps vs exposure to U.S. interest rates
    assert _weak(al(0.666))                            # fixed-rate notes vs the sensitivity table caption
    assert not _weak(al(0.727))                        # "Interest expense decreased..." vs "Interest expense increased...": a true pair
    assert not _weak(al(0.748))                        # cash used in financing, consecutive years: a true pair
    assert not _weak(al(0.85, ambiguous=True))         # truly ambiguous between close statements: insufficient evidence stays
    assert not _weak(al(0.1, identical=True))
    assert not _weak(al(0.0, dense_missing=True))


def test_a_statement_reworded_into_a_table_footnote_is_found_in_the_text():
    from app.alignment.textsearch import SentenceIndex

    fy22 = ("The valuation techniques used to measure the fair value of the Company\u2019s debt instruments and all other financial "
            "instruments, which generally have counterparties with high credit ratings, are based on quoted market prices or "
            "model-driven valuations using significant inputs derived from or corroborated by observable market data.")
    fy23 = ("Total marketable securities | $167,808 | $120,805\n\n(1)The valuation techniques used to measure the fair values of the "
            "Company\u2019s Level 2 financial instruments, which generally have counterparties with high credit ratings, are based on "
            "quoted market prices or model-driven valuations using significant inputs derived from or corroborated by observable "
            "market data.\n\n(2)As of September 30, 2023 and September 24, 2022, total marketable securities included $13.8 billion "
            "and $12.7 billion, respectively, that were restricted from general use.")
    m = SentenceIndex(fy23).best(fy22)
    assert m is not None and fy23[m.start:m.end].startswith("(1)The valuation techniques") and m.coverage >= 0.9
    # The same words with a different figure are a changed statement, not the same one.
    ix = SentenceIndex("As of June 30, 2026, we had $4.1 billion of commercial paper issued and outstanding, with a weighted-average interest rate of 4.3%.")
    assert ix.best("As of June 30, 2025, we had $6.7 billion of commercial paper issued and outstanding, with a weighted-average interest rate of 4.3%.") is None
    assert ix.best("As of June 30, 2025, we had $4.1 billion of commercial paper issued and outstanding, with a weighted-average interest rate of 4.3%.") is not None


def test_negated_hedged_or_reversed_wording_is_not_the_same_statement():
    """Spec section 15, similar wording with different meanings: content-word overlap alone would match these."""
    from app.alignment.textsearch import SentenceIndex

    base = "The Company expects to repay the commercial paper program from operating cash flows during the next twelve months."
    for other in (
        "The Company does not expect to repay the commercial paper program from operating cash flows during the next twelve months.",
        "The Company may repay the commercial paper program from operating cash flows during the next twelve months.",
    ):
        assert SentenceIndex(other).best(base) is None, other
        assert SentenceIndex(base).best(other) is None, other
    up = "Interest expense on term debt increased due to higher interest rates on the floating-rate notes outstanding."
    down = "Interest expense on term debt decreased due to lower interest rates on the floating-rate notes outstanding."
    assert SentenceIndex(down).best(up) is None
    assert SentenceIndex(base).best(base) is not None  # the guard does not block the identical sentence


def test_a_negated_statement_is_never_found_in_a_table_row():
    from types import SimpleNamespace

    from app.alignment.tables import match_rows

    text = "Term debt | 9,000 | 8,000"
    table = SimpleNamespace(id=1, start_offset=0, end_offset=26, caption="Term debt outstanding totaled, in millions", column_headers=[], scale=6, currency="USD",
                            rows=[{"label": "Term debt", "row_index": 0, "start": 0, "end": len(text),
                                   "cells": [{"raw": "9,000", "value": 9.0e9, "scale": 6, "tolerance": 5e5, "col": 1},
                                             {"raw": "8,000", "value": 8.0e9, "scale": 6, "tolerance": 5e5, "col": 2}]}])
    num = [{"raw": "$9.0 billion", "value": 9.0e9, "unit_kind": "currency", "currency": "USD", "scale": 9, "tolerance": 5e7, "start": 0, "end": 1}]
    stated = SimpleNamespace(text="Term debt outstanding totaled $9.0 billion.", numbers=num)
    negated = SimpleNamespace(text="Term debt outstanding never totaled $9.0 billion.", numbers=num)  # same words plus "never"
    assert match_rows(stated, [table], text) is not None  # the row does carry the stated figure
    assert match_rows(negated, [table], text) is None
