import * as RDialog from "@radix-ui/react-dialog";
import { Building2, ChevronRight, FileText, FolderSearch, Inbox, LayoutDashboard, Menu, Search, Settings, Sparkles, WifiOff, X } from "lucide-react";
import { Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { isOnline, onConnectivity } from "../api/client";
import { useAiStatus, useCompanySearch, useDashboard, useHealth } from "../api/hooks";
import { Skeleton } from "./ui/feedback";
import { Tip, cx } from "./ui/primitives";

export function Mark({ size = 26 }: { size?: number }) {
  // Two filing sheets offset by a year; the later one carries the line that changed.
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect x="4.5" y="6.5" width="14" height="19" rx="1" fill="none" stroke="#5FBFB4" strokeWidth="1.6" />
      <rect x="12.5" y="3.5" width="15" height="21" rx="1" fill="#0D1A2B" stroke="#fff" strokeWidth="1.6" />
      <path d="M16 9.5h8M16 13h8M16 16.5h5" stroke="#B6C2D0" strokeWidth="1.4" />
      <path d="M16 20h5" stroke="#E0A63A" strokeWidth="2" />
    </svg>
  );
}

// ---- Company search: a dialog opened from the rail or with Ctrl K ----
function SearchDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const nav = useNavigate();
  const { data, isFetching } = useCompanySearch(q);
  const hits = useMemo(() => (q.trim() ? data?.items ?? [] : []), [data, q]);
  useEffect(() => setActive(0), [q]);
  useEffect(() => { if (!open) setQ(""); }, [open]);
  const go = (cik: string) => { onOpenChange(false); nav(`/companies/${cik}`); };
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-40 bg-ink-950/35" />
        <RDialog.Content className="fixed left-1/2 top-[14vh] z-50 w-[min(600px,calc(100vw-24px))] -translate-x-1/2 overflow-hidden rounded-[10px] border border-rule bg-sheet shadow-[var(--shadow-pop)] focus:outline-none anim-rise" aria-describedby={undefined}>
          <RDialog.Title className="sr-only">Search companies</RDialog.Title>
          <div className="flex items-center gap-3 border-b border-rule px-4">
            <Search size={18} strokeWidth={1.75} className="shrink-0 text-ink-500" aria-hidden />
            <input
              autoFocus
              role="combobox"
              aria-expanded={hits.length > 0}
              aria-controls="company-results"
              aria-activedescendant={hits[active] ? `hit-${hits[active].cik}` : undefined}
              aria-label="Search companies by name, ticker or CIK"
              placeholder="Company name, ticker or CIK"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, hits.length - 1)); }
                else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
                else if (e.key === "Enter" && hits[active]) go(hits[active].cik);
              }}
              className="h-14 w-full bg-transparent text-[16px] text-ink-950 placeholder:text-ink-500 focus:outline-none"
            />
            <kbd>Esc</kbd>
          </div>
          <ul id="company-results" role="listbox" className="m-0 max-h-[380px] list-none overflow-y-auto p-1.5">
            {!q.trim() ? (
              <li className="px-3 py-3 text-small text-ink-500">Searches the SEC company index. Companies already in the library open their workspace; others can be added from there.</li>
            ) : hits.length === 0 ? (
              <li className="px-3 py-3 text-small text-ink-500">{isFetching ? "Searching the SEC company index" : "No company matches. Try a ticker or a 10-digit CIK."}</li>
            ) : (
              hits.map((h, i) => (
                <li
                  key={h.cik}
                  id={`hit-${h.cik}`}
                  role="option"
                  aria-selected={i === active}
                  onMouseEnter={() => setActive(i)}
                  onMouseDown={(e) => { e.preventDefault(); go(h.cik); }}
                  className={cx("grid cursor-pointer grid-cols-[64px_1fr_auto] items-center gap-3 rounded-[6px] px-3 py-2.5", i === active && "bg-v50")}
                >
                  <span className="ident font-semibold text-ink-800">{h.ticker ?? ""}</span>
                  <span className="truncate text-[14px] text-ink-950">{h.name}</span>
                  <span className="text-micro text-ink-500">{h.known ? "In library" : <span className="ident">CIK {h.cik}</span>}</span>
                </li>
              ))
            )}
          </ul>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

function Count({ n, strong, label }: { n?: number; strong?: boolean; label: string }) {
  if (!n) return null;
  return (
    <span className={cx("ml-auto num rounded-full px-1.5 text-micro font-semibold", strong ? "bg-bar-accent text-bar" : "bg-bar-line text-bar-text")} aria-label={`${n} ${label}`}>
      {n}
    </span>
  );
}

function NavItem({ to, end, icon, label, count, countLabel = "", strong }: { to: string; end?: boolean; icon: ReactNode; label: string; count?: number; countLabel?: string; strong?: boolean }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cx(
          "group relative flex h-9 items-center gap-3 rounded-[6px] px-3 text-[13.5px] no-underline transition-colors duration-[120ms]",
          isActive ? "bg-bar-2 font-semibold text-white before:absolute before:-left-3 before:top-2 before:h-5 before:w-[3px] before:rounded-r before:bg-bar-accent" : "text-bar-text hover:bg-bar-2/60 hover:text-white",
        )
      }
    >
      {({ isActive }) => (
        <>
          <span className={isActive ? "text-bar-accent" : "text-bar-dim group-hover:text-bar-text"} aria-hidden>{icon}</span>
          {label}
          <Count n={count} strong={strong} label={countLabel} />
        </>
      )}
    </NavLink>
  );
}

function SystemStatus() {
  const ai = useAiStatus();
  const health = useHealth();
  const d = ai.data;
  const off = d?.provider === "none";
  const bad = !!d && !off && (!d.available || (!!d.last_call && !d.last_call.ok));
  const aiText = !d ? "AI status" : off ? "AI explanations off" : !d.available ? "AI unavailable" : bad ? "AI degraded" : `AI: ${d.provider}${d.fallback_available ? ` + ${d.fallback_provider}` : ""}`;
  const tip = !d ? "Loading" : off
    ? "Explanations are rules-based only. Choose a provider in Settings to add advisory AI explanations."
    : !d.available ? d.reason ?? "The configured AI provider cannot be called"
      : bad ? `Last call failed (${d.last_call?.error_kind ?? "error"}). Rules-based explanations are unaffected.`
        : `Advisory explanations from ${d.provider}${d.fallback_available ? `, falling back to ${d.fallback_provider}` : ""}. They never change a finding.`;
  const worker = health.data?.worker_running;
  return (
    <div className="space-y-1.5 px-3 text-micro">
      <Tip content={tip} side="right">
        <Link to="/settings#ai" className={cx("flex items-center gap-2 no-underline", bad ? "text-[#E9B872]" : "text-bar-dim hover:text-white")}>
          <Sparkles size={13} strokeWidth={1.75} aria-hidden /> {aiText}
        </Link>
      </Tip>
      <p className="flex items-center gap-2 text-bar-dim">
        <span className={cx("h-1.5 w-1.5 rounded-full", health.isError ? "bg-err" : worker ? "bg-bar-accent" : "bg-[#E9B872]")} aria-hidden />
        {health.isError ? "Service unreachable" : worker === false ? "Job worker stopped" : "Job worker running"}
      </p>
    </div>
  );
}

function Rail({ onSearch }: { onSearch: () => void }) {
  const dash = useDashboard();
  return (
    <div className="flex h-full flex-col gap-5 overflow-y-auto bg-bar px-3 py-4">
      <Link to="/" className="flex items-center gap-2.5 px-2 text-white no-underline">
        <Mark />
        <span className="leading-tight">
          <span className="block text-[14.5px] font-semibold tracking-[-0.01em]">Disclosure Auditor</span>
          <span className="block text-micro text-bar-dim">SEC filings, year over year</span>
        </span>
      </Link>
      <button onClick={onSearch} className="flex h-9 items-center gap-2.5 rounded-[6px] border border-bar-line bg-bar-2 px-3 text-left text-[13px] text-bar-dim hover:border-bar-dim hover:text-white">
        <Search size={15} strokeWidth={1.75} className="shrink-0" aria-hidden /> <span className="whitespace-nowrap">Search companies</span> <kbd className="ml-auto whitespace-nowrap border-bar-line bg-transparent text-bar-dim">Ctrl K</kbd>
      </button>
      <nav aria-label="Main" className="flex flex-col gap-0.5">
        <NavItem to="/" end icon={<LayoutDashboard size={16} strokeWidth={1.75} />} label="Desk" />
        <NavItem to="/review" icon={<Inbox size={16} strokeWidth={1.75} />} label="Review queue" count={dash.data?.awaiting_review} countLabel="awaiting review" strong />
        <NavItem to="/investigations" icon={<FolderSearch size={16} strokeWidth={1.75} />} label="Investigations" count={dash.data?.investigations} countLabel="investigations" />
        <NavItem to="/companies" icon={<Building2 size={16} strokeWidth={1.75} />} label="Companies" count={dash.data?.companies} countLabel="companies" />
        <NavItem to="/filings" icon={<FileText size={16} strokeWidth={1.75} />} label="Filing library" />
      </nav>
      <div className="mt-auto flex flex-col gap-4">
        <SystemStatus />
        <div className="border-t border-bar-line pt-3">
          <NavItem to="/settings" icon={<Settings size={16} strokeWidth={1.75} />} label="Settings" />
        </div>
      </div>
    </div>
  );
}

function OfflineBanner() {
  const [online, setOnline] = useState(isOnline());
  useEffect(() => onConnectivity(setOnline), []);
  if (online) return null;
  return (
    <div role="alert" className="flex items-center gap-3 border-b border-err/40 bg-[#FBEAE8] px-8 py-2 text-[13px] text-ink-950">
      <WifiOff size={15} strokeWidth={1.75} className="text-err" aria-hidden />
      The auditor service cannot be reached. Data shown may be out of date; it reconnects automatically.
    </div>
  );
}

export function PageFallback() {
  return (
    <div className="px-8 py-8" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-4 w-48" />
      <Skeleton className="mt-3 h-7 w-96 max-w-full" />
      <Skeleton className="mt-8 h-64 w-full" />
    </div>
  );
}

export function Layout() {
  const [search, setSearch] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  useEffect(() => setDrawer(false), [loc.pathname]);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        setSearch(true);
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[236px_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:rounded-[4px] focus:bg-sheet focus:px-3 focus:py-2">Skip to main content</a>
      {/* The column carries the rail colour to the page's full height; the rail itself stays in view. */}
      <aside className="hidden bg-bar lg:block" aria-label="Navigation">
        <div className="sticky top-0 h-screen"><Rail onSearch={() => setSearch(true)} /></div>
      </aside>
      <header className="sticky top-0 z-30 flex h-12 items-center gap-3 bg-bar px-3 lg:hidden">
        <button className="flex h-8 w-8 items-center justify-center rounded-[6px] text-bar-text hover:bg-bar-2" aria-label="Open navigation" aria-expanded={drawer} onClick={() => setDrawer(true)}>
          <Menu size={18} />
        </button>
        <Link to="/" className="flex items-center gap-2 text-white no-underline"><Mark size={22} /><span className="text-[14px] font-semibold">Disclosure Auditor</span></Link>
        <button className="ml-auto flex h-8 w-8 items-center justify-center rounded-[6px] text-bar-text hover:bg-bar-2" aria-label="Search companies" onClick={() => setSearch(true)}>
          <Search size={17} />
        </button>
      </header>
      <RDialog.Root open={drawer} onOpenChange={setDrawer}>
        <RDialog.Portal>
          <RDialog.Overlay className="fixed inset-0 z-40 bg-ink-950/40 lg:hidden" />
          <RDialog.Content className="fixed inset-y-0 left-0 z-50 w-[260px] focus:outline-none lg:hidden" aria-describedby={undefined}>
            <RDialog.Title className="sr-only">Navigation</RDialog.Title>
            <RDialog.Close className="absolute right-2 top-3 z-10 flex h-8 w-8 items-center justify-center rounded-[6px] text-bar-text hover:bg-bar-2" aria-label="Close navigation"><X size={17} /></RDialog.Close>
            <Rail onSearch={() => { setDrawer(false); setSearch(true); }} />
          </RDialog.Content>
        </RDialog.Portal>
      </RDialog.Root>
      <SearchDialog open={search} onOpenChange={setSearch} />
      <div className="min-w-0">
        <OfflineBanner />
        <main id="main" className="mx-auto max-w-[1520px]">
          <Suspense fallback={<PageFallback />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

export function Crumbs({ items }: { items: { label: string; to?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-small text-ink-500">
      {items.map((c, i) => (
        <span key={i} className="inline-flex min-w-0 items-center gap-1">
          {i > 0 && <ChevronRight size={12} aria-hidden className="shrink-0" />}
          {c.to ? <Link to={c.to} className="truncate text-ink-600 no-underline hover:text-v700 hover:underline">{c.label}</Link> : <span aria-current="page" className="truncate">{c.label}</span>}
        </span>
      ))}
    </nav>
  );
}

/** Page header: where you are, what this is, what you can do. Actions wrap under the title on narrow screens. */
export function PageHead({ title, sub, actions, crumbs, children }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; crumbs?: { label: string; to?: string }[]; children?: ReactNode }) {
  return (
    <div className="px-8 pb-5 pt-6 max-md:px-4 max-md:pt-4">
      {crumbs && <div className="mb-2"><Crumbs items={crumbs} /></div>}
      <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
        <div className="min-w-0 flex-1 basis-[min(100%,560px)]">
          <h1 className="text-h1 font-semibold tracking-[-0.015em] text-ink-950">{title}</h1>
          {sub && <div className="mt-1.5 max-w-[80ch] text-ink-600">{sub}</div>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}

/** A titled region of a page. */
export function Section({ title, aside, children, className, id }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; id?: string }) {
  return (
    <section className={className} id={id} aria-labelledby={title && id ? `${id}-h` : undefined}>
      {(title || aside) && (
        <div className="mb-2.5 flex items-baseline justify-between gap-3">
          {title && <h2 id={id ? `${id}-h` : undefined} className="text-[15px] font-semibold text-ink-950">{title}</h2>}
          {aside && <div className="text-small">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  );
}
