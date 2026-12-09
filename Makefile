# Servix: developer commands. Run `make help` from the repository root.
#
# Services come from docker-compose.yml: mock-tools (:8081), agent (FastAPI, :8000) and the optional
# web app (profile "web", :${WEB_PORT:-3080}). Nothing here prints .env contents or API keys.

SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE      := docker compose
COMPOSE_WEB  := docker compose --profile web
WEB_PORT     ?= $(or $(shell grep -E '^WEB_PORT=[0-9]+$$' .env 2>/dev/null | tail -1 | cut -d= -f2),3080)
AGENT_URL    := http://localhost:8000
TOOLS_URL    := http://localhost:8081
WEB_URL      := http://localhost:$(WEB_PORT)
VENV_PY      := agent/.venv/bin/python
PY           := $(if $(wildcard $(VENV_PY)),$(VENV_PY),python3)

B := \033[1m
G := \033[32m
Y := \033[33m
R := \033[31m
D := \033[2m
N := \033[0m

.PHONY: help backend frontend docker start stop restart status logs logs-backend logs-frontend logs-tools \
        open open-landing open-app open-api open-health urls test test-ui test-ui-live eval \
        _docker _compose-file _env-note _backend-running _open-cmd

## ---------------------------------------------------------------- General
help: ## Show all commands
	@printf "\n$(B)Servix$(N): make <command>\n"
	@awk 'BEGIN {FS = ":.*## "} /^## -+ / {sub(/^## -+ /, ""); printf "\n$(B)%s$(N)\n", $$0} /^[a-z][a-z-]*:.*## / {printf "  $(G)%-15s$(N) %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@printf "\n$(D)make frontend needs the backend already running (make backend in another terminal).$(N)\n"
	@printf "$(D)Simplest way to start everything: make docker$(N)\n\n"

## ---------------------------------------------------------------- Run (foreground)
backend: _docker _compose-file _env-note ## Build and start agent + mock-tools in the foreground (logs in this terminal)
	@printf "$(B)Starting mock-tools and agent$(N)  agent $(AGENT_URL)  tools $(TOOLS_URL)  $(D)(Ctrl+C stops them)$(N)\n"
	$(COMPOSE) up --build mock-tools agent

frontend: _docker _compose-file _backend-running ## Build and start the web app in the foreground (needs: make backend in another terminal)
	@printf "$(B)Starting the web app$(N)  $(WEB_URL)  $(D)(Ctrl+C stops only the web app)$(N)\n"
	$(COMPOSE_WEB) up --build --no-deps web

docker: _docker _compose-file _env-note ## Build and start everything (mock-tools, agent, web) in the foreground
	@printf "$(B)Starting Servix$(N)  landing $(WEB_URL)  cockpit $(WEB_URL)/app  $(D)(Ctrl+C stops everything)$(N)\n"
	$(COMPOSE_WEB) up --build

## ---------------------------------------------------------------- Run (background)
start: _docker _compose-file _env-note ## Build and start everything in the background
	$(COMPOSE_WEB) up --build -d
	@$(MAKE) --no-print-directory urls

stop: _docker ## Stop all Servix containers (keeps containers, images and volumes)
	$(COMPOSE_WEB) stop

restart: _docker _compose-file _env-note ## Rebuild and restart everything in the background
	$(COMPOSE_WEB) up --build -d --force-recreate
	@$(MAKE) --no-print-directory urls

## ---------------------------------------------------------------- Monitoring
status: _docker ## Show the state of mock-tools, agent and web
	@$(COMPOSE_WEB) ps -a --format 'table {{.Service}}\t{{.State}}\t{{.Status}}\t{{.Ports}}'
	@printf "\n"
	@for s in "agent $(AGENT_URL)/health" "mock-tools $(TOOLS_URL)/health" "web $(WEB_URL)/"; do \
	  set -- $$s; \
	  if curl -fs -o /dev/null --max-time 3 "$$2"; then printf "  $(G)reachable$(N)    %-11s %s\n" "$$1" "$$2"; \
	  else printf "  $(Y)not reachable$(N) %-11s %s\n" "$$1" "$$2"; fi; \
	done

logs: _docker ## Follow logs from all services
	$(COMPOSE_WEB) logs -f --tail=100

logs-backend: _docker ## Follow agent logs
	$(COMPOSE) logs -f --tail=100 agent

logs-frontend: _docker ## Follow web app logs
	$(COMPOSE_WEB) logs -f --tail=100 web

logs-tools: _docker ## Follow mock-tools logs
	$(COMPOSE) logs -f --tail=100 mock-tools

## ---------------------------------------------------------------- Open in the browser (macOS)
open: open-landing ## Open the landing page

open-landing: _open-cmd ## Open the landing page
	@printf "Opening $(WEB_URL)/\n"; open "$(WEB_URL)/"

open-app: _open-cmd ## Open the service advisor cockpit
	@printf "Opening $(WEB_URL)/app\n"; open "$(WEB_URL)/app"

open-api: _open-cmd ## API docs: disabled in this build (prints the endpoints instead)
	@printf "$(Y)Interactive API docs (/docs) are switched off in the Servix agent to keep the public API small.$(N)\n"
	@printf "Endpoints: POST $(AGENT_URL)/process (official contract), GET $(AGENT_URL)/health, cockpit API under /api/*.\n"
	@printf "Contract: schema/thread.schema.json in, schema/ticket.schema.json out. Health: make open-health\n"

open-health: _open-cmd ## Open the backend health endpoint
	@printf "Opening $(AGENT_URL)/health\n"; open "$(AGENT_URL)/health"

urls: ## Print all local URLs
	@printf "\n$(B)Servix local URLs$(N)\n"
	@printf "  Landing page     $(WEB_URL)/\n"
	@printf "  Cockpit          $(WEB_URL)/app\n"
	@printf "  Agent /process   $(AGENT_URL)/process   $(D)(POST, official contract)$(N)\n"
	@printf "  Agent health     $(AGENT_URL)/health\n"
	@printf "  Mock tools       $(TOOLS_URL)/health\n\n"

## ---------------------------------------------------------------- Tests
test: ## Backend tests, TypeScript check and production build
	@test -x $(VENV_PY) || { printf "$(R)agent/.venv not found.$(N) Create it: see docs/LOCAL_DEVELOPMENT.md\n"; exit 1; }
	@test -d web/node_modules || { printf "$(R)web/node_modules not found.$(N) Run: npm --prefix web ci\n"; exit 1; }
	@printf "$(B)Backend tests$(N)\n"
	cd agent && .venv/bin/python -m pytest -p no:cacheprovider
	@printf "$(B)TypeScript check$(N)\n"
	npm --prefix web run -s typecheck
	@printf "$(B)Production build$(N)\n"
	npm --prefix web run -s build
	@printf "$(G)All checks passed.$(N)\n"

test-ui: ## Deterministic browser suite (scripted AI, fresh mock-tools); RUNS=10 to repeat
	@test -d web/dist || npm --prefix web run -s build
	$(PY) scripts/ui_test_stack.py --runs $(or $(RUNS),1)

test-ui-live: _docker ## Live browser suite against the running Docker stack (real AI providers)
	@curl -fs -o /dev/null --max-time 3 "$(WEB_URL)/" || { printf "$(R)The web app is not running.$(N) Start it: make start\n"; exit 1; }
	node scripts/ui_smoke.mjs "$(WEB_URL)" --label=live

eval: ## Run the official dev-set evaluation (needs agent + mock-tools running)
	@curl -fs -o /dev/null --max-time 3 "$(AGENT_URL)/health" || { printf "$(R)The agent is not reachable at $(AGENT_URL).$(N) Start it: make backend (or make start)\n"; exit 1; }
	@curl -fs -o /dev/null --max-time 3 "$(TOOLS_URL)/health" || { printf "$(R)mock-tools is not reachable at $(TOOLS_URL).$(N) Start it: make backend (or make start)\n"; exit 1; }
	$(PY) eval/run_dev.py --agent $(AGENT_URL)/process --tools $(TOOLS_URL) --threads dev/labelled/threads --out eval/outputs
	$(PY) eval/score.py --outputs eval/outputs --labels dev/labelled/labels --tools $(TOOLS_URL)

# ---------------------------------------------------------------- Internal helpers (not listed in help)
_docker:
	@command -v docker >/dev/null 2>&1 || { printf "$(R)Docker is not installed.$(N) Install Docker Desktop: https://www.docker.com/products/docker-desktop/\n"; exit 1; }
	@docker info >/dev/null 2>&1 || { printf "$(R)Docker Desktop is not running.$(N) Start Docker Desktop, wait for it to say it is running, then try again.\n"; exit 1; }

_compose-file:
	@test -f docker-compose.yml || { printf "$(R)docker-compose.yml not found.$(N) Run make from the repository root.\n"; exit 1; }

_env-note:
	@test -f .env || printf "$(Y)No .env file found.$(N) Servix will run in basic mode (rules only, no AI). See .env.example.\n"

_backend-running:
	@curl -fs -o /dev/null --max-time 3 "$(AGENT_URL)/health" || { printf "$(R)The backend is not running.$(N) Start it first in another terminal: make backend\n"; exit 1; }

_open-cmd:
	@command -v open >/dev/null 2>&1 || { printf "$(R)The 'open' command is not available (macOS only).$(N) Use: make urls\n"; exit 1; }
