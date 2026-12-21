import { AlertTriangle, ChevronDown, RotateCw } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import { Button, cx } from "./primitives";

// ---- Toasts: bottom-right, ink, 4 s, optional action (Undo). Announced through an aria-live region. ----
interface Toast { id: number; text: string; action?: { label: string; run: () => void }; tone?: "error" }
const ToastCtx = createContext<(t: Omit<Toast, "id">) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const seq = useRef(0);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = ++seq.current;
    setItems((xs) => [...xs.slice(-2), { ...t, id }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), t.action ? 6000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex flex-col gap-2" aria-live="polite" role="status">
        {items.map((t) => (
          <div
            key={t.id}
            className={cx(
              "pointer-events-auto flex items-center gap-4 rounded-[6px] px-4 py-2.5 text-[13.5px] text-white shadow-[var(--shadow-pop)] anim-rise",
              t.tone === "error" ? "bg-err" : "bg-ink-950",
            )}
          >
            <span>{t.text}</span>
            {t.action && (
              <button
                className="font-semibold text-bar-accent underline-offset-2 hover:underline"
                onClick={() => {
                  t.action?.run();
                  setItems((xs) => xs.filter((x) => x.id !== t.id));
                }}
              >
                {t.action.label}
              </button>
            )}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

// ---- States ----
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 6, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="sheet divide-y divide-rule" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="flex gap-6 px-3 py-3">
          {Array.from({ length: cols }).map((_, c) => (
            <Skeleton key={c} className={cx("h-3.5", c === 1 ? "flex-[3]" : "flex-1")} />
          ))}
        </div>
      ))}
    </div>
  );
}

export function EmptyState({ text, action }: { text: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 rounded-[6px] border border-dashed border-rule-strong bg-paper-2 px-5 py-6">
      <p className="m-0 text-ink-600">{text}</p>
      {action}
    </div>
  );
}

/** What failed, the cause in plain words, a retry, and technical detail behind a toggle. Never a stack trace. */
export function ErrorPanel({ error, onRetry, what = "This could not be loaded" }: { error: unknown; onRetry?: () => void; what?: string }) {
  const [open, setOpen] = useState(false);
  const e = error instanceof ApiError ? error : null;
  const wait = useRetryCountdown(e?.retryAfterS ?? null);
  return (
    <div role="alert" className="rounded-[6px] border border-err/40 border-l-[3px] border-l-err bg-sheet px-4 py-3">
      <div className="flex items-start gap-3">
        <AlertTriangle size={16} strokeWidth={1.75} className="mt-0.5 shrink-0 text-err" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="m-0 font-semibold text-ink-950">{what}</p>
          <p className="m-0 mt-0.5 text-ink-600">{e ? e.message : (error as Error)?.message ?? "Unknown error"}</p>
          {e && (
            <button className="mt-1 inline-flex items-center gap-1 text-small text-ink-500 hover:text-ink-800" onClick={() => setOpen(!open)} aria-expanded={open}>
              <ChevronDown size={12} className={cx("transition-transform", open && "rotate-180")} /> Show details
            </button>
          )}
          {open && e && (
            <pre className="ident mt-1 overflow-x-auto whitespace-pre-wrap rounded-[2px] bg-paper-2 p-2 text-ink-600">
              HTTP {e.status} {e.code}
              {Object.keys(e.details).length ? "\n" + JSON.stringify(e.details, null, 2) : ""}
            </pre>
          )}
        </div>
        {onRetry && (
          <Button size="sm" onClick={onRetry} disabled={wait > 0} icon={<RotateCw size={14} strokeWidth={1.75} />}>
            {wait > 0 ? `Retry in ${wait} s` : "Retry"}
          </Button>
        )}
      </div>
    </div>
  );
}

export function useRetryCountdown(seconds: number | null): number {
  const [left, setLeft] = useState(seconds ?? 0);
  useEffect(() => {
    setLeft(seconds ?? 0);
    if (!seconds) return;
    const t = setInterval(() => setLeft((x) => (x <= 1 ? (clearInterval(t), 0) : x - 1)), 1000);
    return () => clearInterval(t);
  }, [seconds]);
  return left;
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429 && e.retryAfterS) return `${e.message}`;
    return e.message;
  }
  return (e as Error)?.message ?? "Something went wrong";
}
