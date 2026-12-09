import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { tourState } from "../lib/prefs";

interface Step { target?: string; title: string; body: string }

// Short, skippable, replayable from Help. Completion is stored through `tourState` (browser-local).
const STEPS: Step[] = [
  { title: "Welcome to Servix", body: "Servix reads customer conversations, works out what each customer needs and suggests the next step. Here is a one-minute look around." },
  { target: "browse", title: "Start with a conversation", body: "Browse the 100 WhatsApp and SMS conversations supplied with the Trackaroo assignment. Pick one and Servix reads it, checks dealership records and books only what the customer asked for. They are sample data, not live messages." },
  { target: "inbox", title: "Service Inbox", body: "Your main workspace. Urgent customers are always at the top, and every conversation shows its status and the next step." },
  { target: "overview", title: "Overview", body: "A quick picture of the day: who needs you, who is waiting, what is booked and any sales leads." },
  { target: "appointments", title: "Appointments", body: "Requested and booked slots. If a slot is full, Servix waits for the customer instead of booking something else." },
  { target: "urgent", title: "Urgent cases", body: "Legal threats, safety concerns and upset customers. Mark them for the service manager in one click, then tell your manager: Servix doesn't contact anyone." },
  { target: "sales", title: "Sales leads", body: "Customers who asked about a car, an exchange, accessories or a warranty, with their exact words. Review each one, request a follow-up and copy a summary for your sales team." },
  { target: "evidence", title: "Why Servix says this", body: "Inside each conversation, every answer links back to what the customer actually said, so you can check it before replying." },
  { target: "help", title: "Help is here", body: "Open the Help centre or replay this tour any time from Help." },
];

function rectOf(target?: string): DOMRect | null {
  if (!target) return null;
  const el = document.querySelector(`[data-tour="${target}"]`);
  return el ? el.getBoundingClientRect() : null;
}

export default function Tour({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const step = STEPS[i];

  const finish = useCallback(() => { tourState.complete(); setI(0); onClose(); }, [onClose]);

  useLayoutEffect(() => {
    if (!open) return;
    const update = () => setRect(rectOf(step.target));
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [open, step]);

  useEffect(() => { if (open) nextRef.current?.focus(); }, [open, i]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); finish(); }
      if (e.key === "ArrowRight") setI((x) => Math.min(STEPS.length - 1, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, finish]);

  if (!open) return null;
  const pad = 6;
  const card = rect
    ? { top: Math.min(window.innerHeight - 230, Math.max(16, rect.top - 8)), left: Math.min(window.innerWidth - 380, rect.right + 18) }
    : { top: window.innerHeight / 2 - 120, left: window.innerWidth / 2 - 180 };
  const last = i === STEPS.length - 1;

  return (
    <div className="fixed inset-0 z-[60]" role="dialog" aria-modal="true" aria-label="Product tour">
      {rect ? (
        <div className="tour-spot pointer-events-none absolute rounded-xl" style={{ top: rect.top - pad, left: rect.left - pad, width: rect.width + pad * 2, height: rect.height + pad * 2 }} />
      ) : <div className="absolute inset-0 bg-black/55" />}
      <div className="fade-up glass-strong sheen absolute w-[360px] rounded-2xl border p-5" style={card}>
        <div className="mb-2 flex items-center justify-between">
          <span className="eyebrow">Step {i + 1} of {STEPS.length}</span>
          <button onClick={finish} className="focus-ring rounded-md p-1 text-fg-3 hover:text-fg" aria-label="Skip tour"><X className="h-4 w-4" /></button>
        </div>
        <h2 className="mb-2 font-serif text-[26px] font-normal leading-[1.1] text-fg">{step.title}</h2>
        <p className="text-[14px] leading-relaxed text-fg-2">{step.body}</p>
        <div className="mt-4 flex items-center justify-between">
          <button onClick={finish} className="focus-ring rounded-md px-1 text-[13px] text-fg-3 hover:text-fg">Skip tour</button>
          <div className="flex gap-2">
            {i > 0 && <button onClick={() => setI(i - 1)} className="focus-ring rounded-lg border hairline px-3 py-1.5 text-[13.5px] text-fg-2 hover:bg-white/[0.05]">Back</button>}
            <button ref={nextRef} onClick={() => (last ? finish() : setI(i + 1))} className="focus-ring rounded-lg bg-brand px-3.5 py-1.5 text-[13.5px] font-semibold text-[#1c0d03] hover:bg-brand-soft">
              {last ? "Done" : "Next"}
            </button>
          </div>
        </div>
        <div className="mt-4 flex justify-center gap-1.5" aria-hidden>
          {STEPS.map((_, k) => <span key={k} className={`h-1.5 rounded-full transition-all ${k === i ? "w-4 bg-accent" : "w-1.5 bg-white/15"}`} />)}
        </div>
      </div>
    </div>
  );
}
