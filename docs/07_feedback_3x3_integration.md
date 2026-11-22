# 07 — Local Feedback Loop Integration: 3×3 Matrix, Trace Matrix & Data Sequence

> **Status:** implementation guide; examples are design values, not measured results.  
> **Parents:** [04 — Architecture](04_architecture.md) · [06 — Data Flow](06_dataflow.md) · [03 — Interface Contracts](03_function_blocks.md).  
> **Primary platform:** AMD Ryzen AI Max+ 395 (Linux). **Scope:** configuration selection only; **no kernel patching, RSI or multi-agent orchestration**.  
> **Rule:** **Generate → Benchmark → Measure → Compare → Feedback → Recommend**; existing Core and `G0/G1/C0/C1/W0/W1/X0–X3/T1/T2/A0–A4/F0` contracts remain authoritative.

## 1. Integration target and invariants

### Run the implemented experiment

Use [the executable configuration](../configs/experiments/feedback_3x3.yaml)
and [the pinned quality manifest](../configs/mlperf_derived_50.yaml). The
experiment uses the checked-in 512-token speed prompt, a 128-token output
budget and a separate 39-text-item development pass. The planned vision item
remains in the manifest with an explicit availability reason. The 10 held-out
tasks are loaded for finalist confirmation.

Build the same upstream checkout with optimized ROCm and Vulkan. The build
requires Vulkan development headers, `glslc`, and SPIR-V headers.

```bash
F8_LLAMA_VULKAN=1 bash scripts/build_llamacpp.sh
bench probe --device amd --config configs/experiments/feedback_3x3.yaml
bench run configs/experiments/feedback_3x3.yaml
bench compare results/amd_feedback_3x3_v4
bench recommend results/amd_feedback_3x3_v4
```

For split SDKs the script accepts the same HIP overrides as the 2×2 build,
plus `F8_VULKAN_PREFIX`, `Vulkan_INCLUDE_DIR`, `Vulkan_LIBRARY`, and
`Vulkan_GLSLC_EXECUTABLE`. Run manifests capture cold-start policy and temperature
evidence, and record whether the Advisor is active for the run. The Advisor
uses the local Qwen3-30B-A3B Q4 artifact and shuts down before timed work.

The IQ2_XS artifact is generated with pinned upstream `llama-imatrix` and
`llama-quantize` from the same Unsloth BF16 GGUF lineage as Q4/Q8. Calibration
used 16 512-token chunks made from TinyMMLU's development-file questions and
choices. Evaluation uses the separate TinyMMLU test file.

| Input | SHA-256 |
|---|---|
| Unsloth BF16 GGUF | `dc11be2ca4519954a3e4b013ef59497b5522209987d67891851113eda89619f1` |
| Calibration text | `b924cd13d0b521d94afa5476e9953d734343999116a05e733d9d202a2ec82fb0` |
| Importance matrix | `7f903d4c1901bc19fc78d816be4b151ec5892f545bd0913749cc3d32f1a19238` |
| IQ2_XS GGUF | `0daeee571ef8cd8911bb1c8645483ec6f7afffd22b7d47095b33d8ba1439412f` |

Read `analysis/configuration_map.md`, `analysis/configuration_map.json`, `analysis/tradeoffs.csv`,
`analysis/recommendations.json`, and `analysis/optimization_guide.md`.
The bounded prompts, model decisions, and fallback reasons are in
`advisor_rounds/`. Read `analysis/feedback_stop.json` for each round's winner,
winning streak, and the exit reason. In each feedback round, the runner finishes
the new configurations' untraced speed and development quality measurements
first. With `search.settings.trace_followups: true`, each candidate with valid
measurements then runs the separate `deep_profile` repetitions. The next F0
includes the previous batch's diagnostic summaries and run IDs, even when a
candidate is outside the new options' parent set. F0 also includes cumulative
`test_history` rows for every baseline and follow-up candidate reached so far,
ordered by round, with speed, overall and per-task pass rates, and one compact
diagnostic signal per backend. F0 gives the most recent batch detailed trace
summaries and evidence IDs. Each compact row uses the status and cell indexes
listed in F0 and knob indexes from `allowed_axes`. Divide metric values by their
`metric_divisors`. The option limit applies to proposals, while older test rows
stay in the prompt when they fit. Before generation, the Advisor checks the
loaded server's context window and counts the actual chat input tokens, reserving
512 tokens for generation at the default settings. If the prompt exceeds the
budget, it drops older detail first, then removes the oldest history rows until
the latest batch and its detailed trace fit. Each round records the token count,
limit, and number of omitted rows in `prompt_budget`. The archive retains the
complete history and raw traces under their original run IDs.

Set `search.settings.stable_winner_rounds` to change the threshold (default 3).
The streak counts completed feedback rounds with new usable evidence, starting
at one when a different feasible configuration wins. The initial grid does
not count. A round without a feasible winner or without any completed new
candidate clears the streak. The current configuration has no total round or
candidate cap. Search can also end when no legal new candidates or proposals remain.
Use a new `experiment_id` when changing the threshold for a pinned experiment.

### Design invariants

The basic framework is assumed working. This phase adds **`explorer/local_advisor.py` + `explorer/search.py`** and the bounded `F0 → C0` feedback connection. Do **not** add another Runner, Archive, Result Store, or feedback-specific service.

1. A fixed **3×3 initial map** means **three execution backends × three quantization formats** of the *same* pinned test model; it is **not** nine independent models. Every cell carries a measured **dataset pass rate** as a quality dimension, not an input axis.
2. Within each cell, multiple candidate knob settings are allowed. A cell contains **all tested candidates**, with a selected valid elite and optional nondominated alternatives; no MAP-Elites implementation is required.
3. **No-trace** benchmark measurements alone determine headline TPS/TTFT. **Repeated partial traces** support diagnosis and proposal ranking, never replace uninstrumented speed.
4. SUT (test model) and the local advisor must not compete for the timed GPU/CPU resources; stop/unload advisor on a single device or run it on another host.
5. The Advisor proposes *legal* parameter configurations; `CapabilityGate` validates. `Analyzer/Recommender` selects winners deterministically from verified measurements.

### 1.1 Whole system, including both feedback paths

![3×3 feedback architecture schematic](./feedback_3x3_schematic.svg)

[Mermaid source](feedback_3x3_schematic.mmd) · [Sequence source](feedback_3x3_sequence.mmd).

```mermaid
flowchart TB
  subgraph G["G0/G1 — GOALS & INPUTS"]
    GOAL["Latency target · quality floor · winner stability"]
    MATRIX["3×3 map: Backend × Quantization\n+ fixed model / context / decoding"]
    W0["W0 MLPerf-derived dataset manifest\nTask IDs · scorer · split · hash"]
  end
  subgraph EX["GENERATE"]
    POLICY["SearchPolicy\nGrid seed / Optuna optional"]
    ADVISOR["Local LLM Advisor\nF0 → C0 only"]
    GATE["CapabilityGate + Planner\nC0 → C1 RunSpec"]
  end
  subgraph RUN["BENCHMARK & MEASURE — Existing Runner"]
    DATASET["DatasetProvider\nW0 → W1 TaskSample"]
    EXEC["RuntimeAdapter (llama.cpp)\nX0 → X1 outputs + X2 native timing"]
    B0["benchmark: NO external trace\n5 repetitions per candidate"]
    Q0["quality: fixed MLPerf-derived tasks\nper-task pass/fail"]
    T0["diagnostic: repeated partial trace\nselected candidates only"]
    TOOLS["CollectorAdapters\nAMD SMI · rocprofv3 · perf"]
  end
  subgraph S["STORE & ANALYZE — No changes to Core"]
    RAW["Immutable Store\nX1/X2/X3 + A1 + T1/T2\nseparate run_id, same candidate_id"]
    NORMAL["A0 Normalizer / Validator"]
    METRIC["A1 TaskScore + A2 TrialSummary\nbenchmark speed + dataset pass rate"]
    ARCH["A3 3×3 Archive\nvalidity / elite / Pareto"]
    FB["F0 FeedbackSummary\nshort evidence + allowed knobs"]
    REC["A4 Recommendations\ntrade-off table · latency targets"]
  end
  GOAL --> POLICY
  MATRIX --> POLICY
  W0 --> DATASET
  POLICY -->|"C0 candidate"| GATE
  ADVISOR -->|"C0 proposed knobs"| GATE
  GATE -->|"C1 run plan"| B0
  GATE --> Q0
  GATE -.->|"selected diagnostic runs"| T0
  DATASET --> Q0
  B0 --> EXEC
  Q0 --> EXEC
  T0 --> TOOLS
  T0 --> EXEC
  EXEC --> RAW
  TOOLS --> RAW
  B0 --> RAW
  Q0 --> RAW
  RAW --> NORMAL --> METRIC --> ARCH
  ARCH --> REC
  ARCH --> FB
  FB --> ADVISOR
  FB --> POLICY
```

## 2. Input configuration matrix: 3×3, with dataset pass rate

### 2.1 Fixed controls (prevent confounded comparisons)

| Field | Initial value / protocol | Ownership |
|---|---|---|
| `device_id` | `amd_ai_max_395_linux`; freeze driver, power policy, thermal starting rule | `G1` / `X3` |
| `sut_model` | Qwen3.5-2B, pinned revision, tokenizer/template and per-quant artifact SHA256 | `G1` / `X3` |
| `runtime` | `llamacpp` initially (other runtimes through existing plugin boundary) | `C0` |
| `backend` | **CPU / ROCm / Vulkan** (Vulkan only when installed and validated) | `C0` |
| `quantization` | **Q8_0 / Q4_K_M / IQ2_XS** (the last is a specific ~2-bit family, not generic interchangeable Q2) | `C0` |
| `context_capacity_tokens` | 4096, fixed | `C0` |
| `actual_input_tokens_target` | 512, for controlled speed tests; record observed tokenizer count | `X0/X2` |
| `output_max_tokens` | 128, controlled speed test; actual generated tokens recorded | `X0/X1` |
| `decoding` | `standard`, deterministic generation policy; no speculative decoding yet | `C0` |
| `dataset` | pinned `mlperf_derived_50` task IDs, split, instructions, scoring versions and hash | `W0` |
| `quality evaluation` | pass-rate computed **per task and category**; evaluator-specific pass criteria frozen *before* search | `A1` |
| `search stop` | initial grid of 9 planned cells, followed by up to 2 new configurations per round until the same feasible winner persists for 3 rounds or options are exhausted | `G1` |

> 3×3 is **planned**, not guaranteed 9 supported cells. `CapabilityGate` emits `UNSUPPORTED` rather than silently switching backend, quantizer, or weights. In particular Vulkan/ROCm support of `IQ2_XS` must be probed on the actual build.

### 2.2 The map: per-cell result payload, not a pre-filled leaderboard

Every cell stores `{best_candidate_id, benchmark_median_tps, ttft_p50_ms, overall_pass_rate, pass_rates_by_task, trace_evidence_refs, support_status}`.

| Backend / Quant | Q8_0 | Q4_K_M | IQ2_XS |
|---|---|---|---|
| **CPU** | `C01` · TPS / Pass / Trace | `C02` · TPS / Pass / Trace | `C03` · TPS / Pass / Trace |
| **ROCm** | `C04` · TPS / Pass / Trace | `C05` · TPS / Pass / Trace | `C06` · TPS / Pass / Trace |
| **Vulkan** | `C07` · TPS / Pass / Trace | `C08` · TPS / Pass / Trace | `C09` · TPS / Pass / Trace |

`TPS`, `Pass`, `Trace` are **output fields**, initially `null / PENDING`, never fictional measurements. After the first nine cells, the Advisor may propose knob changes *inside a cell* (e.g. `threads`, `batch`, `ubatch`, flash attention), producing `C10+`. The 3×3 map then shows the validated elite per cell; the full history remains in Archive.

### 2.3 Dataset pass rate: definition and input policy

For each eligible `TaskSample`, evaluator returns `A1.TaskScore` with `pass ∈ {true,false}` and an additional task-native numeric score where applicable.

\[
\text{pass\_rate}_{category}=\frac{\#\text{passed eligible tasks}}{\#\text{eligible evaluated tasks}}, \qquad
\text{pass\_rate}_{overall}=\frac{\sum\#\text{passed}}{\sum\#\text{eligible}}
\]

**Do not confuse pass rate with execution success rate:** `run_success_rate` is tracked separately. `UNSUPPORTED` image tasks, missing references, and invalid outputs are not silently counted as wrong; report coverage and the reason. Compare overall pass rates **only with identical eligible sample sets and scoring versions**.

| Source (existing `W0`) | Fixed count | Native score | Pass predicate (registered/frozen before search) |
|---|---:|---|---|
| MLPerf Mobile TinyMMLU-derived | 20 | multiple-choice correctness | answer matches reference under pinned parser |
| MLPerf Edge CNN/DailyMail-derived | 15 | ROUGE-L / reference metrics | **explicit, pre-registered** task-level rubric or threshold; don't invent a threshold after seeing outputs |
| MLPerf Edge BFCL-derived | 10 | tool name + structured argument match | exact structured correctness under versioned evaluator |
| MLPerf Mobile IFEval-derived | 4 | instruction checks | all required checks pass under versioned evaluator |
| Supplementary image | 1 | declared image rubric | assess only when SUT/runtime supports image; otherwise separate coverage and exclude from comparable text denominator |

The 50-item set is **MLPerf-derived**, not an official MLPerf submission. **Freeze the split before searching:** e.g. 40 `development` IDs (16 TinyMMLU, 12 CNN/DM, 8 BFCL, 3 IFEval, 1 supplementary image) and 10 `held_out` IDs (4 TinyMMLU, 3 CNN/DM, 2 BFCL, 1 IFEval). The 3×3 **search map displays development pass rates**; only finalist confirmation reads held-out references and yields final hold-out pass rates. If vision is unsupported, the comparable development denominator is 39, held-out is 10, and vision coverage is reported separately. Never merge development and held-out scores without labeling the partition. No reference answers or held-out samples enter `F0`.

**Quality gate** (example policy, not an observed threshold): `quality_floor_by_task` or `max_quality_drop_vs_baseline_pp` is set in `G0` before experiments; if a category cannot be scored reliably, mark its pass rate `UNAVAILABLE` and exclude it from aggregate pass-rate selection. Preserve full task-native scores in `evaluation.jsonl`.

### 2.4 Input G1 example (`../docs/feedback_3x3.yaml`)

```yaml
schema_version: '1.0'
experiment:
  id: amd_feedback_3x3_v1
  device_id: amd_ai_max_395_linux
model:
  id: Qwen/Qwen3.5-2B
  revision: PIN_ON_DOWNLOAD
  quant_artifacts:
    Q8_0: models/qwen3.5-2b-q8_0.gguf
    Q4_K_M: models/qwen3.5-2b-q4_k_m.gguf
    IQ2_XS: models/qwen3.5-2b-iq2_xs.gguf
matrix:
  runtime: [llamacpp]
  backend: [cpu, rocm, vulkan]
  quantization: [Q8_0, Q4_K_M, IQ2_XS]
fixed:
  context_capacity_tokens: 4096
  decoding: standard
  actual_input_tokens_target: 512
  output_max_tokens: 128
  sampling: {temperature: 0}
workload:
  provider: mlperf_derived
  manifest: configs/mlperf_derived_50.yaml
  search_split: development
  final_split: held_out
quality:
  report: [overall_pass_rate, pass_rates_by_task, eligible_count, coverage]
  gates: {quality_floor_by_task: {}, max_quality_drop_vs_baseline_pp: 5} # illustrative policy; lock pre-search
measurement:
  benchmark: {warmups: 2, repetitions: 5, external_tracing: false}
  quality: {repetitions: 1, external_tracing: false}
  diagnostic:
    enabled: true
    repeats_per_selected_candidate: 3
    select: [baseline, best_feasible, anomaly]
    traces: [runtime_summary, amdsmi, rocprofv3_if_rocm, perf_if_needed]
search:
  strategy: grid_then_local_advisor
  stable_winner_rounds: 3
  trace_followups: true
  round_size: 2
  allowed_runtime_knobs: [threads, batch_size, ubatch_size, flash_attention]
  stop_when_no_legal_novel_candidates: true
recommendation:
  latency_targets_ms: [500, 1000, 2000] # illustrative; calibrate from baseline
  primary_metric: decode_tps
  require_quality_gate: true
```

The above is a **design-side configuration example**, not a claim that all existing CLI parsers already accept it. New fields must be validated against the existing versioned `ExperimentSpec`; do not bypass `core/schema.py` or inject ad hoc kwargs into Runner.

## 3. Output trace matrix: no-trace ranking versus repeated partial traces

### 3.1 Three separate run profiles, same `candidate_id`

| Profile | Coverage | Repeats | Allowed tools | Produced data | Used for selection? |
|---|---|---:|---|---|---|
| **`benchmark`** | **All supported 3×3 cells, and every new candidate** | **5 measured**, plus 2 warmups | `llama-bench`, runtime-native timing; no `rocprofv3`, no `perf`, no GPU polling | `X1/X2/X3` → `A0/A2` speed, TTFT where natively observable | **YES: primary TPS / TTFT** |
| **`quality`** | Same eligible MLPerf-derived tasks for every candidate | 1 complete pass (retest finalists) | `llama-server` + pinned `DatasetProvider/TaskEvaluator`; **no external profiler** | `X1`, `A1` pass/fail, pass rate + coverage | **YES: quality gate** |
| **`deep_profile`** | Selected baseline/best/anomalous candidates and each successfully measured follow-up, same fixed diagnostic input | **3 independent repetitions** per selected candidate | `rocprofv3` on ROCm; `perf` for CPU; AMD SMI telemetry where available | `T1/T2` raw trace + selected derived diagnostic features | **NO: explanatory feedback only** |

Optional dedicated `telemetry` profile for low-rate power, memory, and thermal; on profiled runs the profiling overhead must be recorded. A dedicated **10-minute sustained** test remains a separate E5 suite, not part of every feedback iteration.

Important: `llama-bench` alone does **not** produce real-user **TTFT**. The `benchmark` profile should obtain genuine TTFT separately from uninstrumented `llama-server` streaming/native token events if a latency constraint requires it. Do not relabel `pp/tg` throughput as TTFT.

### 3.2 Signal-to-tool tracing matrix

| Signal (unit) | Data contract | Required collector/source | Profile | Sample cadence / repeat | Use | Caveat |
|---|---|---|---|---|---|---|
| Decode TPS (`tokens/s`) | `X2 → A0/A2` | `llama-bench` native `tg` | benchmark | 5 independent repeats | **ranking** | no external trace; keep native token count and timing |
| Prefill TPS (`tokens/s`) | `X2 → A0/A2` | `llama-bench` native `pp` | benchmark | 5 repeats | **ranking / context analysis** | pp alone not TTFT |
| TTFT (`ms`) | `X2 → A0/A2` | `llama-server` streaming + native timestamps | benchmark | 5 repeats on fixed prompt set | **latency gate** | client chunks may batch tokens; retain timing method |
| Dataset pass rate (`%`) | `X1/W1 → A1 → A2` | TaskEvaluator (TinyMMLU/IFEval/ROUGE/BFCL) | quality | same pinned set; 1 pass/candidate | **quality gate** | different per-task predicates; report coverage |
| Peak memory (`MiB`) | `T1 → A0` | `psutil`/`/proc` (process RSS) | telemetry | low-rate / defined window | memory gate | process RSS ≠ GPU allocation and may not capture full peak |
| GPU temperature / clock / utilization | `T1 → A0` | AMD SMI | telemetry / deep_profile | start at ~1 s intervals | stability evidence | sensor/driver dependent |
| GPU power (`W`), energy (`J`) | `T1 → A0` | AMD SMI or available platform power counter | telemetry | repeated dedicated window | **conditional energy** | GPU/CPU power domain ≠ total-device energy |
| HIP/HSA API duration & calls | `T2 → A0` | `rocprofv3` HIP/HSA trace | deep_profile ROCm | 3 repeats for selected candidates | Advisor bottleneck hint | correlated calls may overlap, not additive |
| GPU kernel duration/count/idle gaps | `T2 → A0` | `rocprofv3` kernel trace | deep_profile ROCm | 3 repeats | Advisor bottleneck hint | profiled times not headline speed |
| Explicit memory copy count/bytes/time | `T2 → A0` | `rocprofv3` memory-copy trace | deep_profile ROCm | 3 repeats | Advisor memory hint | copy event ≠ all DMA/shared-memory traffic |
| GPU page map/migration | `T2 → A0` | `rocprofv3` KFD traces if supported | optional deep_profile ROCm | 3 repeats if enabled | interpret page movement | absence doesn't prove no traffic |
| CPU cycles / faults / context switches | `T2 → A0` | `perf stat/record` | deep_profile CPU | 3 repeats if selected | CPU-side hint | CPU faults ≠ GPU faults |
| Disk I/O / cache activity | `T2 → A0` | BCC/eBPF tools | anomaly only | separate diagnostic replay | I/O hypothesis | high tracing cost/privilege; not first-round input |

**Trace availability** is part of data. If Vulkan lacks a comparable deep GPU timeline, record `UNAVAILABLE` with source reason; do not switch to ROCm traces from a different candidate. Store native ROCpd/perf files, parse *only* the bounded features needed by Feedback.

### 3.3 Repeated-partial-trace selection rule

After **no-trace speed + quality** finish for all supported cells:

1. **Baseline:** first valid CPU/Q8 candidate (or declared fallback if unavailable).
2. **Best feasible:** best candidate satisfying quality gate and the latency target, **using only no-trace speed**.
3. **Anomaly:** representative unexplained case, e.g. Q4 slower than Q8 on same backend despite lower model size, or large variation/TTFT; optional if no anomaly exists.
4. **Other Pareto elites:** optional, only under spare profiling budget.

Each selection becomes `deep_profile` × **3 separate `run_id`s**, all linked to the source `candidate_id`. Use the **same pinned diagnostic workload** for comparable traces. For `rocprofv3` use a chosen small feature subset (kernel, HIP, memory-copy); do not enable every counter at once. If trace perturbation is unacceptable, disable that feature; **never use trace-run speed for ranking**.

### 3.4 Output artifact and derived data matrix

| RunProfile | Raw artifacts | Derived record | Must join on |
|---|---|---|---|
| benchmark | `events.jsonl`, native benchmark JSONL, `manifest.json` | `A0` metrics → `A2.benchmark_speed` | `candidate_id`, `run_id`, `workload_fingerprint`, `measurement_profile` |
| quality | `outputs.jsonl`, `evaluation.jsonl`, sample manifest | `A1.TaskScore` → `A2.pass_rates_by_task/overall` | `candidate_id`, `sample_id`, `scorer_version`, `split_hash` |
| telemetry | `traces/telemetry/*.jsonl`, collector metadata | `A0` memory/power/thermal with domain | `candidate_id`, `run_id`, `clock/source/domain` |
| deep_profile | `traces/native/*.db`/`*.csv`/`perf.data` + collector metadata | bounded trace summary (evidence IDs + statistic and variance) | `candidate_id`, `run_id`, `tool_version`, `profile_spec_hash` |

**Result policy:** `TrialSummary` stores distributions from uninstrumented runs and a separately labelled diagnostic summary; it must not overwrite speed with trace-derived timings. Trace evidence is `null + reason` until acquired. Benchmark run and profile run share candidate identity, **not** run identity.

## 4. Exact end-to-end feedback sequence

```mermaid
sequenceDiagram
  autonumber
  participant P as Planner+CapabilityGate
  participant D as MLPerf DatasetProvider
  participant R as Existing Runner
  participant K as llama.cpp Adapter
  participant T as CollectorAdapter
  participant S as Immutable Store
  participant A as Normalizer+Evaluator+Archive
  participant F as F0 FeedbackSummary Builder
  participant L as Local LLM Advisor
  participant Q as Deterministic Recommender

  Note over P,L: Round 0: grid initialization: 3 backends × 3 quant formats
  P->>P: Generate C0 proposals; probe capabilities / mark unsupported
  loop Each supported initial C0
    P->>R: C1 RunSpec(profile=benchmark, repeats=5)
    R->>K: warmup + untraced llama-bench / llama-server
    K-->>S: X1/X2 timing, outputs, X3 manifest per run
    P->>R: C1 RunSpec(profile=quality, fixed MLPerf IDs)
    R->>D: W0 manifest / task IDs
    D-->>R: W1 TaskSample (references evaluator-only)
    R->>K: evaluate same task set without external profiler
    K-->>S: X1 model outputs + X3 manifest
    S->>A: X1/X2; W1 references for scoring
    A->>A: A0 benchmark metrics + A1 task pass rate -> A2
  end
  A->>A: Update A3 Archive: valid cells, quality gates, Pareto
  Note over A,T: Repeat partial traces are independent runs (not a speed ranking source)
  A->>P: select baseline / best / anomaly candidates
  loop Selected candidates × 3 repetitions
    P->>R: C1 RunSpec(profile=deep_profile)
    R->>T: start rocprofv3/perf/SMI as supported
    R->>K: fixed diagnostic workload
    K-->>S: X1/X2 diagnostic run output
    T-->>S: T1/T2 native traces + metadata
    S->>A: evidence references, normalized diagnostic features
  end
  A->>F: refresh F0 with bounded repeated-trace hints
  loop Until winner stabilizes or no legal new candidates remain
    F-->>L: F0 measured results + trace summaries + legal options
    L-->>P: C0 CandidateProposal changes + rationale
    P->>P: validate schema, capability, duplicates, per-round limit
    P->>R: C1 new benchmark + quality runs
    R->>K: untraced evaluation
    K-->>S: X1/X2/X3
    S->>A: new A0 + A1
    A->>A: update A2/A3
    loop Each new configuration with verified benchmark and quality × 3 repetitions
      P->>R: C1 RunSpec(profile=deep_profile)
      R->>T: collect supported CPU/GPU trace signals
      T-->>S: T1/T2 native traces + metadata
      S->>A: normalize diagnostic features + evidence IDs
    end
    A->>F: next F0 includes every configuration from this round
  end
  A->>Q: A3 validated results + G0 latency/quality constraints
  Q-->>S: A4 recommendation + evidence IDs; trade-off table
  Note over Q,S: Finalists rechecked on held-out quality set + fresh untraced speed runs
```

**Ordering clarification:** Recommended candidates must be confirmed on held-out quality and fresh untraced performance before a *final* A4 is marked `VALIDATED`; an interim A4 is only `PROVISIONAL`. This does not create a new service: the existing Planner/Runner repeat the same run profile with `split=held_out` and `confirmation=true`.

## 5. Key feedback data payloads (existing contracts, not new APIs)

### 5.1 A2 candidate summary — grouped from independent runs

```json
{
  "schema_version": "1.0", "candidate_id": "c05", "experiment_id": "amd_feedback_3x3_v1",
  "partition": {"device_id": "amd395", "model_revision": "pinned", "dataset_hash": "pinned"},
  "config": {"runtime": "llamacpp", "backend": "rocm", "quantization": "Q4_K_M", "context_capacity_tokens": 4096, "decoding": "standard"},
  "benchmark_speed": {"decode_tps_median": null, "decode_tps_ci95": null, "ttft_p50_ms": null, "repetitions": 5, "run_ids": []},
  "quality": {"split": "development", "overall_pass_rate": null, "pass_rates_by_task": {}, "eligible_count": null, "scorer_hash": "pinned", "split_hash": "pinned", "status": "PENDING"},
  "diagnostics": {"profile_repetitions": 0, "features": [], "evidence_run_ids": [], "status": "NOT_COLLECTED"},
  "status": "PENDING_MEASUREMENT"
}
```

The `benchmark_speed`, `quality`, `diagnostics` blocks are a **proposed structured representation inside the existing `A2 TrialSummary`**. They are not new top-level contracts. Data is only filled after measuring and validating.

### 5.2 F0 FeedbackSummary — only bounded features, no raw logs

```json
{
  "schema_version": "1.0", "experiment_id": "amd_feedback_3x3_v1", "round": 1,
  "objective": {"maximize": "decode_tps", "latency_target_ms": 1000, "quality_gate": "declared_policy"},
  "map": {"axes": ["backend", "quantization"], "cells_supported": [], "cells_unsupported": []},
  "elites": [{"candidate_id": "c05", "backend": "rocm", "quantization": "Q4_K_M", "metrics": {"decode_tps": null, "ttft_ms": null, "overall_pass_rate": null}, "evidence_run_ids": []}],
  "diagnostic_hints": [{"candidate_id": "c05", "signal": "kernel_dispatch_gaps", "value": null, "repeat_count": 0, "evidence_run_ids": [], "availability": "PENDING"}],
  "allowed_axes": {"threads": [4, 8, 12], "batch_size": [256, 512, 1024], "ubatch_size": [128, 256, 512], "flash_attention": [false, true]},
  "previous_round_candidate_ids": [],
  "test_history": {
    "columns": ["round", "status", "cell", "decode_tps", "overall_pass_rate", "trace_repeats", "trace_median"],
    "statuses": ["COMPLETED"], "cells": [["rocm", "Q4_K_M"]],
    "metric_divisors": {"decode_tps": 10, "overall_pass_rate": 1000},
    "trace_signal_by_backend": {"rocm": "kernel_duration_ms"},
    "rows": [[0, 0, 0, 1232, 720, 3, 810]]
  },
  "max_proposals": 2
}
```

`F0` may include only **measured/validated** metrics and available diagnostic evidence. Do not send test references, private files, or held-out answers to the Advisor. `F0` is constructed deterministically from `A2/A3` in existing `analysis/compare.py` / `analysis/pareto.py` and consumed by `explorer/local_advisor.py` and `explorer/search.py`.

### 5.3 C0 CandidateProposal — minimal Advisor output

```json
{
  "schema_version": "1.0", "proposal_id": "p010", "parent_candidate_id": "c05",
  "runtime": "llamacpp", "backend": "rocm", "model_id": "Qwen/Qwen3.5-2B",
  "quantization": "Q4_K_M", "actual_input_tokens_target": 512,
  "context_capacity_tokens": 4096, "decoding": "standard",
  "runtime_options": {"batch_size": 1024, "ubatch_size": 256},
  "reason": "Test another legal batch/ubatch combination; predicted performance is not treated as a measurement"
}
```

The Advisor chooses *what to try*, not *what wins*. `CapabilityGate` rejects invalid options (for example `ubatch_size > batch_size`), duplicates, unavailable backends and proposals exceeding the per-round limit. Never change the test model, scoring rule or held-out split through Advisor output.

### 5.4 A4 Recommendation — ranking evidence only from validated runs

```json
{
  "schema_version": "1.0", "latency_target_ms": 1000,
  "quality_policy": {"type": "fixed_per_task", "evaluator_version": "pinned"},
  "selected_candidate_id": null,
  "status": "NO_FEASIBLE_MEASURED_CANDIDATE",
  "selection_evidence": {"benchmark_run_ids": [], "quality_run_ids": [], "diagnostic_run_ids": []},
  "metric_source": {"decode_tps": "benchmark", "pass_rate": "quality", "diagnostic_features": "deep_profile"}
}
```

A4 statuses include `PROVISIONAL`, `VALIDATED`, and `NO_FEASIBLE_MEASURED_CANDIDATE`. The final recommendation is selected by deterministic constraints; the Local Advisor may create a natural-language guide, but cannot overwrite evidence or scores.

## 6. Module-level implementation checklist (preserve 04/06)

| Existing file | Required incremental work | Must **not** change |
|---|---|---|
| `explorer/search.py` | Seed 3×3 grid, per-round limit, duplicate filter, next-candidate policy | `C0` contract / `Planner` semantics |
| `explorer/local_advisor.py` | JSON-only F0 → C0 adapter; schema-constrained output, timeout/fallback | Runner or selection thresholds |
| `core/capability.py` | Probe CPU/ROCm/Vulkan × GGUF formats and legal knobs | Silent fallback into different backend |
| `core/planner.py` | Expand RunSpecs by `measurement.profile` / repetitions / splits | Run lifecycle or ID hierarchy |
| `runtimes/llamacpp.py` | Native benchmark and task timing, accurate run metadata | Deep trace inside normal speed run |
| `datasets/mlperf_mobile.py`, `datasets/mlperf_edge.py` | Pinned task IDs, normalized `TaskSample`, scorers | Task references exposed to Advisor |
| `eval/*` | Per-task pass/fail predicates, scoring version, coverage | Post-hoc changing accuracy thresholds |
| `collectors/native_timing.py` | No external profiler in benchmark profile | Claim that `llama-bench` pp/tg is TTFT |
| `collectors/amdsmi.py`, `collectors/rocprofv3.py`, `collectors/perf.py` | Trace adapters + artifact refs, three repeats on selected candidates | Collector running during no-trace benchmark |
| `analysis/normalize.py`, `analysis/metrics.py`, `analysis/compare.py` | A0 normalization, per-profile joins, A2 speed+quality+diagnostics | Mixing trace-run TPS with benchmark TPS |
| `analysis/pareto.py`, `analysis/recommend.py` | A3 per-cell elites / Pareto, A4 latency + pass-rate filters | LLM-based winner selection |
| `storage/artifacts.py`, `storage/index.py` | Index `profile`, `repetition`, `candidate_id`, immutable per-run artifacts | Overwriting raw data or changing core hierarchy |

No new core framework classes are necessary. If the current implementation lacks a field, add it **backward-compatibly** to the versioned schema rather than introducing a duplicate data path.

### 6.1 Acceptance tests (minimum)

- **Matrix test:** input 3 backends × 3 quant formats → 9 *planned* candidates; unsupported combinations are explicit with reason; no hidden substitutions.
- **Pass-rate test:** 50 pinned IDs, task-native scoring, reproducible eligible denominator, per-task and overall pass rates; unsupported vision is not silently scored as wrong.
- **No-trace test:** 5 independent repetitions per supported candidate; `measurement.profile=benchmark`; no `rocprofv3`/`perf` process active; median/dispersion from only these run IDs.
- **Trace test:** profile at most 3 representative baseline candidates and each successfully measured follow-up, three repetitions each. Verify that the next F0 references the previous batch's diagnostic run IDs and that trace-derived timing is excluded from ranking.
- **Feedback test:** `A2/A3 → F0 → LocalAdvisor → C0 → CapabilityGate → C1 → Runner → A2/A3`, schema-valid and deduplicated proposals, with convergence and resume checks.
- **Recommendation test:** no suggestion bypasses pass-rate and TTFT gates; finalist re-evaluated on pinned held-out tasks and new untraced benchmark runs.
- **Isolation test:** advisor process inactive during timed SUT runs; manifest records it; trace speed never used for TPS ranking.

## 7. Minimum execution order (existing core already built)

1. **Lock dataset + scoring:** pin W0 sample IDs, scorer versions, quality-gate policy; run quality-only fixture.
2. **Seed the 3×3 map:** expand 9 candidates; probe capabilities and mark unsupported; do not modify core.
3. **Run no-trace baseline:** 5 repeats + warmups on every supported cell, then one full quality pass; compute A2 including pass rates.
4. **Update Archive:** Pareto/elites per grid cell; generate a purely deterministic F0 before connecting the LLM.
5. **Repeat partial profiling:** select baseline, best and anomaly (up to 3), ×3 deep-profile repeats; normalize limited features into A2 and refresh F0.
6. **Connect local Advisor:** bounded JSON F0 → C0, Gate → Planner; test up to 2 candidates per round, then rank measured configurations and update the winner streak.
7. **Final selection:** no-trace confirmation + held-out quality check; export `tradeoffs.csv`, `recommendations.json`, and Advisor's evidence-linked optimization guide.

**Definition of done:** the 3×3 initial table displays each cell's `status / speed / pass rate / diagnostic summary`; a newly proposed candidate flows through the **unchanged** existing Runner; the archive deterministically recommends the best feasible configuration for at least one declared latency target (or explicitly states none exists).
