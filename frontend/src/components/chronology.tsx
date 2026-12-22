import { Fragment, useMemo } from "react";
import { Link } from "react-router";
import type { Category, Filing, FindingSummary } from "../api/types";
import { longDate } from "../lib/format";
import { bySeverity, fiscalYears, headline, subjectOf, transitionWord, yearsOf } from "../lib/findings";
import { CATEGORY, STATUS } from "../lib/labels";
import { useMedia } from "../lib/useMedia";
import { CategoryGlyph, StatusIcon } from "./ui/badges";
import { Tip, cx } from "./ui/primitives";

interface Cell { text: string; period?: string }
interface Row {
  key: string;
  label: string;
  figure: boolean;
  findings: FindingSummary[];
  values: Map<number, Cell>;
  stated: Set<number>;
  absent: Set<number>;
  transitions: Map<string, FindingSummary[]>;
}

const tkey = (a: number, b: number) => `${a}-${b}`;

function buildRows(findings: FindingSummary[], fy: Map<number, number>): Row[] {
  const rows = new Map<string, Row>();
  for (const f of findings) {
    const h = headline(f);
    const figure = h !== null;
    const key = `${figure ? "f" : "s"}:${f.subject_key || subjectOf(f).toLowerCase()}`;
    let r = rows.get(key);
    if (!r) {
      r = { key, label: subjectOf(f), figure, findings: [], values: new Map(), stated: new Set(), absent: new Set(), transitions: new Map() };
      rows.set(key, r);
    }
    r.findings.push(f);
    const [ya, yb] = yearsOf(f, fy);
    if (ya && yb) {
      const k = tkey(ya, yb);
      r.transitions.set(k, [...(r.transitions.get(k) ?? []), f].sort(bySeverity));
    }
    if (h) {
      if (ya && !r.values.has(ya)) r.values.set(ya, { text: h.from, period: f.earlier_period?.label });
      if (yb) r.values.set(yb, { text: h.to, period: f.later_period?.label });
    } else {
      if (f.sides === "earlier_only") { if (ya) r.stated.add(ya); if (yb) r.absent.add(yb); }
      else if (f.sides === "later_only") { if (yb) r.stated.add(yb); if (ya) r.absent.add(ya); }
      else { if (ya) r.stated.add(ya); if (yb) r.stated.add(yb); }
    }
  }
  for (const r of rows.values()) r.stated.forEach((y) => r.absent.delete(y));
  const best = (r: Row) => [...r.findings].sort(bySeverity)[0];
  const figures = [...rows.values()].filter((r) => r.figure).sort((a, b) => bySeverity(best(a), best(b)));
  const statements = [...rows.values()].filter((r) => !r.figure).sort((a, b) => {
    const ya = Math.min(...a.findings.map((f) => yearsOf(f, fy)[0] ?? 9999));
    const yb = Math.min(...b.findings.map((f) => yearsOf(f, fy)[0] ?? 9999));
    return ya - yb || bySeverity(best(a), best(b));
  });
  return [...figures, ...statements];
}

/** One finding as a mark on the line between two years. */
function Mark({ f, href }: { f: FindingSummary; href: string }) {
  const h = headline(f);
  const decided = f.status !== "unreviewed";
  const word = h?.change ?? transitionWord(f);
  return (
    <Tip
      content={
        <span className="block max-w-[300px]">
          <span className="block font-semibold">{f.display_id} {CATEGORY[f.category].label}</span>
          <span className="block">{f.title}</span>
          <span className="mt-1 block text-white/75">{STATUS[f.status].label}. Signal {f.signal} (heuristic).</span>
        </span>
      }
    >
      <Link
        to={href}
        className={cx(
          "relative z-[1] inline-flex h-7 items-center gap-1.5 rounded-full border bg-sheet px-2.5 text-[12.5px] font-semibold text-ink-950 no-underline shadow-[var(--shadow-sheet)] transition-[transform,box-shadow] duration-[120ms] hover:-translate-y-px hover:shadow-[var(--shadow-pop)]",
          decided && "bg-paper-2",
        )}
        style={{ borderColor: `color-mix(in srgb, ${CATEGORY[f.category].mark} 55%, transparent)` }}
        aria-label={`${f.display_id}: ${f.title}. ${STATUS[f.status].label}.`}
      >
        <CategoryGlyph category={f.category} size={9} />
        <span className="num whitespace-nowrap">{word}</span>
        {decided && <span style={{ color: STATUS[f.status].color }}><StatusIcon status={f.status} size={12} /></span>}
      </Link>
    </Tip>
  );
}

function lineColor(fs: FindingSummary[] | undefined): string | undefined {
  if (!fs?.length) return undefined;
  return `color-mix(in srgb, ${CATEGORY[fs[0].category].mark} 70%, white)`;
}

function Transition({ fs, both, href }: { fs?: FindingSummary[]; both: boolean; href: (f: FindingSummary) => string }) {
  if (!fs?.length) {
    // Both years known and nothing flagged: the figure moved less than the threshold.
    return both ? <div className="chrono-line h-full" data-dashed="" aria-hidden /> : <div aria-hidden />;
  }
  return (
    <div className="chrono-line anim-draw flex h-full flex-wrap items-center justify-center gap-1 py-1" style={{ ["--line" as string]: lineColor(fs) }}>
      {fs.map((f) => <Mark key={f.id} f={f} href={href(f)} />)}
    </div>
  );
}

function ValueCell({ row, year }: { row: Row; year: number }) {
  const v = row.values.get(year);
  if (row.figure) {
    if (!v) return <span className="text-ink-300" aria-label="not compared">{"\u2013"}</span>;
    return (
      <Tip content={v.period ? `Stated ${v.period}` : "Stated value"}>
        <span tabIndex={0} className="num rounded-[3px] text-[13.5px] font-semibold text-ink-950">{v.text}</span>
      </Tip>
    );
  }
  if (row.stated.has(year)) return <span className="inline-flex items-center gap-1.5 text-small text-ink-800"><i className="block h-2.5 w-2 rounded-[1px] bg-ink-800" aria-hidden />Stated</span>;
  if (row.absent.has(year)) return <span className="text-small text-ink-500">Absent</span>;
  return <span className="text-ink-300" aria-hidden>{"\u2013"}</span>;
}

/** Subjects as lines across fiscal years: values in the year columns, findings as marks between them. */
export function Chronology({ findings, filings, href }: { findings: FindingSummary[]; filings: Filing[]; href: (f: FindingSummary) => string }) {
  const fy = useMemo(() => fiscalYears(filings), [filings]);
  const years = useMemo(() => [...new Set(filings.map((f) => f.fiscal_year).filter((y): y is number => !!y))].sort(), [filings]);
  const rows = useMemo(() => buildRows(findings, fy), [findings, fy]);
  const wide = useMedia("(min-width: 900px)");
  const filingOf = (y: number) => filings.find((f) => f.fiscal_year === y);
  const figures = rows.filter((r) => r.figure);
  const statements = rows.filter((r) => !r.figure);

  if (!wide) return <ChronologyList rows={rows} fy={fy} href={href} />;

  const cols = ["minmax(220px,1.3fr)", ...years.flatMap((_, i) => (i < years.length - 1 ? ["116px", "minmax(112px,1fr)"] : ["116px"]))].join(" ");
  const group = (title: string, note: string, list: Row[]) =>
    list.length > 0 && (
      <>
        <div className="col-span-full mt-2 flex items-baseline gap-3 border-b border-rule-strong px-4 pb-2 pt-4 first:mt-0">
          <h3 className="text-[13.5px] font-semibold text-ink-950">{title}</h3>
          <span className="text-small text-ink-500">{note}</span>
        </div>
        {list.map((r) => (
          <div key={r.key} role="row" className="col-span-full grid items-center border-b border-rule px-4 last:border-b-0 hover:bg-paper-2/70" style={{ gridTemplateColumns: cols }}>
            <div role="rowheader" className={cx("py-3 pr-4", r.figure ? "text-[13.5px] font-semibold leading-5 text-ink-950" : "quote text-[14px] leading-[21px] text-ink-950")}>
              {r.figure ? r.label : <>{"\u201c"}{r.label.replace(/\u2026$/, "")}{r.label.endsWith("\u2026") ? "\u2026" : ""}{"\u201d"}</>}
            </div>
            {years.map((y, i) => (
              <Fragment key={y}>
                <div role="cell" className="flex justify-center py-3 text-center"><ValueCell row={r} year={y} /></div>
                {i < years.length - 1 && (
                  <div role="cell" className="h-full min-h-[48px]">
                    <Transition fs={r.transitions.get(tkey(y, years[i + 1]))} both={r.figure && r.values.has(y) && r.values.has(years[i + 1])} href={href} />
                  </div>
                )}
              </Fragment>
            ))}
          </div>
        ))}
      </>
    );

  return (
    <div role="table" aria-label="Chronology of findings by subject and fiscal year" className="panel overflow-hidden">
      <div role="row" className="sticky top-0 z-[2] grid items-end border-b border-rule-strong bg-paper-2 px-4 py-2.5" style={{ gridTemplateColumns: cols }}>
        <div role="columnheader" className="label">Subject</div>
        {years.map((y, i) => (
          <Fragment key={y}>
            <div role="columnheader" className="overflow-visible text-center">
              <span className="block text-[14px] font-semibold text-ink-950">FY{y}</span>
              <span className="block whitespace-nowrap text-micro text-ink-500">{filingOf(y)?.form ?? "10-K"}, filed {longDate(filingOf(y)?.filing_date)}</span>
            </div>
            {i < years.length - 1 && <div aria-hidden />}
          </Fragment>
        ))}
      </div>
      {group("Figures", "Values each filing states. A mark between two years is a finding; a dashed line moved less than the threshold.", figures)}
      {group("Statements", "Passages that appeared, disappeared or changed between filings, quoted from the filing.", statements)}
    </div>
  );
}

/** Narrow screens: each subject with its year-to-year steps listed. */
function ChronologyList({ rows, fy, href }: { rows: Row[]; fy: Map<number, number>; href: (f: FindingSummary) => string }) {
  return (
    <ol className="panel m-0 list-none divide-y divide-rule p-0" aria-label="Chronology of findings by subject">
      {rows.map((r) => (
        <li key={r.key} className="px-4 py-3">
          <p className={cx(r.figure ? "text-[14px] font-semibold" : "quote text-[14.5px] leading-[22px]", "text-ink-950")}>{r.figure ? r.label : `\u201c${r.label}\u201d`}</p>
          <ul className="m-0 mt-2 list-none space-y-1.5 p-0">
            {[...r.findings].sort((a, b) => (yearsOf(a, fy)[0] ?? 0) - (yearsOf(b, fy)[0] ?? 0)).map((f) => {
              const [ya, yb] = yearsOf(f, fy);
              const h = headline(f);
              return (
                <li key={f.id}>
                  <Link to={href(f)} className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-ink-800 no-underline">
                    <CategoryGlyph category={f.category} size={9} />
                    <span className="num">FY{ya} {h ? h.from : ""} to FY{yb} {h ? h.to : ""}</span>
                    <span className="num font-semibold text-ink-950">{h?.change ?? transitionWord(f)}</span>
                    {f.status !== "unreviewed" && <span className="text-small" style={{ color: STATUS[f.status].color }}>{STATUS[f.status].label}</span>}
                  </Link>
                </li>
              );
            })}
          </ul>
        </li>
      ))}
    </ol>
  );
}

export function CategoryLegend({ categories }: { categories: Category[] }) {
  return (
    <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-small text-ink-600" aria-label="Category marks">
      {categories.map((c) => (
        <li key={c} className="inline-flex items-center gap-1.5"><CategoryGlyph category={c} size={9} />{CATEGORY[c].short}</li>
      ))}
    </ul>
  );
}
