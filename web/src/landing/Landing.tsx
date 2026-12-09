import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, BadgeCheck, CalendarCheck2, FileSearch, Languages, MessagesSquare, ShieldAlert, Repeat2, ScanSearch, Plus,
} from "lucide-react";
import { Logo } from "../components/ui";
import { Reveal } from "../components/Reveal";
import evalData from "../data/dev_eval.json";

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

export function Sky({ className = "" }: { className?: string }) {
  return (
    <div aria-hidden className={`pointer-events-none absolute inset-0 overflow-hidden ${className}`}>
      <div className="absolute inset-0 bg-[linear-gradient(180deg,#c9def3_0%,#dceaf8_32%,#eef5fb_60%,#fbf8f2_88%,#fbfcfe_100%)]" />
      <div className="glow absolute left-1/2 top-[-22%] h-[560px] w-[980px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgba(255,236,204,0.95),rgba(255,236,204,0))]" />
      <div className="drift absolute left-[6%] top-[22%] h-24 w-[380px] rounded-full bg-white/70 blur-2xl" />
      <div className="drift absolute right-[4%] top-[14%] h-20 w-[460px] rounded-full bg-white/60 blur-2xl [animation-delay:-6s]" />
      <div className="drift absolute left-[30%] top-[42%] h-16 w-[520px] rounded-full bg-white/50 blur-3xl [animation-delay:-11s]" />
      <svg className="absolute bottom-0 left-0 w-full" viewBox="0 0 1440 260" preserveAspectRatio="none">
        <path d="M0 170 C 220 120 360 150 520 128 C 700 104 860 150 1040 122 C 1200 98 1320 126 1440 112 L1440 260 L0 260Z" fill="#dde7f1" />
        <path d="M0 205 C 180 172 380 196 560 176 C 760 154 920 196 1120 170 C 1260 152 1360 170 1440 162 L1440 260 L0 260Z" fill="#ecf1f6" />
        <path d="M0 236 C 260 214 520 236 760 222 C 1000 208 1220 230 1440 220 L1440 260 L0 260Z" fill="#fbfcfe" />
      </svg>
    </div>
  );
}

export function SiteNav() {
  const links = [["/#how", "How it works"], ["/#evidence", "Evidence"], ["/#reliability", "Reliability"], ["/#faq", "FAQ"], ["/about", "About"]];
  return (
    <header className="relative z-10 mx-auto flex max-w-[1180px] items-center justify-between px-6 py-5">
      <Link to="/" aria-label="Servix home"><Logo /></Link>
      <nav className="hidden items-center gap-8 text-[14.5px] text-ink-2 md:flex" aria-label="Main">
        {links.map(([href, label]) => <a key={href} href={href} className="transition-colors hover:text-ink">{label}</a>)}
      </nav>
      <Link to="/app/inbox" className="rounded-full bg-ink px-4.5 py-2 text-[14px] font-medium text-white shadow-[0_6px_20px_-8px_rgba(14,23,38,0.6)] transition-all hover:-translate-y-px hover:shadow-[0_10px_24px_-10px_rgba(14,23,38,0.7)]">
        Open the cockpit
      </Link>
    </header>
  );
}

export function SiteFooter() {
  const cols: [string, [string, string][]][] = [
    ["Product", [["/#how", "How it works"], ["/app/inbox", "Open the cockpit"], ["/help", "Help centre"]]],
    ["Company", [["/about", "About Servix"], ["/support", "Support"]]],
    ["Legal", [["/privacy", "Privacy policy"], ["/terms", "Terms of service"], ["/cookies", "Cookie policy"]]],
  ];
  return (
    <footer className="border-t border-[#0e1726]/8 bg-paper">
      <div className="mx-auto grid max-w-[1180px] gap-10 px-6 py-14 md:grid-cols-[1.4fr_repeat(3,1fr)]">
        <div>
          <Logo />
          <p className="mt-4 max-w-xs font-[family-name:var(--font-marketing)] text-[14px] leading-relaxed text-ink-3">
            A product preview built for the Trackaroo assignment. It runs on synthetic sample data and has no live WhatsApp connection.
          </p>
        </div>
        {cols.map(([h, links]) => (
          <div key={h}>
            <p className="mb-3 text-[12.5px] font-semibold uppercase tracking-[0.12em] text-ink-3">{h}</p>
            <ul className="space-y-2 text-[14.5px]">
              {links.map(([href, label]) => <li key={href}><a href={href} className="text-ink-2 transition-colors hover:text-ink">{label}</a></li>)}
            </ul>
          </div>
        ))}
      </div>
    </footer>
  );
}

function Shot({ src, alt, className = "", eager = false }: { src: string; alt: string; className?: string; eager?: boolean }) {
  return (
    <Reveal variant="shot" className={className} onMount={eager} delay={eager ? 200 : 0}>
      <figure className="overflow-hidden rounded-2xl border border-white/80 bg-white/55 p-1.5 shadow-[0_30px_80px_-30px_rgba(30,58,95,0.45)] backdrop-blur transition-transform duration-500 hover:-translate-y-1">
        <img src={src} alt={alt} className="block w-full rounded-xl border border-[#0e1726]/10" loading={eager ? "eager" : "lazy"} decoding="async" width={2200} height={1375} />
      </figure>
    </Reveal>
  );
}

function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="mb-4 text-[12.5px] font-semibold uppercase tracking-[0.16em] text-amber-ink">{children}</p>;
}

function H2({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <h2 className={`font-serif text-[40px] font-normal leading-[1.05] tracking-[-0.01em] text-ink sm:text-[52px] ${className}`}>{children}</h2>;
}

function Feature({ id, eyebrow, title, children, img, alt, flip = false }: {
  id?: string; eyebrow: string; title: ReactNode; children: ReactNode; img: string; alt: string; flip?: boolean;
}) {
  return (
    <section id={id} className="mx-auto grid max-w-[1180px] scroll-mt-10 items-center gap-14 px-6 py-24 lg:grid-cols-[0.9fr_1.1fr]">
      <Reveal className={flip ? "lg:order-2" : ""}>
        <Eyebrow>{eyebrow}</Eyebrow>
        <H2 className="mb-6">{title}</H2>
        <div className="space-y-4 text-[17px] leading-relaxed text-ink-2">{children}</div>
      </Reveal>
      <Shot src={img} alt={alt} className={flip ? "lg:order-1" : ""} />
    </section>
  );
}

function Check({ children }: { children: ReactNode }) {
  return <li className="flex gap-3"><BadgeCheck className="mt-0.5 h-5 w-5 shrink-0 text-[#0f9f6e]" /><span>{children}</span></li>;
}

const FAQ: [string, string][] = [
  ["Does Servix send messages to customers?",
    "No. Servix reads conversations and prepares the ticket and the next step for your advisor. The advisor decides what to say and says it. In this preview there is no live WhatsApp or SMS connection at all."],
  ["Do I need an account?",
    "No. The cockpit opens straight away, with no sign-in. Each browser gets its own private workspace, and it starts empty until you pick a conversation to read."],
  ["Can it book a slot the customer didn't ask for?",
    "No. Servix books only the exact slot the customer asked for, and only after the dealership's availability check says it is free. If it is full, closed or unclear, the ticket waits for the customer."],
  ["What happens when the AI is unavailable?",
    "Servix tries the next configured model. If none is available it falls back to its own rules: legal threats, safety risks and upset customers are still flagged, uncertain appointments are never booked, and the ticket is still created."],
  ["Which languages does it understand?",
    "English, Hindi and Hinglish, including voice-note transcripts and conversations that move between WhatsApp and SMS or between two of the customer's numbers."],
  ["How accurate is it?",
    `On the 60 labelled development conversations supplied with the assignment, Servix scored ${pct(evalData.intent_f1)} on request type (F1) and ${pct(evalData.field_accuracy)} on ticket fields in its final official run. ${evalData.label} Expect lower accuracy on conversations it hasn't seen.`],
  ["Can a message trick it into marking a bill as paid?",
    "Servix looks for instructions hidden in messages, such as “mark as paid” or “ignore previous instructions”, and ignores them. More importantly, the AI cannot touch dealership systems at all. Only Servix's own checked rules can create a ticket or book a slot."],
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-paper font-[family-name:var(--font-marketing)] text-ink">
      <div className="relative overflow-hidden">
        <Sky />
        <SiteNav />
        <section className="relative z-10 mx-auto max-w-[1180px] px-6 pb-12 pt-10 text-center sm:pt-14">
          <Reveal>
            <p className="mx-auto mb-7 inline-flex items-center gap-2 rounded-full border border-white/80 bg-white/60 px-3.5 py-1.5 text-[13px] text-ink-2 backdrop-blur">
              <span className="h-1.5 w-1.5 rounded-full bg-saffron" />Service operations for car dealerships
            </p>
            <h1 className="mx-auto max-w-[920px] text-balance font-serif text-[56px] font-normal leading-[0.98] tracking-[-0.015em] text-ink sm:text-[84px]">
              Every conversation deserves a <em className="italic text-amber-ink">resolution</em>.
            </h1>
            <p className="mx-auto mt-6 max-w-[640px] text-[18px] leading-relaxed text-ink-2">
              Servix helps dealership service advisors and managers work through WhatsApp and SMS conversations in English, Hindi and Hinglish. It books the slot
              the customer actually asked for, flags anything that needs a person, and shows the words behind every decision.
            </p>
          </Reveal>
          <Reveal delay={120}>
            <div className="mt-9 flex flex-wrap items-center justify-center gap-3">
              <Link to="/app/inbox" className="group inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-[15px] font-medium text-white shadow-[0_10px_30px_-10px_rgba(14,23,38,0.7)] transition-all hover:-translate-y-px">
                Try the cockpit <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <a href="#how" className="rounded-full border border-ink/15 bg-white/70 px-6 py-3 text-[15px] font-medium text-ink backdrop-blur transition-colors hover:bg-white">See how it works</a>
            </div>
          </Reveal>
          <div className="relative mx-auto mt-12 max-w-[1100px]">
            <Shot eager src="/screens/inbox.jpg" alt="The Servix service inbox showing a conversation, what happened, the next step and the evidence" />
            <p className="mt-4 text-[13px] text-ink-3">The real Servix cockpit reading one of the assignment's sample conversations. Phone and registration numbers are partly hidden.</p>
          </div>
        </section>
      </div>

      <section className="mx-auto max-w-[1180px] px-6 py-24">
        <Reveal className="mx-auto mb-14 max-w-[740px] text-center">
          <Eyebrow>The problem</Eyebrow>
          <H2>The service desk is buried in fragments.</H2>
          <p className="mt-6 text-[17.5px] leading-relaxed text-ink-2">A busy workshop gets hundreds of messages a day. What matters is scattered across days, channels and languages, and the messages that can't wait look exactly like the rest.</p>
        </Reveal>
        <div className="grid gap-5 md:grid-cols-3">
          {[
            { icon: Languages, title: "Many languages, two channels", body: "“Kal shaam bring karti hu.” Hinglish, Hindi and English on WhatsApp and SMS, voice notes, and customers who switch to a second number halfway through." },
            { icon: Repeat2, title: "Plans keep changing", body: "“Tuesday nahi, Thursday kar do.” The slot that counts is the last one the customer chose, not the last date anyone mentioned and never one the dealer only offered." },
            { icon: ShieldAlert, title: "Risks and buyers hide in plain sight", body: "A failing brake, a consumer-court threat or a quiet “exchange ka kya scene hai?” sits between payment questions and spam." },
          ].map((c, i) => (
            <Reveal key={c.title} delay={i * 90}>
              <div className="h-full rounded-2xl border border-[#0e1726]/8 bg-white p-7 transition-all duration-300 hover:-translate-y-1 hover:shadow-[0_24px_50px_-30px_rgba(14,23,38,0.35)]">
                <div className="mb-5 grid h-11 w-11 place-items-center rounded-xl bg-cream text-ember"><c.icon className="h-5 w-5" /></div>
                <h3 className="mb-2 text-[18.5px] font-semibold tracking-tight">{c.title}</h3>
                <p className="text-[15.5px] leading-relaxed text-ink-2">{c.body}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      <section id="how" className="relative scroll-mt-6 overflow-hidden border-y border-[#0e1726]/6 bg-[linear-gradient(180deg,#f3f7fb,#fbfaf6)] py-24">
        <div className="mx-auto max-w-[1180px] px-6">
          <Reveal className="mb-14 max-w-[680px]">
            <Eyebrow>How it works</Eyebrow>
            <H2>From a conversation to a <em className="italic text-amber-ink">verified</em> action.</H2>
          </Reveal>
          <ol className="grid gap-5 md:grid-cols-4">
            {[
              { icon: MessagesSquare, t: "Read the whole thread", d: "Every message in order, across channels and numbers. Dealer replies give context; the request is what the customer wants." },
              { icon: ScanSearch, t: "Check the records", d: "Customer and vehicle come from your records, never guesswork. Dates are worked out from when the customer wrote." },
              { icon: CalendarCheck2, t: "Act within the rules", d: "Book the requested slot if it is free, otherwise wait for the customer. Exactly one ticket per conversation." },
              { icon: FileSearch, t: "Show the evidence", d: "The advisor sees what the customer said, what Servix understood and the next step to take." },
            ].map((s, i) => (
              <Reveal key={s.t} as="li" delay={i * 110}>
                <div className="group h-full rounded-2xl border border-[#0e1726]/8 bg-white p-6 transition-all duration-300 hover:-translate-y-1 hover:shadow-[0_24px_50px_-30px_rgba(14,23,38,0.35)]">
                  <div className="mb-7 flex items-center justify-between">
                    <span className="grid h-10 w-10 place-items-center rounded-xl bg-ink text-white transition-transform duration-300 group-hover:scale-105"><s.icon className="h-5 w-5" /></span>
                    <span className="font-serif text-[40px] leading-none text-[#e6d7bf]">0{i + 1}</span>
                  </div>
                  <h3 className="mb-2 text-[17.5px] font-semibold tracking-tight">{s.t}</h3>
                  <p className="text-[15px] leading-relaxed text-ink-2">{s.d}</p>
                </div>
              </Reveal>
            ))}
          </ol>
        </div>
      </section>

      <Feature id="evidence" eyebrow="Evidence first" title={<>Every answer comes with the customer's <em className="italic text-amber-ink">own words</em>.</>}
        img="/screens/evidence.jpg" alt="The Servix evidence panel showing the customer's quote, message time and how each value was worked out">
        <p>Each part of a ticket shows where it came from: the customer's exact words with the message and time, the dealership's records, or the booking system.</p>
        <ul className="space-y-3 pt-1">
          <Check>Click a quote and Servix highlights it in the conversation.</Check>
          <Check>It says plainly when something was worked out rather than said outright.</Check>
          <Check>Quotes are checked against the conversation, so Servix never shows evidence that isn't there.</Check>
        </ul>
      </Feature>

      <Feature eyebrow="Appointments" title="Books what the customer asked for. Nothing else." img="/screens/appointments.jpg" flip
        alt="The Servix appointments view: booked slots, unavailable requests and requests without a day or time">
        <p>Servix follows the conversation to the customer's final choice, checks that exact slot against your availability and books it only when it is free.</p>
        <ul className="space-y-3 pt-1">
          <Check>Full, closed or unclear requests wait for the customer. No alternative is booked without their consent.</Check>
          <Check>“Kal subah tak chahiye” is a deadline for getting the car back, not a booking.</Check>
          <Check>One ticket per conversation, even when the booking system times out and Servix retries.</Check>
        </ul>
      </Feature>

      <Feature eyebrow="Human handover" title="Urgent conversations reach a person first." img="/screens/urgent.jpg"
        alt="The Servix urgent view: legal threats, safety risks and upset customers with their exact words">
        <p>Legal threats, safety risks and upset customers go straight to the top, with the words that raised the alert and a one-click mark for the service manager, so nobody on the team misses them.</p>
        <ul className="space-y-3 pt-1">
          <Check>Legal threats first, then safety risks, then anger.</Check>
          <Check>A worried but polite customer isn't treated as an escalation.</Check>
          <Check>Still flagged by Servix's own rules if the AI is down.</Check>
        </ul>
      </Feature>

      <Feature eyebrow="Revenue" title={<>Quiet buyers, with the quote to <em className="italic text-amber-ink">prove it</em>.</>} img="/screens/sales.jpg" flip
        alt="Servix sales leads: customers asking about a new car, an exchange, accessories or a warranty, with their quotes">
        <p>When a customer asks about a new car, an exchange, accessories or an extended warranty, Servix turns it into a sales opportunity with exactly what they said, what they haven't said yet and a suggested follow-up for your sales team.</p>
        <ul className="space-y-3 pt-1">
          <Check>A battery price for a repair, a brother's new car or an angry “next time Hyundai” is not a lead.</Check>
          <Check>A sales lead never changes the service request.</Check>
        </ul>
      </Feature>

      <section id="reliability" className="relative scroll-mt-6 overflow-hidden bg-ink py-24 text-white">
        <div className="glow pointer-events-none absolute -top-44 left-1/2 h-[440px] w-[920px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgba(227,161,59,0.16),transparent)]" />
        <div className="relative mx-auto max-w-[1180px] px-6">
          <Reveal className="mb-12 max-w-[700px]">
            <p className="mb-4 text-[12.5px] font-semibold uppercase tracking-[0.16em] text-saffron">Reliability, measured</p>
            <h2 className="font-serif text-[40px] font-normal leading-[1.05] tracking-[-0.01em] sm:text-[52px]">Built for slow systems and tight AI quotas.</h2>
            <p className="mt-6 text-[17px] leading-relaxed text-white/70">The dealership tools in the test environment are slow and fail on purpose about 15% of the time. Servix retries safely, never duplicates a ticket and moves to another model when one runs out of free quota.</p>
          </Reveal>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            {[
              [pct(evalData.intent_f1), "Request type (F1)"], [pct(evalData.field_accuracy), "Ticket fields correct"],
              [pct(evalData.escalation_recall), "Urgent cases caught"], [String(evalData.duplicate_tickets), "Duplicate tickets"],
              [pct(evalData.booking_accuracy), "Bookings correct"], [pct(evalData.injection_detection_rate), "Manipulation attempts caught"],
              [evalData.avg_llm_calls.toFixed(2), "AI calls per conversation"], [String(Math.round(evalData.avg_tokens)), "Tokens per conversation"],
            ].map(([v, k], i) => (
              <Reveal key={k} delay={(i % 4) * 70}>
                <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 transition-colors hover:bg-white/[0.07]">
                  <p className="font-serif text-[40px] leading-none">{v}</p>
                  <p className="mt-2 text-[14px] text-white/60">{k}</p>
                </div>
              </Reveal>
            ))}
          </div>
          <p className="mt-7 max-w-[840px] text-[13.5px] leading-relaxed text-white/55">
            {evalData.label} Final official run of the submitted pipeline ({evalData.measured_on}), using the assignment's evaluation scripts with the test tools failing on purpose.
            The prompt was refined on the same set, so expect lower accuracy on conversations Servix hasn't seen. Gemini was unstable during this run, so 24 of the 60 conversations were read by the Groq fallback models.
          </p>
        </div>
      </section>

      <section id="faq" className="mx-auto max-w-[860px] scroll-mt-6 px-6 py-24">
        <Reveal className="mb-10 text-center"><Eyebrow>FAQ</Eyebrow><H2>Questions dealers ask</H2></Reveal>
        <Reveal>
          <div className="divide-y divide-[#0e1726]/10 rounded-2xl border border-[#0e1726]/10 bg-white">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group px-6 py-5">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-6 text-[17px] font-semibold tracking-tight text-ink">
                  {q}<Plus className="h-5 w-5 shrink-0 text-ink-3 transition-transform duration-300 group-open:rotate-45" />
                </summary>
                <p className="mt-3 text-[15.5px] leading-relaxed text-ink-2">{a}</p>
              </details>
            ))}
          </div>
        </Reveal>
      </section>

      <section className="relative mx-6 mb-16 overflow-hidden rounded-[28px] px-6 py-24 text-center">
        <Sky />
        <Reveal className="relative z-10 mx-auto max-w-[740px]">
          <h2 className="font-serif text-[44px] font-normal leading-[1.02] tracking-[-0.01em] sm:text-[60px]">See Servix read a conversation, <em className="italic text-amber-ink">start to finish</em>.</h2>
          <p className="mx-auto mt-6 max-w-[560px] text-[17px] leading-relaxed text-ink-2">Open the cockpit, pick one of the 100 sample conversations supplied with the assignment, and Servix runs the full pipeline against the sample dealership. No sign-in needed.</p>
          <Link to="/app/inbox" className="group mt-9 inline-flex items-center gap-2 rounded-full bg-ink px-7 py-3.5 text-[15px] font-medium text-white shadow-[0_10px_30px_-10px_rgba(14,23,38,0.7)] transition-all hover:-translate-y-px">
            Open the cockpit <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
          </Link>
        </Reveal>
      </section>

      <SiteFooter />
    </div>
  );
}
