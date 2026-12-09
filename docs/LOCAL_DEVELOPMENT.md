# Servix local development

Everything runs from the repository root (`Trackaroo_Starter_Kit/`). `make help` lists every command.

## Prerequisites

- Docker Desktop, running (it provides `docker compose`).
- For `make test` and the browser suites: Python 3.12 with the agent's virtual environment, and Node.js 20+.

  ```bash
  python3.12 -m venv agent/.venv && agent/.venv/bin/pip install -r agent/requirements-dev.txt
  npm --prefix web ci
  ```
- Optional: a `.env` file at the root with the AI provider keys (copy `.env.example`). Without it Servix
  runs in basic mode: the deterministic rules still produce a valid ticket for every conversation.
  `make` never prints `.env` or any key.
- Google Chrome, for the browser test suites.

## Start everything (simplest)

```bash
make docker      # foreground, logs in this terminal; Ctrl+C stops everything
make start       # same, in the background
```

## Start backend and frontend separately

Terminal 1:

```bash
make backend     # mock-tools + agent, foreground
```

Terminal 2 (needs the backend already running; it checks and tells you if not):

```bash
make frontend    # web app, foreground
```

## Local URLs

| What | URL |
|---|---|
| Landing page | http://localhost:3080/ |
| Service advisor cockpit | http://localhost:3080/app |
| Agent, official contract | `POST http://localhost:8000/process` |
| Agent health | http://localhost:8000/health |
| Mock tools health | http://localhost:8081/health |

The web port is `WEB_PORT` (default 3080, from `docker-compose.yml`). `make urls` prints the list.
Interactive API docs (`/docs`) are switched off in the agent; `make open-api` prints the endpoints instead.

## Logs and status

```bash
make status          # container state + whether each URL answers
make logs            # all services
make logs-backend    # agent
make logs-frontend   # web
make logs-tools      # mock-tools
```

## Stop

```bash
make stop            # stops the containers; keeps containers, images and volumes
make restart         # rebuild and start again in the background
```

Nothing in the Makefile runs `docker compose down -v` or deletes data.

## Tests

```bash
make test            # backend tests + TypeScript check + production build
make test-ui         # deterministic browser suite; RUNS=10 make test-ui repeats it
make test-ui-live    # browser suite against the running Docker stack with the real AI providers
make eval            # official dev-set evaluation (needs make backend or make start)
```

`make test-ui` starts its own throwaway stack on ports 18081/18000/14173: a fresh, unmodified
mock-tools server for every run (so its bookings and tickets start empty, without calling any
`/admin/*` endpoint), the real Servix app with a scripted AI provider (`agent/tests/ui_app.py`,
test-only), and `vite preview`. Failures write the assertion, browser console, failed requests and a
screenshot to `reports/local/ui-runs/`.

`make test-ui-live` uses whatever the Docker stack is configured with, so its results depend on
Gemini/Groq availability. Repeated runs read the same samples; the long-running mock-tools keeps
their tickets (replayed, never duplicated) until it restarts.

## All make targets

| Target | What it does |
|---|---|
| `help` | List all commands |
| `backend` | Build and start agent + mock-tools (foreground) |
| `frontend` | Build and start the web app (foreground; backend must be running) |
| `docker` | Build and start mock-tools, agent and web (foreground) |
| `start` | Same as `docker`, in the background |
| `stop` | Stop all Servix containers (no data deleted) |
| `restart` | Rebuild and restart everything in the background |
| `status` | Container state and URL reachability |
| `logs`, `logs-backend`, `logs-frontend`, `logs-tools` | Follow logs |
| `open`, `open-landing` | Open the landing page (macOS `open`) |
| `open-app` | Open the cockpit |
| `open-api` | Explain that `/docs` is off and print the endpoints |
| `open-health` | Open the agent health endpoint |
| `urls` | Print the local URLs |
| `test` | Backend tests, TypeScript check, production build |
| `test-ui` | Deterministic browser suite (`RUNS=n` to repeat) |
| `test-ui-live` | Browser suite against the live Docker stack |
| `eval` | Official evaluation: `eval/run_dev.py` then `eval/score.py` |
