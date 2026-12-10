import type { ReactNode } from "react";
import { Card, Kbd, MaskedValue, PageBody, SectionHeader } from "../components/ui";
import { useCockpit } from "./data";

function Row({ k, v }: { k: string; v: ReactNode }) {
  return <div className="grid grid-cols-[240px_1fr] gap-4 border-b hairline py-3 text-[14px] leading-relaxed last:border-0"><dt className="text-fg-3">{k}</dt><dd className="text-fg">{v}</dd></div>;
}

export default function Settings() {
  const { metrics } = useCockpit();
  const c = metrics?.config;
  return (
    <PageBody width="max-w-[920px]">
        <section>
          <SectionHeader eyebrow="Workspace" title="How Servix works here" />
          <Card className="px-6 py-2">
          <dl>
            <Row k="Dealership records" v="Sample dealership (Sharma Motors Service, Bengaluru) used by the assignment's test tools" />
            <Row k="Conversations come from" v="The 100 sample conversations supplied with the Trackaroo assignment, only the ones you choose to read. There is no WhatsApp or SMS connection, and Servix never sends messages to customers." />
            <Row k="Sign-in" v="Not needed. Each browser gets its own private workspace." />
            <Row k="Bookings" v="Only the slot the customer asked for, and only if it is free. Otherwise Servix waits for the customer." />
            <Row k="Mark for service manager" v="Marked in this workspace only. Nobody is notified. Kept until the Servix server restarts." />
            <Row k="Sales lead statuses" v="Reviewed, follow-up requested, qualified and not qualified are kept in this workspace only, until the server restarts. No salesperson is notified or assigned." />
            <Row k="If the AI is unavailable" v="Servix uses safe rules: urgent cases are still flagged, nothing uncertain is booked." />
          </dl>
          </Card>
        </section>
        <section>
          <SectionHeader eyebrow="Data" title="Privacy" />
          <Card className="px-6 py-2">
          <dl>
            <Row k="Phone numbers" v="Hidden except the last 4 digits" />
            <Row k="Registration numbers" v={<>Partly hidden (e.g. <MaskedValue value="KA51••53" kind="registration" />)</>} />
            <Row k="Where your conversations are kept" v="In this server's memory, only for your browser's workspace. They are lost when the server restarts." />
          </dl>
          </Card>
        </section>
        <section>
          <SectionHeader eyebrow="For managers" title="Technical configuration" />
          <Card className="px-6 py-2">
          <dl>
            <Row k="AI" v={c ? (c.llm_enabled ? "On" : "Off, using safe rules only") : "Loading"} />
            <Row k="Models (in order)" v={c?.model_order.join(", then ") || "None"} />
            <Row k="Max AI calls per conversation" v={c?.max_llm_calls_per_conversation ?? "Loading"} />
            <Row k="Time limit per conversation" v={c ? `${c.request_deadline_s} s` : "Loading"} />
            <Row k="Conversations processed at once" v={c ? `${c.max_concurrent} (queue up to ${c.max_queue})` : "Loading"} />
            <Row k="Prompt version" v={c?.prompt_version ?? "Loading"} />
          </dl>
          </Card>
        </section>
        <section>
          <SectionHeader eyebrow="Speed" title="Keyboard shortcuts" />
          <Card className="px-6 py-2">
          <dl>
            <Row k="Switch section" v={<><Kbd>1</Kbd> to <Kbd>7</Kbd></>} />
            <Row k="Browse supplied conversations" v={<Kbd>B</Kbd>} />
            <Row k="Show or hide details" v={<Kbd>D</Kbd>} />
            <Row k="Next / previous conversation" v={<><Kbd>J</Kbd> <Kbd>K</Kbd></>} />
            <Row k="Search" v={<Kbd>/</Kbd>} />
            <Row k="Read again" v={<Kbd>R</Kbd>} />
            <Row k="Mark for manager / return to queue" v={<Kbd>H</Kbd>} />
            <Row k="Help" v={<Kbd>?</Kbd>} />
          </dl>
          </Card>
        </section>
    </PageBody>
  );
}
