"""Investigation report (Markdown or printable HTML).

Lists only stored, verified findings of one run (default: the latest succeeded run), separating analyst-confirmed
findings from other decisions and from unreviewed candidates. Every finding carries its citations (accession, section
label, character offsets, source URL). All text that came from a filing or a language model is escaped: the HTML report
is rendered on the server and must not carry markup from those sources."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..engine.classifier import CATEGORY_LABELS, NOT_COMPARABLE
from ..models import Company, Filing, Finding, Investigation, InvestigationRun
from ..review.service import STATUS_LABELS, history, latest_run

DISCLAIMER = ("This report lists candidates produced by automated comparison of SEC filings, for analyst review. A candidate "
              "is not a finding of fact and never an allegation of fraud or wrongdoing. Statuses other than Unreviewed are "
              "analyst decisions; the signal level is a heuristic, not a probability.")
GROUPS = [
    ("Analyst-confirmed discrepancies", ("confirmed",)),
    ("Other analyst decisions", ("needs_investigation", "legitimate_change", "rejected", "not_comparable")),
    ("Unreviewed candidates", ("unreviewed",)),
]


class ReportError(Exception):
    pass


def _fmt_value(v) -> str:
    if v is None:
        return "n/a"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:,.1f}B"
    if a >= 1e6:
        return f"{v / 1e6:,.1f}M"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _numeric_line(nc: dict) -> str | None:
    if not nc or nc.get("earlier_value") is None:
        return None
    rel = nc.get("relative_change")
    rel_s = f", {rel * 100:+.1f}%" if isinstance(rel, (int, float)) else ""
    unit = nc.get("unit") or ""
    concept = f" [{nc['concept']}]" if nc.get("concept") else ""
    return f"{_fmt_value(nc.get('earlier_value'))} to {_fmt_value(nc.get('later_value'))} {unit}{rel_s}{concept}".replace("  ", " ")


def gather(session: Session, inv: Investigation, run_id: int | None = None) -> dict:
    run = session.get(InvestigationRun, run_id) if run_id else latest_run(session, inv.id)
    if run is None or run.investigation_id != inv.id or run.status != "succeeded":
        raise ReportError("No succeeded run for this investigation yet")
    company = session.get(Company, inv.company_id)
    filings = [session.get(Filing, i) for i in inv.filing_ids or []]
    findings = list(session.scalars(select(Finding).where(Finding.run_id == run.id).order_by(Finding.seq)))
    shown = [f for f in findings if f.category != NOT_COMPARABLE or f.status != "unreviewed"]
    suppressed = [f for f in findings if f not in shown]
    acc = {f.id: f.accession_number for f in filings if f}
    return {"inv": inv, "run": run, "company": company, "filings": [f for f in filings if f], "findings": shown, "suppressed": suppressed,
            "acc": acc, "history": {f.id: history(session, f) for f in shown}}


def _finding_items(data: dict, f: Finding) -> dict:
    evidence = []
    for e in f.evidence:
        evidence.append({"role": e.role, "label": e.label or e.role, "quote": e.quote, "accession": data["acc"].get(e.filing_id, str(e.filing_id)),
                         "start": e.start_offset, "end": e.end_offset, "url": e.source_url, "verified": e.verified})
    decisions = [ev for ev in data["history"][f.id] if ev.action != "carry_over"]
    llm = f.llm if (f.llm and f.llm.get("status") == "ok") else None
    return {"f": f, "evidence": evidence, "numeric": _numeric_line(f.numeric_comparison or {}), "decisions": decisions, "llm": llm,
            "reasons": [r.get("text", "") for r in (f.contextual_reasons or []) if r.get("text")]}


# --- Markdown --------------------------------------------------------------------------------------


def _md(s: str | None) -> str:
    """Neutralise markup in untrusted text for Markdown viewers that render inline HTML."""
    s = (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"\s+", " ", s).strip()


def to_markdown(data: dict) -> str:
    inv, run, co = data["inv"], data["run"], data["company"]
    out = [f"# Disclosure review: {_md(co.name)} ({co.cik})", "",
           f"Investigation: {_md(inv.title)} | topic {inv.topic_key} | FY{inv.fiscal_year_from} to FY{inv.fiscal_year_to} | run {run.run_number}"
           f" ({run.finished_at.date().isoformat() if run.finished_at else 'n/a'})",
           f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", "", f"> {DISCLAIMER}", "", "## Filings compared", ""]
    for fl in data["filings"]:
        out.append(f"- {fl.form} FY{fl.fiscal_year} filed {fl.filing_date.isoformat()}, accession {fl.accession_number}: {fl.primary_document_url or fl.index_url}")
    for title, statuses in GROUPS:
        group = [f for f in data["findings"] if f.status in statuses]
        out += ["", f"## {title} ({len(group)})", ""]
        if not group:
            out.append("None.")
        for f in group:
            it = _finding_items(data, f)
            out += [f"### F-{f.seq:04d} {CATEGORY_LABELS.get(f.category, f.category)}: {_md(f.title)}", "",
                    f"- Status: {STATUS_LABELS.get(f.status, f.status)}",
                    f"- Periods: {_md((f.earlier_period or {}).get('label', 'n/a'))} vs {_md((f.later_period or {}).get('label', 'n/a'))}",
                    f"- Signal (heuristic): {f.signal}; evidence coverage {round(f.coverage_ratio * 100)}%"]
            if it["numeric"]:
                out.append(f"- Numbers: {_md(it['numeric'])}")
            out += ["", _md(f.explanation), ""]
            if it["reasons"]:
                out.append("Possible contextual reasons and checks:")
                out += [f"- {_md(r)}" for r in it["reasons"]]
                out.append("")
            out.append("Evidence:")
            for e in it["evidence"]:
                out.append(f"- {e['role']}, {_md(e['label'])}, accession {e['accession']}, characters {e['start']}-{e['end']}"
                           f"{'' if e['verified'] else ' (not verified)'}: \"{_md(e['quote'])}\"")
            if it["llm"]:
                out += ["", f"Model-drafted note (advisory; {_md(it['llm'].get('model'))}; quotes verified): {_md(it['llm'].get('summary'))}"]
            if it["decisions"]:
                out += ["", "Review history:"]
                for ev in it["decisions"]:
                    change = f"{ev.previous_status} -> {ev.new_status}" if ev.new_status else "comment"
                    out.append(f"- {ev.created_at.strftime('%Y-%m-%d %H:%M')} {_md(ev.actor)}: {change}{': ' + _md(ev.note) if ev.note else ''}")
            out.append("")
    if data["suppressed"]:
        out += ["", f"## Not comparable (suppressed, {len(data['suppressed'])})", ""]
        out += [f"- F-{f.seq:04d} {_md(f.title)}" for f in data["suppressed"]]
    return "\n".join(out).rstrip() + "\n"


# --- HTML ----------------------------------------------------------------------------------------------

CSS = """body{font:14px/1.5 Georgia,'Times New Roman',serif;color:#1d232b;max-width:860px;margin:32px auto;padding:0 20px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;border-bottom:1px solid #c9ced6;padding-bottom:4px;margin-top:32px}
h3{font-size:15px;margin:22px 0 6px}.meta{color:#4a5563;font-size:13px}.disc{border-left:3px solid #8a6d1f;padding:6px 12px;background:#f7f3e8}
blockquote{margin:6px 0;padding:4px 10px;border-left:2px solid #9aa3ae;color:#2c333b}.cite{font:12px/1.4 Consolas,monospace;color:#4a5563}
ul{padding-left:20px}.llm{background:#eef2f6;padding:6px 10px;font-size:13px}@media print{body{margin:0}h2{break-after:avoid}}"""


def _h(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def to_html(data: dict) -> str:
    inv, run, co = data["inv"], data["run"], data["company"]
    p = [f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Disclosure review: {_h(co.name)}</title>"
         f"<style>{CSS}</style></head><body>",
         f"<h1>Disclosure review: {_h(co.name)} ({_h(co.cik)})</h1>",
         f"<p class=\"meta\">Investigation {_h(inv.title)}; topic {_h(inv.topic_key)}; FY{inv.fiscal_year_from} to FY{inv.fiscal_year_to}; run {run.run_number}; "
         f"generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</p>",
         f"<p class=\"disc\">{_h(DISCLAIMER)}</p><h2>Filings compared</h2><ul>"]
    for fl in data["filings"]:
        p.append(f"<li>{_h(fl.form)} FY{_h(fl.fiscal_year)} filed {_h(fl.filing_date)}, accession <span class=\"cite\">{_h(fl.accession_number)}</span></li>")
    p.append("</ul>")
    for title, statuses in GROUPS:
        group = [f for f in data["findings"] if f.status in statuses]
        p.append(f"<h2>{_h(title)} ({len(group)})</h2>")
        if not group:
            p.append("<p>None.</p>")
        for f in group:
            it = _finding_items(data, f)
            p.append(f"<h3>F-{f.seq:04d} {_h(CATEGORY_LABELS.get(f.category, f.category))}: {_h(f.title)}</h3>")
            p.append(f"<p class=\"meta\">Status: {_h(STATUS_LABELS.get(f.status, f.status))}. Periods: {_h((f.earlier_period or {}).get('label', 'n/a'))} vs "
                     f"{_h((f.later_period or {}).get('label', 'n/a'))}. Signal (heuristic): {_h(f.signal)}; evidence coverage {round(f.coverage_ratio * 100)}%.</p>")
            if it["numeric"]:
                p.append(f"<p>Numbers: {_h(it['numeric'])}</p>")
            p.append(f"<p>{_h(f.explanation)}</p>")
            if it["reasons"]:
                p.append("<p>Possible contextual reasons and checks:</p><ul>" + "".join(f"<li>{_h(r)}</li>" for r in it["reasons"]) + "</ul>")
            for e in it["evidence"]:
                p.append(f"<blockquote>{_h(e['quote'])}</blockquote><div class=\"cite\">{_h(e['role'])}, {_h(e['label'])}, accession {_h(e['accession'])}, "
                         f"characters {e['start']}-{e['end']}{'' if e['verified'] else ' (not verified)'}</div>")
            if it["llm"]:
                p.append(f"<p class=\"llm\">Model-drafted note (advisory; {_h(it['llm'].get('model'))}; quotes verified): {_h(it['llm'].get('summary'))}</p>")
            if it["decisions"]:
                p.append("<p class=\"meta\">Review history:</p><ul>")
                for ev in it["decisions"]:
                    change = f"{ev.previous_status} to {ev.new_status}" if ev.new_status else "comment"
                    p.append(f"<li>{_h(ev.created_at.strftime('%Y-%m-%d %H:%M'))} {_h(ev.actor)}: {_h(change)}{': ' + _h(ev.note) if ev.note else ''}</li>")
                p.append("</ul>")
    if data["suppressed"]:
        p.append(f"<h2>Not comparable (suppressed, {len(data['suppressed'])})</h2><ul>"
                 + "".join(f"<li>F-{f.seq:04d} {_h(f.title)}</li>" for f in data["suppressed"]) + "</ul>")
    p.append("</body></html>")
    return "\n".join(p)
