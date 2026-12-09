# Plan 12b review pack

## Acceptance evidence

| Gate | Check |
|---|---|
| G1 | [Effective ranking and limits](frozen-config-verified.json). Both arms observed the two-round limit and measured 18 new candidates each. The pool remains 1,728. [Historical report data replayed byte-for-byte](replay-integrity.log). |
| G2 | [First submitted prompt](verified-round1.log) and [full verification](final-live-verification.log) match archived prompt digests and rederive kernel, attached CPU and memory values from the referenced captures. |
| G3 | [Fresh native request audit](native-verified.log) validates standard and draft prefill/decode timings and speculative token counts. Per-phase GPU, verification and rollback timing is unavailable. |
| G4 | [Configuration Impact Report](configuration-impact.md) and [directional CSV](configuration-impact.csv) validate 287 measured single-axis pairs and 1,435 deltas with matching metric signatures. |
| G5 | [Fresh comparison](verified-comparison.md) completed two measured rounds per arm. [Shared baseline](verified-baseline-integrity.log) verifies 229 raw file hashes per arm. Both finalists received fresh held-out confirmation. |
| G6 | [Round 1](verified-round1-measurements.log) and [Round 2](verified-round2.log) link accepted suggestions to new hardware benchmarks. In Round 1 the Advisor cited the exact 1,532.16 ms capture-local kernel sum for its parent. |
| G7 | [Dashboard](dashboard-verified/dashboard.html) and [Firefox checks](browser-verified.log) cover both arms, archived replies, proposal entry points, scores and submitted resource evidence. |
| G8 | [Regression log](regression.log), reproduction below, code patch, [independent audit](independent-audit.md) and [Friday Design Freeze](friday-design-freeze.md). |

The initial run is [separately archived](first-comparison.md). Its LLM branch stopped after one measured follow-up because second-round proposals repeated measured settings. The verification run used a new shared baseline, reserved one existing diagnostic slot for partial offload and made rejected changes explicit in the Advisor prompt. Round 2 then produced valid new proposals after one retry.

## Reproduction

From the repository root, use the ROCm toolchain and runtimes pinned in the experiment. Choose an unused experiment ID in a copy of the verified YAML when collecting fresh measurements. The commands below use the archived experiment ID for read-only checks.

```bash
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
.venv/bin/python -m pytest -q tests
git diff --check
.venv/bin/bench observatory results/amd_feedback_10_weighted_v1 --output "$PWD/reports/plan12b/historical-replay"
.venv/bin/python reports/plan12b/impact.py
timeout --signal=INT --kill-after=30s 3h .venv/bin/bench compare-feedback configs/experiments/feedback_12b_verified.yaml
.venv/bin/python reports/plan12b/freeze_config.py results/amd_feedback_12b_verified_v2
.venv/bin/python reports/plan12b/native_requests.py results/amd_feedback_12b_verified_v2
.venv/bin/python reports/plan12b/verify_live.py results/amd_feedback_12b_verified_v2
.venv/bin/bench observatory results/amd_feedback_12b_verified_v2 --output "$PWD/reports/plan12b/dashboard-verified"
# Start /snap/bin/geckodriver --port 45263 in a separate terminal.
.venv/bin/python reports/plan12b/browser_check.py reports/plan12b/dashboard-verified/dashboard.html --require-cpu --require-basic
.venv/bin/python reports/plan12b/pack.py reports/plan12b_review_pack.zip
```
