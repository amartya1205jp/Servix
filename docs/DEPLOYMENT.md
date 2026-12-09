# Servix deployment: Vercel (web) + Railway (API and mock tools)

Local grading is unchanged: `docker compose up` starts the agent and mock-tools exactly as the brief
requires. This document covers the hosted demo only.

```
Browser ──► Vercel (web/, static SPA)
              ├─ /api/*, /process, /health ──rewrite──► Railway servix-api (public domain)
              └─ everything else ──► /index.html                       │
                                                                       ▼ private network
                                                    mock-tools.railway.internal:8081 (no public domain)
```

## Railway

Both services deploy from the secondary GitHub mirror, in the same project and environment
(private networking does not cross environments, and is available only at runtime, not at build).

### Service 1: `servix-api`

| Setting | Value | Why |
|---|---|---|
| Root Directory | `/` (repository root) | `agent/Dockerfile` copies from `agent/`, `schema/` and `dev/` |
| Dockerfile path | `RAILWAY_DOCKERFILE_PATH=agent/Dockerfile` (service variable) | non-default location |
| Start command | leave empty (uses the Dockerfile `CMD`) | `CMD` already listens on `${PORT:-8000}` |
| Healthcheck path | `/health` | returns 200 when the app is up; Railway probes it on `PORT` |
| Public networking | generate a domain; target port = the `PORT` Railway injects (or set `PORT=8000`) | |
| Replicas | 1 | cockpit workspaces, per-thread locks and router cooldowns are in-process |

Variables (set in Railway, never in Git):

```
MOCK_TOOLS_URL=http://mock-tools.railway.internal:8081
GEMINI_API_KEY=...            GROQ_API_KEY=...
GEMINI_MODEL_PRIORITY=...     GROQ_MODEL_PRIORITY=...      (optional; defaults are built in)
RAILWAY_DOCKERFILE_PATH=agent/Dockerfile
```

Build-context check (done): with the repository root as context, every `COPY` in
`agent/Dockerfile` resolves (`agent/requirements.txt`, `schema/ticket.schema.json`,
`schema/thread.schema.json`, `dev/labelled/threads`, `dev/unlabelled/threads`, `agent/servix`).
The root `.dockerignore` is an allowlist of exactly those paths, so `.env`, `dev/labelled/labels`
(ground truth), `web/`, `reports/` and `ai-logs/` are not sent to the builder at all.

### Service 2: `mock-tools`

| Setting | Value | Why |
|---|---|---|
| Root Directory | `/mock-tools` | its Dockerfile copies `requirements.txt`, `app.py`, `data/` from there |
| Dockerfile path | default (`Dockerfile` in the root directory) | |
| Variables | `PORT=8081`, `FAILURE_RATE=0.15`, `MIN_DELAY_MS=1000`, `MAX_DELAY_MS=3000` | the app listens on `PORT`; pinning it keeps the private URL at `:8081` even if Railway would inject another value |
| Start command | `/bin/sh -c 'exec uvicorn app:app --host "" --port 8081'` | see below |
| Public networking | **none** (do not generate a domain) | reachable only from `servix-api` |
| Replicas | 1 | its state is in memory |

Why the start command: the unmodified `app.py` binds `0.0.0.0` (IPv4 only). Railway environments
created after 16 Oct 2025 resolve `*.railway.internal` to IPv4 and IPv6, so IPv4 works there; older
(legacy) environments are IPv6-only. An empty host makes uvicorn (installed by the mock's own
requirements) open one listener per address family, so the same setting works in either kind of
environment without editing the protected `mock-tools/` files. Verified in the built mock-tools
image: `--host ""` answers on 127.0.0.1 and ::1; `--host ::` answers only on ::1 (Python's asyncio
sets IPV6_V6ONLY), and `0.0.0.0` only on 127.0.0.1. The `sh -c` wrapper keeps the empty argument.

Verification after deploy (cannot be done before the services exist):

1. `servix-api` logs show `startup` and `GET /health` 200.
2. From the cockpit, read one sample: the ticket shows dealership tool calls (proves
   `servix-api` reached `mock-tools.railway.internal:8081`). Or with Railway's shell on servix-api:
   `python -c "import urllib.request;print(urllib.request.urlopen('http://mock-tools.railway.internal:8081/health').read())"`.
3. `https://<mock-tools>` has no public domain; `https://<servix-api>/admin/tickets` returns 404
   (the agent has no /admin routes and never proxies them).

## Vercel

| Setting | Value |
|---|---|
| Repository | `Amartya989870xxxx/Servix` (main submission) |
| Root Directory | `web` |
| Framework preset | Vite (also pinned in `web/vercel.json`) |
| Install / build | `npm ci` / `npm run build` (runs `tsc --noEmit` then `vite build`) |
| Output directory | `dist` |
| Environment variables | none needed |

`web/vercel.json` holds the rewrites. They point at the deployed `servix-api` domain,
`servix-production-07dea6c1.up.railway.app` (if the Railway domain ever changes, update these three entries):

- `/api/:path*`, `/process`, `/health` → `https://servix-production-07dea6c1.up.railway.app/...` (listed first: first match wins)
- `/(.*)` → `/index.html` (SPA fallback for `/app/...`, `/help`, etc.; static files such as
  `/assets/*` and `/screens/*` are served from the build output before rewrites apply)

The frontend calls only relative paths (`/api/...`), so the Railway hostname lives only in
`vercel.json`, not in the JavaScript bundle. Proxied requests time out at 120 s on Vercel; the agent's
own request deadline is 90 s.

## Checklist

- [ ] Railway: create `mock-tools` (root `/mock-tools`, start command, `PORT=8081`, no domain).
- [ ] Railway: create `servix-api` (root `/`, `RAILWAY_DOCKERFILE_PATH=agent/Dockerfile`, variables, healthcheck `/health`, 1 replica, generate domain).
- [ ] `curl https://<servix-api-domain>/health` → 200.
- [ ] `curl -X POST https://<servix-api-domain>/process --data @dev/labelled/threads/D010.json -H 'Content-Type: application/json'` → schema-valid ticket.
- [ ] Put the domain into `web/vercel.json`, commit, and import the repo in Vercel with Root Directory `web`.
- [ ] Open `https://<vercel-domain>/app`, browse samples, read one, check dealership tool calls appear.
- [ ] `https://<vercel-domain>/app/samples` reloads correctly (SPA fallback).
- [ ] `curl -sI https://<vercel-domain>/assets/<built-file>.js` returns `content-type: application/javascript`, not HTML
      (Vercel serves build files before rewrites; confirm once, since the catch-all would otherwise return index.html).
- [ ] No keys in Vercel; keys only in Railway `servix-api` variables.
