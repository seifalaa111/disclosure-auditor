"""Readable, faithful finding subjects.

A claim's stored subject is a lower-cased matching key (alignment compares it). Titles need something else: the name of
what a figure measures, in the filing's own casing ("Weighted-average interest rate of commercial paper", not
"commercial paper outstanding"), or, for statements without a comparable figure, a verbatim opening of the sentence.
Nothing here invents words: every subject is a span of the filing text with leading adverbials removed, or a lexicon label.
"""
from __future__ import annotations

import re

_NUM = r"[$\u20ac\u00a3]?\s?\(?-?\d[\d,]*(?:\.\d+)?\)?\s*(?:%|percent|basis points|thousand|million|billion|trillion)?"
_MONTHS = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
_DATE = rf"{_MONTHS}\s+\d{{1,2}},?\s+(?:19|20)\d\d"

# Leading adverbials and frames that are never the subject.
_LEAD = re.compile(
    r"^(?:"
    rf"(?:as of|on|at|through|since|until|by|before|after)\s+{_DATE}(?:,?\s*(?:and|or)\s+{_DATE})*,?\s+"
    rf"|(?:in|during|for)\s+(?:the\s+)?(?:fiscal\s+)?(?:(?:first|second|third|fourth)\s+quarter\s+of\s+)?(?:fiscal\s+)?(?:years?\s+)?(?:19|20)\d\d(?:,?\s*(?:and\s+)?(?:19|20)\d\d)*,?\s+"
    r"|(?:in addition|additionally|however|further|furthermore|moreover|therefore|accordingly|as a result|in particular|"
    r"from time to time|for example|for instance|currently|historically|generally|similarly),?\s+"
    r"|(?:the company|we|management|apple|microsoft)\s+(?:believes?|estimates?|expects?|anticipates?|notes?)\s+(?:that\s+)?"
    r")",
    re.I,
)
_POSSESSIVE = re.compile(r"\b(?:the company['\u2019]s|our|its|their)\s+", re.I)
_TRAILING_PERIOD = re.compile(
    rf"\s+(?:for|in|during|as of|at|on)\s+(?:the\s+)?(?:fiscal\s+)?(?:years?\s+)?(?:(?:19|20)\d\d|{_DATE}).*$"
    r"|\s+(?:for|in|during)\s+(?:the\s+)?(?:fiscal\s+)?(?:year|quarter|period)s?\b.*$",
    re.I,
)
_TRAILING_ASIDE = re.compile(r",\s*(?:based on|including|excluding|as described|as discussed|which|that)\b[^,]*,?\s*$", re.I)
# "<subject> was / totaled / increased $X to $Y" : what sits right before a level figure.
_CONNECTOR = re.compile(
    r"(?:,\s*which\s+|\s+)(?:was|were|is|are|totaled|totalled|totals|total|amounted to|reached|stood at|of approximately|"
    rf"(?:increased|decreased|rose|fell|grew|declined|improved)(?:\s+by)?\s+{_NUM}\s+to)\s+(?:approximately\s+|about\s+|nearly\s+)?$",
    re.I,
)
_SIBLING = re.compile(rf"{_NUM}\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s+or\s+)$", re.I)
# "<verb> $X, $Y and $Z of <subject> for ..." : what follows the figure list.
_OF_AFTER = re.compile(
    rf"^(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+){_NUM})*\s+of\s+(.+?)"
    rf"(?=\s+(?:for|in|during|as of|from|compared|versus|vs\.?)\b|\s+(?:on|at)\s+(?:{_MONTHS}|(?:19|20)\d\d)|[,;.(]|$)",
    re.I,
)

_BAD_START = {"which", "that", "and", "or", "but", "if", "when", "while", "although", "because", "as", "to", "of", "for", "in",
              "on", "at", "by", "with", "from", "includes", "including", "included", "based", "such", "these", "those", "this",
              "it", "they", "we", "there", "also", "respectively", "both", "each", "other", "certain"}
_BAD_END = {"of", "to", "at", "in", "on", "for", "by", "with", "and", "or", "the", "a", "an", "its", "our", "their", "which",
            "that", "from", "as", "is", "was", "were", "are"}
# Past participles that open a noun phrase as adjectives; any other "-ed" first word is a verb ("accounted for ...").
_ADJ_ED = {"restricted", "deferred", "accrued", "unrecognized", "related", "diluted", "consolidated", "unrealized", "realized",
           "estimated", "expected", "combined", "secured", "unsecured", "fixed", "limited", "required", "purchased", "acquired",
           "issued", "authorized", "guaranteed", "weighted-average", "weighted", "capitalized", "contracted", "committed",
           "adjusted", "reported", "recorded", "recognized", "accumulated", "allocated", "invested", "borrowed"}
_GENERIC = {"company", "we", "it", "they", "amount", "amounts", "total", "balance", "figure", "value"}


def _clean(phrase: str) -> str:
    p = phrase.strip(" ,;:")
    for _ in range(3):
        p = _LEAD.sub("", p).strip(" ,;:")
    p = _TRAILING_ASIDE.sub("", p).strip(" ,;:")
    p = _TRAILING_PERIOD.sub("", p).strip(" ,;:")
    p = re.sub(r"^(?:the|a|an)\s+", "", p, flags=re.I)
    p = _POSSESSIVE.sub("", p)
    return re.sub(r"\s+", " ", p).strip(" ,;:")


def _acceptable(p: str, max_words: int = 10) -> bool:
    words = p.split()
    if not words or len(words) > max_words:
        return False
    first, last = words[0].lower().strip(",.;:"), words[-1].lower().strip(",.;:")
    if first in _BAD_START or last in _BAD_END:
        return False
    if first.endswith("ed") and first not in _ADJ_ED:
        return False
    if re.search(r"[$\u20ac\u00a3]|\d%", p):
        return False
    content = [w for w in re.findall(r"[A-Za-z][A-Za-z\-']+", p) if w.lower() not in _GENERIC]
    return any(len(w) >= 4 for w in content)


def sentence_case(p: str) -> str:
    """Upper-case the first letter only; the rest keeps the filing's casing (str.capitalize lower-cases proper nouns)."""
    return p[:1].upper() + p[1:] if p else p


def figure_subject(text: str, rel_start: int, rel_end: int) -> str | None:
    """What one figure in a sentence measures, as a span of the sentence, or None."""
    after = _OF_AFTER.match(text[rel_end:])
    if after:
        cand = _clean(after.group(1))
        if _acceptable(cand):
            return sentence_case(cand)
    before = text[:rel_start]
    for _ in range(6):
        m = _SIBLING.search(before)
        if not m or m.start() == 0:
            break
        before = before[: m.start()]
    m = _CONNECTOR.search(before)
    if m:
        head = before[: m.start()]
        # The subject is the last clause before the connector; commas inside a noun list are kept when the clause
        # before the last comma is a leading adverbial (dates, "In addition").
        cand = _clean(head)
        if not _acceptable(cand) and "," in head:
            cand = _clean(head.rsplit(",", 1)[1])
        if _acceptable(cand):
            return sentence_case(cand)
    return None


def claim_figure_subject(claim, number: dict | None) -> str | None:
    if not number or number.get("start") is None:
        return None
    base = claim.start_offset or 0
    s, e = number["start"] - base, number["end"] - base
    if s < 0 or e > len(claim.text):
        return None
    return figure_subject(claim.text, s, e)


def excerpt(text: str, max_words: int = 12) -> str:
    """Verbatim opening of a statement, leading dates and connectives removed, cut at a word boundary."""
    t = re.sub(r"\s+", " ", text).strip()
    for _ in range(3):
        t2 = _LEAD.sub("", t)
        # "Due to the Company's continuing involvement with X, the Company accounted ..." -> main clause.
        t2 = re.sub(r"^(?:due to|because of|as a result of|in connection with|following)\s+[^,]{3,120},\s+", "", t2, flags=re.I)
        if t2 == t:
            break
        t = t2
    t = t.rstrip(".;: ")
    words = t.split()
    if len(words) <= max_words:
        return sentence_case(t)
    cut = words[:max_words]
    while cut and cut[-1].lower().strip(",;:") in _BAD_END:
        cut.pop()
    return sentence_case(" ".join(cut).rstrip(",;:")) + "\u2026"


def display_subject(claim) -> str:
    """Subject for a text finding without a deciding figure: the lexicon label, or the claim's own noun phrase in the
    filing's casing when it reads as one, else a verbatim excerpt."""
    subj = (claim.subject or "").strip()
    if not subj:
        return excerpt(claim.text)
    from ..claims.lexicon import SUBJECT_PATTERNS

    labels = {label for _, label in SUBJECT_PATTERNS}
    if subj in labels:
        return sentence_case(subj)
    i = _norm(claim.text).find(_norm(subj))
    original = claim.text[i: i + len(subj)] if i >= 0 else subj
    cand = _clean(original)
    if _acceptable(cand, max_words=8) and len(cand.split()) >= 2:
        return sentence_case(cand)
    return excerpt(claim.text)


def _norm(s: str) -> str:
    return s.lower().replace("\u2019", "'")


def group_key(subject: str | None) -> str:
    """Matching key for one subject across year pairs ("Commercial Paper" and "commercial paper" are one line)."""
    s = (subject or "").lower().replace("\u2019", "'").rstrip("\u2026")
    s = re.sub(r"\b(?:the|a|an|company's|our|its)\b", " ", s)
    return re.sub(r"[^a-z0-9%]+", " ", s).strip()
