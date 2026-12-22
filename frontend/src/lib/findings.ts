// How a finding reads in lists and in the chronology: its figures, its fiscal years, its line.
import type { Category, Filing, FindingSummary } from "../api/types";
import { CATEGORY_ORDER } from "./labels";
import { figure, figureDiff, longDate, pct } from "./format";

export interface Headline { from: string; to: string; change: string | null; rate: boolean; direction: "up" | "down" | "flat" }

/** The deciding figures, each in its own unit. Rates move in percentage points, amounts by a percentage. */
export function headline(f: FindingSummary): Headline | null {
  const h = f.numeric_headline;
  if (!h || h.earlier_value == null || h.later_value == null) return null;
  const u = { unit: h.unit, unit_kind: h.unit_kind, currency: h.currency };
  const rate = !h.unit && h.unit_kind === "percent";
  const diff = h.difference ?? h.later_value - h.earlier_value;
  const change = rate ? figureDiff(diff, u) : h.relative_change != null ? pct(h.relative_change) : null;
  return { from: figure(h.earlier_value, u), to: figure(h.later_value, u), change, rate, direction: diff > 0 ? "up" : diff < 0 ? "down" : "flat" };
}

/** Fiscal year of each filing of an investigation, by filing id. */
export function fiscalYears(filings: Filing[] | undefined): Map<number, number> {
  const m = new Map<number, number>();
  (filings ?? []).forEach((f) => f.fiscal_year && m.set(f.id, f.fiscal_year));
  return m;
}

export function yearsOf(f: FindingSummary, fy: Map<number, number>): [number | null, number | null] {
  return [f.earlier_filing_id ? fy.get(f.earlier_filing_id) ?? null : null, f.later_filing_id ? fy.get(f.later_filing_id) ?? null : null];
}

/** What happened between two years, in words: the chip of a chronology transition. */
export function transitionWord(f: FindingSummary): string {
  if (f.sides === "earlier_only") return "Not repeated";
  if (f.sides === "later_only") return "New";
  if (f.category === "insufficient_evidence") return "Unclear";
  if (f.category === "not_comparable") return "Not comparable";
  if (f.category === "potential_contradiction") return "Conflict";
  if (f.category === "numerical_inconsistency") return "Restated";
  return "Changed";
}

const rank = (c: Category) => CATEGORY_ORDER.indexOf(c);

/** The most serious finding first: category order, then signal. */
export function bySeverity(a: FindingSummary, b: FindingSummary): number {
  return rank(a.category) - rank(b.category) || b.signal_score - a.signal_score || a.seq - b.seq;
}

export function isFigure(f: FindingSummary): boolean {
  return headline(f) !== null;
}

/** The subject as shown: a verbatim opening of a statement keeps its own words; strip the system suffix of old titles. */
export function subjectOf(f: FindingSummary): string {
  return f.subject || f.title.split(":")[0];
}

export function short(n: number | null): string {
  return n ? `FY${String(n).slice(2)}` : "";
}

type PeriodLike = { kind?: string; start?: string | null; end?: string | null; label?: string; fiscal_year?: number | null } | null | undefined;

/** A period in words: "as of 24 Sep 2022", "year ended 30 Sep 2023", or the label the engine gave it. */
export function periodText(p: PeriodLike): string {
  if (!p) return "";
  if (p.kind === "instant" && p.end) return `as of ${longDate(p.end)}`;
  if (p.kind === "duration" && p.end) {
    const days = p.start ? (Date.parse(p.end) - Date.parse(p.start)) / 86_400_000 : 0;
    if (!p.start) return `period ended ${longDate(p.end)}`;
    return days > 350 && days < 380 ? `year ended ${longDate(p.end)}` : `${longDate(p.start)} to ${longDate(p.end)}`;
  }
  if (p.label) return p.label.replace(/(\d{4}-\d{2}-\d{2})/g, (d) => longDate(d));
  return p.fiscal_year ? `FY${p.fiscal_year}` : "";
}
