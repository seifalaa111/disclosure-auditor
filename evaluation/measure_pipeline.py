"""Pipeline measurements on the real evaluation runs: numeric fidelity, evidence coverage and retrieval recall.

Usage: python evaluation/measure_pipeline.py <name> <run_id> [<run_id> ...]
Writes evaluation/results/<name>_pipeline.json and .md. Reads the database only.

Numeric fidelity. Every figure extracted from the run's filings is checked two ways:
  - provenance: the document text at the figure's character offsets equals the figure as extracted;
  - XBRL agreement: a figure linked to an inline XBRL fact (the company's own machine-readable tag on that number) has
    the fact's value within rounding, and the same currency. This is a check against the filer's data, not a label.
Evidence coverage. For every finding of the runs: evidence rows exist for each side the category needs, every quote is
marked verified, and the quote equals the document text at its stored offsets when re-read now.
Retrieval recall, against a keyword reference set (not human-labelled). In each target section of each filing, every
prose sentence of at least 40 characters that names the topic (TOPIC_REFERENCE below) is a reference sentence. It is
counted as extracted when a claim covers it, and retrieved when that claim was compared in the run (paired or reported
one-sided). Retrieval keeps the 40 best claims per filing by design, so recall below 1.00 is expected; the missed
sentences are listed for inspection.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict

from common import EVAL, commit_sha, session_scope, write_json

from sqlalchemy import select  # noqa: E402

from app.claims.extractor import EXTRACTOR_VERSION, TARGET_ITEMS  # noqa: E402
from app.claims.sentences import split_sentences  # noqa: E402
from app.models import (Claim, Comparison, FilingDocument, FilingSection, FinancialFact, Finding, FindingEvidence,  # noqa: E402
                        Investigation, InvestigationRun)
from app.processing.pipeline import PIPELINE_VERSION  # noqa: E402

TOPIC_REFERENCE = {
    "debt": re.compile(r"\b(credit facilit\w*|senior notes|commercial paper|term loans?|long-term debt|borrowings?|indebtedness|revolving credit)\b", re.I),
    "capital_returns": re.compile(r"\b(dividends?|repurchase[ds]?|repurchases|buybacks?)\b", re.I),
}
TWO_SIDED = {"material_change", "potential_contradiction", "numerical_inconsistency", "insufficient_evidence", "not_comparable"}


def numeric_fidelity(s, filing_ids: set[int]) -> dict:
    texts = {d.id: d.canonical_text or "" for d in s.scalars(select(FilingDocument).where(FilingDocument.filing_id.in_(filing_ids)))}
    claims = list(s.scalars(select(Claim).where(Claim.filing_id.in_(filing_ids), Claim.pipeline_version == EXTRACTOR_VERSION)))
    facts = {f.id: f for f in s.scalars(select(FinancialFact).where(FinancialFact.filing_id.in_(filing_ids)))}
    total = span_ok = linked = agree = cur_ok = by_convention = 0
    bad_span, disagree = [], []
    for c in claims:
        text = texts.get(c.document_id, "")
        for n in c.numbers or []:
            total += 1
            if text[n["start"]:n["end"]] == n["raw"]:
                span_ok += 1
            else:
                bad_span.append({"claim_id": c.id, "raw": n["raw"], "found": text[n["start"]:n["end"]]})
            f = facts.get(n.get("fact_id")) if n.get("fact_id") else None
            if f is None or n.get("value") is None:
                continue
            linked += 1
            tol = max(float(n.get("tolerance") or 0), float(f.tolerance or 0))
            v, fv = abs(float(n["value"])), abs(float(f.value_float))
            if n.get("unit_kind") == "percent" and (f.unit or "").lower() == "pure":
                v, tol = v / 100, tol / 100  # XBRL stores 2.62% as the pure number 0.0262
            ok = abs(v - fv) <= tol + 1e-9
            # Document convention: "(in millions)" figures written as "$953" and tagged with scale 6.
            conv = None if ok else next((k for k in (3, 6, 9) if v and abs(v * 10 ** k - fv) <= max(tol, 0.5) * 10 ** k + 1e-9), None)
            agree += ok
            by_convention += conv is not None
            same_cur = (n.get("currency") or "") in (f.unit or "") if n.get("unit_kind") == "currency" else True
            cur_ok += same_cur
            if (not ok and conv is None) or not same_cur:
                disagree.append({"claim_id": c.id, "raw": n["raw"], "value": n["value"], "fact": f.concept, "fact_value": f.value,
                                 "fact_unit": f.unit, "sentence": c.text[:200]})
    return {"claims": len(claims), "figures": total, "provenance_exact": span_ok, "provenance_rate": span_ok / total if total else None,
            "linked_to_xbrl": linked, "xbrl_value_agrees": agree, "xbrl_value_rate": agree / linked if linked else None,
            "xbrl_scale_by_document_convention": by_convention,
            "xbrl_agrees_with_convention_rate": (agree + by_convention) / linked if linked else None,
            "xbrl_currency_agrees": cur_ok, "provenance_failures": bad_span[:20], "xbrl_disagreements": disagree[:30]}


def evidence_coverage(s, run_ids: list[int]) -> dict:
    findings = list(s.scalars(select(Finding).where(Finding.run_id.in_(run_ids))))
    texts: dict[int, str] = {}
    complete = verified_all = requote_ok = quotes = 0
    problems = []
    by_cat = Counter()
    for f in findings:
        ev = list(s.scalars(select(FindingEvidence).where(FindingEvidence.finding_id == f.id)))
        roles = {e.role for e in ev}
        need = {"earlier", "later"} if f.category in TWO_SIDED else ({"earlier"} if f.category == "omission" else {"later"})
        if f.category == "omission" and not f.earlier_claim_id and f.later_claim_id:
            need = {"later"}
        # A one-sided finding (a statement with no counterpart in the other filing) quotes the side it was found in;
        # the closest statement on the other side is shown as context. Only a pair needs both sides.
        if f.category in TWO_SIDED and bool(f.earlier_claim_id) != bool(f.later_claim_id):
            need = {"earlier"} if f.earlier_claim_id else {"later"}
        ok_roles = need <= roles
        all_verified = bool(ev) and all(e.verified for e in ev)
        for e in ev:
            if e.document_id not in texts:
                d = s.get(FilingDocument, e.document_id)
                texts[e.document_id] = (d.canonical_text or "") if d else ""
            quotes += 1
            same = texts[e.document_id][e.start_offset:e.end_offset] == e.quote
            requote_ok += same
            if not same:
                problems.append({"finding_id": f.id, "role": e.role, "reason": "quote differs from the document at its offsets"})
        complete += ok_roles
        verified_all += all_verified
        by_cat[f.category] += 1
        if not ok_roles:
            problems.append({"finding_id": f.id, "category": f.category, "reason": f"evidence roles {sorted(roles)}, needed {sorted(need)}"})
        elif not all_verified:
            problems.append({"finding_id": f.id, "category": f.category, "reason": "an evidence quote is not marked verified"})
    n = len(findings)
    return {"findings": n, "by_category": dict(by_cat), "evidence_complete": complete, "all_quotes_verified": verified_all,
            "quotes": quotes, "quotes_match_document": requote_ok,
            "coverage_rate": complete / n if n else None, "verified_rate": verified_all / n if n else None,
            "requote_rate": requote_ok / quotes if quotes else None, "problems": problems[:30]}


def retrieval_recall(s, run: InvestigationRun, inv: Investigation) -> dict | None:
    ref_re = TOPIC_REFERENCE.get(inv.topic_key)
    if ref_re is None:
        return None
    comps = list(s.scalars(select(Comparison).where(Comparison.run_id == run.id)))
    retrieved: set[int] = set()
    for c in comps:
        if (c.components or {}).get("found_by") == "filing_wide_search":
            continue
        retrieved.update(i for i in (c.earlier_claim_id, c.later_claim_id) if i)
    out = {"run_id": run.id, "topic": inv.topic_key, "filings": []}
    for fid in inv.filing_ids or []:
        docs = list(s.scalars(select(FilingDocument).where(FilingDocument.filing_id == fid, FilingDocument.document_type == "primary")))
        if not docs:
            continue
        d = docs[0]
        text = d.canonical_text or ""
        secs = list(s.scalars(select(FilingSection).where(FilingSection.document_id == d.id, FilingSection.pipeline_version == PIPELINE_VERSION,
                                                           FilingSection.item_code.in_(TARGET_ITEMS))))
        claims = list(s.scalars(select(Claim).where(Claim.document_id == d.id, Claim.pipeline_version == EXTRACTOR_VERSION)))
        spans = sorted((c.start_offset, c.end_offset, c.id) for c in claims)
        seen: set[tuple[int, int]] = set()
        ref = extracted = got = 0
        missed_extract, missed_retrieve = [], []
        for sec in secs:
            pos = sec.start_offset
            for line in text[sec.start_offset:sec.end_offset].split("\n"):
                start = pos
                pos += len(line) + 1
                if "|" in line or len(line) < 40:
                    continue
                for a, b, sent in split_sentences(line, base=start):
                    if len(sent) < 40 or (a, b) in seen or not ref_re.search(sent):
                        continue
                    seen.add((a, b))
                    ref += 1
                    cid = next((i for (x, y, i) in spans if x < b and a < y), None)
                    if cid is None:
                        missed_extract.append(sent[:220])
                        continue
                    extracted += 1
                    if cid in retrieved:
                        got += 1
                    else:
                        missed_retrieve.append(sent[:220])
        out["filings"].append({"filing_id": fid, "reference_sentences": ref, "extracted": extracted, "retrieved": got,
                               "extraction_rate": extracted / ref if ref else None, "recall": got / ref if ref else None,
                               "recall_of_extracted": got / extracted if extracted else None,
                               "not_extracted_sample": missed_extract[:12], "not_retrieved_sample": missed_retrieve[:12]})
    return out


def fmt(x) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def main() -> None:
    name, run_ids = sys.argv[1], [int(x) for x in sys.argv[2:]]
    with session_scope() as s:
        runs = [s.get(InvestigationRun, r) for r in run_ids]
        invs = [s.get(Investigation, r.investigation_id) for r in runs]
        filing_ids = {f for inv in invs for f in (inv.filing_ids or [])}
        res = {"commit": commit_sha(), "extractor": EXTRACTOR_VERSION, "runs": run_ids,
               "numeric_fidelity": numeric_fidelity(s, filing_ids), "evidence_coverage": evidence_coverage(s, run_ids),
               "retrieval_recall": [x for x in (retrieval_recall(s, r, i) for r, i in zip(runs, invs)) if x]}
    write_json(EVAL / "results" / f"{name}_pipeline.json", res)
    nf, ec = res["numeric_fidelity"], res["evidence_coverage"]
    md = [f"# {name}: pipeline measurements\n", f"Commit {res['commit']}, extractor {res['extractor']}, runs {', '.join(map(str, run_ids))}.\n",
          "## Numeric fidelity\n",
          f"{nf['figures']} figures in {nf['claims']} claims. Provenance exact (document text at the offsets equals the figure): "
          f"{nf['provenance_exact']} of {nf['figures']} ({fmt(nf['provenance_rate'])}). Linked to an inline XBRL fact: {nf['linked_to_xbrl']}; "
          f"value agrees within rounding: {nf['xbrl_value_agrees']} ({fmt(nf['xbrl_value_rate'])}); "
          f"differs only by the document's stated scale (a figure written as $953 under an \"in millions\" heading, stored as written): "
          f"{nf['xbrl_scale_by_document_convention']}; agrees once that scale is applied: {fmt(nf['xbrl_agrees_with_convention_rate'])}; "
          f"currency agrees: {nf['xbrl_currency_agrees']}.\n",
          "## Evidence coverage\n",
          f"{ec['findings']} findings {json.dumps(ec['by_category'], sort_keys=True)}. Evidence for every side the category needs: "
          f"{ec['evidence_complete']} ({fmt(ec['coverage_rate'])}); all quotes verified: {ec['all_quotes_verified']} ({fmt(ec['verified_rate'])}); "
          f"quotes equal to the document text at their offsets when re-read: {ec['quotes_match_document']} of {ec['quotes']} ({fmt(ec['requote_rate'])}).\n",
          "## Retrieval recall (keyword reference set, not human-labelled)\n",
          "| Run | Topic | Filing | Reference sentences | Extracted as claims | Retrieved | Recall |\n|---|---|---|---|---|---|---|"]
    for rr in res["retrieval_recall"]:
        for f in rr["filings"]:
            md.append(f"| {rr['run_id']} | {rr['topic']} | {f['filing_id']} | {f['reference_sentences']} | {f['extracted']} | {f['retrieved']} | {fmt(f['recall'])} |")
    if nf["xbrl_disagreements"]:
        md.append("\n## XBRL disagreements\n")
        for d in nf["xbrl_disagreements"]:
            md.append(f"- claim {d['claim_id']}: {d['raw']} vs {d['fact']} = {d['fact_value']} {d['fact_unit']}. {d['sentence']}")
    if ec["problems"]:
        md.append("\n## Evidence problems\n")
        for p in ec["problems"]:
            md.append(f"- {json.dumps(p, sort_keys=True)}")
    (EVAL / "results" / f"{name}_pipeline.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"numeric": {k: nf[k] for k in ("figures", "provenance_rate", "linked_to_xbrl", "xbrl_value_rate", "xbrl_currency_agrees")},
                      "evidence": {k: ec[k] for k in ("findings", "coverage_rate", "verified_rate", "requote_rate")},
                      "recall": [(rr["run_id"], f["filing_id"], f["reference_sentences"], f["extracted"], f["retrieved"]) for rr in res["retrieval_recall"] for f in rr["filings"]]}))


if __name__ == "__main__":
    main()
