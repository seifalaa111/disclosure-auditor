"""Deterministic numeric normalization for financial text and table cells.

Handles currency symbols and codes, scale words (thousand, million, billion, trillion),
table scale captions ("in millions"), parentheses and minus signs, percentages, and the
precision implied by the written figure (used as the rounding tolerance).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation

SCALE_WORDS = {
    "thousand": 3,
    "thousands": 3,
    "million": 6,
    "millions": 6,
    "mm": 6,
    "billion": 9,
    "billions": 9,
    "bn": 9,
    "trillion": 12,
    "trillions": 12,
}
CURRENCY_SYMBOLS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "C$": "CAD", "A$": "AUD"}
CURRENCY_CODES = {"USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF", "CNY", "INR"}
MINUS_CHARS = "-\u2212\u2013\u2014"

# A figure written in prose: optional currency, optional sign or parenthesis, digits with
# thousands separators and decimals, optional scale word, optional percent.
AMOUNT_RE = re.compile(
    r"""
    (?P<cur0>US\$|C\$|A\$|\$|€|£|¥)?\s*
    (?P<neg_open>\()?\s*
    (?P<cur>US\$|C\$|A\$|\$|€|£|¥|(?:USD|EUR|GBP|JPY|CAD|AUD|CHF|CNY|INR)\s)?\s*
    (?P<sign>[-\u2212])?
    (?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
    (?!\d)
    (?P<neg_close1>\))?
    (?:\s*(?P<scale>thousand|million|billion|trillion)s?\b)?
    \s*(?P<pct>%|percent\b|percentage\s+points?\b|basis\s+points?\b)?
    (?P<neg_close>\s*\))?
    """,
    re.X | re.I,
)

YEAR_RE = re.compile(r"^(?:19|20)\d\d$")


@dataclass
class Amount:
    raw: str
    value: float  # fully scaled, signed (e.g. 106.6 billion -> 1.066e11)
    number: str  # the written digits, exact
    scale: int  # power of ten applied
    currency: str | None
    unit_kind: str  # currency | percent | basis_points | count | year | number
    negative: bool
    tolerance: float  # half of the last written digit, in scaled units
    start: int = 0
    end: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def written_step(number_text: str) -> Decimal:
    """Value of one unit in the last written digit ("97.3" -> 0.1, "106,572" -> 1)."""
    t = number_text.replace(",", "")
    if "." in t:
        return Decimal(1).scaleb(-len(t.split(".", 1)[1]))
    return Decimal(1)


def scale_from_caption(text: str | None) -> int | None:
    """'(in millions, except per-share amounts)' -> 6."""
    if not text:
        return None
    m = re.search(r"\b(?:in|amounts? in|dollars in|\$ in)\s+(thousands|millions|billions)\b", text, re.I)
    if m:
        return SCALE_WORDS[m.group(1).lower()]
    m = re.search(r"\(\s*(thousands|millions|billions)\s*\)", text, re.I)
    if m:
        return SCALE_WORDS[m.group(1).lower()]
    return None


def currency_from_text(text: str | None) -> str | None:
    if not text:
        return None
    for sym in ("US$", "C$", "A$", "€", "£", "¥", "$"):
        if sym in text:
            return CURRENCY_SYMBOLS[sym]
    for code in CURRENCY_CODES:
        if re.search(rf"\b{code}\b", text):
            return code
    return None


def find_amounts(text: str, *, default_scale: int = 0, default_currency: str | None = None) -> list[Amount]:
    """All figures in a sentence. Years and list numbering are classified, not dropped."""
    out: list[Amount] = []
    for m in AMOUNT_RE.finditer(text):
        num = m.group("num")
        d = _decimal(num)
        if d is None:
            continue
        cur_tok = (m.group("cur0") or m.group("cur") or "").strip()
        currency = CURRENCY_SYMBOLS.get(cur_tok) or (cur_tok.upper() if cur_tok.upper() in CURRENCY_CODES else None)
        scale_word = (m.group("scale") or "").lower()
        pct = (m.group("pct") or "").lower()
        closed = bool(m.group("neg_close") or m.group("neg_close1"))
        negative = bool(m.group("sign")) or bool(m.group("neg_open") and closed)
        if pct.startswith("basis"):
            unit_kind, scale = "basis_points", 0
        elif pct:
            unit_kind, scale = "percent", 0
        elif currency or scale_word:
            unit_kind = "currency" if (currency or default_currency) else "number"
            scale = SCALE_WORDS.get(scale_word, default_scale if currency else 0) if scale_word else default_scale
            currency = currency or (default_currency if unit_kind == "currency" else None)
        elif YEAR_RE.match(num):
            unit_kind, scale = "year", 0
        else:
            unit_kind, scale = "count", 0
        value = d.scaleb(scale)
        if negative:
            value = -value
        tol = written_step(num).scaleb(scale) / 2
        # Trim the span: an unmatched opening parenthesis is not part of the figure.
        s, e = m.start(), m.end()
        raw = text[s:e]
        if m.group("neg_open") and not closed:
            s += raw.index("(") + 1
        if closed and not m.group("neg_open"):
            e -= len(raw) - raw.rindex(")")
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        out.append(
            Amount(
                raw=text[s:e],
                value=float(value),
                number=num,
                scale=scale,
                currency=currency,
                unit_kind=unit_kind,
                negative=negative,
                tolerance=float(tol),
                start=s,
                end=e,
            )
        )
    return out


CELL_NUM_RE = re.compile(r"^\$?\s*\(?\s*[-\u2212]?\s*\$?\s*\d[\d,]*(?:\.\d+)?\s*%?\s*\)?\s*%?$")
DASH_RE = re.compile(rf"^[{MINUS_CHARS}]+$")


def parse_cell(text: str, *, scale: int = 0, currency: str | None = None) -> dict | None:
    """Parse a table cell. Returns None for non-numeric cells. Dashes mean zero (nil)."""
    t = text.strip().replace("\u00a0", " ")
    if not t:
        return None
    if DASH_RE.match(t):
        return {"raw": t, "number": "0", "value": 0.0, "negative": False, "percent": False, "nil_dash": True, "tolerance": 0.0}
    if not CELL_NUM_RE.match(t):
        return None
    negative = ("(" in t and t.rstrip("%").rstrip().endswith(")")) or bool(re.match(rf"^\$?\s*\(?\s*\$?\s*[{MINUS_CHARS}]", t))
    percent = t.rstrip(")").rstrip().endswith("%")
    m = re.search(r"\d[\d,]*(?:\.\d+)?", t)
    assert m is not None
    num = m.group(0)
    d = _decimal(num)
    if d is None:
        return None
    eff_scale = 0 if percent else scale
    value = d.scaleb(eff_scale) * (-1 if negative else 1)
    return {
        "raw": t,
        "number": num,
        "value": float(value),
        "negative": negative,
        "percent": percent,
        "nil_dash": False,
        "scale": eff_scale,
        "currency": None if percent else currency,
        "tolerance": float(written_step(num).scaleb(eff_scale) / 2),
    }


def values_consistent(a: float, b: float, tol_a: float, tol_b: float) -> bool:
    """True when the difference can be explained by rounding of either side."""
    return abs(a - b) <= max(tol_a, tol_b) + 1e-9 * max(abs(a), abs(b), 1.0)


def format_scaled(value: float, currency: str | None = "USD") -> str:
    """Human figure in the system's voice: 106.6B, -9.3B, 512.0M."""
    sign = "\u2212" if value < 0 else ""
    v = abs(value)
    sym = "$" if currency == "USD" else (f"{currency} " if currency else "")
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= div:
            return f"{sign}{sym}{v / div:,.1f}{suf}"
    return f"{sign}{sym}{v:,.2f}".rstrip("0").rstrip(".")
