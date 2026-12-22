// Number and date formatting in the system's voice: tabular figures, U+2212 minus, explicit units.
const MINUS = "\u2212";

export function money(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  const cur = !unit || unit === "USD" ? "$" : "";
  const a = Math.abs(v);
  const sign = v < 0 ? MINUS : "";
  if (unit && unit !== "USD" && !/USD/.test(unit)) return sign + compact(a) + (unit === "pure" ? "" : " " + unit.replace(/^iso4217:/, ""));
  if (a >= 1e9) return `${sign}${cur}${(a / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `${sign}${cur}${(a / 1e6).toFixed(1)}M`;
  return `${sign}${cur}${a.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
}

function compact(a: number): string {
  if (a >= 1e9) return (a / 1e9).toFixed(1) + "B";
  if (a >= 1e6) return (a / 1e6).toFixed(1) + "M";
  return a.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

export function pct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  const p = v * 100;
  const s = Math.abs(p).toFixed(digits);
  return (p < 0 ? MINUS : p > 0 ? "+" : "") + s + "%";
}

export function signed(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined) return "n/a";
  return (v > 0 ? "+" : "") + money(v, unit);
}

export interface UnitInfo { unit?: string | null; unit_kind?: string | null; currency?: string | null }

/** A figure in its own unit. XBRL facts carry a unit; text claims carry a unit kind. A percentage never renders as dollars. */
export function figure(v: number | null | undefined, u: UnitInfo): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  if (u.unit) return money(v, u.unit);
  if (u.unit_kind === "percent") return `${v < 0 ? MINUS : ""}${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 3 })}%`;
  if (u.unit_kind === "currency" || u.currency) return money(v, u.currency && u.currency !== "USD" ? u.currency : "USD");
  return (v < 0 ? MINUS : "") + compact(Math.abs(v));
}

/** A difference in its own unit; percentages differ in percentage points. */
export function figureDiff(v: number | null | undefined, u: UnitInfo): string {
  if (v === null || v === undefined) return "n/a";
  const sign = v > 0 ? "+" : "";
  if (!u.unit && u.unit_kind === "percent") return `${sign}${v < 0 ? MINUS : ""}${Math.abs(v).toFixed(2)} pp`;
  return sign + figure(v, u);
}

export function int(v: number | null | undefined): string {
  return v === null || v === undefined ? "n/a" : v.toLocaleString("en-US");
}

function parse(d: string): Date {
  // The API returns naive UTC timestamps (no zone); dates are plain YYYY-MM-DD.
  return new Date(/T/.test(d) && !/[Z+]|-\d\d:\d\d$/.test(d) ? d + "Z" : d);
}

export function date(d: string | null | undefined): string {
  if (!d) return "n/a";
  return d.slice(0, 10);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 24 Sep 2022: for reading in prose and headings. Tables keep ISO dates, which sort and scan. */
export function longDate(d: string | null | undefined): string {
  if (!d || !/^\d{4}-\d{2}-\d{2}/.test(d)) return d ?? "n/a";
  const [y, m, day] = d.slice(0, 10).split("-").map(Number);
  return `${day} ${MONTHS[m - 1]} ${y}`;
}

export function dateTime(d: string | null | undefined): string {
  if (!d) return "n/a";
  const x = parse(d);
  return x.toLocaleString("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).replace(",", "");
}

export function ago(d: string | null | undefined): string {
  if (!d) return "";
  const s = (Date.now() - parse(d).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const days = Math.round(s / 86400);
  return days === 1 ? "1 day ago" : `${days} days ago`;
}

export function seconds(a: string | null | undefined, b: string | null | undefined): string {
  if (!a || !b) return "";
  const s = (parse(b).getTime() - parse(a).getTime()) / 1000;
  return s < 60 ? `${s.toFixed(1)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

export function periodLabel(p: { label?: string; end?: string | null; fiscal_year?: number | null } | null | undefined): string {
  if (!p) return "n/a";
  if (p.label) return p.label;
  if (p.fiscal_year) return `FY${p.fiscal_year}`;
  return p.end ?? "n/a";
}

export function fy(n: number | null | undefined): string {
  return n ? `FY${n}` : "FY n/a";
}

export function fiscalYearEnd(mmdd: string | null | undefined): string {
  if (!mmdd || mmdd.length !== 4) return "n/a";
  const m = Number(mmdd.slice(0, 2));
  return new Date(2000, m - 1, 1).toLocaleString("en-US", { month: "long" }) + " " + Number(mmdd.slice(2));
}
