#!/usr/bin/env bash
set -euo pipefail
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
root=results/amd_feedback_12c_final_smoke_v1
.venv/bin/python -m pytest -q tests
git diff --check
sha256sum -c reports/plan12c_final/historical.sha256
.venv/bin/python reports/plan12c_final/impact.py
.venv/bin/python reports/plan12c_final/verify_live.py
.venv/bin/python reports/plan12c_final/verify_formal.py
.venv/bin/bench observatory "$root" --output "$PWD/reports/plan12c_final/dashboard"
# With geckodriver listening on port 45263, verify the static export in Firefox.
.venv/bin/python reports/plan12c_final/browser_check.py reports/plan12c_final/dashboard/dashboard.html "$root/llm_guided_search/amd_feedback_12c_final_smoke_v1/advisor_rounds/01.json" --both
if [[ ${1:-} == --replay ]]; then
  flock results/.scheduler.lock timeout 45m .venv/bin/python reports/plan12c_final/replay.py "${2:?fresh replay directory}"
fi
# Collect only with an explicitly chosen, unused experiment ID in a config copy.
if [[ ${1:-} == --collect ]]; then
  timeout --signal=INT --kill-after=30s 60m .venv/bin/bench compare-feedback "${2:?path to config copy}"
fi
