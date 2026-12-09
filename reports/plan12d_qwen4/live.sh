#!/usr/bin/env bash
set -euo pipefail
# The comparison acquires the NLP lock itself. Check Research scheduling and APU occupancy before entry.
test -z "$(squeue -h -t RUNNING)"
/opt/venvs/rocm102-venv/bin/amd-smi process --json | tee reports/plan12d_qwen4/live-gpu-before.json | python3 -c 'import json,sys; rows=json.load(sys.stdin);assert rows and all(x["process_list"]==[{"process_info":"No running processes detected"}] for x in rows)'
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
timeout --signal=INT --kill-after=30s 60m .venv/bin/bench compare-feedback configs/experiments/feedback_12d_qwen4_smoke.yaml
