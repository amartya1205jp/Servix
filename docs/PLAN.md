# Servix — engineering plan (living document)

Product: **Servix** — Intelligent Service Operations for Dealerships.
Deadline: 2026-12-10, 11:59 IST (conservative).

## Status

| Step | Scope | State |
|---|---|---|
| 1 | Reliability skeleton: models, tool client, retries, idempotency, rules-only fallback, Compose, tests | approved |
| 2 | Multi-provider router, extraction, selective abstention, concurrency/backpressure, benchmark | approved |
| 3 | Intelligence refinement: workflow (pickup) semantics, slot-list extraction, prompt v3.1, regressions | approved |
| 4 | Cockpit (`/app`), landing page (`/`), cockpit APIs (`/api/*`) | implemented, awaiting review |
| 5 | Deployment (Vercel + Railway), final `results.json`, DECISIONS.md, ai-logs | not started |

## Request pipeline

```
POST /process (thread) ─▶ validate (Pydantic, extra=forbid, size caps)   ── invalid ─▶ 422, no ticket
        │
        ▼  shared absolute deadline (REQUEST_DEADLINE_S, default 90 s)
   preprocess (rules): sort by ts, customer-only phones, reg regex, booking calendar
        │
   identity (tools): dedup phones → concurrent phone lookups → reg lookup only if needed
        │
   understanding: Step 1 = deterministic rules; Step 2 = one LLM call + rules as safeguards
        │
   policy (rules): escalation precedence, urgency, issue_category, needs_human
        │
   booking (tools): availability check only for an explicit, confirmed slot
        │
   create_ticket exactly once (Idempotency-Key = servix:{thread_id}), inside a reserved budget
        │
        ▼
   ticket (validated against the official schema/ticket.schema.json) ; trace kept internally
```

The LLM never calls tools. The backend decides every action from validated, enumerated fields.

## Step 2: LLM routing, extraction and concurrency

**Router** (`servix/llm/router.py`): ordered candidates, Gemini models then Groq models, then the
deterministic engine. At most `LLM_MAX_ATTEMPTS_PER_THREAD` (default 2) real provider calls per
thread, each under a hard `asyncio.timeout`, all inside the request deadline. Per-model state:
permanent disable (bad parameters, unknown model, no free-tier quota), cooldown (RPM/TPM via
Retry-After / RetryInfo / reset headers; daily quota via RetryInfo, else midnight Pacific), circuit
breaker with exponential backoff and a single half-open probe. Per-provider state: disabled on bad
credentials or permission errors (the other provider keeps working), cooldown on provider-wide
limits. Groq's remaining-token/request headers trigger a proactive cooldown before a 429.

**Adapters** (`servix/llm/adapters.py`): Gemini `generateContent` (documented as legacy but
"fully supported"; `responseJsonSchema`, `thinkingLevel`), Groq OpenAI-compatible chat completions
(strict `json_schema`, `reasoning_effort`). Keys only in headers. Both error formats of Gemini are
classified (google.rpc QuotaFailure/RetryInfo — verified live — and the newer snake_case codes).

**Extraction → policy** (`servix/llm/extraction.py`, `servix/pipeline/understanding.py`): the LLM
returns a normalised extraction (never a ticket, never an action). The policy layer verifies message
ids and quotes against the thread, keeps vehicles inside the customer's registry, re-applies schema
rules, ORs the deterministic safeguards, and sets `needs_human` only for genuine ambiguity
(`slot_unclear`, `vehicle_ambiguous`, identity conflict/unverified, slot source unverified) or
degraded processing that affects the ticket. Escalation never sets `needs_human`.

**Concurrency** (`servix/runtime.py`): `MAX_CONCURRENT_THREADS` (8) processing slots, a bounded
queue of `MAX_QUEUED_THREADS` (32) with `queue_wait_s` (20 s) bounded also by the deadline (which
starts at arrival), 503 + Retry-After beyond that (no ticket claimed). Separate Gemini/Groq
semaphores (2 each) with a bounded wait (`provider_wait_s`) after which the next provider is tried.
Per-thread lock with bounded wait → 409. Connection pools: tools 32, providers 16. `/metrics`
exposes active requests, queue depth, peaks, per-provider saturation, fallback counts and router
state. **All of this is process-local**: correct for the single Railway replica; it is not a
distributed coordination mechanism (with several replicas, capacity limits would multiply and only
the tool server's idempotency key would still prevent duplicates).

## Corrections incorporated after the audit review

1. **Date horizon.** The booking calendar covers every day from the thread's `now` through
   `SLOT_RANGE_END` (2027-02-06) plus `CALENDAR_MARGIN_DAYS` (14), not a fixed 21-day window.
2. **Operations vs HTTP requests.** Three permitted operations (`customer_lookup`,
   `slot_availability`, `create_ticket`) are distinct from the HTTP requests they cost. Phones are
   normalised and de-duplicated before lookup; independent phone lookups run concurrently; reg
   lookups run only when no phone resolves; availability is checked only for a confirmed slot.
   The trace records every HTTP attempt.
3. **One absolute deadline.** Every retry loop takes the shared deadline; per-attempt timeouts are
   clipped to the remaining budget. Pre-ticket work runs against `deadline − TICKET_RESERVE_S`, so it
   can never consume the create-ticket reserve. Settings validation fails at start-up if the reserve
   cannot hold the guaranteed number of worst-case create-ticket attempts plus their backoff.
4. **Conservative fallback.** The rules-only path detects obvious legal threats, safety risks and
   anger (English, Hinglish, Devanagari) and escalates; it never books; it sets `needs_human=true`.
5. **Rate limits.** Public cockpit endpoints (`/api/*`, Step 4) get their own per-IP and global
   limits; the grading endpoint `POST /process` is not throttled by the demo limiter.
6. **Error classes.** Invalid input → HTTP 422 with a sanitised error and no ticket. Recoverable
   LLM/tool failures → HTTP 200 with a schema-valid ticket, `needs_human=true`. Unexpected internal
   errors → generic 500 with no internals.

## Deployment decision (final): Vercel + Railway — implement in Step 5

- **Vercel (frontend).** React + TypeScript + Vite build. Routes `/` (landing) and `/app`,
  `/app/:path*` (cockpit SPA). External rewrites keep one public origin:
  - `/api/:path*` → `https://<railway-api-domain>/api/:path*`
  - `/process` → `https://<railway-api-domain>/process` (only if public access is needed)
  The frontend uses relative paths only; the Railway domain lives in Vercel config, not in the bundle.
- **Railway (backend), one project/environment, two services from this repo:**
  - `servix-api` — `agent/Dockerfile` (build context = repo root), Python 3.12 FastAPI, public
    domain, exposes `/process`, `/api/*`, `/health`. LLM secrets as Railway variables.
    `MOCK_TOOLS_URL=http://mock-tools.railway.internal:8081`. Single replica (in-memory state).
  - `mock-tools` — original `mock-tools/Dockerfile`, unmodified, **no public domain**, private
    networking only. Must listen on an address reachable over Railway's private network
    (verify IPv4/IPv6 binding when deploying; the mock binds `0.0.0.0`).
- **Order:** deploy Railway, verify `servix-api` → `mock-tools` private connectivity, then Vercel.
- **Timeouts:** keep `REQUEST_DEADLINE_S` comfortably below the Vercel external-rewrite proxy
  timeout (verify the current limit when deploying).
- **No** Vercel serverless functions for agent processing; **no** multiple backend replicas.
- **Local Docker Compose remains the grading path:** `docker compose up --build` starts `agent` and
  `mock-tools`, with `MOCK_TOOLS_URL=http://mock-tools:8081`. Same code in both environments; only
  environment variables differ.

## Git remotes and repositories (configure in Step 5 only)

One local codebase, branch `servix-build`, built on the original Trackaroo starter history.
The same tested commit will be pushed to both repositories:

| Repository | Purpose |
|---|---|
| `https://github.com/Amartya989870xxxx/Servix` | **Main public submission repo** (the only URL submitted to Trackaroo); connected to Vercel |
| `https://github.com/amartya1205jp/Servix` | Secondary public repo; connected to the Railway account |

Rules until Step 5 is authorised: do not modify Git remotes, do not push anywhere (never to the
starter repo's `origin`), do not delete or alter any existing Railway project.

## Technologies deliberately not used

LangChain/LangGraph, agent loops / LLM tool-calling, vector DB / RAG, Redis, Celery, databases,
microservices, Kubernetes, Next.js, translation pre-pass, self-consistency/LLM-judge, paid APIs.

## Known evaluation discrepancies (documented, not "fixed")

- **D055 vs D052 share the last place in slot S0118E** (Mon 18 Jan evening; capacity 3, 2 pre-booked
  in `mock-tools/data/slots.json`). Both labels expect `booked S0118E`. The official runner processes
  threads in order, D052 books the last place first (verified on the tool server: ticket for D052 holds
  S0118E; D055's ticket has no slot), so the correct real-time answer for D055 is
  `awaiting_customer`. Servix reports what the dealership's availability tool says; it will not book
  an unavailable slot to match a static label. This costs one booking point on the dev set.
- **D002 / D060** label `vehicle: null` although each customer owns a single car; both are
  `acceptable_abstain` and Servix abstains on them (unclear slot), so they score as accepted.

## Step 4b: product polish, real workspace, onboarding

- **No seeded activity.** The cockpit opens on an empty per-browser workspace ("Your inbox is ready").
  Conversations come only from manual intake (`POST /api/intake`), file import
  (`POST /api/intake/import`, validated against the official thread schema), or an example the user
  explicitly adds (`POST /api/examples/{id}`, labelled "Example (synthetic)"). The recorded demo
  seed was deleted. `POST /process` is unchanged.
- **Workspace isolation.** `X-Servix-Workspace` (browser-generated id) partitions an in-memory store
  (max 500 workspaces, 50 conversations each, lost on restart). Designed to be replaced by the
  authenticated user/dealership id once sign-in exists.
- **Intake channel mapping.** The official schema only allows `whatsapp`/`sms`; phone transcripts
  become `voice_note_transcript` messages on `sms`, "other" stays plain text on `sms`. The advisor's
  real choice is stored as `channel_label` and is what the cockpit shows. Manual entries are always
  labelled as entered by hand. No phone number is invented.
- **Channels** are reported honestly: manual entry and import are available; WhatsApp and SMS are
  "Not connected" (no webhook or provider accounts exist).
- **Tour** state and other UI preferences live behind `lib/prefs.ts` (localStorage today).
- **Legal pages** are marked as product-preview drafts; no company identity, address or email is
  invented. No cookies, analytics or tracking are used, so no consent banner is shown.

## Step 4c: scope clarification from Trackaroo (confirmed requirements)

Source: explicit answer from Trackaroo (Pratyush Mishra). Supersedes earlier assumptions.

- Users: dealership service advisors and service managers only. No Trackaroo staff console, no customer portal.
- No authentication: no sign-in, sign-up, profiles, password reset or roles. The cockpit opens directly; each browser gets an anonymous private workspace.
- No WhatsApp/SMS integration, webhooks, provider credentials or pretend connectors. The Channels page and `/api/channels` are removed.
- Manual entry (`/api/intake`), file import (`/api/intake/import`) and the curated examples (`/api/examples`) are removed; `agent/servix/demo/intake.py` deleted.
- New: a browser over the 100 supplied threads (`GET /api/samples`, `GET /api/samples/{id}`, `POST /api/samples/{id}`), cockpit route `/app/samples`. Only `threads/` directories are read; `labels/` is never opened, and a test asserts no label fields reach any cockpit response. Every sample is labelled "Assignment sample conversation", never as live traffic.
- Samples keep their original ids (D001...). Reading one in the cockpit uses the same idempotency key as POST /process (`servix:D001`), so repeated reads and multiple visitors replay the thread's one ticket instead of creating duplicates or draining slot capacity.
- Inbox shows the real run measurements under each brief (time, model, AI calls, tokens, dealership tool calls and retries) and the ticket JSON (masked) under Technical details.
- Workspace bounds: 200 workspaces x 100 conversations (all samples fit).
- Unchanged: POST /process, schemas, mock tools, eval scripts, dev/ datasets.

## Step 4d: pre-deployment hardening

- **Router failover policy** (`agent/servix/llm/router.py`): next model depends on why the last call failed.
  Model-specific RPM/TPM/daily limit -> same provider's next model first; provider-wide limit (Gemini
  quotaId without `PerModel`, Groq 498) -> provider cooled, other provider; outage (5xx, network,
  timeout) -> other provider next, failing provider last; two consecutive outages on a provider -> 20 s
  provider cooldown so the next requests start on the healthy one; auth/permission -> provider disabled
  and logged with `config_problem: true`; nothing eligible -> deterministic rules. Each model at most once
  per request. Cap raised from 2 to 3 calls per thread (`LLM_MAX_ATTEMPTS_PER_THREAD`, max 3); 3 x 15 s
  attempts fit the 50 s LLM window inside the 90 s request deadline. Ten new deterministic tests.
- **Browser flake, root cause**: the "read a sample" check asserted the conversation header right after the
  brief appeared; the header's own request was still in flight ("Loading"). Seen in 2 of 8 live runs with
  the diagnostics capture (no console errors, no failed requests). Fixed by waiting for the header and by
  replacing fixed sleeps with a "page settled" wait.
- **Test split**: `make test-ui` = deterministic suite (scripted AI via `agent/tests/ui_app.py`, fresh
  unmodified mock-tools per run, no `/admin/*` calls); `make test-ui-live` = live providers on the Docker
  stack. Failures write assertion, console, network and a screenshot to `reports/local/ui-runs/`.
- **Deployment**: see `docs/DEPLOYMENT.md`. Mock-tools on Railway needs the start command
  `/bin/sh -c 'exec uvicorn app:app --host "" --port 8081'` (verified dual-stack) and `PORT=8081`.
  `web/vercel.json` carries the rewrites with a `RAILWAY_API_DOMAIN` placeholder to fill in after Railway
  assigns the domain.
- **Developer commands**: root `Makefile`, documented in `docs/LOCAL_DEVELOPMENT.md`.

## Step 4e: Dark cockpit redesign (visual only)

- The cockpit is now the landing page's night-time counterpart: deep navy and graphite tokens, a static sky gradient (no blur), saffron editorial labels, emerald kept for success and primary actions.
- Typography: Instrument Serif for page titles, empty states and key figures; Manrope for section and card headings; Inter for body, tables, controls and data.
- Pages follow the landing rhythm: small labels above section headings, wider section spacing, consistent content width. Appointments gained jump tiles per group; Urgent and Sales cards gained accent rails; the empty inbox gained a drawn illustration and three numbered steps.
- Laptop fit: the sidebar collapses to icons below 1280 px; queue and evidence panels narrow below 1536 px.
- No backend, contract, routing, dataset or dependency changes. No em dashes in authored copy (customer messages untouched). Landing screenshots re-captured from the real pipeline.

## Step 4f: Midnight glass cockpit and branded loading (visual only)

- Palette: obsidian #08090D, surfaces #10131B / #171C27, white #F7F7FA type, Crescent blue #3659D9 for navigation and interaction, burnt orange #FF873E for main actions and a few highlights, crimson #E5484D only for urgent states. Emerald removed from the cockpit (the light landing logo keeps it). Success is blue with labels; waiting is a muted sand.
- Glass is limited to the rail, header, evidence panel, menus, dialogs, the tour and a few key cards, with small blur over static backgrounds. Timeline, tables and ticket facts stay solid.
- Branded loader (`components/CockpitLoader.tsx`): a skeleton of the real cockpit plus one of five SVG motifs (message, car scan, calendar check, gear, sparkle) that rotates per cockpit entry. Shown only while the cockpit bundle or the first workspace data is loading; the content fades in after ~220 ms so quick loads never show it; one session spans the bundle and data stages; static under reduced motion. Screen changes use an in-pane placeholder instead.
- Error states: a failed first workspace request shows "Can't load your workspace" with Try again; a failed bundle download shows Reload. Reads time out after 20 s. Writes keep the server deadline.
- Browser suite grew from 18 to 24 checks (loader on landing to app, direct open and motif rotation, no loader on in-app navigation, both error states, reduced motion).

## Step 4g: Operational intelligence and sales follow-up (cockpit only)

- Appointment advice (`agent/servix/demo/advice.py`): four states computed from the masked conversation, the booking outcome and the pipeline's own evidence (the customer's final slot message). `booked_confirmed` requires a dealership message after that final choice that names the booked day and time (or acknowledges it), is not a question/offer and names no other day or time; a bare "Booked" counts only right after the customer accepted a dealership offer of exactly that slot. Anything uncertain falls back to `booked_unconfirmed`. Waiting and intervention states carry the actual reason and a specific fix.
- Honest handover: "Mark for service manager" / "Marked for manager"; the server notice says nobody was notified and that the mark is kept until the server restarts.
- Sales opportunities (`agent/servix/demo/sales.py`): category, customer, masked contact, vehicle with its basis, preferences as exact customer phrases (message id and time), what is not stated yet, a category-specific next step that states no stock, prices, offers, exchange values or warranty terms, and a plain-text handover summary. Status (new, reviewed, follow-up requested, qualified, not qualified) is advisor-set via `POST /api/sales/{id}`, kept in the bounded in-memory workspace with a 10-entry history; message text cannot change it.
- Both are added to the cockpit record view only (`advice`, `sales`). POST /process and the ticket schema are unchanged (tested).
- Tests: 38 new backend tests (`tests/test_cockpit_actions.py`, scripted readings in `tests/scenarios.py`, fresh mock state per test so D052/D055 slot competition cannot leak); browser suite grew to 28 checks.
