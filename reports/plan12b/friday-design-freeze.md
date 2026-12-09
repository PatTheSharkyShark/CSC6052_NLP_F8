# Proposed Friday Design Freeze

Freeze the verified experiment configuration and evidence interfaces for the final experiment. The selector retains pass rate, TPOT, TTFT and energy weights of 70/15/5/10 and the existing quality and latency constraints. Use one shared Round 0 archive and independent branch histories. The verified comparison caps search at two rounds, two anchors per round and nine expanded candidates per round.

## Verified behavior

Both policies evaluated 27 configurations including the nine seeds. Both retained the initial winner at 119.80 development TPS, 50% development pass rate and 58.062 weighted score. Held-out pass rate was 70% for both. Independent measurements were 118.99 TPS for LLM and 119.61 TPS for Basic. The four-item development sample and single measurement repeat support launch readiness and pipeline checking. They give limited evidence of policy effectiveness.

The existing runner, profiler, archive, CapabilityGate and expansion path were reused. The Advisor now receives evidence projected from registered raw captures. The browser displays the evidence and original reply. The scheduler picks partial offload for one existing baseline diagnostic slot when needed. The retry prompt identifies already measured parameter changes and rejected proposals. The first experiment remains available as evidence of the duplicate-proposal failure.

## Interpretation limits

Kernel durations are capture-local, CPU counters are attached-server-process observations, and RSS/PSS are post-request snapshots. Native request prefill/decode and draft token counts are available. GPU prefill/decode phase attribution, target verification and rollback timing remain unavailable with these clocks and interfaces. The 287 archive comparisons describe matched single-axis associations. Their range and sample count belong with each reported delta.

The Advisor cited measured kernel duration and made a directional mistake about changing q8_0 KV to f16. Keep its conclusions verbatim in the archive, and use measured outcomes for claims. The observed completion and valid-proposal rates apply to this bounded experiment.
