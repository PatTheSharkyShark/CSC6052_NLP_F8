# 12c — Performance Evidence & Knowledge-Guided Feedback

## 0. Purpose and factual baseline

Make the existing feedback decision more interpretable and evidence-grounded. Preserve 09a's two goals: interchangeable policies and actual LLM vs Basic comparison, not a requirement for LLM superiority.

Reference inputs (inspect the actual files in the local repositories before editing):
- `advisor_analysis_review_pack.zip`, `reports/advisor_analysis/index.md`, `comparison.md`, `final-replay/round1-replay.json`: confirmed 160-character schema cutoff fixed, 64K YaRN/4096-token Advisor tested, complete structured reply; two live feedback rounds per branch, 27 evaluated per branch, valid proposals 4/8 LLM and 4/4 Basic. Smoke has 4 development questions, one speed repeat. It is not a formal performance comparison.
- The final replay uses parent-1 GPU activity peak 85.0% and explicit copy bytes 1,569,708,032 to motivate offload and KV changes. Those numbers alone do not establish the proposed mechanisms. Preserve as regression cases for interpretation quality.
- `LRV2_Review_20261208(1).zip`, `lrv2_session_campaign/MEASUREMENT_METHOD.md`, `lrv2_closure/NATIVE.md`: process/thread-scope perf, paired reduced event groups, interior interval bins, ROCpd duration distribution and interval union, phase-qualified events, explicit attribution limitations. These are methods to reuse, not NLP performance measurements. The archive does not contain all upstream implementation files; locate them in the PPrefetch repository and verify compatibility.

## 1. Frozen scope

| Item | Rule |
|---|---|
| SUT | Current pinned target/draft models, ROCm and llama.cpp build, 32K context, 256 output cap, workload and splits |
| Advisor | Current pinned model, 64K YaRN configuration, 4096 output tokens; keep existing schema incl. observations, bottleneck_hypotheses, conclusions, uncertainties, proposals |
| Search | Current 108×27 theoretical matrix and CapabilityGate legal pool; two anchors, existing expansion, no new search algorithm |
| Objective | Current resolved weighted score and hard gates; do not hardcode weights, scales, tie rules or missing-energy treatment in the guide; project config is authority |
| Execution | Clean benchmark and quality → independent diagnostic → energy when required → archive/F0 → policy → next configuration |
| Fairness | Same baseline, budget, measurement profiles and expansion; independent branch histories; same deterministic Analyzer available to both, Basic remains unchanged |
| Dashboard | Existing workspace and graph; render archived score, complete LLM conclusion, proposal and evidence; no new visualization framework |

## 2. Work breakdown (8-hour ceiling if scheduled as one sprint)

| Task | Budget | Deliverable / acceptance |
|---|---:|---|
| C0 Audit + baseline | 30 min | actual source/commit map; baseline tests; capability gaps; freeze current config and archive hashes; exact replay fixtures |
| C1 CPU evidence | 70 min | actual process-scope instructions/cycles/task-clock, IPC and core equivalents; running percentage and scope; real partial-offload capture; unavailable counters explicit |
| C2 GPU evidence | 65 min | qualified ROCpd or existing equivalent parser; count, duration distribution, sum/union, coverage and scope; raw-vs-derived reconciliation |
| C3 Phase + pair analysis | 55 min | valid request/phase windows or explicit unknown; same-branch single-axis pairs, units, differences and scope; no fabricated stage allocation |
| C4 Guide + F0 integration | 65 min | versioned guide in actual submitted prompt, computed evidence records and allowed values; preserve token budget and duplicate retry semantics |
| C5 Matched replay | 50 min | same F0, same pinned model/sampling/settings, old vs new prompt, rubric and actual responses; diagnose/fix systematic errors |
| C6 Fresh live test + UI | 105 min | bounded 2-round LLM/Basic smoke if not blocked; actual evidence→prompt→proposal→measurement lineage; final confirmations; dashboard inspection |
| C7 Handoff | 40 min | regression, independent audit, evidence-backed gate matrix, freeze decisions and reproduce commands |
| Total | 480 min | no time-padding; C7 reserved |

If wall time is insufficient, prioritize C0–C5 and a real F0→proposal→fresh measurement slice; mark incomplete live comparison as NOT RUN/PARTIAL, not PASS. No automatic extra experiment after budget expires. Stop new work at the handoff reserve. Do not start full formal evaluation while changing the guide.

## 3. Implementation sequence

### C0 — audit the real repositories
Find existing `collectors/perf.py`, `analysis/dispatch.py`, `analysis/resources.py`, `explorer/guided.py`, `explorer/local_advisor.py` (paths observed in earlier patches, verify actual HEAD). Locate phase extraction, profile dispatch, candidate fingerprint, comparison and impact report code. For each capability record source module, target seam, implementation status, tested evidence, missing items, transfer decision. Prefer adapting existing functions over introducing another registry/runner. No system-wide config changes, installs, privileged perf policy changes or package power settings without approval.

### C1/C2 — measure and derive, not guess
Implement the contracts in the technical spec. Use capability probes first; pair CPU event groups and verify coverage, never use node-wide counters as process attribution. Reuse retained GPU event tables/read-only ROCpd extraction; compute deterministic percentiles and interval union; preserve full raw event references. Classify only proven kernel families, keep ambiguous fused/generic names intact. Test empty input, overlaps, invalid timestamps, missing counters, mixed clock domains and unequal event coverage. Real captures required; fixtures prove math only.

### C3 — analysis layer
Use qualified native phase windows where available; otherwise retain capture-level results and native timing independently. Select single-axis pairs from the current branch plus shared Round 0, matched protocol and actual workload. Produce bounded evidence summaries for the Advisor; preserve complete analysis in archive. No held-out evidence or other branch data in F0. Prior 287-pair report remains offline unless explicitly approved as a common frozen prior for a different experiment.

### C4 — prompt composition and validators
Version `advisor_prompt_guide.md` as a static instruction module (suggest `prompts/performance_guide_v1.md`, actual path up to repository conventions). Deduplicate contradictory old instructions, preserve exact dynamic objective/allowed axes/fixed fields. Add guide hash, F0 hash, prompt hash, schema version and resolved model/sampling metadata to existing request archive. Keep 64K input+output+template+retry reserve accounting based on actual tokenizer. Evict history before instructions, objective, constraints or guide. Do not introduce a second model, RAG service or fine-tuning.

Validate proposed values with exact scalar types, actual parent, changed values, legality and full fingerprint against branch archive plus accepted proposals and pending expansion where applicable. Keep invalid raw outputs; existing bounded retry returns exact rejection reason and measured duplicate results. No silent repair of invalid values or heuristic substitution. Evidence checks: numeric references against cited candidate/metric, correct units and comparison direction; unsupported causal claims flagged by review, not automatically converted into facts. A reasonable exploratory hypothesis with limited evidence remains allowed.

### C5 — evaluate guide quality independently of search outcome
Matched replay: use at least three frozen F0 snapshots if available (early round, later history >32K, partial offload/duplicate or sparse evidence). Include old-vs-new instructions on the same serialized F0 and same model, context, output budget, schema, sampling and seed when supported. Reuse identical enriched F0 for prompt-only comparison; if testing enriched F0 separately, label as a different comparison. Archive each request/response and validation outcome. Prefer 2 repetitions per snapshot if budget permits, otherwise report one. No cherry-picking and no prompt tuning on held-out answers. Fixtures with planted overlap/missing/duplicate test deterministic validators; not evidence of real-world model quality.

Rubric: 0/1 for each of (a) cited value belongs to named parent and scope, (b) no invalid inference from peak/sum/copy counts, (c) claim vs hypothesis distinguished, (d) proposed change has plausible mechanism and trade-off, (e) target metric and falsification check specified, (f) legal/new configuration, (g) existing score/quality rule respected. Report each dimension and numerator/denominator across ALL attempts, initial and post-retry separately. Human or independent reviewer must inspect semantic claims; deterministic code checks objective values and legality. Do not require guide to improve every score or LLM to beat Basic. No success claim if a known false assertion survives as an accepted measured fact.

### C6 — live validation
Use a new experiment ID; 9 verified common seeds + two rounds of at most 9 new measured candidates per branch, no more than 45 nominal candidate measurement slots total including shared seeds. Existing hard limits enforced; if fewer accepted proposals or early stop, report actual counts and reason. Reuse existing smoke profile and compare matching cumulative candidate counts. Select diagnostic cases including a real partial-offload configuration if legal; capture CPU PMU evidence in a live Advisor request. Serial workloads; Advisor not running during benchmark or energy capture. Independent final confirmation under existing Smoke protocol. Evidence links use recorded event/round/run IDs and timestamps, not file mtimes alone. Verify complete dashboard renders new run/score/analysis; raw JSON stays collapsed.

## 4. Acceptance gates (all mandatory except documented conditional capabilities)

| Gate | Test / evidence required |
|---|---|
| G0 | Config/protocol/old archive preservation; actual source and transfer audit |
| G1 | Real process-scope CPU counts with paired coverage; IPC/core equivalents correct; unsupported events explicit |
| G2 | Real GPU event replay + new capture, counts/quantiles/sum/union independently reconciled |
| G3 | Phase assignment only with qualified boundaries; unknown events and coverage shown. Exact attribution conditional on available evidence, not invented |
| G4 | Same-branch pair analysis, matched protocol and correct differences; no cross-branch/held-out leakage |
| G5 | Actual Advisor request contains guide version and new evidence; raw output, usage, finish, validation/retries archived |
| G6 | Replay evaluation with complete results and reviewer rubric; illegal/duplicate proposals never enter measurement; no unqualified scope claims marked verified |
| G7 | New live LLM/Basic comparison with measured anchors, identical baseline and bounded budgets, actual confirmation; report incomplete if blocked |
| G8 | Dashboard shows score/conclusion/proposals/evidence; configuration impact report from both completed branches if enabled; regression results and reproduction commands |

Formal experiment is a subsequent stage using the predeclared full development set, repetitions and independent held-out confirmation. Do not use smoke outcomes to claim statistically meaningful speedup.

## 5. Handoff package

Reuse one review directory, e.g. `reports/plan12c/`: `00_summary.md`, `transfer_audit.md`, `metric_coverage.csv`, `implementation.patch` (or commit IDs), `replay_comparison.json` and `.md`, `acceptance_status.json`, `live_verifier.log`, `regression.log`, `configuration_impact_report.md` (if both branches complete), actual browser screenshot and `reproduce.sh`. Each gate includes status PASS/PARTIAL/BLOCKED/NOT_RUN, source evidence, exact command, known limitations. Keep raw references, do not copy enormous traces unnecessarily. Review reports should not become a substitute for executing the planned tests.
