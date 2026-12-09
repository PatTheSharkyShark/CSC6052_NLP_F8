# Independent Qwen4 import review

Reviewed the [import specification](../QWEN4_IMPORT_SPEC.md), extracted trusted [reuse guide](reuse/REUSE_GUIDE.md), checked qualification artifacts and inspected the configured Advisor path. This review did not start hardware jobs or modify source code.

| Gate | Status | Evidence |
|---|---|---|
| Q0 | Verified | The preflight hashes match all three expected model parts and trusted runtime checks. The standalone server responds “The capital of France is Paris.” with finish reason stop, 32 prompt tokens and zero cached tokens. The log records 41/41 offload. Actual process maps resolve Qwen4 shared libraries from the pinned build and HIP/HSA from the ROCm 10.2 environment. The executed standalone script verifies its PID is gone after the response. |
| Q1 | Verified | The owned Unix-socket deployment produced a stop-completed V2 response from the exact frozen partial-offload input. Real template count and server usage matched at 25,479 input tokens, with 2,544 completion tokens, zero cached prompt tokens and a 28,671 input limit. The retry-inclusive tokenizer bound was 25,507, below the limit. The resolver rejected one wrong-parent ID and accepted the other proposal. All 41 layers offloaded, the ROCm 10.2 process maps match Q0 and the owned process exited. |
| Q2 | Verified | The 65,536-token slot received an exact frozen 47,856-token prompt and generated 2,515 tokens with stop. It used zero cached prompt tokens, and both proposals validated. The retry-inclusive bound was 47,884 against 61,439. The log and maps show 41/41 offload, expected ROCm 10.2 libraries and normal cleanup. The process exited with no OOM reported. |
| Q3 | Verified | Reviewed all six matched first requests. Actual prompt and payload hashes match, every completion used zero cached tokens and no later repair submission, and each process exited. Both deployments accepted 3 of 5 proposals. The independent rubric documents factual and causal errors. See [matched replay](matched_replay.md). |

The two resolved experiment configurations differ only in experiment identity and Advisor settings. The target benchmark retains its existing ROCm runtime and 32,768/256 context and output configuration. The legal pool remains 1,728 candidates. The Qwen4 Advisor disables inherited Qwen3 YaRN and uses the pinned Qwen4 runtime privately. [Resolved settings](effective_config_diff.json) · [Preflight](preflight.log) · [Trusted model manifest](reuse/upstream-manifest.json) · [Standalone status](standalone/status.log) · [Standalone process maps](standalone/mapped-libraries.txt)

The 64K long-history PID produced 65 memory samples. Maximum observed AMD SMI GTT was 22,534,068,000 B, VRAM was 1,620,000 B, and Linux process RSS/HWM was 12,706,916 KiB. These are separate memory domains and are not summed. Two-second sampling can miss short peaks. The recorded native prefill and generation durations were 54.426 s and 78.355 s. [Memory samples](memory-samples.jsonl) · [Launch receipts](launch_receipts.json)

## Q4 live decision and hardware lineage

Rebuilt the exact fitted F0 and submitted prompt hashes for both live attempts and parsed actual raw responses using `EvidenceParameterReplyV2`. Both launches used the expected Qwen4 artifacts and mapped ROCm 10.2 libraries, offloaded 41/41 layers, completed with stop and exited. The requests used 27,448 and 28,778 input tokens and 2,083 and 1,638 output tokens, with zero cached input tokens. The first request proposed two anchors with wrong-parent evidence and neither was admitted. The second passed two parent-1 mutations. Their resolved evidence includes completed Round 0 benchmark, quality and package-energy run IDs matching the recorded parent. Independently verified all 229 hashes of 30 Round 0 run artifacts on the LLM arm.

The recorded decision time was 13:12:51.077753Z. Both accepted fingerprints match the fixed benchmark fields, parent parameters and exact single-axis mutation. Nine candidates were scheduled by the shared expansion path. The following manifests are completed and non-simulated with start timestamps after the decision.

| Direct mutation | Benchmark | Development quality | Package energy |
|---|---|---|---|
| threads 4 → 8 | `r-f9c0767f290c4561ac6509b3e957bc35` | `r-67f90f1de90b4e4eae279ba5e306514b` | `r-006e16255b204016b1dfe06836ac9ebb` |
| KV cache f16 → q8_0 | `r-d5a6494313ba42aca440916881f540ad` | `r-b8d07e3e03c24a049658444038363662` | `r-4507ca9326094efba2d8495f603cec44` |

The archive root is `results/amd_feedback_12d_qwen4_smoke_v1`. The Advisor described the expected thread and KV effects as hypotheses and specified falsification measures. Verified structured refs provide baseline measurements and do not prove the proposed mechanisms.

Four expansion descendants had completed non-simulated deep profiles with nonempty ROCprof kernel CSVs, verified against manifest artifact paths and timestamps after the Advisor decision. The thread anchor descendants were `r-a1f124a1b1a84a11a2934d2a29ef69cd`, `r-c16b658a88684b5daa657c9f57ee3ef7` and `r-89849f32524b470aa478b9c86c996953`. The KV anchor descendant was `r-951878546a31476f927cd952c40b3e25`. The archived proposals point directly to the corresponding anchor IDs. This verifies Q4 from Qwen4 response to direct measurement and downstream expansion diagnostics.

The Qwen4 arm's `VALIDATED` recommendation selects the directly proposed threads=8 configuration. Independent benchmark run `r-162ea8567f884ce4bc837368450c87d1` measured 118.69 decode TPS. Held-out quality run `r-9a95044fa0c2402f8d7bacd496d43f23` measured 70.0% pass rate. Both are completed, non-simulated confirmations with comparison disabled and later timestamps than the search decision.

## Q4 final confirmation

The full read-only verifier passed after both policies finished. Each policy measured nine shared seeds and nine follow-up candidates. The final archive also contains a real direct diagnostic for each Qwen4 anchor, `r-cdd8a69ecd824f65a67ca1a2005aaab4` for threads and `r-42ab33e3707d4a5e8d20e8bf9adef916` for KV cache, plus all seven expansion diagnostics. Basic independently confirmed at 119.73 TPS and 70.0% held-out pass rate, with receipts `r-f8ef79cfc26345e293d78828ff8050b1` and `r-fc52f1d2d4074313904a37ff0984fd76`. Both arms were validated. Development TPS was 119.75 for Qwen4 and 119.64 for Basic, with 50% pass in both arms. This four-question development smoke validates Q4 integration without establishing a performance advantage.

The exact read-only reproduction is `.venv/bin/python reports/plan12d_qwen4/verify_live.py` from the NLP repository root.
