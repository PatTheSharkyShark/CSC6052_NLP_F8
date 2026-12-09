#!/usr/bin/env bash
set -euo pipefail
report=reports/plan12d_qwen4
root=results/amd_feedback_12d_qwen4_smoke_v1
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
.venv/bin/python -m pytest -q tests
git diff --check
sha256sum -c "$report/qwen3-preservation.sha256"
.venv/bin/python "$report/verify_live.py"
.venv/bin/bench observatory "$root" --output "$PWD/$report/dashboard"
# With geckodriver at 127.0.0.1:45263:
.venv/bin/python "$report/browser_check.py" "$report/dashboard/dashboard.html" "$root/llm_guided_search/amd_feedback_12d_qwen4_smoke_v1/advisor_rounds/01.json" --both
# To recollect, copy the 12d report scripts to a fresh report directory, check APU and Research
# scheduling, run preflight.sh, then use flock results/.scheduler.lock for standalone.sh and
# qualify.py. For measured comparison, copy the 12d YAML to a fresh experiment ID and use the
# existing bench compare-feedback entry point. Do not nest its internal scheduler lock.
