import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, Download, Plus, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useCompanies, useCompany, useCompanyFilings, useIngest, useInvestigations, useJob, useRefreshCompany, useTopics } from "../api/hooks";
import type { Filing, Investigation } from "../api/types";
import { CategoryBar } from "../components/finding-parts";
import { PageHead, Section } from "../components/Shell";
import { FormTag, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows, errorText, useToast } from "../components/ui/feedback";
import { Button, cx } from "../components/ui/primitives";
import { ago, fiscalYearEnd, fy, longDate } from "../lib/format";

export function CompaniesPage() {
  const q = useCompanies();
  return (
    <>
      <PageHead title="Companies" sub="Companies whose SEC filing index is in the library. Search the SEC company index with Ctrl K to add another." />
      <div className="px-8 pb-10 max-md:px-4">
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows /> : q.data.items.length === 0 ? (
          <EmptyState text="No companies yet. Search the SEC company index (Ctrl K) to begin." />
        ) : (
          <ul className="grid list-none gap-4 p-0 sm:grid-cols-2 xl:grid-cols-3">
            {q.data.items.map((c) => (
              <li key={c.cik}>
                <Link to={`/companies/${c.cik}`} className="panel flex h-full flex-col gap-1 px-5 py-4 text-ink-950 no-underline transition-colors hover:border-rule-strong hover:bg-paper-2">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="truncate text-[16px] font-semibold">{c.name}</span>
                    <span className="ident text-ink-600">{c.ticker}</span>
                  </span>
                  <span className="text-small text-ink-600">{c.sic_description}</span>
                  <span className="mt-auto pt-2 text-small text-ink-500">Fiscal year ends {fiscalYearEnd(c.fiscal_year_end)}. Index fetched {ago(c.submissions_fetched_at)}.</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

function RefreshButton({ cik, label = "Fetch filing index", primary }: { cik: string; label?: string; primary?: boolean }) {
  const refresh = useRefreshCompany();
  const [jobId, setJobId] = useState<number | null>(null);
  const job = useJob(jobId);
  const toast = useToast();
  const busy = refresh.isPending || (job.data && (job.data.status === "queued" || job.data.status === "running"));
  // The index job runs in the background: when it finishes, reload what it changed.
  const qc = useQueryClient();
  useEffect(() => {
    if (job.data?.status === "succeeded") ["company", "company-filings", "companies", "filings"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  }, [job.data?.status, qc]);
  const thisYear = new Date().getFullYear();
  return (
    <span className="inline-flex flex-col items-start gap-1">
      <Button
        variant={primary ? "primary" : "secondary"}
        icon={<RefreshCw size={14} strokeWidth={1.75} />}
        loading={!!busy}
        loadingText="Fetching from SEC"
        onClick={() => refresh.mutate({ cik, fyFrom: thisYear - 6 }, { onSuccess: (r) => setJobId(r.job.id), onError: (e) => toast({ text: errorText(e), tone: "error" }) })}
      >
        {label}
      </Button>
      {job.data?.status === "failed" && <span className="text-small text-err">{job.data.error}</span>}
    </span>
  );
}

/** One fiscal year of the company: its annual report, what state it is in, and the way into it. */
function YearCard({ year, filings, picked, toggle }: { year: number; filings: Filing[]; picked: Set<string>; toggle: (a: string) => void }) {
  const f = filings[filings.length - 1];
  const can = f.status === "discovered" || f.status === "failed";
  const processed = f.status === "processed";
  const body = (
    <>
      <span className="flex items-center justify-between gap-2">
        <span className="text-[18px] font-semibold leading-6 text-ink-950">FY{year}</span>
        {f.form !== "10-K" && <FormTag form={f.form} />}
      </span>
      <span className="text-small text-ink-600">Filed {longDate(f.filing_date)}</span>
      <span className="text-small text-ink-500">Ended {longDate(f.report_date)}</span>
      <span className="mt-2 flex items-center justify-between gap-2"><ProcChip status={f.status} />{processed && <ChevronRight size={15} className="text-ink-300" aria-hidden />}</span>
      {f.last_error && <span className="text-micro text-err">{f.last_error.slice(0, 80)}</span>}
      {filings.length > 1 && <span className="text-micro text-ink-500">{filings.length - 1} earlier version{filings.length > 2 ? "s" : ""} on file</span>}
    </>
  );
  const cls = "flex min-h-[132px] flex-col gap-0.5 rounded-[8px] border bg-sheet px-4 py-3 text-left";
  if (processed) {
    return <Link to={`/filings/${f.accession_number}`} className={cx(cls, "border-rule text-ink-950 no-underline hover:border-rule-strong hover:bg-paper-2")} aria-label={`FY${year} annual report, processed: open in the filing library`}>{body}</Link>;
  }
  if (can) {
    const on = picked.has(f.accession_number);
    return (
      <label className={cx(cls, "cursor-pointer", on ? "border-v600 ring-1 ring-v600" : "border-rule border-dashed hover:border-rule-strong")}>
        <input type="checkbox" className="sr-only" checked={on} onChange={() => toggle(f.accession_number)} aria-label={`Select FY${year} to fetch and process`} />
        {body}
        <span className={cx("text-micro", on ? "text-v700" : "text-ink-500")}>{on ? "Selected to fetch" : "Select to fetch"}</span>
      </label>
    );
  }
  return <div className={cx(cls, "border-rule")}>{body}</div>;
}

function InvestigationList({ items }: { items: Investigation[] }) {
  return (
    <ul className="panel m-0 list-none divide-y divide-rule p-0">
      {items.map((i) => {
        const r = i.latest_run;
        return (
          <li key={i.id}>
            <Link to={`/investigations/${i.id}`} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-6 px-5 py-3.5 text-ink-950 no-underline hover:bg-paper-2 max-md:grid-cols-1 max-md:gap-2">
              <span className="min-w-0">
                <span className="block truncate font-semibold">{i.title.replace(/^.*?:\s*/, "").replace(/,\s*FY\d{4}-FY\d{4}$/, "")}</span>
                <span className="block text-small text-ink-600">{fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}. {r ? `Run ${r.run_number}, ${ago(r.finished_at)}` : "Not run yet"}{i.archived ? ", archived" : ""}</span>
              </span>
              <CategoryBar by={r?.counts?.by_category ?? {}} total={r?.counts?.findings ?? 0} />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function CompanyPage() {
  const { cik = "" } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const co = useCompany(cik);
  // A company not yet in the library has no filings or investigations to ask for.
  const known = co.isSuccess;
  const filings = useCompanyFilings(known ? cik : "", "10-K");
  const invs = useInvestigations({ cik, include_archived: "true" }, known);
  const topics = useTopics();
  const ingest = useIngest();
  const [picked, setPicked] = useState<Set<string>>(new Set());

  if (co.isError && co.error instanceof ApiError && co.error.status === 404) {
    return (
      <>
        <PageHead crumbs={[{ label: "Companies", to: "/companies" }, { label: `CIK ${cik}` }]} title={`CIK ${cik}`} sub="This company is in the SEC index but not yet in the library." />
        <div className="px-8 max-md:px-4"><EmptyState text="Fetch the company's SEC submission index to list its annual reports. Nothing beyond the index is downloaded until you choose filings." action={<RefreshButton cik={cik} primary />} /></div>
      </>
    );
  }
  if (co.isError) return <div className="p-8"><ErrorPanel error={co.error} onRetry={() => co.refetch()} /></div>;

  const c = co.data;
  const tenKs = (filings.data?.items ?? []).filter((f) => f.form === "10-K" || f.form === "10-K/A").sort((a, b) => (a.fiscal_year ?? 0) - (b.fiscal_year ?? 0) || (a.filing_date ?? "").localeCompare(b.filing_date ?? ""));
  const byYear = new Map<number, Filing[]>();
  tenKs.forEach((f) => f.fiscal_year && byYear.set(f.fiscal_year, [...(byYear.get(f.fiscal_year) ?? []), f]));
  const years = [...byYear.keys()].sort().slice(-7);
  const fetchable = years.map((y) => byYear.get(y)!.at(-1)!).filter((f) => f.status === "discovered" || f.status === "failed");
  const processedYears = years.filter((y) => byYear.get(y)!.at(-1)!.status === "processed");
  const toggle = (acc: string) => setPicked((s) => { const n = new Set(s); if (n.has(acc)) n.delete(acc); else n.add(acc); return n; });
  const invItems = invs.data?.items ?? [];

  const fetchPicked = (accs: string[]) =>
    ingest.mutate(
      { cik, accessions: accs, process: true },
      {
        onSuccess: (r) => { setPicked(new Set()); toast({ text: `${r.items.length} ${r.items.length === 1 ? "filing" : "filings"} queued: fetch, parse, extract claims, index.` }); },
        onError: (e) => toast({ text: errorText(e), tone: "error" }),
      },
    );

  return (
    <>
      <PageHead
        crumbs={[{ label: "Companies", to: "/companies" }, { label: c?.name ?? cik }]}
        title={c ? <span className="text-display font-semibold tracking-[-0.02em]">{c.name}</span> : <Skeleton className="h-8 w-80" />}
        sub={c && (
          <span className="flex flex-wrap gap-x-6 gap-y-1">
            <span><span className="text-ink-500">Ticker</span> <span className="ident text-ink-950">{c.ticker ?? "n/a"}</span></span>
            <span><span className="text-ink-500">CIK</span> <span className="ident text-ink-950">{c.cik}</span></span>
            <span><span className="text-ink-500">Industry</span> <span className="text-ink-950">{c.sic_description}</span></span>
            <span><span className="text-ink-500">Fiscal year ends</span> <span className="text-ink-950">{fiscalYearEnd(c.fiscal_year_end)}</span></span>
            <span className="text-ink-500">Index fetched {ago(c.submissions_fetched_at)}</span>
          </span>
        )}
        actions={
          <>
            <RefreshButton cik={cik} label="Refresh index" />
            <Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav(`/investigations/new?cik=${cik}`)}>New investigation</Button>
          </>
        }
      />

      <div className="flex flex-col gap-9 px-8 pb-12 max-md:px-4">
        <Section
          id="years"
          title="Annual reports by fiscal year"
          aside={
            picked.size > 0 ? <Button variant="primary" size="sm" icon={<Download size={14} />} loading={ingest.isPending} onClick={() => fetchPicked([...picked])}>Fetch and process {picked.size}</Button>
              : fetchable.length > 0 ? <Button size="sm" icon={<Download size={14} />} loading={ingest.isPending} onClick={() => fetchPicked(fetchable.slice(-4).map((f) => f.accession_number))}>Fetch the latest {Math.min(4, fetchable.length)} not yet fetched</Button> : null
          }
        >
          {filings.isPending ? <Skeleton className="h-[132px] w-full" /> : years.length === 0 ? (
            <EmptyState text="No annual reports (10-K) in the fetched index." action={<RefreshButton cik={cik} />} />
          ) : (
            <>
              <ol className="grid list-none gap-3 p-0" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(158px, 1fr))` }} aria-label="Annual reports, oldest first">
                {years.map((y) => <li key={y} className="flex"><YearCard year={y} filings={byYear.get(y)!} picked={picked} toggle={toggle} /></li>)}
              </ol>
              <p className="mt-2 text-small text-ink-500">
                {processedYears.length} of {years.length} processed. A processed year opens in the filing library with its sections, tables, facts and claims; an unfetched one can be selected and fetched here.
              </p>
            </>
          )}
        </Section>

        <Section id="topics" title="Research topics" aside={<span className="text-ink-500">Each compares one subject across the processed years</span>}>
          {topics.isPending ? <SkeletonRows rows={2} cols={3} /> : (
            <ul className="grid list-none gap-3 p-0 sm:grid-cols-2 xl:grid-cols-3">
              {(topics.data?.items ?? []).map((t) => {
                const existing = invItems.filter((i) => i.topic_key === t.key && !i.archived);
                return (
                  <li key={t.key} className="panel flex flex-col gap-1.5 px-5 py-4">
                    <span className="text-[14.5px] font-semibold text-ink-950">{t.label}</span>
                    {t.description && <span className="text-small text-ink-600">{t.description}</span>}
                    <span className="mt-auto flex flex-wrap items-center gap-x-4 gap-y-1 pt-2 text-small">
                      <Link to={`/investigations/new?cik=${cik}&topic=${t.key}`} className="inline-flex items-center gap-1 font-semibold">Start <ArrowRight size={12} aria-hidden /></Link>
                      {existing.map((i) => <Link key={i.id} to={`/investigations/${i.id}`} className="text-ink-600">Open {fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}</Link>)}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Section>

        <Section id="invs" title="Investigations">
          {invs.isPending ? <SkeletonRows rows={2} cols={4} /> : invItems.length ? <InvestigationList items={invItems} /> : (
            <EmptyState text="No investigations for this company yet." action={<Button variant="primary" onClick={() => nav(`/investigations/new?cik=${cik}`)}>New investigation</Button>} />
          )}
        </Section>
      </div>
    </>
  );
}
