import { Archive, Download, Play, Plus, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useArchiveInvestigation, useFindings, useInvestigation, useInvestigations, useLedger, useStartRun } from "../api/hooks";
import type { Category, FindingSummary, Investigation, Run } from "../api/types";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, CategoryTag, ProcChip, SignalMeter, StatusChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, SkeletonRows, useToast } from "../components/ui/feedback";
import { Button, Dialog, Select, TabPanel, Tabs, Tip, cx } from "../components/ui/primitives";
import { ago, dateTime, figure, fy, pct, seconds } from "../lib/format";
import { CATEGORY, CATEGORY_ORDER, STAGE_LABEL, STATUS } from "../lib/labels";

export function InvestigationsPage() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const archived = sp.get("archived") === "1";
  const q = useInvestigations({ include_archived: archived ? "true" : undefined });
  return (
    <>
      <PageHead
        title="Investigations"
        sub="Each investigation compares one topic across a company's annual reports."
        actions={<Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav("/investigations/new")}>New investigation</Button>}
      />
      <div className="px-6 py-5 max-md:px-4">
        <label className="mb-3 inline-flex items-center gap-2 text-small text-ink-600">
          <input type="checkbox" checked={archived} onChange={(e) => setSp(e.target.checked ? { archived: "1" } : {})} className="accent-v600" /> Include archived
        </label>
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows /> : q.data.items.length === 0 ? (
          <EmptyState text="No investigations yet." action={<Button variant="primary" onClick={() => nav("/investigations/new")}>Start an investigation</Button>} />
        ) : (
          <div className="overflow-x-auto rounded-[2px] border border-rule">
            <table className="ledger">
              <thead><tr><th>Investigation</th><th>Company</th><th>Fiscal years</th><th className="r">Findings</th><th>By category</th><th>Last run</th></tr></thead>
              <tbody>
                {q.data.items.map((i) => <InvRow key={i.id} i={i} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}

function InvRow({ i }: { i: Investigation }) {
  const nav = useNavigate();
  const r = i.latest_run;
  const cur = i.current_run;
  const by = r?.counts?.by_category ?? {};
  return (
    <tr data-link className={cx("cursor-pointer", i.archived && "opacity-60")} onClick={() => nav(`/investigations/${i.id}`)}>
      <td className="max-w-[360px]">
        <Link to={`/investigations/${i.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold text-ink-950 no-underline hover:underline">{i.title}</Link>
        {i.archived && <span className="ml-2 text-small text-ink-500">Archived</span>}
      </td>
      <td className="whitespace-nowrap"><span className="ident">{i.company?.ticker}</span> <span className="text-small text-ink-600">{i.company?.name}</span></td>
      <td className="num whitespace-nowrap">{fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}</td>
      <td className="r">{r?.counts?.findings ?? "n/a"}</td>
      <td>
        <span className="flex flex-wrap gap-x-3 gap-y-1">
          {CATEGORY_ORDER.filter((c) => by[c]).map((c) => (
            <Tip key={c} content={CATEGORY[c].label}><span tabIndex={0} className="inline-flex items-center gap-1 text-small num"><CategoryGlyph category={c} />{by[c]}</span></Tip>
          ))}
        </span>
      </td>
      <td className="whitespace-nowrap">{cur && cur.id !== r?.id ? <ProcChip status={cur.status} /> : r ? (r.status === "succeeded" ? <span className="text-small text-ink-600">Run {r.run_number}, {ago(r.finished_at)}</span> : <ProcChip status={r.status} />) : <span className="text-small text-ink-500">Not run</span>}</td>
    </tr>
  );
}

const sentence = (t: string) => (t ? t[0].toUpperCase() + t.slice(1) : t);

// ---------------- Investigation results (screen D) ----------------

function summarySentence(items: FindingSummary[]): string {
  const c = (k: Category) => items.filter((f) => f.category === k).length;
  const parts = [
    `${c("potential_contradiction")} potential contradictions`,
    `${c("numerical_inconsistency")} numerical inconsistency candidates`,
    `${c("material_change")} material changes`,
    `${c("omission")} omissions`,
  ];
  const nc = c("not_comparable") + c("insufficient_evidence");
  return `${items.length} findings: ${parts.join(", ")}${nc ? `, ${nc} not comparable or with insufficient evidence` : ""}.`;
}

export function InvestigationPage() {
  const { id } = useParams();
  const invId = Number(id);
  const nav = useNavigate();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "findings";
  const inv = useInvestigation(invId);
  const all = useFindings({ investigation: invId, include_not_comparable: "true" });
  const start = useStartRun();
  const archive = useArchiveInvestigation();
  const [confirmArchive, setConfirmArchive] = useState(false);
  const r = inv.data?.latest_run;
  const cur = inv.data?.current_run ?? null;
  const running = !!cur && (cur.status === "queued" || cur.status === "running");
  const failed = cur?.status === "failed" ? cur : null;
  // When a new run succeeds, the findings, ledger and queue shown here belong to the previous run: refresh them.
  const qc = useQueryClient();
  useEffect(() => {
    if (r?.id) ["findings", "ledger", "review-queue", "dashboard"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  }, [r?.id, qc]);

  if (inv.isError) return <div className="p-6"><ErrorPanel error={inv.error} onRetry={() => inv.refetch()} what="This investigation could not be loaded" /></div>;
  const items = all.data?.items ?? [];
  const reviewed = items.filter((f) => f.status !== "unreviewed").length;
  const complete = items.filter((f) => f.coverage_ratio >= 0.999).length;

  return (
    <>
      <PageHead
        crumbs={[{ label: "Investigations", to: "/investigations" }, { label: inv.data?.title ?? "..." }]}
        title={inv.data ? inv.data.title.replace(/^.*?:\s*/, "") : "Loading"}
        sub={
          inv.data && (
            <span className="flex flex-col gap-0.5">
              <span>
                <Link to={`/companies/${inv.data.company?.cik}`} className="font-semibold">{inv.data.company?.name}</Link>, {fy(inv.data.fiscal_year_from)} to {fy(inv.data.fiscal_year_to)}
                {r && r.status === "succeeded" && <>. Run {r.run_number}, finished {ago(r.finished_at)}.</>}
              </span>
              {r?.status === "succeeded" && all.data && <span>{summarySentence(items)} Evidence complete for {complete} of {items.length}. Reviewed {reviewed} of {items.length}.</span>}
            </span>
          )
        }
        actions={
          inv.data && (
            <>
              {!inv.data.archived && (
                <Button
                  icon={<Play size={14} strokeWidth={2} />}
                  loading={start.isPending || !!running}
                  loadingText={running ? "Running" : "Starting"}
                  onClick={() => start.mutate(invId, { onSuccess: () => toast({ text: "Run started. Reviews carry over by fingerprint." }), onError: (e) => toast({ text: (e as Error).message, tone: "error" }) })}
                >
                  {r ? "Re-run" : "Run"}
                </Button>
              )}
              {r?.status === "succeeded" && (
                <>
                  <a className="inline-flex h-8 items-center gap-1.5 rounded-[4px] border border-rule-strong bg-sheet px-3 text-[13px] text-ink-800 no-underline hover:border-ink-500" href={`/api/investigations/${invId}/report?format=html`} target="_blank" rel="noreferrer">
                    <Download size={14} strokeWidth={1.75} aria-hidden /> Report (HTML)
                  </a>
                  <a className="inline-flex h-8 items-center rounded-[4px] px-2 text-[13px] text-ink-600 no-underline hover:text-ink-950" href={`/api/investigations/${invId}/report?format=md`} download={`investigation-${invId}.md`}>Markdown</a>
                </>
              )}
              {!inv.data.archived && <Button variant="ghost" icon={<Archive size={14} strokeWidth={1.75} />} onClick={() => setConfirmArchive(true)}>Archive</Button>}
            </>
          )
        }
      />
      {running && cur && <RunProgress run={cur} />}
      {failed && <div className="px-6 pt-4"><ErrorPanel error={new Error(failed.error ?? "The run failed")} what={`Run ${failed.run_number} failed${r ? `; the findings below are from run ${r.run_number}` : ""}`} onRetry={() => start.mutate(invId)} /></div>}

      <div className="px-6 pt-3 max-md:px-4">
        <Tabs
          value={tab}
          onValueChange={(v) => setSp((p) => { p.set("tab", v); return p; }, { replace: true })}
          tabs={[{ value: "findings", label: "Findings", count: all.data?.total }, { value: "ledger", label: "Ledger" }, { value: "log", label: "Run log" }]}
        >
          <TabPanel value="findings" className="py-4"><FindingsTab invId={invId} /></TabPanel>
          <TabPanel value="ledger" className="py-4"><LedgerTab invId={invId} items={items} inv={inv.data} /></TabPanel>
          <TabPanel value="log" className="py-4"><RunLogTab invId={invId} /></TabPanel>
        </Tabs>
      </div>

      <Dialog open={confirmArchive} onOpenChange={setConfirmArchive} title="Archive this investigation?" description="It leaves the lists and cannot be re-run. Findings, evidence and every review decision are kept and stay readable.">
        <div className="flex justify-end gap-2">
          <Button onClick={() => setConfirmArchive(false)}>Keep it</Button>
          <Button variant="danger" loading={archive.isPending} onClick={() => archive.mutate(invId, { onSuccess: () => { setConfirmArchive(false); toast({ text: "Investigation archived." }); nav("/investigations"); } })}>Archive investigation</Button>
        </div>
      </Dialog>
    </>
  );
}

function RunProgress({ run }: { run: Run }) {
  const stages = ["facts_track", "text_track", "verify_and_persist"];
  const seen = new Map(run.progress.map((p) => [p.stage, p.at]));
  return (
    <div className="mx-6 mt-4 rounded-[6px] border border-v600/40 bg-sheet px-4 py-3" aria-live="polite">
      <p className="m-0 mb-2 font-semibold">Run {run.run_number} in progress</p>
      <ol className="m-0 grid list-none gap-1 p-0 sm:grid-cols-3">
        {stages.map((s) => {
          const at = seen.get(s);
          const current = run.stage === s;
          return (
            <li key={s} className={cx("flex items-center gap-2 text-small", at ? "text-ink-950" : "text-ink-500")}>
              <span className={cx("h-2 w-2 rounded-full", current ? "animate-pulse bg-v600" : at ? "bg-ink-600" : "border border-ink-300")} />
              {STAGE_LABEL[s] ?? s}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function FindingsTab({ invId }: { invId: number }) {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const filters = { category: sp.get("category") ?? "", status: sp.get("status") ?? "", signal: sp.get("signal") ?? "", sort: sp.get("sort") ?? "signal" };
  const showNc = sp.get("nc") === "1";
  const q = useFindings({ investigation: invId, ...filters, include_not_comparable: showNc || filters.category === "not_comparable" ? "true" : undefined });
  const set = (k: string, v: string) => setSp((p) => { if (v) p.set(k, v); else p.delete(k); return p; }, { replace: true });
  const active = (["category", "status", "signal"] as const).filter((k) => filters[k]);

  return (
    <>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Select label="Category" value={filters.category} onChange={(v) => set("category", v)} options={CATEGORY_ORDER.map((c) => ({ value: c, label: CATEGORY[c].label }))} />
        <Select label="Review status" value={filters.status} onChange={(v) => set("status", v)} options={Object.entries(STATUS).map(([k, v]) => ({ value: k, label: v.label }))} />
        <Select label="Signal" value={filters.signal} onChange={(v) => set("signal", v)} options={[{ value: "high", label: "High" }, { value: "medium", label: "Medium" }, { value: "low", label: "Low" }]} />
        <Select label="Sort" value={filters.sort} onChange={(v) => set("sort", v === "signal" ? "" : v)} options={[{ value: "signal", label: "Signal" }, { value: "seq", label: "Finding number" }, { value: "category", label: "Category" }, { value: "status", label: "Review status" }]} />
        <label className="mb-1.5 inline-flex items-center gap-2 text-small text-ink-600">
          <input type="checkbox" className="accent-v600" checked={showNc} onChange={(e) => set("nc", e.target.checked ? "1" : "")} /> Show not comparable
        </label>
      </div>
      {active.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          {active.map((k) => (
            <button key={k} onClick={() => set(k, "")} className="inline-flex items-center gap-1 rounded-full border border-rule-strong bg-sheet px-2.5 py-0.5 text-small text-ink-800 hover:border-ink-500">
              {k === "category" ? CATEGORY[filters.category as Category]?.label : k === "status" ? STATUS[filters.status as keyof typeof STATUS]?.label : `Signal ${filters.signal}`}
              <X size={12} aria-label="Remove filter" />
            </button>
          ))}
          <button className="text-small text-v700 hover:underline" onClick={() => setSp((p) => { ["category", "status", "signal"].forEach((k) => p.delete(k)); return p; })}>Clear filters</button>
        </div>
      )}
      {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows rows={8} /> : q.data.items.length === 0 ? (
        <EmptyState text={active.length ? "No findings match these filters." : "This run produced no findings for review. Stable statements and suppressed comparisons are counted in the run log."} />
      ) : (
        <ol className="m-0 list-none divide-y divide-rule rounded-[2px] border border-rule bg-sheet p-0">
          {q.data.items.map((f) => (
            <li key={f.id}>
              <Link to={`/investigations/${invId}/findings/${f.id}`} className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-1 px-4 py-3 text-ink-950 no-underline hover:bg-paper-2 max-md:grid-cols-1" onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); nav(`/investigations/${invId}/findings/${f.id}`); }}>
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                    <span className="ident text-ink-500">{f.display_id}</span>
                    <CategoryTag category={f.category} />
                    <span className="font-semibold">{f.subject ?? f.title}</span>
                    <span className="num text-small text-ink-600">{f.earlier_period?.label ?? ""}{f.earlier_period && f.later_period ? " vs " : ""}{f.later_period?.label ?? ""}</span>
                  </span>
                  <span className="mt-1 block truncate text-ink-800">{f.title}</span>
                  {f.main_reason && <span className="mt-0.5 block truncate text-small text-ink-600">{f.main_reason}</span>}
                </span>
                <span className="flex items-center gap-5 max-md:justify-start">
                  {f.numeric_headline?.earlier_value != null && (
                    <span className="num text-right text-small">
                      <span className="block whitespace-nowrap font-semibold">{figure(f.numeric_headline.earlier_value, f.numeric_headline)} to {figure(f.numeric_headline.later_value, f.numeric_headline)}</span>
                      <span className="block text-change-t">{pct(f.numeric_headline.relative_change)}</span>
                    </span>
                  )}
                  <SignalMeter signal={f.signal} score={f.signal_score} />
                  <Tip content={`Evidence completeness ${(f.coverage_ratio * 100).toFixed(0)} percent of required items`}><span tabIndex={0} className="num w-10 text-right text-small text-ink-600">{(f.coverage_ratio * 100).toFixed(0)}%</span></Tip>
                  <StatusChip status={f.status} compact />
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

function LedgerTab({ invId, items, inv }: { invId: number; items: FindingSummary[]; inv?: Investigation }) {
  const ledger = useLedger(invId);
  const years = useMemo(() => {
    const ys = (inv?.filings ?? []).map((f) => f.fiscal_year).filter((y): y is number => !!y);
    return [...new Set(ys)].sort();
  }, [inv]);
  const pairs = years.slice(1).map((y, i) => [years[i], y] as const);
  const yearOf = (fid: number | null) => inv?.filings?.find((f) => f.id === fid)?.fiscal_year ?? null;
  const rows = useMemo(() => {
    const m = new Map<string, FindingSummary[]>();
    for (const f of items) {
      const k = (f.subject ?? f.title).toLowerCase();
      m.set(k, [...(m.get(k) ?? []), f]);
    }
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [items]);

  return (
    <div className="flex flex-col gap-6">
      <section>
        <h2 className="mb-1 text-h3 font-semibold">Subjects across fiscal years</h2>
        <p className="m-0 mb-2 text-small text-ink-600">Each mark sits on the boundary between the two annual reports that were compared. Open one to see the evidence.</p>
        {rows.length === 0 ? <EmptyState text="No findings in the latest run." /> : (
          <div className="overflow-x-auto rounded-[2px] border border-rule">
            <table className="ledger">
              <thead>
                <tr>
                  <th className="sticky left-0 z-[2] min-w-[220px]">Subject</th>
                  {pairs.map(([a, b]) => <th key={b} className="text-center">FY{a} to FY{b}</th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map(([k, fs]) => (
                  <tr key={k}>
                    <td className="sticky left-0 bg-sheet font-semibold">{sentence(fs[0].subject ?? fs[0].title)}</td>
                    {pairs.map(([a, b]) => {
                      const here = fs.filter((f) => (yearOf(f.earlier_filing_id) ?? a) === a && (yearOf(f.later_filing_id) ?? b) === b);
                      return (
                        <td key={b} className="text-center">
                          <span className="inline-flex flex-wrap justify-center gap-1.5">
                            {here.map((f) => (
                              <Tip key={f.id} content={<span><span className="block font-semibold">{f.display_id} {CATEGORY[f.category].label}</span>{f.title}</span>}>
                                <Link to={`/investigations/${invId}/findings/${f.id}`} aria-label={`${f.display_id}: ${CATEGORY[f.category].label}`} className="inline-flex h-6 min-w-6 items-center justify-center rounded-[3px] border border-transparent hover:border-rule-strong hover:bg-paper-2">
                                  <CategoryGlyph category={f.category} size={11} />
                                </Link>
                              </Tip>
                            ))}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-small text-ink-600">
          {CATEGORY_ORDER.map((c) => <span key={c} className="inline-flex items-center gap-1.5"><CategoryGlyph category={c} />{CATEGORY[c].label}</span>)}
        </div>
      </section>

      <section>
        <h2 className="mb-1 text-h3 font-semibold">Findings across runs</h2>
        <p className="m-0 mb-2 text-small text-ink-600">A finding keeps its fingerprint when the same evidence is found again, so its review carries over to the next run.</p>
        {ledger.isPending ? <SkeletonRows rows={4} cols={4} /> : ledger.data && (
          <div className="overflow-x-auto rounded-[2px] border border-rule">
            <table className="ledger">
              <thead><tr><th>Finding</th><th>Title</th>{ledger.data.runs.map((r) => <th key={r.id} className="text-center">Run {r.run_number}</th>)}<th>Review</th></tr></thead>
              <tbody>
                {ledger.data.items.map((l) => (
                  <tr key={l.fingerprint} className={cx(!l.in_latest_run && "opacity-60")}>
                    <td className="ident whitespace-nowrap"><Link to={`/investigations/${invId}/findings/${l.last_finding_id}`}>{l.display_id}</Link></td>
                    <td className="max-w-[420px] truncate">{l.title}</td>
                    {ledger.data.runs.map((r) => {
                      const a = l.appearances.find((x) => x.run_number === r.run_number);
                      return <td key={r.id} className="text-center">{a ? <Tip content={`${CATEGORY[a.category].label}, ${STATUS[a.status].label}`}><span tabIndex={0} className="inline-flex"><CategoryGlyph category={a.category} /></span></Tip> : <span className="text-ink-300">not found</span>}</td>;
                    })}
                    <td><StatusChip status={l.status} compact /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function RunLogTab({ invId }: { invId: number }) {
  const ledger = useLedger(invId);
  if (ledger.isPending) return <SkeletonRows rows={3} cols={4} />;
  if (ledger.isError) return <ErrorPanel error={ledger.error} onRetry={() => ledger.refetch()} />;
  const runs = [...(ledger.data?.runs ?? [])].reverse();
  if (!runs.length) return <EmptyState text="This investigation has not been run yet." />;
  return (
    <div className="flex flex-col gap-4">
      {runs.map((r) => {
        const c = r.counts ?? {};
        const facts = (c.facts ?? {}) as Record<string, number>;
        return (
          <section key={r.id} className="sheet px-4 py-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-h3 font-semibold">Run {r.run_number} <span className="ml-2 font-normal"><ProcChip status={r.status} /></span></h3>
              <span className="num text-small text-ink-600">Started {dateTime(r.started_at)}, took {seconds(r.started_at, r.finished_at) || "n/a"}</span>
            </div>
            {r.error && <p className="m-0 mt-1 text-small text-err">{r.error}</p>}
            <ol className="m-0 mt-2 grid list-none gap-x-8 gap-y-1 p-0 text-small sm:grid-cols-3">
              {r.progress.map((p, i) => (
                <li key={i} className="flex justify-between gap-2 border-t border-rule py-1"><span>{STAGE_LABEL[p.stage] ?? p.stage}</span><span className="num text-ink-500">{dateTime(p.at).slice(11)}</span></li>
              ))}
            </ol>
            <dl className="m-0 mt-3 grid grid-cols-2 gap-x-8 gap-y-1 text-small sm:grid-cols-4">
              {[
                ["Comparisons", c.comparisons], ["Stable (no change)", c.stable], ["Suppressed by checks", c.suppressed], ["Dropped: evidence not verified", c.dropped_unverified],
                ["Statement pairs", c.text_pairs], ["Omission candidates checked", c.omission_candidates_checked], ["Moved or reworded", c.moved_or_reworded], ["Findings", c.findings],
                ...Object.entries(facts).map(([k, v]) => [`XBRL ${k.replace(/_/g, " ")}`, v] as [string, number]),
              ].filter(([, v]) => v !== undefined && v !== null && typeof v !== "object").map(([k, v]) => (
                <div key={String(k)} className="flex justify-between gap-2 border-t border-rule py-1"><dt className="text-ink-600">{String(k)}</dt><dd className="num m-0 font-semibold">{String(v)}</dd></div>
              ))}
            </dl>
            <details className="mt-2 text-small">
              <summary className="cursor-pointer text-ink-600">Configuration used by this run</summary>
              <dl className="m-0 mt-1 grid grid-cols-2 gap-x-6 gap-y-0.5 sm:grid-cols-3">
                {Object.entries(r.config_snapshot).filter(([k]) => !["topic", "filing_ids"].includes(k)).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-2 border-t border-rule py-0.5"><dt className="text-ink-600">{k.replace(/_/g, " ")}</dt><dd className="num m-0">{String(v)}</dd></div>
                ))}
              </dl>
            </details>
          </section>
        );
      })}
    </div>
  );
}
