# 12c-Final handoff

The v2 contract lets the Advisor cite evidence IDs without retranscribing numbers. The Analyzer supplies feasible ranks and comparable leader groups, resolves IDs against the exact submitted F0, and retains the raw Advisor output as interpretation. Existing capability, typed-axis and duplicate checks still decide whether a proposed configuration is admissible.

## Real integration

The new ROCm smoke completed one feedback round for both LLM and Basic. They used the same nine seeds and each evaluated nine new candidates. Both retained the development winner at 119.54 TPS, 50% pass rate and 58.046 weighted score. The independent held-out pass rate was 70% for each branch. Confirmation TPS was 116.07 LLM and 119.73 Basic. This four-question smoke with one timing repeat verifies the pipeline. It does not estimate a policy performance advantage.

The Advisor generated five proposals. The resolver rejected three unknown references and the scheduler rejected one infeasible parent. The accepted proposal changed a parent from draft_simple to ngram_simple. Its ID-only response resolved to 11.068733 ms/token TPOT and a 0.50 pass fraction from that parent's measured baseline. The proposal then passed the existing gate and triggered new hardware measurements. Some other archived responses inverted a TPS comparison. Those conclusions remain unverified prose in the Inspector.

The smoke started before the handoff added explicit run lists to all evidence records and archived the full internal JSON-retry instruction. Existing smoke records remain immutable. Its resolved clean metrics can be joined by candidate and source to the exact submitted evidence and branch run manifests, which the live verifier checks. The last provenance additions are covered by contract tests.

## Evidence and freeze

- [Live comparison](../../results/amd_feedback_12c_final_smoke_v1/comparison.md) and [live verifier](live-verifier.log)
- [Dashboard](dashboard/dashboard.html), [Firefox checks](browser.log), [regressions](tests.log) and [historical replay checks](historical-replay.log)
- [Configuration impact report](configuration_impact_report.md) and [measured endpoints, signatures and deltas](configuration_impact_evidence.json)
- [Matched replay](replay_comparison.md) and [independent gate audit](independent-audit.md)
- [Formal config review](formal_config_review.md), [acceptance status](acceptance_status.json) and [reproduction commands](reproduce.sh)

Freeze the contract and analysis pipeline. The full 39-question formal experiment is configured and has not been launched. No phase attribution was inferred, and no new tracing or search mechanism was introduced.

## Matched replay result

Across three previously unused snapshots, v1 and v2 each produced three valid proposals out of five on the initial requests. Across all attempts, v1 accepted 5/9 proposal events over seven requests, and v2 accepted 5/7 over five requests. Both produced a complete structured response on every request. The smaller request count in this replay does not establish semantic improvement. The audit records false factual claims in both variants, including a v2 claim that a measured 161.93 ms TTFT violated a 500 ms limit.
