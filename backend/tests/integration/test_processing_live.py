"""LIVE: real SEC filings processed end to end with structure and provenance preserved."""
from __future__ import annotations

import pytest

from app.models import Filing, FilingSection, FinancialFact, FinancialTable
from app.processing.pipeline import PIPELINE_VERSION, process_document
from app.sec.client import SecClient
from app.sec.ingest import fetch_filing_document, refresh_company

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client(live_settings):
    c = SecClient(live_settings)
    yield c
    c.close()


def _process(session, client, accession):
    f = session.query(Filing).filter(Filing.accession_number == accession).one()
    doc = fetch_filing_document(session, client, f)
    report = process_document(session, f, doc)
    session.commit()
    return f, doc, report


def test_apple_fy2024_structure_and_provenance(session, client):
    refresh_company(session, client, "320193", fy_from=2023)
    session.commit()
    f, doc, report = _process(session, client, "0000320193-24-000123")
    text = doc.canonical_text

    # Sections: all key Items, in order, each starting with its heading.
    secs = session.query(FilingSection).filter_by(document_id=doc.id, pipeline_version=PIPELINE_VERSION).all()
    items = {s.item_code: s for s in secs if s.note_number is None}
    for code in ("1", "1A", "1C", "3", "7", "7A", "8"):
        assert code in items, code
        assert text[items[code].start_offset:items[code].end_offset].lower().startswith(f"item {code.lower()}")
    assert items["1A"].end_offset - items["1A"].start_offset > 40_000
    debt_note = next(s for s in secs if s.note_number == 9)
    assert "debt" in debt_note.title.lower() and debt_note.parent_id == items["8"].id

    # Fiscal year from the document's own DEI.
    assert f.fiscal_year == 2024 and f.fiscal_year_source == "dei" and f.status == "processed"

    # Tables: the term debt summary keeps negatives, scale and both period columns.
    tables = session.query(FinancialTable).filter_by(document_id=doc.id).all()
    debt = None
    for t in tables:
        if any(r["label"] == "Total term debt principal" for r in t.rows):
            debt = t
            break
    assert debt is not None and debt.scale == 6 and debt.currency == "USD"
    rows = {r["label"]: r for r in debt.rows}
    assert [c["value"] for c in rows["Total term debt principal"]["cells"]] == [97_341e6, 106_572e6]
    assert [c["value"] for c in rows["Unamortized premium/(discount) and issuance costs, net"]["cells"]] == [-321e6, -356e6]
    assert [c["period_label"] for c in rows["Total term debt"]["cells"]] == ["2024", "2023"]
    r = rows["Total term debt"]
    assert text[r["start"]:r["end"]].startswith("Total term debt")
    assert debt.section_id == debt_note.id

    # Inline XBRL facts: real decimals, exact spans, prior-year comparatives reported by this filing.
    ltd = session.query(FinancialFact).filter_by(filing_id=f.id, source="inline", concept="us-gaap:LongTermDebt", dims_key="").all()
    by_end = {x.period_end.isoformat(): x for x in ltd}
    assert by_end["2024-09-28"].value_float == 96_662e6 and by_end["2024-09-28"].decimals == -6
    assert by_end["2024-09-28"].tolerance == 500_000
    assert by_end["2023-09-30"].value_float == 105_103e6
    spanned = session.query(FinancialFact).filter(FinancialFact.filing_id == f.id, FinancialFact.start_offset.isnot(None)).all()
    assert len(spanned) > 300
    for fact in spanned[:200]:
        shown = text[fact.start_offset:fact.end_offset].replace(",", "")
        # Figures, dashes (zero) or number words ("two") per the fact's ixt format.
        assert shown and (shown[0].isdigit() or shown in ("\u2014", "-", "\u2013") or shown.isalpha()), shown

    # Idempotent: same version is skipped.
    again = process_document(session, f, doc)
    assert again.get("skipped")


def test_two_years_give_comparable_same_period_facts(session, client):
    """The FY2023 and FY2024 10-Ks both report term debt at 2023-09-30: the basis for restatement checks."""
    refresh_company(session, client, "320193", fy_from=2023)
    session.commit()
    f24, _, _ = _process(session, client, "0000320193-24-000123")
    f23, _, _ = _process(session, client, "0000320193-23-000106")
    def val(filing):
        return session.query(FinancialFact).filter_by(filing_id=filing.id, source="inline", concept="us-gaap:LongTermDebt", dims_key="").filter(
            FinancialFact.period_end == __import__("datetime").date(2023, 9, 30)).one().value_float
    assert val(f23) == val(f24) == 105_103e6
    assert f23.fiscal_year == 2023 and f23.fiscal_year_source == "dei"
