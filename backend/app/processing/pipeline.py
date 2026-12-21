"""Document processing pipeline: parse, segment, extract tables and inline XBRL facts, persist.

Idempotent per (document, PIPELINE_VERSION): re-running the same version does nothing
unless forced; a new version writes new rows and leaves earlier ones in place.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..logging_setup import log
from ..models import FilingDocument, FilingSection, Filing, FinancialFact, FinancialTable
from .html import ParsedDocument, parse_document
from .sections import detect_sections
from .tables import structure_table

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "p1"
FACT_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT"}
FOOTNOTE_PARA_RE = re.compile(r"^\((\d{1,2}|[a-z])\)\s+\S|^\*\s+\S")


def load_content(doc: FilingDocument) -> bytes:
    if not doc.cache_path or not Path(doc.cache_path).exists():
        raise FileNotFoundError(f"Cached document missing for {doc.url}; fetch the filing again")
    return Path(doc.cache_path).read_bytes()


def _dims_key(d: dict[str, str]) -> str:
    return "|".join(f"{k}={v}" for k, v in sorted(d.items()))


def _store_sections(session: Session, doc: FilingDocument, parsed: ParsedDocument, form: str) -> tuple[list[FilingSection], dict]:
    detected, report = detect_sections(parsed.blocks, len(parsed.canonical_text), form=form)
    rows: list[FilingSection] = []
    for i, d in enumerate(detected):
        row = FilingSection(
            document_id=doc.id,
            pipeline_version=PIPELINE_VERSION,
            item_code=d.item_code,
            note_number=d.note_number,
            title=d.title,
            start_offset=d.start,
            end_offset=d.end,
            detection_method=d.method,
            confidence=d.confidence,
            ordinal=i,
        )
        session.add(row)
        rows.append(row)
    session.flush()
    for d, row in zip(detected, rows):
        if d.parent_index is not None:
            row.parent_id = rows[d.parent_index].id
    session.flush()
    return rows, report


def containing_section(sections: list[FilingSection], offset: int) -> FilingSection | None:
    """Most specific (shortest) section covering the offset."""
    best = None
    for s in sections:
        if s.start_offset <= offset < s.end_offset and (best is None or (s.end_offset - s.start_offset) < (best.end_offset - best.start_offset)):
            best = s
    return best


def _store_tables(session: Session, doc: FilingDocument, parsed: ParsedDocument, sections: list[FilingSection]) -> int:
    blocks = parsed.blocks
    n = 0
    for i, b in enumerate(blocks):
        if b.kind != "table" or not b.table:
            continue
        rows = b.table["rows"]
        numeric_rows = sum(1 for r in rows for c in r[1:] if re.search(r"\d", c["text"]))
        if numeric_rows < 2:
            continue  # layout tables (headings, TOC lines) are not financial tables
        before = [x.text for x in blocks[max(0, i - 3):i] if x.kind == "paragraph"]
        after = []
        for x in blocks[i + 1:i + 6]:
            if x.kind == "paragraph" and FOOTNOTE_PARA_RE.match(x.text):
                after.append(x.text)
            elif x.kind != "furniture":
                break
        st = structure_table(rows, " ".join(before), after)
        # Attach absolute offsets of each row for evidence highlighting.
        for r in st["rows"]:
            ri = r["row_index"]
            if ri < len(b.table["row_offsets"]):
                r["start"], r["end"] = b.table["row_offsets"][ri]
        sec = containing_section(sections, b.start)
        session.add(
            FinancialTable(
                document_id=doc.id,
                section_id=sec.id if sec else None,
                pipeline_version=PIPELINE_VERSION,
                ordinal=n,
                start_offset=b.start,
                end_offset=b.end,
                caption=st["caption"] or (before[-1][:300] if before else None),
                unit_text=st["unit_text"],
                scale=st["scale"],
                currency=st["currency"],
                column_headers=st["column_headers"],
                rows=st["rows"],
                footnotes=st["footnotes"],
            )
        )
        n += 1
    session.flush()
    return n


def _store_inline_facts(session: Session, filing: Filing, doc: FilingDocument, parsed: ParsedDocument) -> int:
    if filing.form not in FACT_FORMS or not parsed.facts:
        return 0
    best: dict[tuple, object] = {}
    counts: dict[tuple, int] = {}
    for f in parsed.facts:
        if f.period_end is None or f.unit is None:
            continue
        key = (f.concept, f.unit, f.period_start, f.period_end, f.dims_key)
        counts[key] = counts.get(key, 0) + 1
        cur = best.get(key)
        # Keep the most precise occurrence (INF beats any decimals); prefer one with a visible span.
        def rank(x):
            return (999 if x.decimals is None else x.decimals, x.start is not None)
        if cur is None or rank(f) > rank(cur):
            best[key] = f
    existing = set(
        session.execute(
            select(FinancialFact.concept, FinancialFact.unit, FinancialFact.period_start, FinancialFact.period_end, FinancialFact.dims_key)
            .where(FinancialFact.filing_id == filing.id, FinancialFact.source == "inline")
        ).all()
    )
    n = 0
    for key, f in best.items():
        if key in existing:
            continue
        session.add(
            FinancialFact(
                company_id=filing.company_id,
                filing_id=filing.id,
                document_id=doc.id,
                source="inline",
                concept=f.concept,
                unit=f.unit,
                value=str(f.value),
                value_float=float(f.value),
                decimals=f.decimals,
                tolerance=f.tolerance,
                tolerance_inferred=False,
                period_start=f.period_start,
                period_end=f.period_end,
                dims_key=f.dims_key,
                dimensions=f.dimensions,
                context_ref=f.context_ref,
                start_offset=f.start,
                end_offset=f.end,
                occurrences=counts[key],
                sign_negated=f.sign_negated,
                scale_attr=f.scale,
                fiscal_year=filing.fiscal_year,
                fiscal_period=filing.fiscal_period,
                form=filing.form,
                filed=filing.filing_date,
            )
        )
        n += 1
    session.flush()
    return n


def _apply_dei(filing: Filing, dei: dict[str, str]) -> None:
    fy = dei.get("DocumentFiscalYearFocus", "").strip()
    if re.fullmatch(r"(19|20)\d\d", fy):
        filing.fiscal_year = int(fy)
        filing.fiscal_year_source = "dei"
    fp = dei.get("DocumentFiscalPeriodFocus", "").strip().upper()
    if fp in {"FY", "Q1", "Q2", "Q3", "Q4"}:
        filing.fiscal_period = fp


def process_document(session: Session, filing: Filing, doc: FilingDocument, *, force: bool = False) -> dict:
    if doc.processed_version == PIPELINE_VERSION and not force:
        return {"skipped": True, "reason": f"already processed with {PIPELINE_VERSION}"}
    if force and doc.processed_version == PIPELINE_VERSION:
        # Same version re-run: replace this version's derived rows (other versions untouched).
        session.execute(delete(FinancialTable).where(FinancialTable.document_id == doc.id, FinancialTable.pipeline_version == PIPELINE_VERSION))
        session.execute(delete(FilingSection).where(FilingSection.document_id == doc.id, FilingSection.pipeline_version == PIPELINE_VERSION))
        session.flush()
    t0 = datetime.now(timezone.utc)
    parsed = parse_document(load_content(doc))
    doc.canonical_text = parsed.canonical_text
    _apply_dei(filing, parsed.dei)
    sections, sec_report = _store_sections(session, doc, parsed, filing.form)
    n_tables = _store_tables(session, doc, parsed, sections)
    n_facts = _store_inline_facts(session, filing, doc, parsed)
    report = {
        "pipeline_version": PIPELINE_VERSION,
        "inline_xbrl": parsed.is_inline,
        "chars": len(parsed.canonical_text),
        "blocks": len(parsed.blocks),
        "sections": sec_report,
        "tables": n_tables,
        "inline_facts_stored": n_facts,
        "inline_facts_seen": len(parsed.facts),
        "facts_with_span": sum(1 for f in parsed.facts if f.start is not None),
        "dei": {k: parsed.dei.get(k) for k in ("DocumentFiscalYearFocus", "DocumentFiscalPeriodFocus", "DocumentPeriodEndDate", "DocumentType")},
        "warnings": parsed.warnings,
        "seconds": round((datetime.now(timezone.utc) - t0).total_seconds(), 2),
    }
    doc.processing_report = report
    doc.processed_version = PIPELINE_VERSION
    doc.processed_at = datetime.now(timezone.utc)
    filing.status = "processed"
    filing.processed_at = doc.processed_at
    session.flush()
    log(logger, logging.INFO, "document processed", accession=filing.accession_number, **{k: v for k, v in report.items() if k != "sections"})
    return report
