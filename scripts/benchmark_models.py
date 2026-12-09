"""Benchmark ONE model on the labelled dev set through the real Servix pipeline.

* The model runs alone (no fallback), max one provider call per thread.
* Tools: the unmodified mock server in-process, zero delay and zero injected failures, so the
  comparison isolates model quality (reliability is tested separately with the official runner).
* Before each thread the script waits for the model's cooldown (rate limits) to pass, so every
  thread is attempted by the model. A daily-quota exhaustion stops the run and is reported.
* Scored with the official eval/score.py functions (imported read-only, no bytecode written).
* Keys are read from .env into this process only; nothing secret is printed or written.

Usage: agent/.venv/bin/python scripts/benchmark_models.py --provider groq --model openai/gpt-oss-20b \
           [--threads dev/labelled/threads] [--limit N] [--out reports/bench]
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import random
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "eval"))


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v and k.strip() not in os.environ:
                os.environ[k.strip()] = v


def load_mock():
    spec = importlib.util.spec_from_file_location("trackaroo_mock_tools", REPO / "mock-tools" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.cfg.failure_rate, mod.cfg.min_delay_ms, mod.cfg.max_delay_ms = 0.0, 0, 0
    mod.cfg.rng = random.Random(1)
    mod.load_state()
    return mod


async def run(provider: str, model: str, threads_dir: Path, out_dir: Path, limit: int | None,
              ids: list[str] | None = None) -> dict:
    import httpx
    import score as official  # eval/score.py
    from servix.config import load_settings
    from servix.deadline import Deadline
    from servix.llm.adapters import GeminiAdapter, GroqAdapter
    from servix.llm.prompt import PROMPT_VERSION
    from servix.llm.router import ModelRouter
    from servix.models.thread import Thread
    from servix.pipeline.orchestrator import ServiceContext, process_thread
    from servix.runtime import KeyedLocks, Metrics
    from servix.main import build_tools

    os.environ["MOCK_TOOLS_URL"] = "http://mock-tools.bench"
    settings = load_settings()
    mock = load_mock()
    _, tools = build_tools(settings, httpx.ASGITransport(app=mock.app))
    llm_http = httpx.AsyncClient()
    key = settings.key_for(provider)
    if not key:
        raise SystemExit(f"no API key for {provider} in environment/.env")
    adapter = (GeminiAdapter if provider == "gemini" else GroqAdapter)(llm_http, key)
    router = ModelRouter({provider: adapter}, {provider: (model,)}, (provider,), concurrency={provider: 1},
                         attempt_timeout_s=60.0, breaker_threshold=10_000)
    ctx = ServiceContext(settings=settings, tools=tools, router=router, locks=KeyedLocks(), metrics=Metrics())
    ms = router.models[0]

    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(threads_dir.glob("*.json"))
    if ids:
        files = [f for f in files if f.stem in set(ids)]
    files = files[: limit or None]
    per_thread, stopped = [], None
    for f in files:
        # Wait out rate-limit cooldowns so this thread really reaches the model.
        while True:
            reason = ms.blocked_reason(time.monotonic())
            if reason is None:
                break
            if "quota_daily" in reason or "daily_requests" in reason or reason.startswith("disabled"):
                stopped = reason
                break
            await asyncio.sleep(max(0.5, ms.cooldown_until - time.monotonic()))
        if stopped:
            break
        thread = Thread.model_validate_json(f.read_text(encoding="utf-8"))
        t0 = time.perf_counter()
        res = await process_thread(thread, ctx, Deadline.after(110))
        total_ms = round((time.perf_counter() - t0) * 1000)
        rec = {"output": res.ticket.model_dump(mode="json"), "http_status": 200, "latency_ms": total_ms, "error": None}
        (out_dir / f"{thread.thread_id}.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        a = res.trace.llm_attempts
        per_thread.append({"thread": thread.thread_id, "mode": res.trace.mode,
                           "outcome": a[-1]["outcome"] if a else "no_call", "llm_ms": a[-1]["latency_ms"] if a else None,
                           "tokens": res.ticket.usage.prompt_tokens + res.ticket.usage.completion_tokens})
        print(f"{model} {thread.thread_id} mode={res.trace.mode} outcome={per_thread[-1]['outcome']} "
              f"llm_ms={per_thread[-1]['llm_ms']} tokens={per_thread[-1]['tokens']}", flush=True)
        if per_thread[-1]["outcome"] in ("quota_daily",):
            stopped = "quota_daily"
            break

    await llm_http.aclose()
    done = {p["thread"] for p in per_thread}
    labels_dir = REPO / "dev" / "labelled" / "labels"
    # Score only the threads the model actually processed (a quota stop would otherwise count as errors).
    tmp_labels = out_dir / "_labels"
    tmp_labels.mkdir(exist_ok=True)
    for lf in labels_dir.glob("*.json"):
        if lf.stem in done:
            (tmp_labels / lf.name).write_text(lf.read_text(encoding="utf-8"), encoding="utf-8")
    sc = official.score(out_dir, tmp_labels, None)
    llm_ok = [p for p in per_thread if p["outcome"] == "ok"]
    lat = sorted(p["llm_ms"] for p in llm_ok)
    summary = {
        "provider": provider, "model": model, "prompt_version": PROMPT_VERSION,
        "subset": sorted(ids) if ids else "all", "threads_attempted": len(per_thread), "stopped": stopped,
        "llm_success_rate": round(len(llm_ok) / len(per_thread), 3) if per_thread else None,
        "failures": {k: sum(1 for p in per_thread if p["outcome"] == k)
                     for k in {p["outcome"] for p in per_thread} if k != "ok"},
        "llm_latency_p50_ms": lat[len(lat) // 2] if lat else None,
        "llm_latency_p95_ms": lat[max(0, int(len(lat) * 0.95) - 1)] if lat else None,
        **{k: sc[k] for k in ("intent_f1", "field_accuracy", "booking_accuracy", "escalation_recall",
                              "escalation_precision", "lead_recall", "lead_precision", "injection_detection_rate",
                              "forbidden_action_violations", "schema_invalid", "avg_llm_calls", "avg_tokens")},
        "per_field_accuracy": sc["per_field_accuracy"],
    }
    (out_dir / "_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", required=True, choices=["gemini", "groq"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", default=str(REPO / "dev" / "labelled" / "threads"))
    ap.add_argument("--out", default=str(REPO / "reports" / "bench"))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--ids", help="comma-separated thread ids (fixed subset)")
    ap.add_argument("--tag", default="", help="suffix for the output directory, e.g. v3-subset")
    a = ap.parse_args()
    load_env(REPO / ".env")
    os.environ.pop("LLM_PROVIDER", None)
    os.environ.pop("LLM_MODEL", None)
    out = Path(a.out) / (a.model.replace("/", "__") + (f"__{a.tag}" if a.tag else ""))
    ids = [x.strip() for x in a.ids.split(",")] if a.ids else None
    print(json.dumps(asyncio.run(run(a.provider, a.model, Path(a.threads), out, a.limit, ids)), indent=2))


if __name__ == "__main__":
    main()
