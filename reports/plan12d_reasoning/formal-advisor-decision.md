# 12d-B formal Advisor selection

Use Qwen4 Thinking for the formal comparison at 65,536 context, 8,192 output and a 2,048-token reasoning budget. The change applies to the formal experiment YAML. The Qwen3 fallback configuration remains available.

On the same three frozen F0 inputs, the independent rubric scores were Qwen3 10/21, Qwen4 with reasoning disabled 13/21 and Qwen4 Thinking 16/21. Accepted proposals were 3/5, 3/5 and 4/4. Thinking proposed new legal configurations on all three cases, including the retry snapshot, and tied the proposed changes to clearer validation criteria. All three answers completed. Total decision time was 465.13 s compared with 259.13 s for Qwen3 and 320.40 s for Qwen4 with reasoning disabled.

The reviewer recommended the conservative Qwen3 default. For this specific experiment, the selection prioritizes useful, testable proposals within two feedback rounds and accepts the observed decision overhead. The replay used three inputs and also changed the completion budget, so it cannot isolate a thinking effect or establish general superiority. Reasoning replies still made unsupported noise and causal claims. The long-history answer omitted TTFT from its description of ranking and wrongly ruled out some unmeasured alternatives. The Analyzer and CapabilityGate remain authoritative. The smoke measured both accepted thinking anchors on hardware, but does not establish that Thinking beats Basic or Qwen3 in workload performance.

[Independent rubric](independent-semantics.md) · [Formal YAML](../../configs/experiments/feedback_12d_final_formal.yaml) · [Resolved preflight](formal-validation.log)

The formal run has not been started.
