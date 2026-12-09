# 12c independent interim audit

Reviewed the 12c specifications, current source and the live LLM Round 1 archive. No hardware jobs were started for this audit. The second-round archive was unavailable at inspection time.

| Gate | Interim status | Evidence |
|---|---|---|
| G0 | PASS | [Source transfer audit](transfer_audit.md), [frozen configuration](frozen-config.log) and [past archive hashes](historical-preservation.log) identify the PPrefetch source actually inspected, preserve historical inputs, and retain 1,728 legal configurations and 64K/4,096 Advisor limits. |
| G1 | PASS | Recomputed process counters from the raw perf CSV grouped by interval for server PID 132481 and 12 of 25 layers offloaded. All 13 retained bins agreed for instructions, cycles and task-clock at 100% running. Raw totals were 189,712,653,939 instructions, 64,459,937,449 cycles and 14,875.15 ms CPU service across 3,259.584698 ms covered wall time, giving IPC 2.943109 and 4.563511 core equivalents. |
| G2 | PARTIAL | Reconciled three fresh GPU traces from raw CSV by device, using an independent timestamp edge sweep for union and inclusive quantiles for p10/p50/p90/p99. Historical trace replay remains a separate verification. |
| G3 | PASS | The F0 separates native request timing from capture-local GPU dispatch metrics and attached CPU intervals. No calibrated cross-source phase windows were shown. The diagnostic records classify this phase assignment as unavailable and retain unknown event counts. |
| G4 | PARTIAL | Round 1 contained no pair records. Source restricts history to completed current-branch candidate IDs and shared seeds, verifies one parameter change, preserves the signed delta and requires matching evaluation partition and metric signatures. Real pair lineage awaits a subsequent round. |
| G5 | PASS | Recomputed exact serialized F0 and submitted prompt hashes for all three Round 1 requests. Each recorded a guide hash and a normal stop with raw response and usage. The files preserve two rejected references as well as two accepted KV proposals. |

## Fresh raw reconciliation

Run IDs are under `results/amd_feedback_plan12c_v2/llm_guided_search/amd_feedback_plan12c_v2/runs/`. The corresponding record is `advisor_rounds/01.json`.

| Parent | Run | Dispatches | Sum ms | Union ms | p10 / p50 / p90 / p99 µs |
|---|---|---:|---:|---:|---|
| parent-1 | `r-412a9bb3598c49e5acf67afc0480f385` | 176,563 | 1,983.237352 | 1,981.241393 | 1.162 / 2.204 / 33.342 / 69.489 |
| parent-4 | `r-55051ecdab9f47d4a1c5c5e9290b5274` | 208,088 | 1,531.124332 | 1,484.728892 | 1.162 / 2.003 / 15.549 / 47.93507 |
| parent-9 | `r-0a2f545adc094c7f89aa218275839eec` | 182,846 | 1,540.041108 | 1,538.987435 | 1.162 / 1.963 / 21.56 / 44.763 |

## Interpretation and remaining checks

The Advisor initially attached parent-4's core equivalents and IPC to a parent-1 thread change. It later cited a different parent's draft acceptance for a parent-1 decoding change. Both were rejected as `unknown_or_wrong_parent_evidence`. The accepted q8_0 and q4_0 KV proposals cite exact parent-1 GPU sum, dispatch count and TPOT. Those values provide baseline measurements. The rationale's memory and speed mechanisms are exploratory hypotheses, since none of those metrics independently establishes a KV bottleneck.

The current ranked fitter budgets pairs, prior attempts, duplicate results and measured mutation lists as fixed text. An over-budget path can omit a candidate from the displayed measured history while retaining a pair that mentions it. This does not leak another branch's history. It weakens consistency under truncation and can make fixed content exceed the cap with enough history. Prefer evicting optional pair records along with omitted parents before reporting the long-history path robust.

Final replay, both live trajectories, final confirmations and browser evidence remain to be independently reviewed.

## Final live review

G0, G1, G2, G3, G4, G5, G7 and G8 have supporting artifacts. [Historical GPU replay](historical-gpu-replay.log) complements the fresh capture reconciliation. The [live verifier](live_verifier.log) independently reconciled ten per-device captures and the attached CPU capture, checked the shared seed evidence and bound archived decisions to later completed hardware runs. G4 now has real Round 2 pairs in the submitted F0, with 40 LLM and 43 Basic branch-local comparisons in the separate [impact report](configuration_impact_report.md). Native timings and speculative counters reconcile in the [request verifier](native-request-verification.log). GPU request-phase, target verification and rollback attribution remain unavailable.

Both policies completed two follow-up rounds with 27 candidates each and validated independent held-out confirmations. The LLM arm admitted two direct anchors in Round 1 and one in Round 2. Basic admitted two per round. The selected development result remained 119.82 TPS and 50% pass rate in both arms. [Browser checks](browser.log) exercised archived LLM analysis and collapsed raw generation, plus Basic score and lineage. [Regression](regression.log) recorded 54 passing tests.

Semantic limitation from live Round 2. Its accepted ngram_simple proposal predicts improved pass rate by reducing draft tokens relative to standard. Standard does not have draft tokens. The exact cited measurements can pass validation while this mechanism remains unsupported. Treat it as an erroneous exploratory explanation and do not present it as a measured fact. The live comparator is a four-question smoke.

The interim budget concern was addressed in the current fitter by removing optional pairs and measured mutation lists from omitted parent rows. The archived live Round 2 still reflects the pre-fix selection. Its retained pair rows are self-contained and verifier checks their branch provenance.

G6 review complete. [Independent rubric](replay_comparison.md) scores all six original responses and three targeted diagnostic responses. The matched original guide had zero legal/new proposals. The revised guide produced four of four on the two initial snapshots and zero of one on the retry. Factual ordinal and attribution mistakes persisted. The evaluation and deterministic rejection requirements have evidence. Readiness for unsupervised semantic conclusions remains unverified, and the smoke does not justify adopting the revised wording for formal use on the basis of generalization.
