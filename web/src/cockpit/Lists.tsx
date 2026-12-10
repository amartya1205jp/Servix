import { Fragment, useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, CalendarCheck2, Check, CheckCheck, ClipboardCopy, Hourglass, MessageSquareQuote, ShieldAlert, Tag,
  ThumbsDown, ThumbsUp, Undo2, UserRound, Eye, Send,
} from "lucide-react";
import { ApiError } from "../lib/api";
import {
  ESCALATION_LABEL, MANAGER_NOTICE, REQUEST_LABEL, SALES_STATUS, fmtTime, nextStepFor, priority, slotText, statusOf,
} from "../lib/advisor";
import type { AppointmentState, SalesOpportunity, SalesStatus, TicketRecord } from "../lib/types";
import { Button, Card, Empty, MaskedValue, Notice, PageBody, Pill, SectionHeader } from "../components/ui";
import { useCockpit } from "./data";

const prio = (r: TicketRecord) => priority(r.ticket, r.handover, r.advice?.appointment);

function OpenLink({ id, msg }: { id: string; msg?: string }) {
  return (
    <Link to={`/app/inbox/${id}${msg ? `?msg=${msg}` : ""}`} className="focus-ring inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-[13px] font-medium text-accent hover:bg-white/[0.05]">
      Open<ArrowRight className="h-3.5 w-3.5" />
    </Link>
  );
}

/** A row of jump links that summarise a page's groups. */
function Summary({ items }: { items: { id: string; label: string; count: number; icon: ReactNode; accent: string }[] }) {
  return (
    <div className={`grid gap-4 sm:grid-cols-2 ${items.length === 4 ? "xl:grid-cols-4" : "lg:grid-cols-3"}`}>
      {items.map((g) => (
        <a key={g.id} href={`#${g.id}`} className={`focus-ring lift glass flex items-center gap-4 rounded-2xl border p-5 hover:border-white/15 ${g.count ? "" : "opacity-60"}`}>
          <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${g.accent}`}>{g.icon}</span>
          <span className="min-w-0">
            <span className="block font-serif text-[34px] leading-none text-fg">{g.count}</span>
            <span className="mt-1 block truncate text-[13px] text-fg-2">{g.label}</span>
          </span>
        </a>
      ))}
    </div>
  );
}

// --------------------------------------------------------------------------- Appointments
export function Appointments() {
  const { records } = useCockpit();
  const recs = Object.values(records).filter((r) => r.advice?.appointment);
  const of = (s: AppointmentState) => recs.filter((r) => r.advice.appointment?.state === s);
  const groups = [
    { id: "needs-person", eyebrow: "Needs a person", title: "Booking needs a person", short: "Needs a person",
      icon: <AlertTriangle className="h-5 w-5" />, accent: "bg-[#2b1a0e] text-dawn",
      hint: "A booking step failed or was not attempted. Each row says why and what to do.", items: of("needs_intervention") },
    { id: "tell-customer", eyebrow: "Let the customer know", title: "Booked, not yet confirmed in the conversation", short: "Booked, tell the customer",
      icon: <CalendarCheck2 className="h-5 w-5" />, accent: "bg-[#141c38] text-ok",
      hint: "The slot the customer asked for is booked, and no dealership message has confirmed it yet.", items: of("booked_unconfirmed") },
    { id: "confirmed", eyebrow: "Nothing to do", title: "Booked and already confirmed", short: "Booked and confirmed",
      icon: <CheckCheck className="h-5 w-5" />, accent: "bg-[#181c26] text-fg-2",
      hint: "A dealership message after the customer's final choice already confirmed this time.", items: of("booked_confirmed") },
    { id: "waiting", eyebrow: "Waiting", title: "Waiting for the customer", short: "Waiting for the customer",
      icon: <Hourglass className="h-5 w-5" />, accent: "bg-[#211d14] text-warn",
      hint: "Nothing was booked. The customer still has to choose a time, or be offered one.", items: of("awaiting_customer") },
  ];
  return (
    <PageBody>
      {recs.length === 0 ? <Card><Empty icon={<CalendarCheck2 className="h-7 w-7" />} title="No appointment requests yet">Read conversations in the inbox to see them here.</Empty></Card> : (
        <Summary items={groups.map((g) => ({ id: g.id, label: g.short, count: g.items.length, icon: g.icon, accent: g.accent }))} />
      )}
      {groups.filter((g) => g.items.length).map((g) => (
        <section key={g.id} id={g.id} className="scroll-mt-6" aria-labelledby={`${g.id}-h`} data-group={g.id}>
          <SectionHeader eyebrow={g.eyebrow} id={`${g.id}-h`} title={<>{g.title} <span className="font-normal text-fg-3">· {g.items.length}</span></>} hint={g.hint} />
          <Card className="overflow-hidden">
            <table className="w-full table-fixed text-left text-[14px]">
              <colgroup><col className="w-[21%]" /><col className="w-[13%]" /><col className="w-[15%]" /><col className="w-[14%]" /><col /><col className="w-[96px]" /></colgroup>
              <thead className="text-[12px] font-medium text-fg-3"><tr className="border-b hairline bg-white/[0.02]">
                <th className="px-5 py-3 font-medium">Customer request</th><th className="font-medium">Vehicle</th><th className="font-medium">Customer asked for</th>
                <th className="font-medium">Booking</th><th className="font-medium">Next step</th><th /></tr></thead>
              <tbody>
                {g.items.map((r) => {
                  const t = r.ticket;
                  const step = nextStepFor(r);
                  return (
                    <tr key={r.thread_id} className="border-b hairline align-top transition-colors last:border-0 hover:bg-white/[0.03]" data-thread={r.thread_id}>
                      <td className="px-5 py-3.5"><p className="font-medium text-fg">{REQUEST_LABEL[t.intent]}</p><p className="text-[12.5px] text-fg-3">Sample {r.thread_id} · {t.customer_id ?? "new customer"}</p></td>
                      <td className="py-3.5 text-fg-2">{t.vehicle.model ?? "Not known"}</td>
                      <td className="py-3.5 text-fg-2">{slotText(t) || "Not given"}</td>
                      <td className="py-3.5 text-fg-2">{t.booking.status === "booked" ? <span className="text-ok">{t.booking.slot_id} · {t.booking.ticket_id}</span> : "Not booked"}</td>
                      <td className="py-3.5 pr-3">
                        <p className="text-fg" data-testid="next-step">{step.text}</p>
                        {step.evidence && (
                          <Link to={`/app/inbox/${r.thread_id}?msg=${step.evidence.message_id}`} className="focus-ring mt-1 block rounded text-[12.5px] leading-snug text-fg-3 hover:text-fg-2">
                            <MessageSquareQuote className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />{step.evidence.sender === "dealer" ? "Dealership" : "Customer"}: “<MaskedValue value={step.evidence.quote} />”
                          </Link>
                        )}
                        {g.id === "needs-person" && step.detail && <p className="mt-1 text-[12.5px] text-fg-3">{step.detail}</p>}
                      </td>
                      <td className="py-3 pr-4 text-right"><OpenLink id={r.thread_id} msg={step.evidence?.message_id} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Card>
        </section>
      ))}
    </PageBody>
  );
}

// --------------------------------------------------------------------------- Urgent (escalations)
export function Escalations() {
  const { records } = useCockpit();
  const recs = Object.values(records).filter((r) => r.ticket.escalation.escalate).sort((a, b) => prio(a) - prio(b));
  const open = recs.filter((r) => r.handover.status !== "with_human");
  const done = recs.filter((r) => r.handover.status === "with_human");
  return (
    <PageBody>
      <p className="max-w-[760px] text-[15px] leading-relaxed text-fg-2">Customers who are angry, mention legal or police action, or describe a safety risk. They are ordered legal threat first, then safety risk, then anger.
        Marking one for the service manager is a note in this workspace only: Servix doesn't contact anyone, so tell your manager yourself.</p>
      {recs.length === 0 && <Card><Empty icon={<ShieldAlert className="h-7 w-7" />} title="No urgent conversations">Nothing needs a manager right now.</Empty></Card>}
      {open.length > 0 && (
        <section aria-labelledby="urgent-open">
          <SectionHeader eyebrow="Act now" id="urgent-open" title={<>Needs a manager now <span className="font-normal text-fg-3">· {open.length}</span></>} />
          <div className="grid gap-5 lg:grid-cols-2">{open.map((r) => <EscalationCard key={r.thread_id} r={r} />)}</div>
        </section>
      )}
      {done.length > 0 && (
        <section aria-labelledby="urgent-done">
          <SectionHeader eyebrow="Marked" id="urgent-done" title={<>Marked for manager <span className="font-normal text-fg-3">· {done.length}</span></>}
            hint="Marked in this workspace only. Nobody was notified." />
          <div className="grid gap-5 lg:grid-cols-2">{done.map((r) => <EscalationCard key={r.thread_id} r={r} />)}</div>
        </section>
      )}
    </PageBody>
  );
}

function EscalationCard({ r }: { r: TicketRecord }) {
  const { handover } = useCockpit();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const t = r.ticket;
  const quotes = r.evidence.find((e) => e.key === "escalation")?.sources ?? [];
  const marked = r.handover.status === "with_human";
  const act = async () => {
    setBusy(true); setErr(null);
    try { setMsg(await handover(r.thread_id, marked ? "release" : "take")); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Could not update."); } finally { setBusy(false); }
  };
  return (
    <Card className={`relative overflow-hidden p-5 ${marked ? "opacity-90" : ""}`}>
      <span aria-hidden className={`absolute inset-y-0 left-0 w-[3px] ${marked ? "bg-[#8b7fd1]" : "bg-crimson"}`} />
      <div className="mb-4 flex items-center justify-between gap-3">
        <Pill tone={marked ? "manager" : "urgent"}><ShieldAlert className="h-3.5 w-3.5" />{marked ? "Marked for manager" : ESCALATION_LABEL[t.escalation.reason]}</Pill>
        <span className="truncate text-[12.5px] text-fg-3">Sample {r.thread_id} · {REQUEST_LABEL[t.intent]}</span>
      </div>
      {quotes.slice(0, 2).map((q, i) => (
        <blockquote key={i} className="mb-2 rounded-xl border-l-2 border-[#e5484d]/50 bg-white/[0.035] px-4 py-2.5 text-[14.5px] leading-relaxed text-fg">“<MaskedValue value={q.quote} />”
          <span className="mt-1 block text-[12px] text-fg-3">Customer · {fmtTime(q.ts)}</span></blockquote>
      ))}
      <p className="mb-4 mt-4 text-[14.5px] text-fg"><span className="text-fg-3">Next step: </span>{nextStepFor(r).text}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button kind={marked ? "secondary" : "danger"} onClick={act} busy={busy}>
          {marked ? <><Undo2 className="h-4 w-4" />Return to queue</> : <><UserRound className="h-4 w-4" />Mark for service manager</>}
        </Button>
        <Link to={`/app/inbox/${r.thread_id}`} className="focus-ring rounded-lg px-3 py-2 text-[14px] text-fg-2 hover:bg-white/[0.05] hover:text-fg">Open conversation</Link>
      </div>
      {marked && <p className="mt-3 text-[12.5px] text-fg-3">{r.handover.at ? `Marked ${fmtTime(r.handover.at)}. ` : ""}{MANAGER_NOTICE}</p>}
      {msg && !marked && <p className="mt-3 text-[12.5px] text-fg-3" role="status">{msg}</p>}
      {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}
    </Card>
  );
}

// --------------------------------------------------------------------------- Sales opportunities
const STATUS_ICON: Record<SalesStatus, ReactNode> = {
  new: <Tag className="h-5 w-5" />, reviewed: <Eye className="h-5 w-5" />, follow_up: <Send className="h-5 w-5" />,
  qualified: <ThumbsUp className="h-5 w-5" />, not_qualified: <ThumbsDown className="h-5 w-5" />,
};
const STATUS_ACCENT: Record<SalesStatus, string> = {
  new: "bg-[#2b1a0e] text-dawn", reviewed: "bg-[#181c26] text-fg-2", follow_up: "bg-[#141c38] text-ok",
  qualified: "bg-[#1d1a31] text-violet", not_qualified: "bg-[#181c26] text-fg-3",
};

export function Sales() {
  const { records } = useCockpit();
  const { hash } = useLocation();
  const [filter, setFilter] = useState<SalesStatus | "all">("all");
  const opps = Object.values(records).filter((r) => r.sales).sort((a, b) => b.processed_at.localeCompare(a.processed_at));
  const count = (s: SalesStatus) => opps.filter((r) => r.sales!.status === s).length;
  useEffect(() => { if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" }); }, [hash, opps.length]);
  const shown = SALES_STATUS.filter((s) => filter === "all" || filter === s.id);

  return (
    <PageBody>
      <p className="max-w-[780px] text-[15px] leading-relaxed text-fg-2">Customers who asked, in their own words, about a new car, exchanging their car, accessories or an extended warranty.
        The service request is handled separately and never changes. Statuses are kept in this Servix workspace only, until the server restarts: Servix doesn't notify or assign any salesperson.</p>
      {opps.length === 0 ? <Card><Empty icon={<Tag className="h-7 w-7" />} title="No sales opportunities yet">They appear here when a customer asks about buying, in their own words.</Empty></Card> : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" role="group" aria-label="Filter by status">
          {SALES_STATUS.map((s) => (
            <button key={s.id} onClick={() => setFilter(filter === s.id ? "all" : s.id)} aria-pressed={filter === s.id} data-status-tile={s.id}
              className={`focus-ring lift glass flex items-center gap-3 rounded-2xl border p-4 text-left hover:border-white/15 ${filter === s.id ? "border-[#3659d9]/60 ring-1 ring-[#3659d9]/40" : ""} ${count(s.id) ? "" : "opacity-60"}`}>
              <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${STATUS_ACCENT[s.id]}`}>{STATUS_ICON[s.id]}</span>
              <span className="min-w-0"><span className="block font-serif text-[30px] leading-none text-fg" data-count={s.id}>{count(s.id)}</span>
                <span className="mt-1 block truncate text-[12.5px] text-fg-2">{s.label}</span></span>
            </button>
          ))}
        </div>
      )}
      {shown.map((s) => {
        const items = opps.filter((r) => r.sales!.status === s.id);
        if (!items.length) return null;
        return (
          <section key={s.id} aria-labelledby={`sales-${s.id}`} data-sales-group={s.id}>
            <SectionHeader eyebrow={s.id === "new" ? "Needs a look" : "Status"} id={`sales-${s.id}`} title={<>{s.label} <span className="font-normal text-fg-3">· {items.length}</span></>} />
            <div className="space-y-5">{items.map((r) => <OpportunityCard key={r.thread_id} r={r} o={r.sales!} />)}</div>
          </section>
        );
      })}
    </PageBody>
  );
}

async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back below */ }
  const ta = Object.assign(document.createElement("textarea"), { value: text });
  ta.style.position = "fixed"; ta.style.opacity = "0";
  document.body.appendChild(ta); ta.select();
  const ok = document.execCommand("copy");
  ta.remove();
  return ok;
}

function Fact({ label, basis, children }: { label: string; basis: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[120px_1fr] gap-3 py-2 text-[14px]">
      <dt className="text-fg-3">{label}</dt>
      <dd className="text-fg">{children} <span className="ml-1 whitespace-nowrap rounded bg-white/[0.06] px-1.5 py-0.5 text-[11px] text-fg-3">{basis}</span></dd>
    </div>
  );
}

function OpportunityCard({ r, o }: { r: TicketRecord; o: SalesOpportunity }) {
  const { setSalesStatus } = useCockpit();
  const [busy, setBusy] = useState<SalesStatus | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const tone = SALES_STATUS.find((s) => s.id === o.status)!.tone;
  const set = async (s: SalesStatus) => {
    setBusy(s); setErr(null);
    try { setNotice(await setSalesStatus(r.thread_id, s)); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Could not update."); } finally { setBusy(null); }
  };
  const copy = async () => { if (await copyText(o.summary)) { setCopied(true); setTimeout(() => setCopied(false), 2200); } };
  const basis = (b: string) => ({ records: "Dealership records", stated: "Customer said", inferred: "Servix worked out", system: "Booking system" }[b] ?? b);
  const act = (s: SalesStatus, label: string, icon: ReactNode, kind: "primary" | "secondary" = "secondary") => (
    <Button kind={o.status === s ? "secondary" : kind} onClick={() => void set(s)} busy={busy === s} disabled={o.status === s}
      className={o.status === s ? "!opacity-100 ring-1 ring-inset ring-[#3659d9]/50" : ""}>{icon}{label}{o.status === s && <Check className="h-3.5 w-3.5" />}</Button>
  );

  return (
    <Card className="relative overflow-hidden">
      <article id={`opp-${r.thread_id}`} data-opportunity={r.thread_id} className="scroll-mt-6 p-6">
        <span aria-hidden className="absolute inset-y-0 left-0 w-[3px] bg-dawn" />
        <header className="mb-5 flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#2b1a0e] px-2.5 py-0.5 text-[12px] font-medium text-dawn ring-1 ring-[#5f361a]" data-testid="sales-category"><Tag className="h-3.5 w-3.5" />{o.category_label}</span>
          <Pill tone={tone}><span data-testid="sales-status">{o.status_label}</span></Pill>
          <span className="ml-auto text-[12.5px] text-fg-3">Sample {o.source.thread_id} · {o.source.label}</span>
        </header>

        <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
          <div>
            <p className="eyebrow mb-2">The customer said</p>
            <Link to={`/app/inbox/${r.thread_id}${o.quote.message_id ? `?msg=${o.quote.message_id}` : ""}`}
              className="focus-ring block rounded-xl border-l-2 border-[#ff873e]/45 bg-white/[0.035] px-4 py-3 text-[15px] leading-relaxed text-fg hover:bg-white/[0.06]" data-testid="sales-quote">
              “<MaskedValue value={o.quote.quote} />”
              <span className="mt-1 block text-[12px] text-fg-3">Customer{o.quote.ts ? ` · ${fmtTime(o.quote.ts)}` : ""}{o.quote.message_id ? ` · message ${o.quote.message_id.replace("m", "")}` : ""}</span>
            </Link>
            {(o.preferences.length > 0 || o.vehicle_facts.length > 0) && (
              <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Preferences in the customer's own words">
                {[...o.preferences, ...o.vehicle_facts].map((p, i) => (
                  <li key={i} className="rounded-lg bg-white/[0.05] px-2.5 py-1 text-[12.5px] text-fg-2" title={`Customer's words, ${fmtTime(p.ts)}`}>
                    <span className="text-fg-3">{p.label}:</span> “{p.value}”
                  </li>
                ))}
              </ul>
            )}
            {o.missing.length > 0 && <p className="mt-3 text-[13px] text-fg-3"><span className="text-fg-2">Not stated yet:</span> {o.missing.join(", ")}.</p>}
          </div>
          <dl className="divide-y divide-white/[0.06] self-start rounded-xl border hairline px-4 py-1">
            <Fact label="Customer" basis={o.customer_id ? "Dealership records" : "Not in records"}>{o.customer_id ?? "Not identified"}</Fact>
            <Fact label="Contact" basis="Masked">{o.contact.length ? o.contact.map((c, i) => <Fragment key={c}>{i > 0 && ", "}<MaskedValue value={c} kind="phone" /></Fragment>) : "Not given"}</Fact>
            <Fact label="Current vehicle" basis={o.vehicle ? basis(o.vehicle.basis) : "Not established"}>{o.vehicle ? <>{o.vehicle.value}{o.vehicle.reg && <> · <MaskedValue value={o.vehicle.reg} kind="registration" /></>}</> : "Not known"}</Fact>
            <Fact label="Interest" basis="Servix worked out">{o.category_label}</Fact>
            <Fact label="Service side" basis="Unchanged">{REQUEST_LABEL[o.service_request] ?? o.service_request} · {statusOf(r.ticket, r.handover).label}</Fact>
          </dl>
        </div>

        <div className="mt-5 rounded-xl border border-[#3659d9]/25 bg-[#3659d9]/[0.07] px-4 py-3">
          <p className="eyebrow mb-1">Recommended next step</p>
          <p className="text-[14.5px] text-fg" data-testid="sales-next-step">{o.next_step}</p>
          <p className="mt-1 text-[12.5px] text-fg-3">{o.caution}</p>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-2">
          {act("reviewed", "Mark as reviewed", <Eye className="h-4 w-4" />)}
          {act("follow_up", "Mark for sales follow-up", <Send className="h-4 w-4" />, "primary")}
          {act("qualified", "Qualified", <ThumbsUp className="h-4 w-4" />)}
          {act("not_qualified", "Not qualified", <ThumbsDown className="h-4 w-4" />)}
          <span className="mx-1 hidden h-6 w-px bg-white/10 sm:block" />
          <Button kind="ghost" onClick={() => void copy()}><ClipboardCopy className="h-4 w-4" />{copied ? "Copied" : "Copy sales handover summary"}</Button>
          <Link to={`/app/inbox/${r.thread_id}`} className="focus-ring rounded-lg px-3 py-2 text-[14px] text-fg-2 hover:bg-white/[0.05] hover:text-fg">Open conversation</Link>
          {o.status !== "new" && <button onClick={() => void set("new")} className="focus-ring ml-auto rounded px-1 text-[13px] text-fg-3 hover:text-fg">Move back to New</button>}
        </div>
        <span className="sr-only" aria-live="polite">{copied ? "Summary copied to the clipboard" : ""}</span>
        {(notice || o.notice) && <p className="mt-3 text-[12.5px] text-fg-3" role="status" data-testid="sales-notice">{notice ?? o.notice}</p>}
        {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}

        <details className="mt-4 rounded-xl border hairline text-[13px]">
          <summary className="focus-ring cursor-pointer select-none rounded-xl px-4 py-2.5 text-fg-3 hover:text-fg-2">Preview the handover summary (for your own channels)</summary>
          <pre className="scroll-thin overflow-x-auto whitespace-pre-wrap border-t hairline px-4 py-3 font-sans text-[13px] leading-relaxed text-fg-2" data-testid="sales-summary">{o.summary}</pre>
        </details>
      </article>
    </Card>
  );
}
