"""Run every thread through your agent and save the raw results.

Usage (from the kit root):
  python eval/run_dev.py --agent http://localhost:8000/process --tools http://localhost:8081 \
      --threads dev/labelled/threads --out eval/outputs
"""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

TIMEOUT_S = 120


def run_threads(agent, tools, threads_dir, out_dir, reset=True, verbose=True):
    threads_dir, out_dir = Path(threads_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if reset and tools:
        try:
            requests.post(tools.rstrip("/") + "/admin/reset", timeout=15).raise_for_status()
        except Exception as e:  # keep going, but warn loudly
            print(f"WARNING: /admin/reset failed: {e}", file=sys.stderr)
    files = sorted(threads_dir.glob("*.json"))
    results = {}
    for i, f in enumerate(files, 1):
        thread = json.loads(f.read_text(encoding="utf-8"))
        tid = thread.get("thread_id", f.stem)
        rec = {"output": None, "http_status": None, "latency_ms": None, "error": None}
        t0 = time.perf_counter()
        try:
            r = requests.post(agent, json=thread, timeout=TIMEOUT_S)
            rec["http_status"] = r.status_code
            try:
                rec["output"] = r.json()
            except ValueError:
                rec["error"] = "response is not JSON: " + r.text[:200]
            if r.status_code != 200 and rec["error"] is None:
                rec["error"] = f"HTTP {r.status_code}"
        except requests.Timeout:
            rec["error"] = f"timeout after {TIMEOUT_S}s"
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
        rec["latency_ms"] = round((time.perf_counter() - t0) * 1000)
        (out_dir / f"{tid}.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        results[tid] = rec
        if verbose:
            print(f"[{i}/{len(files)}] {tid}: status={rec['http_status']} {rec['latency_ms']}ms"
                  + (f" ERROR {rec['error']}" if rec["error"] else ""))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="http://localhost:8000/process")
    ap.add_argument("--tools", default="http://localhost:8081")
    ap.add_argument("--threads", default="dev/labelled/threads")
    ap.add_argument("--out", default="eval/outputs")
    a = ap.parse_args()
    res = run_threads(a.agent, a.tools, a.threads, a.out)
    print(f"Done: {len(res)} threads -> {a.out}")


if __name__ == "__main__":
    main()
