# 10 · LLM vs. Basic Feedback

Shared Round 0: 9 seeds · 30 runs · 1,728 legal configurations.

| Metric | LLM Feedback | Basic Feedback |
|---|---:|---:|
| Selected Decode TPS (development) | 115.02 | 119.15 |
| Dataset Pass Rate (development) | 50.0% | 50.0% |
| Selected TPS change relative to Round 0 | -3.5% | +0.0% |
| Candidates Evaluated | 18 | 27 |
| Follow-ups Evaluated | 9 | 18 |
| Feedback Overhead (s) | 138.642500 | 0.001728 |
| Stop Reason | duplicate_retry_exhausted | legacy_budget |
| Weighted development score / 100 | 58.216 | 58.054 |
| Valid Proposal Rate | 2/8 (25.0%) | 4/4 (100.0%) |

## Search trajectory

| Policy | Round | Cumulative evaluated | Selected TPS | Development pass rate | TPOT (ms/token) | Package energy (J/100 tokens) | TTFT (ms) | Weighted score / 100 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| llm_guided_search | 0 | 9 | 119.15 | 50.0% (2/4) | 8.393 | 66.419 | 158.483 | 58.054 |
| llm_guided_search | 1 | 18 | 115.02 | 50.0% (2/4) | 8.694 | 66.192 | 131.708 | 58.216 |
| heuristic_local_search | 0 | 9 | 119.15 | 50.0% (2/4) | 8.393 | 66.419 | 158.483 | 58.054 |
| heuristic_local_search | 1 | 18 | 119.15 | 50.0% (2/4) | 8.393 | 66.419 | 158.483 | 58.054 |
| heuristic_local_search | 2 | 27 | 119.15 | 50.0% (2/4) | 8.393 | 66.419 | 158.483 | 58.054 |

## Matched measurement budget

| Evaluated per strategy | Pass rate LLM / Basic | TPOT LLM / Basic | Package energy LLM / Basic |
|---:|---:|---:|---:|
| 9 | 50.0% / 50.0% | 8.393 / 8.393 | 66.419 / 66.419 |
| 18 | 50.0% / 50.0% | 8.694 / 8.393 | 66.192 / 66.419 |

## Independent confirmation

| Policy | Status | Decode TPS | Held-out pass rate |
|---|---|---:|---:|
| llm_guided_search | VALIDATED | 119.61 | 70.0% |
| heuristic_local_search | VALIDATED | 119.89 | 70.0% |

[Shared Round 0 evidence](round0_snapshot.json)
[llm_guided_search run log](llm_guided_search/amd_feedback_12b_bounded_v1/run.log.md)
[heuristic_local_search run log](heuristic_local_search/amd_feedback_12b_bounded_v1/run.log.md)
