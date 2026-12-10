import { Fragment, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { toneClasses, type Tone } from "../lib/advisor";

export function Logo({ dark = false, size = 28, iconOnly = false }: { dark?: boolean; size?: number; iconOnly?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="9" fill={dark ? "#3659D9" : "#0E1726"} fillOpacity={dark ? 0.2 : 1} />
        <path d="M9 11.5c0-1.4 1.1-2.5 2.5-2.5h9c1.4 0 2.5 1.1 2.5 2.5v6c0 1.4-1.1 2.5-2.5 2.5H15l-3.6 3v-3c-1.3-.1-2.4-1.2-2.4-2.5v-6Z"
          fill="none" stroke={dark ? "#93A7F5" : "#34D399"} strokeWidth="1.8" strokeLinejoin="round" />
        <path d="m13 14.6 2 2 4-4" fill="none" stroke={dark ? "#F7F7FA" : "#fff"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {!iconOnly && <span className={`font-display text-[19px] font-semibold tracking-tight ${dark ? "text-fg" : "text-ink"}`}>Servix</span>}
    </span>
  );
}

export function Pill({ tone, children, className = "" }: { tone: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-medium whitespace-nowrap ${toneClasses[tone]} ${className}`}>
      {children}
    </span>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`surface rounded-2xl border hairline ${className}`}>{children}</div>;
}

/** Card-level heading: a Manrope title with an optional quiet hint on the right. */
export function SectionTitle({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-4 flex items-baseline justify-between gap-3">
      <h3 className="font-display text-[15.5px] font-semibold tracking-tight text-fg">{children}</h3>
      {hint && <span className="text-[12.5px] text-fg-3">{hint}</span>}
    </div>
  );
}

/** Page-level section heading in the landing page's rhythm: a small editorial label above a Manrope title. */
export function SectionHeader({ eyebrow, title, hint, action, id }: {
  eyebrow?: string; title: ReactNode; hint?: ReactNode; action?: ReactNode; id?: string;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
      <div className="min-w-0">
        {eyebrow && <p className="eyebrow mb-1.5">{eyebrow}</p>}
        <h2 id={id} className="font-display text-[19px] font-semibold tracking-tight text-fg">{title}</h2>
        {hint && <p className="mt-1 max-w-[680px] text-[14px] leading-relaxed text-fg-2">{hint}</p>}
      </div>
      {action}
    </div>
  );
}

/** Scrolling page body with the cockpit's standard content width and section spacing. */
export function PageBody({ children, width = "max-w-[1200px]" }: { children: ReactNode; width?: string }) {
  return <div className="scroll-thin h-full overflow-y-auto"><div className={`mx-auto ${width} space-y-10 px-8 pb-14 pt-8`}>{children}</div></div>;
}

type BtnKind = "primary" | "secondary" | "ghost" | "danger";
const btn: Record<BtnKind, string> = {
  primary: "bg-brand text-[#1c0d03] hover:bg-brand-soft font-semibold shadow-[0_8px_20px_-14px_rgba(255,135,62,0.3)]",
  secondary: "bg-white/[0.06] text-fg hover:bg-white/[0.1] border hairline",
  ghost: "text-fg-2 hover:text-fg hover:bg-white/[0.06]",
  danger: "bg-[#e5484d]/[0.16] text-[#ffc4c6] ring-1 ring-inset ring-[#e5484d]/45 hover:bg-[#e5484d]/[0.26] font-medium",
};
export function Button({ kind = "secondary", children, onClick, disabled, busy, title, className = "", type = "button" }: {
  kind?: BtnKind; children: ReactNode; onClick?: () => void; disabled?: boolean; busy?: boolean; title?: string;
  className?: string; type?: "button" | "submit";
}) {
  return (
    <button type={type} title={title} onClick={onClick} disabled={disabled || busy}
      className={`focus-ring inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3.5 py-2 text-[14px] transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${btn[kind]} ${className}`}>
      {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

// Ticket urgency and customer mood: one shared, compact badge style so the two never run together as plain text.
// Colour semantics: urgent/angry use the crimson warning tint, frustrated orange, medium a muted amber,
// positive blue, and low/neutral stay quiet.
const URGENCY_STYLE: Record<string, [string, string]> = {
  high: ["High", "bg-[#e5484d]/[0.14] text-[#ff9599] ring-[#e5484d]/40"],
  medium: ["Medium", "bg-[#e9bf74]/[0.10] text-[#e9c27a] ring-[#e9bf74]/25"],
  low: ["Low", "bg-white/[0.05] text-fg-2 ring-white/10"],
};
const MOOD_STYLE: Record<string, [string, string]> = {
  angry: ["Angry", "bg-[#e5484d]/[0.14] text-[#ff9599] ring-[#e5484d]/40"],
  frustrated: ["Frustrated", "bg-[#ff873e]/[0.12] text-[#ffab78] ring-[#ff873e]/30"],
  neutral: ["Neutral", "bg-white/[0.05] text-fg-2 ring-white/10"],
  positive: ["Positive", "bg-[#3659d9]/[0.16] text-[#a4b5f7] ring-[#3659d9]/35"],
};
function MetaBadge({ style, testId }: { style: [string, string]; testId: string }) {
  return (
    <span data-testid={testId} className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[12.5px] font-medium ring-1 ring-inset ${style[1]}`}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-80" />{style[0]}
    </span>
  );
}
export function UrgencyBadge({ value }: { value: string }) {
  return <MetaBadge testId="urgency-badge" style={URGENCY_STYLE[value] ?? [value, URGENCY_STYLE.low[1]]} />;
}
export function MoodBadge({ value }: { value: string }) {
  return <MetaBadge testId="mood-badge" style={MOOD_STYLE[value] ?? [value, MOOD_STYLE.neutral[1]]} />;
}

// Masked values arrive from the server already masked: phones as "••••••3852", registrations as "KA05••56", the same
// forms inside message text. Nothing hidden ever reaches the browser. The bullet character is a small, low-set glyph in
// Inter (about 4.4 px of ink in a 7.9 px advance at 14 px, centred ~1 px below the digits' centre), so runs of it look
// loose and misaligned. Each masked token is drawn instead with evenly sized CSS dots (.mask-dots in index.css) centred
// on the digit midline, and read to screen readers as a short description. Text around the tokens is left as it is.
// kind: "phone" for a phone-number field, "registration" for a registration field, "text" for free text.
type MaskKind = "phone" | "registration" | "text";
const MASKED = /(?<![A-Za-z0-9])([A-Z0-9]{4})••([A-Z0-9]{2})(?![A-Za-z0-9])|(•+)(\d+)|•{2,}/g;
const HIDDEN: Record<MaskKind, string> = { phone: "phone number hidden", registration: "vehicle registration hidden", text: "hidden characters" };

export function MaskedValue({ value, kind = "text" }: { value: string; kind?: MaskKind }) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of value.matchAll(MASKED)) {
    const [token, regStart, regEnd, run, digits] = m, at = m.index;
    if (at > last) out.push(<Fragment key={`t${last}`}>{value.slice(last, at)}</Fragment>);
    const t = regStart
      ? { type: "registration", label: `vehicle registration starting ${regStart} and ending ${regEnd}, partly hidden`, before: regStart, dots: 2, after: regEnd }
      : digits
        ? { type: kind === "phone" ? "phone" : "number", label: kind === "phone" ? `phone number ending in ${digits}` : `number ending in ${digits}, partly hidden`, before: "", dots: run.length, after: digits }
        : { type: kind === "text" ? "hidden" : kind, label: HIDDEN[kind], before: "", dots: token.length, after: "" };
    out.push(
      <span key={`m${at}`} className="whitespace-nowrap">
        <span className="sr-only">{t.label}</span>
        <span aria-hidden="true" data-testid="masked-value" data-kind={t.type}>
          {t.before}
          <span className="mask-dots" data-dots={t.dots} data-lead={t.before ? "" : undefined} data-trail={t.after ? "" : undefined}>
            {Array.from({ length: t.dots }, (_, k) => <span key={k} />)}
          </span>
          {t.after}
        </span>
      </span>,
    );
    last = at + token.length;
  }
  if (last < value.length) out.push(<Fragment key={`t${last}`}>{value.slice(last)}</Fragment>);
  return <>{out}</>;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border hairline bg-white/[0.06] px-1.5 py-0.5 font-sans text-[11px] text-fg-2">{children}</kbd>;
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      {icon && <div className="mb-1 text-fg-3">{icon}</div>}
      <p className="font-display text-[16.5px] font-semibold tracking-tight text-fg">{title}</p>
      {children && <div className="max-w-sm text-[14px] leading-relaxed text-fg-2">{children}</div>}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "error" | "ok"; children: ReactNode }) {
  const cls = tone === "error" ? "border-[#6a2428] bg-[#24100f] text-[#ffc9cb]"
    : tone === "ok" ? "border-[#2d3f86] bg-[#121a33] text-[#c9d4fb]" : "border-[#2a3142] bg-[#141823] text-[#d3d8e3]";
  return <div role={tone === "error" ? "alert" : "status"} className={`rounded-lg border px-3.5 py-2.5 text-[14px] leading-relaxed ${cls}`}>{children}</div>;
}
