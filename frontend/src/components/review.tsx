import { History, MessageSquarePlus, RotateCcw, Sparkles, Bot } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { useAiStatus, useExplain, useReview, useReviews, useUndoDecision } from "../api/hooks";
import type { Evidence, FindingDetail, FindingSummary, LlmResult, ReviewEvent, ReviewStatus } from "../api/types";
import { dateTime } from "../lib/format";
import { DECISIONS, STATUS } from "../lib/labels";
import { StatusChip, StatusIcon } from "./ui/badges";
import { ErrorPanel, errorText, useToast } from "./ui/feedback";
import { Button, cx } from "./ui/primitives";

function isTyping(t: EventTarget | null) {
  const el = t as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
}

/** Decision buttons, note, history. Keyboard: C R L N I decide, M focuses the note (when `keys` is on). */
export function ReviewRail({ finding, keys = true, compact, onDecided }: { finding: FindingSummary; keys?: boolean; compact?: boolean; onDecided?: (s: ReviewStatus) => void }) {
  const review = useReview();
  const hist = useReviews(finding.id);
  const toast = useToast();
  const [note, setNote] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [stamp, setStamp] = useState(0);
  const noteRef = useRef<HTMLTextAreaElement>(null);
  const status = finding.status;
  const undo = useUndoDecision();

  const decide = (s: ReviewStatus) => {
    if (review.isPending) return;
    setErr(null);
    const n = note.trim() || undefined;
    review.mutate(
      { findingId: finding.id, action: "status", new_status: s, expected_status: status, note: n },
      {
        onSuccess: (r) => {
          setNote("");
          setStamp((x) => x + 1);
          const moved = r.resolved_to_latest_run ? " (applied to the latest run's finding)" : "";
          toast({ text: `${STATUS[s].done}${moved}.`, action: {
              label: "Undo",
              run: () =>
                undo(r.finding.id, r.finding.status).then(
                  (u) => toast({ text: `Decision undone: back to ${STATUS[u.finding.status].label}. The history keeps both events.` }),
                  (e) => toast({ text: `Undo failed: ${errorText(e)}`, tone: "error" }),
                ),
            } });
          onDecided?.(s);
        },
        onError: (e) => setErr(e),
      },
    );
  };

  const comment = () => {
    const n = note.trim();
    if (!n) return;
    review.mutate({ findingId: finding.id, action: "comment", note: n }, { onSuccess: () => { setNote(""); toast({ text: "Note added." }); }, onError: setErr });
  };

  useEffect(() => {
    if (!keys) return;
    const h = (e: KeyboardEvent) => {
      if (isTyping(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toUpperCase();
      const s = DECISIONS.find((d) => STATUS[d].key === k);
      if (s && s !== status) { e.preventDefault(); decide(s); }
      else if (k === "M") { e.preventDefault(); noteRef.current?.focus(); }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  const conflict = err instanceof ApiError && err.status === 409;
  // Decisions form a stack: an undo pops the latest one. Offer undo only while an analyst decision is left to revert.
  const lastDecision = (hist.data?.items ?? []).reduce<ReviewEvent[]>((st, e) => {
    if (e.is_system) return st;
    if (e.action === "status") return [...st, e];
    if (e.action === "undo") return st.slice(0, -1);
    return st;
  }, []).at(-1);

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="mb-2 text-h3 font-semibold">Analyst review</h2>
        <div className="mb-3 flex items-center gap-2">
          <span className="label">Current</span>
          <span key={stamp}><StatusChip status={status} animate={stamp > 0} /></span>
        </div>
        <div className={cx("grid gap-1.5", compact ? "grid-cols-2 sm:grid-cols-3" : "grid-cols-1")} role="group" aria-label="Decision">
          {DECISIONS.map((s) => {
            const on = s === status;
            return (
              <button
                key={s}
                onClick={() => decide(s)}
                disabled={on || review.isPending}
                aria-pressed={on}
                className={cx(
                  "grid h-9 grid-cols-[18px_1fr_auto] items-center gap-2 rounded-[4px] border px-2.5 text-left text-[13px] transition-colors duration-[120ms]",
                  on ? "border-ink-800 bg-ink-800 text-white" : "border-rule-strong bg-sheet text-ink-800 hover:border-ink-500 disabled:opacity-60",
                )}
              >
                <span style={{ color: on ? "#fff" : STATUS[s].color }}><StatusIcon status={s} size={14} /></span>
                <span className="truncate">{on ? STATUS[s].label : STATUS[s].verb}</span>
                {keys && <kbd className={on ? "border-white/30 bg-transparent text-white/70" : ""}>{STATUS[s].key}</kbd>}
              </button>
            );
          })}
        </div>
        {err !== null && (
          <div className="mt-2">
            <ErrorPanel
              error={err}
              what={conflict ? "Someone else changed this finding" : "The decision was not saved"}
              onRetry={conflict ? () => { setErr(null); hist.refetch(); } : undefined}
            />
          </div>
        )}
      </div>

      <div>
        <label htmlFor={`note-${finding.id}`} className="label mb-1 block">Note (saved with the decision, or on its own){keys && <> <kbd>M</kbd></>}</label>
        <textarea
          id={`note-${finding.id}`}
          ref={noteRef}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={4000}
          rows={compact ? 2 : 3}
          placeholder="Why you decided this, what you checked"
          className="w-full resize-y rounded-[4px] border border-rule-strong bg-sheet px-2.5 py-2 text-[13.5px] placeholder:text-ink-300 focus:border-v600 focus:outline-none"
        />
        <div className="mt-1.5 flex gap-2">
          <Button size="sm" onClick={comment} disabled={!note.trim()} loading={review.isPending && !!note.trim()} icon={<MessageSquarePlus size={14} strokeWidth={1.75} />}>Add note only</Button>
          {lastDecision && lastDecision.actor !== "system" && (
            <Button size="sm" variant="ghost" onClick={() => review.mutate({ findingId: finding.id, action: "undo", expected_status: status }, { onSuccess: () => toast({ text: "Last decision undone. The history keeps both events." }), onError: setErr })} icon={<RotateCcw size={14} strokeWidth={1.75} />}>
              Undo last decision
            </Button>
          )}
        </div>
      </div>

      {!compact && <ReviewHistory events={hist.data?.items} />}
    </div>
  );
}

export function ReviewHistory({ events }: { events?: ReviewEvent[] }) {
  return (
    <div>
      <h3 className="mb-1 flex items-center gap-1.5 text-h3 font-semibold"><History size={14} strokeWidth={1.75} aria-hidden /> History</h3>
      {!events ? null : events.length === 0 ? (
        <p className="m-0 text-small text-ink-500">No decisions yet. The finding stays unreviewed until an analyst acts.</p>
      ) : (
        <ol className="m-0 list-none p-0">
          {[...events].reverse().map((e) => (
            <li key={e.id} className="border-t border-rule py-2 text-small">
              <div className="flex items-baseline justify-between gap-2">
                <span className={cx("font-semibold", e.is_system ? "text-ink-500" : "text-ink-800")}>
                  {e.is_system ? "System" : e.actor === "analyst" ? "Analyst" : e.actor}
                </span>
                <span className="num text-ink-500">{dateTime(e.created_at)}</span>
              </div>
              <p className="m-0 text-ink-600">
                {e.action === "carry_over" ? `Carried over: ${STATUS[e.new_status as ReviewStatus]?.label ?? e.new_status}` :
                  e.action === "comment" ? "Note" :
                  e.action === "undo" ? `Undid a decision: back to ${STATUS[e.new_status as ReviewStatus]?.label ?? e.new_status}` :
                  `${STATUS[e.previous_status as ReviewStatus]?.label ?? e.previous_status} to ${STATUS[e.new_status as ReviewStatus]?.label ?? e.new_status}`}
              </p>
              {e.note && <p className={cx("m-0 mt-0.5", e.is_system ? "text-ink-500" : "border-l-2 border-ink-800 pl-2 text-ink-950")}>{e.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </div>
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

  const run = (refresh = false) => explain.mutate({ findingId: finding.id, refresh });

  return (
    <section aria-labelledby={`ai-${finding.id}`} className="rounded-[6px] border border-dashed border-rule-strong bg-sheet/60 px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`ai-${finding.id}`} className="flex items-center gap-1.5 whitespace-nowrap text-h3 font-semibold">
          <Sparkles size={14} strokeWidth={1.75} className="text-ink-500" aria-hidden /> AI explanation
          <span className="rounded-[3px] border border-rule-strong px-1.5 text-micro font-medium text-ink-500">Advisory</span>
        </h3>
        {!off && !unavailable && (
          <Button size="sm" variant={llm?.status === "ok" ? "ghost" : "secondary"} loading={explain.isPending} loadingText="Drafting" onClick={() => run(llm?.status === "ok")}>
            {llm?.status === "ok" ? "Redraft" : llm ? "Try again" : "Draft explanation"}
          </Button>
        )}
      </div>

      {ai.isPending ? null : off ? (
        <p className="m-0 mt-1.5 text-small text-ink-600">AI explanations are off. The rules-based reading above is complete on its own; a provider can be chosen in Settings.</p>
      ) : unavailable ? (
        <p className="m-0 mt-1.5 text-small text-ink-600"><span className="font-semibold text-warn">AI unavailable.</span> {ai.data?.reason ? `${ai.data.reason.replace(/\.?$/, ".")} ` : ""}The rules-based reading above is unaffected.</p>
      ) : explain.isError ? (
        <div className="mt-2"><ErrorPanel error={explain.error} what="No AI explanation was produced" onRetry={() => run()} /></div>
      ) : explain.isPending ? (
        <p className="m-0 mt-1.5 text-small text-ink-600">Asking {ai.data?.provider}{ai.data?.fallback_available ? ` (then ${ai.data.fallback_provider} if it is busy)` : ""}. This can take up to {Math.round(ai.data?.deadline_s ?? 45)} seconds.</p>
      ) : !llm ? (
        <p className="m-0 mt-1.5 text-small text-ink-600">Optional. A language model drafts a plain-language summary from the verified passages; every quote it uses is checked against the filing, and it cannot change the category or the review status.</p>
      ) : llm.status === "ok" ? (
        <div className="mt-2">
          <p className="m-0 text-[13.5px] leading-[21px] text-ink-950">{llm.summary}</p>
          {llm.quotes && llm.quotes.length > 0 && (
            <ul className="m-0 mt-2 list-none space-y-1.5 p-0">
              {llm.quotes.map((q, i) => {
                const ev = evidenceFor(q.evidence_id, evidence);
                return (
                  <li key={i} className="border-l-2 border-rule-strong pl-2.5">
                    <q className="source-c block text-[14px] leading-[22px] before:content-none after:content-none">{q.text}</q>
                    <span className="text-micro text-ink-500">{ev ? `${ev.form ?? "10-K"} FY${ev.fiscal_year}, quote verified` : `Evidence ${q.evidence_id}, quote verified`}</span>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="m-0 mt-2 flex flex-wrap items-center gap-x-1.5 text-micro text-ink-500">
            <Bot size={12} aria-hidden /> Drafted by {PROVIDER_NAME[llm.provider ?? ""] ?? llm.provider} ({llm.usage?.served_by ?? llm.model})
            {llm.fallback_from ? `, after ${llm.fallback_from.provider} was unavailable (${llm.fallback_from.error_kind})` : ""}
            {llm.cached_from_finding_id ? ", reused from the identical evidence in an earlier run" : ""}. Not reviewed by an analyst.
          </p>
        </div>
      ) : (
        <p className="m-0 mt-1.5 text-small text-ink-600">
          <span className="font-semibold text-warn">
            {llm.status === "rejected" ? "The draft was rejected by validation." : llm.status === "skipped" ? "Not drafted." : "The AI provider could not produce an explanation."}
          </span>{" "}
          {llm.error_kind ? `(${llm.error_kind.replace(/_/g, " ")}) ` : ""}
          {(llm.errors ?? []).slice(0, 1).join(" ").slice(0, 220)} Nothing was substituted; the rules-based reading above stands.
        </p>
      )}
    </section>
  );
}
