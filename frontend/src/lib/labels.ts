import type { Category, ReviewStatus } from "../api/types";

// Sentence-case copy (UI_UX_SPECIFICATION section 6). Never "fraud", "misstatement" or "lie".
export const CATEGORY: Record<Category, { label: string; short: string; text: string; mark: string; glyph: Glyph }> = {
  potential_contradiction: { label: "Potential contradiction", short: "Potential contradiction", text: "var(--color-contra-t)", mark: "var(--color-contra)", glyph: "diamond" },
  material_change: { label: "Material disclosure change", short: "Material change", text: "var(--color-change-t)", mark: "var(--color-change)", glyph: "disc" },
  numerical_inconsistency: { label: "Numerical inconsistency candidate", short: "Numerical candidate", text: "var(--color-num-t)", mark: "var(--color-num)", glyph: "square" },
  omission: { label: "Omission or withdrawal", short: "Omission", text: "var(--color-ink-600)", mark: "var(--color-ink-600)", glyph: "hollow-square" },
  not_comparable: { label: "Not comparable", short: "Not comparable", text: "var(--color-ink-500)", mark: "var(--color-ink-500)", glyph: "slash-circle" },
  insufficient_evidence: { label: "Insufficient evidence", short: "Insufficient", text: "var(--color-ink-500)", mark: "var(--color-ink-500)", glyph: "dotted-circle" },
};

export const CATEGORY_ORDER: Category[] = [
  "potential_contradiction",
  "numerical_inconsistency",
  "material_change",
  "omission",
  "not_comparable",
  "insufficient_evidence",
];

export type Glyph = "diamond" | "disc" | "square" | "hollow-square" | "slash-circle" | "dotted-circle";

export const STATUS: Record<ReviewStatus, { label: string; verb: string; done: string; key: string; color: string }> = {
  unreviewed: { label: "Unreviewed", verb: "Mark as unreviewed", done: "Marked as unreviewed", key: "", color: "var(--color-ink-600)" },
  confirmed: { label: "Confirmed by analyst", verb: "Confirm", done: "Confirmed", key: "C", color: "var(--color-ink-800)" },
  rejected: { label: "Rejected", verb: "Reject", done: "Rejected", key: "R", color: "var(--color-ink-500)" },
  legitimate_change: { label: "Legitimate change", verb: "Mark as legitimate change", done: "Marked as legitimate change", key: "L", color: "var(--color-ok)" },
  not_comparable: { label: "Not comparable", verb: "Mark as not comparable", done: "Marked as not comparable", key: "N", color: "var(--color-ink-500)" },
  needs_investigation: { label: "Needs investigation", verb: "Flag for investigation", done: "Flagged for investigation", key: "I", color: "var(--color-warn)" },
};

export const DECISIONS: ReviewStatus[] = ["confirmed", "rejected", "legitimate_change", "not_comparable", "needs_investigation"];

export const SIGNAL_LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };

export const STAGE_LABEL: Record<string, string> = {
  facts_track: "Compare XBRL facts",
  text_track: "Align and compare statements",
  verify_and_persist: "Verify evidence",
  persisting: "Save findings",
  done: "Done",
};

export const JOB_KIND: Record<string, string> = {
  refresh_company: "Refresh company filings",
  fetch_filing: "Fetch filing",
  company_facts: "Fetch XBRL company facts",
  process_filing: "Parse, extract claims, index",
  run_investigation: "Run investigation",
};

export const CHECK_LABEL_FALLBACK = "Context check";

/** Measurement basis of an extracted figure (backend claims/lexicon.py BASIS_PATTERNS plus the per-share and
 *  forward qualifiers in claims/extractor.py). Unknown keys fall back to the key itself. */
export const BASIS_LABEL: Record<string, string> = {
  unspecified: "Not stated", principal: "Principal", carrying: "Carrying amount", fair_value: "Fair value",
  current: "Current portion", noncurrent: "Non-current", gross: "Gross", net: "Net", non_gaap: "Non-GAAP",
  total: "Total", per_share: "Per share",
};
export const basisLabel = (b: unknown): string => BASIS_LABEL[String(b ?? "unspecified")] ?? String(b ?? "");
