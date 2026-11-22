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
- [ ] Verify the planner, benchmark and feedback path, including resumption and legal-space exhaustion.
