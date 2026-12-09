import { Link } from "react-router-dom";
import { ArrowRight, CalendarCheck2, Clock3, MessagesSquare, Library, ShieldAlert, Tag, Hourglass } from "lucide-react";
import { REQUEST_LABEL, nextStepFor, priority, statusOf, whatHappened } from "../lib/advisor";
import { Card, Empty, PageBody, Pill, SectionHeader, SectionTitle } from "../components/ui";
import { useCockpit } from "./data";

export default function Overview() {
  const { metrics, records, threads, loading } = useCockpit();
  const recs = Object.values(records);
  const s = metrics?.session;
  const attention = recs.filter((r) => (r.ticket.escalation.escalate || r.ticket.needs_human) && r.handover.status !== "with_human");
  const prio = (r: (typeof recs)[number]) => priority(r.ticket, r.handover, r.advice?.appointment);
  const top = [...recs].sort((a, b) => prio(a) - prio(b)).slice(0, 6);
  const intents = Object.entries(s?.intents ?? {}).sort((a, b) => b[1] - a[1]);
  const maxIntent = Math.max(1, ...intents.map(([, n]) => n));
  const notRead = threads.filter((t) => !t.processed).length;

  if (!loading && threads.length === 0) {
    return (
      <div className="grid h-full place-items-center px-8">
        <div className="max-w-md text-center">
          <p className="eyebrow mb-3">Overview</p>
          <h2 className="font-serif text-[40px] font-normal leading-[1.05] tracking-[-0.01em]">Nothing to summarise yet</h2>
          <p className="mt-3 text-[15px] leading-relaxed text-fg-2">Once Servix has read a few conversations, this page shows who needs you, who is waiting, what is booked and any sales leads.</p>
          <Link to="/app/samples" className="focus-ring mt-7 inline-flex items-center gap-2 rounded-xl bg-brand px-5 py-3 text-[14.5px] font-semibold text-[#1c0d03] shadow-[0_10px_26px_-14px_rgba(255,135,62,0.22)] hover:bg-brand-soft">
            <Library className="h-4 w-4" />Browse supplied conversations
          </Link>
        </div>
      </div>
    );
  }

  const tiles = [
    { label: "Needs you", value: attention.length, icon: ShieldAlert, tone: "text-bad", bar: "from-[#e5484d]/80", to: "/app/inbox", sub: "Urgent or unclear" },
    { label: "Waiting for customer", value: s?.awaiting_customer ?? 0, icon: Hourglass, tone: "text-warn", bar: "from-[#e9bf74]/60", to: "/app/appointments", sub: "Slot full or not given" },
    { label: "Booked", value: s?.booked ?? 0, icon: CalendarCheck2, tone: "text-ok", bar: "from-[#3659d9]/90", to: "/app/appointments", sub: "Exact slot requested" },
    { label: "Sales leads", value: s?.sales_opportunities ?? 0, icon: Tag, tone: "text-dawn", bar: "from-[#ff873e]/80", to: "/app/sales", sub: "With the customer's words" },
    { label: "Conversations", value: threads.length, icon: MessagesSquare, tone: "text-fg-2", bar: "from-[#a9afbd]/35", to: "/app/inbox", sub: notRead ? `${notRead} not read yet` : "All read" },
  ];

  return (
    <PageBody>
      <section aria-labelledby="ov-glance">
        <SectionHeader eyebrow="At a glance" id="ov-glance" title="Where the service desk stands"
          hint="Counted from the conversations in this workspace only." />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
          {tiles.map((t) => (
            <Link key={t.label} to={t.to} className="focus-ring lift glass group relative flex flex-col overflow-hidden rounded-2xl border p-5 hover:border-white/15">
              <span aria-hidden className={`absolute inset-x-0 top-0 h-px bg-gradient-to-r ${t.bar} to-transparent`} />
              <div className="mb-5 flex items-start justify-between gap-2">
                <span className="text-[13.5px] font-medium leading-snug text-fg-2">{t.label}</span><t.icon className={`mt-0.5 h-4 w-4 shrink-0 ${t.tone}`} />
              </div>
              <p className="mt-auto font-serif text-[46px] leading-none tracking-[-0.01em] text-fg">{loading ? "·" : t.value}</p>
              <p className="mt-2.5 truncate text-[12.5px] text-fg-3" title={t.sub}>{t.sub}</p>
            </Link>
          ))}
        </div>
      </section>

      <div className="grid gap-8 lg:grid-cols-[1.55fr_1fr]">
        <section aria-labelledby="ov-first">
          <SectionHeader eyebrow="Priorities" id="ov-first" title="Do these first"
            action={<Link to="/app/inbox" className="focus-ring inline-flex items-center gap-1 rounded-md text-[13.5px] font-medium text-accent hover:underline">Open inbox<ArrowRight className="h-3.5 w-3.5" /></Link>} />
          <Card className="p-2">
            {top.length === 0 ? <Empty title="Nothing read yet">Open a conversation in the inbox and Servix will read it.</Empty> : (
              <ol>
                {top.map((r, i) => {
                  const st = statusOf(r.ticket, r.handover);
                  const step = nextStepFor(r);
                  return (
                    <li key={r.thread_id} className={i ? "border-t hairline" : ""} data-thread={r.thread_id}>
                      <Link to={`/app/inbox/${r.thread_id}`} className="focus-ring group flex items-center gap-4 rounded-xl px-4 py-3.5 transition-colors hover:bg-white/[0.035]">
                        <span className="w-6 shrink-0 font-serif text-[22px] leading-none text-[#5d6476]">{String(i + 1).padStart(2, "0")}</span>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[14.5px] font-medium text-fg" data-testid="next-step">{step.text}</p>
                          <p className="truncate text-[13px] text-fg-3">{whatHappened(r.ticket)}</p>
                        </div>
                        <Pill tone={st.tone} className="hidden md:inline-flex">{st.label}</Pill>
                        <ArrowRight className="h-4 w-4 shrink-0 text-fg-3 transition-transform group-hover:translate-x-0.5 group-hover:text-fg" />
                      </Link>
                    </li>
                  );
                })}
              </ol>
            )}
          </Card>
        </section>

        <section aria-labelledby="ov-demand">
          <SectionHeader eyebrow="Demand" id="ov-demand" title="What customers are asking for" />
          <div className="space-y-5">
            <Card className="p-6">
              {intents.length === 0 ? <p className="text-[14px] text-fg-3">Nothing read yet.</p> : (
                <ul className="space-y-3.5">
                  {intents.map(([k, n]) => (
                    <li key={k} className="grid grid-cols-[140px_1fr_24px] items-center gap-3 text-[13.5px]">
                      <span className="truncate text-fg-2">{REQUEST_LABEL[k]}</span>
                      <span className="h-1.5 rounded-full bg-g-700/70"><span className="block h-1.5 rounded-full bg-gradient-to-r from-[#3659d9] to-[#93a7f5]" style={{ width: `${(n / maxIntent) * 100}%` }} /></span>
                      <span className="text-right tabular-nums text-fg">{n}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card className="p-6">
              <SectionTitle>Speed</SectionTitle>
              <div className="flex items-center gap-4">
                <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-[#141c38] text-accent"><Clock3 className="h-5 w-5" /></span>
                <div>
                  <p className="font-serif text-[32px] leading-none">{s?.avg_latency_ms != null ? `${(s.avg_latency_ms / 1000).toFixed(1)} s` : "Not measured yet"}</p>
                  <p className="mt-1.5 text-[12.5px] leading-snug text-fg-3">Average time for Servix to read a conversation and check dealership records</p>
                </div>
              </div>
            </Card>
          </div>
        </section>
      </div>
    </PageBody>
  );
}
