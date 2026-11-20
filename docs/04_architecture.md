# 04 — Detailed Architecture & Script Tree

## A. Architectural goal

The design exists to support **Generate → Benchmark → Measure → Compare → Feedback → Recommend**, not to recreate llama.cpp or ROCm profilers. AMD AI Max+ 395 is the *only* required hardware integration for v0.1. `DeviceRunner`, `RuntimeAdapter`, `DatasetProvider`, and `CollectorAdapter` form replaceable boundaries.

![Architecture schematic](../assets/architecture.svg)

[Editable Mermaid diagram](architecture.mmd).

**Detailed data lineage:** [06 · Architecture Data Flow (contracts, sequences, trace outputs and feedback)](06_dataflow.md) · [Full-size schematic](../assets/dataflow_detailed.svg).

## B. Main data path

```mermaid
sequenceDiagram
    participant E as Explorer / Advisor
    participant P as Planner / Runner
    participant W as MLPerf DatasetProvider
    participant R as RuntimeAdapter
    participant T as CollectorAdapter
    participant S as Immutable Store
    participant A as Analyzer / Archive
    E->>P: Proposed RunConfig (schema-validated)
    P->>W: Get pinned task IDs / evaluation split
    W-->>P: TaskSample + references
    P->>R: load(model, candidate)
    P->>R: warmup (not scored)
    P->>T: start telemetry for defined window
    loop for each sample
      P->>R: generate(sample)
      R-->>S: native timing + output/events
    end
    P->>T: stop and export raw traces
    T-->>S: native artifacts + provenance
    P->>S: immutable manifest / RunResult
    S->>A: normalized observations + task scores
    A-->>E: bounded summary + Pareto feedback
    A-->>P: best validated config for latency targets
```

**Mode isolation:** The `benchmark` run provides headline TPS/TTFT; a corresponding `deep_profile` run may collect expensive traces with its own `run_id`, linked via `candidate_id`. Do not silently substitute profiled throughput for the benchmark result.

## C. Logical components

```text
Research Goal
  └─ ExperimentSpec (config matrix + valid dataset + constraints)
       └─ Configuration Explorer
            ├─ Legal-space / Capability Resolver
            ├─ Search policy (grid / Optuna)
            └─ Optional local Qwen3-8B Advisor
                 └─ Candidate RunSpec
                      └─ Runner
                           ├─ MLPerf DatasetProvider (Mobile / Edge)
                           ├─ RuntimeAdapter (llama.cpp first)
                           ├─ MeasurementProvider (native timings)
                           └─ CollectorAdapter (AMD SMI / rocprofv3 / perf)
                                └─ Immutable Artifact Store
                                     └─ Quality + Metric Analyzer
                                          └─ Candidate Archive (Pareto)
                                               ├─ Trade-off Table
                                               ├─ Latency-target Recommender
                                               └─ Bounded feedback → Explorer
```

## D. Planned source / script tree

```text
edge-llm-bench/
├── README.md
├── pyproject.toml                      # installable CLI and dependencies
├── configs/
│   ├── amd_main.yaml                  # first full experiment spec
│   └── mlperf_derived_50.yaml         # 50-task manifest, not raw dataset
├── docs/
│   ├── 01_selection.md
│   ├── 02_matrices.md
│   ├── 03_function_blocks.md
│   ├── 04_architecture.md
│   ├── 05_start_plan.md
│   └── architecture.mmd
├── assets/architecture.svg
├── src/edgellm/
│   ├── cli.py                          # bench probe|plan|run|compare|recommend
│   ├── core/
│   │   ├── schema.py                  # ExperimentSpec, RunSpec, records
│   │   ├── registry.py                # plugin lookup
│   │   ├── planner.py                 # legal candidate expansion
│   │   ├── runner.py                  # lifecycle + isolation
│   │   └── capability.py              # support checks
│   ├── datasets/
│   │   ├── base.py
│   │   ├── mlperf_mobile.py           # TinyMMLU + IFEval
│   │   ├── mlperf_edge.py             # CNN/DailyMail + BFCL
│   │   ├── composite_50.py           # fixed manifest from upstream IDs
│   │   └── synthetic.py              # controlled length/token workload
│   ├── runtimes/
│   │   ├── base.py
│   │   ├── llamacpp.py               # llama-server, llama-bench
│   │   └── [mnn.py | mlx.py]          # future, optional
│   ├── collectors/
│   │   ├── base.py
│   │   ├── native_timing.py
│   │   ├── amdsmi.py
│   │   ├── rocprofv3.py
│   │   └── [perf.py | intel.py | macos.py]  # optional
│   ├── eval/
│   │   ├── tinymmlu.py
│   │   ├── ifeval.py
│   │   ├── summarization.py
│   │   └── bfcl.py
│   ├── analysis/
│   │   ├── normalize.py
│   │   ├── metrics.py
│   │   ├── compare.py
│   │   ├── pareto.py
│   │   └── recommend.py
│   ├── explorer/
│   │   ├── search.py                  # bounded finite search / Optuna
│   │   └── local_advisor.py           # optional local JSON recommender
│   └── storage/
│       ├── artifacts.py              # immutable raw files
│       └── index.py                  # local SQLite/Parquet index
├── scripts/
│   ├── probe_amd.sh
│   ├── fetch_mlperf_sources.sh        # pinned upstream refs, no rebundling
│   └── verify_reproducibility.py
├── tests/
│   ├── test_contracts.py
│   ├── test_mock_runtime.py
│   ├── test_mlperf_adapters.py
│   └── test_recommender.py
└── results/                            # gitignored
```

Files under `src/` and `scripts/` are **planned implementation names**. This release contains documentation, example configs, and diagrams; it does not claim these files are implemented.

## E. Input and output conventions

```text
INPUT
  ExperimentSpec YAML
  ├─ model artifacts: immutable file(s) + SHA256
  ├─ dataset manifest: upstream repo/revision, licensed local source,
  │                     fixed sampled IDs, preprocessing + evaluator version
  ├─ runtime capability map
  └─ target constraints + search budget

OUTPUT
  results/<experiment_id>/
  ├─ experiment.yaml
  ├─ runs/<run_id>/
  │  ├─ manifest.json       # hardware, software, model, dataset fingerprints
  │  ├─ events.jsonl        # run/sample lifecycle, timing source
  │  ├─ outputs.jsonl       # generated text, task IDs, token counts
  │  ├─ metrics.json        # normalized, with units and missing reasons
  │  ├─ evaluation.jsonl    # task-native quality scores
  │  └─ traces/             # native ROCpd / AMD SMI / perf / logs
  └─ analysis/
     ├─ tradeoffs.csv
     ├─ pareto.parquet
     ├─ recommendations.json
     ├─ optimization_guide.md
     └─ figures/
```

**IDs:** `experiment_id` groups a study; `candidate_id` is a normalized configuration hash; `run_id` identifies one measured attempt; `sample_id` is stable upstream provenance. Same candidate can have multiple repetitions or measurement profiles.

## F. Implementation standards

- Python 3.11+ core; YAML + Pydantic configuration; JSONL immutable events; Parquet for analysis; pytest contract tests; Matplotlib for figures.
- External tools may be invoked via subprocess and write native output, independently of runtime Python bindings. The Runner owns time windows and cleanup.
- Use a single-stream workload for initial MLPerf-derived comparability; no hidden concurrency or shared Advisor GPU load during timed runs.
- Each metric has `value`, `unit`, `domain`, `source`, `scope`, and quality/availability flag. Never equate GPU power to total-device energy.
- Local LLM Advisor sees compressed results, not raw massive traces; only validated structured proposals enter the queue. Final ranking uses measured values.
- Search budget, seed, dataset splits and run ordering are saved; `UNSUPPORTED`, `FAILED`, `INVALID`, `COMPLETED` remain distinct.
- Experiment comparability is checked by partition key before ranking. No automatic kernel patch or RSI code path exists.
