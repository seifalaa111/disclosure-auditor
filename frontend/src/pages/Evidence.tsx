import { Check, ChevronDown, ChevronLeft, ChevronRight, Minus } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useEvidence, useFinding, useFindings, useInvestigation } from "../api/hooks";
import type { Evidence, FindingDetail } from "../api/types";
import { blackline, EvidenceSheet } from "../components/evidence";
import { AiPanel, ReviewRail } from "../components/review";
import { Crumbs } from "../components/Shell";
import { CategoryTag, SignalMeter, StatusChip } from "../components/ui/badges";
import { ErrorPanel, Skeleton } from "../components/ui/feedback";
import { Button, Tip, cx } from "../components/ui/primitives";
import { figure, figureDiff, pct, periodLabel } from "../lib/format";
import { useMedia } from "../lib/useMedia";
import { STATUS } from "../lib/labels";

function Group({ title, summary, children, open: initial = true }: { title: string; summary?: ReactNode; children: ReactNode; open?: boolean }) {
  const [open, setOpen] = useState(initial);
  return (
    <section className="border-t border-rule-strong pt-3">
      <button className="flex w-full items-baseline justify-between gap-2 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <h3 className="text-h3 font-semibold">{title}</h3>
        <span className="flex items-center gap-1.5 text-small text-ink-500">
          {!open && summary}
          <ChevronDown size={13} className={cx("transition-transform duration-[200ms]", open && "rotate-180")} aria-hidden />
        </span>
      </button>
      {open && <div className="mt-2">{children}</div>}
    </section>
  );
}

function Reconciliation({ f }: { f: FindingDetail }) {
  const n = f.numeric_comparison as Record<string, unknown> | null;
  if (!n || n.earlier_value === undefined) return null;
  const side = (n.earlier ?? n.later ?? {}) as { unit_kind?: string; currency?: string };
  const u = { unit: (n.unit as string) ?? null, unit_kind: side.unit_kind ?? null, currency: side.currency ?? null };
  const ev = n.earlier_value as number, lv = n.later_value as number;
  const tol = n.tolerance as number | undefined;
  const within = n.within_tolerance as boolean | undefined;
  const rows: [string, ReactNode][] = [
    ["Earlier", figure(ev, u)],
    ["Later", figure(lv, u)],
    ["Change", <span className="text-change-t">{figureDiff(n.difference as number, u)}</span>],
    ["Change, percent", <span className="text-change-t">{pct(n.relative_change as number)}</span>],
  ];
  return (
    <div>
      <table className="w-full border-collapse text-[13px]">
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-b border-rule">
              <td className="py-1.5 text-ink-600">{k}</td>
              <td className="num py-1.5 text-right font-semibold">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="m-0 mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-small">
        <dt className="text-ink-500">Measure</dt><dd className="m-0 truncate text-right ident text-ink-800" title={String(n.concept ?? "")}>{String(n.concept ?? "stated figure")}</dd>
        <dt className="text-ink-500">Periods</dt><dd className="m-0 text-right num">{periodLabel(f.earlier_period)} vs {periodLabel(f.later_period)}</dd>
        {tol !== undefined && <><dt className="text-ink-500">Rounding tolerance</dt><dd className="m-0 text-right num">{figure(tol, u)}{within !== undefined ? (within ? ", within" : ", exceeded") : ""}</dd></>}
        {n.check !== undefined && <><dt className="text-ink-500">Comparison</dt><dd className="m-0 text-right">{n.check === "consecutive" ? "Consecutive fiscal years" : n.check === "same_period" ? "Same period, two filings" : String(n.check)}</dd></>}
        {Boolean(n.earlier_source || n.later_source) && <><dt className="text-ink-500">Source</dt><dd className="m-0 text-right">{n.earlier_source === "inline" ? "Inline XBRL" : String(n.earlier_source)} in both filings</dd></>}
      </dl>
    </div>
  );
}

function SystemReading({ f }: { f: FindingDetail }) {
  const engine = f.explanation_source === "rules" ? (f.semantic && Object.keys(f.semantic).length ? "Rules + NLI" : "Rules") : f.explanation_source;
  return (
    <section className="reading px-3.5 py-3" aria-label="System reading">
      <p className="m-0 mb-1.5 flex items-center gap-2 text-h3 font-semibold">
        System reading
        <span className="rounded-[4px] border border-v600/35 bg-sheet px-1.5 text-micro font-medium text-v700">{engine}</span>
      </p>
      <p className="m-0 text-[13.5px] leading-[21px]">{f.explanation}</p>
      {f.contextual_reasons.length > 0 && (
        <ul className="m-0 mt-2 list-none space-y-1 p-0">
          {f.contextual_reasons.map((r, i) => (
            <li key={i} className="grid grid-cols-[14px_1fr] gap-1.5 text-small text-ink-800">
              <span className="pt-[5px]"><i className="block h-1 w-1 rounded-full bg-v600" /></span>
              <span>{r.text}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Checks({ f }: { f: FindingDetail }) {
  const done = f.checks.filter((c) => c.performed);
  const found = done.filter((c) => c.found).length;
  return (
    <Group title="Checks performed" summary={`${done.length} run, ${found} found something`} open={false}>
      <ul className="m-0 list-none p-0">
        {f.checks.map((c) => (
          <li key={c.check} className="grid grid-cols-[18px_1fr] gap-1.5 border-b border-rule py-1.5 text-small last:border-0">
            <span className={cx("pt-0.5", !c.performed ? "text-ink-300" : c.found ? "text-v600" : "text-ink-500")}>
              {!c.performed ? <Minus size={13} aria-label="not applicable" /> : <Check size={13} strokeWidth={2.2} aria-label="performed" />}
            </span>
            <span>
              <span className={cx("block", c.performed ? "text-ink-800" : "text-ink-500")}>{c.label}</span>
              {c.note && <span className="block text-ink-500">{c.note}</span>}
              {c.evidence.slice(0, 2).map((e, i) => (e.quote || e.text) && <span key={i} className="source-c mt-0.5 block text-[13.5px] leading-[20px] text-ink-800">"{String(e.quote ?? e.text).slice(0, 220)}"</span>)}
            </span>
          </li>
        ))}
      </ul>
    </Group>
  );
}

function WhyMatched({ f }: { f: FindingDetail }) {
  const a = f.alignment ?? {};
  const comps = (a.components ?? {}) as Record<string, number>;
  const entries = Object.entries(comps).filter(([, v]) => typeof v === "number");
  if (a.new_disclosure) return <Group title="Why these were compared" summary="New disclosure"><p className="m-0 text-small text-ink-600">No statement in the earlier filing matched (best score {(a.best_score ?? 0).toFixed(2)}), so this is a new disclosure, not a contradiction.</p></Group>;
  if (!entries.length && a.score === undefined) {
    if (f.numeric_comparison) return <Group title="Why these were compared" summary="Same XBRL concept"><p className="m-0 text-small text-ink-600">Both filings tag this figure with the same XBRL concept and dimensions, so they were compared directly; no text matching was needed.</p></Group>;
    return null;
  }
  return (
    <Group title="Why these were compared" summary={a.score !== undefined ? `match ${a.score.toFixed(2)}` : undefined}>
      <div className="grid grid-cols-[1fr_88px_36px] items-center gap-x-2 gap-y-1.5 text-small">
        {entries.map(([k, v]) => (
          <div key={k} className="contents">
            <span className="capitalize text-ink-600">{k.replace(/_/g, " ")}</span>
            <span className="h-1 rounded-[2px] bg-rule" aria-hidden><i className="block h-1 rounded-[2px] bg-ink-600" style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} /></span>
            <span className="num text-right">{v.toFixed(2)}</span>
          </div>
        ))}
      </div>
    </Group>
  );
}

function Spine({ f, ev }: { f: FindingDetail; ev: Evidence[] }) {
  const earlier = ev.find((e) => e.role === "earlier"), later = ev.find((e) => e.role === "later");
  const bl = useMemo(() => (earlier && later && !earlier.quote.includes(" | ") ? blackline(earlier.quote, later.quote) : null), [earlier, later]);
  return (
    <div className="flex flex-col gap-4">
      <SystemReading f={f} />
      {f.numeric_comparison && (f.numeric_comparison as Record<string, unknown>).earlier_value !== undefined && <section><h3 className="mb-1.5 text-h3 font-semibold">What changed</h3><Reconciliation f={f} /></section>}
      {bl && (
        <section>
          <h3 className="mb-1.5 text-h3 font-semibold">Blackline of the two passages</h3>
          <p className="blackline m-0 font-serif text-[14px] leading-[23px] text-ink-800">{bl}</p>
          <p className="m-0 mt-1 text-micro text-ink-500">Struck: only in the earlier filing. Underlined: only in the later filing.</p>
        </section>
      )}
      <WhyMatched f={f} />
      <Checks f={f} />
      <AiPanel finding={f} evidence={ev} />
    </div>
  );
}

export function EvidencePage() {
  const { id, fid } = useParams();
  const invId = Number(id), findingId = Number(fid);
  const nav = useNavigate();
  const fq = useFinding(findingId);
  const evq = useEvidence(findingId);
  const invq = useInvestigation(invId);
  const list = useFindings({ investigation: invId, run: fq.data?.run_id });
  const [tab, setTab] = useState<"rec" | "earlier" | "later">("rec");
  const narrow = useMedia("(max-width: 1279px)");

  const ids = list.data?.items.map((x) => x.id) ?? [];
  const pos = ids.indexOf(findingId);
  const prev = pos > 0 ? ids[pos - 1] : null, next = pos >= 0 && pos < ids.length - 1 ? ids[pos + 1] : null;

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      if (e.key === "[" && prev) nav(`/investigations/${invId}/findings/${prev}`);
      if (e.key === "]" && next) nav(`/investigations/${invId}/findings/${next}`);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [prev, next, invId, nav]);

  if (fq.isError) return <div className="p-6"><ErrorPanel error={fq.error} onRetry={() => fq.refetch()} what="This finding could not be loaded" /></div>;
  const f = fq.data;
  const ev = evq.data?.items ?? [];
  const filings = new Map((invq.data?.filings ?? []).map((x) => [x.id, x]));
  const earlier = ev.find((e) => e.role === "earlier"), later = ev.find((e) => e.role === "later");

  const sheetE = <EvidenceSheet e={earlier} filing={earlier ? filings.get(earlier.filing_id) : undefined} claim={f?.earlier_claim} side="Earlier" />;
  const sheetL = <EvidenceSheet e={later} filing={later ? filings.get(later.filing_id) : undefined} claim={f?.later_claim} side="Later" />;

  return (
    <div>
      <div className="border-b border-rule-strong px-6 pb-3.5 pt-3 max-md:px-4">
        <Crumbs items={[{ label: "Investigations", to: "/investigations" }, { label: invq.data?.title ?? "Investigation", to: `/investigations/${invId}` }, { label: f?.display_id ?? "Finding" }]} />
        <div className="mt-2 flex flex-wrap items-end gap-x-6 gap-y-3">
          <div className="min-w-0 flex-1">
            {f ? (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="ident text-ink-500">{f.display_id}</span>
                  <CategoryTag category={f.category} />
                  {!f.is_latest_run && <span className="rounded-[4px] border border-warn/40 bg-sheet px-2 text-small text-warn">From an earlier run</span>}
                </div>
                <h1 className="mt-1.5 text-h1 font-semibold tracking-[-0.01em]">{f.title}</h1>
              </>
            ) : (
              <><Skeleton className="h-4 w-48" /><Skeleton className="mt-2 h-6 w-[480px] max-w-full" /></>
            )}
          </div>
          {f && (
            <dl className="m-0 flex flex-wrap items-end gap-x-7 gap-y-2">
              <div><dt className="label">Company</dt><dd className="m-0 font-semibold">{f.company.name}</dd></div>
              <div><dt className="label">Periods</dt><dd className="m-0 num font-semibold">{periodLabel(f.earlier_period)} vs {periodLabel(f.later_period)}</dd></div>
              <div><dt className="label">Signal</dt><dd className="m-0"><SignalMeter signal={f.signal} score={f.signal_score} components={f.confidence?.components} /></dd></div>
              <div><dt className="label">Review</dt><dd className="m-0"><StatusChip status={f.status} /></dd></div>
              <div className="flex gap-1">
                <Tip content="Previous finding ( [ )"><Button size="sm" variant="secondary" aria-label="Previous finding" disabled={!prev} onClick={() => prev && nav(`/investigations/${invId}/findings/${prev}`)}><ChevronLeft size={15} /></Button></Tip>
                <Tip content="Next finding ( ] )"><Button size="sm" variant="secondary" aria-label="Next finding" disabled={!next} onClick={() => next && nav(`/investigations/${invId}/findings/${next}`)}><ChevronRight size={15} /></Button></Tip>
              </div>
            </dl>
          )}
        </div>
        {f && !f.is_latest_run && f.latest_finding_id && (
          <p className="m-0 mt-2 text-small text-ink-600">A later run re-checked this. Decisions made here are applied to <Link to={`/investigations/${invId}/findings/${f.latest_finding_id}`}>the latest run's finding</Link>.</p>
        )}
      </div>

      {!f || evq.isPending ? (
        <div className="grid gap-5 p-6 lg:grid-cols-3"><Skeleton className="h-72" /><Skeleton className="h-72" /><Skeleton className="h-72" /></div>
      ) : (
        <>
          {/* Under 960px: tabs, reconciliation first so numbers stay visible. */}
          <div className="sticky top-12 z-10 flex border-b border-rule-strong bg-paper px-4 min-[960px]:hidden" role="tablist" aria-label="Comparison">
            {([["rec", "Reconciliation"], ["earlier", earlier ? `FY${earlier.fiscal_year}` : "Earlier"], ["later", later ? `FY${later.fiscal_year}` : "Later"]] as const).map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={cx("-mb-px h-10 border-b-2 px-3 text-[13.5px]", tab === k ? "border-v600 font-semibold text-ink-950" : "border-transparent text-ink-600")}>{l}</button>
            ))}
          </div>

          <div className="grid min-[960px]:grid-cols-[minmax(0,1fr)_300px_minmax(0,1fr)] min-[1440px]:grid-cols-[minmax(0,1fr)_360px_minmax(0,1fr)_300px] min-[1280px]:max-[1439px]:grid-cols-[minmax(0,1fr)_300px_minmax(0,1fr)_260px]">
            <div className={cx("p-5 max-md:p-3", tab !== "earlier" && "max-[959px]:hidden")}>{sheetE}</div>
            <aside className={cx("border-x border-rule-strong bg-paper-2 px-4 py-5 max-[959px]:border-x-0", tab !== "rec" && "max-[959px]:hidden")} aria-label="Reconciliation and system reading">
              <Spine f={f} ev={ev} />
            </aside>
            <div className={cx("p-5 max-md:p-3", tab !== "later" && "max-[959px]:hidden")}>{sheetL}</div>
            <aside id="review" className="scroll-mt-14 border-l border-rule-strong bg-paper px-4 py-5 max-[1279px]:col-span-full max-[1279px]:border-l-0 max-[1279px]:border-t" aria-label="Analyst review">
              <ReviewRail key={f.id} finding={f} compact={narrow} />
            </aside>
            <a href="#review" className="sticky bottom-3 z-10 mx-auto mb-3 flex w-fit items-center gap-2 rounded-full bg-ink-950 px-4 py-2 text-[13.5px] text-white no-underline shadow-[var(--shadow-pop)] min-[960px]:hidden">
              Review this finding <span className="text-bar-text">{STATUS[f.status].label}</span>
            </a>
          </div>
        </>
      )}
    </div>
  );
}
