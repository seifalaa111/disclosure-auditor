import { ArrowRight, Plus } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { useCompanies, useDashboard, useInvestigations, useJobs, useReviewQueue } from "../api/hooks";
import type { Category, Job, ReviewStatus } from "../api/types";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Button, Tip, cx } from "../components/ui/primitives";
import { ago, fy } from "../lib/format";
import { headline, subjectOf, transitionWord } from "../lib/findings";
import { CATEGORY, CATEGORY_ORDER, JOB_KIND, STATUS } from "../lib/labels";
import { CategoryBar } from "../components/finding-parts";

function Block({ title, to, link = "See all", children, className, id }: { title: string; to?: string; link?: string; children: ReactNode; className?: string; id: string }) {
  return (
    <section className={className} aria-labelledby={id}>
      <div className="mb-2.5 flex items-baseline justify-between gap-3">
        <h2 id={id} className="text-[15px] font-semibold text-ink-950">{title}</h2>
        {to && <Link to={to} className="inline-flex items-center gap-1 text-small">{link} <ArrowRight size={12} aria-hidden /></Link>}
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

/** The analyst's numbers: what waits, what was decided and how, and what the library holds. */
function Metrics() {
  const dash = useDashboard();
  const d = dash.data;
  if (!d) return <Skeleton className="h-[118px] w-full" />;
  const byCat = d.findings_by_category;
  const total = CATEGORY_ORDER.reduce((n, c) => n + (byCat[c] ?? 0), 0);
  const st = d.findings_by_status;
  const decided = (Object.keys(st) as ReviewStatus[]).filter((s) => s !== "unreviewed" && s !== "needs_investigation").reduce((n, s) => n + (st[s] ?? 0), 0);
  const kept = (st.confirmed ?? 0) + (st.legitimate_change ?? 0);
  const processed = d.filings_by_status.processed ?? 0;
  const inFlight = ["queued", "fetching", "fetched", "processing"].reduce((n, s) => n + (d.filings_by_status[s] ?? 0), 0);
  const cell = (label: string, value: ReactNode, note: ReactNode, extra?: ReactNode) => (
    <div className="flex min-w-0 flex-col gap-1 px-5 py-4">
      <span className="text-small text-ink-600">{label}</span>
      <span className="num text-[26px] font-semibold leading-8 text-ink-950">{value}</span>
      {extra}
      <span className="text-small text-ink-500">{note}</span>
    </div>
  );
  return (
    <div className="panel grid grid-cols-[minmax(0,1.6fr)_repeat(3,minmax(0,1fr))] divide-x divide-rule max-lg:grid-cols-2 max-lg:divide-x-0 max-sm:grid-cols-1">
      {cell("Waiting for review", d.awaiting_review, `of ${total} findings in the latest runs`,
        <CategoryBar by={byCat as Partial<Record<Category, number>>} total={total} className="mt-1" />)}
      {cell("Decided by an analyst", decided, decided ? `${kept} confirmed or legitimate, ${st.rejected ?? 0} rejected` : "No decisions yet")}
      {cell("Annual reports processed", processed, inFlight ? `${inFlight} in progress` : `${d.companies} ${d.companies === 1 ? "company" : "companies"} in the library`)}
      {cell("AI calls", d.usage.calls, d.usage.calls ? `${(d.usage.input_tokens + d.usage.output_tokens).toLocaleString("en-US")} tokens, advisory only` : "Explanations are rules-based")}
    </div>
  );
}

export function DeskPage() {
  const nav = useNavigate();
  const dash = useDashboard();
  const queue = useReviewQueue({ sort: "oldest", page_size: 6 });
  const invs = useInvestigations();
  const comps = useCompanies();
  const jobs = useJobs({ page_size: 7 });
  const d = dash.data;

  return (
    <>
      <PageHead
        title="Desk"
        sub={d ? (d.companies === 0 ? "Search for a company to begin: its annual reports are compared year over year, topic by topic." : (
          <>
            {d.awaiting_review ? <><Link to="/review">{d.awaiting_review} {d.awaiting_review === 1 ? "candidate waits" : "candidates wait"} for review</Link> across {d.investigations} {d.investigations === 1 ? "investigation" : "investigations"}.</> : "Nothing waits for review."}
            {d.failed_jobs.length > 0 && <> <Link to="/filings" className="text-err">{d.failed_jobs.length} failed {d.failed_jobs.length === 1 ? "job needs" : "jobs need"} attention.</Link></>}
          </>
        )) : <Skeleton className="h-4 w-96" />}
        actions={<Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav("/investigations/new")}>New investigation</Button>}
      />
      <div className="flex flex-col gap-8 px-8 pb-12 max-md:px-4">
        {dash.isError ? <ErrorPanel error={dash.error} onRetry={() => dash.refetch()} what="The desk could not be loaded" /> : <Metrics />}

        <div className="grid grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] gap-8 max-xl:grid-cols-1">
          <Block id="d-inv" title="Investigations" to="/investigations">
            {invs.isPending ? <SkeletonRows rows={3} cols={3} /> : invs.data && invs.data.items.length ? (
              <ul className="panel m-0 list-none divide-y divide-rule p-0">
                {invs.data.items.slice(0, 6).map((i) => {
                  const r = i.latest_run, cur = i.current_run;
                  const total = r?.counts?.findings ?? 0;
                  return (
                    <li key={i.id}>
                      <Link to={`/investigations/${i.id}`} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-6 px-5 py-4 text-ink-950 no-underline hover:bg-paper-2 max-md:grid-cols-1 max-md:gap-2">
                        <span className="min-w-0">
                          <span className="block truncate text-[14.5px] font-semibold">{i.title.replace(/^.*?:\s*/, "").replace(/,\s*FY\d{4}-FY\d{4}$/, "")}</span>
                          <span className="block text-small text-ink-600">
                            {i.company?.name}, {fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}.{" "}
                            {cur && cur.id !== r?.id && (cur.status === "queued" || cur.status === "running") ? "Running now" : r ? `Run ${r.run_number}, ${ago(r.finished_at)}` : "Not run yet"}
                          </span>
                        </span>
                        <CategoryBar by={r?.counts?.by_category ?? {}} total={total} />
                      </Link>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <EmptyState text="No investigations yet. Pick a company and a topic to compare its annual reports." action={<Button variant="primary" onClick={() => nav("/investigations/new")}>Start an investigation</Button>} />
            )}
          </Block>

          <Block id="d-next" title="Next up for review" to="/review" link="Open the queue">
            {queue.isPending ? <SkeletonRows rows={4} cols={2} /> : queue.data && queue.data.items.length ? (
              <ol className="panel m-0 list-none divide-y divide-rule p-0">
                {queue.data.items.map((f) => {
                  const h = headline(f);
                  return (
                    <li key={f.id}>
                      <Link to={`/review?f=${f.id}`} className="grid grid-cols-[12px_minmax(0,1fr)_auto] gap-x-3 px-4 py-3 text-ink-950 no-underline hover:bg-paper-2">
                        <Tip content={CATEGORY[f.category].label}><span className="pt-1.5"><CategoryGlyph category={f.category} size={9} /></span></Tip>
                        <span className="min-w-0">
                          <span className={cx("block truncate", h ? "text-[13.5px] font-semibold" : "quote text-[14px]")}>{h ? subjectOf(f) : `\u201c${subjectOf(f).replace(/\u2026$/, "")}\u2026\u201d`}</span>
                          <span className="block text-small text-ink-500">{f.status === "needs_investigation" ? STATUS.needs_investigation.label : `Waiting ${ago(f.created_at).replace(/ ago$/, "")}`}</span>
                        </span>
                        <span className="num pt-0.5 text-right text-small font-semibold text-ink-800">{h?.change ?? transitionWord(f)}</span>
                      </Link>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <EmptyState text="Nothing waits for review. New candidates appear here after an investigation runs." />
            )}
          </Block>

          <Block id="d-co" title="Companies" to="/companies">
            {comps.isPending ? <SkeletonRows rows={2} cols={3} /> : comps.data && comps.data.items.length ? (
              <ul className="panel m-0 list-none divide-y divide-rule p-0">
                {comps.data.items.slice(0, 6).map((c) => (
                  <li key={c.cik}>
                    <Link to={`/companies/${c.cik}`} className="flex items-baseline gap-3 px-5 py-3 text-ink-950 no-underline hover:bg-paper-2">
                      <span className="ident w-14 text-ink-800">{c.ticker}</span>
                      <span className="min-w-0 flex-1 truncate font-semibold">{c.name}</span>
                      <span className="text-small text-ink-500">CIK {c.cik}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState text="No companies yet. Search the SEC index with Ctrl K." />
            )}
          </Block>

          <Block id="d-jobs" title="Processing activity" to="/filings" link="Filing library">
            {jobs.isPending ? <SkeletonRows rows={4} cols={3} /> : jobs.data && jobs.data.items.length ? (
              <ol className="panel m-0 list-none divide-y divide-rule p-0" aria-live="polite">
                {jobs.data.items.map((j) => (
                  <li key={j.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-4 py-2.5">
                    <span className="min-w-0">
                      <span className="block truncate text-[13px] text-ink-950">{jobLine(j)}</span>
                      {j.error ? <span className="block truncate text-small text-err">{j.error.slice(0, 140)}</span> : <span className="block text-small text-ink-500">{ago(j.finished_at ?? j.started_at ?? j.created_at)}</span>}
                    </span>
                    <ProcChip status={j.status} />
                  </li>
                ))}
              </ol>
            ) : (
              <EmptyState text="No processing jobs yet." />
            )}
          </Block>
        </div>
      </div>
    </>
  );
}
