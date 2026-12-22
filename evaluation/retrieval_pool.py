"""Retrieval baselines: keyword only (BM25) and meaning only (MiniLM dense) against the hybrid retrieval the
product uses, judged on a pooled, blind relevance sheet.

Usage:
  python evaluation/retrieval_pool.py export   writes evaluation/real/retrieval/pool.jsonl, pool.md and runs.json
  python evaluation/retrieval_pool.py score    reads labels.jsonl and writes evaluation/results/retrieval.json and .md

For each (filing, topic) in POOLS, each system returns its top K claims for the topic, with the same section filter the
product applies. The union of the three lists is the pool. The pool sheet lists statements only, in an order fixed by a
hash of the claim key, with no system, rank or score, so the annotator cannot tell who retrieved what. Labels say
whether each statement is on the topic (LABEL_GUIDE.md, "Topic relevance"). Recall is measured within the pool
(pooled recall, as in TREC-style evaluation): relevant statements that none of the three systems found are not counted.
"""
from __future__ import annotations

import hashlib
import math
import sys

from common import EVAL, commit_sha, read_jsonl, session_scope, write_json, write_jsonl

from sqlalchemy import select  # noqa: E402

from app.claims.extractor import EXTRACTOR_VERSION  # noqa: E402
from app.models import Claim, Filing  # noqa: E402
from app.retrieval.embeddings import embed  # noqa: E402
from app.retrieval.hybrid import _bm25, _vectors, search_topic  # noqa: E402
from app.retrieval.topics import TOPICS, fts_query  # noqa: E402

K = 20
POOLS = [(78, "debt"), (358, "debt"), (382, "debt"), (78, "capital_returns")]  # Costco FY2026, Target FY2025, Starbucks FY2026
OUT = EVAL / "real" / "retrieval"


def in_sections(c: Claim, sections) -> bool:
    return not sections or c.section_code in sections or (c.section_code.startswith("8") and "8" in sections)


def lists_for(s, filing: Filing, topic) -> dict[str, list[int]]:
    claims = {c.id: c for c in s.scalars(select(Claim).where(Claim.filing_id == filing.id, Claim.pipeline_version == EXTRACTOR_VERSION))}
    ids, mat = _vectors(s, list(claims))
    qv = embed([topic.query])[0]
    sims = mat @ qv
    dense = [cid for cid, _ in sorted(zip(ids, sims), key=lambda x: -x[1]) if in_sections(claims[cid], topic.sections)][:K]
    bm = [cid for cid in _bm25(s, filing.id, fts_query(topic)) if cid in claims and in_sections(claims[cid], topic.sections)][:K]
    hits, _ = search_topic(s, filing, topic, k=K)
    return {"keyword only (BM25)": bm, "meaning only (dense)": dense, "hybrid (product)": [h.claim_id for h in hits]}


def key_of(c: Claim, acc: str) -> str:
    return f"{acc}:{c.start_offset}-{c.end_offset}"


def export() -> None:
    sheet, runs = [], []
    with session_scope() as s:
        for fid, tkey in POOLS:
            f = s.get(Filing, fid)
            topic = TOPICS[tkey]
            lists = lists_for(s, f, topic)
            keys = {}
            for cid in {c for v in lists.values() for c in v}:
                c = s.get(Claim, cid)
                keys[cid] = key_of(c, f.accession_number)
                iid = hashlib.sha1(f"{tkey}|{keys[cid]}".encode()).hexdigest()[:10]
                sheet.append({"id": iid, "topic": tkey, "filing_id": fid, "fiscal_year": f.fiscal_year, "section": c.section_code,
                              "key": keys[cid], "text": c.text})
            runs.append({"filing_id": fid, "accession": f.accession_number, "topic": tkey,
                         "lists": {k: [keys[c] for c in v] for k, v in lists.items()}})
    sheet.sort(key=lambda r: hashlib.sha1(r["id"].encode()).hexdigest())
    write_jsonl(OUT / "pool.jsonl", sheet)
    write_json(OUT / "runs.json", {"commit": commit_sha(), "extractor": EXTRACTOR_VERSION, "k": K, "runs": runs})
    lines = ["# Retrieval pool: label each statement on topic or not\n", "Statements only. Topic definitions: LABEL_GUIDE.md, Topic relevance.\n"]
    for n, r in enumerate(sheet, 1):
        lines.append(f"{n}. {r['id']} ({r['topic']}, FY{r['fiscal_year']} Item {r['section']}): {r['text']}")
    (OUT / "pool.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(len(sheet), "pooled statements")


def score() -> None:
    sheet = {(r["topic"], r["key"]): r for r in read_jsonl(OUT / "pool.jsonl")}
    labels = {r["id"]: r["on_topic"] for r in read_jsonl(OUT / "labels.jsonl")}
    runs = (EVAL / "real" / "retrieval" / "runs.json")
    import json
    meta = json.loads(runs.read_text(encoding="utf-8"))
    out = {"commit": commit_sha(), "pool_commit": meta["commit"], "k": meta["k"], "pools": [], "overall": {}}
    agg: dict[str, dict[str, float]] = {}
    for r in meta["runs"]:
        rel_all = {k for (t, k), row in sheet.items() if t == r["topic"] and row["filing_id"] == r["filing_id"] and labels[row["id"]]}
        pool = {"filing_id": r["filing_id"], "topic": r["topic"], "relevant_in_pool": len(rel_all), "systems": {}}
        for name, keys in r["lists"].items():
            rel = [labels[sheet[(r["topic"], k)]["id"]] for k in keys]
            m = {}
            for at in (5, 10, 20):
                m[f"p@{at}"] = sum(rel[:at]) / min(at, len(rel)) if rel else None
            m["pooled_recall@20"] = sum(rel[:20]) / len(rel_all) if rel_all else None
            dcg = sum(1 / math.log2(i + 2) for i, x in enumerate(rel[:20]) if x)
            idcg = sum(1 / math.log2(i + 2) for i in range(min(20, len(rel_all))))
            m["ndcg@20"] = dcg / idcg if idcg else None
            m["returned"] = len(keys)
            pool["systems"][name] = m
            for k2, v in m.items():
                if v is not None and k2 != "returned":
                    agg.setdefault(name, {}).setdefault(k2, []).append(v)
        out["pools"].append(pool)
    out["overall"] = {n: {k: sum(v) / len(v) for k, v in d.items()} for n, d in agg.items()}
    write_json(EVAL / "results" / "retrieval.json", out)

    def f(x):
        return "n/a" if x is None else f"{x:.2f}"
    md = ["# Retrieval: keyword only and meaning only against hybrid\n",
          f"Pool built at {out['pool_commit']}, top {out['k']} per system, blind labels. Pooled recall counts relevant statements "
          "found by any of the three systems.\n", "## Mean over the pools\n",
          "| System | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |\n|---|---|---|---|---|---|"]
    for n, m in out["overall"].items():
        md.append(f"| {n} | {f(m.get('p@5'))} | {f(m.get('p@10'))} | {f(m.get('p@20'))} | {f(m.get('pooled_recall@20'))} | {f(m.get('ndcg@20'))} |")
    for p in out["pools"]:
        md.append(f"\n## Filing {p['filing_id']}, {p['topic']} ({p['relevant_in_pool']} relevant in the pool)\n")
        md.append("| System | Returned | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |\n|---|---|---|---|---|---|---|")
        for n, m in p["systems"].items():
            md.append(f"| {n} | {m['returned']} | {f(m['p@5'])} | {f(m['p@10'])} | {f(m['p@20'])} | {f(m['pooled_recall@20'])} | {f(m['ndcg@20'])} |")
    (EVAL / "results" / "retrieval.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md[:8]))


if __name__ == "__main__":
    {"export": export, "score": score}[sys.argv[1]]()
