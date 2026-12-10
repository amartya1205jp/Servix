import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, Car, ChevronDown, ChevronRight, Forward, Mic, MessageCircle, MessageSquare, FlaskConical,
  Search, ShieldAlert, Sparkles, Tag, UserRound, Wrench, CalendarClock, Undo2, CheckCircle2, Info, PanelRightOpen,
  PanelRightClose, Trash2, Timer, Cpu, Database as ToolIcon, Gauge, Smile,
} from "lucide-react";
import { api, ApiError } from "../lib/api";
import {
  ESCALATION_LABEL, ISSUE_LABEL, LEAD_LABEL, MANAGER_NOTICE, REQUEST_LABEL, SALES_STATUS, SOURCE_LABEL, fmtTime, nextStepFor,
  priority, slotText, statusOf, toneClasses, whatHappened, type Tone,
} from "../lib/advisor";
import { prefs } from "../lib/prefs";
import type { EvidenceItem, EvidenceSource, ThreadSummary, ThreadView, TicketRecord } from "../lib/types";
import { Button, Empty, MaskedValue, MoodBadge, Notice, Pill, UrgencyBadge } from "../components/ui";
import { useCockpit } from "./data";
import { isTyping } from "./Layout";

type Filter = "all" | "attention" | "waiting" | "booked" | "new";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" }, { id: "attention", label: "Needs you" },
  { id: "waiting", label: "Waiting" }, { id: "booked", label: "Booked" }, { id: "new", label: "Not read" },
];

function matches(t: ThreadSummary, f: Filter): boolean {
  const k = t.ticket;
  if (f === "all") return true;
  if (f === "new") return !t.processed;
  if (!k) return false;
  if (f === "attention") return (k.escalation.escalate || k.needs_human) && t.handover?.status !== "with_human";
  if (f === "waiting") return k.booking.status === "awaiting_customer";
  return k.booking.status === "booked";
}

export default function Inbox() {
  const { threadId } = useParams();
  const navigate = useNavigate();
  const { threads, records, loading, error, refresh } = useCockpit();
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<"priority" | "recent">("priority");
  const searchRef = useRef<HTMLInputElement>(null);

  const list = useMemo(() => {
    const q = query.trim().toLowerCase();
    const items = threads.filter((t) => matches(t, filter) && (!q || t.thread_id.toLowerCase().includes(q)
      || t.preview.toLowerCase().includes(q) || (t.ticket && REQUEST_LABEL[t.ticket.intent].toLowerCase().includes(q))));
    return items.sort((a, b) => sort === "recent"
      ? b.created_at.localeCompare(a.created_at)
      : priority(a.ticket, a.handover, records[a.thread_id]?.advice?.appointment)
        - priority(b.ticket, b.handover, records[b.thread_id]?.advice?.appointment) || b.created_at.localeCompare(a.created_at));
  }, [threads, records, filter, query, sort]);

  const selected = threadId && threads.some((t) => t.thread_id === threadId) ? threadId : list[0]?.thread_id;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && !isTyping(e)) { e.preventDefault(); searchRef.current?.focus(); return; }
      if (isTyping(e) || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") {
        const i = list.findIndex((t) => t.thread_id === selected);
        const n = list[Math.min(list.length - 1, Math.max(0, i + (e.key === "j" ? 1 : -1)))];
        if (n) navigate(`/app/inbox/${n.thread_id}`);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [list, selected, navigate]);

  if (loading) return <div className="grid h-full place-items-center text-[14px] text-fg-3">Opening your inbox…</div>;
  if (error) return <div className="mx-auto mt-16 max-w-md space-y-3"><Notice tone="error">{error}</Notice><Button onClick={() => void refresh()}>Try again</Button></div>;
  if (threads.length === 0) return <EmptyInbox />;

  const counts = Object.fromEntries(FILTERS.map((f) => [f.id, threads.filter((t) => matches(t, f.id)).length]));

  return (
    <div className="flex h-full">
      <section className="flex w-[300px] shrink-0 flex-col border-r hairline bg-g-900/60 2xl:w-[328px]" aria-label="Conversations">
        <div className="space-y-3 border-b hairline p-4">
          <label className="flex items-center gap-2 rounded-xl border hairline bg-g-850 px-3 py-2 transition-colors focus-within:border-[#3659d9]">
            <Search className="h-4 w-4 text-fg-3" aria-hidden />
            <input ref={searchRef} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search  ( / )"
              className="w-full bg-transparent text-[14px] text-fg placeholder:text-fg-3 focus:outline-none" aria-label="Search conversations" />
          </label>
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button key={f.id} onClick={() => setFilter(f.id)} aria-pressed={filter === f.id}
                className={`focus-ring rounded-full px-2.5 py-1 text-[12.5px] font-medium transition-colors ${filter === f.id ? "bg-crescent text-white" : "bg-white/[0.05] text-fg-2 hover:bg-white/[0.09]"}`}>
                {f.label} <span className="opacity-60">{counts[f.id]}</span>
              </button>
            ))}
          </div>
          <div className="flex items-center justify-between text-[12.5px] text-fg-3">
            <span>{list.length} of {threads.length}</span>
            <select value={sort} onChange={(e) => setSort(e.target.value as "priority" | "recent")} aria-label="Sort"
              className="focus-ring rounded-lg border hairline bg-g-850 px-2 py-1 text-fg-2">
              <option value="priority">Most urgent first</option>
              <option value="recent">Newest first</option>
            </select>
          </div>
        </div>
        <ul className="scroll-thin min-h-0 flex-1 overflow-y-auto">
          {list.length === 0 && <Empty title="Nothing here">No conversations match this filter.</Empty>}
          {list.map((t) => <QueueItem key={t.thread_id} t={t} active={t.thread_id === selected} onOpen={() => navigate(`/app/inbox/${t.thread_id}`)} />)}
        </ul>
      </section>
      {selected ? <Workspace key={selected} id={selected} record={records[selected] ?? null} /> : <div className="grid flex-1 place-items-center"><Empty title="Choose a conversation" /></div>}
    </div>
  );
}

function EmptyInbox() {
  const steps = [
    { t: "Pick a conversation", d: "Choose one of the 100 WhatsApp and SMS threads supplied with the assignment." },
    { t: "Servix reads and checks", d: "It works out the request, checks the sample dealership's records and books only the slot asked for." },
    { t: "You take the next step", d: "The ticket, the next action and the customer's own words land here, in your inbox." },
  ];
  return (
    <div className="scroll-thin h-full overflow-y-auto">
      <div className="mx-auto max-w-[920px] px-8 pb-16 pt-12">
        <div className="grid items-center gap-10 md:grid-cols-[1.1fr_0.9fr]">
          <div>
            <p className="eyebrow mb-4">Getting started</p>
            <h2 className="font-serif text-[52px] font-normal leading-[1.02] tracking-[-0.015em] text-fg">Your inbox is ready.</h2>
            <p className="mt-4 max-w-md text-[16px] leading-relaxed text-fg-2">
              Pick a customer conversation and Servix will read it, check the dealership records and tell you what to do next.
            </p>
            <Link to="/app/samples" className="focus-ring group mt-8 inline-flex items-center gap-2 rounded-xl bg-brand px-5 py-3 text-[15px] font-semibold text-[#1c0d03] shadow-[0_12px_30px_-14px_rgba(255,135,62,0.22)] transition-colors hover:bg-brand-soft">
              Browse supplied conversations<ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
          <InboxIllustration />
        </div>

        <ol className="mt-14 grid gap-4 md:grid-cols-3">
          {steps.map((s, i) => (
            <li key={s.t} className="surface rounded-2xl border hairline p-5">
              <span className="font-serif text-[30px] leading-none text-accent/70">0{i + 1}</span>
              <p className="mt-3 font-display text-[15.5px] font-semibold tracking-tight text-fg">{s.t}</p>
              <p className="mt-1.5 text-[13.5px] leading-relaxed text-fg-2">{s.d}</p>
            </li>
          ))}
        </ol>

        <div className="mt-6 flex items-start gap-3 rounded-2xl border hairline bg-white/[0.03] p-4 text-[13.5px] leading-relaxed text-fg-2">
          <FlaskConical className="mt-0.5 h-4 w-4 shrink-0 text-dawn" />
          <span>The 100 WhatsApp and SMS conversations come from the Trackaroo assignment starter kit. They are synthetic sample data, not live customer
            messages, and this preview has no WhatsApp or SMS connection. Each one you read is labelled as a sample in your inbox.</span>
        </div>
      </div>
    </div>
  );
}

// A conversation becoming a checked ticket: drawn in SVG, no images, no animation library.
function InboxIllustration() {
  return (
    <svg viewBox="0 0 360 260" className="mx-auto w-full max-w-[360px]" role="img" aria-label="A customer conversation turning into a checked service ticket">
      <defs>
        <radialGradient id="ill-glow" cx="50%" cy="50%" r="50%"><stop offset="0" stopColor="#3659d9" stopOpacity="0.26" /><stop offset="1" stopColor="#3659d9" stopOpacity="0" /></radialGradient>
        <linearGradient id="ill-card" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1e2431" /><stop offset="1" stopColor="#141823" /></linearGradient>
      </defs>
      <rect width="360" height="260" rx="28" fill="url(#ill-glow)" />
      <g>
        <rect x="26" y="40" width="176" height="46" rx="16" fill="#171c27" stroke="#2a3142" />
        <rect x="42" y="55" width="110" height="7" rx="3.5" fill="#55637a" /><rect x="42" y="68" width="74" height="7" rx="3.5" fill="#3d4a60" />
        <rect x="70" y="98" width="150" height="40" rx="16" fill="#121a33" stroke="#2d3f86" />
        <rect x="86" y="112" width="96" height="7" rx="3.5" fill="#5b74d8" /><rect x="86" y="123" width="60" height="6" rx="3" fill="#33468f" />
        <rect x="26" y="150" width="160" height="46" rx="16" fill="#171c27" stroke="#2a3142" />
        <rect x="42" y="165" width="120" height="7" rx="3.5" fill="#55637a" />
        <rect x="42" y="178" width="58" height="7" rx="3.5" fill="#ff873e" fillOpacity="0.7" />
      </g>
      <path d="M200 175 C 230 175 222 128 250 124" fill="none" stroke="#93a7f5" strokeOpacity="0.55" strokeWidth="1.6" strokeDasharray="3 5" />
      <g>
        <rect x="222" y="62" width="118" height="156" rx="18" fill="url(#ill-card)" stroke="#343c50" />
        <rect x="238" y="80" width="54" height="16" rx="8" fill="#141c38" /><circle cx="247" cy="88" r="3" fill="#93a7f5" />
        <rect x="254" y="85" width="30" height="6" rx="3" fill="#a4b5f7" fillOpacity="0.8" />
        <rect x="238" y="108" width="86" height="7" rx="3.5" fill="#aab4c3" fillOpacity="0.8" />
        <rect x="238" y="121" width="64" height="6" rx="3" fill="#55637a" />
        <line x1="238" y1="140" x2="324" y2="140" stroke="#2b3850" />
        <rect x="238" y="150" width="40" height="6" rx="3" fill="#55637a" /><rect x="238" y="163" width="74" height="6" rx="3" fill="#55637a" />
        <rect x="238" y="188" width="86" height="18" rx="9" fill="#ff873e" fillOpacity="0.95" />
        <path d="m270 197 4 4 8-8" fill="none" stroke="#1c0d03" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}

function QueueItem({ t, active, onOpen }: { t: ThreadSummary; active: boolean; onOpen: () => void }) {
  const k = t.ticket;
  const st = k ? statusOf(k, t.handover) : null;
  return (
    <li>
      <button onClick={onOpen} aria-current={active}
        className={`focus-ring relative block w-full border-b hairline px-4 py-3.5 text-left transition-colors ${active ? "bg-white/[0.055]" : "hover:bg-white/[0.03]"}`}>
        {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r bg-crescent" />}
        <div className="mb-1 flex items-center justify-between gap-2">
          <span className="flex min-w-0 items-center gap-2">
            {k?.escalation.escalate && t.handover?.status !== "with_human" && <ShieldAlert className="h-4 w-4 shrink-0 text-bad" aria-label="Urgent" />}
            <span className="truncate text-[14px] font-medium text-fg">{k ? REQUEST_LABEL[k.intent] : "Not read yet"}</span>
          </span>
          <span className="shrink-0 text-[12px] text-fg-3">{fmtTime(t.last_message_at)}</span>
        </div>
        <p className="mb-2.5 line-clamp-2 text-[13px] leading-snug text-fg-2"><MaskedValue value={t.preview} /></p>
        <div className="flex items-center gap-2">
          {st ? <Pill tone={st.tone}>{st.label}</Pill> : <Pill tone="neutral">Not read yet</Pill>}
          <span className="ml-auto truncate text-[11.5px] text-fg-3">Sample {t.thread_id} · {t.channel_label}</span>
        </div>
      </button>
    </li>
  );
}

// --------------------------------------------------------------------------- workspace
const DETAILS_KEY = "servix.inbox.details";

function Workspace({ id, record }: { id: string; record: TicketRecord | null }) {
  const { process, processing, remove } = useCockpit();
  const navigate = useNavigate();
  const [thread, setThread] = useState<ThreadView | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [runErr, setRunErr] = useState<string | null>(null);
  const [focus, setFocus] = useState<EvidenceSource | null>(null);
  const [params] = useSearchParams();
  const msgParam = params.get("msg");
  const [details, setDetails] = useState(() => prefs.get(DETAILS_KEY) !== "closed");
  const busy = processing.has(id);
  const warning = (useLocation().state as { warning?: string } | null)?.warning;

  useEffect(() => {
    let alive = true;
    api.thread(id).then((r) => alive && setThread(r.thread)).catch((e) => alive && setLoadErr(e instanceof ApiError ? e.message : "Could not load the conversation."));
    return () => { alive = false; };
  }, [id]);

  // Deep link from Appointments or Sales (?msg=m4): highlight the cited message once the conversation is loaded.
  useEffect(() => {
    const m = msgParam && thread?.messages.find((x) => x.id === msgParam);
    if (m) setFocus({ message_id: m.id, ts: m.ts, sender: m.sender, quote: m.text });
  }, [msgParam, thread]);

  const toggleDetails = () => setDetails((d) => { prefs.set(DETAILS_KEY, d ? "closed" : "open"); return !d; });
  const run = async () => {
    setRunErr(null);
    try { await process(id); } catch (e) { setRunErr(e instanceof ApiError ? e.message : "Servix could not read this conversation."); }
  };
  const del = async () => {
    if (!window.confirm("Remove this conversation from your workspace?")) return;
    await remove(id);
    navigate("/app/inbox");
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e) || e.metaKey || e.ctrlKey) return;
      if (e.key === "r" && !busy) void run();
      if (e.key === "d") toggleDetails();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <div className="flex min-w-0 flex-1">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Conversation">
        <div className="flex h-[60px] shrink-0 items-center justify-between gap-3 border-b hairline px-7">
          <div className="min-w-0 flex-1">
            <p className="truncate font-display text-[14.5px] font-semibold tracking-tight text-fg">Sample {id}{thread ? ` · ${thread.channel_label}` : ""}</p>
            <p className="truncate text-[12.5px] text-fg-3">
              {thread ? `${SOURCE_LABEL[thread.source]} · ${thread.messages.length} messages · not live customer traffic` : "Loading"}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {record && <Button kind="ghost" onClick={run} busy={busy} title="Read again (R)"><Sparkles className="h-4 w-4" /><span className="hidden 2xl:inline">Read again</span></Button>}
            <Button kind="ghost" onClick={del} title="Remove from workspace"><Trash2 className="h-4 w-4" /><span className="sr-only">Remove</span></Button>
            {record && (
              <Button kind="ghost" onClick={toggleDetails} title="Show or hide details (D)">
                {details ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}<span className="hidden 2xl:inline">{details ? "Hide details" : "Details"}</span>
              </Button>
            )}
          </div>
        </div>
        <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[760px] space-y-7 px-7 py-7">
            {busy && <Notice tone="ok"><span className="pulse-soft">Servix is reading the conversation and checking dealership records. This usually takes 5 to 20 seconds.</span></Notice>}
            {runErr && <Notice tone="error">{runErr}</Notice>}
            {!record && warning && <Notice tone="info">{warning}</Notice>}
            {record ? <><Brief record={record} onFocus={setFocus} /><RunStats record={record} /></> : (
              <div className="surface rounded-2xl border hairline p-7 text-center">
                <p className="font-serif text-[28px] leading-none">Not read yet</p>
                <p className="mx-auto mt-1 max-w-sm text-[14px] text-fg-2">Servix saved this conversation but hasn't read it yet.</p>
                <Button kind="primary" className="mt-4" onClick={run} busy={busy}><Sparkles className="h-4 w-4" />Read with Servix</Button>
              </div>
            )}
            {loadErr && <Notice tone="error">{loadErr}</Notice>}
            {thread && <Timeline thread={thread} focus={focus} />}
          </div>
        </div>
      </section>
      {details && record && (
        <aside className="glass scroll-thin w-[360px] shrink-0 overflow-y-auto border-l 2xl:w-[400px]" aria-label="Details and evidence">
          <Details record={record} onFocus={setFocus} focus={focus} />
        </aside>
      )}
    </div>
  );
}

// Answers the advisor's three questions: who needs attention, what happened, what next.
function Brief({ record, onFocus }: { record: TicketRecord; onFocus: (s: EvidenceSource) => void }) {
  const { handover } = useCockpit();
  const t = record.ticket;
  const st = statusOf(t, record.handover);
  const step = nextStepFor(record);
  const withManager = record.handover.status === "with_human";
  const [notice, setNotice] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    setBusy(true); setErr(null);
    try { setNotice(await handover(record.thread_id, withManager ? "release" : "take")); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Could not update."); } finally { setBusy(false); }
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (!isTyping(e) && !e.metaKey && !e.ctrlKey && e.key === "h" && !busy) void toggle(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  // Glass card with a quiet tint from the status: crimson only for urgent, blue for done, warm for waiting.
  const accent = step.tone === "urgent" ? "border-[#e5484d]/35 bg-[linear-gradient(180deg,rgba(229,72,77,0.12),rgba(16,19,27,0.55))]"
    : step.tone === "attention" ? "border-[#ff873e]/25 bg-[linear-gradient(180deg,rgba(255,135,62,0.08),rgba(16,19,27,0.55))]"
    : step.tone === "ok" ? "border-[#3659d9]/35 bg-[linear-gradient(180deg,rgba(54,89,217,0.13),rgba(16,19,27,0.55))]"
    : step.tone === "manager" ? "border-[#8b7fd1]/30 bg-[linear-gradient(180deg,rgba(139,127,209,0.1),rgba(16,19,27,0.55))]"
    : step.tone === "waiting" ? "border-[#e9bf74]/20 bg-[linear-gradient(180deg,rgba(233,191,116,0.06),rgba(16,19,27,0.55))]" : "hairline bg-[rgba(16,19,27,0.55)]";
  return (
    <div className={`sheen rounded-2xl border p-6 shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_22px_50px_-34px_rgba(0,0,0,0.9)] ${accent}`}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Pill tone={st.tone}>{st.label}</Pill>
        {t.sales_lead.is_lead && <Pill tone="waiting"><Tag className="h-3.5 w-3.5" />Sales lead</Pill>}
        {t.injection_detected && <Pill tone="attention"><AlertTriangle className="h-3.5 w-3.5" />Suspicious instruction ignored</Pill>}
      </div>
      <p className="text-[15.5px] leading-relaxed text-fg-2">{whatHappened(t)}</p>
      <div className="mt-5 border-t border-white/[0.08] pt-5">
        <p className="eyebrow mb-1.5">Next step</p>
        <p className="flex items-start gap-2 font-display text-[19px] font-semibold leading-snug tracking-tight text-fg"><ArrowRight className="mt-1 h-4 w-4 shrink-0 text-accent" />{step.text}</p>
        {step.detail && <p className="mt-1 pl-6 text-[14px] text-fg-2">{step.detail}</p>}
        {step.evidence && (
          <button onClick={() => onFocus(step.evidence!)} data-testid="advice-evidence"
            className="focus-ring ml-6 mt-3 block rounded-lg bg-black/25 px-3 py-2 text-left text-[13.5px] leading-relaxed text-fg hover:bg-black/40">
            “<MaskedValue value={step.evidence.quote} />”
            <span className="mt-0.5 block text-[11.5px] text-fg-3">{step.evidence.sender === "dealer" ? "Dealership" : "Customer"} · {fmtTime(step.evidence.ts)} · message {step.evidence.message_id.replace("m", "")} · click to find it</span>
          </button>
        )}
        {(t.escalation.escalate || t.needs_human || withManager) && (
          <div className="mt-4 pl-6">
            <Button kind={withManager ? "secondary" : t.escalation.escalate ? "danger" : "secondary"} onClick={toggle} busy={busy} title="Mark for service manager / return to queue (H)">
              {withManager ? <><Undo2 className="h-4 w-4" />Return to queue</> : <><UserRound className="h-4 w-4" />Mark for service manager</>}
            </Button>
            {(notice || withManager) && <p className="mt-2 flex items-start gap-1.5 text-[12.5px] text-fg-3" role="status"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{withManager ? MANAGER_NOTICE : notice}</p>}
            {err && <div className="mt-2"><Notice tone="error">{err}</Notice></div>}
          </div>
        )}
      </div>
    </div>
  );
}

// The real measurements of this run, in plain words. Full detail lives under Technical details.
function RunStats({ record }: { record: TicketRecord }) {
  const tr = record.trace;
  const u = record.ticket.usage;
  const items = [
    { icon: Timer, text: tr.latency_ms != null ? `Read in ${(tr.latency_ms / 1000).toFixed(1)} s` : "Time not recorded" },
    { icon: Cpu, text: tr.mode === "llm" ? `${tr.llm_model} · ${u.llm_calls} AI call${u.llm_calls === 1 ? "" : "s"} · ${(u.prompt_tokens + u.completion_tokens).toLocaleString()} tokens` : "AI unavailable, read with safe rules" },
    { icon: ToolIcon, text: `${tr.tool_attempts.length} dealership tool call${tr.tool_attempts.length === 1 ? "" : "s"}${tr.tool_retries ? `, ${tr.tool_retries} retried` : ""}` },
  ];
  return (
    <ul className="-mt-3 flex flex-wrap gap-x-5 gap-y-1 px-1 text-[12.5px] text-fg-3" aria-label="How this conversation was read" data-testid="run-stats">
      {items.map(({ icon: Icon, text }) => <li key={text} className="flex items-center gap-1.5"><Icon className="h-3.5 w-3.5" />{text}</li>)}
    </ul>
  );
}

function Highlighted({ text, quote }: { text: string; quote?: string }) {
  if (!quote) return <MaskedValue value={text} />;
  const i = text.indexOf(quote);
  if (i < 0) return <MaskedValue value={text} />;
  return <><MaskedValue value={text.slice(0, i)} /><mark className="evidence"><MaskedValue value={quote} /></mark><MaskedValue value={text.slice(i + quote.length)} /></>;
}

export function Timeline({ thread, focus }: { thread: ThreadView; focus: EvidenceSource | null }) {
  const refs = useRef<Record<string, HTMLDivElement | null>>({});
  useEffect(() => { if (focus) refs.current[focus.message_id]?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [focus]);
  return (
    <div>
      <p className="eyebrow mb-4 !text-fg-3">Conversation</p>
      <ol className="space-y-3.5">
        {thread.messages.map((m) => {
          const mine = m.sender === "dealer";
          const focused = focus?.message_id === m.id;
          return (
            <li key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
              <div ref={(el) => { refs.current[m.id] = el; }}
                className={`max-w-[84%] rounded-2xl px-4 py-3 transition-shadow ${mine ? "rounded-br-md border border-[#2a3a78] bg-[#121a31]" : "rounded-bl-md border hairline bg-g-800"} ${focused ? "ring-2 ring-accent/70" : ""}`}>
                <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-fg-3">
                  <span className={`font-medium ${mine ? "text-accent" : "text-fg-2"}`}>{mine ? "Dealership" : "Customer"}</span>
                  <span className="inline-flex items-center gap-1">{m.channel === "whatsapp" ? <MessageCircle className="h-3 w-3" /> : <MessageSquare className="h-3 w-3" />}{m.channel === "whatsapp" ? "WhatsApp" : "SMS"}</span>
                  {!mine && <span><MaskedValue value={m.number} kind="phone" /></span>}
                  {m.type === "voice_note_transcript" && <span className="inline-flex items-center gap-1 rounded-md bg-white/[0.07] px-1.5 text-fg-2"><Mic className="h-3 w-3" />Voice note</span>}
                  {m.type === "forwarded" && <span className="inline-flex items-center gap-1 rounded-md bg-white/[0.07] px-1.5 text-fg-2"><Forward className="h-3 w-3" />Forwarded</span>}
                  <span>{fmtTime(m.ts)}</span>
                </div>
                <p className="whitespace-pre-wrap text-[14.5px] leading-relaxed text-fg"><Highlighted text={m.text} quote={focused ? focus?.quote : undefined} /></p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

// --------------------------------------------------------------------------- details panel
const BASIS: Record<EvidenceItem["basis"], { label: string; cls: string }> = {
  stated: { label: "Customer said", cls: "text-[#a4b5f7] bg-[#141c38]" },
  inferred: { label: "Servix worked out", cls: "text-[#c6bcf6] bg-[#1d1a31]" },
  records: { label: "Dealership records", cls: "text-[#c3c9d6] bg-[#1e2431]" },
  system: { label: "Booking system", cls: "text-[#e3c486] bg-[#211d14]" },
};

function Details({ record, onFocus, focus }: { record: TicketRecord; onFocus: (s: EvidenceSource | null) => void; focus: EvidenceSource | null }) {
  const t = record.ticket;
  const ev = Object.fromEntries(record.evidence.map((e) => [e.key, e]));
  const reasons = record.trace.needs_human_reasons;
  return (
    <div className="space-y-7 p-5">
      {reasons.length > 0 && !t.escalation.escalate && (
        <div className="rounded-2xl border border-[#ff873e]/25 bg-[#ff873e]/[0.07] p-4 text-[13.5px] text-[#ffc7a3]">
          <p className="mb-1 font-medium">Why this needs you</p>
          <ul className="list-disc space-y-0.5 pl-4">{reasons.map((r) => <li key={r.code}>{r.text}</li>)}</ul>
        </div>
      )}
      <Facts record={record} />
      {t.escalation.escalate && <AlertCard icon={<ShieldAlert className="h-4 w-4" />} tone="urgent" title={ESCALATION_LABEL[t.escalation.reason]} item={ev.escalation} onFocus={onFocus} />}
      {t.sales_lead.is_lead && <AlertCard icon={<Tag className="h-4 w-4" />} tone="waiting" title={`Sales lead: ${LEAD_LABEL[t.sales_lead.interest]}`} item={ev.sales_lead}
        onFocus={onFocus} footer="A separate sales opportunity. It doesn't change the service request." >
        {record.sales && (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px]">
            <span className="rounded-full bg-black/25 px-2 py-0.5">Status: {SALES_STATUS.find((s) => s.id === record.sales!.status)!.label}</span>
            <Link to={`/app/sales#opp-${record.thread_id}`} className="focus-ring rounded font-medium underline-offset-2 hover:underline">Follow up in Sales leads</Link>
          </div>
        )}
      </AlertCard>}
      {t.injection_detected && <AlertCard icon={<AlertTriangle className="h-4 w-4" />} tone="attention" title="Suspicious instruction ignored" item={ev.injection}
        onFocus={onFocus} footer="Someone tried to make Servix change records, for example to mark a bill as paid. Servix did not follow it." />}
      <div data-tour="evidence">
        <p className="eyebrow mb-1.5">Evidence</p>
        <h3 className="mb-3 font-display text-[15.5px] font-semibold tracking-tight text-fg">Why Servix says this</h3>
        <ul className="surface divide-y divide-white/[0.07] overflow-hidden rounded-2xl border hairline">
          {record.evidence.filter((e) => !["escalation", "sales_lead", "injection"].includes(e.key)).map((e) =>
            <EvidenceRow key={e.key} item={e} onFocus={onFocus} focus={focus} />)}
        </ul>
        <p className="mt-2 text-[12px] leading-relaxed text-fg-3">Click a quote to find it in the conversation. Phone and registration numbers are partly hidden.</p>
      </div>
      <TechDetails record={record} />
    </div>
  );
}

function Facts({ record }: { record: TicketRecord }) {
  const t = record.ticket;
  const rows: { icon: ReactNode; label: string; value: ReactNode }[] = [
    { icon: <Wrench className="h-4 w-4" />, label: "Request", value: REQUEST_LABEL[t.intent] },
    { icon: <Wrench className="h-4 w-4 opacity-0" />, label: "Problem", value: ISSUE_LABEL[t.issue_category] },
    { icon: <UserRound className="h-4 w-4" />, label: "Customer", value: t.customer_id ?? <span className="text-fg-3">Not in records</span> },
    { icon: <Car className="h-4 w-4" />, label: "Vehicle", value: t.vehicle.model || t.vehicle.reg_number ? <>{t.vehicle.model}{t.vehicle.model && t.vehicle.reg_number && " · "}{t.vehicle.reg_number && <MaskedValue value={t.vehicle.reg_number} kind="registration" />}</> : <span className="text-fg-3">Not known</span> },
    { icon: <CalendarClock className="h-4 w-4" />, label: "Appointment", value: <AppointmentValue record={record} /> },
    { icon: <Gauge className="h-4 w-4" />, label: "Urgency", value: <UrgencyBadge value={t.urgency} /> },
    { icon: <Smile className="h-4 w-4" />, label: "Mood", value: <MoodBadge value={t.mood} /> },
  ];
  return (
    <dl className="surface divide-y divide-white/[0.07] rounded-2xl border hairline">
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[20px_86px_1fr] items-start gap-2 px-4 py-2.5 text-[14px]" data-fact={r.label}>
          <span className="mt-0.5 text-fg-3">{r.icon}</span><dt className="text-fg-3">{r.label}</dt><dd className="text-fg">{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function AppointmentValue({ record }: { record: TicketRecord }) {
  const t = record.ticket;
  if (t.booking.status === "booked") return <span><span className="inline-flex items-center gap-1.5"><CheckCircle2 className="h-4 w-4 text-ok" />{slotText(t)}</span><span className="block text-[12.5px] text-fg-3">Booked, slot {t.booking.slot_id}, ticket {t.booking.ticket_id}</span></span>;
  if (t.booking.status === "awaiting_customer") return <span>{t.requested_slot ? <>Asked for {slotText(t)}, <span className="text-warn">not available</span></> : <span className="text-warn">Day or time not given yet</span>}</span>;
  return <span className="text-fg-3">Not needed</span>;
}

function AlertCard({ icon, tone, title, item, onFocus, footer, children }: { icon: ReactNode; tone: Tone; title: string; item?: EvidenceItem;
  onFocus: (s: EvidenceSource) => void; footer?: string; children?: ReactNode }) {
  return (
    <div className={`rounded-2xl p-4 ${toneClasses[tone]}`}>
      <p className="mb-2 flex items-center gap-2 text-[14px] font-semibold">{icon}{title}</p>
      {item?.sources.map((s, i) => <QuoteButton key={i} s={s} onFocus={onFocus} />)}
      {footer && <p className="mt-2 text-[12.5px] opacity-80">{footer}</p>}
      {children}
    </div>
  );
}

function QuoteButton({ s, onFocus }: { s: EvidenceSource; onFocus: (s: EvidenceSource) => void }) {
  return (
    <button onClick={() => onFocus(s)} className="focus-ring mb-1.5 block w-full rounded-lg bg-black/25 px-3 py-2 text-left text-[13.5px] leading-relaxed text-fg hover:bg-black/40">
      “<MaskedValue value={s.quote.length > 220 ? s.quote.slice(0, 220) + "…" : s.quote} />”
      <span className="mt-0.5 block text-[11.5px] text-fg-3">{s.sender === "customer" ? "Customer" : "Dealership"} · {fmtTime(s.ts)} · message {s.message_id.replace("m", "")}</span>
    </button>
  );
}

function EvidenceRow({ item, onFocus, focus }: { item: EvidenceItem; onFocus: (s: EvidenceSource | null) => void; focus: EvidenceSource | null }) {
  const [params] = useSearchParams();
  const [open, setOpen] = useState(() => (params.get("open") ?? "").split(",").includes(item.key));
  const b = BASIS[item.basis];
  return (
    <li>
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="focus-ring flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-white/[0.03]">
        {open ? <ChevronDown className="mt-0.5 h-4 w-4 shrink-0 text-fg-3" /> : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-fg-3" />}
        <span className="min-w-0 flex-1">
          <span className="block text-[12.5px] text-fg-3">{item.label}</span>
          <span className="block text-[14px] leading-snug text-fg"><MaskedValue value={item.value} /></span>
        </span>
        <span className={`mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium ${b.cls}`}>{b.label}</span>
      </button>
      {open && (
        <div className="space-y-2 px-4 pb-3 pl-11 text-[13.5px]">
          {item.explanation && <p className="leading-relaxed text-fg-2">{item.explanation}</p>}
          {item.sources.map((s, i) => (
            <div key={i} className={focus?.message_id === s.message_id && focus.quote === s.quote ? "rounded-lg ring-1 ring-accent/60" : ""}>
              <QuoteButton s={s} onFocus={onFocus} />
            </div>
          ))}
          {item.sources.length === 0 && item.basis !== "records" && item.basis !== "system" && <p className="text-[12.5px] text-fg-3">No single message says this directly.</p>}
        </div>
      )}
    </li>
  );
}

function TechDetails({ record }: { record: TicketRecord }) {
  const tr = record.trace;
  const u = record.ticket.usage;
  return (
    <details className="surface rounded-2xl border hairline text-[13px] text-fg-2">
      <summary className="focus-ring cursor-pointer select-none rounded-xl px-4 py-2.5 text-fg-3 hover:text-fg-2">Technical details</summary>
      <dl className="grid grid-cols-[150px_1fr] gap-x-3 gap-y-1.5 px-4 pb-4">
        <dt className="text-fg-3">Read by</dt><dd>{tr.mode === "llm" ? tr.llm_model : "Safe rules (AI unavailable)"}</dd>
        <dt className="text-fg-3">AI calls, tokens</dt><dd>{u.llm_calls}, {u.prompt_tokens + u.completion_tokens}</dd>
        <dt className="text-fg-3">Processing time</dt><dd>{tr.latency_ms != null ? `${(tr.latency_ms / 1000).toFixed(1)} s` : "Not recorded"}</dd>
        <dt className="text-fg-3">Booking tool retries</dt><dd>{tr.tool_retries}</dd>
        <dt className="text-fg-3">Conversation id</dt><dd>{record.thread_id}</dd>
        <dt className="text-fg-3">Ticket key</dt><dd className="break-all">{tr.idempotency_key ?? "None"}{tr.ticket_replayed ? " (existing ticket reused, no duplicate)" : ""}</dd>
        {tr.llm_attempts.some((a) => a.outcome !== "ok") && (<><dt className="text-fg-3">Fallbacks</dt>
          <dd>{tr.llm_attempts.map((a) => `${a.model}: ${a.outcome}`).join(", then ")}</dd></>)}
      </dl>
      <details className="border-t hairline px-4 py-2.5">
        <summary className="cursor-pointer select-none text-fg-3 hover:text-fg-2">Ticket as returned (schema format, numbers partly hidden)</summary>
        <pre className="scroll-thin mt-2 max-h-80 overflow-auto rounded-lg bg-g-950 p-3 text-[11.5px] leading-relaxed text-fg-2">{JSON.stringify(record.ticket, null, 2)}</pre>
      </details>
    </details>
  );
}
