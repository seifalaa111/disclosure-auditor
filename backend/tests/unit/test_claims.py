"""Claim extraction building blocks on real sentence shapes from 10-K filings."""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.claims.extractor import build_claim, classify_modality, find_subject, number_role, text_hash, validate
from app.claims.sentences import split_sentences
from app.claims.temporal import claim_period, respectively_periods

FY, PE = 2024, date(2024, 9, 28)
SEC7 = SimpleNamespace(id=1, item_code="7", confidence=0.95)
SEC1A = SimpleNamespace(id=2, item_code="1A", confidence=0.95)

DEBT = ("As of September 28, 2024, the Company had outstanding fixed-rate notes with varying maturities for an aggregate "
        "principal amount of $97.3 billion (collectively the \u201cNotes\u201d), with $10.9 billion payable within 12 months.")


def _build(text, sec=SEC7, facts=()):
    return build_claim(text, 0, len(text), sec, (0, len(text)), filing_fy=FY, period_end=PE, fact_spans=list(facts))


def test_sentence_splitter_keeps_amounts_and_abbreviations():
    text = ("The Company had $106.6 billion of notes. Net sales in the U.S. grew 3% vs. 2023. "
            "Apple Inc. is located in Cupertino. See Note 9. J. Smith signed the report.")
    sents = [s for _, _, s in split_sentences(text)]
    assert sents == [
        "The Company had $106.6 billion of notes.",
        "Net sales in the U.S. grew 3% vs. 2023.",
        "Apple Inc. is located in Cupertino.",
        "See Note 9.",
        "J. Smith signed the report.",
    ]


def test_sentence_offsets_are_exact():
    text = "  First sentence here.  Second one follows (with a parenthesis).\u201d Third."
    for s, e, sent in split_sentences(text, base=100):
        assert text[s - 100:e - 100] == sent


def test_modality():
    assert classify_modality("If interest rates rise, the Company could incur higher costs.") == "conditional"
    assert classify_modality("The Company expects to repay the notes in 2025.") == "expectation"
    assert classify_modality("The Company will adopt the standard in its fourth quarter of 2025.") == "forward_looking"
    assert classify_modality("The Company estimates the useful life of the assets.") == "estimate"
    assert classify_modality("The Company believes its liquidity is sufficient.") == "opinion"
    assert classify_modality("The Company repaid $9.9 billion of term debt.") == "fact"


def test_period_resolution():
    assert claim_period(DEBT, modality="fact", filing_fy=FY, period_end=PE).end == "2024-09-28"
    never = claim_period("The Company has never experienced a material cybersecurity incident.", modality="fact", filing_fy=FY, period_end=PE)
    assert never.kind == "spanning"
    fut = claim_period("The Company expects capital expenditures to increase.", modality="expectation", filing_fy=FY, period_end=PE)
    assert fut.kind == "future" and fut.fiscal_year == 2025
    prior = claim_period("Gross margin was lower in the prior year.", modality="fact", filing_fy=FY, period_end=PE)
    assert prior.fiscal_year == 2023


def test_respectively_lists():
    dates = respectively_periods("As of September 28, 2024 and September 30, 2023, the Company had $10.0 billion and $6.0 billion of commercial paper outstanding, respectively.", filing_fy=FY, period_end=PE)
    assert [r.end for r in dates] == ["2024-09-28", "2023-09-30"]
    years = respectively_periods("Lease costs were $13.8 billion, $13.9 billion and $14.9 billion for 2024, 2023 and 2022, respectively.", filing_fy=FY, period_end=PE)
    assert [r.fiscal_year for r in years] == [2024, 2023, 2022]
    assert respectively_periods("Lease costs were $13.8 billion for 2024.", filing_fy=FY, period_end=PE) == []


def test_debt_claim_fields():
    d = _build(DEBT)
    assert d.claim_type == "debt_liability" and d.modality == "fact" and d.subject == "term debt principal"
    assert [n["value"] for n in d.numbers] == [97.3e9, 10.9e9]
    assert d.numbers[0]["basis"] == "principal" and d.numbers[0]["period"]["end"] == "2024-09-28"
    assert d.numbers[0]["tolerance"] == 0.05e9 and d.numbers[0]["role"] == "level"
    assert "fixed-rate notes" in d.scope["instruments"] and "principal" in d.scope["basis"]
    assert validate(d, DEBT) == []


def test_respectively_numbers_get_their_own_period():
    t = "As of September 28, 2024 and September 30, 2023, the Company had $10.0 billion and $6.0 billion of commercial paper outstanding, respectively."
    d = _build(t)
    assert [n["period"]["end"] for n in d.numbers] == ["2024-09-28", "2023-09-30"]


def test_xbrl_link_sets_authoritative_period():
    t = "The Company repaid $9.9 billion of term debt during the year."
    s = t.index("9.9")
    d = _build(t, facts=[(77, s, s + 3, date(2023, 10, 1), date(2024, 9, 28))])
    n = d.numbers[0]
    assert n["fact_id"] == 77 and n["period"] == {"kind": "duration", "start": "2023-10-01", "end": "2024-09-28", "resolved_from": "xbrl"}


def test_both_years_is_ambiguous():
    d = _build("Lease costs associated with fixed payments on operating leases were $2.0 billion for both 2024 and 2023.")
    assert d.numbers[0]["period"]["resolved_from"] == "ambiguous"


def test_change_vs_level():
    t = "Revenue increased $33.2 billion or 16% to $245.1 billion."
    roles = [number_role(t, t.index(x)) for x in ("33.2", "16%", "245.1")]
    assert roles == ["change", "change", "level"]


def test_risk_and_spanning_claims():
    r = _build("The Company is exposed to credit risk and fluctuations in the values of its investment portfolio.", sec=SEC1A)
    assert r.claim_type == "risk_disclosure" and r.subject.startswith("credit risk")
    n = _build("To date, the Company has not experienced any material cybersecurity incident that has adversely affected its operations.", sec=SEC1A)
    assert n.period["kind"] == "spanning" and n.subject == "cybersecurity incidents"


def test_boilerplate_and_fragments_are_skipped():
    assert _build("The information required by this Item is incorporated herein by reference to the 2025 Proxy Statement.") is None
    assert _build("None.") is None
    assert _build("This section should be read in conjunction with the consolidated financial statements and notes.") is None


def test_validation_rejects_offset_drift():
    d = _build(DEBT)
    assert validate(d, "X" + DEBT) != []


def test_subject_strips_discourse_prefixes():
    assert find_subject("For example, the Company relies on single-source suppliers for certain components.")[0] == "supply chain"
    subj, lex = find_subject("Certain competitors have greater resources.")
    assert subj == "certain competitors" and not lex


def test_text_hash_is_whitespace_and_case_insensitive():
    assert text_hash("The  Company had\n$1 billion.") == text_hash("the company had $1 billion.")


def test_month_year_dates_and_scheduled_future_events():
    from datetime import date

    from app.claims.temporal import claim_period

    end = date(2023, 12, 31)
    past = claim_period("In August 2023 the Court denied an application by the plaintiff.", modality="fact", filing_fy=2023, period_end=end)
    assert past.kind == "point" and past.end == "2023-08-31"
    after = claim_period("In January 2024, the court granted the motion to dismiss.", modality="fact", filing_fy=2023, period_end=end)
    assert after.kind == "point" and after.end == "2024-01-31"  # subsequent event, already happened at filing
    sched = claim_period("An appeals court is scheduled in August 2024 to hear separate appeals.", modality="fact", filing_fy=2023, period_end=end)
    assert sched.kind == "future" and sched.end == "2024-08-31"
