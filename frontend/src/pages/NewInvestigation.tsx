import { Check, Download, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { useCompanies, useCompanyFilings, useCreateInvestigation, useIngest, useStartRun, useTopics } from "../api/hooks";
import { PageHead } from "../components/Shell";
import { ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, useToast } from "../components/ui/feedback";
import { Button, Field, Select, inputCls, cx } from "../components/ui/primitives";

function Step({ n, title, children, done, note }: { n: number; title: string; children: React.ReactNode; done?: boolean; note?: React.ReactNode }) {
  return (
    <section className="grid grid-cols-[26px_minmax(0,1fr)] gap-x-4 border-b border-rule px-6 py-6 last:border-b-0 max-md:px-4" aria-labelledby={`step-${n}`}>
      <span className={cx("mt-px flex h-[22px] w-[22px] items-center justify-center rounded-full text-[12px] font-semibold num", done ? "bg-v600 text-white" : "border border-rule-strong text-ink-600")} aria-hidden>{done ? <Check size={13} strokeWidth={2.5} /> : n}</span>
      <div className="min-w-0">
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
          <h2 id={`step-${n}`} className="text-[15px] font-semibold text-ink-950">{title}</h2>
          {note && <span className="text-small text-ink-500">{note}</span>}
        </div>
        {children}
      </div>
    </section>
  );
}

export function NewInvestigationPage() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const toast = useToast();
  const cik = sp.get("cik") ?? "";
  const companies = useCompanies();
  const topics = useTopics();
  const filings = useCompanyFilings(cik, "10-K");
  const ingest = useIngest();
  const create = useCreateInvestigation();
  const start = useStartRun();

  const [topic, setTopic] = useState(sp.get("topic") ?? "debt");
  const [custom, setCustom] = useState("");
  const [from, setFrom] = useState<number | null>(null);
  const [to, setTo] = useState<number | null>(null);
  const [threshold, setThreshold] = useState("5");
  const [useNli, setUseNli] = useState(true);
  const [err, setErr] = useState<unknown>(null);

  const annual = useMemo(() => (filings.data?.items ?? []).filter((f) => f.form === "10-K" && f.fiscal_year).sort((a, b) => a.fiscal_year! - b.fiscal_year!), [filings.data]);
  const years = [...new Set(annual.map((f) => f.fiscal_year!))];
  useEffect(() => {
    if (years.length && from === null) {
      const processed = annual.filter((f) => f.status === "processed").map((f) => f.fiscal_year!);
      const ys = processed.length >= 2 ? processed : years;
      setFrom(ys.length >= 3 ? ys[ys.length - 3] : ys[0]);
      setTo(ys[ys.length - 1]);
    }
  }, [years.length]);

  const inRange = annual.filter((f) => from !== null && to !== null && f.fiscal_year! >= from && f.fiscal_year! <= to);
  const unprocessed = inRange.filter((f) => f.status !== "processed");
  const working = unprocessed.filter((f) => ["queued", "fetching", "fetched", "processing"].includes(f.status));
  const pairs = Math.max(0, inRange.length - 1);
  const thr = Number(threshold);
  const thrErr = !Number.isFinite(thr) || thr <= 0 || thr > 100 ? "Enter a percentage between 0 and 100" : null;
  const customErr = topic === "custom" && (custom.trim().length < 3 || custom.length > 200) ? "Describe the question in 3 to 200 characters" : null;
  const canStart = !!cik && inRange.length >= 2 && unprocessed.length === 0 && !thrErr && !customErr;

  const startInvestigation = () => {
    setErr(null);
    create.mutate(
      {
        cik,
        topic_key: topic,
        topic_query: topic === "custom" ? custom.trim() : null,
        fiscal_year_from: from!,
        fiscal_year_to: to!,
        config: { change_threshold: thr / 100, use_nli: useNli },
      },
      {
        onSuccess: (inv) =>
          start.mutate(inv.id, {
            onSuccess: () => { toast({ text: "Investigation started." }); nav(`/investigations/${inv.id}`); },
            onError: (e) => { setErr(e); nav(`/investigations/${inv.id}`); },
          }),
        onError: setErr,
      },
    );
  };

  const topicItems = topics.data?.items ?? [];
  const selTopic = topicItems.find((t) => t.key === topic);

  return (
    <>
      <PageHead crumbs={[{ label: "Investigations", to: "/investigations" }, { label: "New investigation" }]} title="New investigation" sub="Compare one topic across a company's annual reports. Nothing is concluded automatically: every finding waits for your review." />
      <div className="grid items-start gap-6 px-8 pb-12 max-md:px-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="panel">
          <Step n={1} title="Company" done={!!cik}>
            {companies.data && companies.data.items.length === 0 ? (
              <EmptyState text="No companies in the library yet. Search for one in the top bar (Ctrl K) and fetch its filing index first." />
            ) : (
              <Select label="Company" placeholder="Choose a company" value={cik} onChange={(v) => { setSp(v ? { cik: v, topic } : {}); setFrom(null); setTo(null); }} options={(companies.data?.items ?? []).map((c) => ({ value: c.cik, label: `${c.name} (${c.ticker ?? c.cik})` }))} className="max-w-[420px]" />
            )}
          </Step>

          <Step n={2} title="Topic" done={!!topic && !customErr}>
            <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Topic">
              {topicItems.map((t) => (
                <label key={t.key} className={cx("flex cursor-pointer gap-2.5 rounded-[6px] border px-3.5 py-3", topic === t.key ? "border-v600 bg-v100/40 ring-1 ring-v600" : "border-rule hover:border-rule-strong")}>
                  <input type="radio" name="topic" value={t.key} checked={topic === t.key} onChange={() => setTopic(t.key)} className="mt-1 accent-v600" />
                  <span>
                    <span className="block font-semibold">{t.label}</span>
                    {t.description && <span className="block text-small text-ink-600">{t.description}</span>}
                  </span>
                </label>
              ))}
            </div>
            {topic === "custom" && (
              <div className="mt-3 max-w-[560px]">
                <Field label="Your question" htmlFor="custom-q" error={custom ? customErr : null} help="Plain words, for example: supplier concentration in Greater China">
                  <input id="custom-q" className={inputCls} value={custom} maxLength={200} onChange={(e) => setCustom(e.target.value)} />
                </Field>
              </div>
            )}
          </Step>

          <Step n={3} title="Fiscal years and filings" done={inRange.length >= 2 && unprocessed.length === 0}>
            {!cik ? <p className="m-0 text-ink-500">Choose a company first.</p> : filings.isError ? (
              <ErrorPanel error={filings.error} what="The company's filings are not available" />
            ) : years.length < 2 ? (
              <EmptyState text="Fewer than two annual reports are known for this company. Refresh its filing index from the company page." />
            ) : (
              <>
                <div className="flex flex-wrap items-end gap-3">
                  <Select label="First year" placeholder="Choose" value={from ? String(from) : ""} onChange={(v) => { const y = Number(v) || null; setFrom(y); if (y && to !== null && y >= to) setTo(years.find((x) => x > y) ?? y); }} options={years.slice(0, -1).map((y) => ({ value: String(y), label: `FY${y}` }))} />
                  <Select label="Last year" placeholder="Choose" value={to ? String(to) : ""} onChange={(v) => { const y = Number(v) || null; setTo(y); if (y && from !== null && y <= from) setFrom([...years].reverse().find((x) => x < y) ?? y); }} options={years.slice(1).map((y) => ({ value: String(y), label: `FY${y}` }))} />
                </div>
                <ol className="mt-4 flex list-none flex-wrap items-center gap-y-2 p-0" aria-label="Annual reports in the range">
                  {years.map((y, i) => {
                    const on = from !== null && to !== null && y >= from && y <= to;
                    const f = annual.filter((x) => x.fiscal_year === y).at(-1)!;
                    const linkOn = on && to !== null && y < to;
                    return (
                      <li key={y} className="flex items-center">
                        <span className={cx("flex w-[104px] flex-col gap-1 rounded-[6px] border px-2.5 py-2", on ? "border-v600 bg-sheet" : "border-dashed border-rule text-ink-500")}>
                          <span className={cx("num text-[13.5px] font-semibold", on ? "text-ink-950" : "text-ink-500")}>FY{y}</span>
                          <ProcChip status={f.status} />
                        </span>
                        {i < years.length - 1 && <span aria-hidden className={cx("h-px w-4", linkOn ? "bg-v600" : "bg-rule")} />}
                      </li>
                    );
                  })}
                </ol>
                <p className="m-0 mt-2 text-small text-ink-500">Consecutive years are compared pairwise. Every report in the range must be processed first.</p>
                {unprocessed.length > 0 && (
                  <div className="mt-4 flex flex-wrap items-center gap-3 rounded-[6px] border border-warn/40 bg-warn/5 px-3.5 py-2.5" role="status">
                    <span className="text-[13.5px]">{working.length ? `${working.length} of ${unprocessed.length} filings are being fetched and processed.` : `${unprocessed.length} ${unprocessed.length === 1 ? "filing is" : "filings are"} not processed yet.`}</span>
                    {working.length < unprocessed.length && (
                      <Button size="sm" variant="primary" icon={<Download size={14} />} loading={ingest.isPending} onClick={() => ingest.mutate({ cik, accessions: unprocessed.filter((f) => !working.includes(f)).map((f) => f.accession_number), process: true })}>
                        Fetch and process
                      </Button>
                    )}
                  </div>
                )}
              </>
            )}
          </Step>

          <Step n={4} title="Options" done note="Defaults suit most annual reports">
            <div className="flex flex-wrap gap-6">
              <div className="w-[220px]">
                <Field label="Material change threshold (percent)" htmlFor="thr" error={thrErr} help="Relative change that counts as material">
                  <input id="thr" inputMode="decimal" className={cx(inputCls, "num w-24")} value={threshold} onChange={(e) => setThreshold(e.target.value)} />
                </Field>
              </div>
              <label className="flex max-w-[360px] items-start gap-2.5 pt-5">
                <input type="checkbox" className="mt-1 accent-v600" checked={useNli} onChange={(e) => setUseNli(e.target.checked)} />
                <span><span className="block font-semibold">Use the local NLI model as a second check</span><span className="block text-small text-ink-600">A signal for wording that may conflict. It never flags a finding on its own.</span></span>
              </label>
            </div>
          </Step>
        </div>

        <aside className="lg:sticky lg:top-6">
          <div className="panel px-5 py-5">
            <h2 className="mb-3 text-[15px] font-semibold">What will run</h2>
            <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-[13px]">
              <dt className="text-ink-500">Company</dt><dd className="m-0 text-right font-semibold">{companies.data?.items.find((c) => c.cik === cik)?.name ?? "Not chosen"}</dd>
              <dt className="text-ink-500">Topic</dt><dd className="m-0 text-right">{topic === "custom" ? custom || "Custom question" : selTopic?.label}</dd>
              <dt className="text-ink-500">Years</dt><dd className="m-0 num text-right">{from && to ? `FY${from} to FY${to}` : "n/a"}</dd>
              <dt className="text-ink-500">Annual reports</dt><dd className="m-0 num text-right">{inRange.length}</dd>
              <dt className="text-ink-500">Year pairs compared</dt><dd className="m-0 num text-right">{pairs}</dd>
              <dt className="text-ink-500">Still to process</dt><dd className={cx("m-0 num text-right", unprocessed.length > 0 && "text-warn font-semibold")}>{unprocessed.length}</dd>
            </dl>
            <p className="m-0 mt-3 text-small text-ink-600">The engine compares XBRL figures and aligned statements, checks unit, scale, period and scope before comparing numbers, and verifies every quote against the filing. Findings are candidates for review, not conclusions.</p>
            <Button variant="primary" size="lg" className="mt-4 w-full justify-center" icon={<Play size={15} strokeWidth={2} />} disabled={!canStart} loading={create.isPending || start.isPending} loadingText="Starting" onClick={startInvestigation}>
              Start investigation
            </Button>
            {!canStart && cik && inRange.length >= 2 && unprocessed.length > 0 && <p className="m-0 mt-2 text-small text-ink-500">Available once the filings above are processed.</p>}
            {err !== null && <div className="mt-3"><ErrorPanel error={err} what={err instanceof ApiError && err.status === 409 ? "The investigation cannot start yet" : "The investigation was not created"} /></div>}
          </div>
        </aside>
      </div>
    </>
  );
}
