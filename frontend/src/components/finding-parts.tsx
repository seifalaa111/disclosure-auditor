import { ArrowRight, ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Category, Evidence, Filing, FindingDetail } from "../api/types";
import { figure, figureDiff, pct } from "../lib/format";
import { headline, periodText, transitionWord } from "../lib/findings";
import { CATEGORY, CATEGORY_ORDER } from "../lib/labels";
import { CategoryGlyph } from "./ui/badges";
import { cx } from "./ui/primitives";

type NC = Record<string, unknown>;

/** Engine text writes negative figures with a hyphen; show a true minus sign. */
const minus = (t: string) => t.replace(/(^|[\s(])-(?=[$\d])/g, "$1\u2212");


/** The deciding figures, large: the one thing to read before the passages. */
export function FigureStrip({ f, earlier, later, filings }: { f: FindingDetail; earlier?: Evidence; later?: Evidence; filings: Map<number, Filing> }) {
  const h = headline(f);
  const n = (f.numeric_comparison ?? {}) as NC;
  const fyA = earlier?.fiscal_year ?? (f.earlier_filing_id ? filings.get(f.earlier_filing_id)?.fiscal_year : null);
  const fyB = later?.fiscal_year ?? (f.later_filing_id ? filings.get(f.later_filing_id)?.fiscal_year : null);
  const nh = f.numeric_headline;
  const u = { unit: nh?.unit ?? null, unit_kind: nh?.unit_kind ?? null, currency: nh?.currency ?? null };
  const tol = typeof n.tolerance === "number" ? (n.tolerance as number) : undefined;

  const cell = (year: number | null | undefined, period: string, value: ReactNode, muted = false) => (
    <div className="min-w-0">
      <p className="text-small text-ink-600"><span className="font-semibold text-ink-800">FY{year}</span>{period && <>, {period}</>}</p>
      <p className={cx("num mt-0.5 text-[28px] font-semibold leading-9 tracking-[-0.01em]", muted ? "text-ink-500" : "text-ink-950")}>{value}</p>
    </div>
  );

  let left: ReactNode, right: ReactNode, change: ReactNode;
  if (h) {
    left = cell(fyA, periodText(f.earlier_period), h.from);
    right = cell(fyB, periodText(f.later_period), h.to);
    change = (
      <div>
        <p className="text-small text-ink-600">Change</p>
        <p className="num mt-0.5 text-[28px] font-semibold leading-9 text-ink-950">{h.change ?? figureDiff(nh?.difference, u)}</p>
        <p className="num text-small text-ink-600">
          {h.rate ? <>relative {pct(nh?.relative_change)}</> : <>{figureDiff(nh?.difference, u)}</>}
          {tol !== undefined && <>, beyond the {figure(tol, u)} rounding tolerance</>}
        </p>
      </div>
    );
  } else {
    const stated = <span className="text-[22px]">Stated</span>;
    const missing = <span className="text-[22px]">{f.sides === "earlier_only" ? "Not found" : "Absent"}</span>;
    left = cell(fyA, "", f.sides === "later_only" ? missing : stated, f.sides === "later_only");
    right = cell(fyB, "", f.sides === "earlier_only" ? missing : f.sides === "later_only" ? <span className="text-[22px]">New</span> : <span className="text-[22px]">Stated again</span>, f.sides === "earlier_only");
    change = (
      <div>
        <p className="text-small text-ink-600">Reading</p>
        <p className="mt-0.5 text-[22px] font-semibold leading-9 text-ink-950">{transitionWord(f)}</p>
        {f.alignment?.best_score !== undefined && f.sides !== "both" && <p className="num text-small text-ink-600">closest match {Number(f.alignment.best_score).toFixed(2)}, below the threshold</p>}
        {f.alignment?.score !== undefined && f.sides === "both" && <p className="num text-small text-ink-600">aligned, match {Number(f.alignment.score).toFixed(2)}</p>}
      </div>
    );
  }
  return (
    // Sized by its own width, not the viewport's: the same strip sits in the full evidence page and the narrower queue preview.
    <div className="panel @container">
      <div className="grid grid-cols-[minmax(0,1fr)_32px_minmax(0,1fr)_minmax(0,1.1fr)] items-center gap-x-6 gap-y-4 px-6 py-4 @max-2xl:grid-cols-[minmax(0,1fr)_20px_minmax(0,1fr)] @max-2xl:gap-x-4 @max-2xl:px-5">
        {left}
        <ArrowRight size={20} strokeWidth={1.5} className="text-ink-300" aria-hidden />
        {right}
        <div className="border-l border-rule pl-6 @max-2xl:col-span-full @max-2xl:border-l-0 @max-2xl:border-t @max-2xl:pl-0 @max-2xl:pt-3">{change}</div>
      </div>
    </div>
  );
}

export function SystemReading({ f }: { f: FindingDetail }) {
  const engine = f.explanation_source === "rules" ? (f.semantic && Object.keys(f.semantic).length ? "Rules and NLI" : "Rules") : f.explanation_source;
  return (
    <section className="reading rounded-r-[6px] px-4 py-3.5" aria-labelledby="reading">
      <h3 id="reading" className="mb-1.5 flex items-center gap-2 text-[14px] font-semibold">
        Why it was flagged
        <span className="rounded-full border border-v600/35 bg-sheet px-1.5 text-micro font-medium text-v700">{engine}</span>
      </h3>
      <p className="max-w-[78ch] text-[14px] leading-[22px] text-ink-950">{minus(f.contextual_reasons.length ? f.explanation.split(/\s(?:Context found|Possible context):/)[0] : f.explanation)}</p>
      {f.contextual_reasons.length > 0 && (
        <ul className="m-0 mt-2.5 list-none space-y-1 p-0">
          {f.contextual_reasons.map((r, i) => (
            <li key={i} className="grid grid-cols-[14px_1fr] gap-1.5 text-small text-ink-800">
              <span className="pt-[6px]"><i className="block h-1 w-1 rounded-full bg-v600" /></span>
              <span>{r.label && r.source === "context_check" ? <><span className="font-semibold">{r.label}:</span> {minus(r.text)}</> : minus(r.text)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Findings of one run by category: a thin segmented bar with the counts beside it. */
export function CategoryBar({ by, total, className }: { by: Partial<Record<Category, number>>; total: number; className?: string }) {
  if (!total) return <span className="text-small text-ink-500">No findings</span>;
  return (
    <span className={cx("flex min-w-0 flex-col gap-1.5", className)}>
      <span className="flex h-1.5 w-full gap-[2px] overflow-hidden rounded-full" aria-hidden>
        {CATEGORY_ORDER.filter((c) => by[c]).map((c) => (
          <i key={c} className="block h-full" style={{ flex: by[c], background: CATEGORY[c].mark, opacity: c === "not_comparable" || c === "insufficient_evidence" ? 0.45 : 1 }} />
        ))}
      </span>
      <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-small text-ink-600">
        {CATEGORY_ORDER.filter((c) => by[c]).map((c) => (
          <span key={c} className="inline-flex items-center gap-1 whitespace-nowrap"><CategoryGlyph category={c} size={8} /><span className="num font-semibold text-ink-800">{by[c]}</span> {CATEGORY[c].short.toLowerCase()}</span>
        ))}
      </span>
    </span>
  );
}

/** A collapsible block of supporting detail, closed or open by default. */
export function Fold({ title, summary, children, open: initial = true, id }: { title: string; summary?: ReactNode; children: ReactNode; open?: boolean; id: string }) {
  const [open, setOpen] = useState(initial);
  return (
    <section className="border-t border-rule pt-3" aria-labelledby={id}>
      <h3 id={id}>
        <button className="flex w-full items-baseline justify-between gap-2 text-left text-[14px] font-semibold text-ink-950" onClick={() => setOpen(!open)} aria-expanded={open}>
          {title}
          <span className="flex items-center gap-1.5 text-small font-normal text-ink-500">
            {summary}
            <ChevronDown size={13} className={cx("transition-transform duration-[200ms]", open && "rotate-180")} aria-hidden />
          </span>
        </button>
      </h3>
      {open && <div className="mt-2.5">{children}</div>}
    </section>
  );
}
