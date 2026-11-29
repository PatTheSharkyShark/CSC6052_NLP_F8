# 06 — Detailed Architecture & Data Flow

> **Status:** Design specification and 2×2 integration. **Parent:** [04 · Architecture & Script Tree](04_architecture.md).
>
> **Platform v0.1:** AMD Ryzen AI Max+ 395. Other devices use the same contracts through replaceable adapters.  
> **Core loop:** **Generate → Benchmark → Measure → Compare → Feedback → Recommend**. No kernel patching or RSI.

## 1. Complete schematic: components **and data carried by each connection**

![Detailed data-flow schematic](./dataflow_detailed.svg)

[Full-size SVG](./dataflow_detailed.svg)

**Diagram legend:** `G*` = intent/config; `C*` = proposed/validated candidates; `W*` = workload; `X*` = execution; `T*` = measurements; `A*` = analyzed results; `F*` = feedback. The IDs are *logical data contracts*, not additional services.

### Mermaid overview (GitHub-native)

```mermaid
flowchart LR
    subgraph INPUT["GOAL / INPUT"]
      GOAL["G0 GoalSpec<br/>latency, quality, memory, energy"]
      EXP["G1 ExperimentSpec<br/>model, axes, budget, splits"]
      ML["W0 MLPerf-derived manifest<br/>upstream refs, IDs, hash"]
    end
    subgraph EXPLORE["GENERATE"]
      ADV["Local Advisor (optional)<br/>bounded candidate proposals"]
      SEARCH["SearchPolicy<br/>grid / Optuna"]
      GATE["Capability & policy gate"]
      PLAN["Planner<br/>C1 RunSpec + run_id"]
    end
    subgraph EXECUTE["BENCHMARK / MEASURE"]
      DS["DatasetProvider<br/>W1 TaskSample + reference"]
      RUN["Runner<br/>load / warmup / timed run"]
      RT["RuntimeAdapter<br/>llama-bench / llama-server"]
      MON["CollectorAdapter<br/>AMD SMI / perf / rocprofv3"]
    end
    subgraph STORE["RAW EVIDENCE (IMMUTABLE)"]
      RAW["X1 output + X2 token/timing events<br/>T1 telemetry + T2 native traces<br/>X3 manifest + source fingerprints"]
    end
    subgraph ANALYZE["COMPARE / FEEDBACK / RECOMMEND"]
      NORM["Normalizer + Validator<br/>A0 comparable observations"]
      EVAL["TaskEvaluator<br/>A1 task scores"]
      MET["MetricAnalyzer<br/>A2 latency / TPS / RAM / energy"]
      ARC["Pareto Archive<br/>A3 trial history + feasible set"]
      REC["Recommender<br/>A4 config per latency target"]
      FEED["Advisor summary<br/>F0 bounded evidence"]
      OUT["Trade-off table / recommendations<br/>measurement script / guide"]
    end
    GOAL --> ADV
    GOAL --> SEARCH
    EXP --> SEARCH
    ADV -->|C0 proposal| GATE
    SEARCH -->|C0 candidate| GATE
    GATE -->|C0 valid config| PLAN
    PLAN -->|C1 RunSpec| RUN
    ML -->|W0 task IDs| DS
    DS -->|W1 samples| RUN
    RUN --> RT
    RUN --> MON
    RT -->|X1 outputs, X2 events| RAW
    MON -->|T1 traces, T2 logs| RAW
    RUN -->|X3 manifest| RAW
    RAW --> NORM
    NORM --> EVAL
    NORM --> MET
    EVAL -->|A1| ARC
    MET -->|A2| ARC
    ARC -->|A3| REC
    ARC -->|F0 history| FEED
    FEED --> ADV
    REC --> OUT
    ARC --> OUT
```

**Important:** Data passed to the local Advisor is a *bounded, redacted analysis summary*, not raw traces or held-out labels. Its suggestions go through the capability gate; **only measured and validated observations** determine recommendations.

---

## 2. Data contract / ownership matrix

| ID | Record crossing boundary | Essential fields / semantics | Producer → Consumer | Persisted as |
|---|---|---|---|---|
| **G0** | `GoalSpec` | `latency_target_ms`, `quality_floor_by_task`, `memory_limit_bytes`, `energy_objective`, `device_id` | User/CLI → Search/Recommendation | `experiment.yaml` |
| **G1** | `ExperimentSpec` | model revision, runtime axis, quant format, context, decoding, datasets/splits, budgets, seed, measurement profile | YAML → Planner | `experiment.yaml` |
| **C0** | `CandidateProposal` | selected runtime/backend/quant/context/decoding/knobs; `proposal_id`, reason, `parent_candidate_id` | SearchPolicy/Advisor → CapabilityGate | `proposals.jsonl` |
| **C1** | `RunSpec` | `experiment_id`, `candidate_id`, `run_id`, attempt, repetition, profile, validated model/dataset/config hashes | Planner → Runner | per-run `manifest.json` |
| **W0** | `DatasetManifest` | MLPerf source/revision, fixed source IDs, license/asset refs, preprocessing/scorer versions, split, hash | Dataset config → Provider | per-run manifest |
| **W1** | `TaskSample` | `sample_id`, task type, typed content, reference (held inside evaluator), scoring key, metadata | DatasetProvider → Runner/TaskEvaluator | `samples_manifest.jsonl` (IDs + metadata, not licensed raw data) |
| **X0** | `ExecutionRequest` | sample + target model/template config; output cap, seed, request ID | Runner → RuntimeAdapter | run manifest / events |
| **X1** | `InferenceOutput` | `run_id`, `sample_id`, output text/structured response, emitted token count, finish reason, output format | RuntimeAdapter → Store/Evaluator | `outputs.jsonl` |
| **X2** | `RuntimeEvent` | event type, `timestamp_ns`, `clock`, `source`, `sample_id`, native timing provenance | RuntimeAdapter → Event sink/Store | `events.jsonl` + native timing |
| **X3** | `RunManifest` | status, hardware/driver/runtime commits, model/dataset hashes, measured time window, warmup, isolation, collector versions | Runner → Store | `manifest.json` |
| **T1** | `TelemetrySample` | timestamp, metric/value/unit, source, domain, sampling interval, quality flag | AMD SMI/psutil/etc. → Store | `traces/telemetry/*` |
| **T2** | `NativeProfileArtifact` | file reference, profiler version, type, profile mode, timing clock, recorded domain | rocprofv3/perf/etc. → Store | `traces/native/*` |
| **A0** | `NormalizedObservation` | `run_id`, metric name/value/unit/scope/domain, method, availability/reason, comparison keys | Normalizer/Validator → Analyzers | `metrics.parquet` |
| **A1** | `TaskScore` | `run_id`, `sample_id`, scorer/version, score, pass/fail, rubric provenance | TaskEvaluator → Archive | `evaluation.jsonl` |
| **A2** | `TrialSummary` | `candidate_id`, independent repetitions, latency/TPS distributions, quality gates, energy availability, status | MetricAnalyzer → Archive/Search | `trials.parquet` |
| **A3** | `ArchiveEntry` | measured feasible candidates, nondominated flags, grouping/partition keys, confidence summaries | Pareto Archive → Recommender/Advisor | `pareto.parquet`, `tradeoffs.csv` |
| **F0** | `FeedbackSummary` | top feasible candidates, failures, uncertainty, observed bottleneck *hints*, permitted next axes, remaining trial budget | Analyzer → Advisor/SearchPolicy | `feedback.jsonl` |
| **A4** | `Recommendation` | latency target, constraints, chosen measured `candidate_id`, evidence run IDs, or `NO_FEASIBLE_MEASURED_CANDIDATE` | Recommender → Report/CLI | `recommendations.json` |

**Stable identity and lineage:** `experiment_id` → `candidate_id` (hash of normalized candidate configuration) → `run_id` (one attempt/repetition/profile) → `sample_id` (stable task identity). Same `candidate_id` may have separate `benchmark`, `telemetry`, and `deep_profile` runs. Use distinct `run_id`s and link them with `candidate_id`; never merge timing from a profiled run into headline performance.

---

## 3. Per-candidate execution: exact sequence and data flow

```mermaid
sequenceDiagram
    autonumber
    participant E as Explorer / Advisor
    participant P as Planner + CapabilityGate
    participant D as MLPerf DatasetProvider
    participant R as Runner
    participant K as llama.cpp RuntimeAdapter
    participant T as CollectorAdapter
    participant S as Immutable Store
    participant V as Validator / Metrics / Evaluator
    participant A as Archive / Recommender

    E->>P: C0 CandidateProposal + search budget
    P->>P: Check supported runtime, model, quant, modality, knob limits
    P->>R: C1 RunSpec (candidate_id, measurement profile, repeat)
    R->>S: Allocate unique run_id for this attempt
    R->>D: Request pinned IDs and split W0
    D-->>R: W1 TaskSample(s), dataset fingerprint (references restricted)
    R->>K: load(model revision, quant, runtime config)
    K-->>R: native load status + model ID
    R->>K: warmup (excluded from measurements)
    R->>T: prepare/start measurement window
    loop Pinned samples, single-stream
        R->>K: X0 ExecutionRequest
        K-->>S: X2 timing/event data
        K-->>S: X1 generated output
    end
    R->>T: stop and flush
    T-->>S: T1 telemetry / T2 native profile artifacts
    R-->>S: X3 run manifest, software + dataset provenance
    S->>V: raw artifacts + output + run metadata
    D->>V: task reference/scorer (held-out labels never go to Advisor)
    V->>V: validate clocks, units, scopes, status and comparisons
    V->>A: A0 metrics + A1 task scores + A2 trial summary
    A->>A: update archive and nondominated set
    A-->>E: F0 bounded feedback (allowed axes, best, failures)
    A-->>R: A4 recommendations for latency targets
```

### Measured time windows and run profiles

```mermaid
flowchart LR
    PRE["Preflight + model load"] --> W["Warmup (excluded)"]
    W --> B["Benchmark run<br/>minimal instrumentation"]
    W --> TEL["Telemetry run<br/>low-rate power + thermal"]
    W --> DP["Deep profile run<br/>rocprofv3 / perf on selected cases"]
    B --> S["Separate run_id, same candidate_id"]
    TEL --> S
    DP --> S
    S --> M["Only benchmark timings used for primary TPS/TTFT ranking"]
```

These branches are **separate executions**, not concurrent measurements of one run. When a power counter supports accurate window-integrated energy, a telemetry run may supply energy evidence if collector overhead and measurement domain are documented.

---

## 4. The three physical data paths

| Path | Tool/source | Flow | Research output |
|---|---|---|---|
| **Inference / quality** | MLPerf Mobile/Edge-derived provider → `llama-server` | pinned `TaskSample` → processed/model input → output JSONL → TinyMMLU/IFEval/ROUGE/BFCL evaluator | task-level correctness + comparable quality gates |
| **Performance** | `llama-bench`, runtime-native statistics | RunSpec → prefill/decode timings and token counts → normalized observations → trial summaries | TTFT (where observed), decode TPS, latency/memory trade-off |
| **Diagnostics** | AMD SMI, psutil, `perf`, `rocprofv3` | run context → telemetry/ROCpd/perf native artifacts → parsed metric records → bottleneck evidence | energy/thermal, API/dispatch/copy/kernel/page-fault analysis **without** patching llama.cpp |

**Separation:** `llama-bench` can provide controlled throughput tests but does not by itself score MLPerf NLP tasks. Real task evaluation uses `llama-server`/task pipeline. Trace-derived dispatch and HIP timings explain observed differences; they do not replace uninstrumented throughput measurements.

---

## 5. Example payloads at the key boundaries

### 5.1 Explorer → Planner: proposed candidate

```json
{
  "schema_version": "1.0",
  "proposal_id": "p-003",
  "parent_candidate_id": "c-base",
  "runtime": "llamacpp",
  "backend": "rocm",
  "model_id": "Qwen/Qwen3.5-2B",
  "quantization": "Q4_K_M",
  "actual_input_tokens_target": 512,
  "context_capacity_tokens": 4096,
  "decoding": "standard",
  "runtime_options": {"threads": 8, "batch_size": 512, "ubatch_size": 256},
  "reason": "Test smaller quantization under the same task protocol"
}
```

`CapabilityGate` resolves only supported settings and pins exact model files/hashes; it **rejects** unavailable runtime/model combinations instead of guessing.

### 5.2 DatasetProvider → Runner: source-preserving sample

```json
{
  "schema_version": "1.0",
  "sample_id": "mobile/tinymmlu/q001",
  "source": {"benchmark": "mlperf-mobile", "version": "v6.0", "original_id": "q001"},
  "task": "multiple_choice_qa",
  "input": {"messages": [{"role": "user", "content": [{"type": "text", "text": "..."}]}]},
  "reference": {"choice": "B"},
  "scorer": "tinymmlu"
}
```

The sample text and reference shown are **illustrative placeholders**. The real provider must resolve legal local assets, pinned upstream IDs, preprocessing and official task instructions. References go to the evaluator, **never** the Advisor.

### 5.3 Runner / collectors → Store: events + telemetry

```jsonl
{"schema_version":"1.0","run_id":"r-003-bench-1","sample_id":"mobile/tinymmlu/q001","event":"REQUEST_START","timestamp_ns":1000000000,"clock":"monotonic","source":"runner","payload":{}}
{"schema_version":"1.0","run_id":"r-003-bench-1","sample_id":"mobile/tinymmlu/q001","event":"REQUEST_END","timestamp_ns":1200000000,"clock":"monotonic","source":"llama_cpp","payload":{"generated_tokens":12}}
```

```jsonl
{"schema_version":"1.0","run_id":"r-003-telemetry-1","tracer":"amdsmi","timestamp_ns":2200000000,"clock":"monotonic","metric":"power","value":12.8,"unit":"W","domain":"gpu","availability":"measured"}
```

These are **schema examples, not actual measurements**. Native ROCpd, perf.data, GPU counters and source logs are saved as original artifacts. Never assume event times from different clocks can be subtracted, or GPU power is equivalent to whole-device battery energy.

### 5.4 Analyzer → Archive → Recommendation

```json
{
  "schema_version": "1.0",
  "candidate_id": "c-q4",
  "experiment_id": "amd_mlperf_derived_sweep_v1",
  "partition": {"device_id": "amd395", "model_revision": "pinned", "dataset_version": "pinned"},
  "valid_run_ids": ["r-003-bench-1"],
  "metrics": {"decode_tps": null, "ttft_ms": null, "energy_per_100_tokens_j": null},
  "quality_gate": "PENDING",
  "status": "PENDING_MEASUREMENT"
}
```

```json
{
  "latency_target_ms": 500,
  "accuracy_floor": 0.75,
  "objective": "min_energy_per_100_tokens",
  "selected_candidate_id": null,
  "status": "NO_FEASIBLE_MEASURED_CANDIDATE",
  "evidence_run_ids": []
}
```

The recommendation output above demonstrates **safe handling of unmeasured data**: no unverified candidate is declared a winner.

---

## 6. Feedback loop, with decision ownership

```mermaid
flowchart LR
    O["A2/A3 measured history<br/>per comparable partition"] --> AR["Archive: valid / feasible / Pareto"]
    AR --> SEL["Deterministic recommender<br/>latency + quality + energy gates"]
    SEL --> DEL["A4 recommendations + trade-off table"]
    AR --> SUM["F0 bounded summary<br/>best, regressions, gaps, cost"]
    SUM --> LLM["Optional local Qwen3-8B Advisor"]
    SUM --> OPT["Grid / Optuna SearchPolicy"]
    LLM -->|"C0 legal knob proposals"| GATE["Schema & CapabilityGate"]
    OPT -->|"C0 proposed candidates"| GATE
    GATE --> RUN["RunSpec → next benchmark"]
    RUN --> O
```

- **Advisor decides what to try** within a declared, legal parameter space; it cannot alter metric definitions or held-out answers.
- **Framework decides what is valid** (execution, provenance, comparability, measurement domains).
- **Recommender decides what wins** using actual results and explicit constraints; no made-up speedup/energy values.
- **Stop conditions:** search budget exhausted, no valid untested candidate, or declared target satisfied; save all rejected/unsupported attempts.

## 7. Persistence, filenames, and re-analysis

`bench observatory ARCHIVE` reads the saved configuration, candidates, runs,
advisor rounds, and reports. It emits `observatory/dashboard.html` with JSON
projections for the matrix, summary, round graph, and evidence registry. The
registry groups archived collector receipts by policy, profile, availability,
and reason, with a run ID and a raw receipt link for each entry.
The configuration impact export links each matched pair to both configurations,
the clean and diagnostic runs, and the original Advisor report when present.
Scoped timeline exports point back to the archived request and original trace
rows. Resource views distinguish whole trace captures, archived requests, and
selected windows. Clock-aligned CPU samples are point observations. HIP and GPU
interval intersections use merged spans within the same capture. The formal
archive has no mapping between the profiler's boot-time clock and the
monotonic request clock. The dashboard shows those traces in separate panels
and omits request-normalized profiler intervals for that archive.
[Pinned ROCprofiler clock implementation](https://github.com/ROCm/rocm-systems/blob/6b0e43f341195e203754e08f850e437ff2fc09f9/projects/rocprofiler-sdk/source/lib/common/utility.hpp#L83-L95)
Search inputs come from development F0. Held-out evidence stays under
final confirmation. See [11b Trace Matrix](11b_trace_matrix.md) and
[11c Round Transition Graph](11c_round_transition_graph.md).

The separate `bench sustained` profile uses the archived confirmed candidate
and speed workload with a 600-second request loop. Runs are persisted under
`sustained/<policy>/runs/` and read by the observatory. Responses contribute
actual output tokens to the minute in which the request completed. A request
that finishes after the deadline stays in the raw record, outside the 10-minute
summary.

```text
results/<experiment_id>/
├── experiment.yaml                     # G0/G1 locked experiment definition
├── proposals.jsonl                     # C0 proposals admitted by the scheduler
├── candidates/                         # expanded configurations and capability outcomes
├── runs.sqlite                         # rebuildable index by candidate, profile, and repeat
├── runs/<run_id>/
│   ├── manifest.json                   # C1 + W0 + X3 + hashes + status
│   ├── samples_manifest.jsonl          # W1 IDs, task types, dataset lineage
│   ├── events.jsonl                    # X2 events + native timing source
│   ├── outputs.jsonl                   # X1 generated outputs
│   ├── telemetry.jsonl                 # T1 timestamped telemetry
│   └── traces/
│       ├── telemetry/                  # T1 periodic sensor/counter records
│       └── native/                     # T2 ROCpd, perf.data, raw tool logs
└── analysis/
    ├── metrics.parquet                 # A0 normalized observations
    ├── evaluation.jsonl                # A1 task-scored values keyed by run
    ├── trials.parquet                  # A2 candidate/repetition aggregations
    ├── pareto.parquet                  # A3 per-partition nondominated set
    ├── tradeoffs.csv                   # public comparison table
    ├── feedback.json                   # F0 bounded next-search summary
    ├── recommendations.json            # A4 latency-target output
    ├── optimization_guide.md           # Advisor explanation, evidence linked
    └── figures/                       # report figures generated offline
```

**Immutable inputs:** manifests, events, model outputs and native traces. Re-running the analyzer can replace derived `analysis/` artifacts under an explicit analysis version without modifying raw evidence.

A planned slot is identified by candidate, profile, and repeat. The runner allocates a fresh `run_id` for each attempt so retries retain their own raw evidence.

The 2×2 experiment runs AMD SMI in its separate `device_verification` profile.
The verifier correlates the recorded llama-server PID with compute activity during
measured requests and checks the runtime's layer-offload log. Benchmark repetitions
run without the AMD SMI collector and supply the recommendations.

## 8. Interface boundaries and implementation checks

These follow [03 · Function Blocks](03_function_blocks.md) and the script tree in [04 · Architecture](04_architecture.md).

| Boundary | Contract / test | v0.1 implementation |
|---|---|---|
| `DatasetProvider → Runner` | stable IDs, pinned split, fingerprint, valid modality, scorer mapping | `datasets/mlperf_mobile.py`, `datasets/mlperf_edge.py`, `datasets/composite_50.py` |
| `SearchPolicy → Planner` | Pydantic-validated `CandidateProposal`; capability gate; no hidden parameters | `explorer/search.py`, `core/planner.py`, `core/capability.py` |
| `Runner → RuntimeAdapter` | load/generate/unload; stream/native timings tagged by source | `core/runner.py`, `runtimes/llamacpp.py` |
| `Runner → CollectorAdapter` | wrap command OR start/stop, output capture, defined window, no forced instrumentation | `collectors/native_timing.py`, `collectors/amdsmi.py`, `collectors/rocprofv3.py` |
| `Raw Store → Analyzer` | immutable raw, nullable metrics with reasons, per-domain units, clock provenance | `storage/artifacts.py`, `analysis/normalize.py`, `analysis/metrics.py` |
| `Evaluator → Archive` | task-native scores; no invalid cross-task averaging; held-out labels stay hidden | `eval/*`, `analysis/compare.py`, `analysis/pareto.py` |
| `Archive → Advisor / Recommender` | bounded feedback; deterministic selection, explainable evidence IDs | `explorer/local_advisor.py`, `analysis/recommend.py` |

**v0.1 acceptance test:** A pinned MLPerf-derived sample and two legal Q4/Q8 candidates must flow from proposal to independent, identifiable runs to normalized scores/metrics to comparison and latency-target recommendation (or an explicit no-feasible result). Profiling and Advisor may be disabled without breaking the flow.
