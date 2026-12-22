"""Item counts against distinct-text counts. A 10-K often repeats a sentence in Item 7 and Item 8, so one statement
can appear as two sheet items and one engine error can be counted twice.

Usage: python evaluation/distinct_items.py <dataset> [--variant <name>]
Prints, per dataset: items and distinct texts (pairs keyed by the normalised earlier and later text, one-sided items by
the normalised statement), and the disagreements with the labels counted both ways.
"""
from __future__ import annotations

import json
import re
import sys

from common import EVAL, read_jsonl


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w$%.,]", " ", t.lower())).strip()


def main() -> None:
    name = sys.argv[1]
    variant = sys.argv[sys.argv.index("--variant") + 1] if "--variant" in sys.argv else None
    base = EVAL / "real" / name
    sheet = {r["id"]: r for r in read_jsonl(base / "sheet.jsonl")}
    if variant:
        for r in read_jsonl(base / f"sheet_{variant}.jsonl"):
            sheet.setdefault(r["id"], r)
    labels = {r["id"]: r["label"] for r in read_jsonl(base / "labels.jsonl")}
    preds = {r["id"]: r["pred"] for r in read_jsonl(base / (f"predictions_{variant}.jsonl" if variant else "predictions.jsonl"))}

    def key(it: dict) -> str:
        if it["type"] == "pair":
            return "pair|" + norm(it["a"]["text"]) + "|" + norm(it["b"]["text"])
        return "one|" + it.get("direction", "") + "|" + norm(it["statement"]["text"])

    items = {"pair": set(), "one_sided": set()}
    distinct = {"pair": set(), "one_sided": set()}
    wrong_items, wrong_distinct = 0, set()
    pair_wrong_items, pair_wrong_distinct = 0, set()
    for i, it in sheet.items():
        if i not in preds or i not in labels:
            continue  # a rescore may not produce every labelled item; score_pairs reports those counts
        items[it["type"]].add(i)
        distinct[it["type"]].add(key(it))
        if i in labels and i in preds and labels[i] != preds[i]:
            wrong_items += 1
            wrong_distinct.add(key(it) + "|" + labels[i] + ">" + preds[i])
            if it["type"] == "pair":
                pair_wrong_items += 1
                pair_wrong_distinct.add(key(it))
    print(json.dumps({"dataset": name, "variant": variant,
                      "pairs": {"items": len(items["pair"]), "distinct": len(distinct["pair"])},
                      "one_sided": {"items": len(items["one_sided"]), "distinct": len(distinct["one_sided"])},
                      "disagreements": {"items": wrong_items, "distinct": len(wrong_distinct)},
                      "pair_accuracy": {"items": round(1 - pair_wrong_items / len(items["pair"]), 3) if items["pair"] else None,
                                        "distinct": round(1 - len(pair_wrong_distinct) / len(distinct["pair"]), 3) if distinct["pair"] else None}}))


if __name__ == "__main__":
    main()
