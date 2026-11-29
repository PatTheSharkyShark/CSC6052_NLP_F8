# 11b · Trace & Analysis Capability Matrix

Status: requested capability inventory, NOT a claim of current implementation. Priority P0 = surface existing validated data / minimum course delivery; P1 = targeted extension where supported; P2 = optional only after a demonstrated gap. Collectors are candidate sources; confirm pinned runtime/tool versions, device privileges, event definitions, timestamp domains and coverage. All missing values null + reason. No new kernel or invasive tracing required.

Profiles: B clean benchmark, Q development quality (clean), D repeated diagnostics, E independent lightweight energy, S sustained 10-minute, V final confirmation. B/Q/V speed/quality only when comparable; E ranks only if validated whole-package domain; D never ranks speed. All per-token denominators are actual output tokens in the declared window, not max output or SSE chunks.

| ID | Layer | Metric / event | Unit / granularity | Source candidate | Profile / priority | Scope and interpretation |
|---|---|---|---|---|---|---|
| B01 | Request | Start/end, actual prompt/output token count, EOS/finish reason | ns, counts / request | Native HTTP usage/timings, request log | B D V / P0 | Explicit source and boundary; client stream chunks not token count |
| B02 | Prefill | Prefill wall time, throughput | ms, tok/s / request | Native timings | B D V / P0 | Actual processed vs cached tokens if available |
| B03 | Request | TTFT, end-to-end latency | ms / request | Client monotonic + native event | B D V / P0 | Distinguish first chunk vs true token; retain both scopes |
| B04 | Decode | TPOT, decode TPS, decode duration | ms/token, tok/s, ms | Native timings | B D V / P0 | Record formula, token count, window; use B only for rank |
| B05 | Statistics | Median/min/max/IQR or MAD, repeat count, valid count, failures | per candidate | Analyzer | B V / P0 | Small n descriptive; no false p99 precision |
| Q01 | Quality | Pass count, total, rate; per-task outcome and task-native score | count, %, score | Existing MLPerf-derived scorer | Q V / P0 | Dev vs held-out isolated; same task IDs/score version |
| Q02 | Quality | Category coverage, failures/parse errors, output length | count / task | Evaluator | Q V / P0 | No averaging incomparable raw task metrics |
| R01 | Runtime | Model load/warmup/startup duration; actual backend/offload | ms, layer count | Runtime log/manifest | B D / P0 | Startup separate from timed request |
| R02 | Runtime | Prompt-cache hits/reused tokens, KV allocated capacity | tokens, bytes | Native stats | D / P1 | Only if exposed; distinguish capacity vs used |
| S01 | Speculation | Draft proposed, accepted, rejected, verify steps | counts / request or step | HTTP stats and `/metrics` | D / P0 | Preserve counters by source; native field/version checks |
| S02 | Speculation | Acceptance ratio, per-position accepted, tokens/verify | %, count, ratio | Native stats/counter deltas | D / P1 | Correct denominator, no division by zero, no token-ID claims |
| S03 | Speculation | Draft refresh/generate/state update | ms / request | Native `dur(b,g,a)` logs | D / P1 | Same process before/after; not target verify time |
| S04 | Speculation | Target verify, recovery/replay, acceptance events | interval/events / step | Native logs / reliable boundaries | D / P1 | Only observed stage bounds; otherwise unlocated |
| S05 | Speculation | Effective speed change vs standard | ratio, delta TPOT | Matched clean pair | B / P0 | Same config except decoding; actual output quality retained |
| G01 | GPU runtime | HIP/HSA API names/counts/durations | us / event | rocprofv3 | D / P1 | API wall intervals; not additive GPU time |
| G02 | GPU execution | Kernel name, ID, queue/stream, correlation, start/end | ns/us / dispatch | rocprofv3 | D / P1 | Raw correlation, request attribution only when verified |
| G03 | GPU execution | Kernel family, count, total duration, median/p95 dispatch duration | count, ms, us | Normalizer | D / P1 | Attention, Q/K/V/O projection when separable, GEMM/GEMV, activation/norm, sampling/head, copy, other; fused stays fused |
| G04 | GPU execution | Active interval union, overlapping time, intra-lane gaps | ms, % declared window | Trace interval analyzer | D / P1 | Not physical CU occupancy; gaps not proof of launch starvation |
| G05 | GPU execution | Grid/workgroup, waves, VGPR/SGPR/LDS | per dispatch | Trace/counter metadata | D / P2 | Only where tool exposes valid fields |
| G06 | GPU execution | CU/wave utilization, occupancy, cache hit/miss, physical read/write bytes, bandwidth | %, bytes, GB/s | ROCm counters/Compute Profiler | D / P2 | Probe each metric on gfx1151; PPrefetch PMC failure means no assumed availability; no derived logical bytes labeled hardware |
| G07 | GPU synchronization | Explicit wait/sync event, copy start/end | us / event | HIP/HSA/API/copy trace | D / P1 | Causal wait only if explicit dependency; time overlap tracked |
| C01 | CPU | Cycles, instructions, IPC, CPU task-clock | counts, ratio, ms | perf stat | D / P1 | Process/tree scope; multiplexing and time enabled/running recorded |
| C02 | CPU | Minor/major faults, context switches, migrations | count / run | perf stat / procfs | D / P1 | CPU-only or partial offload required by plan 10; CPU faults ≠ GPU faults |
| C03 | CPU | Sampled call stacks, CPU function hotspots | samples / thread | perf record | D / P1 | Sampling distribution, not exact function duration |
| C04 | CPU | Sched switch/wakeup/runnable delays | events, us / thread | perf sched / tracepoints if allowed | D / P2 | Requires supported event and permissions; no invented spans |
| M01 | Memory | RSS/PSS/process-tree, system/cgroup current and peak | bytes / sample or peak | procfs/psutil/cgroup | B D / P0 | Exact domain and aggregation; don't sum shared pages twice |
| M02 | Memory | VRAM/GTT/UMA allocation and reported usage | bytes / sample | AMD SMI/sysfs | D S / P1 | UMA regions not disjoint physical DRAM totals; no claim of residency from mapping |
| M03 | Memory | KV logical capacity/used bytes, weights size | bytes / config or request | GGUF/runtime shape metadata | D / P1 | Logical demand vs actual residency/traffic explicitly different |
| M04 | Memory | Explicit H2D/D2H/D2D copy count/bytes/duration | count, bytes, ms / event | rocprofv3 | D / P1 | Zero-copy accesses can have no explicit DMA event |
| M05 | Memory | Allocation/free, KFD map/unmap/migration | count, bytes, events | ROCm/KFD trace if supported | D / P2 | Allocation/map/migration distinct; no inference of page identity or pinning |
| M06 | Memory | File reads, process I/O, page-cache pressure | bytes, counts / process/window | procfs/perf/BPF where permitted | D / P1–P2 | Logical reads vs block I/O vs actual fault distinguish; no global cache eviction |
| M07 | Memory | Logical bytes per token / effective scan rate | bytes/token, GiB/s | Model geometry + measured scoped stage time | D / P2 | Explicit derivation/assumptions; not DRAM hardware bandwidth |
| P01 | Telemetry | GPU utilization, GFX/memory/CPU frequency | %, MHz / sample | AMD SMI / OS | D S / P0–P1 | Sampled utilization, not instantaneous occupancy; detect clock drift |
| P02 | Telemetry | GPU/APU/CPU temperatures, throttle indications | °C, flags / sample | AMD SMI / hwmon | D S / P1 | Sensors named, clock/TPS co-trend not sufficient causal proof |
| E01 | Energy | Whole APU package power samples, sampling interval/coverage | W, ns, % / sample | Validated package sensor | E / P1 | Verify CPU+iGPU package coverage; GPU-only not package |
| E02 | Energy | Average/peak sampled power, integrated J, J/100 actual generated tokens | W, J, J/100 tokens / request | Energy analyzer | E / P1 | Integral over request boundaries, same domain/protocol; missing not zero |
| E03 | Sustained | Window TPS/TPOT, clocks/temp/power over 10 min | series | Native + telemetry | S / P1 | Report initial vs later windows, load state and scope |
| A01 | Attribution | Phase/stage event link, source evidence ID | IDs and confidence | Native bounds + correlation | D / P1 | Direct/derived/inferred separate; no guessed token identity |
| A02 | Attribution | Unattributed wall intervals and overlap | ms / request | Interval analyzer | D / P1 | Report unknown; no forced 100% pie decomposition |
| A03 | Trace health | Captured events, drop/loss status, start/end, clock domain, alignment error, tool version | counts, status | Collector receipt | D E / P0 | Unknown loss ≠ zero loss; invalid alignment means separate lanes |
| A04 | Experiment | Workload/protocol/build/config fingerprints, actual execution order, co-tenancy | IDs / metadata | Manifest | All / P0 | Comparable strata, preserve independent repeats and actual order |
| A05 | Feedback | Round, proposal/anchor/expansion origin, F0 hash, duplicates/retry, stop | IDs, counts, time | Existing decision logs | All / P0 | Provenance and policy overhead; no held-out in F0; source for [round graph](11c_round_transition_graph.md) |
| A06 | Impact | Single-axis paired deltas, number of matched pairs, spread and evidence refs | delta, count | Plan-10 analyzer | Post-run / P0–P1 | Same protocol & other knobs; multi-variable evidence associative only |

## Metric registry record (illustrative; no fabricated values)

```json
{
  "metric_id": "G04.active_union_ms",
  "value": null,
  "unit": "ms",
  "availability": "not_collected",
  "method": "derived",
  "scope": "selected_request_window",
  "denominator": null,
  "profile": "diagnostic",
  "run_id": null,
  "source_refs": [],
  "validation": "not_run",
  "missing_reason": "no verified dispatch intervals in selected window"
}
```

Preserve metadata before collecting new signals. Conditional collection avoids profiling unsupported modes or spending all budget on counters. For NVIDIA in a separate future environment, map Nsight Systems/Compute and NVML sources to the same registry without assuming equivalent metric semantics; no GPU-only power substitution for whole-package energy. AMD is the only required hardware gate in this plan.

Round graph evidence navigation: A05 decision/expansion provenance links to the actual F0 and archived run IDs. Candidate selection opens available diagnostic repeats and request/event evidence; missing parent/anchor links stay unknown. See [11c](11c_round_transition_graph.md).
