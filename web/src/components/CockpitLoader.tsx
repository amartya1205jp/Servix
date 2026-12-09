// Branded loading for the cockpit. Shown only while the cockpit bundle or the first workspace data is
// genuinely loading: never on screen changes inside the cockpit. Nothing is delayed to show it.
//
// - The obsidian backdrop appears at once, so leaving the light landing page is a soft cross-fade, not a flash.
// - The skeleton and illustration fade in only after ~220 ms; quick loads never show them.
// - One "session" spans the bundle stage (Suspense fallback) and the data stage (cockpit shell), so the
//   hand-over between them does not restart the fade or the animation.
// - Each cockpit entry rotates to the next motif. Reduced motion: everything is static (see index.css).
import { Component, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

type Motif = { id: string; message: string; art: ReactNode };

const STROKE = "#93A7F5";
const MOTIFS: Motif[] = [
  { id: "bubble", message: "Organising customer conversations", art: (
    <g className="m-float">
      <path d="M14 20c0-3.3 2.7-6 6-6h24c3.3 0 6 2.7 6 6v15c0 3.3-2.7 6-6 6H30l-8 7v-7h-2c-3.3 0-6-2.7-6-6V20Z" fill="rgba(54,89,217,0.14)" stroke={STROKE} strokeWidth="1.8" strokeLinejoin="round" />
      <circle className="m-dot" cx="24" cy="27.5" r="2.4" fill="#F7F7FA" />
      <circle className="m-dot m-dot-2" cx="32" cy="27.5" r="2.4" fill="#F7F7FA" />
      <circle className="m-dot m-dot-3" cx="40" cy="27.5" r="2.4" fill="#F7F7FA" />
    </g>) },
  { id: "car", message: "Checking vehicle records", art: (
    <g>
      <defs>
        <linearGradient id="ldr-sweep" x1="0" x2="1"><stop offset="0" stopColor="#3659D9" stopOpacity="0" /><stop offset="0.5" stopColor="#93A7F5" stopOpacity="0.85" /><stop offset="1" stopColor="#3659D9" stopOpacity="0" /></linearGradient>
        <clipPath id="ldr-clip"><rect x="8" y="14" width="48" height="36" rx="6" /></clipPath>
      </defs>
      <path d="M9 39.5h4.2a5.6 5.6 0 0 1 11.2 0h15.2a5.6 5.6 0 0 1 11.2 0H55v-6.2c0-1.9-1.3-3.5-3.1-3.9l-6.6-1.6-6.4-6.6a5 5 0 0 0-3.6-1.5H24.6a5 5 0 0 0-4 2l-4.6 6.1-3.6.7A3.5 3.5 0 0 0 9 33.9v5.6Z"
        fill="rgba(54,89,217,0.1)" stroke="#E6E8EE" strokeWidth="1.7" strokeLinejoin="round" />
      <circle cx="18.8" cy="40" r="3.9" fill="none" stroke="#E6E8EE" strokeWidth="1.7" />
      <circle cx="45.2" cy="40" r="3.9" fill="none" stroke="#E6E8EE" strokeWidth="1.7" />
      <g clipPath="url(#ldr-clip)"><rect className="m-sweep" x="28" y="14" width="8" height="36" fill="url(#ldr-sweep)" /></g>
    </g>) },
  { id: "calendar", message: "Getting appointments ready", art: (
    <g className="m-float">
      <rect x="13" y="16" width="38" height="34" rx="7" fill="rgba(54,89,217,0.1)" stroke="#E6E8EE" strokeWidth="1.7" />
      <path d="M13 25h38" stroke="#E6E8EE" strokeWidth="1.7" />
      <path d="M22 12v7M42 12v7" stroke="#E6E8EE" strokeWidth="1.7" strokeLinecap="round" />
      <circle cx="44.5" cy="20.5" r="1.6" fill="#FF873E" />
      <path className="m-draw" d="m24.5 37.5 5 5 10-10" fill="none" stroke={STROKE} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </g>) },
  { id: "gear", message: "Preparing your service desk", art: (
    <g>
      <g className="m-spin">
        {Array.from({ length: 8 }, (_, i) => <rect key={i} x="29.5" y="11" width="5" height="8" rx="1.5" fill="#E6E8EE" transform={`rotate(${i * 45} 32 32)`} />)}
        <circle cx="32" cy="32" r="13" fill="#10131B" stroke="#E6E8EE" strokeWidth="1.8" />
        <circle cx="32" cy="32" r="5" fill="none" stroke={STROKE} strokeWidth="1.8" />
      </g>
    </g>) },
  { id: "sparkle", message: "Getting Servix ready to read", art: (
    <g>
      <circle className="m-ring" cx="30" cy="34" r="17" fill="none" stroke={STROKE} strokeOpacity="0.5" strokeWidth="1.2" />
      <path className="m-twinkle" d="M30 18c1.1 7.6 4.4 10.9 12 12-7.6 1.1-10.9 4.4-12 12-1.1-7.6-4.4-10.9-12-12 7.6-1.1 10.9-4.4 12-12Z" fill="#F7F7FA" />
      <path className="m-twinkle m-twinkle-2" d="M46 12c.5 3.3 1.9 4.7 5 5-3.1.3-4.5 1.7-5 5-.5-3.3-1.9-4.7-5-5 3.1-.3 4.5-1.7 5-5Z" fill="#FF873E" />
    </g>) },
];

const KEY = "servix.loader.v1";
let session: { start: number; motif: number; endedAt: number | null; mounted: number } | null = null;

function begin(pathname: string) {
  const now = performance.now();
  if (!session || (session.mounted === 0 && session.endedAt !== null && now - session.endedAt > 80)) {
    let n = 0;
    try { n = (Number(localStorage.getItem(KEY)) || 0) + 1; localStorage.setItem(KEY, String(n)); } catch { /* private mode */ }
    // Appointments always opens on the calendar; everything else rotates per cockpit entry.
    const motif = pathname.startsWith("/app/appointments") ? 2 : n % MOTIFS.length;
    session = { start: now, motif, endedAt: null, mounted: 0 };
  }
  return session;
}

export type LoaderLayout = "inbox" | "samples" | "page";
export const layoutFor = (pathname: string): LoaderLayout =>
  /^\/app\/samples(\/.*)?$/.test(pathname) ? "samples"
    : /^\/app(\/inbox(\/.*)?)?\/?$/.test(pathname) ? "inbox" : "page";

// Timing shared by every skeleton: it fades in only if loading is still going after CONTENT_DELAY, and once
// visible it stays at least MIN_VISIBLE so it never flashes. Fast loads (and cached data) show no skeleton at all.
const CONTENT_DELAY = 220;
const MIN_VISIBLE = 900;

/** Remaining time the branded loader must stay up so it is not a flash (0 if its content never became visible). */
function holdRemaining(): number {
  if (!session) return 0;
  const visibleAt = session.start + CONTENT_DELAY, now = performance.now();
  return now < visibleAt ? 0 : Math.max(0, visibleAt + MIN_VISIBLE - now);
}

/** True while `loading`, plus the remaining minimum display time of the branded loader. */
export function useLoaderHold(loading: boolean): boolean {
  const [, tick] = useState(0);
  const ms = loading ? 0 : holdRemaining();
  useEffect(() => {
    if (ms <= 0) return;
    const t = setTimeout(() => tick((x) => x + 1), ms + 16);
    return () => clearTimeout(t);
  }, [ms > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  return loading || ms > 0;
}

/** Same rule for in-page skeletons: show while loading, and once visible keep it for MIN_VISIBLE. */
export function useMinVisible(loading: boolean, delay = 160, min = 850): boolean {
  const started = useRef<number | null>(null);
  const [, tick] = useState(0);
  if (loading && started.current === null) started.current = performance.now();
  let hold = 0;
  if (!loading && started.current !== null) {
    const visibleAt = started.current + delay, now = performance.now();
    hold = now < visibleAt ? 0 : Math.max(0, visibleAt + min - now);
    if (hold === 0) started.current = null;
  }
  useEffect(() => {
    if (hold <= 0) return;
    const t = setTimeout(() => tick((x) => x + 1), hold + 16);
    return () => clearTimeout(t);
  }, [hold > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  return loading || hold > 0;
}

export function CockpitLoader({ pathname = typeof window !== "undefined" ? window.location.pathname : "/app" }: { pathname?: string }) {
  const [s] = useState(() => begin(pathname));
  const [elapsed] = useState(() => performance.now() - s.start);
  useEffect(() => {
    s.mounted += 1;
    return () => { s.mounted -= 1; if (s.mounted === 0) s.endedAt = performance.now(); };
  }, [s]);
  const motif = MOTIFS[s.motif];
  const continuing = elapsed > 40;           // handed over from an earlier stage: no second fade
  const vars = {
    "--loader-delay": `${Math.max(0, CONTENT_DELAY - elapsed)}ms`,
    "--loader-phase": `${-Math.round(elapsed)}ms`,
  } as CSSProperties;
  const layout = layoutFor(pathname);

  return (
    <div className={`cockpit-sky fixed inset-0 z-[70] overflow-hidden text-fg ${continuing ? "" : "loader-backdrop"}`} style={vars}
      role="status" aria-live="polite" aria-busy="true" data-testid="cockpit-loader">
      <span className="sr-only">Loading the Servix cockpit. {motif.message}.</span>
      <div className={`flex h-full w-full ${elapsed >= CONTENT_DELAY ? "" : "loader-content"}`} aria-hidden>
        <aside className="glass-chrome flex w-[76px] shrink-0 flex-col border-r hairline px-3 pb-3 pt-5 xl:w-[236px] xl:px-4">
          <div className="mb-7 flex items-center gap-2.5 xl:px-1.5"><span className="skel h-[30px] w-[30px] rounded-[9px]" /><span className="skel hidden h-4 w-20 xl:block" /></div>
          <span className="skel mb-7 h-[42px] rounded-xl" />
          <span className="skel mb-3 hidden h-2.5 w-24 xl:block" />
          {[0, 1, 2, 3, 4].map((i) => <span key={i} className="skel mb-2 h-9 rounded-xl" style={{ opacity: 1 - i * 0.08 }} />)}
          <span className="skel mb-3 mt-6 hidden h-2.5 w-24 xl:block" />
          {[0, 1].map((i) => <span key={i} className="skel mb-2 h-9 rounded-xl opacity-70" />)}
          <span className="skel mt-auto h-9 rounded-xl opacity-60" />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="glass-chrome flex h-[84px] shrink-0 items-center justify-between border-b hairline px-8">
            <div><span className="skel mb-2.5 block h-2.5 w-20" /><span className="skel block h-7 w-56" /></div>
          </header>
          <div className="relative min-h-0 flex-1">
            {layout === "inbox" ? <InboxSkeleton /> : layout === "samples" ? <SamplesSkeleton /> : <PageSkeleton />}
            <div className="pointer-events-none absolute inset-0 grid place-items-center p-6">
              <div className="glass-strong sheen motif flex w-[320px] flex-col items-center rounded-2xl border px-7 py-7 text-center">
                <div className="relative mb-4 grid h-20 w-20 place-items-center">
                  <span className="absolute inset-0 rounded-full bg-[radial-gradient(closest-side,rgba(54,89,217,0.22),transparent)]" />
                  <svg viewBox="0 0 64 64" className="relative h-16 w-16">{motif.art}</svg>
                </div>
                <p className="font-display text-[15.5px] font-semibold tracking-tight text-fg">{motif.message}</p>
                <p className="mt-1 text-[13px] text-fg-3">Servix is setting up your workspace</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function InboxSkeleton() {
  return (
    <div className="flex h-full">
      <div className="w-[300px] shrink-0 space-y-3 border-r hairline p-4 2xl:w-[328px]">
        <span className="skel block h-10 rounded-xl" />
        <div className="flex gap-1.5">{[44, 76, 64].map((w) => <span key={w} className="skel h-7 rounded-full" style={{ width: w }} />)}</div>
        <div className="space-y-4 pt-3">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="space-y-2 border-b hairline pb-4" style={{ opacity: 1 - i * 0.15 }}>
              <div className="flex justify-between"><span className="skel h-3.5 w-28" /><span className="skel h-3 w-16" /></div>
              <span className="skel block h-3 w-full" /><span className="skel block h-3 w-4/5" />
              <span className="skel block h-5 w-24 rounded-full" />
            </div>
          ))}
        </div>
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex h-[60px] items-center border-b hairline px-7"><span className="skel h-4 w-48" /></div>
        <div className="mx-auto max-w-[760px] space-y-6 px-7 py-7">
          <span className="skel block h-[210px] rounded-2xl" />
          <span className="skel block h-16 w-3/5 rounded-2xl" />
          <span className="skel ml-auto block h-16 w-1/2 rounded-2xl" />
          <span className="skel block h-20 w-2/3 rounded-2xl" />
        </div>
      </div>
      <div className="glass hidden w-[360px] shrink-0 space-y-4 border-l p-5 lg:block 2xl:w-[400px]">
        <span className="skel block h-[260px] rounded-2xl" />
        <span className="skel block h-3 w-20" />
        <span className="skel block h-[180px] rounded-2xl" />
      </div>
    </div>
  );
}

/** Browse conversations: notice, search, filters and sample rows on the left; the conversation preview on the right. */
export function SamplesSkeleton() {
  return (
    <div className="flex h-full">
      <div className="w-[340px] shrink-0 space-y-3 border-r hairline p-4 2xl:w-[380px]">
        <span className="skel block h-[74px] rounded-xl" />
        <span className="skel block h-10 rounded-xl" />
        <div className="flex flex-wrap gap-1.5">{[46, 92, 52, 56, 96, 80].map((w, i) => <span key={i} className="skel h-7 rounded-full" style={{ width: w }} />)}</div>
        <span className="skel block h-3 w-36" />
        <div className="space-y-4 pt-2">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="space-y-2 border-b hairline pb-4" style={{ opacity: 1 - i * 0.13 }}>
              <div className="flex gap-2"><span className="skel h-3.5 w-12" /><span className="skel h-3.5 w-24" /><span className="skel h-3.5 w-14" /></div>
              <span className="skel block h-3 w-full" /><span className="skel block h-3 w-3/4" />
            </div>
          ))}
        </div>
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex h-[60px] items-center justify-between border-b hairline px-7">
          <div className="space-y-2"><span className="skel block h-4 w-48" /><span className="skel block h-3 w-72" /></div>
          <span className="skel h-10 w-40 rounded-lg" />
        </div>
        <div className="mx-auto max-w-[760px] px-7 py-7"><MessagesSkeleton /></div>
      </div>
    </div>
  );
}

/** A conversation timeline placeholder: alternating customer and dealership bubbles. */
export function MessagesSkeleton() {
  return (
    <div className="space-y-4">
      <span className="skel block h-[88px] rounded-2xl" />
      <span className="skel block h-16 w-3/5 rounded-2xl" />
      <span className="skel ml-auto block h-16 w-1/2 rounded-2xl" />
      <span className="skel block h-20 w-2/3 rounded-2xl" />
      <span className="skel ml-auto block h-14 w-2/5 rounded-2xl" />
    </div>
  );
}

function PageSkeleton() {
  return (
    <div className="mx-auto max-w-[1200px] space-y-10 px-8 pt-8">
      <div><span className="skel mb-2.5 block h-2.5 w-24" /><span className="skel block h-5 w-72" /></div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">{[0, 1, 2, 3, 4].map((i) => <span key={i} className="skel block h-[150px] rounded-2xl" />)}</div>
      <div className="grid gap-8 lg:grid-cols-[1.55fr_1fr]"><span className="skel block h-[320px] rounded-2xl" /><span className="skel block h-[320px] rounded-2xl" /></div>
    </div>
  );
}

/** In-pane placeholder in the shape of the current screen (code still downloading, or its data loading).
 *  Never covers the shell, and fades in only if loading lasts beyond a short moment. */
// Pane skeletons hand over like the branded loader: when the screen's code finishes downloading and the screen
// shows its own skeleton straight away, the second one continues the first (no restarted fade, no flicker).
let pane: { start: number; mounted: number; endedAt: number | null } | null = null;
const PANE_DELAY = 160;
const PANE_FADE = 450; // matches .loader-content in index.css

/** Joins (or starts) the pane-skeleton session. React may render a skeleton well before it reaches the screen,
 *  so the fade is set up when it is actually committed (layout effect, before paint), not at render time. */
function usePaneTiming(ref: { current: HTMLDivElement | null }) {
  useState(() => {
    const now = performance.now();
    if (!pane || (pane.mounted === 0 && pane.endedAt !== null && now - pane.endedAt > 1000)) pane = { start: now, mounted: 0, endedAt: null };
    return null;
  });
  useLayoutEffect(() => {
    const p = pane!, el = ref.current;
    p.mounted += 1;
    if (el) {
      const elapsed = performance.now() - p.start;
      el.style.setProperty("--loader-phase", `${-Math.round(elapsed)}ms`);
      // Continue the earlier skeleton's fade from where it is (a negative delay resumes mid-way); once the
      // fade has finished, show it as is.
      if (elapsed >= PANE_DELAY + PANE_FADE) el.classList.remove("loader-content");
      else el.style.setProperty("--loader-delay", `${Math.round(PANE_DELAY - elapsed)}ms`);
    }
    return () => { p.mounted -= 1; if (p.mounted === 0) p.endedAt = performance.now(); };
  }, [ref]);
}

export function PaneSkeleton({ label = "Loading", layout }: { label?: string; layout?: LoaderLayout }) {
  const { pathname } = useLocation();
  const shape = layout ?? layoutFor(pathname);
  const ref = useRef<HTMLDivElement>(null);
  usePaneTiming(ref);
  return (
    <div ref={ref} className="loader-content h-full" style={{ "--loader-delay": `${PANE_DELAY}ms` } as CSSProperties} role="status" aria-busy="true" data-testid="pane-loading">
      <span className="sr-only">{label}</span>
      <div aria-hidden className="h-full">{shape === "samples" ? <SamplesSkeleton /> : shape === "inbox" ? <InboxSkeleton /> : <PageSkeleton />}</div>
    </div>
  );
}

/** Catches a failed cockpit download (for example a lost connection) and offers a way forward. */
export class LoadErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (!this.state.failed) return this.props.children;
    const inCockpit = window.location.pathname.startsWith("/app");
    return (
      <div className={`grid min-h-screen place-items-center px-6 ${inCockpit ? "cockpit-sky text-fg" : "bg-paper text-ink"}`} role="alert">
        <div className={`max-w-md rounded-2xl border p-8 text-center ${inCockpit ? "glass-strong" : "border-[#0e1726]/10 bg-white"}`}>
          <p className="font-serif text-[34px] leading-tight">Servix didn't finish loading</p>
          <p className={`mt-3 text-[15px] leading-relaxed ${inCockpit ? "text-fg-2" : "text-ink-2"}`}>
            Part of the app couldn't be downloaded. This is usually a dropped connection or a new version being published. Reloading normally fixes it.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <button onClick={() => window.location.reload()} className="focus-ring rounded-xl bg-brand px-5 py-2.5 text-[14.5px] font-semibold text-[#1c0d03] hover:bg-brand-soft">Reload</button>
            <a href="/" className={`focus-ring rounded-xl border px-5 py-2.5 text-[14.5px] ${inCockpit ? "hairline text-fg-2 hover:text-fg" : "border-[#0e1726]/15 text-ink-2"}`}>Back to the website</a>
          </div>
        </div>
      </div>
    );
  }
}
