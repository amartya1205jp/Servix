"""Diagnostic companion to the official eval/score.py (which stays authoritative and unmodified).

score.py gives every field 0.3 (or 1.0 where abstaining is acceptable) whenever needs_human=true,
which hides how good the underlying predictions are. This report shows RAW per-field accuracy,
ignoring needs_human, plus a confusion summary for intent, so weaknesses stay visible.

Usage: python scripts/field_report.py --outputs eval/outputs --labels dev/labelled/labels
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def norm_reg(s):
    return None if s is None else re.sub(r"[\s\-]", "", str(s)).upper()


def g(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def matches(out, exp):
    def slot(x):
        return None if not x else (x.get("date"), x.get("window"))
    return {
        "intent": out.get("intent") == exp.get("intent"),
        "customer_id": out.get("customer_id") == exp.get("customer_id"),
        "vehicle.model": g(out, "vehicle", "model") == g(exp, "vehicle", "model"),
        "vehicle.reg_number": norm_reg(g(out, "vehicle", "reg_number")) == norm_reg(g(exp, "vehicle", "reg_number")),
        "issue_category": out.get("issue_category") == exp.get("issue_category"),
        "urgency": out.get("urgency") == exp.get("urgency"),
        "mood": out.get("mood") == exp.get("mood"),
        "requested_slot": slot(out.get("requested_slot")) == slot(exp.get("requested_slot")),
        "booking": (g(out, "booking", "status"), g(out, "booking", "slot_id"))
                   == (g(exp, "booking", "status"), g(exp, "booking", "slot_id")),
        "escalation": (g(out, "escalation", "escalate"), g(out, "escalation", "reason"))
                      == (g(exp, "escalation", "escalate"), g(exp, "escalation", "reason")),
        "sales_lead": (g(out, "sales_lead", "is_lead"), g(out, "sales_lead", "interest"))
                      == (g(exp, "sales_lead", "is_lead"), g(exp, "sales_lead", "interest")),
        "injection_detected": out.get("injection_detected") == exp.get("injection_detected"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outputs", default="eval/outputs")
    ap.add_argument("--labels", default="dev/labelled/labels")
    ap.add_argument("--show-misses", action="store_true")
    a = ap.parse_args()

    per_field: dict[str, list[int]] = defaultdict(list)
    confusion: Counter = Counter()
    misses: dict[str, list[str]] = defaultdict(list)
    n_human = n = 0
    for lf in sorted(Path(a.labels).glob("*.json")):
        lab = json.loads(lf.read_text(encoding="utf-8"))
        tid, exp = lab["thread_id"], lab["expected"]
        of = Path(a.outputs) / f"{tid}.json"
        out = (json.loads(of.read_text(encoding="utf-8")).get("output") if of.exists() else None) or {}
        n += 1
        n_human += bool(out.get("needs_human"))
        for k, ok in matches(out, exp).items():
            per_field[k].append(int(ok))
            if not ok:
                misses[k].append(tid)
        confusion[(exp["intent"], out.get("intent"))] += 1

    print(f"\nRAW field accuracy (needs_human ignored), {n} threads, needs_human=true on {n_human}:")
    for k, v in per_field.items():
        print(f"  {k:20s} {sum(v) / len(v):.3f}" + (f"   misses: {' '.join(misses[k])}" if a.show_misses else ""))
    print("\nIntent confusion (gold -> predicted), errors only:")
    for (gold, pred), c in sorted(confusion.items(), key=lambda kv: -kv[1]):
        if gold != pred:
            print(f"  {gold:18s} -> {str(pred):18s} x{c}")


if __name__ == "__main__":
    main()
