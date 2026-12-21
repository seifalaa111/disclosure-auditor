import { ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useAllClaims, useCompanies, useFacts, useFiling, useFilings, useSections, useSectionText } from "../api/hooks";
import type { Claim, Page } from "../api/types";
import { PageHead } from "../components/Shell";
import { FormTag, ProcChip } from "../components/ui/badges";
import { EmptyState, ErrorPanel, Skeleton, SkeletonRows } from "../components/ui/feedback";
import { Button, Select, TabPanel, Tabs, cx, inputCls } from "../components/ui/primitives";
import { date, int, money } from "../lib/format";

export function Pager({ page, onPage }: { page?: Page<unknown>; onPage: (n: number) => void }) {
  if (!page || page.total === 0) return null;
  const first = (page.page - 1) * page.page_size + 1;
  const last = Math.min(page.total, page.page * page.page_size);
  return (
    <div className="flex items-center justify-end gap-3 border-t border-rule bg-paper-2 px-3 py-2 text-small text-ink-600">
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
      <PageHead title="Filings" sub="Every filing known from fetched company indexes, with its processing state." />
      <div className="px-6 py-5 max-md:px-4">
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <Select label="Company" value={p.cik ?? ""} onChange={(v) => set("cik", v)} options={(companies.data?.items ?? []).map((c) => ({ value: c.cik, label: c.name }))} />
          <Select label="Form" value={p.form ?? ""} onChange={(v) => set("form", v)} options={["10-K", "10-K/A", "10-Q", "8-K"].map((f) => ({ value: f, label: f }))} />
          <Select label="Processing" value={p.status ?? ""} onChange={(v) => set("status", v)} options={["discovered", "queued", "fetching", "fetched", "processing", "processed", "failed"].map((s) => ({ value: s, label: s === "discovered" ? "Not fetched" : s[0].toUpperCase() + s.slice(1) }))} />
        </div>
        {q.isError ? <ErrorPanel error={q.error} onRetry={() => q.refetch()} /> : q.isPending ? <SkeletonRows rows={10} /> : q.data.items.length === 0 ? <EmptyState text="No filings match." /> : (
          <div className="overflow-x-auto rounded-[2px] border border-rule">
            <table className="ledger">
              <thead><tr><th>Company</th><th>Form</th><th className="r">Fiscal year</th><th>Period</th><th>Filed</th><th>Accession</th><th>Processing</th></tr></thead>
              <tbody>
                {q.data.items.map((f) => (
                  <tr key={f.accession_number} data-link className="cursor-pointer" onClick={() => nav(`/filings/${f.accession_number}`)}>
                    <td className="whitespace-nowrap">{f.company?.name}</td>
                    <td><FormTag form={f.form} /></td>
                    <td className="r">{f.fiscal_year ?? "n/a"}</td>
                    <td className="num whitespace-nowrap text-small">{date(f.report_date)}</td>
                    <td className="num whitespace-nowrap text-small">{date(f.filing_date)}</td>
                    <td className="ident"><Link to={`/filings/${f.accession_number}`} onClick={(e) => e.stopPropagation()}>{f.accession_number}</Link></td>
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
  const body = useMemo(() => {
    if (!sec.data) return null;
    const s = sec.data;
    const cs = (claims.data?.items ?? []).filter((c) => c.start_offset >= s.start_offset && c.end_offset <= s.end_offset).sort((a, b) => a.start_offset - b.start_offset);
    const out: ReactNode[] = [];
    let at = 0;
    for (const c of cs) {
      const a = c.start_offset - s.start_offset, b = c.end_offset - s.start_offset;
      if (a < at) continue;
      out.push(s.text.slice(at, a));
      out.push(
        <span
          key={c.id}
          role="button"
          tabIndex={0}
          onClick={() => onClaim(c)}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onClaim(c)}
          className={cx("cursor-pointer underline decoration-1 underline-offset-[5px]", selected?.id === c.id ? "bg-v100 decoration-v600" : "decoration-rule-strong hover:decoration-v600")}
        >
          {s.text.slice(a, b)}
        </span>,
      );
      at = b;
    }
    out.push(s.text.slice(at));
    return out;
  }, [sec.data, claims.data, selected, onClaim]);
  const inSection = sec.data ? (claims.data?.items ?? []).filter((c) => c.start_offset >= sec.data.start_offset && c.end_offset <= sec.data.end_offset).length : 0;
  if (sec.isPending) return <div className="space-y-2 p-5"><Skeleton className="h-4" /><Skeleton className="h-4 w-5/6" /><Skeleton className="h-4 w-4/6" /></div>;
  if (sec.isError) return <ErrorPanel error={sec.error} />;
  return (
    <div>
      <p className="label m-0 border-b border-rule bg-paper-2 px-5 py-2">{claims.data ? `${inSection} claims in this section; underlined text is a claim, select one to inspect it` : "Loading claims"}</p>
      <div className="source whitespace-pre-line px-6 py-5">{body}</div>
    </div>
  );
}

function ClaimInspector({ c }: { c: Claim | null }) {
  if (!c) return <p className="m-0 text-small text-ink-500">Select an underlined statement to see every structured field the extractor recorded for it.</p>;
  const skip = new Set(["text", "text_hash", "numbers", "id", "company_id", "filing_id", "document_id", "section_id", "passage_id", "created_at"]);
  return (
    <div>
      <p className="source-c m-0 mb-3 border-l-2 border-rule-strong pl-2.5">{c.text}</p>
      <dl className="m-0 grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 text-small">
        {Object.entries(c).filter(([k, v]) => !skip.has(k) && v !== null && v !== "" && !(Array.isArray(v) && v.length === 0)).map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-ink-500">{k.replace(/_/g, " ")}</dt>
            <dd className="m-0 break-words">{typeof v === "object" ? <code className="ident block whitespace-pre-wrap break-all text-[11.5px]">{JSON.stringify(v, null, 1)}</code> : String(v)}</dd>
          </div>
        ))}
      </dl>
      {c.numbers.length > 0 && (
        <>
          <h4 className="mb-1 mt-3 text-h3 font-semibold">Numbers</h4>
          <table className="w-full border-collapse text-small">
            <thead><tr className="text-left text-ink-500"><th className="font-medium">As written</th><th className="font-medium">Basis</th><th className="font-medium">Role</th><th className="text-right font-medium">Period</th></tr></thead>
            <tbody>
              {c.numbers.map((n, i) => (
                <tr key={i} className="border-t border-rule"><td className="num py-1 font-semibold">{n.raw}</td><td>{n.basis}</td><td>{n.role}</td><td className="text-right">{n.period?.fiscal_year ? `FY${n.period.fiscal_year}` : n.period?.end ?? n.period?.kind ?? ""}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      )}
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

  if (f.isError) return <div className="p-6"><ErrorPanel error={f.error} onRetry={() => f.refetch()} what="This filing could not be loaded" /></div>;
  const d = f.data;
  return (
    <>
      <PageHead
        crumbs={[{ label: "Filings", to: "/filings" }, { label: accession }]}
        title={d ? <span className="flex items-center gap-2.5"><FormTag form={d.form} /> {d.company?.name} FY{d.fiscal_year}</span> : "Loading"}
        sub={d && (
          <dl className="m-0 flex flex-wrap gap-x-7 gap-y-1 text-[13px]">
            <div className="flex gap-2"><dt className="text-ink-500">Accession</dt><dd className="ident m-0">{d.accession_number}</dd></div>
            <div className="flex gap-2"><dt className="text-ink-500">Period ended</dt><dd className="num m-0">{date(d.report_date)}</dd></div>
            <div className="flex gap-2"><dt className="text-ink-500">Filed</dt><dd className="num m-0">{date(d.filing_date)}</dd></div>
            <div className="flex gap-2"><dt className="text-ink-500">Processing</dt><dd className="m-0"><ProcChip status={d.status} /></dd></div>
            {d.counts && <div className="flex gap-2"><dt className="text-ink-500">Extracted</dt><dd className="num m-0">{int(d.counts.sections)} sections, {int(d.counts.claims)} claims, {int(d.counts.tables)} tables, {int(d.counts.facts)} XBRL facts</dd></div>}
          </dl>
        )}
        actions={d && <a className="inline-flex h-8 items-center gap-1.5 rounded-[4px] border border-rule-strong bg-sheet px-3 text-[13px] text-ink-800 no-underline hover:border-ink-500" href={d.primary_document_url} target="_blank" rel="noreferrer noopener">Open on SEC <ExternalLink size={13} aria-hidden /></a>}
      />
      <div className="px-6 pt-3 max-md:px-4">
        <Tabs value={tab} onValueChange={(v) => setSp((x) => { x.set("tab", v); return x; }, { replace: true })} tabs={[{ value: "sections", label: "Sections and claims", count: d?.counts?.sections }, { value: "facts", label: "XBRL facts", count: d?.counts?.facts }]}>
          <TabPanel value="sections" className="py-4">
            {d && d.status !== "processed" ? <EmptyState text="This filing has not been processed yet. Fetch it from the company page." /> : (
              <div className="grid gap-4 lg:grid-cols-[260px_minmax(0,1fr)_320px]">
                <nav aria-label="Sections" className="max-h-[calc(100vh-240px)] overflow-y-auto rounded-[2px] border border-rule bg-sheet">
                  {sections.isPending ? <SkeletonRows rows={8} cols={1} /> : (
                    <ol className="m-0 list-none p-0">
                      {sections.data?.items.map((s) => (
                        <li key={s.id}>
                          <button onClick={() => { setSp((x) => { x.set("section", String(s.id)); return x; }, { replace: true }); setClaim(null); }} aria-current={s.id === secId} className={cx("grid w-full grid-cols-[1fr_auto] gap-2 border-b border-rule px-3 py-2 text-left text-[13px]", s.id === secId ? "bg-v100 font-semibold" : "hover:bg-paper-2")}>
                            <span className="min-w-0 truncate">{s.title}</span>
                            <span className="num text-micro text-ink-500">{s.length < 1000 ? int(s.length) : `${(s.length / 1000).toFixed(1)}k`}</span>
                          </button>
                        </li>
                      ))}
                    </ol>
                  )}
                </nav>
                <div className="sheet min-h-[300px] max-h-[calc(100vh-240px)] overflow-y-auto">
                  {sec ? <SectionReader acc={accession} sectionId={sec.id} code={sec.item_code} onClaim={setClaim} selected={claim} /> : <p className="p-5 text-ink-500">Select a section.</p>}
                </div>
                <aside className="rounded-[6px] border border-rule bg-paper-2 px-4 py-3 lg:max-h-[calc(100vh-240px)] lg:overflow-y-auto" aria-label="Claim inspector">
                  <h2 className="mb-2 text-h3 font-semibold">Claim inspector</h2>
                  <ClaimInspector c={claim} />
                </aside>
              </div>
            )}
          </TabPanel>
          <TabPanel value="facts" className="py-4">
            <div className="mb-3 flex items-end gap-3">
              <label className="flex flex-col gap-1"><span className="label">Concept (exact XBRL name)</span><input className={inputCls} value={concept} onChange={(e) => { setConcept(e.target.value); setFp(1); }} placeholder="us-gaap:LongTermDebt" /></label>
            </div>
            {facts.isError ? <ErrorPanel error={facts.error} /> : facts.isPending ? <SkeletonRows rows={8} /> : (
              <div className="overflow-x-auto rounded-[2px] border border-rule">
                <table className="ledger">
                  <thead><tr><th>Concept</th><th>Period</th><th className="r">Value</th><th>Unit</th><th className="r">Decimals</th><th>Source</th><th>Dimensions</th></tr></thead>
                  <tbody>
                    {facts.data.items.map((x) => (
                      <tr key={x.id}>
                        <td className="ident">{x.concept}</td>
                        <td className="num whitespace-nowrap text-small">{x.period_start ? `${date(x.period_start)} to ` : "as of "}{date(x.period_end)}</td>
                        <td className="r font-semibold">{x.unit === "USD" ? money(x.value_float, "USD") : x.value_float?.toLocaleString() ?? x.value}</td>
                        <td className="text-small">{x.unit}</td>
                        <td className="r text-small">{x.decimals ?? "n/a"}</td>
                        <td className="text-small">{x.source === "inline" ? "Inline XBRL" : x.source}</td>
                        <td className="ident max-w-[260px] truncate text-small text-ink-600">{x.dims_key || "none"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <Pager page={facts.data} onPage={setFp} />
              </div>
            )}
          </TabPanel>
        </Tabs>
      </div>
    </>
  );
}
