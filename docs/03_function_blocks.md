# 03 — Function Blocks, Ownership & Interface Contracts

## A. Build ownership (single main developer + parallelizable blocks)

| Block | Required API / output | Internal responsibility | Priority |
|---|---|---|---|
| **Schemas & Registry** | `ExperimentSpec`, `RunSpec`, `Sample`, `Event`, `RunResult` | Versioned validation, plugin discovery | P0 |
| **DatasetProvider** | `probe()`, `iter_samples(split)`, `fingerprint()` | MLPerf Mobile/Edge import, pinned IDs, format+reference conversion | P0 |
| **RuntimeAdapter** | `capabilities()`, `load()`, `generate()`, `unload()` | Model execution; stdout/API translation; native timings | P0 |
| **Runner** | `execute(run_spec) -> RunResult` | Run ID, process isolation, warmup, deadline, cleanup, error states | P0 |
| **ResultStore** | `write_event()`, `save_artifact()`, `query_runs()` | Immutable manifest, JSONL, raw traces, normalized table | P0 |
| **TaskEvaluator** | `score(sample, output) -> TaskScore` | TinyMMLU, IFEval, ROUGE, BFCL adapter | P0/P1 |
| **MetricAnalyzer** | `derive(results, traces) -> Metrics` | TTFT, TPS, power integration, memory, validation flags | P0/P1 |
| **CollectorAdapter** | `probe()`, `wrap_command()` / `start()`, `stop()`, `artifacts()` | Invoke AMD SMI, rocprofv3, perf; preserve native data | P1 |
| **ConfigurationExplorer** | `next_candidates(archive, goal, legal_space)` | Legal search enumeration, avoid duplicate trials, budgets | P1 |
| **AdvisorClient** | `suggest(summary, capabilities) -> Proposal` | Local Qwen3-8B optional guidance; no raw-trace parsing in-model | P1 |
| **ParetoArchive + Recommender** | `ingest()`, `recommend(target)` | Feasibility, nondominated retention, deterministic ranking | P1 |
| **ReportExporter** | `render(experiment_id)` | CSV/Parquet table, figures, guide, validation evidence | P1 |
| **Platform adapters** | Same interfaces; no core changes | Intel/Mac/phone deployment | Deferred |

## B. Minimal interfaces (Python-like contract, not implemented code)

```python
class DatasetProvider(Protocol):
    def probe(self) -> Capabilities: ...
    def iter_samples(self, split: str) -> Iterable[TaskSample]: ...
    def fingerprint(self) -> DatasetManifest: ...

class RuntimeAdapter(Protocol):
    def capabilities(self) -> Capabilities: ...
    def load(self, model: ModelSpec, config: RunConfig) -> None: ...
    def generate(self, sample: TaskSample, emit: EventSink) -> InferenceOutput: ...
    def unload(self) -> None: ...

class CollectorAdapter(Protocol):
    def probe(self) -> Capabilities: ...
    def prepare(self, run: RunSpec) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> list[ArtifactRef]: ...

class TaskEvaluator(Protocol):
    def score(self, sample: TaskSample, output: InferenceOutput) -> TaskScore: ...

class SearchPolicy(Protocol):
    def propose(self, history: list[TrialResult], legal_space: dict) -> list[RunConfig]: ...
```

`RuntimeAdapter` receives task content and converts it to an appropriate chat template or multimodal processor. The dataset is **not** coupled to any runtime. The Runner owns measured time windows and subprocess lifecycle. The Advisor **cannot** change source code, quantization recipes, holdout labels or metric definitions.

## C. Standard event and records

**Task sample** (source-preserving content, reference and provenance):

```json
{"schema_version":"1.0","sample_id":"mobile/tinymmlu/q001","source":{"benchmark":"mlperf-mobile","version":"v6.0","original_id":"q001"},"task":"multiple_choice_qa","input":{"messages":[{"role":"user","content":[{"type":"text","text":"..."}]}]},"reference":{"choice":"B"},"scorer":"tinymmlu"}
```

**Raw event** (time measured in source clock; do not subtract unaligned clocks):

```json
{"schema_version":"1.0","run_id":"r001","sample_id":"mobile/tinymmlu/q001","event":"REQUEST_END","timestamp_ns":123456789,"clock":"monotonic","source":"llama_cpp","payload":{"generated_tokens":128}}
```

**Normalized observation** (numbers below are placeholders, not measured):

```json
{"schema_version":"1.0","run_id":"r001","candidate_id":"c001","status":"COMPLETED","metrics":{"ttft_ms":null,"decode_tps":null,"peak_rss_bytes":null,"energy_j":null},"metric_provenance":{"ttft_ms":"unavailable"},"artifacts":{"native_timing":"native.json","trace_dir":"traces/"}}
```

**Advisor proposal** (validated against `capabilities()` before any test):

```json
{"proposal_id":"p002","rationale":"Q4 candidate deserves a context-length sweep","changes":{"quantization":"Q4_K_M","context_tokens":2048},"predicted_direction":"faster_or_smaller","confidence":null}
```

**Recommendation:** deterministic result, not a model-generated measurement:

```json
{"latency_target_ms":500,"accuracy_floor":0.75,"objective":"min_energy_per_100_tokens","selected_candidate_id":null,"status":"NO_FEASIBLE_MEASURED_CANDIDATE"}
```

## D. Validation gates

`capability_gate → dataset_gate → execution_gate → metric_gate → quality_gate → recommendation_gate`.

A result cannot be recommended unless model/dataset hashes match comparison rules, all required metrics were actually measured, and the candidate passed the declared quality/latency/memory gates. Handle `UNSUPPORTED`, `FAILED`, `INVALID`, `COMPLETED` separately.

**Module testing:** mock Runtime + mock Collector integration test is mandatory before real hardware; each plugin requires one pass/fail contract test. The external profiler is never reimplemented in project code.
