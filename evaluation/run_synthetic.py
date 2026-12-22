"""Run the SYNTHETIC case set (evaluation/synthetic/cases.jsonl) through the engine's pair decision and score it.

Usage: python evaluation/run_synthetic.py
Writes evaluation/results/synthetic.json and .md. Each case goes through the same steps as a real text pair in a run
(claim extraction, claim periods, temporal relation, number pairing, text signals, the classifier), with a calendar
fiscal year. Alignment is not part of this set: each case is a pair given to the classifier directly. The cases and
their expected outcomes were written by the build agent and committed before this script first ran on them; they test
controlled inputs and are not evidence of accuracy on real filings.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from types import SimpleNamespace

from common import EVAL, commit_sha, read_jsonl, write_json

from app.claims.extractor import build_claim  # noqa: E402
from app.engine import classifier as C  # noqa: E402
from app.engine.numeric import pair_numbers  # noqa: E402
from app.engine.periods import FiscalCalendar  # noqa: E402
from app.engine.semantic import compare_text, nli_enabled  # noqa: E402
from app.engine.temporal_relation import allows_contradiction, claim_periods, relation  # noqa: E402

YE = {y: date(y, 12, 31) for y in range(2021, 2028)}
CAL = FiscalCalendar(YE)
SEC = SimpleNamespace(id=1, item_code="7", confidence=0.95)
TO_LABEL = {None: "same", C.MATERIAL_CHANGE: "change", C.POTENTIAL_CONTRADICTION: "contradiction",
            C.NUMERICAL_INCONSISTENCY: "numerical_inconsistency", C.NOT_COMPARABLE: "not_comparable",
            C.INSUFFICIENT_EVIDENCE: "insufficient"}
CLASSES = ["same", "change", "contradiction", "numerical_inconsistency", "not_comparable", "insufficient"]
SURFACED = {"change", "contradiction", "numerical_inconsistency", "insufficient"}


def claim(text: str, fy: int):
    d = build_claim(text, 0, len(text), SEC, (0, len(text)), filing_fy=fy, period_end=YE[fy], fact_spans=[])
    if d is None:
        return None
    return SimpleNamespace(text=text, modality=d.modality, period=d.period, numbers=d.numbers, scope=d.scope, subject=d.subject)


def decide(case: dict, use_nli: bool) -> tuple[str, str]:
    a, b = claim(case["a_text"], case["a_fy"]), claim(case["b_text"], case["b_fy"])
    if a is None or b is None:
        return "not_extracted", "a statement was not extracted as a claim, so no pair would be formed"
    pa, pb = claim_periods(a, b, CAL, YE[case["a_fy"]], YE[case["b_fy"]])
    rel = relation(a, b, pa, pb, CAL)
    pairing = pair_numbers(a.numbers, b.numbers, CAL, YE[case["a_fy"]], YE[case["b_fy"]], a_text=a.text, b_text=b.text)
    sem = compare_text(a.text, b.text, a.modality, b.modality, use_nli=use_nli, run_nli=allows_contradiction(rel), earlier_end=pa.end)
    dec = C.classify_text_pair(identical=False, ambiguous=False, a_modality=a.modality, b_modality=b.modality, a_scope=a.scope,
                               b_scope=b.scope, relation=rel, pairing=pairing, semantic=sem, threshold=0.05, use_nli=use_nli,
                               a_has_numbers=bool(a.numbers), b_has_numbers=bool(b.numbers), point_threshold=1.0)
    return TO_LABEL.get(dec.category, dec.category), "; ".join(dec.reasons)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f}


def score(cases: list[dict], preds: list[str]) -> dict:
    gold = [c["expected"] for c in cases]
    per_class = {}
    for k in CLASSES:
        tp = sum(g == k and p == k for g, p in zip(gold, preds))
        fp = sum(g != k and p == k for g, p in zip(gold, preds))
        fn = sum(g == k and p != k for g, p in zip(gold, preds))
        per_class[k] = {**prf(tp, fp, fn), "gold": gold.count(k), "predicted": preds.count(k)}
    by_type = defaultdict(lambda: [0, 0])
    for c, p in zip(cases, preds):
        by_type[c["type"]][0] += c["expected"] == p
        by_type[c["type"]][1] += 1
    conf = defaultdict(Counter)
    for g, p in zip(gold, preds):
        conf[g][p] += 1
    false_alarms = sum(g not in SURFACED and p in SURFACED for g, p in zip(gold, preds))
    return {"accuracy": sum(g == p for g, p in zip(gold, preds)) / len(gold), "per_class": per_class,
            "by_type": {t: {"correct": v[0], "cases": v[1]} for t, v in by_type.items()},
            "confusion": {g: dict(v) for g, v in conf.items()},
            "false_alarms": {"count": false_alarms, "of_cases_not_worth_surfacing": sum(g not in SURFACED for g in gold)}}


def fmt(x) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def main() -> None:
    cases = read_jsonl(EVAL / "synthetic" / "cases.jsonl")
    assert all(c["dataset"] == "SYNTHETIC" for c in cases)
    variants = {"rules_only": False}
    if nli_enabled():
        variants["nli_assisted"] = True
    out = {"dataset": "SYNTHETIC", "commit": commit_sha(), "cases": len(cases), "variants": {}}
    rows = []
    for name, use_nli in variants.items():
        res = [decide(c, use_nli) for c in cases]
        preds = [r[0] for r in res]
        out["variants"][name] = score(cases, preds)
        for c, (p, why) in zip(cases, res):
            rows.append({"variant": name, "id": c["id"], "type": c["type"], "expected": c["expected"], "pred": p, "reason": why})
    out["items"] = rows
    write_json(EVAL / "results" / "synthetic.json", out)
    md = [f"# SYNTHETIC case set: results\n", f"Commit {out['commit']}. {len(cases)} cases written by the build agent; "
          "controlled inputs, not evidence of accuracy on real filings.\n"]
    for name, s in out["variants"].items():
        md.append(f"\n## {name}\n\nAccuracy {s['accuracy']:.2f}. False alarms (surfaced when not worth surfacing): "
                  f"{s['false_alarms']['count']} of {s['false_alarms']['of_cases_not_worth_surfacing']}.\n")
        md.append("| Class | Gold | Predicted | Precision | Recall | F1 |\n|---|---|---|---|---|---|")
        for k, v in s["per_class"].items():
            md.append(f"| {k} | {v['gold']} | {v['predicted']} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1'])} |")
        md.append("\n| Case type | Correct |\n|---|---|")
        for t, v in s["by_type"].items():
            md.append(f"| {t} | {v['correct']} of {v['cases']} |")
        md.append("\nConfusion (expected rows, predicted columns): " + json.dumps(s["confusion"], sort_keys=True))
    md.append("\n## Disagreements\n\n| Variant | Case | Expected | Predicted | Engine reason |\n|---|---|---|---|---|")
    for r in rows:
        if r["expected"] != r["pred"]:
            md.append(f"| {r['variant']} | {r['id']} | {r['expected']} | {r['pred']} | {r['reason'][:160]} |")
    (EVAL / "results" / "synthetic.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    for name, s in out["variants"].items():
        print(name, "accuracy", round(s["accuracy"], 3), json.dumps(s["by_type"]), "false alarms", s["false_alarms"])


if __name__ == "__main__":
    main()
