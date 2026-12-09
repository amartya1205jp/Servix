# Servix agent (backend)

FastAPI service exposing `POST /process` (one thread in, one ticket out, exactly
`schema/ticket.schema.json`), `GET /health` and `GET /metrics`. See `docs/PLAN.md` for the architecture.

```
servix/
  main.py              app factory, /health, /process, error handling (422 / 413 / 500)
  config.py            env settings; all timing budgets; start-up consistency checks
  deadline.py          shared absolute request deadline (+ reserve for create_ticket)
  normalize.py         phone / registration normalisation, log masking
  schema_check.py      runtime validation against the official ticket schema
  logging_utils.py     JSON logs without message text or identifiers
  asgi.py              request-body limit on bytes actually received (chunked uploads included)
  runtime.py           admission control (bounded queue), per-thread locks, metrics (process-local)
  llm/                 adapters (Gemini, Groq), quota-aware router, extraction schema, prompt
  models/              thread (input), ticket (output), tool responses, internal trace
  tools/client.py      MockToolsClient: 3 allowlisted operations, validation, retries, idempotency
  pipeline/
    preprocess.py      ordering, customer phones, plates mentioned, booking calendar
    calendar.py        calendar from `now` through 2027-02-06 + margin; time -> window
    identity.py        concurrent de-duplicated phone lookups, reg fallback, vehicle choice
    rules.py           safeguards (legal / safety / anger / injection) + rules-only classifier
    understanding.py   extraction -> policy-checked decision; selective needs_human; degraded mode
    policy.py          schema rules: escalation precedence, urgency bands, issue constraints
    booking.py         booking decision table + exactly one create_ticket per thread
    orchestrator.py    end-to-end flow, per-thread lock, degraded-mode handling
tests/                 unit + integration tests (real mock server loaded in-process)
```

## Run and test

```bash
# from the repository root
docker compose up --build                     # agent :8000 + mock-tools :8081

# local tests (Python 3.12)
cd agent
uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/pytest

# official evaluation against the running containers (from the repository root)
scripts/run_eval.sh                           # run_dev.py + score.py + raw field report
```

Environment (see `.env.example`): `MOCK_TOOLS_URL`; `GEMINI_API_KEY`, `GROQ_API_KEY`,
`GEMINI_MODEL_PRIORITY`, `GROQ_MODEL_PRIORITY`, `LLM_PROVIDER_ORDER`; the assignment contract
`LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` (that provider/model goes first and the key is used
for it when the provider-specific key is empty); tuning: `LLM_MAX_ATTEMPTS_PER_THREAD` (3),
`MAX_CONCURRENT_THREADS` (8), `MAX_QUEUED_THREADS` (32), `GEMINI_CONCURRENCY` / `GROQ_CONCURRENCY` (2),
`REQUEST_DEADLINE_S` (90), `TICKET_RESERVE_S` (30), `LOG_LEVEL`. With no keys the service runs the
deterministic engine only.

Benchmark one model through the real pipeline (in-process mock, no tool failures):
`agent/.venv/bin/python scripts/benchmark_models.py --provider gemini --model gemini-3.5-flash-lite`
