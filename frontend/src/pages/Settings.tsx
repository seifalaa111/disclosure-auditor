import { AlertTriangle, CheckCircle2, CircleSlash } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useAiStatus, useSaveSettings, useSettings, useUsageSummary } from "../api/hooks";
import type { SettingItem } from "../api/types";
import { PageHead } from "../components/Shell";
import { ErrorPanel, SkeletonRows, useToast } from "../components/ui/feedback";
import { Button, Field, Select, Tip, cx, inputCls } from "../components/ui/primitives";
import { int } from "../lib/format";

const PROVIDERS = ["none", "gemini", "groq", "openrouter", "mistral", "ollama", "anthropic"];
const PROVIDER_LABEL: Record<string, string> = { none: "None (rules-based only)", gemini: "Google Gemini", groq: "Groq", openrouter: "OpenRouter", mistral: "Mistral", ollama: "Ollama (local)", anthropic: "Anthropic" };

const TASK: Record<string, string> = { explain_finding: "Finding explanation" };

type Draft = Record<string, string | boolean>;

function toDraft(items: SettingItem[]): Draft {
  const d: Draft = {};
  for (const i of items) {
    if (typeof i.value === "boolean") d[i.key] = i.value;
    else if (i.key === "change_threshold") d[i.key] = String(Math.round(Number(i.value) * 10000) / 100);
    else d[i.key] = i.value === null || i.value === undefined ? "" : String(i.value);
  }
  return d;
}

function fromDraft(key: string, v: string | boolean, orig: unknown): unknown {
  if (typeof v === "boolean") return v;
  if (key === "change_threshold") return Number(v) / 100;
  if (key.startsWith("llm_model")) return v.trim() ? v.split(",").map((s) => s.trim()).filter(Boolean).join(",") : null;
  if (typeof orig === "number") return Number(v);
  return v;
}

function Section({ id, title, sub, children }: { id: string; title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="panel scroll-mt-6 px-6 py-6 max-md:px-4">
      <h2 id={`${id}-h`} className="text-[16px] font-semibold text-ink-950">{title}</h2>
      {sub && <p className="m-0 mt-1 max-w-[760px] text-[13.5px] text-ink-600">{sub}</p>}
      <div className="mt-5">{children}</div>
    </section>
  );
}

const NAV = [
  { id: "ai", label: "AI explanations" },
  { id: "usage", label: "Usage and cost" },
  { id: "thresholds", label: "Thresholds" },
  { id: "sec", label: "SEC access and models" },
];

export function SettingsPage() {
  const s = useSettings();
  const ai = useAiStatus();
  const usage = useUsageSummary();
  const save = useSaveSettings();
  const toast = useToast();
  const [draft, setDraft] = useState<Draft>({});
  const items = s.data?.items ?? [];
  const overridden = items.filter((i) => i.overridden);
  const [resetting, setResetting] = useState(false);
  const byKey = useMemo(() => new Map(items.map((i) => [i.key, i])), [items]);

  useEffect(() => { if (s.data) setDraft(toDraft(s.data.items)); }, [s.data]);

  const changes = useMemo(() => {
    const out: Record<string, unknown> = {};
    for (const i of items) {
      const v = draft[i.key];
      if (v === undefined) continue;
      const nv = fromDraft(i.key, v, i.value);
      const ov = i.value ?? null;
      if (JSON.stringify(nv) !== JSON.stringify(ov) && !(i.key === "change_threshold" && Math.abs(Number(nv) - Number(ov)) < 1e-9)) out[i.key] = nv;
    }
    return out;
  }, [draft, items]);

  const set = (k: string, v: string | boolean) => setDraft((d) => ({ ...d, [k]: v }));
  const text = (k: string, label: string, help?: string, extra?: string) => (
    <Field label={label} htmlFor={k} help={help ?? byKey.get(k)?.label}>
      <input id={k} className={cx(inputCls, extra)} value={String(draft[k] ?? "")} onChange={(e) => set(k, e.target.value)} />
    </Field>
  );
  const sec = s.data?.secrets ?? {};
  const fixed = s.data?.fixed;

  return (
    <>
      <PageHead
        title="Settings"
        sub="Changes apply to new runs and new explanations; earlier runs keep the configuration they recorded."
        actions={
          <>
            {Object.keys(changes).length > 0 && <span className="text-small text-ink-600">{Object.keys(changes).length} unsaved {Object.keys(changes).length === 1 ? "change" : "changes"}</span>}
            {overridden.length > 0 && (
              <Tip content={`Stored here: ${overridden.map((i) => i.key).join(", ")}. Resetting removes them so the server's environment (.env) values apply.`}>
                <Button variant="ghost" loading={save.isPending && resetting} onClick={() => { setResetting(true); save.mutate(Object.fromEntries(overridden.map((i) => [i.key, null])), { onSuccess: () => toast({ text: "Overrides removed. Environment values apply." }), onSettled: () => setResetting(false) }); }}>
                  Reset {overridden.length} to environment defaults
                </Button>
              </Tip>
            )}
            <Button onClick={() => s.data && setDraft(toDraft(s.data.items))} disabled={!Object.keys(changes).length}>Discard</Button>
            <Button variant="primary" disabled={!Object.keys(changes).length} loading={save.isPending} loadingText="Saving" onClick={() => save.mutate(changes, { onSuccess: () => toast({ text: "Settings saved." }) })}>Save changes</Button>
          </>
        }
      />
      <div className="grid items-start gap-6 px-8 pb-12 max-md:px-4 lg:grid-cols-[180px_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="lg:sticky lg:top-6 max-lg:hidden">
          <ol className="m-0 flex list-none flex-col gap-0.5 p-0">
            {NAV.map((n) => <li key={n.id}><a href={`#${n.id}`} className="block rounded-[6px] px-2.5 py-1.5 text-[13.5px] text-ink-700 no-underline hover:bg-paper-2 hover:text-ink-950">{n.label}</a></li>)}
          </ol>
        </nav>
        <div className="flex min-w-0 flex-col gap-5">
        {save.isError && <ErrorPanel error={save.error} what="Nothing was saved" />}
        {s.isError ? <ErrorPanel error={s.error} onRetry={() => s.refetch()} /> : s.isPending ? <SkeletonRows rows={8} cols={2} /> : (
          <>
            <Section id="ai" title="AI explanations" sub="Optional and advisory. A language model drafts a plain-language summary from verified passages; it never changes a finding's category, evidence or review status. Extraction, comparison and categorisation never use a model.">
              <div className="mb-5 rounded-[6px] border border-rule bg-paper-2 px-4 py-3" role="status">
                {ai.data && (
                  <p className="m-0 flex flex-wrap items-center gap-2">
                    {ai.data.provider === "none" ? <CircleSlash size={16} className="text-ink-500" aria-hidden /> : ai.data.available ? <CheckCircle2 size={16} className="text-ok" aria-hidden /> : <AlertTriangle size={16} className="text-warn" aria-hidden />}
                    <span className="font-semibold">{ai.data.provider === "none" ? "Off" : ai.data.available ? `${PROVIDER_LABEL[ai.data.provider]} is available` : `${PROVIDER_LABEL[ai.data.provider]} is unavailable`}</span>
                    {ai.data.reason && <span className="text-ink-600">{ai.data.reason}</span>}
                    {ai.data.available && ai.data.fallback_provider !== "none" && <span className="text-ink-600">Fallback: {PROVIDER_LABEL[ai.data.fallback_provider]} ({ai.data.fallback_available ? "available" : "not available"})</span>}
                    {ai.data.last_call && <span className={cx("text-small", ai.data.last_call.ok ? "text-ink-500" : "text-warn")}>Last call {ai.data.last_call.ok ? "succeeded" : `failed: ${ai.data.last_call.error_kind}`} ({ai.data.last_call.model})</span>}
                  </p>
                )}
                {ai.data && ai.data.provider !== "none" && (
                  <p className="m-0 mt-1.5 text-small text-ink-600">Strong tier (potential contradictions, numerical inconsistencies): <span className="code">{ai.data.models.strong.join(", ")}</span>. Other categories: <span className="code">{ai.data.models.cheap.join(", ")}</span>.</p>
                )}
              </div>
              <div className="grid max-w-[900px] gap-4 sm:grid-cols-2">
                <Select label="Provider" value={String(draft.llm_provider ?? "")} placeholder="Choose" onChange={(v) => set("llm_provider", v || "none")} options={PROVIDERS.map((p) => ({ value: p, label: PROVIDER_LABEL[p] }))} />
                <Select label="Fallback provider" value={String(draft.llm_fallback_provider ?? "")} placeholder="Choose" onChange={(v) => set("llm_fallback_provider", v || "none")} options={PROVIDERS.map((p) => ({ value: p, label: PROVIDER_LABEL[p] }))} />
                {text("llm_model_strong", "Strong model chain", "Comma-separated, tried in order. Empty uses the provider's default chain.", "code")}
                {text("llm_model_cheap", "Standard model chain", "Comma-separated. Empty uses the provider's default chain.", "code")}
                <Select label="Reasoning effort" value={String(draft.llm_reasoning ?? "")} placeholder="Choose" onChange={(v) => set("llm_reasoning", v || "low")} options={["low", "medium", "high", "provider_default"].map((v) => ({ value: v, label: v.replace("_", " ") }))} />
                <Select label="Billing" value={String(draft.llm_billing ?? "")} placeholder="Choose" onChange={(v) => set("llm_billing", v || "free")} options={[{ value: "free", label: "Free tier (cost recorded as 0)" }, { value: "paid", label: "Paid (estimate from published prices)" }]} />
                {text("llm_deadline_s", "Time limit per explanation (seconds)", undefined, "num w-28")}
                {text("llm_max_calls_per_run", "Calls per automatic run", undefined, "num w-28")}
                {text("llm_max_input_tokens", "Input token limit", undefined, "num w-32")}
                {text("llm_max_output_tokens", "Output token limit", undefined, "num w-32")}
                <label className="flex items-start gap-2.5 sm:col-span-2">
                  <input type="checkbox" className="mt-1 accent-v600" checked={Boolean(draft.llm_auto_explain)} onChange={(e) => set("llm_auto_explain", e.target.checked)} />
                  <span><span className="block font-semibold">Explain findings automatically after each run</span><span className="block text-small text-ink-600">Uses quota for every finding. Off, explanations are drafted only when an analyst asks.</span></span>
                </label>
              </div>
              <h3 className="mb-1 mt-7 text-[14px] font-semibold">Provider credentials</h3>
              <p className="m-0 mb-2 text-small text-ink-600">Keys are read from the server's environment (.env) and are never shown, stored by this page or sent to the browser; only whether one is configured.</p>
              <ul className="m-0 list-none divide-y divide-rule rounded-[6px] border border-rule p-0">
                {(ai.data?.providers ?? []).map((p) => (
                  <li key={p.name} className="px-4 py-3">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                      <span className="font-semibold">{p.label}</span>
                      {p.name === "ollama" ? <span className="text-small text-ink-600">Local, no key</span> : p.key_configured || sec[`${p.name}_api_key_configured`] ? <span className="text-small text-ok">Key configured</span> : <span className="text-small text-ink-500">No key configured</span>}
                    </div>
                    <dl className="m-0 mt-1.5 grid gap-x-4 gap-y-1 text-small text-ink-600 sm:grid-cols-[5.5rem_minmax(0,1fr)]">
                      <dt className="font-semibold text-ink-500">Verified</dt><dd className="m-0">{p.verified}</dd>
                      <dt className="font-semibold text-ink-500">Data use</dt><dd className="m-0">{p.data_note}</dd>
                    </dl>
                  </li>
                ))}
              </ul>
            </Section>

            <Section id="usage" title="Usage and cost" sub="Token counts as reported by each provider. Cost is an estimate from published per-token prices, not a bill; free-tier calls are recorded at zero.">
              {usage.isPending ? <SkeletonRows rows={2} cols={4} /> : usage.data && usage.data.items.length ? (
                <div className="overflow-x-auto rounded-[6px] border border-rule">
                  <table className="ledger">
                    <thead><tr><th>Model and task</th><th className="r">Succeeded</th><th className="r">Tokens in / out</th><th className="r">Estimated cost</th></tr></thead>
                    <tbody>
                      {usage.data.items.map((u, i) => (
                        <tr key={i}><td><span className="code block whitespace-nowrap">{u.model}</span><span className="block text-small text-ink-600">{TASK[u.task] ?? u.task}</span></td><td className="r whitespace-nowrap">{int(u.succeeded)} of {int(u.calls)}</td><td className="r whitespace-nowrap">{int(u.input_tokens)} / {int(u.output_tokens)}</td><td className="r whitespace-nowrap">{u.cost_usd_estimate === 0 ? "None (free tier)" : `$${u.cost_usd_estimate.toFixed(4)}`}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <p className="m-0 text-ink-500">No AI calls yet.</p>}
            </Section>

            <Section id="thresholds" title="Thresholds" sub="Defaults for new investigations. An investigation's own options take precedence.">
              <div className="grid max-w-[900px] gap-4 sm:grid-cols-3">
                {text("change_threshold", "Material change (percent)", "Relative change that counts as material", "num w-24")}
                {text("point_threshold", "Rate change (percentage points)", undefined, "num w-24")}
                <label className="flex items-start gap-2.5 pt-5">
                  <input type="checkbox" className="mt-1 accent-v600" checked={Boolean(draft.use_nli)} onChange={(e) => set("use_nli", e.target.checked)} />
                  <span className="font-semibold">Use the NLI model as a second check</span>
                </label>
              </div>
            </Section>
            <Section id="sec" title="SEC access and models" sub="Requests to SEC EDGAR are throttled and identify the operator with a User-Agent, as SEC asks of automated clients.">
              <dl className="m-0 grid max-w-[640px] grid-cols-[200px_1fr] gap-y-2 text-[13.5px]">
                <dt className="text-ink-500">User-Agent</dt>
                <dd className="m-0">{fixed?.sec_user_agent_is_default ? <span className="inline-flex items-center gap-1.5 text-warn"><AlertTriangle size={14} aria-hidden /> Generic default in use. Set SEC_USER_AGENT in .env to your organisation and contact address.</span> : <span className="text-ok">Custom value set</span>}</dd>
                <dt className="text-ink-500">Request rate</dt><dd className="num m-0">At most {fixed?.sec_max_rps} per second</dd>
                <dt className="text-ink-500">Embedding model</dt><dd className="code m-0">{fixed?.embedding_model}</dd>
                <dt className="text-ink-500">NLI model</dt><dd className="code m-0">{fixed?.nli_model}</dd>
              </dl>
            </Section>

          </>
        )}
        </div>
      </div>
    </>
  );
}
