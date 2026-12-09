#!/usr/bin/env python3
"""Deterministic browser-test stack: runs scripts/ui_smoke.mjs N times against a throwaway Servix.

Per run it starts, on private ports:
  * the unmodified mock-tools server, FRESH (so its tickets and slot bookings start empty; no
    /admin/* call is ever made), with injected failures off and short delays;
  * the real Servix app with a scripted AI provider (agent/tests/ui_app.py; test-only, never in
    the Docker image), so results do not depend on Gemini/Groq availability;
and serves the built frontend once with `vite preview`, proxied to that agent.

Live-provider behaviour is covered separately by `make test-ui-live` (Docker stack, real AI).

Usage: python3 scripts/ui_test_stack.py [--runs 10]   (needs web/dist: `npm --prefix web run build`)
"""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "agent" / ".venv" / "bin" / "python"
MOCK_PORT, AGENT_PORT, WEB_PORT = 18081, 18000, 14173
# A clean environment: no provider keys reach the test agent.
BASE_ENV = {k: v for k, v in os.environ.items() if not any(s in k for s in ("API_KEY", "GEMINI", "GROQ", "LLM_"))}


def wait_http(url: str, timeout: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 500:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"not ready: {url}")


def start(cmd: list[str], cwd: Path, env: dict, log: Path) -> subprocess.Popen:
    return subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT, start_new_session=True)


def stop(p: subprocess.Popen | None) -> None:
    if p and p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    args = ap.parse_args()
    if not PY.exists():
        sys.exit("agent/.venv is missing. Create it first (see docs/LOCAL_DEVELOPMENT.md).")
    if not (ROOT / "web" / "dist" / "index.html").exists():
        sys.exit("web/dist is missing. Run: npm --prefix web run build")
    logs = ROOT / "reports" / "local" / "ui-stack"
    logs.mkdir(parents=True, exist_ok=True)

    web = start(["npx", "vite", "preview", "--host", "127.0.0.1", "--port", str(WEB_PORT), "--strictPort"], ROOT / "web",
                {**BASE_ENV, "SERVIX_API_URL": f"http://127.0.0.1:{AGENT_PORT}"}, logs / "web.log")
    passed = 0
    try:
        wait_http(f"http://127.0.0.1:{WEB_PORT}/")
        for i in range(1, args.runs + 1):
            mock = agent = None
            try:
                mock = start([str(PY), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(MOCK_PORT)],
                             ROOT / "mock-tools", {**BASE_ENV, "FAILURE_RATE": "0", "MIN_DELAY_MS": "20", "MAX_DELAY_MS": "80"},
                             logs / f"mock-{i}.log")
                wait_http(f"http://127.0.0.1:{MOCK_PORT}/health")
                agent = start([str(PY), "-m", "uvicorn", "tests.ui_app:app", "--host", "127.0.0.1", "--port", str(AGENT_PORT)],
                              ROOT / "agent", {**BASE_ENV, "MOCK_TOOLS_URL": f"http://127.0.0.1:{MOCK_PORT}"},
                              logs / f"agent-{i}.log")
                wait_http(f"http://127.0.0.1:{AGENT_PORT}/health")
                r = subprocess.run(["node", "scripts/ui_smoke.mjs", f"http://127.0.0.1:{WEB_PORT}", f"--label=mock-{i}"],
                                   cwd=ROOT, capture_output=True, text=True)
                lines = [ln for ln in r.stdout.splitlines() if ln.startswith(("FAIL", "PASS")) or "passed" in ln]
                summary = next((ln for ln in lines if "passed" in ln), "no summary")
                print(f"run {i}: {summary}")
                for ln in lines:
                    if ln.startswith("FAIL"):
                        print("   ", ln)
                passed += r.returncode == 0
            finally:
                stop(agent)
                stop(mock)
    finally:
        stop(web)
    print(f"\n{passed}/{args.runs} runs fully passed")
    return 0 if passed == args.runs else 1


if __name__ == "__main__":
    sys.exit(main())
