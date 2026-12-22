// Response types for the backend's /api. Request bodies come from the generated openapi.d.ts (npm run gen:api);
// most responses are plain JSON objects without response models, so their shapes are written here from real
// responses captured against the dev database (2026-12-21). Fields marked optional were absent in some responses.
import type { components } from "./openapi";

export type InvestigationCreate = components["schemas"]["InvestigationCreate"];
export type ReviewRequest = components["schemas"]["ReviewRequest"];
export type IngestRequest = components["schemas"]["IngestRequest"];

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
}

export type Category =
  | "potential_contradiction"
  | "material_change"
  | "numerical_inconsistency"
  | "omission"
  | "not_comparable"
  | "insufficient_evidence";

export type ReviewStatus = "unreviewed" | "confirmed" | "rejected" | "legitimate_change" | "not_comparable" | "needs_investigation";

export interface CompanyRef { cik: string; name: string; ticker: string | null }

export interface Company extends CompanyRef {
  id: number;
  tickers: string[];
  exchanges: string[];
  sic: string | null;
  sic_description: string | null;
  fiscal_year_end: string | null;
  state_of_incorporation: string | null;
  submissions_fetched_at: string | null;
  facts_fetched_at: string | null;
  created_at: string;
  filing_status_counts?: Record<string, number>;
}

export interface SearchHit { cik: string; ticker: string | null; name: string; match: string; known: boolean }

export interface Filing {
  id: number;
  company_id: number;
  accession_number: string;
  form: string;
  filing_date: string | null;
  report_date: string | null;
  fiscal_year: number | null;
  fiscal_period: string | null;
  fiscal_year_source: string | null;
  primary_document: string | null;
  items: string | null;
  is_inline_xbrl: boolean;
  index_url: string;
  primary_document_url: string;
  status: string;
  status_detail: string | null;
  last_error: string | null;
  ingested_at: string | null;
  processed_at: string | null;
  company?: CompanyRef;
  document?: { id: number; byte_size: number; processing_report: Record<string, unknown> | null } | null;
  counts?: { sections: number; tables: number; facts: number; claims: number };
}

export interface Section {
  id: number;
  document_id: number;
  item_code: string | null;
  note_number: string | null;
  title: string;
  start_offset: number;
  end_offset: number;
  detection_method: string;
  confidence: number;
  length: number;
}

export interface Period { kind: string; start?: string | null; end?: string | null; fiscal_year?: number | null; label?: string; approx?: boolean; text?: string }

export interface ClaimNumber { raw: string; value: number | null; unit_kind: string | null; start: number; end: number; basis: string; role: string; period?: Period | null; fact_id: number | null }

export interface Claim {
  id: number;
  filing_id: number;
  section_id: number | null;
  fiscal_year: number | null;
  section_code: string | null;
  claim_type: string;
  secondary_types: string[];
  subject: string | null;
  predicate: string | null;
  text: string;
  start_offset: number;
  end_offset: number;
  numbers: ClaimNumber[];
  unit: string | null;
  period: Period | null;
  modality?: string;
  [k: string]: unknown;
}

export interface TableCell { raw: string; value: number | null; col: number; header: string | null; period_label: string | null; negative: boolean; percent: boolean; nil_dash: boolean }
export interface TableRow { row_index: number; label: string; cells: TableCell[]; start?: number; end?: number }
export interface FinancialTable {
  id: number;
  ordinal: number;
  section_id: number | null;
  start_offset: number;
  end_offset: number;
  caption: string | null;
  unit_text: string | null;
  scale: number;
  currency: string | null;
  column_headers: { col: number; text: string }[];
  rows: TableRow[];
  footnotes: string[];
}

export interface Fact {
  id: number;
  source: string;
  concept: string;
  unit: string | null;
  value: string;
  value_float: number | null;
  decimals: number | null;
  period_start: string | null;
  period_end: string | null;
  dims_key: string;
  fiscal_year: number | null;
  start_offset: number | null;
  end_offset: number | null;
}

export interface Run {
  id: number;
  investigation_id: number;
  run_number: number;
  status: "queued" | "running" | "succeeded" | "failed" | string;
  stage: string | null;
  progress: { stage: string; at: string; [k: string]: unknown }[];
  config_snapshot: Record<string, unknown>;
  counts: { findings?: number; by_category?: Partial<Record<Category, number>>; comparisons?: number; [k: string]: unknown };
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  investigation_title?: string;
}

export interface Investigation {
  id: number;
  company_id: number;
  title: string;
  topic_key: string;
  topic_query: string | null;
  fiscal_year_from: number;
  fiscal_year_to: number;
  filing_ids: number[];
  config: Record<string, unknown>;
  archived: boolean;
  created_at: string;
  latest_run: Run | null;
  /** Newest run of any status (queued, running, failed or succeeded). */
  current_run?: Run | null;
  company?: CompanyRef;
  filings?: Filing[];
  ready?: boolean;
  unprocessed?: string[];
  [k: string]: unknown;
}

export interface NumericHeadline {
  concept: string | null;
  unit: string | null;
  earlier_value: number | null;
  later_value: number | null;
  relative_change: number | null;
  difference: number | null;
  within_tolerance: boolean | null;
  unit_kind?: string | null;
  currency?: string | null;
  earlier_raw?: string | null;
  later_raw?: string | null;
}

export interface FindingSummary {
  id: number;
  display_id: string;
  seq: number;
  run_id: number;
  investigation_id: number;
  company_id: number;
  topic: string;
  category: Category;
  category_label: string;
  subject: string | null;
  title: string;
  earlier_period: Period | null;
  later_period: Period | null;
  earlier_filing_id: number | null;
  later_filing_id: number | null;
  signal: "high" | "medium" | "low" | string;
  signal_score: number;
  signal_is_heuristic: boolean;
  coverage_ratio: number;
  status: ReviewStatus;
  status_label: string;
  fingerprint: string;
  main_reason: string | null;
  numeric_headline: NumericHeadline | null;
  /** Which filings hold the statement: both (a comparison), earlier_only (not repeated), later_only (new). */
  sides?: "both" | "earlier_only" | "later_only" | "none";
  /** Matching key for one subject across year pairs. */
  subject_key?: string;
  llm_status: string | null;
  created_at: string;
}

export interface Highlight { start: number; end: number; kind: string; raw?: string; concept?: string }

export interface Evidence {
  id: number;
  finding_id: number;
  role: "earlier" | "later" | "context" | string;
  filing_id: number;
  document_id: number;
  section_id: number | null;
  start_offset: number;
  end_offset: number;
  quote: string;
  highlights: Highlight[];
  label: string;
  verified: boolean;
  source_url: string | null;
  accession_number?: string;
  form?: string;
  fiscal_year?: number | null;
  context_before?: string;
  context_after?: string;
  reverified_now?: boolean;
}

export interface Check { check: string; label: string; performed: boolean; found: boolean; evidence: { text?: string; quote?: string; [k: string]: unknown }[]; note: string | null }

export interface LlmResult {
  provider: string;
  tier: string;
  model: string | null;
  models?: string[];
  label?: string;
  status: "ok" | "failed" | "rejected" | "skipped" | "unavailable" | "disabled" | string;
  error_kind?: string | null;
  errors?: string[] | null;
  summary?: string;
  contextual_factors?: { factor: string; quote?: string; evidence_id?: string }[] | string[];
  quotes?: { evidence_id: string; role?: string; text: string }[];
  advisory_category?: string;
  agrees_with_engine?: boolean;
  usage?: { input_tokens: number; output_tokens: number; latency_ms: number; cost_usd_estimate: number | null; served_by?: string; models_tried?: string[] };
  cached_from_finding_id?: number;
  reused?: boolean;
  fallback_from?: { provider: string; error_kind: string; error: string } | null;
  [k: string]: unknown;
}

export interface FindingDetail extends FindingSummary {
  company: CompanyRef;
  earlier_claim: Claim | null;
  later_claim: Claim | null;
  earlier_fact_id: number | null;
  later_fact_id: number | null;
  evidence: Evidence[];
  explanation: string;
  explanation_source: string;
  contextual_reasons: { source: string; text: string; check?: string; label?: string }[];
  checks: Check[];
  numeric_comparison: Record<string, unknown> | null;
  alignment: { score?: number; components?: Record<string, number>; best_counterpart?: unknown; best_score?: number; new_disclosure?: boolean; [k: string]: unknown };
  confidence: { signal: string; score: number; components: Record<string, number | boolean>; note: string };
  evidence_coverage: { item: string; present: boolean }[];
  llm: LlmResult | null;
  is_latest_run: boolean;
  latest_finding_id?: number | null;
  semantic?: Record<string, unknown>;
  temporal_relation?: string | null;
}

export interface ReviewEvent {
  id: number;
  finding_id: number;
  action: "status" | "comment" | "undo" | "carry_over" | string;
  previous_status: string | null;
  new_status: string | null;
  note: string | null;
  actor: string;
  created_at: string;
  request_id?: string | null;
  is_system: boolean;
  [k: string]: unknown;
}

export interface ReviewResult {
  event: ReviewEvent;
  finding: FindingSummary;
  requested_finding_id: number;
  resolved_to_latest_run: boolean;
  not_in_latest_run?: boolean;
  replayed: boolean;
}

export interface Job {
  id: number;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed" | string;
  attempts: number;
  max_attempts: number;
  payload: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  filing_id: number | null;
  run_id: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface Topic { key: string; label: string; description?: string; keywords?: string[]; sections?: string[]; concepts?: string[]; custom: boolean }

export interface LedgerItem {
  fingerprint: string;
  display_id: string;
  appearances: { run_number: number; finding_id: number; category: Category; status: ReviewStatus; signal: string }[];
  title: string;
  category: Category;
  status: ReviewStatus;
  last_finding_id: number;
  in_latest_run: boolean;
}

export interface Dashboard {
  companies: number;
  filings_by_status: Record<string, number>;
  jobs_by_status: Record<string, number>;
  investigations: number;
  findings_by_category: Partial<Record<Category, number>>;
  findings_by_status: Partial<Record<ReviewStatus, number>>;
  awaiting_review: number;
  recent_runs: Run[];
  failed_jobs: Job[];
  usage: { calls: number; input_tokens: number; output_tokens: number; cost_usd_estimate: number | null };
}

export interface SettingItem { key: string; value: unknown; label: string; scope: string; overridden: boolean }

export interface AiProviderInfo { name: string; label: string; key_configured: boolean; verified: string; data_note: string }

export interface AiStatus {
  provider: string;
  available: boolean;
  reason: string | null;
  models: { strong: string[]; cheap: string[] };
  ignored_model_overrides: string[];
  billing: string;
  auto_explain: boolean;
  fallback_provider: string;
  fallback_available: boolean;
  deadline_s: number;
  last_call: { ok: boolean; error_kind: string | null; error: string | null; model: string | null; at: number; retry_after_s: number | null } | null;
  degraded?: string | null;
  tasks: Record<string, string>;
  providers: AiProviderInfo[];
}

export interface Health {
  status: string;
  database: { ok: boolean; error: string | null };
  worker_running: boolean;
  llm_provider: string;
  ai: { provider: string; available: boolean; reason: string | null; last_call: unknown; degraded: string | null; auto_explain: boolean };
  sec_user_agent_is_default: boolean;
}

export interface SettingsResponse {
  items: SettingItem[];
  secrets: Record<string, boolean>;
  ai: AiStatus;
  fixed: { embedding_model: string; nli_model: string; sec_max_rps: number; sec_user_agent_is_default: boolean };
}

export interface UsageRow { model: string; task: string; calls: number; input_tokens: number; output_tokens: number; cost_usd_estimate: number; succeeded: number }
