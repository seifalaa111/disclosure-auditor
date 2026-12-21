import * as Popover from "@radix-ui/react-popover";
import { ChevronRight, Menu, Search, Sparkles, WifiOff, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { isOnline, onConnectivity } from "../api/client";
import { useAiStatus, useCompanySearch } from "../api/hooks";
import { Button, Tip, cx } from "./ui/primitives";

const NAV = [
  { to: "/", label: "Desk", end: true },
  { to: "/companies", label: "Companies" },
  { to: "/investigations", label: "Investigations" },
  { to: "/review", label: "Review queue" },
  { to: "/filings", label: "Filings" },
  { to: "/settings", label: "Settings" },
];

function Mark() {
  return (
    <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden>
      <path d="M9 8h10l4 4v12H9z" fill="none" stroke="#fff" strokeWidth="2" />
      <path d="M12 15h8M12 19h5" stroke="#5FB3AA" strokeWidth="2" />
      <path d="M19 8v4h4" fill="none" stroke="#fff" strokeWidth="2" />
    </svg>
  );
}

function CompanySearch({ autoFocusKey }: { autoFocusKey: number }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const nav = useNavigate();
  const { data, isFetching } = useCompanySearch(q);
  const hits = useMemo(() => (q.trim() ? data?.items ?? [] : []), [data, q]);

  useEffect(() => {
    if (autoFocusKey) input.current?.focus();
  }, [autoFocusKey]);
  useEffect(() => setActive(0), [q]);

  const go = (cik: string) => {
    setOpen(false);
    setQ("");
    nav(`/companies/${cik}`);
  };

  return (
    <Popover.Root open={open && q.trim().length > 0} onOpenChange={setOpen}>
      <Popover.Anchor asChild>
        <div className="relative w-[300px] max-w-full max-[1279px]:w-[200px]">
          <Search size={15} strokeWidth={1.75} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#8A9BAE]" aria-hidden />
          <input
            ref={input}
            role="combobox"
            aria-expanded={open && hits.length > 0}
            aria-controls="company-results"
            aria-activedescendant={hits[active] ? `hit-${hits[active].cik}` : undefined}
            aria-label="Search companies by name, ticker or CIK"
            placeholder="Search companies"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, hits.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
              else if (e.key === "Enter" && hits[active]) go(hits[active].cik);
              else if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
            }}
            className="h-8 w-full rounded-[4px] border border-bar-line bg-bar pl-8 pr-14 text-[13px] text-white placeholder:text-[#8A9BAE] focus:border-bar-accent focus:outline-none"
          />
          <kbd className="pointer-events-none absolute right-2 top-1/2 max-[1279px]:hidden -translate-y-1/2 border-bar-line bg-transparent text-[#8A9BAE]">Ctrl K</kbd>
        </div>
      </Popover.Anchor>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={6}
          onOpenAutoFocus={(e) => e.preventDefault()}
          className="z-50 w-[380px] overflow-hidden rounded-[6px] border border-rule bg-sheet shadow-[var(--shadow-pop)]"
        >
          <ul id="company-results" role="listbox" className="m-0 max-h-[360px] list-none overflow-y-auto p-1">
            {hits.length === 0 && (
              <li className="px-3 py-2.5 text-small text-ink-500">{isFetching ? "Searching the SEC company index" : "No company matches. Try a ticker or a 10-digit CIK."}</li>
            )}
            {hits.map((h, i) => (
              <li
                key={h.cik}
                id={`hit-${h.cik}`}
                role="option"
                aria-selected={i === active}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => { e.preventDefault(); go(h.cik); }}
                className={cx("grid cursor-pointer grid-cols-[56px_1fr_auto] items-baseline gap-2 rounded-[4px] px-2.5 py-2", i === active && "bg-v100")}
              >
                <span className="ident font-semibold text-ink-800">{h.ticker ?? ""}</span>
                <span className="truncate text-[13px] text-ink-950">{h.name}</span>
                <span className="text-micro text-ink-500">{h.known ? "In library" : <span className="ident">{h.cik}</span>}</span>
              </li>
            ))}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function AiIndicator() {
  const { data } = useAiStatus();
  if (!data) return null;
  const off = data.provider === "none";
  const degraded = !off && (!data.available || (data.last_call && !data.last_call.ok));
  const text = off ? "AI explanations off" : !data.available ? "AI unavailable" : degraded ? "AI degraded" : `AI: ${data.provider}`;
  const tip = off
    ? "Explanations are rules-based only. Choose a provider in Settings to add advisory AI explanations."
    : !data.available
      ? data.reason ?? "The configured AI provider cannot be called"
      : degraded
        ? `Last call failed (${data.last_call?.error_kind ?? "error"}). Rules-based explanations are unaffected.`
        : `Advisory explanations from ${data.provider}${data.fallback_available ? `, falling back to ${data.fallback_provider}` : ""}. They never change a finding.`;
  return (
    <Tip content={tip} side="bottom">
      <Link to="/settings#ai" className={cx("hidden items-center gap-1.5 rounded-[4px] px-2 py-1 text-small no-underline lg:inline-flex", degraded || (!off && !data.available) ? "text-[#E9B872]" : "text-bar-text hover:text-white")}>
        <Sparkles size={14} strokeWidth={1.75} aria-hidden />
        {text}
      </Link>
    </Tip>
  );
}

function OfflineBanner() {
  const [online, setOnline] = useState(isOnline());
  useEffect(() => onConnectivity(setOnline), []);
  if (online) return null;
  return (
    <div role="alert" className="flex items-center gap-3 border-b border-err/40 bg-[#FBEAE8] px-6 py-2 text-[13px] text-ink-950">
      <WifiOff size={15} strokeWidth={1.75} className="text-err" aria-hidden />
      The auditor service cannot be reached. Data shown may be out of date; it reconnects automatically.
    </div>
  );
}

export function Layout() {
  const [focusKey, setFocusKey] = useState(0);
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useEffect(() => setMenu(false), [loc.pathname]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable);
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        setFocusKey((k) => k + 1);
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:rounded-[4px] focus:bg-sheet focus:px-3 focus:py-2">Skip to main content</a>
      <header className="sticky top-0 z-30 bg-ink-950 text-white">
        <div className="mx-auto flex h-12 max-w-[1600px] items-center gap-6 whitespace-nowrap px-6 max-[1279px]:gap-3 max-md:px-3">
          <Link to="/" className="flex items-center gap-2.5 text-white no-underline">
            <Mark />
            <span className="text-[14.5px] font-semibold tracking-[-0.01em]">Disclosure Auditor</span>
          </Link>
          <nav aria-label="Main" className="flex h-full max-[959px]:hidden">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) => cx("flex h-full items-center border-b-2 px-3 text-[13.5px] no-underline max-[1279px]:px-2", isActive ? "border-bar-accent text-white" : "border-transparent text-bar-text hover:text-white")}
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <AiIndicator />
            <div className="max-[959px]:hidden"><CompanySearch autoFocusKey={focusKey} /></div>
            <Button variant="bar" size="sm" className="min-[960px]:hidden" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              {menu ? <X size={16} /> : <Menu size={16} />}
            </Button>
          </div>
        </div>
        {menu && (
          <div className="border-t border-bar-line px-3 pb-3 min-[960px]:hidden">
            <div className="py-2"><CompanySearch autoFocusKey={focusKey} /></div>
            <nav aria-label="Main" className="flex flex-col">
              {NAV.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => cx("rounded-[4px] px-3 py-2 text-[14px] no-underline", isActive ? "bg-bar text-white" : "text-bar-text")}>
                  {n.label}
                </NavLink>
              ))}
            </nav>
          </div>
        )}
      </header>
      <OfflineBanner />
      <main id="main" className="mx-auto max-w-[1600px]">
        <Outlet />
      </main>
    </div>
  );
}

export function Crumbs({ items }: { items: { label: string; to?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-small text-ink-500">
      {items.map((c, i) => (
        <span key={i} className="inline-flex items-center gap-1">
          {i > 0 && <ChevronRight size={12} aria-hidden />}
          {c.to ? <Link to={c.to} className="text-ink-600 no-underline hover:text-v700 hover:underline">{c.label}</Link> : <span aria-current="page">{c.label}</span>}
        </span>
      ))}
    </nav>
  );
}

export function PageHead({ title, sub, actions, crumbs }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; crumbs?: { label: string; to?: string }[] }) {
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-3 border-b border-rule-strong px-6 pb-4 pt-4 max-md:px-4">
      <div className="min-w-0 flex-1 basis-[min(100%,560px)]">
        {crumbs && <div className="mb-1.5"><Crumbs items={crumbs} /></div>}
        <h1 className="text-h1 font-semibold tracking-[-0.01em]">{title}</h1>
        {sub && <div className="mt-1 text-ink-600">{sub}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
