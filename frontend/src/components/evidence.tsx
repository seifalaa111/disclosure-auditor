import { ChevronDown, ExternalLink, ShieldCheck, ShieldAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useSection } from "../api/hooks";
import type { Claim, Evidence, Filing } from "../api/types";
import { date, fy } from "../lib/format";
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
function QuoteBody({ e, spans }: { e: Evidence; spans: Span[] }) {
  if (e.quote.includes(" | ")) {
    const cells = e.quote.split(" | ");
    let off = e.start_offset;
    return (
      <table className="w-full border-collapse font-serif text-[15px] leading-6">
        <tbody>
          <tr className="bg-hl">
            {cells.map((c, i) => {
              const base = off;
              off += c.length + 3;
              return (
                <td key={i} className={cx("border-y border-rule px-2 py-1", i > 0 && "text-right num")}>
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
    <span className="mark-hl">
      <Marked text={e.quote} base={e.start_offset} spans={spans} />
    </span>
  );
}

function tableContext(t: string): ReactNode {
  const lines = t.split("\n").filter((l) => l.trim());
  if (!lines.some((l) => l.includes(" | "))) return <p className="ctx m-0 whitespace-pre-line">{t.trim()}</p>;
  return (
    <table className="w-full border-collapse font-serif text-[14px] leading-[22px] text-ink-600">
      <tbody>
        {lines.map((l, i) => (
          <tr key={i}>
            {l.split(" | ").map((c, j) => <td key={j} className={cx("border-b border-rule px-2 py-0.5", j > 0 && "text-right num")}>{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function EvidenceSheet({ e, filing, claim, side }: { e: Evidence | undefined; filing?: Filing; claim?: Claim | null; side: "Earlier" | "Later" }) {
  const [before, setBefore] = useState(false);
  const [after, setAfter] = useState(false);
  const sec = useSection(e?.section_id ?? null);
  if (!e) {
    return (
      <div className="sheet px-5 py-6">
        <p className="label m-0">{side} filing</p>
        <p className="m-0 mt-2 text-ink-600">No passage on this side. {side === "Earlier" ? "The statement appears only in the later filing (a new disclosure)." : "No counterpart was found in the later filing."}</p>
      </div>
    );
  }
  const spans: Span[] = [
    ...e.highlights.map((h) => ({ start: h.start, end: h.end, title: h.concept ? `XBRL ${h.concept}` : h.kind })),
    ...((claim && claim.numbers) || []).map((n) => ({ start: n.start, end: n.end, title: `${n.basis !== "unspecified" ? n.basis + ", " : ""}${n.role}` })),
  ];
  const link = sourceLink(e);
  const isTable = e.quote.includes(" | ");
  return (
    <article className="sheet" aria-label={`${side} filing passage`}>
      <header className="border-b border-rule bg-paper-2 px-4 py-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="label m-0">{side} filing</p>
            <h3 className="text-[14.5px] font-semibold leading-5">{e.form ?? "10-K"} {fy(e.fiscal_year)}</h3>
          </div>
          {link && (
            <a href={link} target="_blank" rel="noreferrer noopener" className="inline-flex shrink-0 items-center gap-1 rounded-[4px] border border-rule-strong bg-sheet px-2 py-0.5 text-small text-ink-800 no-underline hover:border-ink-500">
              SEC source <ExternalLink size={12} strokeWidth={1.75} aria-hidden />
            </a>
          )}
        </div>
        <dl className="m-0 mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-small">
          <dt className="text-ink-500">Section</dt>
          <dd className="m-0 truncate text-ink-800">{sec.data?.title ?? e.label.replace(/^.*?,\s*/, "")}</dd>
          <dt className="text-ink-500">Filed</dt>
          <dd className="m-0 num text-ink-800">{date(filing?.filing_date)}{filing?.report_date ? `, period ended ${date(filing.report_date)}` : ""}</dd>
          <dt className="text-ink-500">Accession</dt>
          <dd className="m-0 ident text-ink-600">{e.accession_number}</dd>
        </dl>
      </header>
      <div className={cx("px-5 py-4", isTable ? "source-c" : "source")}>
        {e.context_before && (
          before ? <div className="mb-3">{isTable ? tableContext(e.context_before) : <p className="ctx m-0 whitespace-pre-line">{e.context_before.trim()}</p>}</div> : (
            <button className="mb-2 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setBefore(true)}>
              <ChevronDown size={12} aria-hidden /> Show preceding text
            </button>
          )
        )}
        <QuoteBody e={e} spans={spans} />
        {e.context_after && (
          after ? <div className="mt-3">{isTable ? tableContext(e.context_after) : <p className="ctx m-0 whitespace-pre-line">{e.context_after.trim()}</p>}</div> : (
            <button className="mt-2 flex items-center gap-1 font-sans text-small text-ink-500 hover:text-v700" onClick={() => setAfter(true)}>
              <ChevronDown size={12} aria-hidden /> Show following text
            </button>
          )
        )}
      </div>
      <footer className="flex items-center gap-1.5 border-t border-rule px-4 py-2 text-small">
        {e.verified && e.reverified_now !== false ? (
          <Tip content="The quote was found verbatim at these character offsets in the stored filing text, when the finding was made and again just now.">
            <span tabIndex={0} className="inline-flex items-center gap-1.5 text-ok"><ShieldCheck size={14} strokeWidth={1.75} aria-hidden /> Quote verified against the filing text</span>
          </Tip>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-err"><ShieldAlert size={14} strokeWidth={1.75} aria-hidden /> Quote could not be re-verified; treat with caution</span>
        )}
        <span className="ml-auto ident text-ink-500">chars {e.start_offset.toLocaleString()} to {e.end_offset.toLocaleString()}</span>
      </footer>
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
