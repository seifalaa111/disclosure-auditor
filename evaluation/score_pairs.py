"""Join blind labels with the system's predictions and compute the metrics. The only place the two files meet.

Usage: python evaluation/score_pairs.py <dataset_name> [--variant <name>]
Writes evaluation/results/<dataset>_pairs.json and .md (with a variant: <dataset>_<variant>_pairs.*). A variant scores
predictions_<variant>.jsonl against the same blind labels; labelled items the variant's runs no longer produce, and
items the runs produce that were never labelled, are counted and reported, never dropped silently.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict

from common import EVAL, read_jsonl, write_json

PAIR_CLASSES = ["same", "change", "contradiction", "numerical_inconsistency", "not_comparable", "insufficient"]
SURFACED = {"change", "contradiction", "numerical_inconsistency", "insufficient"}  # shown in the default findings list
SHOULD_SURFACE = {"change", "contradiction", "numerical_inconsistency", "insufficient"}
RULES_ONLY = {None: "same", "material_change": "change", "potential_contradiction": "contradiction",
              "numerical_inconsistency": "numerical_inconsistency", "not_comparable": "not_comparable", "insufficient_evidence": "insufficient"}


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f}


def per_class(gold: list[str], pred: list[str], classes: list[str]) -> dict:
    out = {}
    for c in classes:
        tp = sum(1 for g, p in zip(gold, pred) if g == c and p == c)
        fp = sum(1 for g, p in zip(gold, pred) if g != c and p == c)
        fn = sum(1 for g, p in zip(gold, pred) if g == c and p != c)
        out[c] = {**prf(tp, fp, fn), "gold": sum(1 for g in gold if g == c), "predicted": sum(1 for p in pred if p == c)}
    return out


def confusion(gold: list[str], pred: list[str]) -> dict:
    m: dict[str, Counter] = defaultdict(Counter)
    for g, p in zip(gold, pred):
        m[g][p] += 1
    return {g: dict(c) for g, c in sorted(m.items())}


def sweep_pred(p: dict, t: float, point: float = 1.0) -> str:
    """Prediction at change threshold t, holding every other rule fixed. A numeric change decision is recomputed from the
    stored relative changes of level figures (percentage points for rates); other decisions are kept."""
    lc = [x for x in p.get("level_changes") or [] if not x.get("within_tolerance")]

    def material(x: dict, thr: float) -> bool:
        if x.get("unit_kind") == "percent":
            return x.get("difference") is not None and abs(x["difference"]) >= point
        return x.get("relative_change") is not None and abs(x["relative_change"]) >= thr

    numeric_now = any(material(x, 0.05) for x in lc)
    if p["pred"] == "change" and numeric_now:
        return "change" if any(material(x, t) for x in lc) else "same"
    if p["pred"] == "same" and any(material(x, t) for x in lc):
        return "change"
    return p["pred"]


def fmt(x) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def main(name: str, variant: str | None = None) -> None:
    base = EVAL / "real" / name
    sheet = {r["id"]: r for r in read_jsonl(base / "sheet.jsonl")}
    labels = {r["id"]: r for r in read_jsonl(base / "labels.jsonl")}
    sfx = f"_{variant}" if variant else ""
    if variant:
        # Items a later engine produced and that were labelled afterwards (from unlabelled_<variant>.jsonl, blind).
        for r in read_jsonl(base / f"sheet{sfx}.jsonl") or read_jsonl(base / f"unlabelled{sfx}.jsonl"):
            if r["id"] in labels:
                sheet.setdefault(r["id"], r)
    preds = {r["id"]: r for r in read_jsonl(base / f"predictions{sfx}.jsonl")}
    meta = json.loads((base / f"export_meta{sfx}.json").read_text(encoding="utf-8"))
    missing = sorted(set(sheet) - set(labels))
    if missing:
        raise SystemExit(f"{len(missing)} items have no label: {missing[:5]}")
    coverage = {"labelled_items": len(sheet), "labelled_not_produced": sorted(set(sheet) - set(preds)),
                "produced_not_labelled": sorted(set(preds) - set(sheet))}
    sheet = {i: r for i, r in sheet.items() if i in preds}
    pairs = [i for i in sheet if sheet[i]["type"] == "pair"]
    ones = [i for i in sheet if sheet[i]["type"] == "one_sided"]
    res: dict = {"dataset": name, "variant": variant, "export": meta, "coverage": {**coverage,
                 "labelled_not_produced_count": len(coverage["labelled_not_produced"]),
                 "produced_not_labelled_count": len(coverage["produced_not_labelled"])},
                 "items": len(sheet), "pair_items": len(pairs), "one_sided_items": len(ones)}

    # Alignment: every pair the system made, judged as a counterpart or not.
    mis = [i for i in pairs if labels[i]["label"] == "misaligned"]
    res["alignment"] = {"pairs": len(pairs), "misaligned": len(mis), "precision": (len(pairs) - len(mis)) / len(pairs) if pairs else None}

    aligned = [i for i in pairs if labels[i]["label"] != "misaligned"]
    gold = [labels[i]["label"] for i in aligned]
    pred = [preds[i]["pred"] for i in aligned]
    res["pair_classes"] = per_class(gold, pred, PAIR_CLASSES)
    res["pair_confusion"] = confusion(gold, pred)
    res["pair_accuracy"] = sum(g == p for g, p in zip(gold, pred)) / len(gold) if gold else None
    sg = [g in SHOULD_SURFACE for g in gold]
    sp = [p in SURFACED for p in pred]
    res["pair_surfacing"] = prf(sum(a and b for a, b in zip(sg, sp)), sum(b and not a for a, b in zip(sg, sp)), sum(a and not b for a, b in zip(sg, sp)))

    # NLI ablation: the rules-only decision recorded next to each NLI-assisted one.
    ro = [RULES_ONLY.get(preds[i].get("rules_only_category"), "same") if preds[i]["outcome"] != "stable" or preds[i].get("rules_only_category") else "same" for i in aligned]
    res["nli_ablation"] = {"decisions_that_differ": sum(a != b for a, b in zip(ro, pred)),
                           "rules_only_accuracy": sum(g == p for g, p in zip(gold, ro)) / len(gold) if gold else None,
                           "nli_assisted_accuracy": res["pair_accuracy"],
                           "nli_scored_pairs": sum(1 for i in aligned if preds[i].get("nli"))}

    # Change threshold sensitivity on the labelled pairs.
    sweep = {}
    for t in (0.01, 0.025, 0.05, 0.10, 0.20):
        pt = [sweep_pred(preds[i], t) for i in aligned]
        spt = [p in SURFACED for p in pt]
        sweep[f"{t:.3f}"] = {**prf(sum(a and b for a, b in zip(sg, spt)), sum(b and not a for a, b in zip(sg, spt)), sum(a and not b for a, b in zip(sg, spt))),
                             "surfaced": sum(spt), "change_accuracy": sum(g == p for g, p in zip(gold, pt)) / len(gold)}
    res["threshold_sweep"] = sweep

    # One-sided: is the appearance or disappearance real?
    og = [labels[i]["label"] for i in ones]
    op = [preds[i]["pred"] for i in ones]
    routine = [bool(labels[i].get("routine")) for i in ones]
    res["one_sided_confusion"] = confusion(og, op)
    # Surfaced one-sided items: flagged as absent, or the counterpart found and its figures shown as changed.
    flagged = [i for i, p in zip(ones, op) if p == "absent"]
    changed = [i for i, p in zip(ones, op) if p == "changed"]
    cleared = [i for i, p in zip(ones, op) if p == "present"]
    res["one_sided"] = {
        "flagged": len(flagged),
        "flagged_truly_absent": sum(1 for i in flagged if labels[i]["label"] == "absent"),
        "flagged_truly_absent_not_routine": sum(1 for i in flagged if labels[i]["label"] == "absent" and not labels[i].get("routine")),
        "flagged_counterpart_changed": sum(1 for i in flagged if labels[i]["label"] == "changed"),
        "flagged_counterpart_present": sum(1 for i in flagged if labels[i]["label"] == "present"),
        "shown_as_changed": len(changed),
        "shown_as_changed_truly_changed": sum(1 for i in changed if labels[i]["label"] == "changed"),
        "cleared": len(cleared),
        "cleared_truly_present": sum(1 for i in cleared if labels[i]["label"] == "present"),
        "cleared_but_absent": sum(1 for i in cleared if labels[i]["label"] == "absent"),
        "cleared_but_changed": sum(1 for i in cleared if labels[i]["label"] == "changed"),
        "gold_absent": og.count("absent"), "gold_absent_routine": sum(1 for g, r in zip(og, routine) if g == "absent" and r),
        "gold_changed": og.count("changed"), "gold_present": og.count("present"),
    }
    o = res["one_sided"]
    o["absent_precision"] = o["flagged_truly_absent"] / o["flagged"] if o["flagged"] else None
    o["absent_recall"] = o["flagged_truly_absent"] / o["gold_absent"] if o["gold_absent"] else None
    o["present_precision"] = o["cleared_truly_present"] / o["cleared"] if o["cleared"] else None
    o["changed_recall"] = (o["shown_as_changed_truly_changed"] + o["flagged_counterpart_changed"]) / o["gold_changed"] if o["gold_changed"] else None

    # Everything shown to an analyst by default (pairs surfaced plus one-sided flagged): how much deserves review?
    shown = [i for i in aligned if preds[i]["pred"] in SURFACED] + flagged + changed + [i for i in mis if preds[i]["pred"] in SURFACED]
    worth = [i for i in shown if labels[i]["label"] in SHOULD_SURFACE or (labels[i]["label"] in ("absent", "changed") and not labels[i].get("routine"))]
    res["shown_to_analyst"] = {"items": len(shown), "worth_review": len(worth), "precision": len(worth) / len(shown) if shown else None}

    # Retrieval: share of retrieved statements that are on the investigation's topic (unique statements).
    topic_stmt: dict[str, dict[str, bool]] = defaultdict(dict)
    for i in pairs:
        s, lab = sheet[i], labels[i]
        topic_stmt[s["topic"]][s["a"]["key"]] = lab["a_on_topic"]
        topic_stmt[s["topic"]][s["b"]["key"]] = lab["b_on_topic"]
    for i in ones:
        s = sheet[i]
        topic_stmt[s["topic"]][s["statement"]["key"]] = labels[i]["on_topic"]
    res["retrieval_precision"] = {t: {"statements": len(v), "on_topic": sum(v.values()), "precision": sum(v.values()) / len(v)} for t, v in sorted(topic_stmt.items())}

    out = EVAL / "results"
    write_json(out / f"{name}{sfx}_pairs.json", res)
    cv = res["coverage"]
    md = [f"# Results: {name}" + (f" ({variant})" if variant else ""), "", f"Export commit {meta['commit']}; runs " + ", ".join(f"{r['run_id']} ({r['topic']})" for r in meta["runs"]) + ".", "",
          f"Items scored {res['items']}: {res['pair_items']} pairs, {res['one_sided_items']} one-sided. Labelled items {cv['labelled_items']}; "
          f"labelled but not produced by these runs {cv['labelled_not_produced_count']}; produced but never labelled {cv['produced_not_labelled_count']}.", "",
          f"Alignment precision {fmt(res['alignment']['precision'])} ({res['alignment']['misaligned']} of {res['alignment']['pairs']} pairs misaligned).", "",
          "| Class | Gold | Predicted | Precision | Recall | F1 |", "|---|---|---|---|---|---|"]
    for c, v in res["pair_classes"].items():
        md.append(f"| {c} | {v['gold']} | {v['predicted']} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1'])} |")
    md += ["", f"Pair accuracy {fmt(res['pair_accuracy'])}. Surfacing (shown by default vs worth surfacing): precision {fmt(res['pair_surfacing']['precision'])}, recall {fmt(res['pair_surfacing']['recall'])}, F1 {fmt(res['pair_surfacing']['f1'])}.", "",
           "Confusion (gold rows, predicted columns): " + json.dumps(res["pair_confusion"]), "",
           f"One-sided: {json.dumps(res['one_sided'])}", "", f"Shown to the analyst: {json.dumps(res['shown_to_analyst'])}", "",
           f"NLI ablation: {json.dumps(res['nli_ablation'])}", "", "| Change threshold | Surfaced | Precision | Recall | F1 |", "|---|---|---|---|---|"]
    for t, v in sweep.items():
        md.append(f"| {float(t) * 100:g}% | {v['surfaced']} | {fmt(v['precision'])} | {fmt(v['recall'])} | {fmt(v['f1'])} |")
    md += ["", "Retrieval precision: " + json.dumps(res["retrieval_precision"])]
    (out / f"{name}{sfx}_pairs.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[a.index("--variant") + 1] if "--variant" in a else None)
