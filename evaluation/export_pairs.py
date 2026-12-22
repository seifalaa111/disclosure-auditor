"""Export the comparisons of investigation runs as a blind labelling sheet and a separate predictions file.

Usage: python evaluation/export_pairs.py <dataset_name> <run_id> [<run_id> ...] [--variant <name>]

Writes evaluation/real/<dataset>/sheet.md and sheet.jsonl (statements only, shuffled with a fixed seed) and
predictions.jsonl (the system's outcome per item, joined only by score_pairs.py). XBRL fact pairs are not labelled here:
their values are checked by numeric_fidelity.py.

With --variant, the existing blind sheet and its labels are left untouched: the runs' predictions go to
predictions_<variant>.jsonl (with export_meta_<variant>.json), and items the sheet does not hold go to
unlabelled_<variant>.jsonl, so a later engine can be rescored on the same labels without relabelling.
"""
from __future__ import annotations

import random
import sys

from common import EVAL, claim_key, commit_sha, item_id, read_jsonl, session_scope, write_json, write_jsonl
from sqlalchemy import select

from app.models import Claim, Comparison, Filing, Finding, Investigation, InvestigationRun

PRED = {"stable": "same", "potential_contradiction": "contradiction", "material_change": "change",
        "numerical_inconsistency": "numerical_inconsistency", "not_comparable": "not_comparable", "insufficient_evidence": "insufficient"}


def level_changes(numeric: dict) -> list[dict]:
    """Relative changes of level figures paired across periods (the input to the change threshold)."""
    out = []
    for p in (numeric or {}).get("pairs", []):
        e = p.get("earlier") or {}
        if p.get("relation") == "change" and (e.get("role") or "level") == "level":
            cmp = p  # NumberPair.as_dict spreads the comparison fields into the pair
            if cmp.get("relative_change") is not None or cmp.get("difference") is not None:
                out.append({"relative_change": cmp.get("relative_change"), "difference": cmp.get("difference"),
                            "unit_kind": e.get("unit_kind"), "within_tolerance": cmp.get("within_tolerance")})
    return out


def main(name: str, run_ids: list[int], variant: str | None = None) -> None:
    sheet, preds = [], []
    with session_scope() as s:
        acc = {f.id: f.accession_number for f in s.scalars(select(Filing))}
        meta = []
        for rid in run_ids:
            run = s.get(InvestigationRun, rid)
            inv = s.get(Investigation, run.investigation_id)
            meta.append({"run_id": rid, "investigation": inv.title, "topic": inv.topic_key, "run_number": run.run_number,
                         "config": {k: run.config_snapshot.get(k) for k in ("change_threshold", "point_threshold", "use_nli", "align_threshold")}})
            findings = {f.comparison_id: f for f in s.scalars(select(Finding).where(Finding.run_id == rid)) if f.comparison_id}
            for c in s.scalars(select(Comparison).where(Comparison.run_id == rid).order_by(Comparison.id)):
                if c.kind == "fact_pair":
                    continue
                ca = s.get(Claim, c.earlier_claim_id) if c.earlier_claim_id else None
                cb = s.get(Claim, c.later_claim_id) if c.later_claim_id else None
                f = findings.get(c.id)

                def side(cl: Claim | None, fy: int | None) -> dict:
                    if cl is None:
                        return {"fiscal_year": fy}
                    return {"fiscal_year": cl.fiscal_year, "section": cl.section_code, "text": cl.text,
                            "accession": acc[cl.filing_id], "key": claim_key(acc[cl.filing_id], cl.start_offset, cl.end_offset)}

                if c.kind == "text_pair" and (c.components or {}).get("found_by") == "filing_wide_search":
                    continue  # scored through the one-sided item whose counterpart it is (followup_comparison_id)
                if c.kind == "text_pair":
                    a, b = side(ca, c.earlier_fiscal_year), side(cb, c.later_fiscal_year)
                    iid = item_id("pair", inv.topic_key, a["key"], b["key"])
                    sheet.append({"id": iid, "type": "pair", "topic": inv.topic_key, "a": a, "b": b})
                    sem = c.semantic or {}
                    surfaced_via = None
                    if f is not None:
                        pred = PRED[f.category]
                    elif c.outcome == "stable":
                        pred = PRED["stable"]
                    else:
                        # Decided as a finding but stored inside another one: attached as context to the XBRL finding for
                        # the same figure, or folded into a duplicate with the same fingerprint. Without an NLI score the
                        # recorded rules-only category is the decision itself.
                        pred = PRED.get(sem.get("rules_only_category") or "stable", "same")
                        surfaced_via = "attached_to_xbrl_finding" if "attached to XBRL finding" in (c.outcome_reason or "") else "merged_into_duplicate"
                    preds.append({"id": iid, "run_id": rid, "comparison_id": c.id, "kind": c.kind, "outcome": c.outcome, "pred": pred,
                                  "category": f.category if f else None, "surfaced_via": surfaced_via, "reason": c.outcome_reason, "alignment_score": c.alignment_score,
                                  "temporal_relation": c.temporal_relation, "rules_only_category": (c.semantic or {}).get("rules_only_category"),
                                  "nli": (c.semantic or {}).get("nli"), "level_changes": level_changes(c.numeric), "a_key": a["key"], "b_key": b["key"]})
                else:
                    earlier_side = c.kind == "omission"
                    subj = ca if earlier_side else cb
                    other_fy = c.later_fiscal_year if earlier_side else c.earlier_fiscal_year
                    other_filing = next((x for x in (s.get(Filing, i) for i in inv.filing_ids) if x is not None and x.fiscal_year == other_fy), None)
                    st = side(subj, c.earlier_fiscal_year if earlier_side else c.later_fiscal_year)
                    iid = item_id("one", inv.topic_key, c.kind, st["key"])
                    sheet.append({"id": iid, "type": "one_sided", "topic": inv.topic_key, "direction": "earlier only" if earlier_side else "later only",
                                  "statement": st, "other_fiscal_year": other_fy,
                                  "other_filing_id": other_filing.id if other_filing else None,
                                  "other_accession": other_filing.accession_number if other_filing else None})
                    fu = (c.components or {}).get("followup_comparison_id")
                    fuc = s.get(Comparison, fu) if fu else None
                    pred = "absent" if c.outcome == "finding" else ("changed" if fuc is not None and fuc.outcome == "finding" else "present")
                    preds.append({"id": iid, "run_id": rid, "comparison_id": c.id, "kind": c.kind, "outcome": c.outcome,
                                  "pred": pred, "category": f.category if f else None, "followup_comparison_id": fu,
                                  "reason": c.outcome_reason, "key": st["key"]})
    out = EVAL / "real" / name
    if variant:
        labelled = {r["id"] for r in read_jsonl(out / "labels.jsonl")}
        write_jsonl(out / f"predictions_{variant}.jsonl", sorted(preds, key=lambda p: p["id"]))
        write_jsonl(out / f"unlabelled_{variant}.jsonl", [x for x in sheet if x["id"] not in labelled])
        write_jsonl(out / f"sheet_{variant}.jsonl", sheet)  # statements only, every item this variant produced
        write_json(out / f"export_meta_{variant}.json", {"runs": meta, "commit": commit_sha(), "items": len(sheet),
                                                          "in_labelled_sheet": sum(1 for x in sheet if x["id"] in labelled),
                                                          "not_in_labelled_sheet": sum(1 for x in sheet if x["id"] not in labelled)})
        print(f"{len(sheet)} items ({sum(1 for x in sheet if x['id'] in labelled)} labelled) -> {out} variant {variant}")
        return
    rnd = random.Random(20261222)
    order = list(range(len(sheet)))
    rnd.shuffle(order)
    sheet = [sheet[i] for i in order]
    write_jsonl(out / "sheet.jsonl", sheet)
    write_jsonl(out / "predictions.jsonl", sorted(preds, key=lambda p: p["id"]))
    write_json(out / "export_meta.json", {"runs": meta, "commit": commit_sha(), "items": len(sheet),
                                          "pairs": sum(1 for x in sheet if x["type"] == "pair"),
                                          "one_sided": sum(1 for x in sheet if x["type"] == "one_sided")})
    lines = [f"# Labelling sheet: {name}", "", "Statements only. Label with LABEL_GUIDE.md.", ""]
    for n, it in enumerate(sheet, 1):
        lines.append(f"## {n}. {it['id']} ({it['topic']}, {it['type']})")
        if it["type"] == "pair":
            lines += [f"A, FY{it['a']['fiscal_year']} Item {it['a'].get('section')}: {it['a'].get('text')}",
                      f"B, FY{it['b']['fiscal_year']} Item {it['b'].get('section')}: {it['b'].get('text')}", ""]
        else:
            st = it["statement"]
            lines += [f"{it['direction']}, FY{st['fiscal_year']} Item {st.get('section')}: {st.get('text')}",
                      f"Search FY{it['other_fiscal_year']} (filing {it['other_filing_id']}, {it['other_accession']})", ""]
    (out / "sheet.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{len(sheet)} items -> {out}")


if __name__ == "__main__":
    args = sys.argv[1:]
    v = None
    if "--variant" in args:
        k = args.index("--variant")
        v = args[k + 1]
        args = args[:k] + args[k + 2:]
    main(args[0], [int(x) for x in args[1:]], v)
