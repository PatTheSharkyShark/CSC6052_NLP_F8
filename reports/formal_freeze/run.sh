#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
out=reports/formal_freeze
config=configs/experiments/feedback_12d_final_formal.yaml
trap 'rc=$?; printf "%s\n" "$rc" > "$out/exit-code.tmp"; mv "$out/exit-code.tmp" "$out/exit-code"' EXIT

if ! command -v amd-smi >/dev/null || ! command -v rocprofv3 >/dev/null; then
    export PATH="${F8_ROCM_VENV:-/opt/venvs/rocm10-venv}/bin:$PATH"
fi

printf '%s\n' advisor_preflight > "$out/stage"
flock -n results/.scheduler.lock timeout --signal=INT --kill-after=30s 100m \
    .venv/bin/python "$out/preflight.py" "$config" "$out"
printf '%s\n' formal_comparison > "$out/stage"
./boot.sh --formal
printf '%s\n' completed > "$out/stage"
