"""Near-duplicate sentence search over a filing's whole text.

Counterpart search covers claims, and a sentence becomes a claim only when it carries a recognised topic. A statement can be
reworded just enough to fall outside that filter: Apple's FY2022 10-K describes the valuation techniques for "debt
instruments and all other financial instruments"; the FY2023 10-K says "Level 2 financial instruments" in a table
footnote, which is no longer a debt claim. Before an omission or a new disclosure is raised, this looks for a sentence
anywhere in the other filing that covers the statement's content words both ways and states the same figures.
Deterministic and lexical: no model, no threshold on meaning.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..claims.lexicon import mask_month_may
from .tables import words

# A sentence ends at . ! or ? followed by whitespace: decimals ("$4.1 billion") and "U.S." stay inside.
SENTENCE_RE = re.compile(r"(?:[^.!?\n]|[.!?](?=\S))+[.!?](?=\s|$)")
MIN_COVERAGE = 0.8   # share of the statement's content words in the sentence
MIN_REVERSE = 0.7    # share of the sentence's content words in the statement: a longer passage is not the same sentence
MIN_WORDS = 6        # short statements are too generic for a lexical match
FIG_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
DATE_RE = re.compile(r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}")
MARK_RE = re.compile(r"\((?:\d{1,2}|[a-z])\)")


NEGATION_RE = re.compile(r"\b(?:not|no|never|none|neither|nor|without|cannot|unable|no longer)\b|n['\u2019]t\b", re.I)
MODAL_RE = re.compile(r"\b(?:may|might|could|would|should|will|must|expects?|expected|believes?|intends?|anticipates?|plans?|estimates?)\b", re.I)
DIRECTION_RE = re.compile(r"\b(?:increas\w*|decreas\w*|higher|lower|more|less|grew|grow\w*|declin\w*|rais\w*|reduc\w*|gain\w*|loss\w*)\b", re.I)


def polarity(t: str) -> tuple[bool, frozenset[str], frozenset[str]]:
    """What the content-word overlap cannot see: whether the statement is negated, its modal verbs and its direction words.
    "The Company does not expect" and "The Company expects" share every content word; they are not the same statement."""
    return (bool(NEGATION_RE.search(t)),
            frozenset(m.lower().rstrip("s") for m in MODAL_RE.findall(mask_month_may(t))),
            frozenset(m.lower()[:5] for m in DIRECTION_RE.findall(t)))


def figures(t: str) -> set[str]:
    """Amounts and counts a statement states; dates, years and footnote markers are not figures."""
    t = MARK_RE.sub(" ", DATE_RE.sub(" ", t))
    return {x for x in FIG_RE.findall(t) if not re.fullmatch(r"(?:19|20)\d\d", x)}


@dataclass
class TextMatch:
    start: int
    end: int
    coverage: float
    reverse: float

    def as_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "coverage": round(self.coverage, 3), "reverse": round(self.reverse, 3)}


class SentenceIndex:
    """Content-word sets of every sentence in one document, with an inverted index for candidates."""

    def __init__(self, text: str):
        self.spans: list[tuple[int, int, set[str]]] = []
        self.by_word: dict[str, list[int]] = {}
        for m in SENTENCE_RE.finditer(text):
            w = words(m.group(0))
            if len(w) < MIN_WORDS // 2:
                continue
            i = len(self.spans)
            self.spans.append((m.start(), m.end(), w))
            for x in w:
                self.by_word.setdefault(x, []).append(i)
        self.text = text

    def best(self, statement: str) -> TextMatch | None:
        cw = words(statement)
        if len(cw) < MIN_WORDS:
            return None
        counts: dict[int, int] = {}
        for x in cw:
            for i in self.by_word.get(x, ()):
                counts[i] = counts.get(i, 0) + 1
        need = MIN_COVERAGE * len(cw)
        figs = figures(statement)
        pol = polarity(statement)
        best: TextMatch | None = None
        for i, n in counts.items():
            if n < need:
                continue
            s, e, sw = self.spans[i]
            cov, rev = n / len(cw), len(cw & sw) / len(sw)
            if rev < MIN_REVERSE:
                continue
            if figs and not figs <= figures(self.text[s:e]):
                continue  # the same words with other figures is a changed statement, not the same one
            if polarity(self.text[s:e]) != pol:
                continue  # negated, hedged or reversed: same words, different meaning
            if best is None or cov + rev > best.coverage + best.reverse:
                best = TextMatch(s, e, cov, rev)
        return best
