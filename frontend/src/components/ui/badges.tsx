import { Check, CircleCheck, Flag, Slash, Ban, Circle } from "lucide-react";
import type { Category, ReviewStatus } from "../../api/types";
import { CATEGORY, STATUS, type Glyph } from "../../lib/labels";
import { Tip, cx } from "./primitives";

export function GlyphMark({ glyph, color, size = 10 }: { glyph: Glyph; color: string; size?: number }) {
  const s = size;
  const common = { width: s, height: s, viewBox: "0 0 10 10", "aria-hidden": true as const, className: "shrink-0" };
  switch (glyph) {
    case "diamond":
      return <svg {...common}><path d="M5 0.6 9.4 5 5 9.4 0.6 5Z" fill={color} /></svg>;
    case "triangle":
      return <svg {...common}><path d="M5 0.8 9.5 9H0.5Z" fill={color} /></svg>;
    case "square":
      return <svg {...common}><rect x="1" y="1" width="8" height="8" fill={color} /></svg>;
    case "hollow-square":
      return <svg {...common}><rect x="1.2" y="1.2" width="7.6" height="7.6" fill="none" stroke={color} strokeWidth="1.4" strokeDasharray="2 1.3" /></svg>;
    case "slash-circle":
      return <svg {...common}><circle cx="5" cy="5" r="3.9" fill="none" stroke={color} strokeWidth="1.3" /><path d="M2.4 7.6 7.6 2.4" stroke={color} strokeWidth="1.3" /></svg>;
    case "dotted-circle":
      return <svg {...common}><circle cx="5" cy="5" r="3.9" fill="none" stroke={color} strokeWidth="1.4" strokeDasharray="1 1.4" /></svg>;
  }
}

export function CategoryGlyph({ category, size }: { category: Category; size?: number }) {
  const c = CATEGORY[category];
  return <GlyphMark glyph={c.glyph} color={c.mark} size={size} />;
}

export function CategoryTag({ category, short, className }: { category: Category; short?: boolean; className?: string }) {
  const c = CATEGORY[category] ?? CATEGORY.insufficient_evidence;
  return (
    <span
      className={cx("inline-flex items-center gap-1.5 rounded-[4px] border bg-sheet px-2 py-px text-small font-semibold whitespace-nowrap", className)}
      style={{ color: c.text, borderColor: `color-mix(in srgb, ${c.mark} 40%, transparent)` }}
    >
      <GlyphMark glyph={c.glyph} color={c.mark} />
      {short ? c.short : c.label}
    </span>
  );
}

const STATUS_ICON: Record<ReviewStatus, (p: { size: number }) => React.ReactNode> = {
  unreviewed: ({ size }) => <Circle size={size} strokeWidth={1.75} aria-hidden />,
  confirmed: ({ size }) => <Check size={size} strokeWidth={2.4} aria-hidden />,
  rejected: ({ size }) => <Ban size={size} strokeWidth={1.75} aria-hidden />,
  legitimate_change: ({ size }) => <CircleCheck size={size} strokeWidth={1.75} aria-hidden />,
  not_comparable: ({ size }) => <Slash size={size} strokeWidth={1.75} aria-hidden />,
  needs_investigation: ({ size }) => <Flag size={size} strokeWidth={1.75} aria-hidden />,
};

export function StatusIcon({ status, size = 14 }: { status: ReviewStatus; size?: number }) {
  return <>{(STATUS_ICON[status] ?? STATUS_ICON.unreviewed)({ size })}</>;
}

/** Analyst decisions are solid ink stamps; an unreviewed system candidate is a hollow ring. */
export function StatusChip({ status, compact, animate }: { status: ReviewStatus; compact?: boolean; animate?: boolean }) {
  const s = STATUS[status] ?? STATUS.unreviewed;
  if (status === "confirmed") {
    return (
      <span className={cx("inline-flex items-center gap-1.5 rounded-full bg-ink-800 px-2.5 py-px text-small font-semibold text-white whitespace-nowrap", animate && "anim-stamp")}>
        <StatusIcon status={status} size={12} />
        {compact ? "Confirmed" : s.label}
      </span>
    );
  }
  return (
    <span
      className={cx("inline-flex items-center gap-1.5 rounded-full border bg-sheet px-2.5 py-px text-small whitespace-nowrap", status === "unreviewed" ? "font-normal" : "font-semibold", animate && "anim-stamp")}
      style={{ color: s.color, borderColor: status === "unreviewed" ? "var(--color-ink-300)" : `color-mix(in srgb, ${s.color} 45%, transparent)` }}
    >
      <StatusIcon status={status} size={12} />
      {s.label}
    </span>
  );
}

export function SignalMeter({ signal, score, components }: { signal: string; score: number; components?: Record<string, number | boolean> }) {
  const bars = signal === "high" ? 3 : signal === "medium" ? 2 : 1;
  const body = (
    <span className="inline-flex items-center gap-1.5 text-small text-ink-600 whitespace-nowrap" aria-label={`Signal ${signal}, heuristic ranking`}>
      <span className="inline-flex items-end gap-[2px]" aria-hidden>
        {[0, 1, 2].map((i) => (
          <i key={i} className="block w-[3px] rounded-[1px]" style={{ height: 5 + i * 3, background: i < bars ? "var(--color-ink-600)" : "var(--color-rule-strong)" }} />
        ))}
      </span>
      <span className="capitalize">{signal}</span>
    </span>
  );
  return (
    <Tip
      content={
        <span className="block">
          <span className="block font-semibold">Signal {score.toFixed(2)} (heuristic ranking, not a probability)</span>
          {components &&
            Object.entries(components).map(([k, v]) => (
              <span key={k} className="flex justify-between gap-6 num">
                <span className="capitalize">{k}</span>
                <span>{typeof v === "boolean" ? (v ? "yes" : "no") : v.toFixed(2)}</span>
              </span>
            ))}
        </span>
      }
    >
      <span tabIndex={0} className="rounded-[2px]">{body}</span>
    </Tip>
  );
}

export function FormTag({ form }: { form: string }) {
  return <span className="ident rounded-[3px] border border-rule-strong bg-sheet px-1.5 py-px text-ink-800">{form}</span>;
}

const PROC: Record<string, { label: string; cls: string }> = {
  discovered: { label: "Not fetched", cls: "text-ink-500 border-rule-strong" },
  queued: { label: "Queued", cls: "text-ink-600 border-rule-strong" },
  running: { label: "Running", cls: "text-v700 border-v600/50" },
  fetched: { label: "Fetched", cls: "text-ink-600 border-rule-strong" },
  fetching: { label: "Fetching", cls: "text-v700 border-v600/50" },
  processing: { label: "Processing", cls: "text-v700 border-v600/50" },
  processed: { label: "Processed", cls: "text-ok border-ok/50" },
  succeeded: { label: "Done", cls: "text-ok border-ok/50" },
  failed: { label: "Failed", cls: "text-err border-err/50" },
};

export function ProcChip({ status }: { status: string }) {
  const p = PROC[status] ?? { label: status, cls: "text-ink-600 border-rule-strong" };
  return <span className={cx("inline-flex items-center gap-1 rounded-full border bg-sheet px-2 py-px text-small whitespace-nowrap", p.cls)}>{(status === "running" || status === "processing" || status === "fetching") && <span className="h-1.5 w-1.5 rounded-full bg-v600 animate-pulse" />}{p.label}</span>;
}
