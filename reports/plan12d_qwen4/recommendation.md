# Qwen4 deployment recommendation

Keep Qwen3 as the default Advisor. Select Qwen4 only through `configs/experiments/feedback_12d_qwen4_smoke.yaml` or a reviewed derivative. This is a qualified runtime import and a bounded integration test. The existing Qwen3 smoke and formal configurations remain selectable.

## Qualification evidence

| Gate | Evidence |
|---|---|
| Q0 | The exact standalone launch matched the supplied runtime and all three shard hashes, answered with a normal stop, offloaded 41/41 layers and exited. |
| Q1 | Qwen4's owned Unix socket served the real V2 contract at a 32K slot size. The exact 25,479-token partial-offload prompt returned 2,544 output tokens and one accepted experimental proposal. A wrong-parent reference was rejected. |
| Q2 | The real 64K session processed 47,856 input tokens and returned a complete 2,515-token structured response with two valid proposals. The process exited normally. |
| Q3 | Qwen3 and Qwen4 both accepted 3/5 proposals across identical first-prompt bytes. The independent rubric was 10/21 for Qwen3 and 13/21 for Qwen4. Qwen4 was slower in all three cases and each Qwen4 response contained a material factual error. |
| Q4 | The live Qwen4 policy produced two accepted V2 anchors, `threads=8` and `kv_cache_precision=q8_0`. Both completed clean ROCm benchmarks and separate diagnostics on the unchanged benchmark executable. The threads anchor also completed independent speed and held-out quality confirmation. |

The 64K Qwen4 process mapped the pinned build and ROCm 10.2 libraries. For that PID the maximum observed AMD SMI GTT value was 22,534,068,000 B and VRAM was 1,620,000 B. Linux reported a process RSS high-water value of 12,706,916 KiB. These are separate memory domains and sampling does not establish an instantaneous GPU peak. Benchmark runs retain their pinned executable and separate ROCm environment. No benchmark configuration, dataset, ranking weights or search space was changed.

[Artifact manifest](artifact_manifest.json) · [Independent qualification](independent-review.md) · [Paired replay](matched_replay.md) · [Reproduction](reproduce.sh)

## Bounded live results

Both policies evaluated 18 configurations, using the same nine seeds and nine follow-ups each. Qwen4 accepted 2/4 direct proposals; Basic accepted 2/2. The development selections measured 119.75 TPS for Qwen4 and 119.64 TPS for Basic, with 50% pass rate on both. Independent confirmation measured 118.69 and 119.73 TPS respectively, with 70% held-out pass rate on both. A four-question, one-repeat smoke does not establish a performance advantage.

[Full comparison](../../results/amd_feedback_12d_qwen4_smoke_v1/comparison.md) · [Q4 verifier and run IDs](live_verifier.log) · [Firefox verification](browser.log) · [Full regression](tests.log)
