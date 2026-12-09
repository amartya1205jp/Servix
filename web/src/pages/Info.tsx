import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, Copy, Check } from "lucide-react";
import { SiteFooter, SiteNav } from "../landing/Landing";
import { Reveal } from "../components/Reveal";
import { tourState, workspaceId } from "../lib/prefs";

const REPO = "https://github.com/Amartya989870xxxx/Servix";

function Page({ eyebrow, title, intro, draft = false, children }: {
  eyebrow: string; title: string; intro?: ReactNode; draft?: boolean; children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-paper font-[family-name:var(--font-marketing)] text-ink">
      <div className="relative bg-[linear-gradient(180deg,#e2edf8,#fbfcfe)]"><SiteNav /></div>
      <main className="mx-auto max-w-[760px] px-6 pb-24 pt-10">
        <Reveal>
          <p className="mb-3 text-[12.5px] font-semibold uppercase tracking-[0.16em] text-amber-ink">{eyebrow}</p>
          <h1 className="font-serif text-[48px] font-normal leading-[1.04] tracking-[-0.01em] sm:text-[58px]">{title}</h1>
          {intro && <p className="mt-5 text-[18px] leading-relaxed text-ink-2">{intro}</p>}
          {draft && (
            <div className="mt-6 flex gap-3 rounded-xl border border-[#e8c98f] bg-cream px-4 py-3 text-[14.5px] leading-relaxed text-[#6b4a14]" role="note">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span><b>Product-preview draft.</b> This page describes how the current Servix preview actually works. It is not yet a binding legal document. The operating company, its registered details and a contact address will be added once the business details are final.</span>
            </div>
          )}
        </Reveal>
        <div className="prose-servix mt-10 space-y-8 text-[16.5px] leading-relaxed text-ink-2">{children}</div>
      </main>
      <SiteFooter />
    </div>
  );
}

function S({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-3 text-[20px] font-semibold tracking-tight text-ink">{title}</h2>
      <div className="space-y-3">{children}</div>
    </section>
  );
}

const List = ({ items }: { items: ReactNode[] }) => <ul className="list-disc space-y-1.5 pl-5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;

export function About() {
  return (
    <Page eyebrow="About" title="About Servix" intro="Servix helps dealership service advisors and service managers turn customer conversations into clear, checked next steps.">
      <S title="What it does">
        <p>A service advisor gets messages all day, in English, Hindi and Hinglish, across WhatsApp and SMS. Servix reads each conversation, works out what the customer wants, checks the customer and vehicle against dealership records, books the slot the customer asked for when it is free, and flags anything that needs a person.</p>
        <p>Every answer links back to the customer's own words, so the advisor can check it before replying.</p>
        <p>The cockpit is an internal workspace for dealership staff. Customers keep talking to the dealership on WhatsApp and SMS as they do today; there is no customer-facing Servix portal.</p>
      </S>
      <S title="Where it stands today">
        <p>Servix is a product preview built for the Trackaroo AI Engineer assignment. Some of it is real and some of it is not yet:</p>
        <List items={[
          "Real: the full reading pipeline, the booking rules, safety and legal escalation, sales-lead detection with exact quotes, and protection against instructions hidden in messages.",
          "Real: the cockpit and its views, running every conversation through the full pipeline against the assignment's dealership test tools.",
          "Sample data: the conversations are the 100 synthetic WhatsApp and SMS threads supplied with the Trackaroo assignment, and the dealership records are the assignment's test data.",
          "Not part of this preview: a live WhatsApp or SMS connection and sign-in. The cockpit opens without an account.",
        ]} />
      </S>
      <S title="How it is built">
        <p>A FastAPI service runs the pipeline. Free-tier AI models from Google (Gemini) and Groq read the conversation, and Servix's own rules decide every action. If the AI is unavailable, Servix keeps working on its rules alone and never books an uncertain slot.</p>
        <p>Measured results on the assignment's 60 labelled development conversations are shown on the home page, with a clear label that they are development-set numbers.</p>
      </S>
    </Page>
  );
}

export function Privacy() {
  return (
    <Page eyebrow="Legal" title="Privacy policy" draft intro="What the Servix preview does with the information you give it.">
      <S title="What Servix processes">
        <List items={[
          "The sample conversations you choose to read. They are synthetic test data supplied with the Trackaroo assignment, not real customer messages. You cannot type in or upload your own conversations.",
          "An anonymous workspace id created in your browser, so your conversations stay separate from other visitors'.",
        ]} />
      </S>
      <S title="Who else sees the conversation">
        <p>To read a conversation, Servix sends its text to the AI providers configured on the server: Google's Gemini API and Groq. Both are used on their free tiers. Google states that content sent on the free tier may be used to improve its products. Only the synthetic sample conversations are ever sent.</p>
        <p>Servix does not send conversations anywhere else, and it never sends messages to customers.</p>
      </S>
      <S title="Where it is kept, and for how long">
        <List items={[
          "Conversations and their results are held in the server's memory for your workspace only, up to 100 at a time.",
          "They are deleted when the server restarts, and you can remove any conversation yourself from the inbox.",
          "There is no database and no backup of conversations in this preview.",
        ]} />
      </S>
      <S title="What is shown and logged">
        <List items={[
          "The cockpit hides phone numbers except for the last four digits and partly hides registration numbers.",
          "Server logs record ids, timings and outcomes. They do not record message text or phone numbers.",
          "Our hosting providers may keep standard request logs, such as IP address and time, for security and operations.",
        ]} />
      </S>
      <S title="Your choices">
        <p>You can remove conversations at any time, and clear your browser's site data to drop your workspace id. Questions about this preview can be raised on the project's <a className="text-amber-ink underline" href={`${REPO}/issues`} target="_blank" rel="noreferrer">GitHub issues page</a>. A formal privacy contact will be added with the final business details.</p>
      </S>
    </Page>
  );
}

export function Terms() {
  return (
    <Page eyebrow="Legal" title="Terms of service" draft intro="The basic terms for using the Servix preview.">
      <S title="What this preview is">
        <p>Servix is offered here as a product preview for evaluation. It runs on sample dealership data and free-tier AI models, and it may change, slow down or be unavailable at any time.</p>
      </S>
      <S title="Using it responsibly">
        <List items={[
          "Don't try to overload, disrupt or misuse the service. Requests are rate limited to protect the shared AI quota.",
          "Don't rely on the preview for real customer decisions.",
        ]} />
      </S>
      <S title="AI results can be wrong">
        <p>Servix explains each answer and links it to the conversation so that a person can check it. The advisor stays responsible for what is said to the customer and for any booking made in a real system.</p>
      </S>
      <S title="No warranty">
        <p>The preview is provided as it is, without any promise of accuracy, availability or fitness for a particular purpose. Final terms, including the operating company and governing law, will be published with the confirmed business details.</p>
      </S>
    </Page>
  );
}

export function Cookies() {
  return (
    <Page eyebrow="Legal" title="Cookie policy" draft intro="Short version: Servix uses no cookies and no tracking.">
      <S title="Cookies">
        <p>The Servix website and cockpit do not set cookies. There is no analytics, advertising or tracking code, so there is nothing to accept or reject and no consent banner.</p>
      </S>
      <S title="What is stored in your browser">
        <p>The cockpit uses your browser's local storage, which stays on your device, for three things it needs to work:</p>
        <List items={[
          <><code className="rounded bg-[#eef2f6] px-1.5 py-0.5 text-[14px]">servix.workspace.v1</code>: an anonymous id that keeps your conversations separate from other visitors'.</>,
          <><code className="rounded bg-[#eef2f6] px-1.5 py-0.5 text-[14px]">servix.tour.v1</code>: whether you have finished or skipped the product tour.</>,
          <><code className="rounded bg-[#eef2f6] px-1.5 py-0.5 text-[14px]">servix.inbox.details</code>: whether you keep the details panel open in the inbox.</>,
        ]} />
        <p>You can remove them at any time by clearing this site's data in your browser.</p>
      </S>
      <S title="Fonts and third parties">
        <p>Fonts are served from the Servix site itself, so loading a page doesn't contact a font provider. If optional analytics are ever added, Servix will ask first, with options to reject, manage or accept, and nothing optional will run before you choose.</p>
      </S>
    </Page>
  );
}

const HELP: [string, ReactNode][] = [
  ["How do I get a conversation into my inbox?", <>In the cockpit, choose <b>Browse conversations</b>. You'll see the 100 WhatsApp and SMS conversations supplied with the Trackaroo assignment. Pick one, check the messages, and press <b>Read with Servix</b>. It appears in your inbox with its status and next step.</>],
  ["Are these real customers?", "No. They are synthetic sample conversations supplied with the assignment and are labelled as samples everywhere in the cockpit. Phone and registration numbers are partly hidden anyway. This preview has no WhatsApp or SMS connection, so it never receives live messages."],
  ["Do I need to sign in?", "No. The cockpit opens straight away. Each browser gets its own private workspace, which starts empty."],
  ["What do the statuses mean?", <List items={[
    <><b>Urgent</b>: a legal threat, a safety concern or an upset customer. Call them now.</>,
    <><b>Needs your attention</b>: something is unclear, such as which car or which day.</>,
    <><b>Booked</b>: the slot the customer asked for was free and is booked. The next step says whether the dealership already confirmed it in the conversation or you still need to tell the customer.</>,
    <><b>Waiting for customer</b>: their slot is full or closed, or they haven't chosen one. Nothing else was booked.</>,
    <><b>Marked for manager</b>: an advisor marked it for the service manager in this workspace. Nobody is notified, so tell your manager yourself.</>,
  ]} />],
  ["Why didn't Servix book the appointment?", "Servix only books the exact slot the customer asked for, and only when it is free. If the customer gave a day but no time, picked a full or closed slot, or hasn't decided, the ticket waits for them."],
  ["What do the evidence labels mean?", <List items={[
    <><b>Customer said</b>: taken from the customer's own words. Click the quote to find it.</>,
    <><b>Servix worked out</b>: Servix's reading, for example urgency from the appointment date.</>,
    <><b>Dealership records</b>: from the dealership's customer records.</>,
    <><b>Booking system</b>: confirmed with the booking tools.</>,
  ]} />],
  ["What does “Mark for service manager” do?", "It puts a mark on the conversation in this Servix workspace so the team can see it is meant for the service manager. Servix doesn't contact anyone: tell your service manager yourself. The mark is kept until the Servix server restarts, and Return to queue removes it."],
  ["What can I do with a sales lead?", "Open Sales leads. Each opportunity shows what the customer said in their own words, the car on record, what they haven't said yet and a suggested next step. You can mark it as reviewed, request a sales follow-up, record it as qualified or not qualified, and copy a ready-made summary to share through your dealership's usual channels. These statuses stay in this Servix workspace only: no salesperson is notified or assigned, and nothing is sent to the customer."],
  ["What happens if the AI is down?", "Servix still reads the conversation with its own rules. Urgent cases are still flagged, uncertain appointments are not booked and the conversation is marked for you to check."],
];

export function HelpCentre() {
  const navigate = useNavigate();
  return (
    <Page eyebrow="Help centre" title="Using Servix" intro="Short answers for service advisors.">
      <div className="flex flex-wrap gap-3">
        <button onClick={() => { tourState.reset(); navigate("/app/inbox"); }} className="rounded-full bg-ink px-5 py-2.5 text-[15px] font-medium text-white transition-transform hover:-translate-y-px">Replay the product tour</button>
        <Link to="/app/samples" className="rounded-full border border-ink/15 bg-white px-5 py-2.5 text-[15px] font-medium text-ink hover:bg-[#f6f8fb]">Browse supplied conversations</Link>
      </div>
      <div className="divide-y divide-[#0e1726]/10 rounded-2xl border border-[#0e1726]/10 bg-white">
        {HELP.map(([q, a]) => (
          <details key={q} className="group px-6 py-5">
            <summary className="cursor-pointer list-none text-[17px] font-semibold tracking-tight text-ink">{q}</summary>
            <div className="mt-3 text-[15.5px] leading-relaxed text-ink-2">{a}</div>
          </details>
        ))}
      </div>
      <S title="Keyboard shortcuts">
        <List items={["1 to 7: switch section", "B: browse supplied conversations", "J and K: next and previous conversation", "/: search", "R: read again", "H: mark for service manager or return to queue", "D: show or hide details", "?: show all shortcuts"]} />
      </S>
      <p>Still stuck? See <Link to="/support" className="text-amber-ink underline">Support</Link>.</p>
    </Page>
  );
}

export function Support() {
  const [copied, setCopied] = useState(false);
  const diag = `Servix preview\nPage: ${typeof window !== "undefined" ? window.location.href : ""}\nBrowser: ${typeof navigator !== "undefined" ? navigator.userAgent : ""}\nWorkspace: ${workspaceId().slice(0, 8)}…\nTime: ${new Date().toISOString()}`;
  return (
    <Page eyebrow="Support" title="Getting help" intro="Support here means help with Servix itself, not with your customers' conversations.">
      <S title="Is there a support team?">
        <p>Not yet. This is a product preview and there is no live support desk or chat behind it, so Servix won't pretend there is.</p>
      </S>
      <S title="Report a problem">
        <p>Open an issue on the project's <a className="text-amber-ink underline" href={`${REPO}/issues`} target="_blank" rel="noreferrer">GitHub page</a>. Describe what you did, what you expected and what happened. Please don't paste real customer details.</p>
        <p>These diagnostic details help. They contain no conversation content:</p>
        <pre className="whitespace-pre-wrap rounded-xl border border-[#0e1726]/10 bg-white p-4 text-[13.5px] text-ink-2">{diag}</pre>
        <button onClick={() => { void navigator.clipboard?.writeText(diag).then(() => setCopied(true)); }}
          className="inline-flex items-center gap-2 rounded-full border border-ink/15 bg-white px-4 py-2 text-[14.5px] text-ink hover:bg-[#f6f8fb]">
          {copied ? <><Check className="h-4 w-4" />Copied</> : <><Copy className="h-4 w-4" />Copy details</>}
        </button>
      </S>
      <S title="Customer conversations are different">
        <p>If you are working on a customer's request, use the cockpit's inbox. Urgent cases there can be handed to your service manager. Servix support can't see or act on your workspace.</p>
      </S>
      <p>Most questions are answered in the <Link to="/help" className="text-amber-ink underline">Help centre</Link>.</p>
    </Page>
  );
}
