#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
pack="$PWD/reports/plan12_overnight_20261207"
export PATH="${F8_ROCM_VENV:-/opt/venvs/rocm10-venv}/bin:$PATH"
case "${1:-}" in
  --smoke)
    id="${2:?pass a fresh experiment ID}"
    amd-smi process --json | .venv/bin/python -c 'import json,sys; rows=json.load(sys.stdin); assert rows and all(x.get("process_list")==[{"process_info":"No running processes detected"}] for x in rows)'
    exec timeout --signal=INT --kill-after=30s 25m .venv/bin/python "$pack/smoke.py" "$id" --execute
    ;;
  --plan)
    exec .venv/bin/python "$pack/smoke.py" "${2:-amd_plan12_smoke_recheck}"
    ;;
  "")
    .venv/bin/python -m pytest -q tests
    .venv/bin/bench observatory results/amd_feedback_10_weighted_v1 --output "$pack/replay"
    .venv/bin/bench observatory results/amd_plan12_smoke_20261207 --output "$pack/smoke-dashboard"
    .venv/bin/python "$pack/check_evidence.py"
    ;;
  *)
    printf 'Usage: bash %s [--plan [ID] | --smoke FRESH_ID]\n' "$0" >&2
    exit 2
    ;;
esac
