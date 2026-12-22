"""Semantic comparison of an aligned text pair: polarity and modality shifts (rules) and a local
NLI cross-encoder run in both directions. The NLI signal is optional (rules-only switch) and both
results are recorded so its contribution can be measured against the rules alone."""
from __future__ import annotations

import logging
import re
import threading
from datetime import date

from ..claims.lexicon import NEGATION_RE
from ..config import get_settings
from ..logging_setup import log

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_nli = None
_labels: dict[int, str] | None = None

ABSENCE_RE = re.compile(r"\b(never|no longer|not|none|no|without|did not|has not|have not|is not|are not|was not|were not|nor)\b", re.I)
OCCURRENCE_RE = re.compile(r"\b(experienced|occurred|identified|discovered|suffered|incurred|has been subject|was subject|were subject|resulted in)\b", re.I)
NLI_CONTRADICTION_THRESHOLD = 0.70
# Phrases that contain a negation word without stating an absence.
IDIOM_RE = re.compile(r"\b(but )?not limited to\b|\bnot only\b|\bwhether or not\b|\bif not\b|\bnot necessarily\b|"
                      r"\bno assurance\b|\bcannot assure\b|\bnot less than\b|\bnot more than\b|\bno later than\b|"
                      r"\bnot to exceed\b|\bnot applicable\b", re.I)
NEGATOR_RE = re.compile(r"\b(never|not|no|none|without|nor)\b|n't\b", re.I)
# Verbs that report what happened after an earlier statement: the later text then describes a development.
RESOLUTION_RE = re.compile(r"\b(remediated|resolved|repaid|settled|terminated|expired|matured|redeemed|extinguished|cured|"
                           r"(?:has|have) since|subsequently)\b", re.I)
MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september",
                                       "october", "november", "december"), start=1)}
EVENT_DATE_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
                           r"(?:\s+\d{1,2},)?\s+(\d{4})\b|\bin\s+(?:fiscal\s+(?:year\s+)?)?(\d{4})\b")


class NliUnavailable(RuntimeError):
    pass


def _load():
    global _nli, _labels
    with _lock:
        if _nli is not None:
            return _nli, _labels
        name = get_settings().nli_model
        try:
            from sentence_transformers import CrossEncoder

            try:
                _nli = CrossEncoder(name, device="cpu", local_files_only=True)
            except Exception:  # noqa: BLE001
                _nli = CrossEncoder(name, device="cpu")
        except Exception as exc:  # noqa: BLE001
            raise NliUnavailable(f"NLI model {name} could not be loaded: {type(exc).__name__}: {exc}") from exc
        # Label order comes from the model's own config, never assumed.
        _labels = {int(k): v.lower() for k, v in _nli.model.config.id2label.items()}
        log(logger, logging.INFO, "nli model loaded", model=name, labels=_labels)
        return _nli, _labels


def nli(premise: str, hypothesis: str) -> dict:
    model, labels = _load()
    probs = model.predict([(premise, hypothesis), (hypothesis, premise)], apply_softmax=True)
    out = {}
    for direction, row in zip(("a_to_b", "b_to_a"), probs):
        out[direction] = {labels[i]: round(float(p), 4) for i, p in enumerate(row)}
    c = max(out["a_to_b"].get("contradiction", 0), out["b_to_a"].get("contradiction", 0))
    e = min(out["a_to_b"].get("entailment", 0), out["b_to_a"].get("entailment", 0))
    out["contradiction"] = round(c, 4)
    out["mutual_entailment"] = round(e, 4)
    return out


def negations(text: str) -> int:
    return len(NEGATION_RE.findall(text))


def _bare_occurrence(text: str) -> bool:
    """An occurrence verb with no negation word in the few words before it ("we identified", not "we have not identified")."""
    for m in OCCURRENCE_RE.finditer(text):
        before = text[max(0, m.start() - 40):m.start()]
        if not NEGATOR_RE.search(before):
            return True
    return False


def polarity_flip(a: str, b: str) -> bool:
    """Strong rule: one statement asserts absence ("never", "no", "not") where the other asserts an occurrence.
    Idioms ("not limited to", "no assurance") are not absences, and a statement that itself asserts the occurrence
    ("identified a material weakness, which has been remediated and no longer exists") is not the absence side."""
    a2, b2 = IDIOM_RE.sub(" ", a), IDIOM_RE.sub(" ", b)
    abs_a, abs_b = bool(ABSENCE_RE.search(a2)), bool(ABSENCE_RE.search(b2))
    occ_a, occ_b = _bare_occurrence(a2), _bare_occurrence(b2)
    return (abs_a and not abs_b and occ_b and not occ_a) or (abs_b and not abs_a and occ_a and not occ_b)


def later_resolution(a: str, b: str) -> str | None:
    """A resolution verb in the later statement that the earlier one does not use ("remediated", "repaid")."""
    m = RESOLUTION_RE.search(b)
    if m and not RESOLUTION_RE.search(a):
        return m.group(0)
    return None


def later_event_after(b: str, earlier_end: date | None) -> str | None:
    """A date written next to an occurrence in the later statement that falls after the earlier period's end
    ("which occurred in November 2023" against a period ending in 2022)."""
    if earlier_end is None:
        return None
    for occ in OCCURRENCE_RE.finditer(b):
        for m in EVENT_DATE_RE.finditer(b[occ.start():occ.end() + 80]):
            if m.group(1):
                when = date(int(m.group(2)), MONTHS[m.group(1).lower()], 1)
            else:
                when = date(int(m.group(3)), 1, 1)
            if when > earlier_end:
                return m.group(0)
    return None


def negation_parity_differs(a: str, b: str) -> bool:
    """Weak signal only: negation counts differ in parity."""
    return (negations(a) % 2) != (negations(b) % 2)


def compare_text(a_text: str, b_text: str, a_modality: str, b_modality: str, *, use_nli: bool, run_nli: bool,
                 earlier_end: date | None = None) -> dict:
    """run_nli is decided by the caller from the temporal relation; use_nli is the global switch. earlier_end is the
    end of the earlier statement's period, used to tell a new event from a conflicting one."""
    res = {
        "polarity_flip": polarity_flip(a_text, b_text),
        "later_resolution": later_resolution(a_text, b_text),
        "later_event_after_earlier_period": later_event_after(b_text, earlier_end),
        "negation_parity_differs": negation_parity_differs(a_text, b_text),
        "modality_shift": None if a_modality == b_modality else f"{a_modality} -> {b_modality}",
        "nli": None,
        "nli_status": "disabled" if not use_nli else ("not run (temporal relation does not allow a contradiction)" if not run_nli else "ok"),
    }
    if use_nli and run_nli:
        try:
            res["nli"] = nli(a_text, b_text)
        except NliUnavailable as exc:
            res["nli_status"] = f"unavailable: {exc}"
    res["rules_contradiction"] = res["polarity_flip"]
    nli_c = (res["nli"] or {}).get("contradiction")
    res["nli_contradiction"] = None if nli_c is None else nli_c >= NLI_CONTRADICTION_THRESHOLD
    return res


def nli_enabled() -> bool:
    return bool(get_settings().nli_enabled)
