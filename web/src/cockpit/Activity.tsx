import { Link } from "react-router-dom";
import { Card, PageBody, SectionHeader, SectionTitle } from "../components/ui";
import { fmtTime } from "../lib/advisor";
import { useCockpit } from "./data";

function stateLabel(s: string): { text: string; cls: string } {
  if (s === "available") return { text: "Available", cls: "text-ok" };
  if (s.startsWith("cooldown")) return { text: "Resting (rate limit)", cls: "text-warn" };
  if (s.startsWith("disabled")) return { text: "Off (configuration)", cls: "text-bad" };
  if (s === "breaker_open") return { text: "Paused after errors", cls: "text-warn" };
  return { text: s, cls: "text-fg-2" };
}

export default function Activity() {
  const { metrics, records } = useCockpit();
  const recs = Object.values(records).sort((a, b) => b.processed_at.localeCompare(a.processed_at));
  const rt = metrics?.runtime;
  const s = metrics?.session;
  const ev = metrics?.evaluation;
  return (
    <PageBody>
      <section aria-labelledby="act-session">
        <SectionHeader eyebrow="This workspace" id="act-session" title="How Servix is reading"
          hint="For supervisors and technical staff. Advisors don't need this page to work the inbox." />
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            ["AI calls per conversation", s?.avg_llm_calls ?? "No data yet"],
            ["Tokens per conversation", s?.avg_tokens != null ? Math.round(s.avg_tokens) : "No data yet"],
            ["Read without AI (safe rules)", s?.fallback_to_rules ?? 0],
            ["Being processed now", `${rt?.active_requests ?? 0} of ${rt?.max_active ?? 0} (queue ${rt?.queue_depth ?? 0})`],
          ].map(([k, v]) => (
            <Card key={String(k)} className="p-5"><p className="mb-3 text-[13px] font-medium text-fg-2">{k}</p><p className="font-serif text-[32px] leading-none">{String(v)}</p></Card>
          ))}
        </div>
      </section>

      <section aria-labelledby="act-models">
        <SectionHeader eyebrow="Models and accuracy" id="act-models" title="Routing and measured results" />
        <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
          <Card className="p-5">
            <SectionTitle hint="tried in this order; Servix's safe rules are the last resort">AI models</SectionTitle>
            <table className="w-full text-left text-[13.5px]">
              <thead className="text-[12px] text-fg-3"><tr><th className="pb-2 font-medium">Model</th><th className="font-medium">State</th><th className="font-medium">Calls</th><th className="font-medium">Succeeded</th></tr></thead>
              <tbody>
                {(rt?.llm?.models ?? []).map((m) => {
                  const st = stateLabel(m.state);
                  return (
                    <tr key={m.model} className="border-t hairline">
                      <td className="py-2 text-fg"><span className="text-fg-3">{m.provider} / </span>{m.model}</td>
                      <td className={st.cls}>{st.text}{m.cooldown_s > 0 ? ` · ${Math.ceil(m.cooldown_s)} s` : ""}</td>
                      <td className="text-fg-2">{m.calls}</td><td className="text-fg-2">{m.successes}</td>
                    </tr>
                  );
                })}
                {!rt?.llm && <tr><td colSpan={4} className="py-3 text-fg-3">AI is not configured, so Servix runs on safe rules only.</td></tr>}
              </tbody>
            </table>
            <p className="mt-3 text-[12px] text-fg-3">Counts since this server started. At most {metrics?.config.max_llm_calls_per_conversation ?? 2} AI calls per conversation.</p>
          </Card>

          <Card className="p-5">
            <SectionTitle>Measured accuracy</SectionTitle>
            {ev ? (<>
              <p className="mb-3 text-[13px] font-medium text-fg">{ev.label}</p>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[13.5px]">
                {([["Request type (F1)", ev.intent_f1], ["Ticket fields", ev.field_accuracy], ["Bookings", ev.booking_accuracy],
                  ["Urgent cases caught", ev.escalation_recall], ["Sales leads caught", ev.lead_recall], ["Manipulation caught", ev.injection_detection_rate]] as [string, number][])
                  .map(([k, v]) => <div key={k} className="flex justify-between border-b hairline pb-1.5"><dt className="text-fg-3">{k}</dt><dd className="text-fg">{(v * 100).toFixed(1)}%</dd></div>)}
                <div className="flex justify-between border-b hairline pb-1.5"><dt className="text-fg-3">Duplicate tickets</dt><dd className="text-fg">{ev.duplicate_tickets}</dd></div>
                <div className="flex justify-between border-b hairline pb-1.5"><dt className="text-fg-3">Avg AI calls · tokens</dt><dd className="text-fg">{ev.avg_llm_calls.toFixed(2)} · {Math.round(ev.avg_tokens)}</dd></div>
              </dl>
              <p className="mt-3 text-[12px] leading-relaxed text-fg-3">{ev.scope} {ev.conditions}. Measured {ev.measured_on}.</p>
            </>) : <p className="text-[14px] text-fg-3">No evaluation file bundled.</p>}
          </Card>
        </div>
      </section>

      <section aria-labelledby="act-runs">
        <SectionHeader eyebrow="Run log" id="act-runs" title="Per conversation" />
        <Card className="overflow-hidden">
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full min-w-[900px] text-left text-[13.5px]">
              <thead className="text-[12px] text-fg-3"><tr className="border-b hairline bg-white/[0.02]">
                <th className="px-5 py-2.5 font-medium">Conversation</th><th className="font-medium">Read by</th><th className="font-medium">AI calls</th>
                <th className="font-medium">Tokens</th><th className="font-medium">Time</th><th className="font-medium">Tool retries</th><th className="font-medium">Fallback</th><th className="font-medium">When</th></tr></thead>
              <tbody>
                {recs.map((r) => {
                  const u = r.ticket.usage;
                  const fails = r.trace.llm_attempts.filter((a) => a.outcome !== "ok");
                  return (
                    <tr key={r.thread_id} className="border-b hairline last:border-0 hover:bg-white/[0.03]">
                      <td className="px-5 py-2.5"><Link to={`/app/inbox/${r.thread_id}`} className="text-accent hover:underline">{r.thread_id}</Link>
                        <span className="ml-2 text-[11.5px] text-fg-3">sample</span></td>
                      <td className="text-fg-2">{r.trace.mode === "llm" ? r.trace.llm_model : "safe rules"}</td>
                      <td className="text-fg-2">{u.llm_calls}</td><td className="text-fg-2">{u.prompt_tokens + u.completion_tokens}</td>
                      <td className="text-fg-2">{r.trace.latency_ms != null ? `${(r.trace.latency_ms / 1000).toFixed(1)} s` : "Not recorded"}</td>
                      <td className="text-fg-2">{r.trace.tool_retries}{r.trace.ticket_replayed ? " · ticket reused" : ""}</td>
                      <td className="text-fg-2">{fails.length ? fails.map((f) => `${f.model.replace("gemini-", "")} ${f.outcome}`).join(", ") : "None"}</td>
                      <td className="text-fg-3">{fmtTime(r.processed_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      </section>
    </PageBody>
  );
}
