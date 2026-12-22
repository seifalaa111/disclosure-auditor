import { Bot, ChevronLeft, ChevronRight, History, MessageSquarePlus, RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { useAiStatus, useExplain, useReview, useReviews, useUndoDecision } from "../api/hooks";
import type { Evidence, FindingDetail, FindingSummary, LlmResult, ReviewEvent, ReviewStatus } from "../api/types";
import { dateTime } from "../lib/format";
import { DECISIONS, STATUS } from "../lib/labels";
import { StatusChip, StatusIcon } from "./ui/badges";
import { ErrorPanel, errorText, useToast } from "./ui/feedback";
import { Button, Tip, cx } from "./ui/primitives";

function isTyping(t: EventTarget | null) {
  const el = t as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
}

const SHORT: Record<ReviewStatus, string> = {
  unreviewed: "Unreviewed",
  confirmed: "Confirm",
  rejected: "Reject",
  legitimate_change: "Legitimate change",
  not_comparable: "Not comparable",
  needs_investigation: "Needs investigation",
};

/** Decide, note and undo one finding. Every decision sends the status it expects to replace, so a concurrent change is a conflict, not an overwrite. */
function useDecision(finding: FindingSummary, onDecided?: (s: ReviewStatus) => void) {
  const review = useReview();
  const hist = useReviews(finding.id);
  const undo = useUndoDecision();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [stamp, setStamp] = useState(0);
  const status = finding.status;

  const decide = (s: ReviewStatus) => {
    if (review.isPending || s === status) return;
    setErr(null);
    const n = note.trim() || undefined;
    review.mutate(
      { findingId: finding.id, action: "status", new_status: s, expected_status: status, note: n },
      {
        onSuccess: (r) => {
          setNote("");
          setStamp((x) => x + 1);
          const moved = r.resolved_to_latest_run ? " (applied to the latest run's finding)" : "";
          toast({
            text: `${finding.display_id} ${STATUS[s].done.toLowerCase()}${moved}.`,
            action: {
              label: "Undo",
              run: () =>
                undo(r.finding.id, r.finding.status).then(
                  (u) => toast({ text: `Decision undone: back to ${STATUS[u.finding.status].label.toLowerCase()}. The history keeps both events.` }),
                  (e) => toast({ text: `Undo failed: ${errorText(e)}`, tone: "error" }),
                ),
            },
          });
          onDecided?.(s);
        },
        onError: (e) => setErr(e),
      },
    );
  };

  const comment = () => {
    const n = note.trim();
    if (!n || review.isPending) return;
    review.mutate({ findingId: finding.id, action: "comment", note: n }, { onSuccess: () => { setNote(""); toast({ text: "Note added to the history." }); }, onError: setErr });
  };

  // Decisions form a stack: an undo pops the latest one. Offer undo only while an analyst decision is left to revert.
  const lastDecision = (hist.data?.items ?? []).reduce<ReviewEvent[]>((st, e) => {
    if (e.is_system) return st;
    if (e.action === "status") return [...st, e];
    if (e.action === "undo") return st.slice(0, -1);
    return st;
  }, []).at(-1);

  const undoLast = () =>
    review.mutate({ findingId: finding.id, action: "undo", expected_status: status }, {
      onSuccess: () => toast({ text: "Last decision undone. The history keeps both events." }),
      onError: setErr,
    });

  return { review, hist, note, setNote, err, setErr, stamp, status, decide, comment, lastDecision, undoLast };
}

/**
 * The decision bar: pinned to the bottom of the evidence, so a decision is always one key away.
 * Keys: C R L N I decide, M writes a note, [ and ] move between findings (handled by the page).
 */
export function DecisionBar({ finding, keys = true, onDecided, nav }: {
  finding: FindingSummary;
  keys?: boolean;
  onDecided?: (s: ReviewStatus) => void;
  nav?: { prev?: () => void; next?: () => void; position?: string };
}) {
  const d = useDecision(finding, onDecided);
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const openNote = () => { setNoteOpen(true); requestAnimationFrame(() => noteRef.current?.focus()); };

  useEffect(() => {
    if (!keys) return;
    const h = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toUpperCase();
      const s = DECISIONS.find((x) => STATUS[x].key === k);
      if (s && s !== d.status) { e.preventDefault(); d.decide(s); }
      else if (k === "M") { e.preventDefault(); openNote(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  const conflict = d.err instanceof ApiError && d.err.status === 409;
  return (
    <section aria-label={`Decision on ${finding.display_id}`} className="sticky bottom-0 z-20 border-t border-rule-strong bg-sheet shadow-[0_-8px_20px_-14px_rgba(11,24,40,.35)]">
      {d.err !== null && (
        <div className="border-b border-rule px-8 py-2 max-md:px-4">
          <ErrorPanel error={d.err} what={conflict ? "Someone else changed this finding; reload its history and decide again" : "The decision was not saved"} onRetry={conflict ? () => { d.setErr(null); d.hist.refetch(); } : undefined} />
        </div>
      )}
      {noteOpen && (
        <div className="flex items-start gap-3 border-b border-rule px-8 py-2.5 max-md:flex-col max-md:px-4">
          <label htmlFor={`note-${finding.id}`} className="sr-only">Note, saved with the next decision or on its own</label>
          <textarea
            id={`note-${finding.id}`}
            ref={noteRef}
            value={d.note}
            onChange={(e) => d.setNote(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Escape") { (e.target as HTMLTextAreaElement).blur(); if (!d.note.trim()) setNoteOpen(false); } }}
            maxLength={4000}
            rows={2}
            placeholder="What you checked and why you decided. Saved with the next decision, or add it on its own."
            className="min-h-[52px] w-full flex-1 resize-y rounded-[6px] border border-rule-strong bg-sheet px-3 py-2 text-[13.5px] placeholder:text-ink-500 focus:border-v600 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-v600"
          />
          <div className="flex gap-1.5 md:flex-col">
            <Button size="sm" onClick={d.comment} disabled={!d.note.trim()} icon={<MessageSquarePlus size={14} strokeWidth={1.75} />}>Add note only</Button>
            <Button size="sm" variant="ghost" onClick={() => { setNoteOpen(false); d.setNote(""); }}>Discard</Button>
          </div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-8 py-2.5 max-md:gap-2 max-md:px-4">
        <div className="flex min-w-0 flex-1 items-center gap-2.5 max-md:w-full xl:flex-none">
          <span className="ident whitespace-nowrap text-ink-500">{finding.display_id}</span>
          <span key={d.stamp}><StatusChip status={d.status} animate={d.stamp > 0} /></span>
          {d.lastDecision && (
            <Tip content="Revert the latest decision. Both events stay in the history.">
              <button onClick={d.undoLast} disabled={d.review.isPending} className="inline-flex items-center gap-1 text-small text-ink-600 hover:text-ink-950 disabled:opacity-50">
                <RotateCcw size={13} strokeWidth={1.75} aria-hidden /> Undo
              </button>
            </Tip>
          )}
          {nav && (
            <span className="ml-auto flex items-center gap-1 md:hidden">
              <Button size="sm" variant="ghost" aria-label="Previous finding" disabled={!nav.prev} onClick={nav.prev}><ChevronLeft size={15} /></Button>
              {nav.position && <span className="num whitespace-nowrap text-small text-ink-500">{nav.position}</span>}
              <Button size="sm" variant="ghost" aria-label="Next finding" disabled={!nav.next} onClick={nav.next}><ChevronRight size={15} /></Button>
            </span>
          )}
        </div>
        <div role="group" aria-label="Decision" className="order-last flex w-full flex-wrap items-center gap-1.5 xl:order-none xl:w-auto xl:flex-1 xl:justify-center max-md:-mx-4 max-md:w-[calc(100%+32px)] max-md:flex-nowrap max-md:overflow-x-auto max-md:px-4 max-md:pb-0.5">
          {DECISIONS.map((s) => {
            const on = s === d.status;
            return (
              <button
                key={s}
                onClick={() => d.decide(s)}
                disabled={on || d.review.isPending}
                aria-pressed={on}
                aria-keyshortcuts={keys ? STATUS[s].key : undefined}
                className={cx(
                  "inline-flex h-9 shrink-0 items-center gap-2 rounded-[6px] border px-3 text-[13px] transition-colors duration-[120ms]",
                  on ? "border-ink-950 bg-ink-950 font-semibold text-white" : "border-rule-strong bg-sheet text-ink-800 hover:border-ink-600 hover:text-ink-950 disabled:opacity-55",
                )}
              >
                <span style={{ color: on ? "#fff" : STATUS[s].color }}><StatusIcon status={s} size={14} /></span>
                {SHORT[s]}
                {keys && <kbd className={cx("max-xl:hidden", on && "border-white/30 bg-transparent text-white/70")}>{STATUS[s].key}</kbd>}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2 max-md:hidden">
          <Button variant={noteOpen || d.note ? "secondary" : "ghost"} onClick={openNote} icon={<MessageSquarePlus size={14} strokeWidth={1.75} />}>
            Note{keys && <kbd className="ml-1">M</kbd>}
          </Button>
          {nav && (
            <span className="flex items-center gap-1 border-l border-rule pl-2">
              <Tip content="Previous finding ( [ )"><Button variant="ghost" aria-label="Previous finding" disabled={!nav.prev} onClick={nav.prev}><ChevronLeft size={16} /></Button></Tip>
              {nav.position && <span className="num min-w-[52px] text-center text-small text-ink-500">{nav.position}</span>}
              <Tip content="Next finding ( ] )"><Button variant="ghost" aria-label="Next finding" disabled={!nav.next} onClick={nav.next}><ChevronRight size={16} /></Button></Tip>
            </span>
          )}
        </div>
        {!noteOpen && <button className="text-small text-v700 md:hidden" onClick={openNote}>Add a note</button>}
      </div>
    </section>
  );
}

function eventText(e: ReviewEvent): string {
  const l = (s: string | null) => STATUS[s as ReviewStatus]?.label ?? s ?? "";
  if (e.action === "carry_over") return `Carried over from the previous run: ${l(e.new_status).toLowerCase()}`;
  if (e.action === "comment") return "Note";
  if (e.action === "undo") return `Undid a decision, back to ${l(e.new_status).toLowerCase()}`;
  return `${l(e.previous_status)} to ${l(e.new_status).toLowerCase()}`;
}

export function ReviewHistory({ findingId }: { findingId: number }) {
  const hist = useReviews(findingId);
  const events = hist.data?.items;
  return (
    <section aria-labelledby={`hist-${findingId}`}>
      <h3 id={`hist-${findingId}`} className="mb-2 flex items-center gap-1.5 text-[14px] font-semibold"><History size={14} strokeWidth={1.75} className="text-ink-500" aria-hidden /> Review history</h3>
      {!events ? null : events.length === 0 ? (
        <p className="text-small text-ink-500">No decisions yet. The finding stays unreviewed until an analyst acts.</p>
      ) : (
        <ol className="m-0 ml-1 list-none border-l border-rule-strong p-0 pl-4">
          {[...events].reverse().map((e) => (
            <li key={e.id} className="relative pb-3 text-small last:pb-0">
              <span className={cx("absolute -left-[21.5px] top-1 h-2.5 w-2.5 rounded-full border-2 border-paper", e.is_system ? "bg-ink-300" : "bg-ink-800")} aria-hidden />
              <p className="flex flex-wrap items-baseline gap-x-2">
                <span className={cx("font-semibold", e.is_system ? "text-ink-500" : "text-ink-950")}>{e.is_system ? "System" : e.actor === "analyst" ? "Analyst" : e.actor}</span>
                <span className="text-ink-600">{eventText(e)}</span>
                <span className="num ml-auto text-micro text-ink-500">{dateTime(e.created_at)}</span>
              </p>
              {e.note && <p className={cx("mt-1", e.is_system ? "text-ink-500" : "rounded-[4px] bg-sheet px-2.5 py-1.5 text-ink-950")}>{e.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

const PROVIDER_NAME: Record<string, string> = { gemini: "Google Gemini", groq: "Groq", openrouter: "OpenRouter", mistral: "Mistral", ollama: "Ollama", anthropic: "Anthropic" };

// ---- Advisory AI explanation: clearly labelled, never replaces the rules-based reading ----
function evidenceFor(id: string, ev: Evidence[]): Evidence | undefined {
  const n = Number(id.replace(/^E/, ""));
  return Number.isFinite(n) ? ev[n - 1] : undefined;
}

export function AiPanel({ finding, evidence }: { finding: FindingDetail; evidence: Evidence[] }) {
  const ai = useAiStatus();
  const explain = useExplain();
  const llm: LlmResult | null = explain.data?.llm ?? finding.llm;
  const off = ai.data?.provider === "none";
  const unavailable = ai.data && !ai.data.available;
  const name = (p?: string | null) => PROVIDER_NAME[p ?? ""] ?? p;

  const run = (refresh = false) => explain.mutate({ findingId: finding.id, refresh });

  return (
    <section aria-labelledby={`ai-${finding.id}`} className="rounded-[8px] border border-dashed border-rule-strong px-4 py-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`ai-${finding.id}`} className="flex items-center gap-1.5 whitespace-nowrap text-[14px] font-semibold">
          <Sparkles size={14} strokeWidth={1.75} className="text-ink-500" aria-hidden /> AI explanation
          <span className="rounded-full border border-rule-strong px-1.5 text-micro font-medium text-ink-500">Advisory</span>
        </h3>
        {!off && !unavailable && (
          <Button size="sm" variant={llm?.status === "ok" ? "ghost" : "secondary"} loading={explain.isPending} loadingText="Drafting" onClick={() => run(llm?.status === "ok")}>
            {llm?.status === "ok" ? "Redraft" : llm ? "Try again" : "Draft explanation"}
          </Button>
        )}
      </div>

      {ai.isPending ? null : off ? (
        <p className="mt-1.5 text-small text-ink-600">AI explanations are off. The rules-based reading is complete on its own; a provider can be chosen in Settings.</p>
      ) : unavailable ? (
        <p className="mt-1.5 text-small text-ink-600"><span className="font-semibold text-warn">AI unavailable.</span> {ai.data?.reason ? `${ai.data.reason.replace(/\.?$/, ".")} ` : ""}The rules-based reading is unaffected.</p>
      ) : explain.isError ? (
        <div className="mt-2"><ErrorPanel error={explain.error} what="No AI explanation was produced" onRetry={() => run()} /></div>
      ) : explain.isPending ? (
        <p className="mt-1.5 text-small text-ink-600">Asking {name(ai.data?.provider)}{ai.data?.fallback_available ? `, then ${name(ai.data.fallback_provider)} if it is busy` : ""}. This can take up to {Math.round(ai.data?.deadline_s ?? 45)} seconds.</p>
      ) : !llm ? (
        <p className="mt-1.5 text-small text-ink-600">Optional. A language model drafts a plain-language summary from the verified passages. Every quote it uses is checked against the filing, and it cannot change the category or the review status.</p>
      ) : llm.status === "ok" ? (
        <div className="mt-2">
          <p className="text-[13.5px] leading-[21px] text-ink-950">{llm.summary}</p>
          {llm.quotes && llm.quotes.length > 0 && (
            <ul className="m-0 mt-2.5 list-none space-y-2 p-0">
              {llm.quotes.map((q, i) => {
                const ev = evidenceFor(q.evidence_id, evidence);
                return (
                  <li key={i} className="border-l-2 border-rule-strong pl-3">
                    <q className="quote block text-[14px] leading-[22px] text-ink-950 before:content-none after:content-none">{q.text}</q>
                    <span className="text-micro text-ink-500">{ev ? `${ev.form ?? "10-K"} FY${ev.fiscal_year}, quote verified` : `Evidence ${q.evidence_id}, quote verified`}</span>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-2.5 flex flex-wrap items-center gap-x-1.5 text-micro text-ink-500">
            <Bot size={12} aria-hidden /> Drafted by {name(llm.provider)} ({llm.usage?.served_by ?? llm.model})
            {llm.fallback_from ? `, after ${llm.fallback_from.provider} was unavailable (${llm.fallback_from.error_kind})` : ""}
            {llm.cached_from_finding_id ? ", reused from the identical evidence in an earlier run" : ""}. Not reviewed by an analyst.
          </p>
        </div>
      ) : (
        <p className="mt-1.5 text-small text-ink-600">
          <span className="font-semibold text-warn">
            {llm.status === "rejected" ? "The draft was rejected by validation." : llm.status === "skipped" ? "Not drafted." : "The AI provider could not produce an explanation."}
          </span>{" "}
          {llm.error_kind ? `(${llm.error_kind.replace(/_/g, " ")}) ` : ""}
          {(llm.errors ?? []).slice(0, 1).join(" ").slice(0, 220)} Nothing was substituted; the rules-based reading stands.
        </p>
      )}
    </section>
  );
}
