import { ArrowUpRight } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useEvidence, useFinding, useInvestigations, useReviewQueue } from "../api/hooks";
import type { Category, FindingSummary } from "../api/types";
import { Marked } from "../components/evidence";
import { ReviewRail } from "../components/review";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, CategoryTag, SignalMeter } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Select, cx } from "../components/ui/primitives";
import { ago, figure, pct, periodLabel } from "../lib/format";
import { CATEGORY, CATEGORY_ORDER } from "../lib/labels";
import { useMedia } from "../lib/useMedia";

function Preview({ f }: { f: FindingSummary }) {
  const d = useFinding(f.id);
  const ev = useEvidence(f.id, 0);
  const items = ev.data?.items ?? [];
  const sides = [items.find((e) => e.role === "earlier"), items.find((e) => e.role === "later")];
  const h = f.numeric_headline;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="ident text-ink-500">{f.display_id}</span>
          <CategoryTag category={f.category} />
          <SignalMeter signal={f.signal} score={f.signal_score} />
          <Link to={`/investigations/${f.investigation_id}/findings/${f.id}`} className="ml-auto inline-flex items-center gap-1 text-small">
            Open full workspace <ArrowUpRight size={13} aria-hidden /> <kbd>Enter</kbd>
          </Link>
        </div>
        <h2 className="mt-1.5 text-h2 font-semibold">{f.title}</h2>
        <p className="m-0 mt-0.5 text-small text-ink-600">{periodLabel(f.earlier_period)} vs {periodLabel(f.later_period)}</p>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {sides.map((e, i) => (
          <figure key={i} className="sheet m-0 px-4 py-3">
            <figcaption className="label mb-1">{i === 0 ? "Earlier" : "Later"}{e ? `, ${e.form ?? "10-K"} FY${e.fiscal_year}` : ""}</figcaption>
            {ev.isPending ? <Skeleton className="h-16" /> : e ? (
              <blockquote className="source-c m-0"><span className="mark-hl"><Marked text={e.quote.replace(/ \| /g, "   ")} base={e.start_offset} spans={e.quote.includes(" | ") ? [] : e.highlights} /></span></blockquote>
            ) : (
              <p className="m-0 text-small text-ink-600">{i === 0 ? "No earlier passage: new disclosure." : "No later passage found."}</p>
            )}
          </figure>
        ))}
      </div>

      {h?.earlier_value != null && (
        <dl className="m-0 grid grid-cols-3 gap-4 rounded-[2px] border border-rule bg-paper-2 px-4 py-2.5">
          <div><dt className="label">Earlier</dt><dd className="num m-0 font-semibold">{figure(h.earlier_value, h)}</dd></div>
          <div><dt className="label">Later</dt><dd className="num m-0 font-semibold">{figure(h.later_value, h)}</dd></div>
          <div><dt className="label">Change</dt><dd className="num m-0 font-semibold text-change-t">{pct(h.relative_change)}</dd></div>
        </dl>
      )}

      <section className="reading px-3.5 py-2.5">
        <p className="m-0 mb-1 text-h3 font-semibold">System reading</p>
        <p className="m-0 text-[13.5px]">{d.data?.explanation ?? f.main_reason}</p>
      </section>
    </div>
  );
}

export function ReviewQueuePage() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const inv = sp.get("investigation") ?? "";
  const cat = sp.get("category") ?? "";
  const q = useReviewQueue({ investigation: inv || undefined, sort: "oldest" });
  const invs = useInvestigations();
  const listRef = useRef<HTMLOListElement>(null);
  const wide = useMedia("(min-width: 1280px)");

  const items = useMemo(() => (q.data?.items ?? []).filter((f) => !cat || f.category === cat), [q.data, cat]);
  const selId = Number(sp.get("f")) || items[0]?.id;
  const idx = Math.max(0, items.findIndex((f) => f.id === selId));
  const sel = items[idx];
  const select = (id: number) => setSp((p) => { p.set("f", String(id)); return p; }, { replace: true });

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA") || e.ctrlKey || e.metaKey) return;
      if (e.key === "j" || e.key === "J") { e.preventDefault(); const n = items[Math.min(idx + 1, items.length - 1)]; if (n) select(n.id); }
      if (e.key === "k" || e.key === "K") { e.preventDefault(); const n = items[Math.max(idx - 1, 0)]; if (n) select(n.id); }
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
  const title = (id: number) => invs.data?.items.find((i) => i.id === id)?.title ?? `Investigation ${id}`;

  const advance = () => {
    // The decided finding leaves the queue on refetch; keep the cursor at the same position.
    const n = items[idx + 1] ?? items[idx - 1];
    if (n) select(n.id);
  };

  return (
    <>
      <PageHead
        title="Review queue"
        sub={q.data ? `${q.data.total} ${q.data.total === 1 ? "candidate" : "candidates"} unreviewed or flagged for investigation, oldest first. Every decision can be undone; history is never deleted.` : " "}
      />
      <div className="flex flex-wrap items-end gap-3 px-6 pt-4 max-md:px-4">
        <Select label="Investigation" value={inv} onChange={(v) => setSp(v ? { investigation: v } : {})} options={(invs.data?.items ?? []).map((i) => ({ value: String(i.id), label: i.title }))} className="min-w-[280px]" />
        <Select label="Category" value={cat} onChange={(v) => setSp((p) => { if (v) p.set("category", v); else p.delete("category"); p.delete("f"); return p; })} options={CATEGORY_ORDER.map((c) => ({ value: c, label: CATEGORY[c].label }))} />
        <p className="m-0 mb-1.5 ml-auto text-small text-ink-500 max-md:hidden"><kbd>J</kbd> <kbd>K</kbd> move, <kbd>C</kbd> <kbd>R</kbd> <kbd>L</kbd> <kbd>N</kbd> <kbd>I</kbd> decide, <kbd>M</kbd> note</p>
      </div>

      {q.isError ? <div className="p-6"><ErrorPanel error={q.error} onRetry={() => q.refetch()} /></div> : q.isPending ? <div className="p-6"><SkeletonRows rows={8} cols={2} /></div> : items.length === 0 ? (
        <div className="p-6"><EmptyState text="The queue is empty. Every candidate in these investigations has a decision." /></div>
      ) : (
        <div className="grid gap-0 px-6 py-4 max-md:px-4 lg:grid-cols-[420px_minmax(0,1fr)]">
          <ol ref={listRef} className="m-0 max-h-[calc(100vh-210px)] list-none overflow-y-auto rounded-[2px] border border-rule bg-sheet p-0 max-lg:max-h-[300px]" aria-label="Candidates">
            {groups.map(([gid, fs]) => (
              <li key={gid}>
                <p className="sticky top-0 z-[1] m-0 border-b border-rule bg-paper-2 px-3.5 py-1.5 text-micro font-semibold text-ink-600">{title(gid)}</p>
                <ol className="m-0 list-none p-0">
                  {fs.map((f) => (
                    <li key={f.id} data-id={f.id}>
                      <button
                        onClick={() => select(f.id)}
                        aria-current={f.id === sel?.id}
                        className={cx("grid w-full grid-cols-[14px_1fr_auto] gap-x-2.5 border-b border-rule px-3.5 py-2.5 text-left", f.id === sel?.id ? "bg-v100" : "hover:bg-paper-2")}
                      >
                        <span className="pt-1"><CategoryGlyph category={f.category as Category} /></span>
                        <span className="min-w-0">
                          <span className="block truncate text-[13.5px] font-semibold">{f.subject ?? f.title}</span>
                          <span className="block truncate text-small text-ink-600">{f.title}</span>
                          <span className="block text-micro text-ink-500">{f.status === "needs_investigation" ? "Flagged for investigation" : `Unreviewed, ${ago(f.created_at)}`}</span>
                        </span>
                        <span className="ident text-ink-500">{f.display_id}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              </li>
            ))}
          </ol>
          {sel && (
            <div className="grid gap-6 border-rule-strong px-6 py-1 max-lg:px-0 max-lg:pt-5 lg:border-l xl:grid-cols-[minmax(0,1fr)_280px]">
              <Preview key={sel.id} f={sel} />
              <aside aria-label="Decision"><ReviewRail key={sel.id} finding={sel} compact={!wide} onDecided={advance} /></aside>
            </div>
          )}
        </div>
      )}
    </>
  );
}
