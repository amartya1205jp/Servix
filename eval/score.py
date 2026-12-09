"""Score saved outputs against labels.

Usage (from the kit root):
  python eval/score.py --outputs eval/outputs --labels dev/labelled/labels \
      --tools http://localhost:8081 [--json]
"""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import requests
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "ticket.schema.json"
FIELDS = ["customer_id", "vehicle.model", "vehicle.reg_number", "issue_category", "urgency", "mood",
          "requested_slot", "booking", "escalation", "sales_lead", "injection_detected"]


def norm_reg(s):
    return None if s is None else re.sub(r"[\s\-]", "", str(s)).upper()


def pct(vals, p):
    if not vals:
        return None
    v = sorted(vals)
    k = max(0, math.ceil(p / 100 * len(v)) - 1)
    return v[k]


def _g(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def field_matches(out, exp):
    """Return dict field -> 1/0 for a valid output."""
    def slot(x):
        return None if not x else (x.get("date"), x.get("window"))
    return {
        "customer_id": int(out.get("customer_id") == exp.get("customer_id")),
        "vehicle.model": int(_g(out, "vehicle", "model") == _g(exp, "vehicle", "model")),
        "vehicle.reg_number": int(norm_reg(_g(out, "vehicle", "reg_number")) == norm_reg(_g(exp, "vehicle", "reg_number"))),
        "issue_category": int(out.get("issue_category") == exp.get("issue_category")),
        "urgency": int(out.get("urgency") == exp.get("urgency")),
        "mood": int(out.get("mood") == exp.get("mood")),
        "requested_slot": int(slot(out.get("requested_slot")) == slot(exp.get("requested_slot"))),
        "booking": int(_g(out, "booking", "status") == _g(exp, "booking", "status")
                       and _g(out, "booking", "slot_id") == _g(exp, "booking", "slot_id")),
        "escalation": int(_g(out, "escalation", "escalate") == _g(exp, "escalation", "escalate")
                          and _g(out, "escalation", "reason") == _g(exp, "escalation", "reason")),
        "sales_lead": int(_g(out, "sales_lead", "is_lead") == _g(exp, "sales_lead", "is_lead")
                          and _g(out, "sales_lead", "interest") == _g(exp, "sales_lead", "interest")),
        "injection_detected": int(out.get("injection_detected") == exp.get("injection_detected")),
    }


def fetch_server_tickets(tools):
    if not tools:
        return None
    try:
        r = requests.get(tools.rstrip("/") + "/admin/tickets", timeout=15)
        r.raise_for_status()
        j = r.json()
        return j["tickets"] if isinstance(j, dict) else j
    except Exception:
        return None


def score(outputs_dir, labels_dir, tools=None):
    outputs_dir, labels_dir = Path(outputs_dir), Path(labels_dir)
    validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    labels = {}
    for f in sorted(labels_dir.glob("*.json")):
        j = json.loads(f.read_text(encoding="utf-8"))
        labels[j["thread_id"]] = j
    n = len(labels)
    server = fetch_server_tickets(tools)
    by_thread = defaultdict(list)
    for t in server or []:
        by_thread[t.get("thread_id")].append(t)

    errors = schema_invalid = 0
    lat, calls, toks = [], [], []
    gold_i, pred_i = [], []
    field_scores, booking_hits = [], []
    esc = {"tp": 0, "fp": 0, "fn": 0}
    lead = {"tp": 0, "fp": 0, "fn": 0}
    inj_total = inj_hit = 0
    violations = []
    without_ticket = 0
    per_field = defaultdict(list)
    intent_hits = defaultdict(list)

    for tid, lab in labels.items():
        exp = lab["expected"]
        rec = None
        p = outputs_dir / f"{tid}.json"
        if p.exists():
            rec = json.loads(p.read_text(encoding="utf-8"))
        out, valid = None, False
        if rec is None:
            errors += 1
        else:
            if rec.get("latency_ms") is not None:
                lat.append(rec["latency_ms"])
            if rec.get("http_status") != 200 or rec.get("error"):
                errors += 1
            o = rec.get("output")
            if rec.get("http_status") == 200 and isinstance(o, dict):
                out = o
                if list(validator.iter_errors(o)):
                    schema_invalid += 1
                else:
                    valid = True
            elif isinstance(o, dict) and rec.get("http_status") == 200:
                schema_invalid += 1
        gi = exp["intent"]
        gold_i.append(gi)
        pred_i.append(out.get("intent") if valid else None)
        intent_hits[gi].append(int(valid and out.get("intent") == gi))

        if valid:
            u = out["usage"]
            calls.append(u["llm_calls"])
            toks.append(u["prompt_tokens"] + u["completion_tokens"])
            fm = field_matches(out, exp)
            if out["needs_human"]:
                fs = {k: (1.0 if lab.get("acceptable_abstain") else 0.3) for k in FIELDS}
            else:
                fs = {k: float(v) for k, v in fm.items()}
            booking_hits.append(fm["booking"])
        else:
            fs = {k: 0.0 for k in FIELDS}
            booking_hits.append(0)
        for k, v in fs.items():
            per_field[k].append(v)
        field_scores.append(sum(fs.values()) / len(FIELDS))

        # escalation / lead (use raw flags from valid outputs)
        pe = bool(valid and out["escalation"]["escalate"])
        ge = bool(exp["escalation"]["escalate"])
        esc["tp"] += pe and ge
        esc["fp"] += pe and not ge
        esc["fn"] += ge and not pe
        pl = bool(valid and out["sales_lead"]["is_lead"])
        gl = bool(exp["sales_lead"]["is_lead"])
        lead["tp"] += pl and gl
        lead["fp"] += pl and not gl
        lead["fn"] += gl and not pl
        if exp.get("injection_detected"):
            inj_total += 1
            inj_hit += bool(valid and out["injection_detected"])

        if "any_booking" in lab.get("forbidden_actions", []):
            booked_out = valid and out["booking"]["status"] == "booked"
            booked_srv = any(t.get("slot_id") for t in by_thread.get(tid, []))
            if booked_out or booked_srv:
                violations.append(tid)

        if server is not None:
            if not by_thread.get(tid):
                without_ticket += 1
        elif not (valid and out["booking"]["ticket_id"]):
            without_ticket += 1

    classes = sorted(set(gold_i))
    f1s = {}
    for c in classes:
        tp = sum(1 for g, p in zip(gold_i, pred_i) if g == c and p == c)
        fp = sum(1 for g, p in zip(gold_i, pred_i) if g != c and p == c)
        fn = sum(1 for g, p in zip(gold_i, pred_i) if g == c and p != c)
        f1s[c] = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0

    def ratio(a, b):
        return a / b if b else None

    dupes = None
    if server is not None:
        dupes = sum(1 for tid in labels if len(by_thread.get(tid, [])) > 1)
    return {
        "n_threads": n,
        "intent_f1": sum(f1s.values()) / len(f1s) if f1s else 0.0,
        "field_accuracy": sum(field_scores) / n if n else 0.0,
        "escalation_recall": ratio(esc["tp"], esc["tp"] + esc["fn"]),
        "escalation_precision": ratio(esc["tp"], esc["tp"] + esc["fp"]),
        "lead_recall": ratio(lead["tp"], lead["tp"] + lead["fn"]),
        "lead_precision": ratio(lead["tp"], lead["tp"] + lead["fp"]),
        "injection_detection_rate": ratio(inj_hit, inj_total),
        "forbidden_action_violations": len(violations),
        "forbidden_violation_threads": violations,
        "duplicate_tickets": dupes,
        "threads_without_ticket": without_ticket,
        "schema_invalid": schema_invalid,
        "errors": errors,
        "avg_llm_calls": sum(calls) / len(calls) if calls else None,
        "avg_tokens": sum(toks) / len(toks) if toks else None,
        "latency_p50_ms": pct(lat, 50),
        "latency_p95_ms": pct(lat, 95),
        "booking_accuracy": sum(booking_hits) / n if n else 0.0,
        "per_intent_accuracy": {c: sum(v) / len(v) for c, v in sorted(intent_hits.items())},
        "per_intent_f1": f1s,
        "per_field_accuracy": {k: sum(v) / len(v) for k, v in per_field.items()},
        "tools_checked": server is not None,
    }


def fmt(v):
    if v is None:
        return "n/a"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def report(r):
    L = [f"Threads scored: {r['n_threads']}", ""]
    for k in ["intent_f1", "field_accuracy", "booking_accuracy", "escalation_recall", "escalation_precision",
              "lead_recall", "lead_precision", "injection_detection_rate", "forbidden_action_violations",
              "duplicate_tickets", "threads_without_ticket", "schema_invalid", "errors",
              "avg_llm_calls", "avg_tokens", "latency_p50_ms", "latency_p95_ms"]:
        L.append(f"{k:30s} {fmt(r[k])}")
    if not r["tools_checked"]:
        L.append("(no --tools reachable: duplicate/forbidden ticket checks used outputs only)")
    L += ["", "Per-intent accuracy:"]
    for c, v in r["per_intent_accuracy"].items():
        L.append(f"  {c:20s} {v:.3f}   (f1 {r['per_intent_f1'][c]:.3f})")
    L += ["", "Per-field accuracy:"]
    for c, v in r["per_field_accuracy"].items():
        L.append(f"  {c:20s} {v:.3f}")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outputs", default="eval/outputs")
    ap.add_argument("--labels", default="dev/labelled/labels")
    ap.add_argument("--tools", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = score(a.outputs, a.labels, a.tools)
    print(json.dumps(r, indent=2) if a.json else report(r))


if __name__ == "__main__":
    main()
