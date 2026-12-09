# 12 · Overnight Consolidation Sprint — Coding Plan

**Status:** implementation assignment, not a completion statement.  
**Target:** prepare for design freeze on Friday, 2026-12-11.  
**Suggested execution budget:** 8 hours total including audit, hardware runs, and handoff; reserve the last 45 min for evidence and reporting.  
**Scope:** F8 On-device LLM Benchmarking Framework; reuse PPrefetch measurement/analysis code where verified. No kernel or runtime mechanism development.

Read `12_work_guide.md` and `12_technical_spec.md` before editing. The current checked-out repositories are the source of truth. The older 01–08 design documents and Plan 09a/10/11 are intent, not proof of implementation. Use existing repo commands and configuration schema; filenames in this plan are proposed output names, not assumed source paths.

## 1. Outcomes for this night

1. Identify what already works in NLP and what PPrefetch functionality can actually be reused; produce a small evidence-backed transfer matrix.
2. Deliver a minimum working vertical slice: existing raw diagnostics → normalized kernel/resource evidence → Analyzer → existing archive and Resources Dashboard, optionally F0 through its existing bounded projection if compatible.
3. Verify CPU offload diagnostics and memory accounting; probe APU package power without inventing unsupported counters. Integrate only verified capabilities.
4. Run a bounded real-hardware smoke using the pinned environment and existing profiles, and replay an existing LLM/Basic archive. Leave a reproducible handoff and prioritized freeze blockers.

**Not success:** more schemas without real data, a new framework, full search, or a simulated dashboard that looks complete. A narrower vertical slice backed by genuine evidence is preferred.

## 2. Unchanged contracts

- Preserve existing `G0/G1 → C0 CandidateProposal → CapabilityGate → C1 RunSpec → X/T → A0/A1/A2 → A3 Archive → F0 → SearchPolicy` ownership. The existing Runner, RuntimeAdapter, CollectorAdapter, Store, Analyzer and Dashboard remain the only production paths.
- Per round: config → clean speed + dev quality → independently repeated diagnostic profile on the selected candidates → archive/F0 → advisor or basic feedback → next config. Ranking uses clean measurements only. Separate energy sampling where supported; no Advisor process on the GPU during measurement.
- Preserve pinned hardware/backend/build/model family/draft model, workload/split, actual prompt selection, 32K target context capacity and 256 output-token cap. The Advisor context budget is a separate setting, not inference context capacity.
- Keep the current 108×27 search matrix and actual legal pool (previously reported 1,728). Derive enumerations from current resolved configs, not from old documents. No new axes, runtime port, quant conversion or search algorithms.
- Preserve existing Anchor selection and expansion contract (historically up to 2 anchors → up to 9 measured candidates); verify current implementation. LLM/Basic histories isolated; same baseline evidence if verified. No changes to budgets, ranker, scoring weights, stopping rules or profiles in this sprint. If current behavior differs from Plan 10, report it for explicit freeze decision, do not silently reconcile.
- Archived weighted scores are historical; Plan 10's pass rate → TPOT → comparable package energy ranking is a separately proposed/current rule to audit. No retroactive re-ranking. No fabricated scores, trace intervals or physical bandwidth.

## 3. Time-boxed work packages

Times are effort limits for the coding agent, not performance predictions. Work serially on hardware; begin the next task early if a gate passes. If behind schedule, drop optional features, not evidence and handoff.

| WP | Time window from start | Priority | Work | Exit gate |
|---|---|---|---|---|
| 12A | 0:00–0:45 | MUST | Inventory repos, clean/dirty state, current profiles, available tools and representative archive; locate PPrefetch reusable code and real artifacts | Transfer matrix + baseline commands/results, known blockers |
| 12B | 0:45–2:15 | MUST | Reuse kernel family classification, request-scoped dispatch/API/copy aggregation and interval accounting where possible | One genuine trace replay or small diagnostic capture; exact counts/duration checks; unknown/fused preserved |
| 12C | 2:15–3:30 | MUST | Audit and adapt existing CPU perf + memory monitors; actual offload gating and metric domain labels | Existing and/or real small capture; non-overlap / domain checks; explicit missing capabilities |
| 12D | 3:30–4:15 | MUST probe, conditional integration | Whole-APU power source capability; reuse lightweight sampler/integrator if source verified | Validated package source or explicit UNAVAILABLE; no GPU-only substitution |
| 12E | 4:15–5:30 | MUST | Connect verified Analyzer outputs to existing Resources view; small paired comparison export; preserve Feedback Graph and Inspector | Existing archive replay, clickable evidence, no rank or lineage changes |
| 12F | 5:30–7:15 | MUST | Real-hardware bounded smoke and archive regression; test F0 compatibility, verify actual tool scope | Hardware receipts and pass/fail report; no full search |
| 12G | 7:15–8:00 | MUST | Stop new experiments; run targeted regression, assemble handoff and freeze candidate | Review pack and reproducible commands |

### 12A — Transfer audit

- Locate the actual NLP and PPrefetch repo roots, current commits, working-tree status, available existing archives, current run entrypoints, and test commands. PPrefetch may be named `prefetch` / `PPrefecth`; do not assume a path or search the entire filesystem. Use user-provided workspace roots or a bounded workspace search.
- Find the current implementation of existing ROCm/CPU collectors, trace normalizer, kernel classification, energy sampler, Analyzer, F0 builder, Dashboard projection, score inspector and experimental manifests. Map PPrefetch donor files by symbol and tested behavior. Record source commit, relevant test or evidence, dependencies, and proposed smallest integration change. Read donor repo only.
- Inspect whether the latest code already implements each item; a confirmed existing feature is a completed audit outcome, not a task to duplicate.
- Verify current search/stop limits; if no reliable hard cap exists, DO NOT invoke the full feedback scheduler overnight. Use a bounded existing candidate-level smoke instead. Verify archived weighted vs lexicographic objective, actual 39-task dev split if still used, held-out isolation, trace repeats, energy rank, actual enabled axes and values. Do not fix design conflicts without authorization.
- Create a capability checklist using the template in the work guide. Mark `REUSE`, `ADAPT`, `ALREADY_PRESENT`, `BLOCKED`, `DEFER`. Distinguish implemented and observed evidence.

### 12B — Kernel diagnosis vertical slice

- Port only the reusable name classification/normalization, event-scoped aggregation or interval routines. Do not import MoE routing or custom sparse kernels. Preserve exact kernel names and raw event IDs; keep fused/ambiguous families intact.
- Reuse actual profiler output and existing parser. Calculate dispatch count, duration sum, median/max and per-token duration with explicit denominators; GPU active union only when timestamp domains and scope are valid. Separate GPU kernel/copy/API and overlap; do not claim sums are E2E or causal stalls.
- Native runtime prefill/decode and draft counts are distinct sources. Add phase attribution only when existing reliable boundaries/correlation exist. If not, retain request-level or run-level attribution and report unlocated stages. No llama.cpp changes.
- If no genuine trace exists, make at most a small bounded capture using the pinned toolchain. If unsupported or capture fails, archive failure, mark blocked and use verified available metrics rather than implement a new tracer.

### 12C — CPU & Memory

- Reuse existing collector interface. Inspect effective target/draft placement; when existing supported config actually executes model layers on CPU (including partial ROCm offload), enable CPU diagnostics via existing profile. Capture process scope and counter validity. For full GPU, optional host counters remain host-side, not proof of CPU model computation.
- Prefer existing `perf stat` and memory telemetry; `perf record` only on one diagnostic case if available and within budget. Verify kernel/permissions/event support; no sudo/policy modifications. Preserve raw files and exit codes.
- Separate logical model/KV bytes, process RSS/PSS, system/cgroup usage, driver VRAM/GTT allocation, explicit copies, and page faults. Never sum overlapping UMA domains or infer residency/I/O from allocation or fault counts alone.

### 12D — Energy gate

- Inspect current PPrefetch/NLP sensor discovery, sample source and domain; verify documentation/local evidence of whole package (CPU + iGPU). GPU-only sensors are displayed as GPU domain, never as package energy. Do not add ranking support until source and window coverage verified.
- If available, collect one short independent energy run and replay integral using actual output count. Do not mix deep trace with ranking energy. Existing ranker/profile unchanged. If unavailable, finish the probe and move on; do not spend remaining time reverse engineering sensors.

### 12E — Analyzer and Dashboard

- Build on existing trace summary and archive projection, not a second archive. Add a compact Resources breakdown with kernel family, scoped timing, CPU, memory and energy evidence, using available fields only. Prefer two same-protocol candidate/run selections; show a matched delta only for comparable evidence.
- Keep existing six workspaces and Round-to-Round Graph. Feedback Inspector defaults to archived total/component score (if present), measured Pass Rate/TPOT/energy, actual LLM reply/conclusion or Basic reason; hide raw JSON/long hashes behind Evidence. If already correct, verify only. No redesign of graph renderer/layout.
- Add one deterministic paired-analysis export for available same-protocol single-axis pairs. This is a small evidence table, not full post-run LLM synthesis, DB, or analytical prediction model. Reuse existing Plan 10 report code if already implemented.
- F0: expose new diagnostic summary only via the existing schema/version and token-budget projection, behind a new experiment opt-in or existing equivalent if it would change decisions. Replay default old F0 unchanged. No held-out labels in F0 and no raw trace dump to Advisor. If integration needs a breaking schema change, defer F0 change; keep analyzer output available for review.

### 12F — Real verification

Use the existing Hardware Smoke profile, not formal profiles, for development validation. Select one existing legal reference candidate, and if possible one legal candidate differing only in GPU layers or decoding. Maximum 3 distinct new diagnostic configurations total, maximum 1 clean/diagnostic repeat per smoke arm, 1 independent energy run per arm if needed. Reuse existing records where comparable. Do not increase output cap or relax quality gates. Use short existing smoke prompts, not a new benchmark dataset; actual input length distinct from 32K capacity.

Verify at least one GPU diagnostic capture, and CPU/partial-offload if supported. Replay both branches from the existing archive to validate scoring, lineage and decision evidence unchanged. If a bounded dual-policy end-to-end run is already supported and time permits, use identical verified baseline F0 and at most one new feedback round per branch, with existing configured per-round expansion capped safely (at most 9 per branch, separate from the 3 targeted diagnostic configs). Only launch this optional run if pilot timing predicts completion within remaining hardware window; otherwise decision replay is enough for this night's gate. No formal LLM superiority claim.

Before each launch record command, configuration identity, profile, remaining time, resource state and stop mechanism. On timeout stop only agent-owned processes, save partial raw logs and mark incomplete; never treat partial measurements as valid. No concurrent clean/diagnostic/Advisor workloads on same GPU. Hardware safety and lab policy override all targets.

### 12G — Freeze candidate and handoff

Produce the review pack specified in the work guide. Include an F8 coverage audit: runtime comparisons, Q8/Q4/2-bit coverage, context-length sweep, standard/n-gram/draft, 50-prompt task mix incl. QA/summary/tool/image, energy, 10-min thermal, trade-off table and latency-target recommendation. Distinguish original topic requirements from actual supported/tested subset. Do not claim MLPerf-derived results are official MLPerf scores. Do not implement missing runtime adapters tonight; propose smallest post-freeze evaluation and blockers.

At end, report GO / CONDITIONAL GO / NO-GO for **this sprint**, and separately for Friday design freeze. Real evidence must support statuses. A capability can be unsupported without failing the entire sprint if explicitly labeled and no invalid ranking or false conclusions rely on it. Missing mandatory GPU vertical slice is a NO-GO for that task, not a fabricated success.

## 4. Explicit non-goals

No PPrefetch bounded loader, Slot Bank, page mapping/reclaim, page-level prefetch, Cascade kernels, PhaseFrame runtime, full T5 analytical model, new GPU PMC infrastructure, custom kernels, kernel source modifications (manual or automatic), RSI, new search algorithm, new dashboard framework, second result store or second runner. No dependency/ROCm upgrades, invasive system tuning, data downloads unless already approved. Do not expand work just because time remains; use spare time for evidence, tests and reproducibility.
