# 12 · Coding Agent Work Guide

Read alongside `12_overnight_coding_plan.md` (tasks and scope) and `12_technical_spec.md` (contracts/acceptance). This guide is an operating procedure for a bounded 8-hour unattended session on the user's machine, not permission to alter system configuration or run unbounded jobs.

## 1. Start procedure

1. Identify repo roots, branch/commit, `git status --short`, existing instructions (`AGENTS.md`, README, local docs) and current tests. Honor project instructions and preserve user modifications. Never stash/reset/rebase/clean/delete or overwrite unrelated work. If commits are allowed by local policy, make small scoped commits on the working branch; do not push or change branches without permission. Otherwise preserve the diff.
2. Locate the PPrefetch donor repo using configured workspace roots. Read only; record exact donor commit and paths. If inaccessible after a bounded search, mark `BLOCKED_DONOR_UNAVAILABLE`, continue with NLP's existing implementations, and do not pretend migration occurred. Confirm code licensing/ownership compatibility before copying; prefer a minimal adapted function with tests over importing an entire donor subsystem.
3. Identify the existing archive matching the prior demo (`amd_feedback_10_weighted_v1` if present), one actual hardware smoke artifact, pinned executable/model/dataset manifests, legal pool and current run profile settings. Record actual run/experiment IDs and whether archives are directly comparable. Never overwrite or backfill old raw records. Use a new experiment ID for new measurements and existing artifact layout.
4. Run baseline targeted tests and existing offline dashboard generation/replay command; record failures before modifications. Capture initial representative screenshot if browser tooling exists. No network dependency for dashboard. Check free storage, memory, active processes, GPU state, and local profiler tools. Record availability/permissions rather than changing them.
5. Establish a session start time using monotonic elapsed time for budget. Create or reuse a single session report directory under the existing reports/results convention (suggested `reports/plan12_overnight_<timestamp>/`). Set aside last 45 min for handoff. Do not start tasks that cannot fit. All suggested filenames below may map to equivalent existing outputs; record mapping in the index.

## 2. Work log and transfer matrix

Maintain a concise append-only `worklog.md` with UTC or offset-aware timestamps, WP ID, command/test, outcome, touched files, artifact references, elapsed budget and next step. Use `PASS`, `FAIL`, `BLOCKED`, `DEFERRED`, `NOT_RUN`, not vague "done". Record a blocked task within its timebox; proceed to next independent task. No endless debugging loops.

`transfer_audit.md` should contain:

| Capability | Donor repo@commit:path:symbol | Donor validation/limitations | NLP existing path/symbol | Decision | Minimal change | Real verification | State |
|---|---|---|---|---|---|---|---|
| Kernel families / intervals | actual | actual | actual | ALREADY_PRESENT / REUSE / ADAPT / BLOCKED / DEFER | actual | artifact/run reference | actual |
| CPU perf / effective offload | | | | | | | |
| Memory domain accounting | | | | | | | |
| Telemetry / package power | | | | | | | |
| Paired comparison / reporting | | | | | | | |

Include an inventory of current objective function/weights, hard caps/stop conditions, Round 0 and anchor count/expansion, F0 schema/token policy, formal/smoke/confirmation protocols, enabled axes/actual legal count, device/runtime/models/splits. For each: intended design, actual code/config, observed evidence, discrepancy and required freeze decision. Read exact current code before claiming compatibility. Do not invent donor module names or infer feature implementation from README.

## 3. Integration rules

- Prefer this pattern: existing adapter/collector → raw file → existing normalizer/analyzer → additive normalized fields → existing archive projection. Do not add a parallel route for one experiment, independent DB, or broad refactor. Reuse current configuration schema and plugin registrations. If a change requires runtime/kernel modification, stop that task.
- New summary fields are nullable and versioned if needed. Existing archive must load without migration. Historical score is authoritative; no recomputation just to fill UI. Preserve old F0 projection by default unless existing opt-in behavior explicitly enabled in a new experiment. Newly measured metrics must carry provenance and comparison eligibility. Keep clean results immutable.
- Each patch: add focused unit test(s), replay actual archive, then record one test command and evidence. If hardware unavailable, tests may verify synthetic edge cases only; label fixtures and distinguish them from true device validation. No mocks in production results.
- Reuse native profiler and log parsing with the actual installed version. Probe support first; no assumed flags or PMCs from other versions. No kernel edits, no compiler or driver upgrades. No global cache eviction, root permission changes, power/clock tuning, or killing unrelated users' processes.

## 4. Hardware execution protocol

Run experiments sequentially. Existing smoke profile is authoritative; if it differs from design docs, log the actual settings. Do not tune formal settings during smoke. Benchmark with profiler off, diagnostics separately, energy separately. Record actual prompt/output tokens, native timing scope, request boundaries, active device and actual offload. Record model startup/caching policy and clock/temp/background load if accessible. Advisor must be stopped or idle with no GPU co-tenancy during measurement, verified from available process/runtime evidence.

Suggested execution sequence, conditional on availability:

| Step | Existing route/profile | Evidence expected | Stop / fallback |
|---|---|---|---|
| 1 | Replay prior genuine trace | Raw to normalized counts, family table, source references | No trace → bounded capture if available |
| 2 | Reference clean run | Native speed, dev smoke result, request metadata | Failure → retain log; at most one safe retry |
| 3 | Same config diagnostic | Actual GPU trace / CPU if applicable | Unsupported tool → explicit failure/missing state |
| 4 | One legal partial-offload or decoding variant | Matched clean + diagnostic on same protocol | Invalid configuration → choose another existing legal pair, or skip |
| 5 | Separate energy sample, only if domain verified | Power samples + integration receipt | No package sensor/window → UNAVAILABLE |
| 6 | Existing two-policy archive replay | Round graph, counts, score, actual decisions, F0 isolation | No new formal experiment necessary |

The targeted new diagnostic cap is 3 distinct configs; optional one-round-per-branch feedback smoke is permitted only if the existing scheduler has enforceable limits, and must fit the 8h overall session. If no hard budget exists or runtime seems slow, DO NOT run unbounded search. New full 32K input sweep, formal five-repeat campaign, full 1,728 pool and 10-min thermal experiments are outside tonight's required execution. Freeze planning may list them.

## 5. Acceptance and review discipline

- Save exact shell commands and current working directory (redact secrets) used to reproduce. Do not put credentials, auth headers or private dataset answers in reports or dashboard.
- All test results include exit code, number of tests, and log path; hardware claims include run IDs and raw evidence. Distinguish pre-existing test failures, regressions, and tests not run.
- Check source-of-truth totals: raw dispatch count vs family buckets incl. unknown, duration sum, clock alignment, requested vs effective config, actual token counts, zero vs unavailable, and score/proposal lineage unchanged. Any regression affecting ranking, isolation, or clean measurement is blocking. Revert only agent-authored change if safe, not user's changes; otherwise clearly report and leave a minimal patch.
- Browser check existing Feedback and Resources at 1440×900 and 1920×1080 if available. No raw JSON by default in Feedback, compact score and actual reply, no graph overlaps introduced, evidence links resolve. Screenshot actual archive; if browser unavailable, label not run and save deterministic projection tests. No invented screenshot.

## 6. Morning review pack (mandatory)

Use one `index.md` with real relative paths, commands, commit/diff references and statuses. Prefer links to existing immutable artifacts over copying large traces. Suggested filenames:

| Artifact | Contents |
|---|---|
| `00_summary.md` | 1-page objective, actual outcomes, failures, next steps and GO/CONDITIONAL GO/NO-GO |
| `transfer_audit.md` | Donor/target map, current design/config inventory and discrepancies |
| `worklog.md` | Timeboxed execution history and decisions |
| `changes.md` | Touched source files, reasons, commit(s) or patch/diff summary, known risks |
| `tests.md` | Baseline and after tests, real hardware receipts, exact commands/exit codes |
| `trace_matrix_status.csv` | Metric ID, scope, source, availability, validation, artifact reference and limitations |
| `paired_comparison.csv` | Comparable measured pairs only, with axis/delta/repeat IDs; empty with reason if none |
| `dashboard_review.md` | Existing archive used, changes, screenshot links if available, known UI gaps |
| `freeze_candidate.md` | Proposed locked design, unresolved decisions and F8 deliverable coverage |
| `reproduce.sh` or equivalent commands | Safe bounded replay/smoke commands using actual repo CLI; no hardcoded secrets or destructive actions |

`00_summary.md` must answer: What was the target? What was actually implemented vs reused? Which real hardware run validated it? What still fails? What should the user approve on Tuesday? What can be frozen by Friday? State when tasks are not completed. List scope changes/assumptions explicitly.

`freeze_candidate.md` should separate fixed-in-code behavior from proposed decisions. Include exact matrix/profile/ranking/budget/stop definitions as observed, hardware limitations, experiment schedule estimate based on measured elapsed smoke duration (state scaling uncertainty), and the smallest remaining course deliverables. Prioritize formal data and reproducibility over further engineering. Do not declare a final freeze on the user's behalf.

## 7. Stop rules

Stop new feature work at 7h15m or earlier if needed to leave a 45-minute handoff window. Stop hardware runs before the handoff window. If a task is blocked for ~30 minutes without a clear path, record the blocker and move on. Never bypass permission or safety checks. Do not broaden scope even if ahead of schedule. A verified partial implementation with clear limitations is preferable to an unverifiable completion report.
