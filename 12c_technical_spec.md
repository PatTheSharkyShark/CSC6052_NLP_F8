# 12c Technical Spec — trace → evidence → F0

All names below are suggested logical fields, not claims about current repository schema. Extend existing normalized records compatibly. Preserve nulls and legacy readers. A field has scope, source and quality independently of value. Do not reimplement an existing analyzer if equivalent functionality exists.

## 1. Measurement matrix

| ID | Metric | Source | Scope / normalization | Priority |
|---|---|---|---|---|
| CPU01 | instructions, cycles | perf stat reduced group, verified server PID/TIDs | scaled counts in matched covered intervals | P0 |
| CPU02 | task_clock_ms | process perf | summed thread CPU service, not wall time | P0 |
| CPU03 | IPC | instructions/cycles | same group, same coverage; positive denominator | P0 |
| CPU04 | delivered_core_equivalents | task_clock_ms / wall_ms | same interval; if only interior bins/full window, label lower coverage and not exact | P0 |
| CPU05 | branch count, misses, MPKI | matched reduced PMU group | misses ×1000 / instructions only if instruction count matches scope/window and coverage | P1 |
| CPU06 | faults, context switches, migrations | perf | counts per declared process/window | P1 |
| CPU07 | CPU hotspot/IBS | existing sampling collector if supported | samples, not blocked-time fractions; unresolved symbols explicit | P1 |
| GPU01 | dispatch_count | ROCpd / existing rocprof trace | valid event rows, per device/queue/window | P0 |
| GPU02 | duration_sum_ms | sum(end-start) | can exceed wall due overlap | P0 |
| GPU03 | active_union_ms | union of dispatch intervals | single device, qualified window | P0 |
| GPU04 | duration_p10/p50/p90/p99_us | individual dispatch durations | declare exact quantile method, count; no per-family percentiles from averaged data | P0 |
| GPU05 | active_ratio | active_union_ms / window_ms | same qualified window, 0–1, not compute occupancy | P0 |
| GPU06 | uncovered_ms | window_ms - active_union_ms | unknown cause; not CPU launch time | P0 |
| GPU07 | dispatches_per_output_token / step | qualified decode dispatch count / native tokens or steps | do not use SSE chunks; denominator/scope documented | P0 when qualified |
| GPU08 | family breakdown | existing classifier + verified mapping | counts, sum, quantiles; fused/unknown preserved | P0 |
| GPU09 | API/copy/sync | correlated HIP/HSA events | explicit bytes, direction, duration, count; no physical DRAM traffic inference | P1 |
| PH01 | request/prefill/decode duration | native runtime timing | native boundaries/definitions | P0 |
| PH02 | draft counts/acceptance, steps | native response/log/metrics | same request, numerator and denominator definitions | P0 |
| PH03 | GPU/CPU phase attribution | verified clock alignment | fully enclosed events/bins or separately documented clipping for interval union | conditional P0 |
| MEM01 | RSS/PSS/HWM, VRAM/GTT | procfs/runtime/driver | distinct measurement domains; no addition into physical UMA total | P0 reuse |
| MEM02 | logical model/KV bytes | validated model metadata and cache geometry | allocation vs logical live tokens distinct; exact layout/padding or mark estimate | P1 |
| ENERGY01 | package J/100 tokens | existing validated independent energy profile | request integral / actual output tokens ×100, same domain/protocol | P0 reuse |

Do not add cache/TLB, hardware bandwidth or Roofline research if counters unsupported. Keep uncollected and unsupported separate.

## 2. CPU attribution

- Locate verified engine PID and existing worker threads after startup. Record attach timestamps, PID/TIDs, process identity, inheritance setting, perf version, event group, event enabled/running time and interval bins. If attaching with no inheritance, newly created threads may be missed. Use existing permitted attach or command-scoped method; record its different scope. CPU-only and partial offload require diagnostic perf; for full offload, collect CPU host activity only if existing profile permits and label it, never assume zero CPU work.
- Prefer reduced groups to limit multiplexing. Use same coverage for ratios. Report running percentage and scaling; do not treat poor coverage as qualified evidence. Proposed conservative gate: >=90% running for both paired events, subject to calibration and fixed before comparison. Below gate retain measured counter record but mark ratio low-confidence/unavailable. Do not silently sum process, worker, node and nested command scopes.
- `IPC = instructions / cycles`; `core_equivalents = task_clock_ms / qualified_wall_ms`; `branch_mpki = 1000*branch_misses/instructions` only with comparable interval/group. Effective CPU frequency optional, only after validating cycles semantics and same thread service scope. Do not label IPC as utilization or low IPC as a memory bottleneck. High core equivalents alone do not prove speedup.

## 3. GPU attribution

Read existing ROCpd SQLite tables with actual schema inspection or current equivalent parser. Reject invalid durations and unresolved timestamps, count rejections. Group by device and actual capture. For sorted intervals, merge overlapping/touching intervals before computing union. Use a common window only if timestamp domain, request association and start/end boundaries are verified; clip intervals for window union explicitly and count boundary crossings; for phase counts and duration quantiles prefer fully enclosed events (LR-V2 approach). Store raw/counted/unknown counts and denominator. Never combine intervals from unrelated captures. `sum >= union`, `union <= qualified window`, ratios in bounds subject to timestamp rounding; fail or flag violating records. Kernel duration percentiles are per dispatch, not request latency percentiles. Use documented quantile interpolation (e.g. linear), identical across comparisons. Name matching alone cannot assign generic matmul to QKV/FFN or softmax to sampling; classify unknown/fused separately; sum family counts reconcile to valid count.

## 4. Phase evidence and normalization

Prefer native request timestamps plus calibrated clock mappings to align perf bins, ROCpd dispatches and native phase boundaries. A total prefill/decode duration alone does not supply absolute event boundaries. Do not infer target verify from draft `dur(b,g,a)`; keep refresh/generation/update scope separately and verify only with supporting evidence. Phase-qualified events need matching request/run ID, clock-domain alignment and containment. Report interior coverage, boundary-excluded and unknown event counts. If no reliable alignment, retain capture scope and native timings independently; use selected standard/ngram/draft paired diagnostics without assigning fictitious phase durations. No source/kernel instrumentation required in this sprint.

## 5. Comparative evidence

For each single-axis pair require identical fixed config/workload, runtime/build/model family/revision (quantized artifact legitimately differs for quant axis), scoring version, split, profile and comparable metric domain; verify actual effective settings and candidate fingerprints. Compare medians under the same repeat protocol. For metric x, `delta = child-parent`, `relative_delta = delta/abs(parent)` if finite nonzero. Pass fraction convert to percentage points only for display. Preserve repeat count, variability and sign conventions; label smoke as descriptive. Multiple changes are observational, not single-axis attribution. Shared configurations may appear in multiple pairs; do not count as independent samples. Use only shared R0 + current branch before decision time. Filter and rank bounded pair summaries by relevant axis/parent and validity; retain entire offline evidence separately. Do not turn a median across heterogeneous pairs into a guarantee for a specific parent.

## 6. Proposed evidence shape (illustrative, no measured values)

```json
{
  "evidence_id": "run/request/metric-key",
  "candidate_id": "full-config-id",
  "run_id": "diagnostic-run-id",
  "metric": "gpu.dispatch.active_union_ms",
  "value": null,
  "unit": "ms",
  "scope": "capture",
  "window_id": null,
  "method": "derived",
  "status": "not_collected",
  "coverage": {"valid_events": null, "total_events": null},
  "source_refs": [],
  "limitations": ["No qualified intervals supplied"]
}
```

Method: direct/derived/inferred; status: available/partial/unavailable/not_collected/unsupported/invalid. Unknown is not zero. Do not emit all raw events in F0. Prefer compact typed records using existing `verified_resources` plus optional same-branch pair summaries. Key meanings/units supplied by guide + metric metadata. Maintain existing prompt schema unless necessary to add optional evidence identifiers. Do not make free-form rationale the authority for ranking.

## 7. F0 and retry contract

- Static: system task, guide version/hash, actual allowed axes, fixed fields, objective and constraints, output contract. Dynamic: same branch measured rows, qualified resource summaries, paired evidence, known duplicates/invalid reasons, budget. Delimit dynamic JSON as data, not instructions; no tool/log text can override fixed rules.
- Actual Advisor tokenizer measures entire template+prompt. 65,536 capacity, 4,096 max output, existing safety/retry reserve; count retry content before submission. History selection per existing ranked/recent/worst rules, dedup and never truncate a record/JSON string. Archive selection and exclusions. Keep benchmark cap 256 independent.
- Archive raw response, finish reason, parsed response, submitted prompt hash, token usage, guide/F0/schema versions, accepted/rejected reasons, resolved params and run links. Existing bounded retry only; no unbounded model loop, no silent invalid-value repair. On budget exhaustion use actual valid subset and record stop reason.

## 8. Tests

Fixtures: overlapping GPU intervals [0,4],[2,6] → sum 8, union 6 (same arbitrary time unit); invalid end<start rejected; crossing boundary not silently assigned phase; empty/zero denominator produces unavailable; matched perf 2e6 instructions/1e6 cycles → IPC 2; 200 ms task-clock / 100 ms wall → 2 core equivalents; branch isolation; mismatched profiles/units rejected; allowed scalar mismatch and duplicate fingerprints rejected; missing energy not zero; real response over 160 characters preserved; no truncation; full request hash and raw/parsed equality; round provenance ordering from archive metadata. Add real smoke proof separately. Reuse existing tests and serializers; no new independent scoring implementation.
