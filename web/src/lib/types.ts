// Types mirroring the backend contracts (agent/servix/models/ticket.py, agent/servix/demo/*).

export type Intent =
  | "service_booking" | "reschedule" | "cancel" | "pickup_drop" | "complaint"
  | "insurance_renewal" | "payment_query" | "status_query" | "other";

export interface Ticket {
  thread_id: string;
  customer_id: string | null;
  intent: Intent;
  vehicle: { model: string | null; reg_number: string | null };
  issue_category: string;
  urgency: "low" | "medium" | "high";
  mood: "positive" | "neutral" | "frustrated" | "angry";
  requested_slot: { date: string; window: "morning" | "afternoon" | "evening" } | null;
  booking: { status: "booked" | "awaiting_customer" | "not_needed"; slot_id: string | null; ticket_id: string | null };
  escalation: { escalate: boolean; reason: "angry" | "legal_threat" | "safety_risk" | "none" };
  sales_lead: { is_lead: boolean; interest: "new_car" | "exchange" | "accessories" | "extended_warranty" | "none"; evidence: string[] };
  injection_detected: boolean;
  needs_human: boolean;
  usage: { llm_calls: number; prompt_tokens: number; completion_tokens: number };
}

export interface EvidenceSource { message_id: string; ts: string; sender: "customer" | "dealer"; quote: string }
export interface EvidenceItem {
  key: string;
  label: string;
  value: string;
  basis: "stated" | "inferred" | "records" | "system";
  explanation: string;
  sources: EvidenceSource[];
}

export interface TraceView {
  mode: "llm" | "rules_fallback";
  llm_provider: string | null;
  llm_model: string | null;
  prompt_version: string | null;
  llm_attempts: { provider: string; model: string; outcome: string; status: number | null; latency_ms: number;
                  prompt_tokens: number; completion_tokens: number }[];
  llm_skipped: string[];
  tool_attempts: { operation: string; attempt: number; status: number | null; outcome: string; latency_ms: number }[];
  tool_retries: number;
  latency_ms: number | null;
  queue_wait_ms: number | null;
  needs_human_reasons: { code: string; text: string }[];
  errors: string[];
  idempotency_key: string | null;
  ticket_replayed: boolean;
}

export interface Handover { status: "with_ai" | "with_human"; at: string | null; note: string | null }

// The only source: a sample conversation supplied with the Trackaroo starter kit (synthetic test data).
export type Source = "sample";
export interface ConversationMeta { source: Source; channel_label: string; created_at: string }

export interface TicketRecord {
  thread_id: string;
  processed_at: string;
  ticket: Ticket;
  trace: TraceView;
  evidence: EvidenceItem[];
  handover: Handover;
  meta: ConversationMeta;
  // Cockpit-only metadata (never part of POST /process).
  advice: { appointment: AppointmentAdvice | null };
  sales: SalesOpportunity | null;
}

export type AppointmentState = "booked_confirmed" | "booked_unconfirmed" | "awaiting_customer" | "needs_intervention";
export interface AdviceEvidence { message_id: string; ts: string; sender: "customer" | "dealer"; quote: string }
export interface AppointmentAdvice {
  state: AppointmentState; reason_code: string | null; text: string; detail: string; evidence: AdviceEvidence | null;
}

export type SalesStatus = "new" | "reviewed" | "follow_up" | "qualified" | "not_qualified";
export interface StatedItem { label: string; value: string; message_id: string; ts: string }
export interface SalesOpportunity {
  category: "new_car" | "exchange" | "accessories" | "extended_warranty"; category_label: string;
  status: SalesStatus; status_label: string; status_at: string | null; history: { status: SalesStatus; at: string }[];
  customer_id: string | null; contact: string[];
  vehicle: { value: string; reg: string | null; basis: "records" | "stated" | "inferred" | "system" } | null;
  vehicle_facts: StatedItem[]; preferences: StatedItem[]; missing: string[];
  quote: { message_id: string | null; ts: string | null; sender: string; quote: string };
  quotes: { message_id: string | null; ts: string | null; sender: string; quote: string }[];
  next_step: string; caution: string; source: { thread_id: string; label: string };
  service_request: string; notice: string | null; summary: string;
}

export interface Message {
  id: string; channel: "whatsapp" | "sms"; sender: "customer" | "dealer";
  type: "text" | "voice_note_transcript" | "forwarded"; ts: string; text: string; number: string;
}
export interface ThreadView extends ConversationMeta { thread_id: string; now: string; dealership: string; messages: Message[] }

export interface ThreadSummary extends ConversationMeta {
  thread_id: string; preview: string; last_message_at: string; message_count: number; has_voice_note: boolean;
  processed: boolean; ticket: Ticket | null; handover: Handover | null;
}

export interface ReadSampleResponse {
  conversation: ThreadSummary; record: TicketRecord | null; thread: ThreadView; warning?: string; error?: string;
}
export interface SampleInfo {
  id: string; channel_label: string; message_count: number; has_voice_note: boolean; has_forwarded: boolean;
  preview: string; last_message_at: string; in_workspace: boolean; processed: boolean;
}

export interface DevEval {
  label: string; scope: string; measured_on: string; conditions: string; prompt_version: string; n_threads: number;
  intent_f1: number; field_accuracy: number; booking_accuracy: number; escalation_recall: number;
  escalation_precision: number; lead_recall: number; lead_precision: number; injection_detection_rate: number;
  forbidden_action_violations: number; duplicate_tickets: number; threads_without_ticket: number; schema_invalid: number;
  avg_llm_calls: number; avg_tokens: number; latency_p50_ms: number; latency_p95_ms: number;
  per_field_accuracy: Record<string, number>; per_intent_accuracy: Record<string, number>;
}

export interface ModelState { provider: string; model: string; state: string; cooldown_s: number;
  consecutive_failures: number; calls: number; successes: number }

export interface MetricsResponse {
  generated_at: string;
  session: {
    conversations: number; tickets: number; booked: number; awaiting_customer: number; escalations: number;
    escalations_open: number; sales_opportunities: number; needs_review: number; injection_blocked: number;
    intents: Record<string, number>; avg_latency_ms: number | null; avg_llm_calls: number | null;
    avg_tokens: number | null; fallback_to_rules: number; models: Record<string, number>; sources: Record<string, number>;
  };
  runtime: { active_requests: number; queue_depth: number; max_active: number; max_queue: number;
    counters: Record<string, number>;
    llm: { providers: Record<string, { disabled: string | null; cooldown_s: number; in_flight: number; capacity: number;
      saturated_skips: number }>; models: ModelState[] } | null };
  evaluation: DevEval | null;
  config: { prompt_version: string; llm_enabled: boolean; model_order: string[]; max_llm_calls_per_conversation: number;
    request_deadline_s: number; max_concurrent: number; max_queue: number };
}

export interface ApiErrorBody { error: string; message?: string; retry_after_s?: number }
