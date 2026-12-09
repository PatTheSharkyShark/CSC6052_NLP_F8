# Friday 2026-12-11 Design Freeze proposal

**Conditional GO.** Freeze the existing owner boundaries, pinned runtime configuration, search axes, branch isolation and archive format. Approve a distinct cohort label for any measurements on kernel `7.3.0-11-generic`, or specify that the next formal campaign must use the archived kernel. Preserve the `7.3.0-10-generic` formal results as their own cohort. Choose whether the next formal run uses the existing weighted or lexicographic ranking configuration and retain both historical descriptions. The sprint did not switch the default.

| F8 requirement | Observed coverage | Smallest next evaluation |
|---|---|---|
| Runtime/backend comparison | Weighted formal archive and new smoke are fixed ROCm. CPU/Vulkan configs exist elsewhere, with comparable winning-build evidence not audited in this session. | Run or verify the existing bounded backend comparison with a matched workload and build. |
| Quantization | Formal branches actually evaluated Q8_0, Q4_K_M and IQ2_XS. Smoke used Q4_K_M only. | Use the archived same-protocol pairs. |
| Context sweep | Capacity 32K, controlled speed request 512 input tokens; no length sweep in this sprint. | Predeclare a small matched length sweep of the finalists with separate results. |
| Standard, n-gram and draft | All three measured historically. Live smoke used standard. | Reuse archived clean comparisons and native draft evidence. No inferred verify timing. |
| 50-prompt task mix | Formal archive has 39 development and 10 held-out text observations including QA, summarization, tool and instruction tasks. Image excluded by pinned model. These are MLPerf-derived tasks. | Document the 49 eligible text cases and unavailable image, or approve an independently validated multimodal cohort later. |
| Energy | Two independent whole-APU-integrated windows passed today. | Keep package sampling separate and maintain per-window coverage gates. |
| 10-minute thermal | Existing `bench sustained` path exists. No real 10-minute run during this scope. | If approved later, measure finalists separately under an explicit kernel policy. |
| Trade-off and latency-target output | Existing weighted archive, calibrated measurement records, paired export and recommendation are available. | Report configured TTFT ≤500 ms and quality constraints, with cohort and split. |

Current experiment selection and stop details are in the [transfer audit](transfer_audit.md). There is no formal fixed total candidate cap in the current weighted configuration. Two-arm smoke took 75.22 s across eight run slots. The historical formal archive spans about 5 h 51 min from earliest stored start to latest finish, including shared baseline records and idle time between runs. Neither duration forecasts a fresh search with a different stopping point. Schedule any new formal measurement after a short same-kernel timing check and explicit budget approval. Keep optional counters and workload expansion out of the design freeze.
