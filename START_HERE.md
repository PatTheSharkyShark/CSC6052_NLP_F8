# Plan 12c — Start here

**Status: proposed, not implemented.** Target: design freeze by Friday, December 11, 2026. This is a bounded extension to the existing F8 framework, not a new tracing or search system.

Read `12c_coding_plan.md`, `12c_technical_spec.md` and `advisor_prompt_guide.md` in that order. The guide is intended as a versioned static instruction module for the existing Advisor, not as text to blindly concatenate with conflicting instructions.

## Coding Agent work order

1. Audit the current NLP repository and actual PPrefetch LR-V2 implementation. Use the latest live comparison and replay archives as regression fixtures. Record exact source paths, commits, licenses where relevant and existing tests. Preserve all historical archives.
2. Fix the minimum missing L0/L1/L2 evidence and wire it into the actual F0 consumed by the existing Advisor. Reuse collectors and analyzers. Do not add a parallel measurement pipeline.
3. Integrate the versioned prompt guide with the existing output contract, and enforce allowed-axis, fingerprint, branch and evidence-reference checks outside the model.
4. Run matched Advisor replay against the existing prompt using the SAME frozen F0, then verify a fresh bounded live LLM/Basic comparison. Produce the review pack and independent gate audit.

Continue implement → test → inspect real evidence → repair while feasible mandatory gates remain. A passing unit test, generated file, or archive replay alone does not satisfy live acceptance. Time is a ceiling, not a success criterion. Do not redefine mandatory gates; unavailable hardware is explicitly blocked/partial. If a gate cannot be resolved within the timebox, record attempted alternatives and proceed with independent tasks. Stop at the deadline or verified completion, and report the true status.

Keep benchmark model 32K context / 256 output tokens; Advisor 64K (validated YaRN configuration) / 4096 output tokens; two anchors and existing expansion to at most nine measurements per round. Keep weighted scoring as actually configured for this cohort, not a new scoring rule. No kernel modifications, new runtime mechanism, new search algorithm, or full 1,728-candidate traversal. No external historical outcome leakage into a live branch. The guide may not encode observed winners from prior experiments as universal rules.
