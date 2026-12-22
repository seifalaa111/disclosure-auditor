"""Compare LLM configurations for the optional finding explanation, on the same findings and the same checks.

Usage: python evaluation/llm_configs.py [<n_findings>]
Writes evaluation/results/llm_configs.json and .md. Makes real API calls with the keys in the git-ignored .env; never
prints them. Reads the database only (the session is rolled back; nothing is stored on the findings).

Findings: the first n findings (default 8) of the c8 evaluation runs, in id order, with at least one verified evidence
passage, taken round-robin across the three companies. Each configuration gets the same evidence package and prompt
(app/llm/prompts.py) and its answer goes through the product's own validation (app/llm/explain.validate): schema,
every quote verbatim in the evidence it names, no accusatory language. Measured per configuration: answers kept,
answers rejected by validation and why, provider failures by kind (an outage is reported, never counted as a pass),
whether the advisory category matches the engine's category, latency and tokens.
"""
from __future__ import annotations

import json
import statistics
import sys
import time

from common import EVAL, commit_sha, session_scope, write_json

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import registry  # noqa: E402
from app.llm.explain import build_package, validate  # noqa: E402
from app.llm.prompts import PROMPT_VERSION, SCHEMA, SYSTEM, build_user  # noqa: E402
from app.llm.provider import Limits  # noqa: E402
from app.models import Finding  # noqa: E402

RUNS = {"costco": [43, 44], "target": [45], "starbucks": [46]}
CONFIGS = [("gemini", "cheap"), ("groq", "cheap")]


def pick(s, n: int) -> list[Finding]:
    per = {}
    for name, runs in RUNS.items():
        fs = [f for f in s.scalars(select(Finding).where(Finding.run_id.in_(runs)).order_by(Finding.id)) if build_package(f).passages]
        per[name] = fs
    out, i = [], 0
    while len(out) < n and any(i < len(v) for v in per.values()):
        for v in per.values():
            if i < len(v) and len(out) < n:
                out.append(v[i])
        i += 1
    return out


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    base = get_settings()
    res = {"commit": commit_sha(), "prompt_version": PROMPT_VERSION, "findings": [], "configs": {}}
    with session_scope() as s:
        findings = pick(s, n)
        res["findings"] = [{"id": f.id, "category": f.category, "title": f.title[:120]} for f in findings]
        for provider_name, tier in CONFIGS:
            st = base.model_copy(update={"llm_provider": provider_name, "llm_model_strong": None, "llm_model_cheap": None, "ai_model": None})
            ok, reason = registry.availability(st)
            cfg = {"provider": provider_name, "tier": tier, "available": ok, "reason": reason, "items": []}
            res["configs"][provider_name] = cfg
            if not ok:
                continue
            models, _ = registry.models_for(st, tier)
            cfg["models"] = models
            prov = registry.build(st)
            limits = Limits(st.llm_max_input_tokens, st.llm_max_output_tokens)
            for f in findings:
                pkg = build_package(f)
                user, _tag = build_user(pkg)
                t0 = time.monotonic()
                r = registry.complete_with_chain(prov, models, system=SYSTEM, user=user, schema=SCHEMA, limits=limits, fallbacks=False,
                                                 deadline=time.monotonic() + st.llm_deadline_s)
                item = {"finding_id": f.id, "engine_category": f.category, "latency_ms": int((time.monotonic() - t0) * 1000),
                        "served_by": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens}
                if not r.ok:
                    item.update(outcome="provider_failure", error_kind=r.error_kind)
                else:
                    parsed, errors = validate(r.text or "", pkg)
                    if parsed is None:
                        item.update(outcome="rejected", errors=errors[:3])
                    else:
                        item.update(outcome="kept", advisory_category=parsed.get("advisory_category"), quotes=len(parsed.get("quotes") or []),
                                    agrees=parsed.get("advisory_category") == f.category, summary=(parsed.get("summary") or "")[:300])
                cfg["items"].append(item)
                time.sleep(2.0)  # stay well inside free-tier request rates
        s.rollback()
    for cfg in res["configs"].values():
        items = cfg["items"]
        kept = [i for i in items if i["outcome"] == "kept"]
        lat = [i["latency_ms"] for i in items if i["outcome"] != "provider_failure"]
        cfg["summary"] = {"calls": len(items), "kept": len(kept), "rejected": sum(i["outcome"] == "rejected" for i in items),
                          "provider_failures": sum(i["outcome"] == "provider_failure" for i in items),
                          "failure_kinds": sorted({i.get("error_kind") for i in items if i["outcome"] == "provider_failure"}),
                          "advisory_agrees_with_engine": sum(1 for i in kept if i["agrees"]),
                          "median_latency_ms": statistics.median(lat) if lat else None, "max_latency_ms": max(lat) if lat else None,
                          "mean_output_tokens": statistics.mean([i["output_tokens"] for i in kept if i.get("output_tokens")]) if any(i.get("output_tokens") for i in kept) else None}
    write_json(EVAL / "results" / "llm_configs.json", res)
    md = ["# LLM configurations for the optional explanation\n",
          f"Commit {res['commit']}, prompt {res['prompt_version']}, {len(res['findings'])} findings, real API calls. "
          "Kept means the answer passed the product's validation (schema, verbatim quotes, no accusatory language).\n",
          "| Provider | Models | Calls | Kept | Rejected by validation | Provider failures | Advisory category = engine | Median latency | Max latency |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, cfg in res["configs"].items():
        if not cfg["available"]:
            md.append(f"| {name} | not available: {cfg['reason']} | 0 | | | | | | |")
            continue
        sm = cfg["summary"]
        md.append(f"| {name} | {', '.join(cfg.get('models', []))} | {sm['calls']} | {sm['kept']} | {sm['rejected']} | {sm['provider_failures']} "
                  f"{('(' + ', '.join(k for k in sm['failure_kinds'] if k) + ')') if sm['failure_kinds'] else ''} | "
                  f"{sm['advisory_agrees_with_engine']} of {sm['kept']} | {sm['median_latency_ms']} ms | {sm['max_latency_ms']} ms |")
    md.append("\n## Per finding\n\n| Finding | Engine category | " + " | ".join(res["configs"]) + " |\n|---|---|" + "---|" * len(res["configs"]))
    for k, f in enumerate(res["findings"]):
        cells = []
        for cfg in res["configs"].values():
            it = cfg["items"][k] if k < len(cfg["items"]) else None
            if it is None:
                cells.append("not run")
            elif it["outcome"] == "kept":
                cells.append(f"kept, {it['advisory_category']}, {it['latency_ms']} ms")
            elif it["outcome"] == "rejected":
                cells.append("rejected: " + "; ".join(it["errors"])[:90])
            else:
                cells.append(f"failure: {it.get('error_kind')}")
        md.append(f"| {f['id']} | {f['category']} | " + " | ".join(cells) + " |")
    (EVAL / "results" / "llm_configs.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
