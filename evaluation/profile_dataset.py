"""Profile the real evaluation data and the cost of producing it.

Usage: python evaluation/profile_dataset.py
Writes evaluation/results/dataset_profile.json and .md. Reads the database only.

Covers: the filings used (accession, fiscal year, form, size), statements (claims) per filing and their length
distribution, sentences repeated inside one filing (Item 7 against Item 8), records with problems (filings not
processed, documents without sections, figures with no value), label coverage per class and topic, processing time
per filing and run time per investigation (from job and run timestamps), and the recorded AI usage and cost.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter

from common import EVAL, commit_sha, read_jsonl, session_scope, write_json

from sqlalchemy import select  # noqa: E402

from app.claims.extractor import EXTRACTOR_VERSION  # noqa: E402
from app.models import Claim, Company, Filing, FilingDocument, FilingSection, IngestionJob, Investigation, InvestigationRun, ModelUsage  # noqa: E402
from app.processing.pipeline import PIPELINE_VERSION  # noqa: E402

COMPANIES = {"costco": "0000909832", "target": "0000027419", "starbucks": "0000829224"}
INVESTIGATIONS = {"costco": [7, 8], "target": [9], "starbucks": [10]}


def pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1) + 0.5))]


def secs(a, b) -> float | None:
    return (b - a).total_seconds() if a and b else None


def main() -> None:
    out = {"commit": commit_sha(), "extractor": EXTRACTOR_VERSION, "companies": {}}
    with session_scope() as s:
        for name, cik in COMPANIES.items():
            co = s.scalars(select(Company).where(Company.cik == cik)).first()
            invs = [s.get(Investigation, i) for i in INVESTIGATIONS[name]]
            fids = sorted({f for inv in invs for f in (inv.filing_ids or [])})
            filings = []
            for fid in fids:
                f = s.get(Filing, fid)
                docs = list(s.scalars(select(FilingDocument).where(FilingDocument.filing_id == fid)))
                claims = list(s.scalars(select(Claim).where(Claim.filing_id == fid, Claim.pipeline_version == EXTRACTOR_VERSION)))
                lens = [len(c.text) for c in claims]
                dup = sum(n - 1 for n in Counter(c.text_hash for c in claims).values() if n > 1)
                secs_n = sum(len(list(s.scalars(select(FilingSection.id).where(FilingSection.document_id == d.id, FilingSection.pipeline_version == PIPELINE_VERSION)))) for d in docs)
                no_value = sum(1 for c in claims for n in (c.numbers or []) if n.get("value") is None)
                jobs = list(s.scalars(select(IngestionJob).where(IngestionJob.filing_id == fid, IngestionJob.kind == "process_filing",
                                                                 IngestionJob.status == "succeeded").order_by(IngestionJob.id.desc())))
                filings.append({"filing_id": fid, "accession": f.accession_number, "fiscal_year": f.fiscal_year, "form": f.form,
                                "status": f.status, "documents": len(docs), "bytes": sum(d.byte_size or 0 for d in docs),
                                "canonical_chars": sum(len(d.canonical_text or "") for d in docs), "sections": secs_n,
                                "claims": len(claims), "claims_with_figures": sum(1 for c in claims if c.numbers),
                                "claim_chars": {"median": statistics.median(lens) if lens else None, "p95": pct(lens, 0.95), "max": max(lens) if lens else None},
                                "repeated_sentences": dup, "figures_without_value": no_value,
                                "processing_seconds_last": secs(jobs[0].started_at, jobs[0].finished_at) if jobs else None})
            runs = []
            for inv in invs:
                for r in s.scalars(select(InvestigationRun).where(InvestigationRun.investigation_id == inv.id, InvestigationRun.status == "succeeded")
                                   .order_by(InvestigationRun.id.desc())).all()[:1]:
                    runs.append({"investigation": inv.id, "topic": inv.topic_key, "run_id": r.id, "seconds": secs(r.started_at, r.finished_at),
                                 "comparisons": (r.counts or {}).get("comparisons"), "findings": (r.counts or {}).get("findings")})
            base = EVAL / "real" / name
            labels = read_jsonl(base / "labels.jsonl")
            sheet = {r["id"]: r for r in read_jsonl(base / "sheet.jsonl")}
            for p in (base / "sheet_c8.jsonl",):
                for r in read_jsonl(p):
                    sheet.setdefault(r["id"], r)
            topic_cov = Counter((sheet[l["id"]]["topic"], l["label"]) for l in labels if l["id"] in sheet)
            out["companies"][name] = {"company": co.name if co else cik, "cik": cik, "filings": filings, "latest_runs": runs,
                                      "labels": {"items": len(labels), "by_label": dict(Counter(l["label"] for l in labels)),
                                                 "by_topic_and_label": {f"{t}/{lab}": n for (t, lab), n in sorted(topic_cov.items())},
                                                 "routine_absent": sum(1 for l in labels if l.get("routine")),
                                                 "off_topic_statements": sum(1 for l in labels if l.get("on_topic") is False or l.get("a_on_topic") is False or l.get("b_on_topic") is False)}}
        usage = list(s.scalars(select(ModelUsage)))
        out["ai_usage"] = {"calls": len(usage), "by_provider": dict(Counter(u.provider for u in usage)),
                           "failed": sum(1 for u in usage if getattr(u, "error_kind", None)),
                           "input_tokens": sum(u.input_tokens or 0 for u in usage), "output_tokens": sum(u.output_tokens or 0 for u in usage),
                           "cost_usd_estimate_recorded": round(sum(u.cost_usd_estimate or 0 for u in usage if u.cost_usd_estimate is not None), 6)}
    write_json(EVAL / "results" / "dataset_profile.json", out)
    md = ["# Real evaluation data: profile, processing time and cost\n", f"Commit {out['commit']}, extractor {out['extractor']}.\n"]
    for name, c in out["companies"].items():
        md.append(f"\n## {c['company']} (CIK {c['cik']})\n")
        md.append("| Filing | FY | Form | Size (bytes) | Text chars | Sections | Statements | With figures | Median / p95 chars | Repeated | Figures without value | Processing (s) |")
        md.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for f in c["filings"]:
            md.append(f"| {f['accession']} | {f['fiscal_year']} | {f['form']} | {f['bytes']:,} | {f['canonical_chars']:,} | {f['sections']} | {f['claims']} | "
                      f"{f['claims_with_figures']} | {f['claim_chars']['median']} / {f['claim_chars']['p95']} | {f['repeated_sentences']} | "
                      f"{f['figures_without_value']} | {f['processing_seconds_last'] and round(f['processing_seconds_last'], 1)} |")
        for r in c["latest_runs"]:
            md.append(f"\nInvestigation {r['investigation']} ({r['topic']}), run {r['run_id']}: {r['seconds'] and round(r['seconds'], 1)} s, "
                      f"{r['comparisons']} comparisons, {r['findings']} findings.")
        lb = c["labels"]
        md.append(f"\nLabels: {lb['items']} items {json.dumps(lb['by_label'], sort_keys=True)}; by topic {json.dumps(lb['by_topic_and_label'], sort_keys=True)}; "
                  f"routine absences {lb['routine_absent']}; items with an off-topic statement {lb['off_topic_statements']}.")
    u = out["ai_usage"]
    md.append(f"\n## AI usage recorded by the application\n\n{u['calls']} calls {json.dumps(u['by_provider'], sort_keys=True)}, "
              f"{u['failed']} failed, {u['input_tokens']:,} input and {u['output_tokens']:,} output tokens, recorded cost estimate "
              f"${u['cost_usd_estimate_recorded']} (free tiers record 0).")
    (EVAL / "results" / "dataset_profile.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
