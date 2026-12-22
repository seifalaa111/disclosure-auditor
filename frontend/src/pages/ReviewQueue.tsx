import { ArrowUpRight, CheckCheck } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useEvidence, useFinding, useInvestigation, useInvestigations, useReviewQueue } from "../api/hooks";
import type { FindingSummary, Investigation } from "../api/types";
import { QuoteBody } from "../components/evidence";
import { FigureStrip, SystemReading } from "../components/finding-parts";
import { DecisionBar } from "../components/review";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, CategoryTag, SignalMeter } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Select, cx } from "../components/ui/primitives";
import { ago } from "../lib/format";
import { headline, subjectOf, transitionWord } from "../lib/findings";
import { CATEGORY, CATEGORY_ORDER } from "../lib/labels";

function Preview({ f }: { f: FindingSummary }) {
  const d = useFinding(f.id);
  const ev = useEvidence(f.id, 0);
  const inv = useInvestigation(f.investigation_id);
  const filings = useMemo(() => new Map((inv.data?.filings ?? []).map((x) => [x.id, x])), [inv.data]);
  const items = ev.data?.items ?? [];
  const earlier = items.find((e) => e.role === "earlier"), later = items.find((e) => e.role === "later"), context = items.find((e) => e.role === "context");
  const statement = !headline(f);
  const href = `/investigations/${f.investigation_id}/findings/${f.id}`;
  const side = (label: string, e = earlier) => (
    <figure className="sheet m-0 flex flex-col">
      <figcaption className="border-b border-rule px-4 py-2 text-small font-semibold text-ink-800">{label}</figcaption>
      <div className="px-4 py-3">
        {ev.isPending ? <Skeleton className="h-16" /> : e ? (
          <blockquote className={cx("source-c m-0", !e.quote.includes(" | ") && "line-clamp-[9]")}><QuoteBody e={e} spans={e.highlights.map((h) => ({ start: h.start, end: h.end, title: h.concept ? `XBRL ${h.concept}` : h.kind }))} mark={e.role !== "context"} /></blockquote>
        ) : (
          <p className="text-small text-ink-600">No passage on this side.</p>
        )}
      </div>
    </figure>
  );
  return (
    <div className="flex flex-col gap-4">
      <div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-small">
          <CategoryTag category={f.category} />
          <span className="ident text-ink-500">{f.display_id}</span>
          <SignalMeter signal={f.signal} score={f.signal_score} />
          <Link to={href} className="ml-auto inline-flex items-center gap-1">Open the full evidence <ArrowUpRight size={13} aria-hidden /> <kbd>Enter</kbd></Link>
        </div>
        <h2 className={cx("mt-2 text-ink-950", statement ? "quote text-[20px] leading-[28px]" : "text-h2 font-semibold")}>
          {statement ? `\u201c${subjectOf(f).replace(/\u2026$/, "")}\u2026\u201d` : subjectOf(f)}
        </h2>
      </div>
      {d.data ? <FigureStrip f={d.data} earlier={earlier} later={later} filings={filings} /> : <Skeleton className="h-[92px]" />}
      <div className="grid gap-3 md:grid-cols-2">
        {earlier ? side(`FY${earlier.fiscal_year} ${earlier.form ?? "10-K"}`) : side(context ? `Closest in FY${context.fiscal_year}, not a match` : "Earlier filing", context)}
        {later ? side(`FY${later.fiscal_year} ${later.form ?? "10-K"}`, later) : side(context ? `Closest in FY${context.fiscal_year}, not a match` : "Later filing", context)}
      </div>
      {d.data ? <SystemReading f={d.data} /> : <Skeleton className="h-24" />}
    </div>
  );
}

function shortTitle(i?: Investigation) {
  if (!i) return "";
  return `${i.company?.ticker ?? ""} ${i.title.replace(/^.*?:\s*/, "").replace(/,\s*FY\d{4}-FY\d{4}$/, "")}`.trim();
}

export function ReviewQueuePage() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const inv = sp.get("investigation") ?? "";
  const cat = sp.get("category") ?? "";
  const q = useReviewQueue({ investigation: inv || undefined, sort: "oldest" });
  const invs = useInvestigations();
  const listRef = useRef<HTMLDivElement>(null);

  const items = useMemo(() => (q.data?.items ?? []).filter((f) => !cat || f.category === cat), [q.data, cat]);
  const selId = Number(sp.get("f")) || items[0]?.id;
  const idx = Math.max(0, items.findIndex((f) => f.id === selId));
  const sel = items[idx];
  const select = (id: number) => setSp((p) => { p.set("f", String(id)); return p; }, { replace: true });
  const step = (d: number) => { const n = items[Math.min(Math.max(idx + d, 0), items.length - 1)]; if (n) select(n.id); };

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if ((t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) || e.ctrlKey || e.metaKey) return;
      if (e.key === "j" || e.key === "J" || e.key === "]") { e.preventDefault(); step(1); }
      if (e.key === "k" || e.key === "K" || e.key === "[") { e.preventDefault(); step(-1); }
      if (e.key === "Enter" && sel && t?.tagName !== "BUTTON" && t?.tagName !== "A") nav(`/investigations/${sel.investigation_id}/findings/${sel.id}`);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  useEffect(() => {
    listRef.current?.querySelector(`[data-id="${sel?.id}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel?.id]);

  // Grouped by investigation, oldest first within each.
  const groups = useMemo(() => {
    const m = new Map<number, FindingSummary[]>();
    items.forEach((f) => m.set(f.investigation_id, [...(m.get(f.investigation_id) ?? []), f]));
    return [...m.entries()];
  }, [items]);
  const invOf = (id: number) => invs.data?.items.find((i) => i.id === id);

  const advance = () => {
    // The decided finding leaves the queue on refetch; move the cursor to its neighbour.
    const n = items[idx + 1] ?? items[idx - 1];
    if (n) select(n.id);
  };

  return (
    <div className="flex min-h-screen flex-col max-lg:min-h-[calc(100vh-48px)]">
      <PageHead
        title="Review queue"
        sub={q.data ? <>{q.data.total} {q.data.total === 1 ? "candidate" : "candidates"} unreviewed or flagged for investigation, oldest first. Every decision can be undone, and the history is never deleted.</> : " "}
        actions={
          <div className="flex flex-wrap items-end gap-3">
            <Select label="Investigation" value={inv} onChange={(v) => setSp(v ? { investigation: v } : {})} options={(invs.data?.items ?? []).map((i) => ({ value: String(i.id), label: shortTitle(i) }))} className="min-w-[240px]" />
            <Select label="Category" value={cat} onChange={(v) => setSp((p) => { if (v) p.set("category", v); else p.delete("category"); p.delete("f"); return p; })} options={CATEGORY_ORDER.map((c) => ({ value: c, label: CATEGORY[c].label }))} />
          </div>
        }
      />

      {q.isError ? <div className="px-8"><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></div> : q.isPending ? <div className="px-8"><SkeletonRows rows={8} cols={2} /></div> : items.length === 0 ? (
        <div className="px-8 max-md:px-4">
          <EmptyState text={<span className="inline-flex items-center gap-2"><CheckCheck size={16} className="text-ok" aria-hidden /> The queue is empty. Every candidate in {inv ? "this investigation" : "these investigations"} has a decision.</span>} />
        </div>
      ) : (
        <>
          <div className="grid flex-1 grid-cols-[minmax(300px,380px)_minmax(0,1fr)] gap-6 px-8 pb-8 max-lg:grid-cols-1 max-md:px-4">
            <div ref={listRef} className="panel sticky top-4 max-h-[calc(100vh-180px)] self-start overflow-y-auto max-lg:static max-lg:max-h-[280px]" role="listbox" aria-label="Candidates for review" aria-activedescendant={sel ? `q-${sel.id}` : undefined}>
              {groups.map(([gid, fs]) => (
                <div key={gid} role="group" aria-label={shortTitle(invOf(gid))}>
                  <p className="sticky top-0 z-[1] flex items-baseline justify-between gap-2 border-b border-rule bg-paper-2 px-4 py-2 text-small font-semibold text-ink-800">
                    {shortTitle(invOf(gid)) || `Investigation ${gid}`}<span className="num font-normal text-ink-500">{fs.length}</span>
                  </p>
                  {fs.map((f) => {
                    const h = headline(f);
                    const on = f.id === sel?.id;
                    return (
                      <div
                        key={f.id}
                        id={`q-${f.id}`}
                        data-id={f.id}
                        role="option"
                        aria-selected={on}
                        tabIndex={on ? 0 : -1}
                        onClick={() => select(f.id)}
                        onKeyDown={(e) => { if (e.key === " ") { e.preventDefault(); select(f.id); } }}
                        className={cx("relative grid cursor-pointer grid-cols-[12px_1fr_auto] gap-x-2.5 border-b border-rule px-4 py-2.5 last:border-b-0", on ? "bg-v50 before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-v600" : "hover:bg-paper-2")}
                      >
                        <span className="pt-1"><CategoryGlyph category={f.category} size={9} /></span>
                        <span className="min-w-0">
                          <span className={cx("block truncate", h ? "text-[13.5px] font-semibold text-ink-950" : "quote text-[14px] text-ink-950")}>{h ? subjectOf(f) : `\u201c${subjectOf(f).replace(/\u2026$/, "")}\u2026\u201d`}</span>
                          <span className="num block truncate text-small text-ink-600">{h ? `${h.from} to ${h.to}` : transitionWord(f)}</span>
                          <span className="block text-micro text-ink-500">{f.status === "needs_investigation" ? "Flagged for investigation" : `Waiting ${ago(f.created_at).replace(/ ago$/, "")}`}</span>
                        </span>
                        <span className="text-right">
                          <span className="ident block text-ink-500">{f.display_id}</span>
                          {h?.change && <span className="num block text-small font-semibold text-ink-950">{h.change}</span>}
                        </span>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
            {sel && <section aria-label="Selected candidate" className="min-w-0"><Preview key={sel.id} f={sel} /></section>}
          </div>
          {sel && (
            <DecisionBar
              key={sel.id}
              finding={sel}
              onDecided={advance}
              nav={{ prev: idx > 0 ? () => step(-1) : undefined, next: idx < items.length - 1 ? () => step(1) : undefined, position: `${idx + 1} of ${items.length}` }}
            />
          )}
        </>
      )}
    </div>
  );
}
