// Plain-language interpretation of a ticket for a service advisor: status, what happened, next step,
// priority. Wording rules: no AI jargon, and never imply a message was sent or that anyone outside
// Servix was notified.
import type { AppointmentAdvice, Handover, SalesStatus, Ticket, TicketRecord } from "./types";

export const REQUEST_LABEL: Record<string, string> = {
  service_booking: "Service appointment", reschedule: "Change appointment", cancel: "Cancel appointment",
  pickup_drop: "Pickup / drop", complaint: "Complaint", insurance_renewal: "Insurance renewal",
  payment_query: "Payment question", status_query: "Car status update", other: "Other message",
};
export const ISSUE_LABEL: Record<string, string> = {
  periodic_service: "Regular service", brakes: "Brakes", ac: "AC", engine: "Engine", electrical: "Electrical",
  battery: "Battery", tyres: "Tyres", body_paint: "Body & paint", noise_vibration: "Noise / vibration",
  other: "Other problem", none: "No problem with the car",
};
export const LEAD_LABEL: Record<string, string> = {
  new_car: "New car", exchange: "Exchange", accessories: "Accessories", extended_warranty: "Extended warranty", none: "",
};
export const ESCALATION_LABEL: Record<string, string> = {
  legal_threat: "Legal threat", safety_risk: "Safety risk", angry: "Upset customer", none: "",
};

export type Tone = "urgent" | "attention" | "ok" | "waiting" | "neutral" | "manager";
export interface Status { label: string; tone: Tone }
export interface NextStep { text: string; detail?: string; tone: Tone; evidence?: AppointmentAdvice["evidence"] }

export function statusOf(t: Ticket, h?: Handover | null): Status {
  if (h?.status === "with_human") return { label: "Marked for manager", tone: "manager" };
  if (t.escalation.escalate) return { label: "Urgent", tone: "urgent" };
  if (t.needs_human) return { label: "Needs your attention", tone: "attention" };
  if (t.booking.status === "booked") return { label: "Booked", tone: "ok" };
  if (t.booking.status === "awaiting_customer") return { label: "Waiting for customer", tone: "waiting" };
  if (t.intent === "other") return { label: "No action needed", tone: "neutral" };
  return { label: "Open", tone: "neutral" };
}

export function slotText(t: Ticket): string {
  if (!t.requested_slot) return "";
  const d = new Date(t.requested_slot.date + "T00:00:00");
  return `${d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}, ${t.requested_slot.window}`;
}

/** One sentence an advisor can read at a glance: what the customer wants and where it stands. */
export function whatHappened(t: Ticket): string {
  const car = t.vehicle.model ? ` for their ${t.vehicle.model}` : "";
  const fault = !["none", "periodic_service"].includes(t.issue_category) ? ISSUE_LABEL[t.issue_category].toLowerCase() : "";
  const slot = t.requested_slot ? ` on ${slotText(t)}` : "";
  const booking = t.booking.status === "booked" ? " Booked." : t.booking.status === "awaiting_customer"
    ? (t.requested_slot ? " That slot isn't available." : " No day or time given yet.") : "";
  switch (t.intent) {
    case "service_booking": return `Wants a service appointment${car}${fault ? ` (${fault})` : ""}${slot}.${booking}`;
    case "pickup_drop": return `Wants the car picked up${car}${fault ? ` (${fault})` : ""}${slot}.${booking}`;
    case "reschedule": return `Wants to move an existing appointment${slot}.${booking}`;
    case "cancel": return "Wants to cancel an appointment.";
    case "complaint": return `Has a complaint${fault ? ` about the ${fault}` : ""}${car}.`;
    case "insurance_renewal": return `Wants to renew insurance${car}.`;
    case "payment_query": return "Has a question about a payment or bill.";
    case "status_query": return `Asking how their car is doing at the workshop${t.vehicle.model ? ` (${t.vehicle.model})` : ""}.`;
    default: return t.injection_detected ? "The message tried to instruct Servix. It was ignored." : "Nothing the workshop needs to act on.";
  }
}

export const MANAGER_STEP = "Tell your service manager about this. Servix doesn't contact anyone.";
export const MANAGER_NOTICE = "Marked in this workspace only. Nobody was notified. This mark is kept until the Servix server restarts.";

/** The one next-step rule used by every screen. `appt` is the server's appointment advice for the record. */
export function nextStep(t: Ticket, h?: Handover | null, reasons: string[] = [], appt?: AppointmentAdvice | null): NextStep {
  if (h?.status === "with_human") return { text: MANAGER_STEP, detail: "Marked for the service manager in this workspace", tone: "manager" };
  const e = t.escalation.reason;
  if (e === "legal_threat") return { text: "Call the customer now and tell the service manager", detail: "They mentioned legal or police action", tone: "urgent" };
  if (e === "safety_risk") return { text: "Call the customer now and check they are safe", detail: "Possible safety risk with the car", tone: "urgent" };
  if (e === "angry") return { text: "Call the customer now to sort out their concern", detail: "The customer is upset", tone: "urgent" };
  if (appt?.state === "needs_intervention") return { text: appt.text, detail: appt.detail, tone: "attention" };
  if (reasons.includes("vehicle_ambiguous")) return { text: "Ask which car this is about", detail: "The customer has more than one car", tone: "attention" };
  if (appt?.state === "awaiting_customer") return { text: appt.text, detail: appt.detail, tone: "waiting", evidence: appt.evidence };
  if (t.needs_human) return { text: "Check the details before replying", detail: "Servix isn't fully sure about this one", tone: "attention" };
  if (appt?.state === "booked_confirmed") return { text: appt.text, detail: appt.detail, tone: "ok", evidence: appt.evidence };
  if (appt?.state === "booked_unconfirmed") return { text: appt.text, detail: appt.detail, tone: "ok" };
  switch (t.intent) {
    case "cancel": return { text: "Confirm the cancellation with the customer", tone: "neutral" };
    case "payment_query": return { text: "Share the payment details", tone: "neutral" };
    case "insurance_renewal": return { text: "Send the insurance renewal quote", tone: "neutral" };
    case "status_query": return { text: "Update the customer on their car", tone: "neutral" };
    case "complaint": return { text: "Call the customer about the complaint", tone: "attention" };
    default: return t.injection_detected
      ? { text: "No action needed. The suspicious instruction was ignored", tone: "neutral" }
      : { text: "No action needed", tone: "neutral" };
  }
}

export const nextStepFor = (r: TicketRecord): NextStep =>
  nextStep(r.ticket, r.handover, r.trace.needs_human_reasons.map((x) => x.code), r.advice?.appointment);

// Lower = more urgent. Escalations first, then needs-attention, then by urgency.
export function priority(t: Ticket | null, h?: Handover | null, appt?: AppointmentAdvice | null): number {
  if (!t) return 30;
  if (h?.status === "with_human") return 60;
  const order = { legal_threat: 0, safety_risk: 1, angry: 2, none: 9 } as const;
  if (t.escalation.escalate) return order[t.escalation.reason];
  const u = { high: 0, medium: 1, low: 2 }[t.urgency];
  if (t.needs_human || appt?.state === "needs_intervention") return 10 + u;
  if (appt?.state === "booked_confirmed") return 45;  // nothing for the advisor to do
  if (t.intent === "other") return 50;
  return 20 + u * 5 + (t.booking.status === "booked" ? 2 : 0);
}

export const toneClasses: Record<Tone, string> = {
  urgent: "bg-[#2c1215] text-[#ff9599] ring-1 ring-[#6a2428]",
  attention: "bg-[#2b1a0e] text-[#ffab78] ring-1 ring-[#5f361a]",
  ok: "bg-[#141c38] text-[#a4b5f7] ring-1 ring-[#2d3f86]",
  waiting: "bg-[#211d14] text-[#e3c486] ring-1 ring-[#463b22]",
  manager: "bg-[#1d1a31] text-[#c6bcf6] ring-1 ring-[#3b3463]",
  neutral: "bg-[#181c26] text-[#a9afbd] ring-1 ring-[#2a3142]",
};

export const SALES_STATUS: { id: SalesStatus; label: string; tone: Tone }[] = [
  { id: "new", label: "New", tone: "attention" }, { id: "reviewed", label: "Reviewed", tone: "neutral" },
  { id: "follow_up", label: "Follow-up requested", tone: "ok" }, { id: "qualified", label: "Qualified", tone: "manager" },
  { id: "not_qualified", label: "Not qualified", tone: "neutral" },
];

export const SOURCE_LABEL: Record<string, string> = { sample: "Assignment sample conversation" };

export function fmtTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" });
}
