"""Filing HTML -> canonical text, ordered blocks with offsets, tables and inline XBRL facts.

Canonical text is the concatenation of block texts separated by a blank line. Every
block, sentence, table row and XBRL fact span is an offset range into that text, so the
original wording can always be re-sliced and verified.

Removed before text extraction: the inline XBRL header (after its contexts and units are
read), scripts, styles, and elements hidden with display:none.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from lxml import etree, html as lhtml

from .numbers import DASH_RE

IX_NS = "http://www.xbrl.org/2013/inlineXBRL"
XBRLI_NS = "http://www.xbrl.org/2003/instance"
XBRLDI_NS = "http://xbrl.org/2006/xbrldi"

BLOCK_TAGS = {
    "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "table", "tr", "center",
    "blockquote", "section", "article", "body", "dl", "dt", "dd", "pre", "hr", "header", "footer",
}
SKIP_TAGS = {"script", "style", "head", "title", "meta", "link", "noscript"}
WS_RE = re.compile(r"[\s\u00a0\u2009\u200b\u202f]+")
PAGE_FURNITURE_RE = re.compile(
    r"^(?:.{0,80}\|\s*)?(?:\d{4}\s+)?form\s+10-[kq]\s*\|\s*\d{1,3}$|^(?:page\s+)?\d{1,3}$|^table of contents$",
    re.I,
)


def local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return etree.QName(tag).localname.lower() if tag.startswith("{") else tag.lower()


@dataclass
class InlineFact:
    concept: str
    context_ref: str
    unit_ref: str | None
    unit: str | None
    value: Decimal
    decimals: int | None  # None = INF (exact)
    scale: int
    sign_negated: bool
    fmt: str | None
    period_start: date | None
    period_end: date | None
    dimensions: dict[str, str]
    start: int | None = None  # span in canonical text
    end: int | None = None
    raw_text: str = ""
    hidden: bool = False

    @property
    def dims_key(self) -> str:
        return "|".join(f"{k}={v}" for k, v in sorted(self.dimensions.items()))

    @property
    def tolerance(self) -> float:
        if self.decimals is None:
            return 0.0
        return float(Decimal(5).scaleb(-self.decimals - 1))


@dataclass
class Block:
    kind: str  # paragraph | table | furniture
    text: str
    start: int
    end: int
    bold: bool = False
    in_table: bool = False
    table: dict | None = None  # raw table structure for tables
    ordinal: int = 0


@dataclass
class ParsedDocument:
    canonical_text: str
    blocks: list[Block]
    facts: list[InlineFact]
    dei: dict[str, str]
    is_inline: bool
    warnings: list[str] = field(default_factory=list)


# --- inline XBRL resources ----------------------------------------------------------------------


def _parse_contexts(root) -> dict[str, tuple[date | None, date | None, dict[str, str]]]:
    out = {}
    for ctx in root.iter(f"{{{XBRLI_NS}}}context"):
        cid = ctx.get("id")
        start = end = None
        inst = ctx.find(f".//{{{XBRLI_NS}}}instant")
        if inst is not None and inst.text:
            end = date.fromisoformat(inst.text.strip()[:10])
        else:
            s = ctx.find(f".//{{{XBRLI_NS}}}startDate")
            e = ctx.find(f".//{{{XBRLI_NS}}}endDate")
            if s is not None and s.text:
                start = date.fromisoformat(s.text.strip()[:10])
            if e is not None and e.text:
                end = date.fromisoformat(e.text.strip()[:10])
        dims = {}
        for mem in ctx.iter(f"{{{XBRLDI_NS}}}explicitMember"):
            dims[mem.get("dimension", "")] = (mem.text or "").strip()
        for mem in ctx.iter(f"{{{XBRLDI_NS}}}typedMember"):
            dims[mem.get("dimension", "")] = "".join(mem.itertext()).strip()
        out[cid] = (start, end, dims)
    return out


def _parse_units(root) -> dict[str, str]:
    out = {}
    for u in root.iter(f"{{{XBRLI_NS}}}unit"):
        measures = [m.text.split(":")[-1] for m in u.iter(f"{{{XBRLI_NS}}}measure") if m.text]
        div = u.find(f"{{{XBRLI_NS}}}divide")
        if div is not None and len(measures) == 2:
            out[u.get("id")] = f"{measures[0]}/{measures[1]}"
        elif measures:
            out[u.get("id")] = measures[0]
    return out


_WORD_NUMBERS = {"no": 0, "none": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                 "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}


def ix_value(text: str, fmt: str | None) -> Decimal | None:
    t = WS_RE.sub(" ", text).strip()
    f = (fmt or "").split(":")[-1].lower()
    if f in ("fixed-zero", "zerodash") or DASH_RE.match(t) or (t in ("", "—") and "zero" in f):
        return Decimal(0)
    if "numword" in f or "num-word" in f:
        w = t.lower().strip()
        if w in _WORD_NUMBERS:
            return Decimal(_WORD_NUMBERS[w])
    if "comma-decimal" in f or "numcommadecimal" in f:
        t = t.replace(".", "").replace(" ", "").replace(",", ".")
    else:
        t = t.replace(",", "").replace(" ", "")
    t = t.strip("()$%")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


# --- builder ------------------------------------------------------------------------------------


class _Builder:
    """Accumulates normalized text with block boundaries and records fact span marks."""

    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self.parts: list[str] = []
        self.offset = 0
        self.buf: list[str] = []
        self.buf_len = 0
        self.bold_chars = 0
        self.marks: list[tuple[int, int, int]] = []  # (fact index, start in buf, end in buf)

    def text(self, piece: str, bold: bool = False) -> None:
        if not piece:
            return
        t = WS_RE.sub(" ", piece)
        if not self.buf or self.buf[-1].endswith(" "):
            t = t.lstrip(" ")
        if not t:
            return
        self.buf.append(t)
        self.buf_len += len(t)
        if bold:
            self.bold_chars += len(t.strip())

    def flush(self, *, kind: str = "paragraph", table: dict | None = None, pending_marks=None) -> Block | None:
        raw = "".join(self.buf)
        text = raw.rstrip(" ")
        marks = self.marks
        self.buf, self.buf_len, self.marks = [], 0, []
        bold_chars, self.bold_chars = self.bold_chars, 0
        if not text:
            return None
        if kind == "paragraph" and PAGE_FURNITURE_RE.match(text):
            kind = "furniture"
        start = self.offset + (2 if self.parts else 0)
        if self.parts:
            self.parts.append("\n\n")
        self.parts.append(text)
        end = start + len(text)
        self.offset = end
        block = Block(kind=kind, text=text, start=start, end=end, bold=bold_chars >= 0.8 * len(text.replace(" ", "")),
                      table=table, ordinal=len(self.blocks))
        self.blocks.append(block)
        for fi, s, e in marks:
            self.resolved.append((fi, start + min(s, len(text)), start + min(e, len(text))))
        return block

    resolved: list[tuple[int, int, int]]

    @property
    def canonical(self) -> str:
        return "".join(self.parts)


def _is_hidden(el) -> bool:
    style = (el.get("style") or "").replace(" ", "").lower()
    return "display:none" in style


def _is_bold(el, inherited: bool) -> bool:
    tag = local(el.tag)
    if tag in ("b", "strong"):
        return True
    style = (el.get("style") or "").replace(" ", "").lower()
    if "font-weight:bold" in style or re.search(r"font-weight:(6|7|8|9)00", style):
        return True
    if "font-weight:normal" in style or "font-weight:400" in style:
        return False
    return inherited


def parse_document(content: bytes) -> ParsedDocument:
    warnings: list[str] = []
    root = None
    is_inline = b"inlineXBRL" in content[:20000] or b"ix:header" in content[:400000]
    if is_inline:
        try:
            parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False, no_network=True)
            root = etree.fromstring(content, parser)
        except etree.XMLSyntaxError:
            root = None
        if root is None or local(root.tag) != "html":
            warnings.append("inline XBRL document did not parse as XML; fell back to HTML parser")
            root = None
    if root is None:
        root = lhtml.document_fromstring(content)
        is_inline = False

    contexts = _parse_contexts(root) if is_inline else {}
    units = _parse_units(root) if is_inline else {}
    facts: list[InlineFact] = []
    dei: dict[str, str] = {}

    # Hidden facts and DEI values in the header.
    if is_inline:
        for el in root.iter(f"{{{IX_NS}}}nonNumeric"):
            name = el.get("name") or ""
            if name.startswith("dei:"):
                dei.setdefault(name[4:], WS_RE.sub(" ", "".join(el.itertext())).strip())
        for hdr in list(root.iter(f"{{{IX_NS}}}header")):
            for el in hdr.iter(f"{{{IX_NS}}}nonFraction"):
                f = _make_fact(el, contexts, units)
                if f is not None:
                    f.hidden = True
                    facts.append(f)
            parent = hdr.getparent()
            if parent is not None:
                parent.remove(hdr)

    b = _Builder()
    b.resolved = []

    def walk(el, bold: bool, in_table: bool) -> None:
        tag = local(el.tag)
        if tag in SKIP_TAGS or not isinstance(el.tag, str) or _is_hidden(el):
            if el.tail:
                b.text(el.tail, bold)
            return
        is_bold = _is_bold(el, bold)
        if tag == "table":
            b.flush()
            _emit_table(el, b, facts, contexts, units)
            if el.tail:
                b.text(el.tail, bold)
            return
        block = tag in BLOCK_TAGS
        if block:
            b.flush()
        fact_index = None
        if is_inline and el.tag == f"{{{IX_NS}}}nonFraction":
            f = _make_fact(el, contexts, units)
            if f is not None:
                facts.append(f)
                fact_index = len(facts) - 1
                mark_start = b.buf_len if not (b.buf and b.buf[-1].endswith(" ")) else b.buf_len
        if tag == "br":
            b.text(" ")
        if el.text:
            b.text(el.text, is_bold)
        for child in el:
            walk(child, is_bold, in_table)
        if fact_index is not None:
            raw = "".join(b.buf)
            s = mark_start
            # The builder may have dropped a leading space; locate the fact text inside the buffer.
            ftxt = WS_RE.sub(" ", "".join(el.itertext())).strip()
            pos = raw.rfind(ftxt, max(0, s - 2)) if ftxt else -1
            if pos >= 0:
                b.marks.append((fact_index, pos, pos + len(ftxt)))
            facts[fact_index].raw_text = ftxt
        if block:
            b.flush()
        if el.tail:
            b.text(el.tail, bold)

    body = root.find(".//{http://www.w3.org/1999/xhtml}body")
    if body is None:
        body = root.find(".//body")
    walk(body if body is not None else root, False, False)
    b.flush()
    for fi, s, e in b.resolved:
        facts[fi].start, facts[fi].end = s, e
    mark_running_headers(b.blocks)
    return ParsedDocument(b.canonical, b.blocks, facts, dei, is_inline, warnings)


def mark_running_headers(blocks: list[Block], min_repeats: int = 5) -> int:
    """Short paragraphs repeated on many pages (running headers/footers) are page furniture.

    The first occurrence is kept as a paragraph: it is often the real heading of the part.
    """
    from collections import Counter

    counts = Counter(b.text for b in blocks if b.kind == "paragraph" and 6 <= len(b.text) <= 90)
    marked = 0
    seen: set[str] = set()
    for b in blocks:
        if b.kind == "paragraph" and counts.get(b.text, 0) >= min_repeats:
            if b.text in seen:
                b.kind = "furniture"
                marked += 1
            seen.add(b.text)
    return marked


def _make_fact(el, contexts, units) -> InlineFact | None:
    name = el.get("name")
    ctx = contexts.get(el.get("contextRef") or "")
    if not name or ctx is None:
        return None
    if (el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") or "").lower() == "true":
        return None
    text = "".join(el.itertext())
    fmt = el.get("format")
    val = ix_value(text, fmt)
    if val is None:
        return None
    scale = int(el.get("scale") or 0)
    neg = el.get("sign") == "-"
    value = val.scaleb(scale) * (-1 if neg else 1)
    dec_attr = (el.get("decimals") or "").strip()
    decimals = None if dec_attr.upper() == "INF" or dec_attr == "" else int(dec_attr)
    unit_ref = el.get("unitRef")
    return InlineFact(
        concept=name,
        context_ref=el.get("contextRef"),
        unit_ref=unit_ref,
        unit=units.get(unit_ref or "", unit_ref),
        value=value,
        decimals=decimals,
        scale=scale,
        sign_negated=neg,
        fmt=fmt,
        period_start=ctx[0],
        period_end=ctx[1],
        dimensions=ctx[2],
    )


# --- tables ---------------------------------------------------------------------------------


def _cell_text_and_facts(cell, facts, contexts, units) -> tuple[str, list[tuple[int, int, int]]]:
    """Normalized cell text plus fact marks relative to it."""
    sub = _Builder()
    sub.resolved = []

    def walk(el, bold):
        tag = local(el.tag)
        if tag in SKIP_TAGS or not isinstance(el.tag, str) or _is_hidden(el):
            if el.tail:
                sub.text(el.tail)
            return
        idx = None
        if el.tag == f"{{{IX_NS}}}nonFraction":
            f = _make_fact(el, contexts, units)
            if f is not None:
                facts.append(f)
                idx = len(facts) - 1
        if tag in ("br", "p", "div") and sub.buf:
            sub.text(" ")
        if el.text:
            sub.text(el.text)
        for ch in el:
            walk(ch, bold)
        if idx is not None:
            raw = "".join(sub.buf)
            ftxt = WS_RE.sub(" ", "".join(el.itertext())).strip()
            pos = raw.rfind(ftxt) if ftxt else -1
            if pos >= 0:
                sub.marks.append((idx, pos, pos + len(ftxt)))
            facts[idx].raw_text = ftxt
        if el.tail:
            sub.text(el.tail)

    if cell.text:
        sub.text(cell.text)
    for ch in cell:
        walk(ch, False)
    text = "".join(sub.buf).strip()
    lead = len("".join(sub.buf)) - len("".join(sub.buf).lstrip())
    marks = [(i, s - lead, e - lead) for i, s, e in sub.marks]
    return text, marks


def _emit_table(table, b: _Builder, facts, contexts, units) -> None:
    rows = []
    for tr in table.iter():
        if local(tr.tag) != "tr" or _is_hidden(tr):
            continue
        # Skip rows of nested tables (handled as part of their own cell text).
        cells = []
        col = 0
        for td in tr:
            if local(td.tag) not in ("td", "th"):
                continue
            text, marks = _cell_text_and_facts(td, facts, contexts, units)
            span = int(td.get("colspan") or 1) if (td.get("colspan") or "1").isdigit() else 1
            bold = _is_bold(td, False) or any(_is_bold(x, False) for x in td.iter() if isinstance(x.tag, str))
            cells.append({"text": text, "col": col, "span": span, "marks": marks, "bold": bold})
            col += span
        if any(c["text"] for c in cells):
            rows.append(cells)
    if not rows:
        return
    from .tables import merge_row_cells

    lines, line_marks = [], []
    logical_rows = []
    for cells in rows:
        logical = merge_row_cells(cells)
        logical_rows.append(logical)
        parts, cursor, mk = [], 0, []
        for i, lc in enumerate(logical):
            if i:
                parts.append(" | ")
                cursor += 3
            for fi, s, e in lc["marks"]:
                mk.append((fi, cursor + s, cursor + e))
            parts.append(lc["text"])
            cursor += len(lc["text"])
        lines.append("".join(parts))
        line_marks.append(mk)
    # Write the table as one block: rows separated by newlines.
    text = "\n".join(lines)
    start = b.offset + (2 if b.parts else 0)
    if b.parts:
        b.parts.append("\n\n")
    b.parts.append(text)
    b.offset = start + len(text)
    row_offsets = []
    pos = start
    for line, mk in zip(lines, line_marks):
        row_offsets.append((pos, pos + len(line)))
        for fi, s, e in mk:
            b.resolved.append((fi, pos + s, pos + e))
        pos += len(line) + 1
    kind = "table"
    single_row = len(logical_rows) == 1 and len(logical_rows[0]) <= 3
    block = Block(kind=kind, text=text, start=start, end=start + len(text), in_table=True,
                  table={"rows": logical_rows, "row_offsets": row_offsets, "single_row": single_row},
                  bold=all(c.get("bold") for r in logical_rows for c in r if c["text"]),
                  ordinal=len(b.blocks))
    b.blocks.append(block)
