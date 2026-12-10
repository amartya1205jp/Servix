// Browse the conversations supplied with the Trackaroo starter kit and read one with the real pipeline.
// They are synthetic test data and are labelled that way everywhere. Ground truth never reaches the browser.
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowRight, CheckCircle2, FlaskConical, Forward, Inbox as InboxIcon, Mic, RotateCw, Search, Sparkles } from "lucide-react";
import { MessagesSkeleton, PaneSkeleton, useMinVisible } from "../components/CockpitLoader";
import { api, ApiError } from "../lib/api";
import { fmtTime } from "../lib/advisor";
import type { SampleInfo, ThreadView } from "../lib/types";
import { Button, Empty, MaskedValue, Notice } from "../components/ui";
import { useCockpit } from "./data";
import { Timeline } from "./Inbox";
import { isTyping } from "./Layout";

type Filter = "all" | "whatsapp" | "sms" | "both" | "voice" | "unread";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" }, { id: "whatsapp", label: "WhatsApp" }, { id: "sms", label: "SMS" },
  { id: "both", label: "Both" }, { id: "voice", label: "Voice notes" }, { id: "unread", label: "Not read" },
];

function matches(s: SampleInfo, f: Filter): boolean {
  if (f === "whatsapp") return s.channel_label === "WhatsApp";
  if (f === "sms") return s.channel_label === "SMS";
  if (f === "both") return s.channel_label === "WhatsApp and SMS";
  if (f === "voice") return s.has_voice_note;
  if (f === "unread") return !s.processed;
  return true;
}

// The sample list is the same for everyone and rarely changes: keep the last copy so returning to this page is
// instant (no skeleton), while a background refresh keeps the "in your inbox" markers accurate.
let cached: { items: SampleInfo[]; notice: string } | null = null;

export default function Samples() {
  const { sampleId } = useParams();
  const navigate = useNavigate();
  const { threads } = useCockpit();
  const [items, setItems] = useState<SampleInfo[] | null>(cached?.items ?? null);
  const [notice, setNotice] = useState(cached?.notice ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  // Re-list when the workspace changes so "In your inbox" stays accurate.
  useEffect(() => {
    let alive = true;
    api.samples().then((r) => {
      if (!alive) return;
      cached = { items: r.items, notice: r.notice };
      setItems(r.items); setNotice(r.notice); setErr(null);
    }).catch((e) => alive && setErr(e instanceof ApiError ? e.message : "Could not load the sample conversations."));
    return () => { alive = false; };
  }, [threads, attempt]);
  // Skeleton only while the list is genuinely loading for the first time (never a lone loading sentence).
  const showSkeleton = useMinVisible(!items && !err);

  const list = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items ?? []).filter((s) => matches(s, filter) && (!q || s.id.toLowerCase().includes(q) || s.preview.toLowerCase().includes(q)));
  }, [items, filter, query]);
  const selected = sampleId && items?.some((s) => s.id === sampleId) ? sampleId : list[0]?.id;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && !isTyping(e)) { e.preventDefault(); searchRef.current?.focus(); return; }
      if (isTyping(e) || e.metaKey || e.ctrlKey) return;
      if (e.key === "j" || e.key === "k") {
        const i = list.findIndex((s) => s.id === selected);
        const n = list[Math.min(list.length - 1, Math.max(0, i + (e.key === "j" ? 1 : -1)))];
        if (n) navigate(`/app/samples/${n.id}`, { replace: true });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [list, selected, navigate]);

  if (showSkeleton || (!items && !err)) return <PaneSkeleton layout="samples" label="Loading the sample conversations" />;
  if (!items) return (
    <div className="grid h-full place-items-center px-8" role="alert" data-testid="samples-error">
      <div className="glass max-w-md rounded-2xl border p-7 text-center">
        <h2 className="font-display text-[18px] font-semibold tracking-tight">Can't load the sample conversations</h2>
        <p className="mt-2 text-[14.5px] leading-relaxed text-fg-2">{err}</p>
        <Button kind="primary" className="mt-5" onClick={() => { setErr(null); setAttempt((a) => a + 1); }}><RotateCw className="h-4 w-4" />Try again</Button>
      </div>
    </div>
  );
  const counts = Object.fromEntries(FILTERS.map((f) => [f.id, items.filter((s) => matches(s, f.id)).length]));

  return (
    <div className="flex h-full">
      <section className="flex w-[340px] shrink-0 flex-col border-r hairline bg-g-900/60 2xl:w-[380px]" aria-label="Sample conversations">
        <div className="space-y-3 border-b hairline p-4">
          <div className="flex items-start gap-2.5 rounded-xl border border-[#e9bf74]/20 bg-[#e9bf74]/[0.06] px-3 py-2.5 text-[12.5px] leading-snug text-[#e8d2a8]" data-testid="sample-notice">
            <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
          <label className="flex items-center gap-2 rounded-xl border hairline bg-g-850 px-3 py-2 transition-colors focus-within:border-[#3659d9]">
            <Search className="h-4 w-4 text-fg-3" aria-hidden />
            <input ref={searchRef} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by id or words  ( / )"
              className="w-full bg-transparent text-[14px] text-fg placeholder:text-fg-3 focus:outline-none" aria-label="Search sample conversations" />
          </label>
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button key={f.id} onClick={() => setFilter(f.id)} aria-pressed={filter === f.id}
                className={`focus-ring rounded-full px-2.5 py-1 text-[12.5px] font-medium transition-colors ${filter === f.id ? "bg-crescent text-white" : "bg-white/[0.05] text-fg-2 hover:bg-white/[0.09]"}`}>
                {f.label} <span className="opacity-60">{counts[f.id]}</span>
              </button>
            ))}
          </div>
          <p className="text-[12.5px] text-fg-3">{list.length} of {items.length} conversations</p>
        </div>
        <ul className="scroll-thin min-h-0 flex-1 overflow-y-auto">
          {list.length === 0 && <Empty title="Nothing here">No sample conversations match.</Empty>}
          {list.map((s) => (
            <li key={s.id}>
              <button onClick={() => navigate(`/app/samples/${s.id}`, { replace: true })} aria-current={s.id === selected} data-sample={s.id}
                className={`focus-ring relative block w-full border-b hairline px-4 py-3 text-left transition-colors ${s.id === selected ? "bg-white/[0.055]" : "hover:bg-white/[0.03]"}`}>
                {s.id === selected && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r bg-crescent" />}
                <div className="mb-1 flex items-center gap-2 text-[12.5px] text-fg-3">
                  <span className="font-semibold tabular-nums text-fg">{s.id}</span>
                  <span>{s.channel_label}</span>
                  <span>· {s.message_count} msgs</span>
                  {s.has_voice_note && <Mic className="h-3.5 w-3.5" aria-label="Has a voice note" />}
                  {s.has_forwarded && <Forward className="h-3.5 w-3.5" aria-label="Has a forwarded message" />}
                  {s.processed ? <CheckCircle2 className="ml-auto h-4 w-4 text-ok" aria-label="Read, in your inbox" />
                    : s.in_workspace ? <InboxIcon className="ml-auto h-4 w-4 text-fg-3" aria-label="In your inbox" /> : null}
                </div>
                <p className="line-clamp-2 text-[13px] leading-snug text-fg-2"><MaskedValue value={s.preview} /></p>
              </button>
            </li>
          ))}
        </ul>
      </section>
      {selected ? <Preview key={selected} info={items.find((s) => s.id === selected)!} /> : <div className="grid flex-1 place-items-center"><Empty title="Choose a conversation" /></div>}
    </div>
  );
}

function Preview({ info }: { info: SampleInfo }) {
  const { readSample, processing } = useCockpit();
  const navigate = useNavigate();
  const [thread, setThread] = useState<ThreadView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const busy = processing.has(info.id);

  useEffect(() => {
    let alive = true;
    api.sample(info.id).then((r) => alive && setThread(r.thread)).catch((e) => alive && setErr(e instanceof ApiError ? e.message : "Could not load this conversation."));
    return () => { alive = false; };
  }, [info.id]);

  const read = async () => {
    setErr(null);
    try {
      const res = await readSample(info.id);
      navigate(`/app/inbox/${info.id}`, { state: res.warning ? { warning: res.warning } : undefined });
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Servix could not read this conversation."); }
  };

  return (
    <section className="flex min-w-0 flex-1 flex-col" aria-label="Sample preview">
      <div className="flex h-[60px] shrink-0 items-center justify-between gap-3 border-b hairline px-7">
        <div className="min-w-0">
          <p className="truncate font-display text-[14.5px] font-semibold tracking-tight text-fg">Sample {info.id} · {info.channel_label}</p>
          <p className="truncate text-[12.5px] text-fg-3">Assignment sample conversation · {info.message_count} messages · last message {fmtTime(info.last_message_at)}</p>
        </div>
        {info.processed ? (
          <Button kind="primary" onClick={() => navigate(`/app/inbox/${info.id}`)}>Open in inbox<ArrowRight className="h-4 w-4" /></Button>
        ) : (
          <Button kind="primary" onClick={read} busy={busy}><Sparkles className="h-4 w-4" />Read with Servix</Button>
        )}
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-[760px] space-y-7 px-7 py-7">
          {busy && <Notice tone="ok"><span className="pulse-soft">Servix is reading the conversation and checking the sample dealership's records. This usually takes 5 to 20 seconds.</span></Notice>}
          {err && <Notice tone="error">{err}</Notice>}
          {!info.processed && !busy && (
            <p className="surface rounded-2xl border hairline px-5 py-4 text-[13.5px] leading-relaxed text-fg-2">
              <span className="eyebrow mb-1.5 block">What happens when you read</span>
              Reading runs the full Servix pipeline: the AI reads the messages, Servix checks the customer and vehicle in the sample dealership records,
              books only what the customer asked for and writes the ticket. The result appears in your inbox. Nothing is sent to anyone.
            </p>
          )}
          {thread ? <Timeline thread={thread} focus={null} /> : !err && (
            <div className="loader-content" style={{ "--loader-delay": "160ms" } as CSSProperties} role="status" aria-busy="true">
              <span className="sr-only">Loading the conversation</span><div aria-hidden><MessagesSkeleton /></div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
