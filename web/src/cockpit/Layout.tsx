import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, CalendarDays, Inbox, LayoutGrid, Library, Settings, ShieldAlert, Tag, HelpCircle, X, BookOpen, Compass, Keyboard, RotateCw, WifiOff,
} from "lucide-react";
import { Logo, Kbd, Button } from "../components/ui";
import { CockpitLoader, PaneSkeleton } from "../components/CockpitLoader";
import { tourState } from "../lib/prefs";
import { CockpitProvider, useCockpit } from "./data";
import Tour from "./Tour";

const WORKSPACE = [
  { to: "/app/inbox", label: "Service inbox", icon: Inbox, key: "1", tour: "inbox" },
  { to: "/app/overview", label: "Overview", icon: LayoutGrid, key: "2", tour: "overview" },
  { to: "/app/appointments", label: "Appointments", icon: CalendarDays, key: "3", tour: "appointments" },
  { to: "/app/escalations", label: "Urgent", icon: ShieldAlert, key: "4", tour: "urgent" },
  { to: "/app/sales", label: "Sales leads", icon: Tag, key: "5", tour: "sales" },
];
const SETUP = [
  { to: "/app/activity", label: "AI activity", icon: Activity, key: "6", tour: "activity" },
  { to: "/app/settings", label: "Settings", icon: Settings, key: "7", tour: "settings" },
];
const NAV = [...WORKSPACE, ...SETUP];

export const TITLES: Record<string, [string, string, string]> = {
  inbox: ["Service inbox", "Customer conversations and what to do next", "Workspace"],
  samples: ["Sample conversations", "Supplied with the Trackaroo assignment. Pick one for Servix to read", "Assignment samples"],
  overview: ["Overview", "Today at a glance", "Workspace"],
  appointments: ["Appointments", "Requested and booked service slots", "Workspace"],
  escalations: ["Urgent", "Legal threats, safety concerns and upset customers", "Workspace"],
  sales: ["Sales leads", "Customers who showed interest in buying", "Workspace"],
  activity: ["AI activity", "Technical details for supervisors", "For managers"],
  settings: ["Settings", "How this workspace is set up", "For managers"],
};

export function isTyping(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
}

function Shell() {
  const nav = useNavigate();
  const loc = useLocation();
  const { metrics, records, threads, error, loading, refresh } = useCockpit();
  const [shortcuts, setShortcuts] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [tour, setTour] = useState(false);
  const helpRef = useRef<HTMLDivElement>(null);
  const section = loc.pathname.split("/")[2] || "inbox";
  const [title, subtitle, group] = TITLES[section] ?? TITLES.inbox;
  const urgentOpen = Object.values(records).filter((r) => r.ticket.escalation.escalate && r.handover.status !== "with_human").length;

  // The tour waits until the workspace is on screen, so its spotlights have something to point at.
  useEffect(() => { if (!loading && !tourState.completed()) { const t = setTimeout(() => setTour(true), 500); return () => clearTimeout(t); } }, [loading]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tour || isTyping(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      const hit = NAV.find((n) => n.key === e.key);
      if (hit) { e.preventDefault(); nav(hit.to); }
      if (e.key === "b") { e.preventDefault(); nav("/app/samples"); }
      if (e.key === "?") { e.preventDefault(); setShortcuts((h) => !h); }
      if (e.key === "Escape") { setShortcuts(false); setHelpOpen(false); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nav, tour]);

  useEffect(() => {
    if (!helpOpen) return;
    const close = (e: MouseEvent) => { if (!helpRef.current?.contains(e.target as Node)) setHelpOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [helpOpen]);

  const aiReady = metrics?.config.llm_enabled;
  // First visit only: the shell waits for its workspace behind the branded loader (same layout, no jump).
  if (loading) return <CockpitLoader pathname={loc.pathname} />;
  const unreachable = !!error && !metrics && threads.length === 0;

  const item = ({ to, label, icon: Icon, key, tour: t }: (typeof NAV)[number]) => (
    <NavLink key={to} to={to} data-tour={t} title={`${label} (${key})`}
      className={({ isActive }) => `focus-ring group relative flex items-center justify-center gap-3 rounded-xl px-3 py-2.5 text-[14px] transition-colors xl:justify-start xl:py-2 ${
        isActive ? "bg-[#3659d9]/[0.16] text-fg ring-1 ring-inset ring-[#3659d9]/30" : "text-fg-2 hover:bg-white/[0.04] hover:text-fg"}`}>
      {({ isActive }) => (<>
        {isActive && <span aria-hidden className="absolute inset-y-2 left-0 w-[3px] rounded-r bg-crescent" />}
        <Icon className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-accent" : "text-fg-3 group-hover:text-fg-2"}`} strokeWidth={1.8} />
        <span className="sr-only flex-1 xl:not-sr-only">{label}</span>
        {to === "/app/escalations" && urgentOpen > 0 && (
          <span className="absolute right-1.5 top-1 grid h-5 min-w-5 place-items-center rounded-full bg-crimson px-1.5 text-[11px] font-semibold text-white xl:static">{urgentOpen}</span>
        )}
      </>)}
    </NavLink>
  );

  return (
    <div className="cockpit-sky flex h-screen min-h-[620px] text-fg">
      <aside className="glass-chrome flex w-[76px] shrink-0 flex-col border-r hairline px-3 pb-3 pt-5 xl:w-[236px] xl:px-4">
        <Link to="/" className="focus-ring mb-7 flex justify-center rounded-lg xl:justify-start xl:px-1.5" aria-label="Servix home">
          <span className="xl:hidden"><Logo dark size={30} iconOnly /></span><span className="hidden xl:inline"><Logo dark size={30} /></span>
        </Link>
        <Link to="/app/samples" data-tour="browse" title="Browse supplied conversations (B)" aria-label="Browse conversations"
          className={`focus-ring mb-7 flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-[14px] font-semibold shadow-[0_10px_26px_-14px_rgba(255,135,62,0.22)] transition-colors ${
            section === "samples" ? "bg-brand-soft text-[#1c0d03]" : "bg-brand text-[#1c0d03] hover:bg-brand-soft"}`}>
          <Library className="h-4 w-4 shrink-0" strokeWidth={2.2} /><span className="hidden xl:inline">Browse conversations</span>
        </Link>
        <p className="eyebrow mb-2 hidden px-3 !text-fg-3 xl:block">Workspace</p>
        <nav className="space-y-1" aria-label="Workspace">{WORKSPACE.map(item)}</nav>
        <div className="mx-2 my-5 border-t hairline xl:hidden" />
        <p className="eyebrow mb-2 mt-8 hidden px-3 !text-fg-3 xl:block">For managers</p>
        <nav className="space-y-1" aria-label="For managers">{SETUP.map(item)}</nav>
        <div className="relative mt-auto" ref={helpRef}>
          {helpOpen && (
            <div className="fade-up glass-strong absolute bottom-12 left-0 w-[232px] rounded-2xl border p-1.5" role="menu">
              <a href="/help" className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] text-fg-2 hover:bg-white/[0.06] hover:text-fg" role="menuitem"><BookOpen className="h-4 w-4" />Help centre</a>
              <button onClick={() => { setHelpOpen(false); tourState.reset(); setTour(true); }} className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13.5px] text-fg-2 hover:bg-white/[0.06] hover:text-fg" role="menuitem"><Compass className="h-4 w-4" />Take the tour again</button>
              <button onClick={() => { setHelpOpen(false); setShortcuts(true); }} className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13.5px] text-fg-2 hover:bg-white/[0.06] hover:text-fg" role="menuitem"><Keyboard className="h-4 w-4" />Keyboard shortcuts</button>
              <a href="/support" className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] text-fg-2 hover:bg-white/[0.06] hover:text-fg" role="menuitem"><HelpCircle className="h-4 w-4" />Report a problem</a>
            </div>
          )}
          <button data-tour="help" onClick={() => setHelpOpen((o) => !o)} aria-expanded={helpOpen} aria-haspopup="menu"
            className="focus-ring flex w-full items-center justify-center gap-3 rounded-xl px-3 py-2.5 text-[14px] text-fg-2 hover:bg-white/[0.035] hover:text-fg xl:justify-start xl:py-2">
            <HelpCircle className="h-[18px] w-[18px] shrink-0 text-fg-3" strokeWidth={1.8} /><span className="sr-only xl:not-sr-only">Help</span>
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="glass-chrome flex h-[84px] shrink-0 items-center justify-between gap-4 border-b hairline px-8">
          <div className="min-w-0">
            <p className="eyebrow mb-1">{group}</p>
            <div className="flex min-w-0 items-baseline gap-4">
              <h1 className="shrink-0 font-serif text-[31px] font-normal leading-none tracking-[-0.01em] text-fg">{title}</h1>
              <p className="hidden truncate text-[14px] text-fg-3 lg:block">{subtitle}</p>
            </div>
          </div>
          {error && !metrics ? (
            <span className="flex items-center gap-2 rounded-full border border-[#e5484d]/40 px-3 py-1 text-[13px] text-[#ffc9cb]" role="status">
              <span className="h-2 w-2 rounded-full bg-bad" />Can't reach Servix
            </span>
          ) : (
            <span className="flex shrink-0 items-center gap-2 rounded-full border hairline bg-white/[0.03] px-3.5 py-1.5 text-[13px] text-fg-2" title={aiReady ? "Servix can read new conversations" : "AI is not configured, so Servix uses its safe rules only"}>
              <span className={`h-2 w-2 rounded-full ${metrics ? (aiReady ? "bg-ok" : "bg-warn") : "bg-fg-3"}`} />
              {!metrics ? "Connecting" : aiReady ? "Servix is ready" : "Basic mode (AI off)"}
            </span>
          )}
        </header>
        <main className="min-h-0 flex-1 overflow-hidden">{unreachable ? <Unreachable message={error} onRetry={refresh} />
          : <Suspense fallback={<PaneSkeleton />}><Outlet /></Suspense>}</main>
      </div>

      {shortcuts && <ShortcutsDialog onClose={() => setShortcuts(false)} />}
      <Tour open={tour} onClose={() => setTour(false)} />
    </div>
  );
}

// Shown when the very first workspace request fails: say what happened and offer a way forward.
function Unreachable({ message, onRetry }: { message: string; onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const retry = async () => { setBusy(true); try { await onRetry(); } finally { setBusy(false); } };
  return (
    <div className="grid h-full place-items-center px-8" role="alert" data-testid="workspace-error">
      <div className="glass sheen max-w-md rounded-2xl border p-8 text-center">
        <span className="mx-auto mb-5 grid h-12 w-12 place-items-center rounded-xl bg-[#e5484d]/[0.12] text-bad"><WifiOff className="h-5 w-5" /></span>
        <h2 className="font-serif text-[32px] font-normal leading-tight">Can't load your workspace</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-fg-2">{message}</p>
        <p className="mt-2 text-[13.5px] leading-relaxed text-fg-3">Nothing in your workspace has been lost. It is kept on the Servix server for this browser.</p>
        <div className="mt-6 flex justify-center gap-3">
          <Button kind="primary" onClick={() => void retry()} busy={busy}><RotateCw className="h-4 w-4" />Try again</Button>
          <a href="/" className="focus-ring rounded-lg border hairline px-3.5 py-2 text-[14px] text-fg-2 hover:text-fg">Back to the website</a>
        </div>
      </div>
    </div>
  );
}

function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const rows: [ReactNode, string][] = [
    [<><Kbd>1</Kbd> to <Kbd>7</Kbd></>, "Switch section"], [<Kbd>B</Kbd>, "Browse supplied conversations"],
    [<><Kbd>J</Kbd> / <Kbd>K</Kbd></>, "Next / previous conversation"], [<Kbd>/</Kbd>, "Search conversations"],
    [<Kbd>R</Kbd>, "Read the open conversation again"], [<Kbd>H</Kbd>, "Mark for service manager / return to queue"],
    [<Kbd>D</Kbd>, "Show or hide details"], [<Kbd>?</Kbd>, "Show this list"],
  ];
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/55 p-6" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" onClick={onClose}>
      <div className="fade-up glass-strong sheen w-full max-w-md rounded-2xl border p-6" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-serif text-[26px] font-normal leading-none">Keyboard shortcuts</h2>
          <button onClick={onClose} className="focus-ring rounded-md p-1 text-fg-3 hover:text-fg" aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <ul className="space-y-3 text-[14px]">
          {rows.map(([k, label], i) => <li key={i} className="flex items-center justify-between text-fg-2"><span>{label}</span><span className="flex items-center gap-1">{k}</span></li>)}
        </ul>
      </div>
    </div>
  );
}

export default function CockpitLayout() {
  return <CockpitProvider><Shell /></CockpitProvider>;
}
