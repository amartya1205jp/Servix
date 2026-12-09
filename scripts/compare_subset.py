"""Score several output directories on the same thread subset with the official scorer.

Usage: python scripts/compare_subset.py --ids-file reports/bench/SUBSET_HARD_24.txt \
           label1=dir1 label2=dir2 ...
Each dir holds run_dev-format records (<thread_id>.json). Prints aggregate metrics side by side
(no conversation text), then which subset threads changed intent/booking between the first and last.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "eval"))
import score as official  # noqa: E402

KEYS = ["intent_f1", "field_accuracy", "booking_accuracy", "escalation_recall", "escalation_precision",
        "lead_recall", "lead_precision", "injection_detection_rate", "avg_llm_calls", "avg_tokens"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids-file", required=True)
    ap.add_argument("runs", nargs="+", help="label=dir")
    a = ap.parse_args()
    ids = [x.strip() for x in Path(a.ids_file).read_text().split(",") if x.strip()]
    runs = [r.split("=", 1) for r in a.runs]
    with tempfile.TemporaryDirectory() as tmp:
        labels = Path(tmp) / "labels"
        labels.mkdir()
        for i in ids:
            shutil.copy(REPO / "dev/labelled/labels" / f"{i}.json", labels / f"{i}.json")
        results = {lbl: official.score(Path(d), labels, None) for lbl, d in runs}
    w = max(len(l) for l, _ in runs) + 2
    print(f"subset: {len(ids)} threads\n{'metric':26s}" + "".join(f"{l:>{w}s}" for l, _ in runs))
    for k in KEYS:
        row = ""
        for lbl, _ in runs:
            v = results[lbl][k]
            row += f"{('n/a' if v is None else f'{v:.3f}'):>{w}s}"
        print(f"{k:26s}{row}")
    print("\nper-field accuracy:")
    for f in official.FIELDS:
        print(f"  {f:24s}" + "".join(f"{results[l]['per_field_accuracy'][f]:>{w}.3f}" for l, _ in runs))
    first, last = runs[0], runs[-1]
    print(f"\nintent/booking changes {first[0]} -> {last[0]} (gold in brackets):")
    for i in ids:
        lab = json.loads((REPO / "dev/labelled/labels" / f"{i}.json").read_text())["expected"]
        def get(d):
            p = Path(d) / f"{i}.json"
            o = (json.loads(p.read_text()).get("output") or {}) if p.exists() else {}
            return o.get("intent"), (o.get("booking") or {}).get("status"), (o.get("booking") or {}).get("slot_id")
        a1, a2 = get(first[1]), get(last[1])
        if a1 != a2:
            g = (lab["intent"], lab["booking"]["status"], lab["booking"]["slot_id"])
            mark = "fixed" if a2 == g else ("broke" if a1 == g else "changed")
            print(f"  {i}: {a1} -> {a2}  [{g}]  {mark}")


if __name__ == "__main__":
    main()
