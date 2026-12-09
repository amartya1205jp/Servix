# Servix: key decisions

**Architecture.** A modular FastAPI service (`agent/servix`): preprocessing, identity, understanding, policy, booking, LLM routing, tool client, runtime admission and a separate cockpit layer (`demo/`). `POST /process` returns exactly the official ticket schema; the cockpit's `/api/*` reuses the same pipeline and adds only cockpit metadata.

**LLM interprets, Python decides.** The model returns facts and exact quotes in a fixed JSON shape. Deterministic code resolves the customer and vehicle from dealership records, dates against the thread's `now`, urgency, escalation precedence (legal over safety over anger), availability and booking. Quotes are verified against the thread; a lead, escalation or slot without a verifiable customer source is not acted on. Servix books only the slot the customer chose, and only if the tool says it is free.

**Providers.** Gemini free-tier models first, Groq (gpt-oss) as fallback, all free. A model's own quota moves to the same provider's next model; a provider-wide quota, timeout or repeated 5xx moves to the other provider; bad credentials are logged as a configuration problem. At most 3 AI calls per thread, each model at most once, inside one shared deadline that reserves time for ticket creation. Usage is reported exactly, failed calls included.

**Degraded operation.** If no model is available, rules still create the ticket: legal, safety and anger cues are still flagged, uncertain appointments are never booked, and the ticket is marked for a person.

**Tools: retries and idempotency.** Every tool call has a timeout and bounded full-jitter exponential backoff for 5xx, 429, timeouts and transport errors. `create_ticket` always carries one idempotency key per thread (`servix:<thread_id>`), so retries after a saved-but-failed response replay the same ticket; a per-thread lock prevents concurrent duplicates. A slot lost between the check and booking falls back to an unbooked ticket.

**Concurrency and backpressure.** Admission control caps concurrent threads and queue depth; when full, Servix answers 503 with `Retry-After` instead of degrading every request. Per-provider concurrency and cooldowns protect free quotas.

**Prompt injection.** Message text is untrusted data. Instructions aimed at the AI (including inside forwarded messages) are flagged with the exact quote and ignored; the model has no tools and cannot change records. Only checked Python rules call the dealership tools.

**Deliberately excluded.** No authentication: Trackaroo confirmed it is not needed, so each browser gets an isolated, anonymous workspace instead. No live WhatsApp/SMS: the assignment supplies 100 sample conversations, and pretending to be connected would be misleading. Servix never sends messages to customers.

**Cockpit state.** Workspaces, service-manager marks and sales follow-up statuses live in a bounded in-memory store (200 workspaces, 100 conversations each). They are lost on restart, are not shared across replicas, and notify nobody. A database was not justified for a preview.

**Evaluation limits.** The final official dev run (`results.json`): intent F1 0.951, field accuracy 0.955, escalation recall 1.000, 1.47 AI calls, 2685 tokens per thread, with the mock tools failing 15% of calls. Measured on 60 labelled development conversations. Not production or hidden-test accuracy. The prompt was refined on this same set, so expect lower scores on the hidden set. Free models vary between runs: an earlier run of the same prompt scored 0.975 intent F1, while in the final run Gemini was unstable and 24 of 60 threads were read by Groq fallbacks. Real traffic, other dealerships and other languages would need fresh evaluation.
