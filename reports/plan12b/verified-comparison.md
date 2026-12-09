# 10 · LLM vs. Basic Feedback

Shared Round 0: 9 seeds · 30 runs · 1,728 legal configurations.

| Metric | LLM Feedback | Basic Feedback |
|---|---:|---:|
| Selected Decode TPS (development) | 119.80 | 119.80 |
| Dataset Pass Rate (development) | 50.0% | 50.0% |
| Selected TPS change relative to Round 0 | +0.0% | +0.0% |
| Candidates Evaluated | 27 | 27 |
| Follow-ups Evaluated | 18 | 18 |
| Feedback Overhead (s) | 102.026008 | 0.002080 |
| Stop Reason | legacy_budget | legacy_budget |
| Weighted development score / 100 | 58.062 | 58.062 |
| Valid Proposal Rate | 4/6 (66.7%) | 4/4 (100.0%) |

## Search trajectory

| Policy | Round | Cumulative evaluated | Selected TPS | Development pass rate | TPOT (ms/token) | Package energy (J/100 tokens) | TTFT (ms) | Weighted score / 100 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| llm_guided_search | 0 | 9 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |
| llm_guided_search | 1 | 18 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |
| llm_guided_search | 2 | 27 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |
| heuristic_local_search | 0 | 9 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |
| heuristic_local_search | 1 | 18 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |
| heuristic_local_search | 2 | 27 | 119.80 | 50.0% (2/4) | 8.347 | 66.217 | 160.066 | 58.062 |

## Matched measurement budget

| Evaluated per strategy | Pass rate LLM / Basic | TPOT LLM / Basic | Package energy LLM / Basic |
|---:|---:|---:|---:|
| 9 | 50.0% / 50.0% | 8.347 / 8.347 | 66.217 / 66.217 |
| 18 | 50.0% / 50.0% | 8.347 / 8.347 | 66.217 / 66.217 |
| 27 | 50.0% / 50.0% | 8.347 / 8.347 | 66.217 / 66.217 |

## Independent confirmation

| Policy | Status | Decode TPS | Held-out pass rate |
|---|---|---:|---:|
| llm_guided_search | VALIDATED | 118.99 | 70.0% |
| heuristic_local_search | VALIDATED | 119.61 | 70.0% |

[Shared Round 0 evidence](../../results/amd_feedback_12b_verified_v2/round0_snapshot.json)
[llm_guided_search run log](../../results/amd_feedback_12b_verified_v2/llm_guided_search/amd_feedback_12b_verified_v2/run.log.md)
[heuristic_local_search run log](../../results/amd_feedback_12b_verified_v2/heuristic_local_search/amd_feedback_12b_verified_v2/run.log.md)
