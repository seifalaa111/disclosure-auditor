import { Check, Minus } from "lucide-react";
import { useEffect, useMemo } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useEvidence, useFinding, useFindings, useInvestigation } from "../api/hooks";
import type { FindingDetail } from "../api/types";
import { AbsentSheet, blackline, EvidenceSheet } from "../components/evidence";
import { FigureStrip, Fold, SystemReading } from "../components/finding-parts";
import { AiPanel, DecisionBar, ReviewHistory } from "../components/review";
import { Crumbs } from "../components/Shell";
import { CategoryTag, SignalMeter } from "../components/ui/badges";
import { ErrorPanel, Skeleton } from "../components/ui/feedback";
import { cx } from "../components/ui/primitives";
import { bySeverity, headline, subjectOf } from "../lib/findings";


type NC = Record<string, unknown>;

function Checks({ f }: { f: FindingDetail }) {
  const done = f.checks.filter((c) => c.performed);
  const found = done.filter((c) => c.found).length;
  return (
    <Fold id="checks" title="Checks performed" summary={`${done.length} run, ${found} found context`} open={false}>
      <ul className="m-0 list-none p-0">
        {f.checks.map((c) => (
          <li key={c.check} className="grid grid-cols-[18px_1fr] gap-2 border-b border-rule py-2 text-small last:border-0">
            <span className={cx("pt-0.5", !c.performed ? "text-ink-300" : c.found ? "text-v600" : "text-ink-500")}>
              {!c.performed ? <Minus size={13} aria-label="not applicable" /> : <Check size={13} strokeWidth={2.2} aria-label="performed" />}
            </span>
            <span>
              <span className={cx("block", c.performed ? "text-ink-950" : "text-ink-500")}>{c.label}</span>
              {c.note && <span className="block text-ink-600">{c.note}</span>}
              {c.evidence.slice(0, 2).map((e, i) => (e.quote || e.text) && <span key={i} className="quote mt-1 block text-[14px] leading-[21px] text-ink-800">{"\u201c"}{String(e.quote ?? e.text).slice(0, 240)}{"\u201d"}</span>)}
            </span>
          </li>
        ))}
      </ul>
    </Fold>
  );
}

function WhyCompared({ f }: { f: FindingDetail }) {
  const a = f.alignment ?? {};
  const n = (f.numeric_comparison ?? {}) as NC;
  const comps = (a.components ?? a.best_components ?? {}) as Record<string, number>;
  const entries = Object.entries(comps).filter(([, v]) => typeof v === "number");
  const facts = n.concept !== undefined;
  const summary = facts ? "Same XBRL concept" : a.score !== undefined ? `match ${Number(a.score).toFixed(2)}` : a.best_score !== undefined ? `best ${Number(a.best_score).toFixed(2)}` : undefined;
  return (
    <Fold id="why" title={f.sides === "both" ? "Why these two were compared" : "How the other filing was searched"} summary={summary} open={false}>
      {facts ? (
        <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-small">
          <dt className="text-ink-600">Measure</dt><dd className="code m-0 text-ink-950">{String(n.concept)}</dd>
          <dt className="text-ink-600">Comparison</dt><dd className="m-0">{n.check === "consecutive" ? "Consecutive fiscal years, each as first reported" : n.check === "same_period" ? "The same period as reported in two filings" : String(n.check)}</dd>
          <dt className="text-ink-600">Source</dt><dd className="m-0">{n.earlier_source === "inline" && n.later_source === "inline" ? "Inline XBRL tags in both filings" : `${String(n.earlier_source)} and ${String(n.later_source)}`}</dd>
          <dt className="text-ink-600">Dimensions</dt><dd className="m-0">{n.dims ? String(n.dims) : "None (company total)"}</dd>
        </dl>
      ) : (
        <>
          {f.sides !== "both" && <p className="mb-2 text-small text-ink-600">The topic search and then a filing-wide search looked for a counterpart. The best candidate scored below the match threshold, so the statement counts as {f.sides === "earlier_only" ? "not repeated" : "new"}.</p>}
          {entries.length > 0 && (
            <div className="grid max-w-[420px] grid-cols-[1fr_96px_40px] items-center gap-x-3 gap-y-1.5 text-small">
              {entries.map(([k, v]) => (
                <div key={k} className="contents">
                  <span className="text-ink-600">{k === "dense" ? "Meaning (embeddings)" : k[0].toUpperCase() + k.slice(1).replace(/_/g, " ")}</span>
                  <span className="h-1.5 rounded-full bg-rule" aria-hidden><i className="block h-1.5 rounded-full bg-ink-600" style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} /></span>
                  <span className="num text-right">{v.toFixed(2)}</span>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </Fold>
  );
}

export function EvidencePage() {
  const { id, fid } = useParams();
  const invId = Number(id), findingId = Number(fid);
  const nav = useNavigate();
  const fq = useFinding(findingId);
  const evq = useEvidence(findingId);
  const invq = useInvestigation(invId);
  const list = useFindings({ investigation: invId, run: fq.data?.run_id, include_not_comparable: "true" });

  // Same order as the findings list: most serious first.
  const ordered = useMemo(() => {
    const items = list.data?.items ?? [];
    const cur = items.find((x) => x.id === findingId);
    return items.filter((x) => x.category !== "not_comparable" || cur?.category === "not_comparable").sort(bySeverity);
  }, [list.data, findingId]);
  const pos = ordered.findIndex((x) => x.id === findingId);
  const prev = pos > 0 ? ordered[pos - 1].id : null;
  const next = pos >= 0 && pos < ordered.length - 1 ? ordered[pos + 1].id : null;
  const go = (x: number | null) => x && nav(`/investigations/${invId}/findings/${x}`);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      if (e.key === "[" && prev) go(prev);
      if (e.key === "]" && next) go(next);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  if (fq.isError) return <div className="p-8"><ErrorPanel error={fq.error} onRetry={() => fq.refetch()} what="This finding could not be loaded" /></div>;
  const f = fq.data;
  const ev = evq.data?.items ?? [];
  const filings = new Map((invq.data?.filings ?? []).map((x) => [x.id, x]));
  const earlier = ev.find((e) => e.role === "earlier"), later = ev.find((e) => e.role === "later");
  const context = ev.find((e) => e.role === "context");
  const statement = f && !headline(f);
  const fyA = f?.earlier_filing_id ? filings.get(f.earlier_filing_id)?.fiscal_year ?? null : null;
  const fyB = f?.later_filing_id ? filings.get(f.later_filing_id)?.fiscal_year ?? null : null;
  const bl = earlier && later && !earlier.quote.includes(" | ") && earlier.quote !== later.quote ? blackline(earlier.quote, later.quote) : null;
  const invTitle = invq.data?.title.replace(/^.*?:\s*/, "").replace(/,\s*FY\d{4}-FY\d{4}$/, "");

  return (
    <div className="flex min-h-[calc(100vh-0px)] flex-col">
      <div className="flex-1 px-8 pb-10 pt-6 max-md:px-4 max-md:pt-4">
        <Crumbs items={[
          { label: "Investigations", to: "/investigations" },
          { label: invq.data ? `${invq.data.company?.ticker ?? ""} ${invTitle}`.trim() : "Investigation", to: `/investigations/${invId}` },
          { label: f?.display_id ?? "Finding" },
        ]} />
        {!f ? (
          <><Skeleton className="mt-3 h-7 w-[520px] max-w-full" /><Skeleton className="mt-5 h-[104px] w-full" /><div className="mt-5 grid gap-5 lg:grid-cols-2"><Skeleton className="h-72" /><Skeleton className="h-72" /></div></>
        ) : (
          <>
            <header className="mt-2.5">
              <h1 className={cx("max-w-[70ch] text-ink-950", statement ? "quote text-[24px] leading-[32px]" : "text-h1 font-semibold tracking-[-0.015em]")}>
                {statement ? `\u201c${subjectOf(f).replace(/\u2026$/, "")}\u2026\u201d` : subjectOf(f)}
              </h1>
              <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-small text-ink-600">
                <CategoryTag category={f.category} />
                <span className="ident text-ink-500">{f.display_id}</span>
                <Link to={`/companies/${f.company.cik}`} className="text-ink-800">{f.company.name}</Link>
                <span className="num">FY{fyA} to FY{fyB}</span>
                <SignalMeter signal={f.signal} score={f.signal_score} components={f.confidence?.components} />
                {!f.is_latest_run && <span className="rounded-full border border-warn/40 bg-sheet px-2 text-warn">From an earlier run</span>}
              </div>
              {!f.is_latest_run && f.latest_finding_id && (
                <p className="mt-2 text-small text-ink-600">A later run re-checked this. Decisions made here are applied to <Link to={`/investigations/${invId}/findings/${f.latest_finding_id}`}>the latest run's finding</Link>.</p>
              )}
            </header>

            <div className="mt-5"><FigureStrip f={f} earlier={earlier} later={later} filings={filings} /></div>

            {evq.isPending ? (
              <div className="mt-5 grid gap-5 lg:grid-cols-2"><Skeleton className="h-72" /><Skeleton className="h-72" /></div>
            ) : evq.isError ? (
              <div className="mt-5"><ErrorPanel error={evq.error} onRetry={() => evq.refetch()} what="The source passages could not be loaded" /></div>
            ) : (
              <div className="mt-5 grid items-stretch gap-5 lg:grid-cols-2" aria-label="Source passages, earlier filing first">
                {earlier ? <EvidenceSheet e={earlier} filing={filings.get(earlier.filing_id)} claim={f.earlier_claim} side="Earlier filing" />
                  : <AbsentSheet context={context} filing={context ? filings.get(context.filing_id) : undefined} year={fyA} form={filings.get(f.earlier_filing_id ?? -1)?.form ?? "10-K"} score={f.alignment?.best_score} earlierSide={false} />}
                {later ? <EvidenceSheet e={later} filing={filings.get(later.filing_id)} claim={f.later_claim} side="Later filing" />
                  : <AbsentSheet context={context} filing={context ? filings.get(context.filing_id) : undefined} year={fyB} form={filings.get(f.later_filing_id ?? -1)?.form ?? "10-K"} score={f.alignment?.best_score} earlierSide />}
              </div>
            )}

            <div className="mt-6 grid grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] gap-8 max-xl:grid-cols-1">
              <div className="flex flex-col gap-4">
                <SystemReading f={f} />
                {bl && (
                  <section aria-labelledby="bl">
                    <h3 id="bl" className="mb-1.5 text-[14px] font-semibold">What changed in the wording</h3>
                    <p className="blackline quote max-w-[80ch] text-[15px] leading-[25px] text-ink-800">{bl}</p>
                    <p className="mt-1 text-micro text-ink-500">Struck through: only in the earlier filing. Underlined: only in the later filing.</p>
                  </section>
                )}
                <WhyCompared f={f} />
                <Checks f={f} />
              </div>
              <div className="flex flex-col gap-6">
                <AiPanel finding={f} evidence={ev} />
                <ReviewHistory findingId={f.id} />
              </div>
            </div>
          </>
        )}
      </div>
      {f && (
        <DecisionBar
          key={f.id}
          finding={f}
          nav={{ prev: prev ? () => go(prev) : undefined, next: next ? () => go(next) : undefined, position: pos >= 0 ? `${pos + 1} of ${ordered.length}` : undefined }}
        />
      )}
    </div>
  );
}
