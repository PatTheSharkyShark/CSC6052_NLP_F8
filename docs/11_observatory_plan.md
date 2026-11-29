# 11 · Experiment Observatory & Trace Infrastructure V2

**Status: proposed implementation plan v2 (round-transition graph added), not an implementation or measurement report.**

Architecture baseline: 04/06; current fixed-environment matrix: 09; interchangeable anchor decision: 09a; ranking, F0, trace and post-run report: 10. AMD ROCm is the acceptance platform; CUDA remains a replaceable environment adapter, not a search dimension. No kernel changes, RSI, new search algorithm or automatic expansion of the experiment budget.

## 1. Scope and invariants

- Preserve `Read Config → No-Trace Benchmark (speed + pass rate) → Repeated Partial Trace → Advisor → New Config`. Where energy is needed for ranking, complete a separate light package-power measurement before finalizing the round's feedback. A diagnostic attempt is mandatory per round; unsupported collectors are explicitly reported, not simulated.
- Preserve the existing 108×27 representation (2,916 theoretical / 1,728 legal in the reported ROCm plan). The latter count is a historical capability result, not a permanent constant. Read exact axis values, current legal mask, fingerprints and protocol from repository 09 and resolved configuration. Do not add search dimensions in this phase.
- ROCm/CUDA, hardware, runtime binary, target/draft model, tokenizer/template, 32K capacity, test inputs and max_output_tokens=256 remain locked within each experiment. Preserve existing budget, anchor expansion and stop behavior; record them, do not redesign them.
- Ranking is the shared existing/plan-10 comparator: feasible under declared hard gates; pass count/rate first, no-trace TPOT second, comparable whole-package J/100 output tokens third in the declared TPOT tie band. No independent frontend ranking algorithm. No trace-on speed in final rankings. Held-out scores must remain inaccessible to search F0.
- Keep dashboard read-only, reproducible, local and exportable. The evidence chain, not a dashboard number alone, is authoritative.

## 2. HTML dashboard workspaces

| Workspace | Main view | Interactions / drill-down | Acceptance |
|---|---|---|---|
| W1 Overview & Results | KPI cards (pass count/total, TPOT, TPS, package J/100, TTFT, peak memory); LLM vs Basic same-budget curves; Round 0 vs winner vs confirmation | Select experiment/cohort; common completed-candidate prefix, stop reasons, repetitions and uncertainty | Search and held-out confirmation separate; no invented zeroes or global cross-device ranking |
| W2 Configuration Map | Full sparse M×N map, axis selectors, legal mask, tested coverage, selected metric heatmap; row/column detail | Click cell → exact resolved config, history, runs, quality and diagnostics; filter feasible/tested/unsupported; pin 2 configurations | Count legal/attempted/valid/failed separately; selected metric legend and denominators; no interpolation |
| W3 Feedback & Decision | **Interactive Round-to-Round Graph** as primary view; round columns, separate LLM/Basic lanes, anchors, candidate lineage, expansion, rejection, retry, stop | Click round to jump/expand; click node/edge → config delta, F0, decision, run/trace evidence; previous/next, zoom, filter, ±2 rounds, highlight lineage | Real logged transitions only; proposal ≠ measurement; expansion origin visible; no held-out evidence in F0; see [11c](11c_round_transition_graph.md) |
| W4 Execution Replay | Four timeline modes below; request/phase selection; aligned CPU/HIP/HSA/GPU lanes, memory/power series | Zoom, pan, n±2 neighboring events, pin event, range selection, compare A/B (separate runs) | No fabricated token or clock link; overlapping intervals shown; unsupported stages explicit |
| W5 Resource & Impact | Kernel family breakdown, dispatch duration/count, launch gaps, CPU perf, memory hierarchy, clocks, power/thermal, spec stats; single-variable comparison | Whole run vs custom time range; switch total duration / union / normalized per token; select family → instances; paired evidence table | Same denominators and window; no sum of overlapping intervals called wall time; observed vs inferred clear |
| W6 Evidence & Coverage | Config/metric registry, raw trace receipts, manifest/hash, evidence status and collector capabilities | Search metric ID/run/request; view source fields, formula, missing reason, export bounded raw events | Every chart point can resolve to an artifact or documented derivation; no fake PMC data |

### 2.1 Four timeline modes (CGRA-style, adapted)

| Mode | Content | Time selection |
|---|---|---|
| Request overview | Load/warmup (separate), request start, prefill, first token, decode, request end; observed draft/verify/recovery boundaries | Entire run, request, custom range |
| Resource timeline | CPU activity if captured; HIP/HSA calls, queue/stream GPU kernels, explicit memcpy/sync; power/frequency/RSS sampled lanes | Selected phase, relative request time; separate clock domains when unaligned |
| Dynamic event detail | Event ID, request ID if verified, token/verification-step ID if available, family, kernel, dispatch duration, stream/queue, correlation ID, source offset | Event n±2 within selected lane/order, keyboard step, pin |
| Dependency/evidence navigator | Config → run → request → stage → API/dispatch or sample → raw artifact; only explicit correlations or labeled temporal candidates | Trace evidence chain, no invented dataflow/critical path |

Whole-run profiles and selected-window profiles have distinct labels and denominator. Do not infer GPU occupancy from timeline density. Native cumulative counters become request deltas only if same process and no reset/concurrent contamination. Raw sum, interval union and overlap are distinct. CPU perf stat has process/window scope, not per-token timestamps. Trace coverage gaps are visible. Compare no-trace metrics separately from diagnostic timelines; a repeated trace is a distinct run, not the same timestamp stream as the baseline.

### 2.2 Proposed page layout

```text
┌─────────────────────────────────────────────────────────────────┐
│ Experiment / branch / workload / protocol / run filters         │
│ Pass count | TPOT | J/100 | TTFT | Memory | Evidence status       │
├─────────────┬───────────────────────────────────────────────────┤
│ Overview    │ Main workspace: map / trend / timeline / impact    │
│ Config Map  │                                                   │
│ Feedback    │                                                   │
│ Timeline    ├───────────────────────────────────────────────────┤
│ Resources   │ Selected candidate / event details + raw evidence  │
│ Evidence    │ Config diff / source / coverage / export            │
└─────────────┴───────────────────────────────────────────────────┘
```

### 2.3 Interactive Round-to-Round Graph (required in 11C)

The Feedback workspace is a navigable layered graph, not just a line chart of best TPOT. Columns are actual rounds, with separate LLM and Basic lanes and a verified shared Round 0 baseline when available. Round overview, candidate lineage and decision evidence are distinct views. Click a round to jump to it, expand anchors and candidates, click a lineage edge for the parameter delta and original decision/expansion evidence, or jump from any measured candidate to its Config Map cell, request timeline and trace registry. Previous/next, direct round selector, zoom/pan, ±2-round window and older-parent navigation preserve context. A parent may be in any earlier round; do not fabricate an edge to the immediately preceding round. The displayed winner is an authoritative archive reference, not a new candidate or frontend rank. Compare branches by common completed candidate counts, not merely equal round numbers.

```mermaid
flowchart LR
    subgraph R0["Round 0 · shared read-only seeds"]
        S["9 seed configurations"] --> F0["Verified baseline F0"]
    end
    subgraph R1["Round 1"]
        direction TB
        L1["LLM decision"] --> LA1["Accepted anchors ≤ 2"] --> LC1["Expanded candidates ≤ 9"] --> LF1["Measured results + F0"]
        B1["Basic decision"] --> BA1["Accepted anchors ≤ 2"] --> BC1["Expanded candidates ≤ 9"] --> BF1["Measured results + F0"]
    end
    subgraph R2["Round 2"]
        direction TB
        L2["LLM decision"] --> LA2["Accepted anchors"] --> LC2["Expanded candidates"] --> LF2["Measured results + F0"]
        B2["Basic decision"] --> BA2["Accepted anchors"] --> BC2["Expanded candidates"] --> BF2["Measured results + F0"]
    end
    F0 --> L1
    F0 --> B1
    LF1 --> L2
    BF1 --> B2
    LF2 --> LN["Next round or stop + confirmation"]
    BF2 --> BN["Next round or stop + confirmation"]
    S -. "Older parent, if logged" .-> LA2
    classDef llm fill:#e1edff,stroke:#4268a8,color:#142a48;
    classDef basic fill:#e4f4e9,stroke:#44835b,color:#193a28;
    classDef shared fill:#f1f3f6,stroke:#798598,color:#243044;
    class L1,LA1,LC1,LF1,L2,LA2,LC2,LF2,LN llm;
    class B1,BA1,BC1,BF1,B2,BA2,BC2,BF2,BN basic;
    class S,F0 shared;
```

Illustrative schematic only; real graph data comes from existing archive/decision records. Each round's measured results still follow no-trace benchmark → independent diagnostics → energy if needed → F0. Graph generation is read-only. Full node/edge schema, interactions, export and acceptance gates: **[11c · Round Transition Graph](11c_round_transition_graph.md)**. Mermaid source: [round_transition_graph.mmd](round_transition_graph.mmd).

## 3. Configuration matrix

See [11a_config_matrix.md](11a_config_matrix.md). Use actual resolved axis values from 09, not guessed defaults. Expand metadata and inspection, not the product of axes. One cell represents a complete canonical candidate, many runs. Use an indexed sparse archive + legal mask; browser renders virtualized cells, filters or smaller slices. Candidate identity includes search parameters plus immutable experiment scope (or a reference to its fingerprint). Record requested vs effective settings, CLI/env, artifact SHA, actual CPU/GPU placement and speculative mode; a silent fallback must fail or be distinctly recorded, never ranked as the requested configuration.

## 4. Trace matrix

See [11b_trace_matrix.md](11b_trace_matrix.md). P0 builds the metric registry and exposes existing evidence; P1 adds validated collectors/attribution; P2 is conditional and does not block course deliverables. Keep profiler availability and evidence quality separate. One metric has a stable ID, definition, unit, denominator, scope, collector, supported profile, aggregation, source artifact, validation status and missing reason.

### 4.1 Profiles / scheduling (reuse existing)

| Profile | Scope | Ranking | Formal protocol |
|---|---|---|---|
| Clean/no-trace | All evaluated candidates; speed + fixed development scores | Yes: quality/TPOT | Existing 2 warmups + 5 speed runs; smoke separately |
| Partial diagnostics | Each round, selected representatives; native stats, CPU perf when CPU layers, GPU trace where supported | No | Existing 3 independent diagnosis repeats where scheduled |
| Energy | Candidates requiring comparable tertiary ranking; whole-package sampling separate from heavy trace | Conditional | Same workload/domain/window/sampling, record repeat coverage; use plan-10 configured repeats |
| Sustained | Representative final configurations | Separate 10-minute assessment | Only if not already implemented; do not alter feedback loop |
| Confirmation | Winning configs in each branch | Validation only, not F0 | Existing configured confirmation protocol; no silent change to 09a/10 |

Collect lightweight context (actual tokens, clocks/load evidence if permitted by clean profile) without enabling deep profiling. Do not combine independent repeats into an artificial timeline. If simultaneous CPU/GPU capture cannot be safely aligned or causes losses, store separately and mark cross-lane alignment unavailable. No all-candidate full GPU counter replay requirement.

## 5. Data flow and persistence

```mermaid
flowchart TD
  C[Existing C1 RunSpec] --> N[Clean benchmark + dev scoring]
  N --> T[Repeated partial trace]
  T --> E[Independent package energy when needed]
  N --> S[Existing raw store]
  T --> S
  E --> S
  S --> A[Existing normalizer + analyzers]
  A --> R[A2/A3 archive]
  R --> F[F0 feedback]
  F --> P[LLM or Basic policy]
  P --> V[C0 / CapabilityGate / existing expansion]
  V --> C
  S --> X[Read-only evidence projection]
  R --> X
  X --> H[Offline Dashboard HTML]
  X --> RG[Round graph projection]
  RG --> H
  X --> J[Configuration impact report after both branches finish]
```

Retain existing IDs/contracts. Proposed optional projection records (not replacements for original schemas):

| Record | Minimum keys |
|---|---|
| Environment | experiment_id, environment_hash, backend, driver/runtime/build/model/dataset/protocol hashes, device identity |
| Candidate | candidate_id, config_hash, matrix row/col IDs, requested/effective parameters, legal status/reason |
| Run | run_id, candidate_id, profile, repetition, workload_hash, phase, branch, status, raw manifest ref |
| Request | run_id, request_id, task_id, split, input/output tokens, timing source, request window, result ref |
| Event | event_id, run_id, request_id nullable, token/step nullable, start/end, clock_domain, event_type, resource/lane, kernel family, correlation_id nullable, artifact_ref |
| Observation | metric_id, value nullable, unit, denominator, scope/window, source, method, availability, validation, uncertainty, evidence_refs |
| Decision | round_id, branch, policy, F0 hash/ref, parent/anchor IDs, parameter deltas, proposal origin, retry/rejection, accepted/expanded IDs, stop reason |
| Round graph | Stable round/candidate/decision/proposal node IDs, branch, verified typed edges, source refs, state, authoritative incumbent ref; see 11c |

Evidence method and availability are orthogonal: `direct` / `derived` / `inferred` vs `available` / `partial` / `unavailable` / `unsupported` / `not_collected`. Verified derived does not mean causal. Source clocks, offset/calibration error and trace loss are explicit. Prefer canonical existing fields; adapter mapping can version the projection. Preserve source run identity on shared Round 0.

### 5.1 Proposed additive files

```text
src/edgellm/
  dashboard/                 # read-only projections and offline export
    export.py                # archive -> index + scoped datasets
    evidence.py              # links and registry projection
    round_graph.py           # read-only round/candidate/decision graph projection
    templates/               # reuse current HTML and local assets
      round_graph.js         # round navigation and layered graph interaction
      round_graph.css        # graph styling
  analysis/
    configuration_impact.py # reuse plan-10 analyzer, not a second ranker
    ...                      # existing normalization / timing / trace modules
configs/
  observability/             # optional registry / profile metadata, no search override
results/<experiment>/
  ...                        # existing raw manifests and artifacts unchanged
  observatory/
    index.json               # experiment/config/run/metric index, hash/source map
    summary.json             # bounded result projection
    round_graph.json         # node/edge index or equivalent embedded payload
    windows/                 # selected per-run timeline chunks (optional)
    dashboard.html           # offline report; embedded bounded summary + local JS
    evidence_registry.json   # availability, source, formula, coverage
```

Names are proposed; inspect actual repository and existing dashboard exporter first and extend it, rather than duplicate. Single-file offline export embeds bounded data; large traces use explicit optional offline bundle/window exports or existing read-only service. No CDN, no network-dependent runtime, no browser-side reparsing multi-GB raw logs. No backend/API required for first delivery.

## 6. Implementation order and gates

| Phase | Task | Deliverable / gate |
|---|---|---|
| 11A | Audit archive and current HTML; map 09 axis values and 10 evidence fields | Field→artifact/source map, no fabricated fields, capability probe ledger; baseline hashes unchanged |
| 11B | Versioned config & metric registry, read-only projection | Counts match planner/archives; missing values retain reason; existing replay unchanged |
| 11C | Dashboard Overview + Config Map + Round-to-Round Graph + Evidence | Working offline HTML from real archives; clickable round and lineage navigation, config diff and F0/trace drill-down; branch split and common budget; pass 11c G1–G5; no new benchmarking |
| 11D | Request timeline + resource/phase analysis | Four modes, window controls, event links, kernel families and CPU/GPU overlap validation; one real representative trace per available mode |
| 11E | Targeted trace gap closure | CPU perf on partial/CPU-only, package energy proof, native spec counters, supported ROCm traces; probe hardware counters before any use |
| 11F | Paired configuration impact + export and regression | Existing post-run report links to paired evidence; single-axis deltas, no causal claim for confounded pairs; test offline and browser |

**11C is the first deliverable; the interactive Round-to-Round Graph is mandatory, not a later optional chart.** It must work with currently archived data before 11E adds collectors. 11D/11E may iterate, but missing signals cannot block display of measured results.

## 7. Acceptance checklist

1. Rebuild 108×27 index from actual plan and legal mask. Reconcile legal/explored/failed counts with raw archive. Do not hardcode 1,728 if environment changed.
2. Read-only replay produces identical canonical IDs, ranking, recommendations and stop summaries; no old runs remeasured; held-out evidence never inserted into search F0.
3. Click any tested cell → candidate → run → request → available event/metric → original artifact. Unknown/partial relationships explicit; no synthetic kernel/token edges. A sample raw count and timing sum/union match independent calculations.
4. Window vs full-run aggregates reconcile with original events, denominator changes displayed. Selected event near window boundary handles n±2 safely. Clock mismatches do not fabricate overlap. No trace speed promoted to clean ranking.
5. LLM/Basic trajectory aligns common evaluated counts; Round 0 counted once for combined impact analysis; rejected proposals and expansion origin visible; confirmation separate. Compare only same environment/workload/protocol/scoring scope.
6. Power normalization uses actual generated tokens, validated package domain and coverage; no division by zero; missing energy cannot win by default. TPOT ties use authoritative comparator, not a frontend implementation.
7. Test offline HTML with real smoke and formal archives if available. Empty/unsupported/partial, no feasible candidate, long trace, different screen widths, keyboard step, export. Provide fixture-only tests separately labeled; never ship mock results as production evidence.
8. Pass 11c G1–G5: verified round transitions and parent/anchor edges, round jumping in both branches, older-parent links, duplicate/retry and rejected states, candidate/edge inspector and cross-workspace navigation; no invented lineage.
9. Update architecture docs 02 (matrix reference), 04/06 (read-only output branch), 10 (report source) and README. Do not change core execution flow.

## 8. References and limits

Design references inspected: CGRA `P1_MILESTONE_ACCEPTANCE_MATRIX.md` §E/F and `P1_CLOSURE_REVIEW.md` §3/4 (offline bundle, evidence registry, dynamic provenance limits); PPrefetch `粘贴的文本 (1)(20261126-134321).txt` (B1/B3 measurement scope, TPOT and kernel family evidence), `PPrefetch_Literature_Audit_and_Proposal_Guide_v0.1(1)(1).md` §13–14 (paired protocol and drift), `MEMORY_HIERARCHY_BANDWIDTH_REPORT(1).md` §7 (counter limitations). These guide the design, not evidence that NLP has these signals. Exact current 09/10 repository and dashboard HTML were not available in the mounted design package; 09/10 content in conversation governs this plan. Exact filenames, axis values, existing schema and tool support must be checked against actual repo before editing.
