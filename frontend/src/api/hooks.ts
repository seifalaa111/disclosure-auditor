import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { del, get, newIdempotencyKey, post, put, qs } from "./client";
import type {
  AiStatus, Claim, Company, Dashboard, Evidence, Fact, Filing, FinancialTable, FindingDetail, FindingSummary, Health, Investigation,
  InvestigationCreate, Job, LedgerItem, LlmResult, Page, ReviewEvent, ReviewResult, ReviewStatus, Run, SearchHit, Section,
  SettingsResponse, Topic, UsageRow,
} from "./types";

const ACTIVE = new Set(["queued", "running", "fetching", "processing"]);
/** A filing between fetch and processing is "fetched"; with process=true a job is about to pick it up. */
const FILING_ACTIVE = new Set(["queued", "fetching", "fetched", "processing"]);

export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => get<Health>("/health"), refetchInterval: 15000, retry: false });
export const useAiStatus = () => useQuery({ queryKey: ["ai-status"], queryFn: () => get<AiStatus>("/ai/status"), refetchInterval: 30000 });
export const useDashboard = () => useQuery({ queryKey: ["dashboard"], queryFn: () => get<Dashboard>("/dashboard"), refetchInterval: 10000 });
export const useTopics = () => useQuery({ queryKey: ["topics"], queryFn: () => get<{ items: Topic[] }>("/topics"), staleTime: 3600_000 });

export const useCompanySearch = (q: string) =>
  useQuery({
    queryKey: ["company-search", q],
    queryFn: ({ signal }) => get<{ items: SearchHit[] }>(`/companies/search${qs({ q, limit: 8 })}`, signal),
    enabled: q.trim().length >= 1,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

export const useCompanies = () => useQuery({ queryKey: ["companies"], queryFn: () => get<Page<Company>>("/companies?page_size=200") });
export const useCompany = (cik: string) => useQuery({ queryKey: ["company", cik], queryFn: () => get<Company>(`/companies/${cik}`), retry: false, enabled: !!cik });

export const useCompanyFilings = (cik: string, forms = "10-K") =>
  useQuery({
    queryKey: ["company-filings", cik, forms],
    queryFn: () => get<Page<Filing> & { company: Company }>(`/companies/${cik}/filings${qs({ forms, page_size: 200 })}`),
    retry: false,
    enabled: !!cik,
    refetchInterval: (q) => (q.state.data?.items.some((f) => FILING_ACTIVE.has(f.status)) ? 3000 : false),
  });

export const useFilings = (p: Record<string, string | number | undefined>) =>
  useQuery({ queryKey: ["filings", p], queryFn: () => get<Page<Filing>>(`/filings${qs(p)}`), placeholderData: keepPreviousData });
export const useTables = (acc: string, page: number, enabled = true) =>
  useQuery({ queryKey: ["tables", acc, page], queryFn: () => get<Page<FinancialTable>>(`/filings/${acc}/tables${qs({ page, page_size: 200 })}`), enabled, placeholderData: keepPreviousData });
export const useFiling = (acc: string) => useQuery({ queryKey: ["filing", acc], queryFn: () => get<Filing>(`/filings/${acc}`) });
export const useSections = (acc: string) => useQuery({ queryKey: ["sections", acc], queryFn: () => get<{ items: Section[] }>(`/filings/${acc}/sections`) });
export const useSection = (id: number | null) =>
  useQuery({ queryKey: ["section-meta", id], queryFn: () => get<Section>(`/sections/${id}`), enabled: id !== null, staleTime: 3600_000 });
export const useSectionText = (id: number | null) =>
  useQuery({ queryKey: ["section", id], queryFn: () => get<Section & { text: string }>(`/sections/${id}?with_text=true`), enabled: id !== null });
export const useClaims = (p: Record<string, string | number | undefined>, enabled = true) =>
  useQuery({ queryKey: ["claims", p], queryFn: () => get<Page<Claim>>(`/claims${qs(p)}`), enabled, placeholderData: keepPreviousData });
/** Every claim of one item of a filing, across pages (an item can hold more claims than one page). */
export const useAllClaims = (filing: string, section: string | null) =>
  useQuery({
    queryKey: ["claims-all", filing, section],
    enabled: section !== null,
    queryFn: async () => {
      const out: Claim[] = [];
      for (let page = 1; page <= 50; page++) {
        const r = await get<Page<Claim>>(`/claims${qs({ filing, section: section ?? undefined, page, page_size: 200 })}`);
        out.push(...r.items);
        if (page >= r.pages) return { items: out, total: r.total };
      }
      return { items: out, total: out.length };
    },
  });
export const useFacts = (acc: string, p: Record<string, string | number | undefined>) =>
  useQuery({ queryKey: ["facts", acc, p], queryFn: () => get<Page<Fact>>(`/filings/${acc}/facts${qs(p)}`), placeholderData: keepPreviousData });

export const useJobs = (p: Record<string, string | number | undefined> = {}) =>
  useQuery({
    queryKey: ["jobs", p],
    queryFn: () => get<Page<Job>>(`/jobs${qs({ page_size: 50, ...p })}`),
    refetchInterval: (q) => (q.state.data?.items.some((j) => ACTIVE.has(j.status)) ? 2000 : 10000),
  });

export const useJob = (id: number | null) =>
  useQuery({
    queryKey: ["job", id],
    queryFn: () => get<Job>(`/jobs/${id}`),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.status) ? 1500 : false),
  });

export const useInvestigations = (p: Record<string, string | number | undefined> = {}, enabled = true) =>
  useQuery({
    queryKey: ["investigations", p],
    queryFn: () => get<Page<Investigation>>(`/investigations${qs({ page_size: 100, ...p })}`),
    enabled,
    refetchInterval: (q) => (q.state.data?.items.some((i) => i.current_run && ACTIVE.has(i.current_run.status)) ? 3000 : false),
  });

export const useInvestigation = (id: number) =>
  useQuery({
    queryKey: ["investigation", id],
    queryFn: () => get<Investigation>(`/investigations/${id}`),
    refetchInterval: (q) => (q.state.data?.current_run && ACTIVE.has(q.state.data.current_run.status) ? 1500 : false),
  });

export const useRun = (id: number | null) =>
  useQuery({
    queryKey: ["run", id],
    queryFn: () => get<Run>(`/runs/${id}`),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.status) ? 1500 : false),
  });

export const useLedger = (id: number) =>
  useQuery({ queryKey: ["ledger", id], queryFn: () => get<{ investigation_id: number; runs: Run[]; items: LedgerItem[] }>(`/investigations/${id}/ledger`) });

export const useFindings = (p: Record<string, string | number | undefined>) =>
  useQuery({ queryKey: ["findings", p], queryFn: () => get<Page<FindingSummary>>(`/findings${qs({ page_size: 200, ...p })}`), placeholderData: keepPreviousData });

export const useFinding = (id: number) => useQuery({ queryKey: ["finding", id], queryFn: () => get<FindingDetail>(`/findings/${id}`) });
export const useEvidence = (id: number, contextChars = 700) =>
  useQuery({ queryKey: ["evidence", id, contextChars], queryFn: () => get<{ finding_id: number; items: Evidence[] }>(`/findings/${id}/evidence${qs({ context_chars: contextChars })}`) });
export const useReviews = (id: number) =>
  useQuery({ queryKey: ["reviews", id], queryFn: () => get<{ finding_id: number; status: ReviewStatus; items: ReviewEvent[] }>(`/findings/${id}/reviews`) });

export const useReviewQueue = (p: Record<string, string | number | undefined>) =>
  useQuery({ queryKey: ["review-queue", p], queryFn: () => get<Page<FindingSummary>>(`/review-queue${qs({ page_size: 200, ...p })}`), placeholderData: keepPreviousData });

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => get<SettingsResponse>("/settings") });
export const useUsageSummary = () => useQuery({ queryKey: ["usage-summary"], queryFn: () => get<{ items: UsageRow[]; note: string }>("/usage/summary") });

// ---- Mutations ----
function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

export interface ReviewInput {
  findingId: number;
  action: "status" | "comment" | "undo";
  new_status?: ReviewStatus;
  expected_status?: ReviewStatus;
  note?: string;
}

/** Each call is one analyst action with its own Idempotency-Key; a retry of the same action reuses it. */
export function useReview() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: ({ findingId, key, ...body }: ReviewInput & { key?: string }) =>
      post<ReviewResult>(`/findings/${findingId}/reviews`, body, key ?? newIdempotencyKey()),
    onSuccess: () => inv("finding", "findings", "reviews", "review-queue", "dashboard", "ledger"),
  });
}

/** Undo that keeps working after the component that offered it unmounts (the queue moves on after a decision):
 *  it calls the API directly and refreshes through the app-wide query client. */
export function useUndoDecision() {
  const qc = useQueryClient();
  return async (findingId: number, expected: ReviewStatus): Promise<ReviewResult> => {
    const r = await post<ReviewResult>(`/findings/${findingId}/reviews`, { action: "undo", expected_status: expected }, newIdempotencyKey());
    ["finding", "findings", "reviews", "review-queue", "dashboard", "ledger"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    return r;
  };
}

export function useExplain() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: ({ findingId, refresh }: { findingId: number; refresh?: boolean }) =>
      post<{ finding_id: number; llm: LlmResult }>(`/findings/${findingId}/explain${qs({ refresh: refresh || undefined })}`),
    onSettled: () => inv("finding", "ai-status", "findings"),
  });
}

export function useRefreshCompany() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: ({ cik, fyFrom }: { cik: string; fyFrom?: number }) => post<{ job: Job; created: boolean }>(`/companies/${cik}/refresh${qs({ fy_from: fyFrom })}`),
    onSuccess: () => inv("jobs", "companies"),
  });
}

export function useIngest() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (body: { cik: string; accessions: string[]; process: boolean }) => post<{ items: { accession: string; job: Job; created: boolean }[]; missing: string[] }>("/filings/ingest", body),
    onSuccess: () => inv("jobs", "company-filings", "filings", "dashboard"),
  });
}

export function useCreateInvestigation() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (body: InvestigationCreate) => post<Investigation>("/investigations", body),
    onSuccess: () => inv("investigations", "dashboard"),
  });
}

export function useStartRun() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (id: number) => post<{ run: Run; job_id: number }>(`/investigations/${id}/runs`),
    onSuccess: () => inv("investigation", "investigations", "dashboard", "jobs"),
  });
}

export function useArchiveInvestigation() {
  const inv = useInvalidate();
  return useMutation({ mutationFn: (id: number) => del<Investigation>(`/investigations/${id}`), onSuccess: () => inv("investigations", "dashboard") });
}

export function useRetryJob() {
  const inv = useInvalidate();
  return useMutation({ mutationFn: (id: number) => post<Job>(`/jobs/${id}/retry`), onSuccess: () => inv("jobs", "dashboard") });
}

export function useSaveSettings() {
  const inv = useInvalidate();
  return useMutation({
    mutationFn: (changes: Record<string, unknown>) => put<SettingsResponse>("/settings", changes),
    onSuccess: () => inv("settings", "ai-status", "health"),
  });
}
