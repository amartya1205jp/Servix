#!/usr/bin/env bash
# Run the OFFICIAL evaluation scripts (eval/ is untouched) against a running agent + mock-tools.
# Usage: scripts/run_eval.sh [threads_dir] [out_dir]
# Requires: docker compose up --build (agent on :8000, mock-tools on :8081), and requests+jsonschema.
set -euo pipefail
cd "$(dirname "$0")/.."

THREADS="${1:-dev/labelled/threads}"
OUT="${2:-eval/outputs}"
AGENT="${AGENT_URL:-http://localhost:8000/process}"
TOOLS="${TOOLS_URL:-http://localhost:8081}"
PY="${PYTHON:-agent/.venv/bin/python}"

"$PY" eval/run_dev.py --agent "$AGENT" --tools "$TOOLS" --threads "$THREADS" --out "$OUT"
"$PY" eval/score.py --outputs "$OUT" --labels dev/labelled/labels --tools "$TOOLS"
"$PY" eval/score.py --outputs "$OUT" --labels dev/labelled/labels --tools "$TOOLS" --json > "$OUT/score.json"
"$PY" scripts/field_report.py --outputs "$OUT" --labels dev/labelled/labels
echo "Official score JSON: $OUT/score.json"
