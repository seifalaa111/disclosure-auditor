import { Plus } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { useCompanies, useDashboard, useInvestigations, useJobs, useReviewQueue } from "../api/hooks";
import type { Job } from "../api/types";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Button } from "../components/ui/primitives";
import { ago, dateTime, fy } from "../lib/format";
import { CATEGORY, JOB_KIND } from "../lib/labels";

function Panel({ title, to, children, className }: { title: string; to?: string; children: React.ReactNode; className?: string }) {
  return (
    <section className={className} aria-labelledby={`p-${title}`}>
      <div className="mb-2 flex items-baseline justify-between">
        <h2 id={`p-${title}`} className="text-h3 font-semibold">{title}</h2>
        {to && <Link to={to} className="text-small">See all</Link>}
      </div>
      {children}
    </section>
  );
}

function jobLine(j: Job): string {
  const k = JOB_KIND[j.kind] ?? j.kind;
  const r = j.result ?? {};
  if (j.kind === "run_investigation" && typeof r.findings === "number") return `${k}: ${r.findings} findings`;
  if (j.kind === "process_filing") {
    const c = (r as { claims?: { claims?: number }; sections?: { items_found?: string[] }; tables?: number }) ?? {};
    const parts = [c.sections?.items_found ? `${c.sections.items_found.length} items` : "", typeof c.tables === "number" ? `${c.tables} tables` : "", c.claims?.claims !== undefined ? `${c.claims.claims} claims` : ""].filter(Boolean);
    return parts.length ? `${k}: ${parts.join(", ")}` : k;
  }
  return k;
}

export function DeskPage() {
  const nav = useNavigate();
  const dash = useDashboard();
  const queue = useReviewQueue({ sort: "oldest", page_size: 6 });
  const invs = useInvestigations();
  const comps = useCompanies();
  const jobs = useJobs({ page_size: 8 });

  const d = dash.data;
  const processing = d ? (d.filings_by_status.queued ?? 0) + (d.filings_by_status.fetching ?? 0) + (d.filings_by_status.fetched ?? 0) + (d.filings_by_status.processing ?? 0) : 0;
  const invWithWork = new Set((queue.data?.items ?? []).map((f) => f.investigation_id)).size;

  return (
    <>
      <PageHead
        title="Desk"
        sub={
          d ? (
            d.companies === 0 ? (
              "Search for a company to begin."
            ) : (
              <span>
                <Link to="/review">{d.awaiting_review} {d.awaiting_review === 1 ? "candidate awaits" : "candidates await"} review</Link>
                {queue.data && queue.data.total > 0 && invWithWork > 0 ? ` across ${d.investigations} ${d.investigations === 1 ? "investigation" : "investigations"}` : ""}.{" "}
                {processing > 0 ? <Link to="/filings?status=processing">{processing} {processing === 1 ? "filing is" : "filings are"} processing.</Link> : `${d.filings_by_status.processed ?? 0} annual reports processed.`}
                {d.failed_jobs.length > 0 && <> <Link to="/filings" className="text-err">{d.failed_jobs.length} failed {d.failed_jobs.length === 1 ? "job needs" : "jobs need"} attention.</Link></>}
              </span>
            )
          ) : (
            <Skeleton className="h-4 w-96" />
          )
        }
        actions={<Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav("/investigations/new")}>New investigation</Button>}
      />
      {dash.isError && <div className="px-6 pt-4"><ErrorPanel error={dash.error} onRetry={() => dash.refetch()} what="The desk could not be loaded" /></div>}

      <div className="grid gap-x-8 gap-y-8 px-6 py-6 max-md:px-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Panel title="Review queue, oldest first" to="/review">
          {queue.isPending ? <SkeletonRows rows={4} cols={2} /> : queue.data && queue.data.items.length ? (
            <ol className="sheet m-0 list-none divide-y divide-rule p-0">
              {queue.data.items.map((f) => (
                <li key={f.id}>
                  <Link to={`/investigations/${f.investigation_id}/findings/${f.id}`} className="grid grid-cols-[14px_1fr_auto] gap-x-2.5 px-3.5 py-3 text-ink-950 no-underline hover:bg-paper-2">
                    <span className="pt-1.5"><CategoryGlyph category={f.category} /></span>
                    <span className="min-w-0">
                      <span className="block text-small font-semibold" style={{ color: CATEGORY[f.category].text }}>{CATEGORY[f.category].label}</span>
                      <span className="block truncate">{f.title}</span>
                      <span className="block text-small text-ink-500">{f.status === "needs_investigation" ? "Flagged for investigation" : `Unreviewed, created ${ago(f.created_at)}`}</span>
                    </span>
                    <span className="ident pt-0.5 text-ink-500">{f.display_id}</span>
                  </Link>
                </li>
              ))}
            </ol>
          ) : (
            <EmptyState text="Nothing waits for review. New candidates appear here after an investigation runs." />
          )}
        </Panel>

        <Panel title="Investigations" to="/investigations">
          {invs.isPending ? <SkeletonRows rows={3} cols={5} /> : invs.data && invs.data.items.length ? (
            <div className="overflow-x-auto rounded-[2px] border border-rule">
              <table className="ledger">
                <thead>
                  <tr><th>Investigation</th><th>Company</th><th>Years</th><th className="r">Findings</th><th>Last run</th></tr>
                </thead>
                <tbody>
                  {invs.data.items.slice(0, 8).map((i) => {
                    const r = i.latest_run;
                    return (
                      <tr key={i.id} data-link className="cursor-pointer" onClick={() => nav(`/investigations/${i.id}`)}>
                        <td className="max-w-[320px]"><Link to={`/investigations/${i.id}`} className="font-semibold text-ink-950 no-underline hover:underline" onClick={(e) => e.stopPropagation()}>{i.title.replace(/^.*?:\s*/, "")}</Link></td>
                        <td><span className="ident">{i.company?.ticker ?? i.company?.cik}</span></td>
                        <td className="num whitespace-nowrap">{fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}</td>
                        <td className="r">{r?.counts?.findings ?? "n/a"}</td>
                        <td className="whitespace-nowrap">{r ? (r.status === "succeeded" ? <span className="text-small text-ink-600">Run {r.run_number}, {ago(r.finished_at)}</span> : <ProcChip status={r.status} />) : <span className="text-small text-ink-500">Not run</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState text="No investigations yet." action={<Button variant="primary" onClick={() => nav("/investigations/new")}>Start an investigation</Button>} />
          )}
        </Panel>

        <Panel title="Companies" to="/companies">
          {comps.isPending ? <SkeletonRows rows={2} cols={3} /> : comps.data && comps.data.items.length ? (
            <ul className="sheet m-0 list-none divide-y divide-rule p-0">
              {comps.data.items.slice(0, 6).map((c) => (
                <li key={c.cik}>
                  <Link to={`/companies/${c.cik}`} className="grid grid-cols-[1fr_auto] gap-3 px-3.5 py-2.5 text-ink-950 no-underline hover:bg-paper-2">
                    <span><span className="font-semibold">{c.name}</span> <span className="ident ml-1 text-ink-600">{c.ticker}</span></span>
                    <span className="ident text-ink-500">CIK {c.cik}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState text="No companies yet. Use the search in the top bar (Ctrl K) to find one in the SEC index." />
          )}
        </Panel>

        <Panel title="Processing activity" to="/filings">
          {jobs.isPending ? <SkeletonRows rows={4} cols={3} /> : jobs.data && jobs.data.items.length ? (
            <ol className="m-0 list-none rounded-[2px] border border-rule bg-sheet p-0" aria-live="polite">
              {jobs.data.items.map((j) => (
                <li key={j.id} className="grid grid-cols-[132px_1fr_auto] items-center gap-3 border-b border-rule px-3.5 py-2 last:border-b-0">
                  <span className="num text-small text-ink-500">{dateTime(j.finished_at ?? j.started_at ?? j.created_at)}</span>
                  <span className="min-w-0 truncate text-[13px]">{jobLine(j)}{j.error && <span className="text-err">: {j.error.slice(0, 120)}</span>}</span>
                  <ProcChip status={j.status} />
                </li>
              ))}
            </ol>
          ) : (
            <EmptyState text="No processing jobs yet." />
          )}
        </Panel>
      </div>
    </>
  );
}
