# Plan 12c review

The 12c guide and qualified diagnostic evidence are integrated into the existing feedback loop. The live experiment `amd_feedback_plan12c_v2` completed two real follow-up rounds per policy. Each measured 27 configurations including nine shared seeds. Both selected the same Round 0 winner at 119.82 development TPS, 50% development pass rate and 58.130 weighted score. Independent held-out pass rate was 70% for both branches. This smoke used four development questions and one timing repeat.

| Result | LLM Feedback | Basic Feedback |
|---|---:|---:|
| Accepted direct anchors | 3 / 8 | 4 / 4 |
| New measured candidates | 18 | 18 |
| Decision time | 570.88 s | 0.002 s |
| Independent confirmation TPS | 119.52 | 119.51 |

The LLM initially attached the partial-offload CPU result to a different parent. Evidence validation rejected that proposal and a later wrong-parent draft reference. Both KV proposals passed validation and were measured. The second round accepted one anchor, and existing expansion filled the nine-candidate batch. Its speculative quality rationale remains an unverified hypothesis. Both arms stopped at the configured hard round limit.

## Evidence

- [Frozen config and archive baseline](frozen-config.log), [source transfer audit](transfer_audit.md) and [past archive hashes](historical-preservation.log)
- [Live verifier](live_verifier.log), [native request audit](native-request-verification.log) and [historical GPU replay](historical-gpu-replay.log)
- [Same-branch configuration impact](configuration_impact_report.md) and [measurement coverage](metric_coverage.csv)
- [Dashboard](dashboard/dashboard.html), [Firefox validation](browser.log), [regression log](regression.log) and [reproduction commands](reproduce.sh)
- [Acceptance matrix](acceptance_status.json), [independent audit](independent-audit.md) and [matched prompt replay](replay_comparison.md)

## Freeze decision and limitations

Freeze the current measurement protocol and the qualified evidence representation for the next experiment. Keep exact cross-source CPU/GPU phase attribution unavailable until real timestamp alignment is demonstrated. Package energy, process memory, and ROCprof event duration remain separate measurement domains. The live long-history prompt used self-contained pairs whose endpoint detail rows could be trimmed. The fitter now drops optional pairs and measured mutation lists with omitted parent rows, verified by regression. The four-item development smoke leaves policy effectiveness open.

## Matched replay

The original guide scored 9/21 on the independent rubric, compared with 7/21 for the legacy prompt. Valid new proposals were 0/5 and 3/6 respectively. The targeted revision fixed short-parent and no-op failures on both initial snapshots, producing 4/4 valid proposals. It repeated a measured candidate on the retry snapshot, yielding 4/5 overall. The revision was developed using these same snapshots, and its 8/21 semantic rubric score shows uneven grounding.

The separate [revised production-contract replay](revised-live-contract.json) returned valid structured JSON with two proposed anchors. Evidence validation rejected both because they rounded cited values instead of copying their submitted values. One proposal also repeated a parent's existing decoding setting. The final code retains strict checks. The live comparison exercised the preceding prompt wording and the same strict evidence contract. Replay results did not trigger benchmark measurements.
