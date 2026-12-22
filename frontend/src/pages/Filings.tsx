import { ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useAllClaims, useCompanies, useFacts, useFiling, useFilings, useSections, useSectionText, useTables } from "../api/hooks";
import type { Claim, FinancialTable, Page } from "../api/types";
import { Fold } from "../components/finding-parts";
import { PageHead } from "../components/Shell";
import { FormTag, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Button, Select, TabPanel, Tabs, cx, inputCls } from "../components/ui/primitives";
import { int, longDate, money } from "../lib/format";

const CLAIM_TYPE: Record<string, string> = {
  risk_disclosure: "Risk disclosure",
  financial_obligation: "Financial obligation",
  debt_liability: "Debt and liabilities",
  liquidity: "Liquidity",
  revenue_performance: "Revenue and performance",
  capital_expenditure: "Capital expenditure",
  legal_contingency: "Legal contingency",
  management_commitment: "Management commitment",
  forward_looking: "Forward-looking statement",
};
const MODALITY: Record<string, string> = {
  fact: "Statement of fact",
  estimate: "Estimate",
  expectation: "Expectation",
  forward_looking: "Forward-looking",
  conditional: "Conditional",
  opinion: "Opinion or belief",
};
const BASIS: Record<string, string> = { unspecified: "Not stated", total: "Total", gaap: "GAAP", non_gaap: "Non-GAAP", net: "Net", gross: "Gross" };
const STATUS_LABEL: Record<string, string> = { discovered: "Not fetched", queued: "Queued", fetching: "Fetching", fetched: "Fetched", processing: "Processing", processed: "Processed", failed: "Failed" };

export function Pager({ page, onPage }: { page?: Page<unknown>; onPage: (n: number) => void }) {
  if (!page || page.total === 0) return null;
  const first = (page.page - 1) * page.page_size + 1;
  const last = Math.min(page.total, page.page * page.page_size);
  return (
    <div className="flex items-center justify-end gap-3 border-t border-rule px-4 py-2 text-small text-ink-600">
      <span className="num">{int(first)} to {int(last)} of {int(page.total)}</span>
      <Button size="sm" aria-label="Previous page" disabled={page.page <= 1} onClick={() => onPage(page.page - 1)}><ChevronLeft size={14} /></Button>
      <Button size="sm" aria-label="Next page" disabled={page.page >= page.pages} onClick={() => onPage(page.page + 1)}><ChevronRight size={14} /></Button>
    </div>
  );
}

export function FilingsPage() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const p = { cik: sp.get("cik") ?? undefined, form: sp.get("form") ?? undefined, status: sp.get("status") ?? undefined, page: Number(sp.get("page") ?? 1), page_size: 50 };
  const q = useFilings(p);
  const companies = useCompanies();
  const set = (k: string, v: string) => setSp((x) => { if (v) x.set(k, v); else x.delete(k); x.delete("page"); return x; }, { replace: true });
  return (
    <>
      <PageHead title="Filing library" sub="Every filing known from the fetched company indexes. A processed filing opens with its sections, statements, tables and XBRL facts." />
      <div className="px-8 pb-12 max-md:px-4">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Select label="Company" value={p.cik ?? ""} onChange={(v) => set("cik", v)} options={(companies.data?.items ?? []).map((c) => ({ value: c.cik, label: c.name }))} />
          <Select label="Form" value={p.form ?? ""} onChange={(v) => set("form", v)} options={["10-K", "10-K/A", "10-Q", "8-K"].map((f) => ({ value: f, label: f }))} />
          <Select label="Processing" value={p.status ?? ""} onChange={(v) => set("status", v)} options={Object.entries(STATUS_LABEL).map(([value, label]) => ({ value, label }))} />
        </div>
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows rows={10} /> : q.data.items.length === 0 ? <EmptyState text="No filings match these filters." /> : (
          <div className="panel overflow-x-auto">
            <table className="ledger">
              <thead><tr><th>Company</th><th>Form</th><th className="r">Fiscal year</th><th>Period ended</th><th>Filed</th><th>Accession</th><th>Processing</th></tr></thead>
              <tbody>
                {q.data.items.map((f) => (
                  <tr key={f.accession_number} data-link className="cursor-pointer" onClick={() => nav(`/filings/${f.accession_number}`)}>
                    <td className="whitespace-nowrap font-semibold">{f.company?.name}</td>
                    <td><FormTag form={f.form} /></td>
                    <td className="r">{f.fiscal_year ? `FY${f.fiscal_year}` : "n/a"}</td>
                    <td className="whitespace-nowrap text-small">{longDate(f.report_date)}</td>
                    <td className="whitespace-nowrap text-small">{longDate(f.filing_date)}</td>
                    <td className="code"><Link to={`/filings/${f.accession_number}`} onClick={(e) => e.stopPropagation()}>{f.accession_number}</Link></td>
                    <td><ProcChip status={f.status} />{f.last_error && <span className="ml-2 text-small text-err">{f.last_error.slice(0, 60)}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager page={q.data} onPage={(n) => setSp((x) => { x.set("page", String(n)); return x; })} />
          </div>
        )}
      </div>
    </>
  );
}

function SectionReader({ acc, sectionId, code, onClaim, selected }: { acc: string; sectionId: number; code: string | null; onClaim: (c: Claim) => void; selected: Claim | null }) {
  const sec = useSectionText(sectionId);
  const claims = useAllClaims(acc, code);
  const inSection = useMemo(() => {
    if (!sec.data) return [];
    const s = sec.data;
    return (claims.data?.items ?? []).filter((c) => c.start_offset >= s.start_offset && c.end_offset <= s.end_offset).sort((a, b) => a.start_offset - b.start_offset);
  }, [sec.data, claims.data]);
  const body = useMemo(() => {
    if (!sec.data) return null;
    const s = sec.data;
    const out: ReactNode[] = [];
    let at = 0;
    for (const c of inSection) {
      const a = c.start_offset - s.start_offset, b = c.end_offset - s.start_offset;
      if (a < at) continue;
      out.push(s.text.slice(at, a));
      out.push(
        <span
          key={c.id}
          role="button"
          tabIndex={0}
          aria-pressed={selected?.id === c.id}
          onClick={() => onClaim(c)}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClaim(c); } }}
          className={cx("cursor-pointer underline decoration-1 underline-offset-[5px]", selected?.id === c.id ? "bg-v100 decoration-v600" : "decoration-rule-strong hover:decoration-v600")}
        >
          {s.text.slice(a, b)}
        </span>,
      );
      at = b;
    }
    out.push(s.text.slice(at));
    return out;
  }, [sec.data, inSection, selected, onClaim]);
  if (sec.isPending) return <div className="space-y-2 p-6"><Skeleton className="h-4" /><Skeleton className="h-4 w-5/6" /><Skeleton className="h-4 w-4/6" /></div>;
  if (sec.isError) return <ErrorPanel error={sec.error} />;
  return (
    <div>
      <p className="m-0 border-b border-rule px-6 py-2.5 text-small text-ink-600">{claims.data ? `${inSection.length} ${inSection.length === 1 ? "statement" : "statements"} extracted from this section. Underlined text is a statement; select one to inspect it.` : "Loading statements"}</p>
      <div className="source whitespace-pre-line px-6 py-5">{body}</div>
    </div>
  );
}

function ClaimInspector({ c }: { c: Claim | null }) {
  if (!c) return <p className="m-0 text-small text-ink-500">Select an underlined statement to see what the extractor recorded: its type, subject, period, and every number with its unit and role.</p>;
  const scope = (c.scope ?? {}) as Record<string, string[]>;
  const scopeText = Object.entries(scope).filter(([, v]) => Array.isArray(v) && v.length).map(([k, v]) => `${k}: ${v.join(", ")}`).join("; ");
  const row = (label: string, value: ReactNode) => value ? <div className="contents"><dt className="text-ink-500">{label}</dt><dd className="m-0">{value}</dd></div> : null;
  return (
    <div className="flex flex-col gap-4">
      <p className="source-c m-0 border-l-2 border-v600 pl-3">{c.text}</p>
      <dl className="m-0 grid grid-cols-[96px_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[13px]">
        {row("Type", <>{CLAIM_TYPE[c.claim_type] ?? c.claim_type}{c.secondary_types.length > 0 && <span className="text-ink-500">, also {c.secondary_types.map((t) => (CLAIM_TYPE[t] ?? t).toLowerCase()).join(", ")}</span>}</>)}
        {row("Subject", c.subject)}
        {row("Kind", c.modality ? MODALITY[c.modality] ?? c.modality : null)}
        {row("Period", c.period ? (c.period.fiscal_year ? `FY${c.period.fiscal_year}` : c.period.end ? `as of ${longDate(c.period.end)}` : null) : null)}
        {row("Scope", scopeText || null)}
        {row("Confidence", typeof c.confidence === "number" ? `${Math.round((c.confidence as number) * 100)} of 100` : null)}
        {row("Characters", <span className="num">{int(c.start_offset)} to {int(c.end_offset)}</span>)}
      </dl>
      {c.numbers.length > 0 && (
        <div>
          <h3 className="mb-1.5 text-[13px] font-semibold">Numbers in the statement</h3>
          <table className="w-full border-collapse text-[12.5px]">
            <thead><tr className="text-left text-ink-500"><th className="py-1 font-medium">As written</th><th className="font-medium">Role</th><th className="font-medium">Basis</th><th className="text-right font-medium">Period</th></tr></thead>
            <tbody>
              {c.numbers.map((n, i) => (
                <tr key={i} className="border-t border-rule">
                  <td className="num py-1.5 font-semibold">{n.raw}</td>
                  <td>{String(n.role ?? "").replace(/_/g, " ")}</td>
                  <td>{BASIS[String(n.basis)] ?? String(n.basis ?? "")}</td>
                  <td className="text-right">{n.period?.fiscal_year ? `FY${n.period.fiscal_year}` : n.period?.end ? longDate(n.period.end) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Fold id="fields" title="Every recorded field" open={false}>
        <pre className="code m-0 max-h-[320px] overflow-auto whitespace-pre-wrap break-all text-[11.5px]">{JSON.stringify(Object.fromEntries(Object.entries(c).filter(([k]) => k !== "text")), null, 1)}</pre>
      </Fold>
    </div>
  );
}

function TableCard({ t }: { t: FinancialTable }) {
  // Columns are the distinct cell positions; each header is placed over the cells it labels.
  const cols = [...new Set(t.rows.flatMap((r) => r.cells.map((c) => c.col)))].sort((a, b) => a - b);
  const header = (col: number) => {
    const exact = t.column_headers.find((h) => h.col === col)?.text;
    if (exact) return exact;
    const cell = t.rows.flatMap((r) => r.cells).find((c) => c.col === col && c.header);
    return cell?.header ?? "";
  };
  const rowHead = t.column_headers.find((h) => h.col === 0)?.text;
  const scale = t.unit_text || (t.scale === 6 ? "in millions" : t.scale === 3 ? "in thousands" : t.scale === 9 ? "in billions" : null);
  return (
    <figure className="panel m-0 overflow-hidden">
      <figcaption className="flex flex-col gap-1 border-b border-rule px-5 py-3">
        <span className="min-w-0 text-[14px] font-semibold text-ink-950">{t.caption || `Table ${t.ordinal + 1}`}</span>
        <span className="text-small text-ink-500">{[scale, t.currency, `characters ${int(t.start_offset)} to ${int(t.end_offset)}`].filter(Boolean).join(", ")}</span>
      </figcaption>
      <div className="overflow-x-auto">
        <table className="ledger">
          <thead><tr><th>{rowHead ?? ""}</th>{cols.map((c) => <th key={c} className="r">{header(c)}</th>)}</tr></thead>
          <tbody>
            {t.rows.map((r) => (
              <tr key={r.row_index}>
                <td className="max-w-[360px]">{r.label}</td>
                {cols.map((c) => { const cell = r.cells.find((x) => x.col === c); return <td key={c} className="r whitespace-nowrap">{cell?.raw ?? ""}</td>; })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {t.footnotes.length > 0 && <ol className="m-0 list-none border-t border-rule px-5 py-2.5 text-small text-ink-600">{t.footnotes.map((f, i) => <li key={i}>{f}</li>)}</ol>}
    </figure>
  );
}

function TablesTab({ acc }: { acc: string }) {
  const [sp, setSp] = useSearchParams();
  const q = useTables(acc, 1);
  const items = q.data?.items ?? [];
  const selId = Number(sp.get("table")) || items[0]?.id;
  const sel = items.find((t) => t.id === selId) ?? items[0];
  if (q.isError) return <ErrorPanel error={q.error} />;
  if (q.isPending) return <SkeletonRows rows={6} />;
  if (!items.length) return <EmptyState text="No financial tables were found in this filing." />;
  return (
    <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <nav aria-label="Tables" className="panel max-h-[calc(100vh-220px)] overflow-y-auto">
        <p className="m-0 border-b border-rule px-4 py-2.5 text-small text-ink-600">{items.length} tables with at least two numeric rows{q.data && q.data.total > items.length ? `, first ${items.length} of ${q.data.total}` : ""}</p>
        <ol className="m-0 list-none p-1.5">
          {items.map((t) => (
            <li key={t.id}>
              <button
                onClick={() => setSp((x) => { x.set("table", String(t.id)); return x; }, { replace: true })}
                aria-current={t.id === sel?.id ? "true" : undefined}
                className={cx("flex w-full flex-col gap-0.5 rounded-[6px] px-2.5 py-2 text-left", t.id === sel?.id ? "bg-v100" : "hover:bg-paper-2")}
              >
                <span className={cx("line-clamp-2 text-[13px]", t.id === sel?.id ? "font-semibold text-ink-950" : "text-ink-800")}>{t.caption || `Table ${t.ordinal + 1}`}</span>
                <span className="text-micro text-ink-500">{t.rows.length} rows{t.rows[0] ? `, first: ${t.rows[0].label.slice(0, 40)}` : ""}</span>
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <div className="min-w-0">
        {sel && <TableCard t={sel} />}
        <p className="m-0 mt-2 text-small text-ink-500">Values are shown as written in the filing. The engine reads scale and currency from the caption and headers, and uses these rows to recognise a statement that moved from text into a table.</p>
      </div>
    </div>
  );
}

export function FilingPage() {
  const { accession = "" } = useParams();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "sections";
  const f = useFiling(accession);
  const sections = useSections(accession);
  const secId = Number(sp.get("section")) || sections.data?.items[0]?.id || null;
  const sec = sections.data?.items.find((s) => s.id === secId) ?? null;
  const [claim, setClaim] = useState<Claim | null>(null);
  const [concept, setConcept] = useState("");
  const [fp, setFp] = useState(1);
  const facts = useFacts(accession, { concept: concept || undefined, page: fp, page_size: 50 });

  if (f.isError) return <div className="p-8"><ErrorPanel error={f.error} onRetry={() => f.refetch()} what="This filing could not be loaded" /></div>;
  const d = f.data;
  const processed = d?.status === "processed";
  return (
    <>
      <PageHead
        crumbs={[{ label: "Filing library", to: "/filings" }, ...(d?.company ? [{ label: d.company.name, to: `/companies/${d.company.cik}` }] : []), { label: d?.fiscal_year ? `FY${d.fiscal_year} ${d.form}` : accession }]}
        title={d ? <span className="flex flex-wrap items-center gap-3">{d.company?.name}, FY{d.fiscal_year} <span className="text-[13px] font-normal"><FormTag form={d.form} /></span></span> : <Skeleton className="h-7 w-72" />}
        sub={d && (
          <span className="flex flex-wrap gap-x-6 gap-y-1">
            <span><span className="text-ink-500">Period ended</span> {longDate(d.report_date)}</span>
            <span><span className="text-ink-500">Filed</span> {longDate(d.filing_date)}</span>
            <span><span className="text-ink-500">Accession</span> <span className="code">{d.accession_number}</span></span>
            <ProcChip status={d.status} />
          </span>
        )}
        actions={d && <a className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-rule-strong bg-sheet px-3 text-[13px] text-ink-800 no-underline hover:border-ink-500" href={d.primary_document_url} target="_blank" rel="noreferrer noopener">Open on SEC <ExternalLink size={13} aria-hidden /></a>}
      />
      <div className="px-8 pb-12 max-md:px-4">
        {d && !processed ? <EmptyState text="This filing has not been processed yet. Fetch and process it from its company page." action={d.company && <Link to={`/companies/${d.company.cik}`}>Open {d.company.name}</Link>} /> : (
          <Tabs
            value={tab}
            onValueChange={(v) => setSp((x) => { x.set("tab", v); return x; }, { replace: true })}
            tabs={[
              { value: "sections", label: "Sections and statements", count: d?.counts?.claims },
              { value: "tables", label: "Financial tables", count: d?.counts?.tables },
              { value: "facts", label: "XBRL facts", count: d?.counts?.facts },
            ]}
          >
            <TabPanel value="sections" className="py-5">
              <div className="grid gap-4 lg:grid-cols-[250px_minmax(0,1fr)] xl:grid-cols-[250px_minmax(0,1fr)_330px]">
                <nav aria-label="Sections" className="panel max-h-[calc(100vh-220px)] overflow-y-auto">
                  {sections.isPending ? <SkeletonRows rows={8} cols={1} /> : (
                    <ol className="m-0 list-none p-1.5">
                      {sections.data?.items.map((s) => (
                        <li key={s.id}>
                          <button onClick={() => { setSp((x) => { x.set("section", String(s.id)); return x; }, { replace: true }); setClaim(null); }} aria-current={s.id === secId ? "true" : undefined} className={cx("grid w-full grid-cols-[minmax(0,1fr)_auto] gap-2 rounded-[6px] px-2.5 py-2 text-left text-[13px]", s.id === secId ? "bg-v100 font-semibold text-ink-950" : "text-ink-800 hover:bg-paper-2")}>
                            <span className="min-w-0 truncate">{s.title}</span>
                            <span className="num text-micro text-ink-500">{s.length < 1000 ? int(s.length) : `${(s.length / 1000).toFixed(1)}k`}</span>
                          </button>
                        </li>
                      ))}
                    </ol>
                  )}
                </nav>
                <div className="sheet max-h-[calc(100vh-220px)] min-h-[300px] overflow-y-auto">
                  {sec ? <SectionReader acc={accession} sectionId={sec.id} code={sec.item_code} onClaim={setClaim} selected={claim} /> : <p className="p-6 text-ink-500">Select a section.</p>}
                </div>
                <aside className="panel px-5 py-4 lg:col-span-2 xl:col-span-1 xl:max-h-[calc(100vh-220px)] xl:overflow-y-auto" aria-labelledby="ci-h">
                  <h2 id="ci-h" className="mb-3 text-[14px] font-semibold">Statement</h2>
                  <ClaimInspector c={claim} />
                </aside>
              </div>
            </TabPanel>
            <TabPanel value="tables" className="py-5"><TablesTab acc={accession} /></TabPanel>
            <TabPanel value="facts" className="py-5">
              <div className="mb-3 flex items-end gap-3">
                <label className="flex flex-col gap-1"><span className="label">Concept (exact XBRL name)</span><input className={cx(inputCls, "w-[320px]")} value={concept} onChange={(e) => { setConcept(e.target.value); setFp(1); }} placeholder="us-gaap:LongTermDebt" /></label>
              </div>
              {facts.isError ? <ErrorPanel error={facts.error} /> : facts.isPending ? <SkeletonRows rows={8} /> : (
                <div className="panel overflow-x-auto">
                  <table className="ledger">
                    <thead><tr><th>Concept</th><th>Period</th><th className="r">Value</th><th>Unit</th><th className="r">Decimals</th><th>Dimensions</th></tr></thead>
                    <tbody>
                      {facts.data.items.map((x) => (
                        <tr key={x.id}>
                          <td className="code">{x.concept}</td>
                          <td className="whitespace-nowrap text-small">{x.period_start ? `${longDate(x.period_start)} to ${longDate(x.period_end)}` : `as of ${longDate(x.period_end)}`}</td>
                          <td className="r font-semibold">{x.unit === "USD" ? money(x.value_float, "USD") : x.value_float?.toLocaleString("en-US") ?? x.value}</td>
                          <td className="text-small">{x.unit}</td>
                          <td className="r text-small">{x.decimals ?? "n/a"}</td>
                          <td className="code max-w-[280px] truncate text-small text-ink-600">{x.dims_key || "none"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <Pager page={facts.data} onPage={setFp} />
                </div>
              )}
            </TabPanel>
          </Tabs>
        )}
      </div>
    </>
  );
}
