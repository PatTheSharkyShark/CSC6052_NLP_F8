#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
out=reports/plan12d_reasoning
trap 'status=$?; printf "%s\n" "$status" > "$out/exit-code.tmp"; mv "$out/exit-code.tmp" "$out/exit-code"' EXIT
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
flock -n results/.scheduler.lock timeout --signal=INT --kill-after=30s 30m .venv/bin/python "$out/replay.py"
test -z "$(squeue -h -t RUNNING)"
/opt/venvs/rocm102-venv/bin/amd-smi process --json | python3 -c 'import json,sys; rows=json.load(sys.stdin); assert rows and all(x["process_list"]==[{"process_info":"No running processes detected"}] for x in rows)'
timeout --signal=INT --kill-after=30s 60m .venv/bin/bench compare-feedback configs/experiments/feedback_12d_qwen4_thinking_smoke.yaml
