"""A statement can move into a table between years.

Apple's FY2022 10-K says in a sentence that a 100 basis point rise in rates "would cause interest expense ... to increase by
$201 million"; the FY2023 10-K gives the same sensitivity as a table row, "Term debt | 100 basis points, all tenors |
Increase in annual interest expense | $194 | $201". Sentence claims alone find no counterpart and the statement would be
reported as an omission. Before an omission or a new disclosure is raised, this looks for a table row in the other filing
that carries one of the statement's figures and shares its subject words. Deterministic: figures must agree within the
stated precision, and the row's words (with the table caption) must cover most of the statement's content words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Claim, FilingDocument, FinancialTable

# Words that carry no subject: function words, report boilerplate, scale words, months.
STOP = {
    "would", "could", "should", "respectively", "million", "millions", "billion", "billions", "thousand", "thousands",
    "which", "their", "there", "these", "those", "with", "from", "that", "this", "have", "been", "were", "also", "such",
    "other", "company", "companys", "including", "approximately", "during", "under", "into", "than", "more", "less",
    "january", "february", "march", "april", "june", "july", "august", "september", "october", "november", "december",
    "year", "years", "fiscal", "ended", "dollars", "table", "following", "sets", "forth", "amount", "amounts", "total",
}
MIN_COVERAGE = 0.5  # share of the statement's content words found in the row, its caption and headers
MIN_WORDS = 4       # statements with fewer content words are too generic to place in a table


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]{4,}", text.lower().replace("\u2019", "").replace("'", "")) if w not in STOP}


@dataclass
class TableMatch:
    table_id: int
    row_index: int
    label: str
    start: int
    end: int
    figure: str       # the statement's figure that the row carries
    cell: str         # the row's cell that carries it
    coverage: float   # share of the statement's content words in the row, caption and headers

    def as_dict(self) -> dict:
        return {"table_id": self.table_id, "row_index": self.row_index, "label": self.label, "start": self.start,
                "end": self.end, "figure": self.figure, "cell": self.cell, "coverage": round(self.coverage, 3)}


def _figures(claim: Claim) -> list[dict]:
    """Figures specific enough to identify a row: amounts and percentages, not years, basis points or bare counts."""
    out = []
    for n in claim.numbers or []:
        v = n.get("value")
        if v is None or n.get("unit_kind") not in ("currency", "percent"):
            continue
        if n.get("unit_kind") == "currency" and abs(v) < 1000:
            continue  # "$5" style amounts are not distinctive
        out.append(n)
    return out


def _same(n: dict, cell: dict) -> bool:
    cv = cell.get("value")
    if cv is None or cell.get("nil_dash"):
        return False
    if n.get("unit_kind") == "percent":
        return bool(cell.get("percent")) and abs(abs(cv) - abs(n["value"])) <= 0.005 + 1e-9
    if cell.get("percent"):
        return False
    tol = max(n.get("tolerance") or 0.0, cell.get("tolerance") or 0.0, 0.5)
    return abs(abs(cv) - abs(n["value"])) <= tol


def match_rows(claim: Claim, tables, text: str) -> TableMatch | None:
    """The best row among `tables` that carries one of the claim's figures and covers its subject words, if any."""
    figs = _figures(claim)
    cw = words(claim.text)
    if not figs or len(cw) < MIN_WORDS:
        return None
    from .textsearch import NEGATION_RE

    if NEGATION_RE.search(claim.text):
        return None  # a table row cannot say "not": a negated statement is never found in one
    best: TableMatch | None = None
    for t in tables:
        frame = words(t.caption or "") | words(" ".join(str(h) for h in (t.column_headers or [])))
        for r in t.rows or []:
            hits = [(n, c) for c in r.get("cells", []) for n in figs if _same(n, c)]
            if not hits:
                continue
            label = r.get("label") or ""
            lw = words(label)
            if lw and not lw & cw:
                continue  # the row is about something else that happens to share a figure
            start, end = r.get("start"), r.get("end")
            row_text = text[start:end] if isinstance(start, int) and isinstance(end, int) and end > start else label
            cov = len(cw & (words(row_text) | frame)) / len(cw)
            if cov < MIN_COVERAGE:
                continue
            n, c = hits[0]
            if best is None or cov > best.coverage:
                best = TableMatch(t.id, r.get("row_index", 0), label, start if isinstance(start, int) else t.start_offset,
                                  end if isinstance(end, int) else t.end_offset, n.get("raw", ""), c.get("raw", ""), cov)
    return best


def find_table_counterpart(session: Session, doc: FilingDocument, claim: Claim, table_version: str) -> TableMatch | None:
    """match_rows over every table of `doc` parsed by the current table pipeline."""
    if not _figures(claim):
        return None
    tables = session.scalars(select(FinancialTable).where(FinancialTable.document_id == doc.id,
                                                          FinancialTable.pipeline_version == table_version)).all()
    return match_rows(claim, tables, doc.canonical_text or "")
