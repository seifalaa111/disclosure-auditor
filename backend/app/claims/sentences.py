"""Sentence segmentation for financial prose, with exact character offsets.

A boundary is a period, question mark or exclamation mark (optionally followed by
closing quotes or brackets), then whitespace, then an uppercase letter, digit, quote,
bracket or bullet. Boundaries are suppressed after known abbreviations (U.S., Inc.,
No., e.g., Jan.), single capital initials, and inside decimal numbers.
"""
from __future__ import annotations

import re

ABBREVIATIONS = {
    "u.s", "u.k", "u.n", "e.u", "inc", "corp", "co", "ltd", "llc", "l.p", "lp", "plc", "n.a", "s.a", "n.v", "no", "nos",
    "e.g", "i.e", "vs", "v", "etc", "approx", "mr", "mrs", "ms", "dr", "st", "jr", "sr", "dept", "est", "fig", "ref",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "p", "pp", "sec", "art", "ch",
    "u.s.a", "s.e.c", "a.m", "p.m", "govt", "intl", "assn", "bros", "cf", "al",
}
BOUNDARY_RE = re.compile(r"[.?!][\"'\u201d\u2019)\]]*(?=\s+[\"'\u201c\u2018(\[\u2022\u25cf\-]?[A-Z0-9])")
WORD_BEFORE_RE = re.compile(r"([A-Za-z][A-Za-z.]*)$")


def split_sentences(text: str, base: int = 0) -> list[tuple[int, int, str]]:
    """Return (start, end, sentence) with offsets relative to `base`."""
    out: list[tuple[int, int, str]] = []
    start = 0
    for m in BOUNDARY_RE.finditer(text):
        dot = m.start()
        before = text[start:dot]
        wm = WORD_BEFORE_RE.search(before)
        if text[dot] == ".":
            word = (wm.group(1) if wm else "").lower().rstrip(".")
            if word in ABBREVIATIONS:
                continue
            if wm and len(wm.group(1)) == 1 and wm.group(1).isupper():
                continue  # initials such as "J. Smith"
        end = m.end()
        _emit(text, start, end, base, out)
        start = end
    _emit(text, start, len(text), base, out)
    return out


def _emit(text: str, s: int, e: int, base: int, out: list) -> None:
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    if e > s:
        out.append((base + s, base + e, text[s:e]))
