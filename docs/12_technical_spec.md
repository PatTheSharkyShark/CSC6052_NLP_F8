# 12 · Technical Spec — Portable Observability Slice

**Status:** proposed acceptance spec. Implementation must conform to current repository interfaces. Plan 11a/11b remains the broader configuration/trace inventory; this spec limits tonight's additions to the evidence needed for the F8 design freeze. No requirement to implement unsupported metrics or all P1/P2 features.

## 1. Data path and ownership

```mermaid
flowchart LR
  C[Existing C1 RunSpec] --> B[Existing clean benchmark]
  C --> D[Existing diagnostic profile]
  C --> E[Independent energy profile if validated]
  B --> S[Existing immutable raw store]
  D --> S
  E --> S
  S --> N[Existing normalization and Analyzer]
  N --> A[Existing Archive]
  A --> F[Existing bounded F0]
  F --> P[LLM or Basic policy]
  A --> V[Existing read-only Dashboard]
  A --> R[Paired evidence export]
```

No new service or schema owner. Additive metrics live with existing normalized observations/trial summaries. If schema migration is necessary for a new field, prefer compatible optional extension with version metadata and old-reader test; otherwise defer. Exact file names must come from current source. `candidate_id` identifies resolved config; `experiment_id`/branch + `run_id` + `request_id` identify actual measurement. Repetitions/profiles have distinct run IDs. Same candidate ID across branches does not imply same measurement; shared Round 0 only when source evidence identity verified.

### Metric evidence contract (logical shape, not mandatory new JSON format)

```json
{
  "metric_id": "gpu.kernel_duration_sum_ms",
  "value": null,
  "unit": "ms",
  "scope": "request_or_run",
  "phase": null,
  "experiment_id": "<actual>",
  "candidate_id": "<actual>",
  "run_id": "<actual>",
  "request_id": null,
  "profile": "diagnostic",
  "method": "derived",
  "availability": "not_collected",
  "reason": "No verified dispatch evidence",
  "source_refs": [],
  "comparison_keys": {},
  "denominator": null,
  "clock_domain": null
}
```

Map fields to current schema rather than add duplicate records. Method (`direct`, `derived`, `inferred`) distinct from availability (`available`, `partial`, `not_collected`, `unsupported`, `invalid`, `unknown`, `not_applicable`). `null` is unavailable, not zero. Real zeros need a valid observed scope. Every available field links to raw run artifact or validated source. Store tool version, units, timestamp domain, scope/coverage, known lost events, actual config and protocol fingerprints. Inference is a hypothesis; never use inferred bottleneck as measured value.

## 2. Configuration contract audit (not a new matrix)

| Group | Fields to validate | Rule |
|---|---|---|
| Search | threads, batch, ubatch, GPU layers, FA, quantization, decoding, KV precision | Actual enum values and legal-pool hash from current resolver; no axis changes |
| Locked | hardware/backend, llama.cpp build, target/draft model revision/artifact, 32K context capacity, fixed prompt IDs/lengths, dataset/split/scorer, output cap=256 | Preserve resolved config and record deviations as freeze blockers |
| Conditional | draft/ngram options, mmap/mlock, KV placement, graph/cache, affinity/concurrency | Record existing actual values, not search knobs |
| Effective | loaded backend, actual placement, runtime fallback, active FA/spec path, actual processed/emitted tokens | Use reliable runtime evidence; unknown if not exposed |
| Protocol | clean/diagnostic/energy/confirmation profile, repetitions, warmups, run order, actual request boundaries | Compare within compatible cohort only |
| Decision | branch, round, parent/anchor, source, actual parameters changed, stop reason, archived objective and weight version | No fabricated lineage, no re-ranking history |

Preserve actual current legal pool even if differs from earlier 1,728. Document discrepancy; no changing legality. On partial offload, use evidence of actual CPU layers for target/draft; requested layer count is only a hint if effective placement unavailable. CPU-only mode test only if already supported under current pinned setup; do not introduce it as a new search backend.

## 3. Trace matrix: tonight's deliverable

P0 = must expose or verify availability/status; P1 = integrate only if existing implementation and actual evidence permit. P2 = deferred. Use metric names in current registry; IDs below are crosswalk labels.

| ID | Metric or evidence | Source candidate | Profile | Priority / guard |
|---|---|---|---|---|
| R01 | Actual input/output tokens, finish reason | native request/usage | clean, diagnostic, energy | P0; no SSE chunks or max cap as token count |
| R02 | Prefill duration/TPS, decode TPOT/TPS, TTFT, E2E | pinned runtime/client | clean/diagnostic | P0; scope/formula explicit, do not merge distinct TTFT definitions |
| Q01 | Pass count/total/rate; sample IDs + scorer | existing evaluator | dev clean | P0; same denominator/split; never held-out to Advisor |
| G01 | kernel name, start/end, queue/correlation, duration, count | existing rocprof parser | diagnostic | P0; genuine raw events, timestamp units |
| G02 | kernel family count/sum/median/max; ms/output token if valid | analyzer | diagnostic | P0; counts reconcile incl. unknown; fused stays fused |
| G03 | kernel active union, overlap and gaps in declared window | aligned dispatch intervals | diagnostic | P1; no occupancy or stall causality claims |
| G04 | API calls/sync, copies count/bytes/duration | existing HIP/HSA/copy trace | diagnostic | P1; preserve source and units; no double add to wall time |
| S01 | Native draft/acceptance counters, verify steps, source-specific values | runtime HTTP/logs/metrics | diagnostic | P0 availability; don't equate different counters |
| S02 | Native cumulative draft timings and request-local deltas | existing native log support | diagnostic | P1; same process before/after, reset/concurrency checks; no invented verify phase |
| C01 | cycles, instructions, task clock, IPC | existing perf stat | diagnostic | P0 availability; scope and multiplex validity |
| C02 | minor/major faults, context switches, migrations | perf/procfs | diagnostic | P0 availability; no device fault/physical I/O inference |
| C03 | CPU hotspots / stack sample distribution | perf record if supported | diagnostic | P1; one sample run only; no exact function times |
| M01 | RSS/PSS/process or cgroup memory peak | existing monitor | clean light / diagnostic | P0; scope/time window exact; don't sum overlapping domains |
| M02 | VRAM/GTT usage, logical weight/KV bytes | driver/runtime/GGUF metadata | diagnostic | P1; separate actual allocation/logical capacity/residency |
| M03 | Explicit copy bytes, fault counts, I/O domain | existing collectors | diagnostic | P1; no physical DRAM throughput claim |
| T01 | GPU/CPU clocks, util, temperature, background state | existing telemetry | diagnostic / energy | P0 availability; sampled vs instantaneous |
| E01 | Whole-package sensor source, coverage and power | validated sensor | independent energy | P0 probe; GPU-only not whole package |
| E02 | integrated J, average W, sampled peak W, J/100 actual tokens | energy analyzer | independent energy | P1 only if E01 verified |
| H01 | Capture version, scope, clock, lost events, alignment error, failures | existing manifest/receipt | all | P0; unknown loss not zero |
| A01 | Paired delta + raw references, repeat spread | analyzer | same protocol | P0 export if evidence; unknown/empty allowed with reason |
| A02 | Physical GPU PMCs/cache/DRAM bytes, page residency, exact per-token critical path | unsupported/untested sources | — | P2 deferred; do not develop new instrumentation |

### 3.1 Kernel family normalization

Use existing PPrefetch/NLP classification code where appropriate. Classifier output preserves raw kernel name, classification rule/version, and stable raw event reference. Family taxonomy: Attention; Q/K/V/O projection where unambiguous; GEMM/GEMV (unattributed matrix op); FFN where proven by correlation; norm; activation; output head/sampling; fused/composite; other/unknown. Copies/synchronization/API events separate from kernel families. Do not classify generic GEMM as FFN/QKV solely by guess. Each dispatch appears once in family totals. Preserve PPrefetch MoE-specific labels only if genuine matching event; do not fabricate expert operations for dense model.

For valid dispatch durations \(d_i=e_i-s_i\): count = number of events, sum = sum(d_i), median/max over events, per-token sum = sum(d_i)/actual output tokens only for a matched decode/request scope (label full-request normalization if includes prefill). Kernel-family share = family duration sum / total classified+unknown kernel duration sum; label denominator, not GPU utilization. If valid aligned intervals within a declared window W, compute union of clipped intervals, overlap excess = sum(clipped durations) - union, uncovered window = length(W)-union. Uncovered is not necessarily GPU idle/stall or critical path. Sum can exceed wall time due to concurrency. For events overlapping boundaries without reliable clock alignment, retain separate run-level data and no fabricated phase attribution.

Native runtime timings take precedence for clean speed. TPOT formula and token denominator must follow actual configured runtime/profile semantics; no forced inverse of TPS if definitions differ. Keep draft-side native counters and HTTP counters separately, compute ratios only with corresponding denominator and source. A cumulative value can be differenced only in same process, correct request scope, no reset or interleaving; otherwise mark invalid. Target verification duration cannot be inferred by subtracting unrelated CPU/GPU sums from E2E.

### 3.2 CPU and memory

Process/tree scope, target PID, event availability, counter multiplexing time enabled/running (where provided), permission errors and raw profiler outputs must be recorded. IPC computed only if cycles > 0 and compatible valid counts. CPU samples and wall intervals are distinct; no invented call duration. Memory records carry domain (process RSS, PSS, cgroup, system, driver region, logical model/KV, explicit copy), units, interval and source. Compute each peak within same domain; do not sum RSS+VRAM+GTT on UMA. Do not label model file bytes as live resident bytes or logical KV capacity as physical traffic.

### 3.3 Energy

Use existing validated package sensor discovery; document exact sensor source, domain justification, unit conversion, sampling intervals, and failure/coverage rules. For request [t0,t1] with valid bracketing monotonic samples, use trapezoidal integration over interval clipped to bounds (interpolate only adjacent valid samples that bracket each boundary and satisfy configured gap tolerance). Define gap tolerance/coverage policy before measurement; record max gap and coverage. Missing boundary/gaps beyond tolerance, unsupported domain, invalid reading, or missing/zero output token count → null with reason. Do not extrapolate missing intervals or subtract idle baseline unless existing protocol explicitly does and all arms use it. `J = integral(W dt_seconds)`, average `W = J/(t1-t0 in seconds)`, sampled peak from in-window samples, `J/100 tokens = J*100/n_actual`. The request scope includes prefill if window does; disclose. Energy sampled independently of deep profiler; only compare identical domain/workload/profile/aggregation. No rank changes tonight, even if the sensor passes.

## 4. Paired analysis and presentation

For each candidate pair, require same pinned device/runtime/build, model revision family, input IDs and actual workload, scorer, protocol, comparison domain and locked settings; exactly one declared search axis changes (quantization artifact hash changes are permitted only when quantization is the changed axis, draft use only with decoding axis as defined). Requested/effective differences must be recorded. Differences in other settings make a pair multi-axis, not isolated evidence. Independent branches can supply observations only when comparability is verified and shared seed identity not double-counted. Do not mix clean/diagnostic timings, smoke/formal cohorts, or independent confirmation with search performance without labeling.

Report baseline/current values, signed delta, relative percent if nonzero denominator, units, actual valid n/repetition spread, task pass count/total, provenance and limitations. No causal claim from uncontrolled pairs, no statistical significance with n=1. Missing comparable pairs explicitly listed by axis. Reuse existing Analyzer output; if exporting CSV, make deterministic rows and ordering.

Resources Dashboard: display selected candidate and measurement profile, native speed and stage times where known, kernel-family counts/time sum/time per token, optional union/overlap, CPU/memory/power domain labels, evidence links. Use existing timeline only with valid clock alignment, otherwise separate tracks. Add a paired compare view/table only where current dashboard has natural extension point; evidence table export alone acceptable if UI integration would break framework, but mark UI task incomplete. No global graph redraw or new workspace. Feedback Inspector shows archived total/component score and actual LLM response/conclusion or Basic reason; if lexicographic rank, show criteria not fabricated total score. Raw logs/counters/hashes belong under Evidence. Missing data show unavailable and why. No demo/mock values as measured.

## 5. Test and acceptance matrix

| Gate | Validation | Passing evidence |
|---|---|---|
| A1 | Repo audit + transfer scope | Actual commit, donor source/test mapping, real archive IDs, scope conflict list |
| A2 | Kernel event reconciliation | Genuine raw artifact counts and duration totals equal normalized totals within declared rounding; unknown/fused retained |
| A3 | Interval correctness | Unit cases disjoint/overlap/clip/invalid clock; real trace union only when valid |
| A4 | CPU scope | Effective offload detection, partial CPU case if supported, raw perf output/exit code; unsupported explicit |
| A5 | Memory domain | Test prevents invalid cross-domain sums; actual monitor receipt or missing reason |
| A6 | Energy | Verified package domain, integration tests (constant power, interpolation, missing gaps, zero tokens), real run if supported; otherwise truthful UNAVAILABLE |
| A7 | Comparison | Reject differences in >=2 search axes, split/profile/domain; actual single-axis delta evidence or reason none exists |
| A8 | Compatibility | Original archive replay: identical candidate IDs/score/rank/round/lineage/F0 defaults; no held-out leak |
| A9 | UI | Resources shows real metrics/refs or missing state; Feedback Inspector score/conclusion; previous layout preserved; actual screenshot if available |
| A10 | Hardware | Bounded true clean and diagnostic runs on current pinned setup; manifest, raw refs, actual command and results. Mark failure if not obtained |
| A11 | Reproducibility | One review pack with exact commands, actual test logs, current diff/commit, freeze blockers and F8 coverage |

Mandatory safety/compatibility gates A1/A8/A11 cannot be waived. A2/A10 required for verified GPU slice; if not obtained, explicitly report slice not validated. Unsupported CPU/package/phase evidence is not a license to fake data; report capability state and adjust claims. The overall result should state scope of what actually passed rather than all-or-nothing completion by number of files written.
