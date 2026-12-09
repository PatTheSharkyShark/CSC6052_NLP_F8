# 10 · LLM vs. Basic Feedback

Shared Round 0: 9 seeds · 30 runs · 1,728 legal configurations.

| Metric | LLM Feedback | Basic Feedback |
|---|---:|---:|
| Selected Decode TPS (development) | 118.49 | 119.65 |
| Dataset Pass Rate (development) | 50.0% | 50.0% |
| Selected TPS change relative to Round 0 | -0.3% | +0.6% |
| Candidates Evaluated | 27 | 27 |
| Follow-ups Evaluated | 18 | 18 |
| Feedback Overhead (s) | 271.866793 | 0.001810 |
| Stop Reason | legacy_budget | legacy_budget |
| Weighted development score / 100 | 57.991 | 58.044 |
| Valid Proposal Rate | 4/8 (50.0%) | 4/4 (100.0%) |

## Search trajectory

| Policy | Round | Cumulative evaluated | Selected TPS | Development pass rate | TPOT (ms/token) | Package energy (J/100 tokens) | TTFT (ms) | Weighted score / 100 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| llm_guided_search | 0 | 9 | 118.89 | 50.0% (2/4) | 8.411 | 74.939 | 161.094 | 57.737 |
| llm_guided_search | 1 | 18 | 117.53 | 50.0% (2/4) | 8.509 | 67.011 | 169.146 | 57.884 |
| llm_guided_search | 2 | 27 | 118.49 | 50.0% (2/4) | 8.439 | 67.475 | 159.527 | 57.991 |
| heuristic_local_search | 0 | 9 | 118.89 | 50.0% (2/4) | 8.411 | 74.939 | 161.094 | 57.737 |
| heuristic_local_search | 1 | 18 | 118.33 | 50.0% (2/4) | 8.451 | 65.746 | 159.966 | 58.040 |
| heuristic_local_search | 2 | 27 | 119.65 | 50.0% (2/4) | 8.358 | 66.633 | 160.115 | 58.044 |

## Matched measurement budget

| Evaluated per strategy | Pass rate LLM / Basic | TPOT LLM / Basic | Package energy LLM / Basic |
|---:|---:|---:|---:|
| 9 | 50.0% / 50.0% | 8.411 / 8.411 | 74.939 / 74.939 |
| 18 | 50.0% / 50.0% | 8.509 / 8.451 | 67.011 / 65.746 |
| 27 | 50.0% / 50.0% | 8.439 / 8.358 | 67.475 / 66.633 |

## Independent confirmation

| Policy | Status | Decode TPS | Held-out pass rate |
|---|---|---:|---:|
| llm_guided_search | VALIDATED | 115.59 | 70.0% |
| heuristic_local_search | VALIDATED | 118.71 | 70.0% |

[Shared Round 0 evidence](../../results/amd_feedback_advisor_analysis_v2/round0_snapshot.json)
[llm_guided_search run log](../../results/amd_feedback_advisor_analysis_v2/llm_guided_search/amd_feedback_advisor_analysis_v2/run.log.md)
[heuristic_local_search run log](../../results/amd_feedback_advisor_analysis_v2/heuristic_local_search/amd_feedback_advisor_analysis_v2/run.log.md)
