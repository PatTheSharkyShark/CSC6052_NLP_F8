#!/usr/bin/env bash
set -euo pipefail
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
config=configs/experiments/feedback_12c.yaml
archive=results/amd_feedback_plan12c_v2
.venv/bin/python -m pytest -q tests
git diff --check
# Use a copy of the config with a new experiment ID to collect new data.
if [[ ${1:-} == --collect ]]; then
  timeout --signal=INT --kill-after=30s 3h .venv/bin/bench compare-feedback "${2:?Pass a config copy with a new ID}"
fi
.venv/bin/python reports/plan12c/verify_live.py "$archive"
.venv/bin/python reports/plan12c/replay_gpu.py
.venv/bin/python reports/plan12c/native_requests.py "$archive"
.venv/bin/python reports/plan12c/impact.py "$archive"
.venv/bin/bench observatory "$archive" --output "$PWD/reports/plan12c/dashboard"
# Reissue the frozen F0s in a new output directory if needed.
if [[ ${1:-} == --replay ]]; then
  flock results/.scheduler.lock .venv/bin/python reports/plan12c/replay.py "${2:?Pass a fresh replay directory}"
fi
# Optional targeted prompt revision, same frozen inputs and schema.
if [[ ${1:-} == --replay-revised ]]; then
  flock results/.scheduler.lock .venv/bin/python reports/plan12c/replay.py "${2:?Pass a fresh replay directory}" --revised
fi
.venv/bin/python reports/plan12c/pack.py
