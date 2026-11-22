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
