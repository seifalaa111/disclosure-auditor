"""Baselines against the engine, on the same labelled real items and the same scoring.

Usage: python evaluation/baselines.py
Writes evaluation/results/baselines.json and .md.

Pair decision (each labelled pair from the three real sets; gold "change" counts as worth surfacing):
  B0 majority     every pair is "same" (nothing surfaced).
  B1 text diff    "change" whenever the normalised wording differs (what a document diff shows an analyst).
  B2 figure diff  "change" whenever the currency and percent figures differ between the two statements.
  B3 embedding    "change" when the MiniLM cosine of the two statements is below 0.95, a value fixed before scoring.
  Engine          the system's decision, at the engine frozen for that set (held-out) and at c8 (development).
One-sided items (a statement found in one filing only):
  B4 exact match  "absent" unless the same normalised sentence occurs anywhere in the other filing's text.
  Engine          "absent" (candidate omission or new disclosure), "present" (found elsewhere) or "changed".
The baselines use only the statement text and the filings; they never see a label.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from common import EVAL, commit_sha, read_jsonl, session_scope, write_json

from app.models import FilingDocument  # noqa: E402
from app.processing.numbers import find_amounts  # noqa: E402
from app.retrieval.embeddings import embed  # noqa: E402
from sqlalchemy import select  # noqa: E402

SETS = {"costco": None, "target": None, "starbucks": None}
COSINE_SAME = 0.95
WORTH = {"change", "contradiction", "numerical_inconsistency", "insufficient"}


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w$%.]", " ", t.lower())).strip()


def figures(t: str) -> Counter:
    return Counter(round(a.value, 6) for a in find_amounts(t) if a.unit_kind in ("currency", "percent") and a.value is not None)


def prf(gold: list[bool], pred: list[bool]) -> dict:
    tp = sum(g and p for g, p in zip(gold, pred))
    fp = sum(p and not g for g, p in zip(gold, pred))
    fn = sum(g and not p for g, p in zip(gold, pred))
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"surfaced": tp + fp, "precision": p, "recall": r, "f1": f}


def pair_scores(gold: list[str], pred: list[str]) -> dict:
    acc = sum(g == p for g, p in zip(gold, pred)) / len(gold)
    surf = prf([g in WORTH for g in gold], [p in WORTH for p in pred])
    return {"accuracy": acc, **surf}


def main() -> None:
    out = {"commit": commit_sha(), "cosine_same": COSINE_SAME, "sets": {}}
    for name in SETS:
        base = EVAL / "real" / name
        sheet = {r["id"]: r for r in read_jsonl(base / "sheet.jsonl")}
        labels = {r["id"]: r for r in read_jsonl(base / "labels.jsonl")}
        held = {r["id"]: r for r in read_jsonl(base / "predictions.jsonl")}
        dev = {r["id"]: r for r in read_jsonl(base / "predictions_c8.jsonl")}
        pairs = [i for i, r in sheet.items() if r["type"] == "pair" and labels[i]["label"] != "misaligned"]
        gold = [labels[i]["label"] for i in pairs]
        a_txt = [sheet[i]["a"]["text"] for i in pairs]
        b_txt = [sheet[i]["b"]["text"] for i in pairs]
        va, vb = embed(a_txt), embed(b_txt)
        cos = [float((x * y).sum()) for x, y in zip(va, vb)]
        preds = {
            "B0 majority": ["same"] * len(pairs),
            "B1 text diff": ["same" if norm(a) == norm(b) else "change" for a, b in zip(a_txt, b_txt)],
            "B2 figure diff": ["change" if figures(a) != figures(b) else "same" for a, b in zip(a_txt, b_txt)],
            "B3 embedding": ["same" if c >= COSINE_SAME else "change" for c in cos],
            "Engine, held-out": [held[i]["pred"] for i in pairs],
        }
        both = [i for i in pairs if i in dev]
        res = {"pairs": len(pairs), "gold": dict(Counter(gold)),
               "pair": {k: pair_scores(gold, v) for k, v in preds.items()}}
        res["pair"]["Engine, c8 (development)"] = {**pair_scores([labels[i]["label"] for i in both], [dev[i]["pred"] for i in both]),
                                                   "items": len(both)}
        # One-sided.
        ones = [i for i, r in sheet.items() if r["type"] == "one_sided"]
        with session_scope() as s:
            texts = {}
            for i in ones:
                fid = sheet[i]["other_filing_id"]
                if fid not in texts:
                    docs = list(s.scalars(select(FilingDocument).where(FilingDocument.filing_id == fid)))
                    texts[fid] = norm(" ".join(d.canonical_text or "" for d in docs))
        og = [labels[i]["label"] for i in ones]
        b4 = ["present" if norm(sheet[i]["statement"]["text"]) in texts[sheet[i]["other_filing_id"]] else "absent" for i in ones]
        eng = [held[i]["pred"] for i in ones]
        dev1 = [dev[i]["pred"] for i in ones if i in dev]
        og_dev = [labels[i]["label"] for i in ones if i in dev]

        def one(gl: list[str], pl: list[str]) -> dict:
            flagged = [g for g, p in zip(gl, pl) if p == "absent"]
            gold_abs = sum(1 for g in gl if g == "absent")
            return {"flagged_absent": len(flagged), "absent_precision": (flagged.count("absent") / len(flagged)) if flagged else None,
                    "absent_recall": (flagged.count("absent") / gold_abs) if gold_abs else None,
                    "accuracy": sum(g == p for g, p in zip(gl, pl)) / len(gl) if gl else None}
        res["one_sided"] = {"items": len(ones), "gold": dict(Counter(og)), "B4 exact match": one(og, b4),
                            "Engine, held-out": one(og, eng), "Engine, c8 (development)": one(og_dev, dev1)}
        out["sets"][name] = res
    write_json(EVAL / "results" / "baselines.json", out)

    def f(x):
        return "n/a" if x is None else f"{x:.2f}"
    md = ["# Baselines against the engine\n", f"Commit {out['commit']}. Same labelled items and scoring as score_pairs.py. "
          f"B3 threshold fixed at cosine {COSINE_SAME} before scoring.\n"]
    for name, r in out["sets"].items():
        md.append(f"\n## {name} ({r['pairs']} pairs, gold {json.dumps(r['gold'], sort_keys=True)})\n")
        md.append("| System | Pair accuracy | Surfaced | Surfacing precision | Surfacing recall | F1 |\n|---|---|---|---|---|---|")
        for k, v in r["pair"].items():
            md.append(f"| {k} | {f(v['accuracy'])} | {v['surfaced']} | {f(v['precision'])} | {f(v['recall'])} | {f(v['f1'])} |")
        o = r["one_sided"]
        md.append(f"\nOne-sided ({o['items']} items, gold {json.dumps(o['gold'], sort_keys=True)}):\n")
        md.append("| System | Flagged absent | Absent precision | Absent recall | Accuracy |\n|---|---|---|---|---|")
        for k in ("B4 exact match", "Engine, held-out", "Engine, c8 (development)"):
            v = o[k]
            md.append(f"| {k} | {v['flagged_absent']} | {f(v['absent_precision'])} | {f(v['absent_recall'])} | {f(v['accuracy'])} |")
    (EVAL / "results" / "baselines.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
