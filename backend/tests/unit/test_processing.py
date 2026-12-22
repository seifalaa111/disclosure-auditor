"""Document processing on small synthetic HTML (structure of real EDGAR inline XBRL)."""
from __future__ import annotations

from app.processing.html import parse_document
from app.processing.numbers import find_amounts, parse_cell, scale_from_caption, values_consistent
from app.processing.sections import detect_sections
from app.processing.tables import merge_row_cells, structure_table

IX_DOC = b"""<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
 xmlns:us-gaap="http://fasb.org/us-gaap/2024" xmlns:dei="http://xbrl.sec.gov/dei/2024" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
<head><title>t</title><style>.x{}</style></head><body>
<div style="display:none"><ix:header><ix:hidden>
<ix:nonNumeric name="dei:DocumentFiscalYearFocus" contextRef="c1">2024</ix:nonNumeric>
<ix:nonNumeric name="dei:DocumentFiscalPeriodFocus" contextRef="c1">FY</ix:nonNumeric>
</ix:hidden><ix:resources>
<xbrli:context id="c1"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2024-09-28</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c0"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2023-09-30</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="d1"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000320193</xbrli:identifier><xbrli:segment><xbrldi:explicitMember dimension="us-gaap:DebtInstrumentAxis">aapl:NotesMember</xbrldi:explicitMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:startDate>2023-10-01</xbrli:startDate><xbrli:endDate>2024-09-28</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
</ix:resources></ix:header></div>
<div><span style="font-weight:700">Item 1A. Risk Factors</span></div>
<div><span>The Company may be adversely affected by changes in interest rates.</span></div>
<div><span style="font-weight:700">Item 7. Management's Discussion and Analysis</span></div>
<div><span>As of September 28, 2024, the Company had an aggregate principal amount of $<ix:nonFraction name="us-gaap:DebtInstrumentCarryingAmount" contextRef="c1" unitRef="usd" decimals="-8" scale="9" format="ixt:num-dot-decimal">97.3</ix:nonFraction> billion.</span></div>
<div>Apple Inc. | 2024 Form 10-K | 21</div>
<table>
<tr><td></td><td colspan="3">2024</td><td colspan="3">2023</td></tr>
<tr><td>Repayments of term debt</td><td>$</td><td>(<ix:nonFraction name="us-gaap:RepaymentsOfLongTermDebt" contextRef="d1" unitRef="usd" decimals="-6" scale="6" sign="-">9,958</ix:nonFraction></td><td>)</td><td>$</td><td>(11,151</td><td>)</td></tr>
<tr><td>Proceeds from issuance of term debt, net</td><td></td><td><ix:nonFraction name="us-gaap:ProceedsFromIssuanceOfLongTermDebt" contextRef="d1" unitRef="usd" decimals="-6" scale="6" format="ixt:fixed-zero">\xe2\x80\x94</ix:nonFraction></td><td></td><td></td><td>5,228</td><td></td></tr>
</table>
<div><span style="font-weight:700">Item 8. Financial Statements and Supplementary Data</span></div>
<div><span style="font-weight:700">Note 9 \xe2\x80\x93 Debt</span></div>
<div><span>The Company issues unsecured short-term promissory notes pursuant to a commercial paper program and has term debt outstanding.</span></div>
<script>alert('x')</script>
</body></html>"""


def test_inline_document_canonical_text_and_facts():
    doc = parse_document(IX_DOC)
    assert doc.is_inline
    assert doc.dei["DocumentFiscalYearFocus"] == "2024"
    assert "alert" not in doc.canonical_text and "iso4217" not in doc.canonical_text
    facts = {f.concept: f for f in doc.facts}
    carrying = facts["us-gaap:DebtInstrumentCarryingAmount"]
    assert float(carrying.value) == 97.3e9 and carrying.decimals == -8 and carrying.tolerance == 5e7
    assert doc.canonical_text[carrying.start:carrying.end] == "97.3"
    rep = facts["us-gaap:RepaymentsOfLongTermDebt"]
    assert float(rep.value) == -9.958e9 and rep.sign_negated  # displayed (9,958) with sign="-"
    assert rep.dimensions == {"us-gaap:DebtInstrumentAxis": "aapl:NotesMember"} and rep.period_start is not None
    assert doc.canonical_text[rep.start:rep.end] == "9,958"
    assert float(facts["us-gaap:ProceedsFromIssuanceOfLongTermDebt"].value) == 0  # dash = zero
    furniture = [b for b in doc.blocks if b.kind == "furniture"]
    assert furniture and "Form 10-K" in furniture[0].text


def test_offsets_round_trip_for_every_block():
    doc = parse_document(IX_DOC)
    for b in doc.blocks:
        assert doc.canonical_text[b.start:b.end] == b.text


def test_table_cells_are_merged_and_aligned():
    doc = parse_document(IX_DOC)
    table = next(b for b in doc.blocks if b.kind == "table")
    assert "Repayments of term debt | $(9,958) | $(11,151)" in table.text
    st = structure_table(table.table["rows"], "Consolidated Statements of Cash Flows (In millions)")
    assert st["scale"] == 6 and st["currency"] == "USD"
    row = next(r for r in st["rows"] if r["label"].startswith("Repayments"))
    assert [c["value"] for c in row["cells"]] == [-9.958e9, -11.151e9]
    assert [c["period_label"] for c in row["cells"]] == ["2024", "2023"]
    proceeds = next(r for r in st["rows"] if r["label"].startswith("Proceeds"))
    assert proceeds["cells"][0]["nil_dash"] and proceeds["cells"][0]["value"] == 0


def test_sections_and_notes():
    doc = parse_document(IX_DOC)
    secs, rep = detect_sections(doc.blocks, len(doc.canonical_text))
    items = [s.item_code for s in secs if s.note_number is None]
    assert items == ["1A", "7", "8"]
    note = next(s for s in secs if s.note_number == 9)
    assert "Debt" in note.title and note.parent_index is not None
    assert set(rep["missing"]) == {"1", "7A"}


def test_toc_entries_are_not_sections():
    html = b"""<html><body>
    <table><tr><td>Item 1A.</td><td>Risk Factors</td><td>5</td></tr><tr><td>Item 7.</td><td>MD&amp;A</td><td>20</td></tr></table>
    <div><b>Item 1A. Risk Factors</b></div><div>""" + b"Risk text. " * 200 + b"""</div>
    <div><b>Item 7. Management's Discussion and Analysis</b></div><div>""" + b"MD&amp;A text. " * 200 + b"""</div>
    </body></html>"""
    doc = parse_document(html)
    secs, _ = detect_sections(doc.blocks, len(doc.canonical_text))
    starts = {s.item_code: s.start for s in secs}
    toc = next(b for b in doc.blocks if b.kind == "table")
    assert starts["1A"] > toc.end and starts["7"] > starts["1A"]


def test_cross_reference_mentions_are_not_headings():
    html = b"<html><body><div><b>Item 1A. Risk Factors</b></div><div>" + b"x " * 300 + b"</div><div>Item 7 of this Form 10-K describes liquidity.</div><div>" + b"y " * 300 + b"</div></body></html>"
    doc = parse_document(html)
    secs, _ = detect_sections(doc.blocks, len(doc.canonical_text))
    assert [s.item_code for s in secs] == ["1A"]


def test_numbers_prose():
    a = find_amounts("an aggregate principal amount of $106.6 billion, with $9.9 billion payable within 12 months")
    assert a[0].value == 106.6e9 and a[0].currency == "USD" and a[0].tolerance == 0.05e9
    assert a[1].value == 9.9e9
    assert a[2].unit_kind == "count" and a[2].value == 12
    p = find_amounts("gross margin was 46.2% compared to 44.1 percent; rates rose 25 basis points")
    assert [x.unit_kind for x in p] == ["percent", "percent", "basis_points"]
    n = find_amounts("a net loss of $(1.2) million in fiscal 2023")
    assert n[0].negative and n[0].value == -1.2e6
    assert n[1].unit_kind == "year"
    e = find_amounts("debt of EUR 500 million")
    assert e[0].currency == "EUR" and e[0].value == 500e6


def test_numbers_cells_and_tolerance():
    assert parse_cell("(1,113)", scale=6)["value"] == -1.113e9
    assert parse_cell("12.5%", scale=6)["value"] == 12.5 and parse_cell("12.5%")["percent"]
    assert parse_cell("\u2014")["nil_dash"]
    assert parse_cell("Total") is None
    assert scale_from_caption("(In millions, except per-share amounts)") == 6
    assert scale_from_caption("(in thousands)") == 3
    # 97.3 billion written with one decimal matches 97,341 million; 96.0 would not.
    assert values_consistent(97.3e9, 97.341e9, 0.05e9, 0.5e6)
    assert not values_consistent(96.0e9, 97.341e9, 0.05e9, 0.5e6)


def test_merge_row_cells_keeps_mark_offsets():
    cells = [
        {"text": "Total", "col": 0, "span": 1, "marks": []},
        {"text": "$", "col": 1, "span": 1, "marks": []},
        {"text": "106,572", "col": 2, "span": 1, "marks": [(0, 0, 7)]},
        {"text": "", "col": 3, "span": 1, "marks": []},
        {"text": "(", "col": 4, "span": 1, "marks": []},
        {"text": "356", "col": 5, "span": 1, "marks": [(1, 0, 3)]},
        {"text": ")", "col": 6, "span": 1, "marks": []},
    ]
    out = merge_row_cells(cells)
    assert [c["text"] for c in out] == ["Total", "$106,572", "(356)"]
    assert out[1]["marks"] == [(0, 1, 8)] and out[2]["marks"] == [(1, 1, 4)]
    assert out[1]["col"] == 2


def test_reprocessing_an_already_parsed_document_ends_processed(session, monkeypatch):
    """Regression (2026-12-22): re-processing a filing whose document was already parsed with this pipeline version
    (e.g. for a newer claim extractor) returned early and left the filing in "processing" for good."""
    from datetime import date as _date

    from app.jobs import handlers
    from app.models import Company, Filing, FilingDocument, IngestionJob
    from app.processing.pipeline import PIPELINE_VERSION

    monkeypatch.setattr(handlers, "POST_PROCESS_HOOKS", [])
    co = Company(cik="0000000046", name="Reprocess Co")
    session.add(co)
    session.flush()
    f = Filing(company_id=co.id, accession_number="0000000046-24-000001", form="10-K", filing_date=_date(2024, 11, 1),
               index_url="https://www.sec.gov/x", status="queued")
    session.add(f)
    session.flush()
    doc = FilingDocument(filing_id=f.id, url="https://www.sec.gov/x.htm", processed_version=PIPELINE_VERSION)
    session.add(doc)
    session.flush()
    job = IngestionJob(kind="process_filing", dedupe_key="process:x", payload={"filing_id": f.id, "document_id": doc.id})
    session.add(job)
    session.commit()
    report = handlers.process_filing(session, job)
    assert report.get("skipped") is True
    assert session.get(Filing, f.id).status == "processed"
