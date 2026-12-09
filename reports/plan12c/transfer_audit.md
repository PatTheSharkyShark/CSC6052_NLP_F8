# 12c source and transfer audit

The NLP baseline is Git revision `592bbabd23f5ce45d81be6b8136200d0acb89423`. The PPrefetch checkout is `~/workspace/projects/prefetch/PPrefecth` at `b6d708a656f211c8ac3bff95338aa2a2a8d3b4a8` with existing changes. The LR-V2 files below were inspected in that working tree. The commit alone does not recover its untracked sources. Baseline validation recorded [46 passing tests](baseline-tests.log) from `.venv/bin/python -m pytest -q tests`.

## Transfer decisions

| Capability | PPrefetch source and evidence | NLP seam and compatibility decision |
|---|---|---|
| Process CPU PMU | `experiment_harness/server/session_perf.py` verifies server identity, snapshots TIDs and attaches `perf stat --no-inherit -I 200 -p PID` with `{instructions,cycles},{branches,branch-misses},task-clock`. `analysis/native_session.py::_perf_intervals` retains interior bins and minimum running percentage. Closure `process-attributed-cpu.csv` and `NATIVE.md` document measured existing-thread scope and 100% running for retained bins. | Extend `collectors/perf.py` and `analysis/resources.py`. Require the same group, interval/bin identities, scope and sufficient coverage for ratios. LR-V2’s per-event bin totals do not independently prove pairing. Preserve unsupported counts as null and report potential new-thread omissions. Do not import node or worker totals. |
| GPU dispatch durations | `experiment_harness/research_capture.py` uses CSV and ROCpd. `analysis/native_session.py::_rocpd_unions` reads a verified single SQLite dispatch table read-only and merges intervals. Closure `gpu-duration-809.csv` and `gpu-duration-810.csv` record duration distributions. | Extend `analysis/dispatch.py` against the existing rocprof CSV. Compute count, sum, union and explicit linear quantiles per capture/device. LR-V2’s table reader does not handle multiple tables or separate devices. Preserve ambiguous fused kernels and raw row provenance. Do not turn capture union into occupancy. |
| Phase scope | `experiment_harness/analysis/native_session.py::_scope` qualifies fully contained intervals; `verify_rocprof_clock` brackets profiler timestamps with host monotonic time. `native_activity.py` contains provider parsing and optional engine-marker correlation. | Use containment only where clocks and actual boundaries are independently established. Existing NLP native HTTP durations do not give exact absolute GPU prefill/decode windows. Preserve native timing and draft counts with unknown GPU/CPU phase attribution. No PPrefetch engine marker changes transfer. |
| CPU memory, power and copy | Closure `memory-observations.csv`, `phase-package-sensors.csv` and `NATIVE.md` document separate domains and signal limitations. | Continue using NLP’s procfs and independent package energy paths. Explicit copy traffic does not establish physical DRAM traffic, eviction or a KV root cause. Avoid adding process and GPU counters into a physical UMA total. |
| Matched configuration effects | PPrefetch supplies scope and comparison methodology. Its workload, instrumentation and measurements are specific to its own experiments. | Use existing NLP candidate `fingerprint` in `core/planner.py`, `analysis/configuration_impact.py`, and actual current-branch plus shared Round 0 measurements. Prior 287-pair evidence stays offline. No cross-policy or held-out leakage. |
| Advisor integration | PPrefetch has no interchangeable NLP Advisor, so there is no implementation to import. | Existing seams are `explorer/guided.py` and `explorer/local_advisor.py`, with profiling dispatched by `core/scheduler.py`. Preserve Advisor schema, CapabilityGate, ranking and expansion. Archive exact prompt/guide and F0 identities using the current tokenizer and retry path. |

## Input fingerprints

The archived Advisor comparison used four development questions and one speed repeat. Its split, model settings and objective are regression inputs. It is a smoke comparison.

| Artifact | SHA-256 |
|---|---|
| PPrefetch `experiment_harness/server/session_perf.py` (untracked) | `afeb4be6642a361fdd816f31a13c3796a768be1590922d3fb6c561dfba959c08` |
| PPrefetch `experiment_harness/analysis/native_session.py` (untracked) | `1582f7a4df9cad3b0230ced8686460f90a671dffb6a222c392a9dbc9693cba55` |
| PPrefetch `experiment_harness/native_activity.py` (modified) | `50c313d3289a4ef413bd8bbd6a2e017566b3bd90befc24ebc287574de90a5619` |
| PPrefetch `experiment_harness/research_capture.py` (modified) | `0584465a8774b3839a31460e4935aa6db1e23e0cdacb9625ae1f501150cac284` |
| PPrefetch `old2/LRV2_Review_20261208.zip` | `a47368f8dc447ff222fde7db397926cea096bdfc225aee07b5541438aebb36d5` |
| NLP `configs/experiments/feedback_advisor_analysis.yaml` | `c7584cbc2a18ff0f2d274ababb2a95506d896b3a85a75c12b3854803171b7751` |
| NLP `results/amd_feedback_advisor_analysis_v2/comparison.json` | `4347d22ca03b81476377a753d660972cf76a60f3e8d7cdf16faa73558717c0ce` |
| NLP `results/amd_feedback_advisor_analysis_v2/round0_snapshot.json` | `4655d381e2d518490eda24d055e5abb67a9e73e2380426a0221dfd6b27d12d40` |
| NLP previous LLM `advisor_rounds/01.json` | `a53b29ea6bbc30a1613e67e06db120e8f6859f2ed4e42b7221826f3d5cfab9e3` |
| NLP previous LLM `advisor_rounds/02.json` | `a778a2ef6325d35df598e4e8fc1df6fd12235efecab2d412d32991cdb4a027c1` |
| NLP `reports/advisor_analysis/final-replay/round1-replay.json` | `06919bc900a6fe9256f6849f3d3eef818ff34724b6d99fecceb205903aada05d` |

Use the archived LLM Round 1 initial request, the Round 2 long-history initial request, and its retry with exact duplicate or invalid-value context for matched replay. The previous final replay provides a separate interpretation fixture. The 85% GPU activity peak and 1,569,708,032 explicit copy bytes are measured source values. Neither implies that changing offload or KV precision improves the result.

No source code was copied from the donor. The inspected worktree has no root LICENSE file. The implementation reuses the evidence methods while retaining the existing NLP parsers, collector lifecycle and runtime.

The fresh run enabled only paired diagnostic collection and the prompt guide. The pinned model, permitted hardware backend, two anchors, expansion size, development and held-out splits, and weighted objective were checked against the predecessor config. An initial 12c baseline was stopped before a decision to correct the evidence-reference schema. A subsequent stop during the v2 baseline added decision timestamps. The same v2 ID was resumed with the existing retry flag before any policy decision or baseline diagnostics were recorded.
