# Next development

- [x] Verify native n-gram and draft-model decoding on ROCm with the pinned
  llama.cpp executable and the 32,768-token target context. N-gram accepted
  47/47 draft tokens and draft-model accepted 50/50 on a repetitive 64-token
  probe. Both outputs matched greedy standard decoding. The configured
  Qwen3.5-0.8B Q4_K_M draft was downloaded through HF Mirror and passed its
  pinned SHA-256 check.
- [x] Record the [108×27 search matrix](09_map_elites_matrix.md).
- [x] Wire the fixed-ROCm workload, native decoding modes, GPU layer count,
  and KV formats. All nine production Round 0 seeds completed a hardware
  benchmark repetition. A separate run exercised q8_0 KV with partial offload.
- [x] Select nine legal, reproducible corner configurations for Round 0.
- [x] Select two Advisor anchors and expand each batch through the MAP-Elites
  archive. Integration tests cover nine-candidate batches, the last partial
  batch and replay without remeasurement.
- [x] Verify the planner, benchmark and feedback path. The production plan
  reports 2,916 theoretical and 1,728 legal candidates. A scoped ROCm run with
  one speed repetition, one AMD SMI trace repetition and four development QA
  samples measured nine seeds plus nine follow-ups from two actual Advisor
  anchors. It stopped on legal-space exhaustion, passed held-out confirmation,
  and replayed 51 archived records unchanged. [Run log](../results/amd_feedback_m108_n27_hardware_smoke/run.log.md)

## 09a · Phase 1 feedback comparison

- [x] Confirm the two policy names, shared Round 0, isolated histories,
  common budget, reporting metrics and acceptance criteria.
  [09a plan](09_a_feedback_policy_plan.md)
- [x] Implement and verify parameter-generating LLM and heuristic decisions.
  The pinned local Qwen returned two legal parameter mutations in a hardware
  debug call.
- [x] Wire `boot.sh`, shared baseline evidence, independent branch archives,
  decision replay and automatic comparison reports.
- [x] Run the acceptance tests and readiness checks before committing.
  The paired integration test verifies equal budgets, shared evidence,
  branch isolation, and replay without asking the Advisor again.
- [x] Launch the paired ROCm comparison after implementation commit
  `91ddbc4`. Both branches measured nine new configurations after the same
  nine Round 0 configurations and passed independent held-out confirmation.
  Best development TPS was 122.65 for LLM and 123.44 for Basic Feedback,
  with 50% pass rates in both branches. Accepted anchors were 1/3 and 2/2.
  An archive replay preserved 127 manifests, decisions, and reports.
  [Phase 1 comparison](../results/amd_feedback_09a_phase1/comparison.md)

## 09a · Formal replay regression

- [x] Reproduce the stalled CNN/DailyMail sample from a cold start and after
  the same development prefix. The original greedy draft path repeatedly
  accepted 3 of 4 tokens and restored its speculative checkpoint.
- [x] Build and verify the isolated greedy replay fix. The formerly stalled
  sample completed alone and at position 19 in the original prefix.
- [x] Add a request wall-clock deadline and three-round integration coverage
  for both policies, including prior-round trace references and replay.
- [x] Complete the three-round ROCm regression with both policies. Each
  measured 27 follow-ups from the same nine seeds and passed independent
  confirmation. The archive check verified isolated histories and trace
  handoff between rounds. `./boot.sh --test-09a` selects this profile.
  [Regression comparison](../results/amd_feedback_09a_regression_v1/comparison.md)
- [x] Complete the formal paired run under the full measurement profile.
  The formerly stalled configuration completed all 39 development samples.
  LLM stopped after 3 feedback rounds and Basic after 5, both with a stable
  winner and successful independent confirmation. At 36 evaluated
  configurations each, best development TPS was 121.88 for LLM and 122.21
  for Basic, with 69.2% development pass rates for both. Independent
  confirmation measured 121.73 and 121.65 TPS with 60.0% held-out pass
  rates. Report replay reproduced both report files byte for byte.
  [Formal comparison](../results/amd_feedback_09a_formal_v2/comparison.md)

## 10 · Quality-first search and configuration impact

- [x] Share the quality, TPOT and comparable package-energy order across
  search and recommendation. Set the formal TPOT tie band to 0.08 ms/token
  after measuring a median five-repeat range of 0.072 ms/token in the
  preceding formal archive.
- [x] Fit full Advisor feedback to the native context budget, with ranked,
  recent and lowest-ranked evidence for overflow. Return archived results
  for duplicate proposals and bound the retry count.
- [x] Sample five corner and four center seeds across the nine quantization
  and decoding groups. Pin placement and fallback evidence in the archive.
- [x] Verify partial-offload diagnostics on ROCm for Standard, n-gram and
  draft-model decoding. The hardware check collected the package sensor,
  CPU perf, native server counters and GPU events in aligned request windows.
  A separate CPU-only run also produced both perf files and aligned samples.
  [CPU manifest](../results/amd_feedback_10_formal_v1/hardware_validation/cpu_perf/manifest.json)
- [x] Verify automatic configuration-impact reporting and archive replay
  in the paired integration test.
- [x] Verify and record the completed formal paired run. Both strategies
  stopped after three feedback rounds and 36 evaluated configurations.
  Both kept the same Round 0 winner, with 31/39 development passes,
  17.289 ms/token and 163.382 J/100 tokens. Both independent confirmations
  passed with 5/10 on the held-out set.
  [Formal comparison](../results/amd_feedback_10_formal_v1/comparison.md)
- [x] Verify the local Qwen3-30B-A3B impact report. It covers all eight axes,
  includes the Advisor's selections from 104 single-axis pairs, and marks
  ubatch and Flash Attention as lacking isolated evidence. All 50 report
  links resolve, and replay preserves the four primary artifacts byte for byte.
  [Configuration impact report](../results/amd_feedback_10_formal_v1/configuration_impact_report.md)
