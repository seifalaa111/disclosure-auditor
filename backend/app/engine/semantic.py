"""Semantic comparison of an aligned text pair: polarity and modality shifts (rules) and a local
NLI cross-encoder run in both directions. The NLI signal is optional (rules-only switch) and both
results are recorded so its contribution can be measured against the rules alone."""
from __future__ import annotations

import logging
import re
import threading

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


def polarity_flip(a: str, b: str) -> bool:
    """Strong rule: one statement asserts absence ("never", "no", "not") where the other asserts an occurrence."""
    abs_a, abs_b = bool(ABSENCE_RE.search(a)), bool(ABSENCE_RE.search(b))
    occ_a, occ_b = bool(OCCURRENCE_RE.search(a)), bool(OCCURRENCE_RE.search(b))
    return abs_a != abs_b and (occ_a or occ_b)


def negation_parity_differs(a: str, b: str) -> bool:
    """Weak signal only: negation counts differ in parity."""
    return (negations(a) % 2) != (negations(b) % 2)


def compare_text(a_text: str, b_text: str, a_modality: str, b_modality: str, *, use_nli: bool, run_nli: bool) -> dict:
    """run_nli is decided by the caller from the temporal relation; use_nli is the global switch."""
    res = {
        "polarity_flip": polarity_flip(a_text, b_text),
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
