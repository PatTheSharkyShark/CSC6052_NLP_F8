#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
out=reports/plan12d_budget
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
trap 'rc=$?; printf "%s\n" "$rc" > "$out/exit-code.tmp"; mv "$out/exit-code.tmp" "$out/exit-code"' EXIT
failed=0
for factor in 2 3; do
    profile="$out/extended-${factor}x"
    mkdir "$profile"
    config="configs/experiments/feedback_12d_qwen4_extended_${factor}x.yaml"
    replay_rc=0
    timeout --signal=INT --kill-after=30s 50m .venv/bin/python reports/plan12d_reasoning/replay.py "$config" "$profile" > "$profile/replay-status.log" 2>&1 || replay_rc=$?
    printf '%s\n' "$replay_rc" > "$profile/replay-exit-code"
    probe_rc=0
    timeout --signal=INT --kill-after=30s 20m .venv/bin/python "$out/long_probe.py" "$config" "$profile" > "$profile/probe-status.log" 2>&1 || probe_rc=$?
    printf '%s\n' "$probe_rc" > "$profile/probe-exit-code"
    if (( replay_rc || probe_rc )); then failed=1; fi
done
.venv/bin/python "$out/summarize.py"
exit "$failed"
