"""10-K / 10-Q section identification.

Item headings are matched on blocks that start with "Item N." and are short. Table of
contents entries are rejected because they live in multi-row tables, and because the
chosen occurrence of each Item is the one followed by the most text before the next
Item heading. The chosen headings must appear in the standard Item order (a longest
increasing subsequence keeps the largest consistent set). Missing Items are reported.
Item 8 is further split into financial statement notes ("Note 9 - Debt").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .html import Block

ITEM_ORDER_10K = ["1", "1A", "1B", "1C", "2", "3", "4", "5", "6", "7", "7A", "8", "9", "9A", "9B", "9C", "10", "11", "12", "13", "14", "15", "16"]
ITEM_TITLES = {
    "1": "Business", "1A": "Risk Factors", "1B": "Unresolved Staff Comments", "1C": "Cybersecurity", "2": "Properties",
    "3": "Legal Proceedings", "4": "Mine Safety Disclosures", "5": "Market for Registrant's Common Equity",
    "6": "[Reserved]", "7": "Management's Discussion and Analysis", "7A": "Quantitative and Qualitative Disclosures About Market Risk",
    "8": "Financial Statements and Supplementary Data", "9": "Changes in and Disagreements with Accountants",
    "9A": "Controls and Procedures", "9B": "Other Information", "9C": "Disclosure Regarding Foreign Jurisdictions that Prevent Inspections",
    "10": "Directors, Executive Officers and Corporate Governance", "11": "Executive Compensation",
    "12": "Security Ownership", "13": "Certain Relationships and Related Transactions", "14": "Principal Accountant Fees and Services",
    "15": "Exhibit and Financial Statement Schedules", "16": "Form 10-K Summary",
}
KEY_ITEMS_10K = ["1", "1A", "7", "7A", "8"]
# 10-Q: Part I Item 2 = MD&A, Part I Item 3 = market risk, Part II Item 1A = risk factors.
ITEM_RE = re.compile(r"^\s*item\s*(1[0-6]|[1-9])\s*([a-c])?\s*(?:[.:\-\u2013\u2014]|\s)\s*(.*)$", re.I | re.S)
NOTE_RE = re.compile(r"^\s*note\s+(\d{1,2})\s*(?:[.:\-\u2013\u2014]|\s)\s*(.{2,120})$", re.I | re.S)
PART_RE = re.compile(r"^\s*part\s+(i{1,3}|iv)\b", re.I)


@dataclass
class DetectedSection:
    item_code: str
    title: str
    start: int
    end: int
    method: str
    confidence: float
    heading_block: int
    note_number: int | None = None
    parent_index: int | None = None


def _item_code(m: re.Match) -> str:
    return (m.group(1) + (m.group(2) or "")).upper()


def _candidates(blocks: list[Block]) -> list[tuple[str, int, str, float]]:
    """(item code, block index, heading text, confidence)."""
    out = []
    for i, b in enumerate(blocks):
        if b.kind == "furniture":
            continue
        if b.kind == "table":
            # Real headings occasionally sit in a one-row layout table; TOC tables have many rows.
            if not (b.table and b.table.get("single_row")):
                continue
            text = b.text.replace(" | ", " ")
        else:
            text = b.text
        if len(text) > 300:
            # A long block can still start with a heading followed by the first paragraph.
            head = text[:160]
            m = ITEM_RE.match(head)
            if not m or not b.bold:
                continue
        m = ITEM_RE.match(text[:300])
        if not m:
            continue
        rest = m.group(3).strip()
        # Cross-references read like sentences ("Item 7 of this Form 10-K"), headings do not.
        if re.match(r"^(of|in|to|and|for)\b", rest, re.I):
            continue
        conf = 0.95 if b.bold else 0.8
        out.append((_item_code(m), i, text.strip()[:200], conf))
    return out


def _lis(seq: list[tuple[int, int]]) -> list[int]:
    """Indices of a longest strictly increasing subsequence on the first tuple element (ranks)."""
    n = len(seq)
    if n == 0:
        return []
    best = [1] * n
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if seq[j][0] < seq[i][0] and best[j] + 1 > best[i]:
                best[i], prev[i] = best[j] + 1, j
    i = max(range(n), key=lambda k: (best[k], -k))
    out = []
    while i != -1:
        out.append(i)
        i = prev[i]
    return out[::-1]


def detect_sections(blocks: list[Block], text_len: int, form: str = "10-K") -> tuple[list[DetectedSection], dict]:
    cands = _candidates(blocks)
    if not cands:
        return [], {"missing": KEY_ITEMS_10K, "candidates": 0}

    # Choose, per item code, the occurrence followed by the most text before the next candidate.
    positions = sorted(cands, key=lambda c: blocks[c[1]].start)

    def following(idx: int) -> int:
        start = blocks[positions[idx][1]].start
        nxt = blocks[positions[idx + 1][1]].start if idx + 1 < len(positions) else text_len
        return nxt - start

    is_10q = form.startswith("10-Q")
    chosen: list[tuple[str, int, str, float]] = []
    if is_10q:
        # 10-Q reuses Item numbers across Part I and Part II: keep every heading with real content.
        part = "I"
        for idx, c in enumerate(positions):
            prior = [b for b in blocks[: c[1]] if PART_RE.match(b.text or "")]
            if prior:
                part = PART_RE.match(prior[-1].text).group(1).upper()
            if following(idx) > 400:
                chosen.append((f"{part}-{c[0]}", c[1], c[2], c[3]))
        order = None
    else:
        by_code: dict[str, tuple[int, tuple]] = {}
        for idx, c in enumerate(positions):
            span = following(idx)
            if c[0] not in by_code or span > by_code[c[0]][0]:
                by_code[c[0]] = (span, c)
        chosen = sorted((v[1] for v in by_code.values()), key=lambda c: blocks[c[1]].start)
        order = {code: r for r, code in enumerate(ITEM_ORDER_10K)}
        ranked = [(order.get(c[0], 999), i) for i, c in enumerate(chosen)]
        keep = _lis(ranked)
        chosen = [chosen[i] for i in keep]

    sections: list[DetectedSection] = []
    for k, (code, bi, heading, conf) in enumerate(chosen):
        start = blocks[bi].start
        end = blocks[chosen[k + 1][1]].start - 2 if k + 1 < len(chosen) else text_len
        base_code = code.split("-")[-1]
        title = heading
        m = ITEM_RE.match(heading)
        if m and m.group(3).strip():
            title = f"Item {base_code}. {m.group(3).strip()}"
        else:
            title = f"Item {base_code}. {ITEM_TITLES.get(base_code, '')}".strip()
        if end - start < 40:
            conf = min(conf, 0.5)
        sections.append(DetectedSection(code, title[:390], start, max(end, start), "heading_pattern", conf, bi))

    if not is_10q:
        _cross_reference_fallback(blocks, sections, text_len)

    # Notes inside Item 8 (10-K) or Part I Item 1 (10-Q financial statements).
    note_parent = next((i for i, s in enumerate(sections) if s.item_code in ("8", "I-1")), None)
    if note_parent is not None:
        parent = sections[note_parent]
        notes = []
        for bi in range(parent.heading_block + 1, len(blocks)):
            b = blocks[bi]
            if b.start >= parent.end:
                break
            if b.kind != "paragraph" or len(b.text) > 140:
                continue
            m = NOTE_RE.match(b.text)
            # Shape, not styling: a short standalone block "Note N - Title" (bold, or title-cased/upper-cased).
            if m and (b.bold or m.group(2).strip()[:1].isupper()):
                notes.append((int(m.group(1)), bi, b.text.strip()))
        # Notes must be numbered upward without repeats.
        filtered, last = [], 0
        for n in notes:
            if n[0] > last:
                filtered.append(n)
                last = n[0]
        for k, (num, bi, heading) in enumerate(filtered):
            start = blocks[bi].start
            end = blocks[filtered[k + 1][1]].start - 2 if k + 1 < len(filtered) else parent.end
            sections.append(
                DetectedSection(parent.item_code, heading[:390], start, end, "note_heading", 0.9, bi, note_number=num, parent_index=note_parent)
            )

    found = {s.item_code for s in sections}
    cross = [s.item_code for s in sections if s.method == "named_heading"]
    key = KEY_ITEMS_10K if not is_10q else ["I-1", "I-2", "I-3", "II-1A"]
    report = {
        "candidates": len(cands),
        "items_found": [s.item_code for s in sections if s.note_number is None],
        "notes_found": sum(1 for s in sections if s.note_number is not None),
        "missing": [k for k in key if k not in found],
        "cross_referenced": cross,
    }
    return sections, report


NAMED_HEADINGS = {
    "7": re.compile(r"^management[’']?s discussion and analysis\b", re.I),
    "8": re.compile(r"^(consolidated financial statements|consolidated statements? of income|consolidated balance sheets?|"
                    r"notes to (the )?consolidated financial statements)[.:]?$", re.I),
    "1A": re.compile(r"^risk factors$", re.I),
}
XREF_RE = re.compile(r"\b(appears? on pages?|see|incorporated (herein )?by reference|is included (in|on))\b", re.I)


def _cross_reference_fallback(blocks: list[Block], sections: list[DetectedSection], text_len: int) -> None:
    """Some filers (large banks) answer Items 7/8 with a page cross-reference and place the content
    under a named heading elsewhere. Replace such stub sections with the named section."""
    added: list[DetectedSection] = []
    for code in ("7", "8", "1A"):
        stub = next((s for s in sections if s.item_code == code and s.note_number is None), None)
        if stub is None or stub.end - stub.start > 1500:
            continue
        stub_text = " ".join(b.text for b in blocks if stub.start <= b.start < stub.end)
        if not XREF_RE.search(stub_text):
            continue
        after = max([s.start for s in added] + [stub.start])
        for i, b in enumerate(blocks):
            if b.start <= after or b.kind != "paragraph" or len(b.text) > 120:
                continue
            if NAMED_HEADINGS[code].match(b.text.strip()):
                stub.item_code = f"{code}-xref"
                added.append(DetectedSection(code, b.text.strip()[:390], b.start, text_len, "named_heading", 0.7, i))
                break
    added.sort(key=lambda s: s.start)
    for k, sec in enumerate(added):
        if k + 1 < len(added):
            sec.end = added[k + 1].start - 2
    sections.extend(added)
    sections.sort(key=lambda s: s.start)
