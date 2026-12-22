import * as Dropdown from "@radix-ui/react-dropdown-menu";
import { useQueryClient } from "@tanstack/react-query";
import { Archive, ChevronDown, ChevronRight, Download, Play, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useArchiveInvestigation, useFindings, useInvestigation, useInvestigations, useLedger, useStartRun } from "../api/hooks";
import type { Category, Filing, FindingSummary, Investigation, Run } from "../api/types";
import { CategoryLegend, Chronology } from "../components/chronology";
import { CategoryBar } from "../components/finding-parts";
import { PageHead } from "../components/Shell";
import { CategoryGlyph, ProcChip, SignalMeter, StatusChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows, errorText, useToast } from "../components/ui/feedback";
import { Button, Dialog, Select, TabPanel, Tabs, Tip, cx, inputCls } from "../components/ui/primitives";
import { ago, dateTime, fy, seconds } from "../lib/format";
import { bySeverity, fiscalYears, headline, short, subjectOf, transitionWord, yearsOf } from "../lib/findings";
import { CATEGORY, CATEGORY_ORDER, STAGE_LABEL, STATUS } from "../lib/labels";

// ---------------- Investigations list ----------------

export function InvestigationsPage() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const archived = sp.get("archived") === "1";
  const q = useInvestigations({ include_archived: archived ? "true" : undefined });
  return (
    <>
      <PageHead
        title="Investigations"
        sub="Each investigation follows one topic through a company's annual reports, year over year."
        actions={<Button variant="primary" icon={<Plus size={15} strokeWidth={2} />} onClick={() => nav("/investigations/new")}>New investigation</Button>}
      />
      <div className="px-8 pb-10 max-md:px-4">
        <label className="mb-3 inline-flex items-center gap-2 text-small text-ink-600">
          <input type="checkbox" checked={archived} onChange={(e) => setSp(e.target.checked ? { archived: "1" } : {})} className="accent-v600" /> Include archived
        </label>
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows /> : q.data.items.length === 0 ? (
          <EmptyState text="No investigations yet. Pick a company and a topic to compare its annual reports." action={<Button variant="primary" onClick={() => nav("/investigations/new")}>Start an investigation</Button>} />
        ) : (
          <ul className="panel m-0 list-none divide-y divide-rule p-0">
            {q.data.items.map((i) => <InvRow key={i.id} i={i} />)}
          </ul>
        )}
      </div>
    </>
  );
}

function InvRow({ i }: { i: Investigation }) {
  const r = i.latest_run;
  const cur = i.current_run;
  const by = r?.counts?.by_category ?? {};
  const total = r?.counts?.findings ?? 0;
  return (
    <li className={cx(i.archived && "opacity-60")}>
      <Link to={`/investigations/${i.id}`} className="grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_170px_20px] items-center gap-6 px-5 py-4 text-ink-950 no-underline hover:bg-paper-2 max-lg:grid-cols-[1fr_20px] max-lg:gap-3">
        <span className="min-w-0">
          <span className="block truncate text-[15px] font-semibold">{i.title.replace(/^.*?:\s*/, "")}</span>
          <span className="mt-0.5 block text-small text-ink-600">
            {i.company?.name} <span className="ident text-ink-500">{i.company?.ticker}</span>, {fy(i.fiscal_year_from)} to {fy(i.fiscal_year_to)}
            {i.archived && ", archived"}
          </span>
        </span>
        <span className="max-lg:col-start-1"><CategoryBar by={by} total={total} /></span>
        <span className="text-small text-ink-600 max-lg:col-start-1">
          {cur && cur.id !== r?.id ? <ProcChip status={cur.status} /> : r ? (r.status === "succeeded" ? <>Run {r.run_number}, {ago(r.finished_at)}</> : <ProcChip status={r.status} />) : "Not run yet"}
        </span>
        <ChevronRight size={16} className="text-ink-300 max-lg:col-start-2 max-lg:row-start-1" aria-hidden />
      </Link>
    </li>
  );
}

// ---------------- Investigation results (screens D and F) ----------------

function ReportMenu({ invId }: { invId: number }) {
  return (
    <Dropdown.Root>
      <Dropdown.Trigger asChild>
        <Button icon={<Download size={14} strokeWidth={1.75} />}>Report <ChevronDown size={13} className="text-ink-500" aria-hidden /></Button>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content align="end" sideOffset={6} className="z-50 min-w-[230px] rounded-[8px] border border-rule bg-sheet p-1 shadow-[var(--shadow-pop)]">
          <Dropdown.Item asChild>
            <a href={`/api/investigations/${invId}/report?format=html`} target="_blank" rel="noreferrer" className="block rounded-[5px] px-3 py-2 text-[13px] text-ink-950 no-underline outline-none data-[highlighted]:bg-v50">
              Open HTML report<span className="block text-micro text-ink-500">Printable, with every quote and decision</span>
            </a>
          </Dropdown.Item>
          <Dropdown.Item asChild>
            <a href={`/api/investigations/${invId}/report?format=md`} download={`investigation-${invId}.md`} className="block rounded-[5px] px-3 py-2 text-[13px] text-ink-950 no-underline outline-none data-[highlighted]:bg-v50">
              Download Markdown<span className="block text-micro text-ink-500">For a memo or a repository</span>
            </a>
          </Dropdown.Item>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

const BAND: Record<Category, string> = {
  potential_contradiction: "Potential contradictions",
  numerical_inconsistency: "Numerical candidates",
  material_change: "Material changes",
  omission: "Omissions",
  not_comparable: "Not comparable",
  insufficient_evidence: "Insufficient evidence",
};

/** What this run found, once: category tallies (zeros included: no contradictions is a result), review and evidence. */
function SummaryBand({ items }: { items: FindingSummary[] }) {
  const [, setSp] = useSearchParams();
  const count = (c: Category) => items.filter((f) => f.category === c).length;
  const reviewed = items.filter((f) => f.status !== "unreviewed").length;
  const verified = items.filter((f) => f.coverage_ratio >= 0.999).length;
  const open = (c: Category) => setSp((p) => { p.set("tab", "findings"); p.set("category", c); if (c === "not_comparable") p.set("nc", "1"); return p; });
  const share = items.length ? (reviewed / items.length) * 100 : 0;
  return (
    <div className="panel grid grid-cols-[minmax(0,1fr)_270px] max-lg:grid-cols-1">
      <ul className="m-0 grid list-none grid-cols-3 p-0 max-sm:grid-cols-2 min-[1600px]:grid-cols-6" aria-label="Findings by category">
        {CATEGORY_ORDER.map((c) => {
          const n = count(c);
          return (
            <li key={c}>
              <button onClick={() => open(c)} disabled={!n} className="flex h-full w-full flex-col items-start gap-1 px-4 py-3 text-left enabled:hover:bg-paper-2 disabled:cursor-default" aria-label={`${n} ${CATEGORY[c].label}${n ? ", show them" : ""}`}>
                <span className={cx("num text-[22px] font-semibold leading-7", n ? "text-ink-950" : "text-ink-300")}>{n}</span>
                <Tip content={CATEGORY[c].label}><span className="inline-flex items-center gap-1.5 whitespace-nowrap text-small leading-4 text-ink-600"><CategoryGlyph category={c} size={9} />{BAND[c]}</span></Tip>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex flex-col justify-center gap-3 border-l border-rule px-5 py-3 max-lg:border-l-0 max-lg:border-t">
        <div>
          <div className="flex items-baseline justify-between text-small"><span className="text-ink-600">Reviewed by an analyst</span><span className="num font-semibold text-ink-950">{reviewed} of {items.length}</span></div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-rule" role="progressbar" aria-valuenow={reviewed} aria-valuemin={0} aria-valuemax={items.length} aria-label="Findings reviewed">
            <div className="h-full rounded-full bg-ink-800 transition-[width] duration-300" style={{ width: `${share}%` }} />
          </div>
        </div>
        <p className="text-small text-ink-600">
          {verified === items.length ? "Every quote verified against the filing text." : <>Evidence complete for <span className="num font-semibold text-ink-950">{verified} of {items.length}</span>.</>}
        </p>
      </div>
    </div>
  );
}

export function InvestigationPage() {
  const { id } = useParams();
  const invId = Number(id);
  const nav = useNavigate();
  const toast = useToast();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "chronology";
  const showNc = sp.get("nc") === "1";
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

  if (inv.isError) return <div className="p-8"><ErrorPanel error={inv.error} onRetry={() => inv.refetch()} what="This investigation could not be loaded" /></div>;
  const items = all.data?.items ?? [];
  const visible = showNc ? items : items.filter((f) => f.category !== "not_comparable");
  const hidden = items.length - visible.length;
  const filings = (inv.data?.filings ?? []).filter((f) => /^(10-K|20-F|40-F)/.test(f.form));
  const d = inv.data;
  const href = (f: FindingSummary) => `/investigations/${invId}/findings/${f.id}`;
  const setTab = (v: string) => setSp((p) => { p.set("tab", v); return p; }, { replace: true });
  const present = CATEGORY_ORDER.filter((c) => visible.some((f) => f.category === c));

  return (
    <>
      <PageHead
        crumbs={[{ label: "Investigations", to: "/investigations" }, ...(d?.company ? [{ label: d.company.name, to: `/companies/${d.company.cik}` }] : [])]}
        title={d ? d.title.replace(/^.*?:\s*/, "").replace(/,\s*FY\d{4}-FY\d{4}$/, "") : <Skeleton className="h-7 w-80" />}
        sub={
          d && (
            <>
              <Link to={`/companies/${d.company?.cik}`} className="font-semibold text-ink-950 no-underline hover:underline">{d.company?.name}</Link>
              {", "}{filings.length} annual reports, {fy(d.fiscal_year_from)} to {fy(d.fiscal_year_to)}.{" "}
              {r?.status === "succeeded" ? <>Run {r.run_number} finished {ago(r.finished_at)}.</> : !cur ? "Not run yet." : null}
            </>
          )
        }
        actions={
          d && (
            <>
              {!d.archived && (
                <Button
                  variant={r ? "secondary" : "primary"}
                  icon={<Play size={14} strokeWidth={2} />}
                  loading={start.isPending || running}
                  loadingText={running ? "Running" : "Starting"}
                  onClick={() => start.mutate(invId, { onSuccess: () => toast({ text: "Run started. Decisions carry over to findings with the same evidence." }), onError: (e) => toast({ text: errorText(e), tone: "error" }) })}
                >
                  {r ? "Re-run" : "Run"}
                </Button>
              )}
              {r?.status === "succeeded" && <ReportMenu invId={invId} />}
              {!d.archived && <Button variant="ghost" icon={<Archive size={14} strokeWidth={1.75} />} onClick={() => setConfirmArchive(true)}>Archive</Button>}
            </>
          )
        }
      />
      <div className="flex flex-col gap-5 px-8 pb-12 max-md:px-4">
        {running && cur && <RunProgress run={cur} />}
        {failed && <ErrorPanel error={new Error(failed.error ?? "The run failed")} what={`Run ${failed.run_number} failed${r ? `; the results below are from run ${r.run_number}` : ""}`} onRetry={() => start.mutate(invId)} />}
        {all.isPending ? <Skeleton className="h-[92px] w-full" /> : r?.status === "succeeded" && <SummaryBand items={visible} />}

        <Tabs
          value={tab}
          onValueChange={setTab}
          tabs={[{ value: "chronology", label: "Chronology" }, { value: "findings", label: "Findings", count: visible.length }, { value: "runs", label: "Runs", count: r?.run_number }]}
          extra={
            <label className="inline-flex items-center gap-2 text-small text-ink-600">
              <input type="checkbox" className="accent-v600" checked={showNc} onChange={(e) => setSp((p) => { if (e.target.checked) p.set("nc", "1"); else p.delete("nc"); return p; }, { replace: true })} />
              Show not comparable{hidden > 0 && !showNc ? ` (${hidden})` : ""}
            </label>
          }
        >
          <TabPanel value="chronology" className="pt-4">
            {all.isError ? <ErrorPanel error={all.error} onRetry={() => all.refetch()} /> : all.isPending || !d ? <SkeletonRows rows={8} /> : !r ? (
              <EmptyState text="Run the investigation to compare its filings." />
            ) : visible.length === 0 ? (
              <EmptyState text="This run found nothing for review: every aligned statement was stable or explained. The Runs tab counts what was compared." />
            ) : (
              <>
                <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-small text-ink-600">How each subject moved across the filings. Open a mark to read both passages and decide.</p>
                  <CategoryLegend categories={present} />
                </div>
                <Chronology findings={visible} filings={filings} href={href} />
              </>
            )}
          </TabPanel>
          <TabPanel value="findings" className="pt-4"><FindingsTab invId={invId} filings={filings} showNc={showNc} /></TabPanel>
          <TabPanel value="runs" className="pt-4"><RunsTab invId={invId} /></TabPanel>
        </Tabs>
      </div>

      <Dialog open={confirmArchive} onOpenChange={setConfirmArchive} title="Archive this investigation?" description="It leaves the lists and cannot be re-run. Findings, evidence and every review decision are kept and stay readable.">
        <div className="flex justify-end gap-2">
          <Button onClick={() => setConfirmArchive(false)}>Keep it</Button>
          <Button variant="danger" loading={archive.isPending} onClick={() => archive.mutate(invId, { onSuccess: () => { setConfirmArchive(false); toast({ text: "Investigation archived." }); nav("/investigations"); }, onError: (e) => toast({ text: errorText(e), tone: "error" }) })}>Archive investigation</Button>
        </div>
      </Dialog>
    </>
  );
}

function RunProgress({ run }: { run: Run }) {
  const stages = ["facts_track", "text_track", "verify_and_persist"];
  const seen = new Map(run.progress.map((p) => [p.stage, p.at]));
  return (
    <div className="panel px-5 py-4" aria-live="polite">
      <p className="mb-3 font-semibold">Run {run.run_number} in progress {run.status === "queued" && <span className="font-normal text-ink-600">, waiting for the job worker</span>}</p>
      <ol className="m-0 grid list-none gap-2 p-0 sm:grid-cols-3">
        {stages.map((s, i) => {
          const at = seen.get(s);
          const current = run.stage === s;
          return (
            <li key={s} className="flex items-center gap-2.5 text-small">
              <span className={cx("num flex h-5 w-5 items-center justify-center rounded-full border text-micro", current ? "border-v600 bg-v600 text-white" : at ? "border-ink-800 bg-ink-800 text-white" : "border-ink-300 text-ink-500")}>{i + 1}</span>
              <span className={at || current ? "text-ink-950" : "text-ink-500"}>{STAGE_LABEL[s] ?? s}</span>
              {current && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-v600" aria-hidden />}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

// ---------------- Findings: grouped by category, each fact once ----------------

function FindingsTab({ invId, filings, showNc }: { invId: number; filings: Filing[]; showNc: boolean }) {
  const [sp, setSp] = useSearchParams();
  const filters = { category: sp.get("category") ?? "", status: sp.get("status") ?? "", signal: sp.get("signal") ?? "" };
  const [text, setText] = useState("");
  const q = useFindings({ investigation: invId, ...filters, include_not_comparable: showNc || filters.category === "not_comparable" ? "true" : undefined });
  const set = (k: string, v: string) => setSp((p) => { if (v) p.set(k, v); else p.delete(k); return p; }, { replace: true });
  const fyMap = useMemo(() => fiscalYears(filings), [filings]);
  const list = useMemo(() => {
    const t = text.trim().toLowerCase();
    return (q.data?.items ?? []).filter((f) => !t || f.title.toLowerCase().includes(t) || (f.subject ?? "").toLowerCase().includes(t) || f.display_id.toLowerCase().includes(t));
  }, [q.data, text]);
  const groups = CATEGORY_ORDER.map((c) => ({ c, fs: list.filter((f) => f.category === c).sort(bySeverity) })).filter((g) => g.fs.length);
  const anyFilter = !!(filters.category || filters.status || filters.signal || text);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <span className="label">Find</span>
          <span className="relative">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-500" aria-hidden />
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Subject, title or F-number" className={cx(inputCls, "w-[240px] pl-8")} />
          </span>
        </label>
        <Select label="Category" value={filters.category} onChange={(v) => set("category", v)} options={CATEGORY_ORDER.map((c) => ({ value: c, label: CATEGORY[c].label }))} />
        <Select label="Review status" value={filters.status} onChange={(v) => set("status", v)} options={Object.entries(STATUS).map(([k, v]) => ({ value: k, label: v.label }))} />
        <Select label="Signal" value={filters.signal} onChange={(v) => set("signal", v)} options={[{ value: "high", label: "High" }, { value: "medium", label: "Medium" }, { value: "low", label: "Low" }]} />
        {anyFilter && <button className="mb-1.5 text-small text-v700 hover:underline" onClick={() => { setText(""); setSp((p) => { ["category", "status", "signal"].forEach((k) => p.delete(k)); return p; }); }}>Clear filters</button>}
      </div>
      {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows rows={8} /> : list.length === 0 ? (
        <EmptyState text={anyFilter ? "No findings match these filters." : "This run produced no findings for review. The Runs tab counts stable statements and suppressed comparisons."} />
      ) : (
        <div className="flex flex-col gap-6">
          {groups.map(({ c, fs }) => (
            <section key={c} aria-labelledby={`g-${c}`}>
              <h3 id={`g-${c}`} className="mb-2 flex items-center gap-2 text-[13.5px] font-semibold text-ink-950">
                <CategoryGlyph category={c} size={10} />{CATEGORY[c].label}<span className="num font-normal text-ink-500">{fs.length}</span>
              </h3>
              <ol className="panel m-0 list-none divide-y divide-rule overflow-hidden p-0">
                {fs.map((f) => <FindingRow key={f.id} f={f} invId={invId} fy={fyMap} />)}
              </ol>
            </section>
          ))}
        </div>
      )}
    </>
  );
}

function stepText(f: FindingSummary, ya: number | null, yb: number | null): string {
  if (f.sides === "earlier_only") return `Stated in FY${ya}, not repeated in FY${yb}`;
  if (f.sides === "later_only") return `New in FY${yb}, absent from FY${ya}`;
  return `${transitionWord(f)} between FY${ya} and FY${yb}`;
}

function FindingRow({ f, invId, fy: fyMap }: { f: FindingSummary; invId: number; fy: Map<number, number> }) {
  const h = headline(f);
  const [ya, yb] = yearsOf(f, fyMap);
  const statement = !h;
  return (
    <li>
      <Link to={`/investigations/${invId}/findings/${f.id}`} className="grid grid-cols-[minmax(0,1fr)_minmax(150px,auto)_92px_86px_150px] items-center gap-5 px-4 py-3 text-ink-950 no-underline hover:bg-paper-2 max-lg:grid-cols-[minmax(0,1fr)_auto] max-lg:gap-y-1.5">
        <span className="min-w-0">
          <span className={cx("block truncate", statement ? "quote text-[14.5px]" : "text-[14px] font-semibold")}>{statement ? `\u201c${subjectOf(f).replace(/\u2026$/, "")}\u2026\u201d` : subjectOf(f)}</span>
          <span className="mt-0.5 block truncate text-small text-ink-600">
            <span className="ident mr-2 text-ink-500">{f.display_id}</span>
            {statement ? stepText(f, ya, yb) : f.main_reason ?? ""}
          </span>
        </span>
        <span className="num text-right text-[13.5px] max-lg:col-start-1 max-lg:text-left">
          {h && <><span className="text-ink-600">{h.from}</span> <span className="text-ink-300">to</span> <span className="font-semibold">{h.to}</span></>}
        </span>
        <span className="num text-right text-[13.5px] font-semibold max-lg:col-start-2 max-lg:row-start-1">
          {h?.change ?? <span className="font-normal text-ink-500">{transitionWord(f)}</span>}
        </span>
        <span className="num text-small text-ink-600 max-lg:hidden">{short(ya)} to {short(yb)}</span>
        <span className="flex items-center justify-end gap-3 max-lg:col-start-2">
          <SignalMeter signal={f.signal} score={f.signal_score} />
          {f.status !== "unreviewed" && <StatusChip status={f.status} compact />}
        </span>
      </Link>
    </li>
  );
}

// ---------------- Runs: the run log and findings across runs ----------------

function RunsTab({ invId }: { invId: number }) {
  const ledger = useLedger(invId);
  if (ledger.isPending) return <SkeletonRows rows={3} cols={4} />;
  if (ledger.isError) return <ErrorPanel error={ledger.error} onRetry={() => ledger.refetch()} />;
  const runs = [...(ledger.data?.runs ?? [])].reverse();
  if (!runs.length) return <EmptyState text="This investigation has not been run yet." />;
  return (
    <div className="flex flex-col gap-7">
      <section aria-labelledby="across">
        <h3 id="across" className="mb-1 text-[13.5px] font-semibold">Findings across runs</h3>
        <p className="mb-2 text-small text-ink-600">A finding keeps its number and fingerprint when the same evidence is found again, so its review carries over to the next run.</p>
        <div className="panel overflow-x-auto">
          <table className="ledger">
            <thead><tr><th>Finding</th><th>Subject</th><th>Review</th>{ledger.data.runs.map((r) => <th key={r.id} className="text-center">Run {r.run_number}</th>)}</tr></thead>
            <tbody>
              {ledger.data.items.map((l) => (
                <tr key={l.fingerprint} className={cx(!l.in_latest_run && "text-ink-500")}>
                  <td className="ident whitespace-nowrap"><Link to={`/investigations/${invId}/findings/${l.last_finding_id}`}>{l.display_id}</Link></td>
                  <td className="max-w-[200px] truncate xl:max-w-[420px]">{l.title.split(":")[0]}</td>
                  <td className="whitespace-nowrap">{l.status !== "unreviewed" ? <StatusChip status={l.status} compact /> : <span className="text-small text-ink-500">Unreviewed</span>}</td>
                  {ledger.data.runs.map((r) => {
                    const a = l.appearances.find((x) => x.run_number === r.run_number);
                    return <td key={r.id} className="text-center">{a ? <Tip content={`${CATEGORY[a.category].label}, ${STATUS[a.status].label}`}><span tabIndex={0} className="inline-flex"><CategoryGlyph category={a.category} /></span></Tip> : <span className="text-small text-ink-300">absent</span>}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section aria-labelledby="runlog">
        <h3 id="runlog" className="mb-2 text-[13.5px] font-semibold">Run log</h3>
        <ol className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(min(100%,540px),1fr))] gap-3 p-0">
          {runs.map((r) => <RunCard key={r.id} r={r} />)}
        </ol>
      </section>
    </div>
  );
}

function RunCard({ r }: { r: Run }) {
  const c = r.counts ?? {};
  const facts = (c.facts ?? {}) as Record<string, unknown>;
  const rows: [string, unknown][] = [
    ["Findings", c.findings], ["Comparisons", c.comparisons], ["Stable, no change", c.stable], ["Suppressed by checks", c.suppressed],
    ["Statement pairs", c.text_pairs], ["Omission candidates checked", c.omission_candidates_checked], ["Moved or reworded", c.moved_or_reworded],
    ["Dropped: evidence not verified", c.dropped_unverified], ["XBRL facts loaded", facts.loaded],
  ];
  return (
    <li className="panel px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="flex items-center gap-2 text-[14px] font-semibold">Run {r.run_number} <ProcChip status={r.status} /></h4>
        <span className="num text-small text-ink-600">{dateTime(r.started_at)}, {seconds(r.started_at, r.finished_at) || "not finished"}</span>
      </div>
      {r.error && <p className="mt-1 text-small text-err">{r.error}</p>}
      <dl className="m-0 mt-2 grid grid-cols-2 gap-x-6 text-small sm:grid-cols-3">
        {rows.filter(([, v]) => typeof v === "number").map(([k, v]) => (
          <div key={k} className="flex justify-between gap-2 border-t border-rule py-1"><dt className="text-ink-600">{k}</dt><dd className="num m-0 font-semibold">{String(v)}</dd></div>
        ))}
      </dl>
      <details className="mt-2 text-small">
        <summary className="cursor-pointer text-ink-600 hover:text-ink-950">Stages and configuration</summary>
        <ol className="m-0 mt-1 list-none p-0">
          {r.progress.map((p, i) => <li key={i} className="flex justify-between gap-2 border-t border-rule py-0.5"><span>{STAGE_LABEL[p.stage] ?? p.stage}</span><span className="num text-ink-500">{dateTime(p.at).slice(11)}</span></li>)}
        </ol>
        <dl className="m-0 mt-2 grid grid-cols-2 gap-x-6 sm:grid-cols-3">
          {Object.entries(r.config_snapshot).filter(([k]) => !["topic", "filing_ids"].includes(k)).map(([k, v]) => (
            <div key={k} className="flex justify-between gap-2 border-t border-rule py-0.5"><dt className="text-ink-600">{k.replace(/_/g, " ")}</dt><dd className="num m-0">{String(v)}</dd></div>
          ))}
        </dl>
      </details>
    </li>
  );
}
