import { ChevronDown, ChevronUp, ExternalLink, SearchX, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useSection } from "../api/hooks";
import type { Claim, Evidence, Filing } from "../api/types";
import { date } from "../lib/format";
import { basisLabel } from "../lib/labels";
import { Tip, cx } from "./ui/primitives";

/** Text-fragment link to the passage in the original SEC document (opens at the sentence where the browser supports it). */
export function sourceLink(e: Evidence): string | null {
  if (!e.source_url) return null;
  const words = e.quote.split(/\s*\|\s*/)[0].replace(/\s+/g, " ").trim().split(" ").slice(0, 8).join(" ");
  return words.length > 12 ? `${e.source_url}#:~:text=${encodeURIComponent(words)}` : e.source_url;
}

interface Span { start: number; end: number; title?: string }

/** Render a quote with number spans underlined. Spans are absolute document offsets; the quote starts at `base`. */
export function Marked({ text, base, spans }: { text: string; base: number; spans: Span[] }) {
  const rel = spans
    .map((s) => ({ ...s, start: s.start - base, end: s.end - base }))
    .filter((s) => s.start >= 0 && s.end <= text.length && s.end > s.start)
    .sort((a, b) => a.start - b.start);
  const out: ReactNode[] = [];
  let at = 0;
  rel.forEach((s, i) => {
    if (s.start < at) return;
    out.push(text.slice(at, s.start));
    out.push(<span key={i} className="mark-num" title={s.title}>{text.slice(s.start, s.end)}</span>);
    at = s.end;
  });
  out.push(text.slice(at));
  return <>{out}</>;
}

/** Table rows come from the parser as "label | value | value"; show them as a ruled row, still in the company's type. */
export function QuoteBody({ e, spans, mark = true }: { e: Evidence; spans: Span[]; mark?: boolean }) {
  if (e.quote.includes(" | ")) {
    const cells = e.quote.split(" | ");
    let off = e.start_offset;
    return (
      <table className="w-full border-collapse font-serif text-[15px] leading-6">
        <tbody>
          <tr className={mark ? "bg-hl" : undefined}>
            {cells.map((c, i) => {
              const base = off;
              off += c.length + 3;
              return (
                <td key={i} className={cx("border-y border-rule px-2 py-1", i > 0 && "num text-right")}>
                  <Marked text={c} base={base} spans={spans} />
                </td>
              );
            })}
          </tr>
        </tbody>
      </table>
    );
  }
  return (
    <span className={mark ? "mark-hl" : undefined}>
      <Marked text={e.quote} base={e.start_offset} spans={spans} />
    </span>
  );
}

function contextBlock(t: string, isTable: boolean): ReactNode {
  const lines = t.split("\n").filter((l) => l.trim());
  if (!isTable || !lines.some((l) => l.includes(" | "))) return <p className="ctx whitespace-pre-line">{t.trim()}</p>;
  return (
    <table className="w-full border-collapse font-serif text-[14px] leading-[22px] text-ink-600">
      <tbody>
        {lines.map((l, i) => (
          <tr key={i}>
            {l.split(" | ").map((c, j) => <td key={j} className={cx("border-b border-rule px-2 py-0.5", j > 0 && "num text-right")}>{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SheetHead({ e, filing, side, note }: { e: Evidence; filing?: Filing; side: string; note?: ReactNode }) {
  const sec = useSection(e.section_id ?? null);
  const link = sourceLink(e);
  return (
    <header className="flex items-start justify-between gap-3 border-b border-rule px-5 py-3">
      <div className="min-w-0">
        <h3 className="text-[15px] font-semibold leading-5 text-ink-950">
          <span className="sr-only">{side}: </span>FY{e.fiscal_year} {e.form ?? "10-K"}
          <span className="ml-2 font-normal text-ink-600">{sec.data?.title ?? e.label.replace(/^.*?,\s*/, "")}</span>
        </h3>
        <p className="mt-0.5 text-small text-ink-500">
          Filed {date(filing?.filing_date)}{filing?.report_date ? `, period ended ${date(filing.report_date)}` : ""}. <span className="code">{e.accession_number}</span>
        </p>
        {note && <p className="mt-1.5 text-small text-ink-600">{note}</p>}
      </div>
      {link && (
        <Tip content="Opens the filing on sec.gov at this passage, where the browser supports text fragments">
          <a href={link} target="_blank" rel="noreferrer noopener" className="inline-flex shrink-0 items-center gap-1 rounded-[6px] border border-rule-strong bg-sheet px-2 py-1 text-small text-ink-800 no-underline hover:border-ink-500">
            SEC source <ExternalLink size={12} strokeWidth={1.75} aria-hidden />
          </a>
        </Tip>
      )}
    </header>
  );
}

function SheetBody({ e, spans, mark = true }: { e: Evidence; spans: Span[]; mark?: boolean }) {
  const [before, setBefore] = useState(false);
  const [after, setAfter] = useState(false);
  const isTable = e.quote.includes(" | ");
  return (
    <div className={cx("px-6 py-5 max-md:px-4", isTable ? "source-c" : "source")}>
      {e.context_before && (
        before ? (
          <div className="mb-3">
            {contextBlock(e.context_before, isTable)}
            <button className="mt-1 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setBefore(false)}><ChevronUp size={12} aria-hidden /> Hide preceding text</button>
          </div>
        ) : (
          <button className="mb-2 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setBefore(true)}>
            <ChevronDown size={12} aria-hidden /> Show preceding text
          </button>
        )
      )}
      <QuoteBody e={e} spans={spans} mark={mark} />
      {e.context_after && (
        after ? (
          <div className="mt-3">
            {contextBlock(e.context_after, isTable)}
            <button className="mt-1 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setAfter(false)}><ChevronUp size={12} aria-hidden /> Hide following text</button>
          </div>
        ) : (
          <button className="mt-2 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setAfter(true)}>
            <ChevronDown size={12} aria-hidden /> Show following text
          </button>
        )
      )}
    </div>
  );
}

function Verified({ e }: { e: Evidence }) {
  return (
    <footer className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-rule px-5 py-2 text-small">
      {e.verified && e.reverified_now !== false ? (
        <Tip content="The quote was found verbatim at these character offsets in the stored filing text, when the finding was made and again just now.">
          <span tabIndex={0} className="inline-flex items-center gap-1.5 text-ok"><ShieldCheck size={14} strokeWidth={1.75} aria-hidden /> Quote verified against the filing text</span>
        </Tip>
      ) : (
        <span className="inline-flex items-center gap-1.5 text-err"><ShieldAlert size={14} strokeWidth={1.75} aria-hidden /> Quote could not be re-verified; treat with caution</span>
      )}
      <span className="num ml-auto text-ink-500">characters {e.start_offset.toLocaleString()} to {e.end_offset.toLocaleString()}</span>
    </footer>
  );
}

/** One side of the comparison: the company's own words, verbatim, with the figures that were compared underlined. */
export function EvidenceSheet({ e, filing, claim, side }: { e: Evidence; filing?: Filing; claim?: Claim | null; side: "Earlier filing" | "Later filing" }) {
  const spans: Span[] = [
    ...e.highlights.map((h) => ({ start: h.start, end: h.end, title: h.concept ? `XBRL ${h.concept}` : h.kind })),
    ...((claim && claim.numbers) || []).map((n) => ({ start: n.start, end: n.end, title: `${n.basis !== "unspecified" ? basisLabel(n.basis).toLowerCase() + ", " : ""}${n.role}` })),
  ];
  return (
    <article className="sheet flex flex-col" aria-label={`${side}, FY${e.fiscal_year}`}>
      <SheetHead e={e} filing={filing} side={side} />
      <div className="flex-1"><SheetBody e={e} spans={spans} /></div>
      <Verified e={e} />
    </article>
  );
}

/**
 * The side where the statement is missing. Shows what the filing-wide search found closest, so the analyst can judge the
 * absence rather than trust it; a statement below the match threshold is not the same statement.
 */
export function AbsentSheet({ context, filing, year, form, score, earlierSide }: {
  context?: Evidence; filing?: Filing; year: number | null; form: string; score?: number; earlierSide: boolean;
}) {
  const what = earlierSide ? `No matching statement in the FY${year} ${form}.` : `The FY${year} ${form} had no matching statement; this is new.`;
  if (!context) {
    return (
      <article className="sheet flex flex-col border-dashed bg-paper-2" aria-label={`FY${year}: no matching statement`}>
        <div className="flex flex-1 flex-col items-start gap-2 px-6 py-6">
          <SearchX size={18} strokeWidth={1.75} className="text-ink-500" aria-hidden />
          <p className="text-[15px] font-semibold text-ink-950">{what}</p>
          <p className="text-small text-ink-600">The topic search and a filing-wide search returned nothing close enough to show.</p>
        </div>
      </article>
    );
  }
  return (
    <article className="sheet flex flex-col border-dashed" aria-label={`FY${year}: closest statement found`}>
      <SheetHead
        e={context}
        filing={filing}
        side="Closest statement found"
        note={<><span className="font-semibold text-ink-950">{what}</span> The closest statement the search found is shown below{score !== undefined ? <>, match score <span className="num">{score.toFixed(2)}</span>, below the match threshold</> : ""}. It was not treated as the same statement.</>}
      />
      <div className="flex-1 opacity-90"><SheetBody e={context} spans={[]} mark={false} /></div>
      <Verified e={context} />
    </article>
  );
}

// ---- Word-level blackline of two matched sentences ----
function tokens(s: string) {
  return s.split(/(\s+)/).filter((t) => t.length);
}

export function blackline(a: string, b: string): ReactNode[] | null {
  const x = tokens(a), y = tokens(b);
  if (x.length * y.length > 250_000) return null;
  const n = x.length, m = y.length;
  const dp: Uint16Array[] = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = x[i] === y[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out: ReactNode[] = [];
  let i = 0, j = 0, k = 0;
  const push = (kind: "eq" | "del" | "ins", t: string) => {
    out.push(kind === "eq" ? <span key={k++}>{t}</span> : kind === "del" ? <del key={k++}>{t}</del> : <ins key={k++}>{t}</ins>);
  };
  while (i < n && j < m) {
    if (x[i] === y[j]) { push("eq", x[i]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { push("del", x[i]); i++; }
    else { push("ins", y[j]); j++; }
  }
  while (i < n) push("del", x[i++]);
  while (j < m) push("ins", y[j++]);
  // A hair space between a deletion and an insertion that touch, so "30, 2023" and "28, 2024" do not run together.
  const spaced: ReactNode[] = [];
  out.forEach((node, idx) => {
    spaced.push(node);
    const cur = (node as { type?: string }).type, nxt = (out[idx + 1] as { type?: string } | undefined)?.type;
    if (cur === "del" && nxt === "ins") spaced.push(<span key={`h${idx}`}>{"\u200a"}</span>);
  });
  return spaced;
}
