import { Download, Plus, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useCompanies, useCompany, useCompanyFilings, useIngest, useInvestigations, useJob, useRefreshCompany } from "../api/hooks";
import type { Filing } from "../api/types";
import { PageHead } from "../components/Shell";
import { FormTag, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, SkeletonRows, useToast } from "../components/ui/feedback";
import { Button, Tip, cx } from "../components/ui/primitives";
import { ago, date, fiscalYearEnd, fy } from "../lib/format";

export function CompaniesPage() {
  const q = useCompanies();
  const nav = useNavigate();
  return (
    <>
      <PageHead title="Companies" sub="Companies whose SEC filing index has been fetched. Use the search in the top bar (Ctrl K) to add another." />
      <div className="px-6 py-5 max-md:px-4">
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows /> : q.data.items.length === 0 ? (
          <EmptyState text="No companies yet. Search the SEC company index from the top bar to begin." />
        ) : (
          <div className="overflow-x-auto rounded-[2px] border border-rule">
            <table className="ledger">
              <thead><tr><th>Company</th><th>Ticker</th><th>CIK</th><th>Industry</th><th>Fiscal year ends</th><th>Index fetched</th></tr></thead>
              <tbody>
                {q.data.items.map((c) => (
                  <tr key={c.cik} data-link className="cursor-pointer" onClick={() => nav(`/companies/${c.cik}`)}>
                    <td><Link to={`/companies/${c.cik}`} className="font-semibold text-ink-950 no-underline hover:underline" onClick={(e) => e.stopPropagation()}>{c.name}</Link></td>
                    <td className="ident">{c.ticker}</td>
                    <td className="ident text-ink-600">{c.cik}</td>
                    <td className="text-small text-ink-600">{c.sic_description}</td>
                    <td className="text-small">{fiscalYearEnd(c.fiscal_year_end)}</td>
                    <td className="text-small text-ink-600">{ago(c.submissions_fetched_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
        onClick={() =>
          refresh.mutate(
            { cik, fyFrom: thisYear - 6 },
            {
              onSuccess: (r) => setJobId(r.job.id),
              onError: (e) => toast({ text: (e as Error).message, tone: "error" }),
            },
          )
        }
      >
        {label}
      </Button>
      {job.data?.status === "failed" && <span className="text-small text-err">{job.data.error}</span>}
    </span>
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
  const invs = useInvestigations({ cik }, known);
  const ingest = useIngest();
  const [picked, setPicked] = useState<Set<string>>(new Set());

  if (co.isError && co.error instanceof ApiError && co.error.status === 404) {
    return (
      <>
        <PageHead crumbs={[{ label: "Companies", to: "/companies" }, { label: cik }]} title={`CIK ${cik}`} sub="This company's filing index has not been fetched yet." />
        <div className="px-6 py-6"><EmptyState text="Fetch the company's SEC submission index to list its annual reports. Nothing is downloaded beyond the index until you choose filings." action={<RefreshButton cik={cik} primary />} /></div>
      </>
    );
  }
  if (co.isError) return <div className="p-6"><ErrorPanel error={co.error} onRetry={() => co.refetch()} /></div>;

  const c = co.data;
  const tenKs = (filings.data?.items ?? []).filter((f) => f.form === "10-K" || f.form === "10-K/A").sort((a, b) => (a.fiscal_year ?? 0) - (b.fiscal_year ?? 0));
  const byYear = new Map<number, Filing[]>();
  tenKs.forEach((f) => f.fiscal_year && byYear.set(f.fiscal_year, [...(byYear.get(f.fiscal_year) ?? []), f]));
  const years = [...byYear.keys()].sort().slice(-7);
  const fetchable = tenKs.filter((f) => f.status === "discovered" || f.status === "failed");
  const toggle = (acc: string) => setPicked((s) => { const n = new Set(s); if (n.has(acc)) n.delete(acc); else n.add(acc); return n; });

  const fetchPicked = (accs: string[]) =>
    ingest.mutate(
      { cik, accessions: accs, process: true },
      {
        onSuccess: (r) => { setPicked(new Set()); toast({ text: `${r.items.length} ${r.items.length === 1 ? "filing" : "filings"} queued: fetch, parse, extract claims, index.` }); },
        onError: (e) => toast({ text: (e as Error).message, tone: "error" }),
      },
    );

  return (
    <>
      <PageHead
        crumbs={[{ label: "Companies", to: "/companies" }, { label: c?.name ?? cik }]}
        title={<span className="text-display font-semibold tracking-[-0.015em]">{c?.name ?? "Loading"}</span>}
        sub={
          c && (
            <dl className="m-0 mt-1 flex flex-wrap gap-x-7 gap-y-1">
              <div className="flex gap-2"><dt className="text-ink-500">Ticker</dt><dd className="ident m-0 font-semibold">{c.ticker ?? "n/a"}</dd></div>
              <div className="flex gap-2"><dt className="text-ink-500">CIK</dt><dd className="ident m-0">{c.cik}</dd></div>
              <div className="flex gap-2"><dt className="text-ink-500">SIC</dt><dd className="m-0">{c.sic} {c.sic_description}</dd></div>
              <div className="flex gap-2"><dt className="text-ink-500">Fiscal year ends</dt><dd className="m-0">{fiscalYearEnd(c.fiscal_year_end)}</dd></div>
              <div className="flex gap-2"><dt className="text-ink-500">Index fetched</dt><dd className="m-0">{ago(c.submissions_fetched_at)}</dd></div>
            </dl>
          )
        }
        actions={
          <>
            <RefreshButton cik={cik} label="Refresh index" />
            <Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav(`/investigations/new?cik=${cik}`)}>New investigation</Button>
          </>
        }
      />

      <div className="flex flex-col gap-8 px-6 py-6 max-md:px-4">
        <section>
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-h2 font-semibold">Annual reports by fiscal year</h2>
            <div className="flex items-center gap-2">
              {picked.size > 0 && <Button variant="primary" size="sm" icon={<Download size={14} />} loading={ingest.isPending} onClick={() => fetchPicked([...picked])}>Fetch and process {picked.size}</Button>}
              {fetchable.length > 0 && picked.size === 0 && <Button size="sm" icon={<Download size={14} />} loading={ingest.isPending} onClick={() => fetchPicked(fetchable.slice(-4).map((f) => f.accession_number))}>Fetch the latest {Math.min(4, fetchable.length)} not yet fetched</Button>}
            </div>
          </div>
          {filings.isPending ? <SkeletonRows rows={2} cols={6} /> : years.length === 0 ? (
            <EmptyState text="No annual reports (10-K) in the fetched index." action={<RefreshButton cik={cik} />} />
          ) : (
            <div className="overflow-x-auto rounded-[2px] border border-rule bg-sheet">
              <div className="grid min-w-[720px]" style={{ gridTemplateColumns: `160px repeat(${years.length}, minmax(120px, 1fr))` }}>
                <div className="label border-b border-rule-strong bg-paper-2 px-3 py-2">Form</div>
                {years.map((y) => <div key={y} className="label border-b border-l border-rule border-b-rule-strong bg-paper-2 px-3 py-2 num">FY{y}</div>)}
                <div className="flex items-center gap-2 px-3 py-3"><FormTag form="10-K" /><span className="text-small text-ink-600">Annual report</span></div>
                {years.map((y) => (
                  <div key={y} className="flex flex-col gap-1.5 border-l border-rule px-3 py-3">
                    {byYear.get(y)!.map((f) => {
                      const can = f.status === "discovered" || f.status === "failed";
                      return (
                        <div key={f.accession_number} className="flex flex-col gap-1">
                          <div className="flex items-center gap-1.5">
                            {can && <input type="checkbox" aria-label={`Select ${f.accession_number}`} checked={picked.has(f.accession_number)} onChange={() => toggle(f.accession_number)} className="accent-v600" />}
                            {f.status === "processed" ? <Link to={`/filings/${f.accession_number}`} className="no-underline"><ProcChip status={f.status} /></Link> : <ProcChip status={f.status} />}
                            {f.form !== "10-K" && <FormTag form={f.form} />}
                          </div>
                          <Tip content={`Accession ${f.accession_number}, period ended ${date(f.report_date)}`}>
                            <span tabIndex={0} className="num text-micro text-ink-500">Filed {date(f.filing_date)}</span>
                          </Tip>
                          {f.last_error && <span className="text-micro text-err">{f.last_error.slice(0, 80)}</span>}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>
          )}
          <p className="m-0 mt-2 text-small text-ink-500">Processing parses sections and tables, reads inline XBRL facts, extracts claims and builds the search index. Columns are fiscal years as reported in each filing's cover data.</p>
        </section>

        <section>
          <h2 className="mb-2 text-h2 font-semibold">Investigations for this company</h2>
          {invs.isPending ? <SkeletonRows rows={2} cols={4} /> : invs.data && invs.data.items.length ? (
            <ul className="sheet m-0 list-none divide-y divide-rule p-0">
              {invs.data.items.map((i) => (
                <li key={i.id}>
                  <Link to={`/investigations/${i.id}`} className={cx("grid grid-cols-[1fr_auto_auto] items-center gap-6 px-4 py-2.5 text-ink-950 no-underline hover:bg-paper-2 max-sm:grid-cols-[1fr_auto] max-sm:gap-3")}>
                    <span className="font-semibold">{i.title.replace(/^.*?:\s*/, "")}</span>
                    <span className="num text-small text-ink-600 max-sm:hidden">{fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}</span>
                    <span className="num text-small">{i.latest_run?.counts?.findings ?? 0} findings</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState text="No investigations for this company yet." action={<Button variant="primary" onClick={() => nav(`/investigations/new?cik=${cik}`)}>New investigation</Button>} />
          )}
        </section>
      </div>
    </>
  );
}
