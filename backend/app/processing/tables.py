"""Financial table normalization.

EDGAR HTML tables split one figure across several cells: "$" | "106,572" or
"(" | "356" | ")" or "12.5" | "%". merge_row_cells() rebuilds logical cells while
keeping the grid column of each figure, so values can be mapped to the period
column headers. structure_table() then identifies header rows, the row label,
units, scale, currency and footnotes.
"""
from __future__ import annotations

import re

from .numbers import currency_from_text, parse_cell, scale_from_caption

PREFIX_TOKENS = {"$", "(", "($", "$(", "US$", "€", "£", "¥"}
SUFFIX_TOKENS = {")", "%", ")%", "%)", "pts", "bps"}
YEAR_RE = re.compile(r"\b(19|20)\d\d\b")
FOOTNOTE_MARK_RE = re.compile(r"\s*\((\d{1,2}|[a-z])\)$")


def merge_row_cells(cells: list[dict]) -> list[dict]:
    """Merge prefix/suffix fragments into neighbouring figure cells. Empty cells are dropped."""
    out: list[dict] = []
    pending_prefix: dict | None = None
    for c in cells:
        t = c["text"].strip()
        if not t:
            continue
        if t in PREFIX_TOKENS:
            pending_prefix = {"text": t, "col": c["col"], "marks": list(c["marks"]), "span": c["span"], "bold": c.get("bold")}
            continue
        if t in SUFFIX_TOKENS and out:
            prev = out[-1]
            prev["text"] = prev["text"] + t
            continue
        cell = {"text": t, "col": c["col"], "span": c["span"], "marks": list(c["marks"]), "bold": c.get("bold")}
        if pending_prefix is not None:
            pre = pending_prefix["text"]
            joiner = "" if pre.endswith("(") or pre in ("$", "US$", "€", "£", "¥") else " "
            shift = len(pre) + len(joiner)
            cell["marks"] = [(i, s + shift, e + shift) for i, s, e in cell["marks"]]
            cell["text"] = pre + joiner + t
            pending_prefix = None
        out.append(cell)
    if pending_prefix is not None:
        out.append(pending_prefix)
    return out


def _is_numeric(text: str) -> bool:
    return parse_cell(text) is not None


def structure_table(rows: list[list[dict]], context_before: str = "", footnote_after: list[str] | None = None) -> dict:
    """Return {caption, unit_text, scale, currency, column_headers, rows, footnotes}."""
    header_rows: list[list[dict]] = []
    body_start = 0
    for i, row in enumerate(rows):
        first = row[0] if row else None
        has_label = first is not None and first["col"] == 0 and not _is_numeric(first["text"]) and not YEAR_RE.fullmatch(first["text"].strip())
        numeric_cells = [c for c in row[1:] if _is_numeric(c["text"])] if has_label else []
        if has_label and numeric_cells:
            body_start = i
            break
        header_rows.append(row)
    else:
        body_start = len(rows)

    all_text = " ".join(c["text"] for r in rows for c in r)
    unit_source = " ".join([context_before[-300:], " ".join(c["text"] for r in header_rows for c in r)])
    scale = scale_from_caption(unit_source)
    if scale is None:
        scale = scale_from_caption(all_text) or 0
    currency = currency_from_text(all_text) or currency_from_text(unit_source)
    unit_match = re.search(r"\((?:[^()]*\b(?:in|amounts in)\s+(?:thousands|millions|billions)[^()]*)\)", unit_source, re.I)
    unit_text = unit_match.group(0) if unit_match else None

    # Column headers by grid position: header cells span [col, col+span).
    col_headers: dict[int, list[str]] = {}
    for hr in header_rows:
        for c in hr:
            if c["col"] == 0 and len(hr) > 1 and not YEAR_RE.search(c["text"]):
                continue
            for k in range(c["col"], c["col"] + max(1, c["span"])):
                col_headers.setdefault(k, []).append(c["text"])

    def header_for(col: int) -> str | None:
        # Figures sit one or two grid columns right of the "$" cell; search near columns too.
        for k in (col, col - 1, col + 1, col - 2):
            if k in col_headers:
                return " ".join(col_headers[k])
        return None

    out_rows = []
    caption = None
    if header_rows and len(header_rows[0]) == 1 and not _is_numeric(header_rows[0][0]["text"]):
        caption = header_rows[0][0]["text"]
    for r_index, row in enumerate(rows[body_start:], start=body_start):
        if not row:
            continue
        label = row[0]["text"] if not _is_numeric(row[0]["text"]) else ""
        footnote_refs = []
        m = FOOTNOTE_MARK_RE.search(label)
        if m:
            footnote_refs.append(m.group(1))
        cells = []
        for c in row[1:] if label else row:
            parsed = parse_cell(c["text"], scale=scale, currency=currency)
            if parsed is None:
                continue
            hdr = header_for(c["col"])
            period = None
            if hdr:
                ym = YEAR_RE.findall(hdr)
                period = YEAR_RE.search(hdr).group(0) if ym else None
            cells.append({**parsed, "col": c["col"], "header": hdr, "period_label": period, "marks": c["marks"]})
        out_rows.append({"row_index": r_index, "label": label, "cells": cells, "footnote_refs": footnote_refs,
                         "is_total": label.lower().startswith("total")})
    headers = [{"col": k, "text": " ".join(v)} for k, v in sorted(col_headers.items())]
    # Collapse duplicate header texts produced by colspans.
    seen, dedup = set(), []
    for h in headers:
        if h["text"] not in seen:
            dedup.append(h)
            seen.add(h["text"])
    return {
        "caption": caption,
        "unit_text": unit_text,
        "scale": scale,
        "currency": currency,
        "column_headers": dedup,
        "rows": out_rows,
        "footnotes": [f for f in (footnote_after or []) if f],
    }
