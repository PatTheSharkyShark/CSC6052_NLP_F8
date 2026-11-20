# 02 — Configuration Matrix & Tracer Matrix

## A. Goals → experiments → measurements → tools

| Suite | Research goal / experiment | Vary / hold fixed | Primary data | Optional diagnostic trace | Collector / evaluator |
|---|---|---|---|---|---|
| **E1 Runtime** | Same SUT and prompts across engines | Runtime/backend; fix SUT, quant recipe when comparable, generation | TTFT, prefill/decode TPS, process peak RAM, failure rate | GPU launch gaps, HIP/HSA API cost, kernel durations | `llama-server`/native timing; `rocprofv3` |
| **E2 Quantization** | Q8 vs Q4 vs 2-bit on same SUT | Exact quant format and calibration; same tasks | TPS, RAM, task accuracy, energy | Memory traffic/cache utilization, kernel timings | `llama-bench`, MLPerf-derived evaluators; optional ROCm Compute |
| **E3 Context** | Scale actual input: 512/1024/2048/4096 tokens | Input token count + capacity tracked separately | Prefill latency, TTFT, decode TPS, peak RAM | KV-cache allocation, page faults, I/O | Native timings; `psutil`; `perf`/BCC if abnormal |
| **E4 Decoding** | Standard / n-gram / draft-model | Target model fixed; draft settings logged | Decode TPS, correctness, acceptance rate when available, energy | Draft/verify stages, kernel count, GPU bubbles | Runtime statistics; `rocprofv3` targeted |
| **E5 Thermal** | Sustained inference, **10 minutes** | Representative pinned configuration | TPS over time, power-domain readings, frequency/temperature, throttling trend | GPU utilization & clock drift | AMD SMI, OS sensors, runtime time-series |
| **E6 Recommendation** | Find best measured configuration per latency constraint | TTFT target, minimum quality, memory/energy budget | Feasible set, Pareto front, recommendation, uncertainty | No extra trace | Deterministic analyzer; LLM only explains / suggests next candidates |

**Interpretation rule:** Trace tools provide evidence for *why*, but measured native/runtime timings determine *which*. Deep tracing is run on selected E1–E5 cases, not the entire search matrix.

## B. Candidate configuration matrix

| Axis | P0 / first loop | P1 / following weeks | Capability gate |
|---|---|---|---|
| **Hardware** | AMD AI Max+ 395 | Intel 258V, M4 via plugins | OS/runtime/profiler availability |
| **Model** | Qwen3.5-2B (one pinned revision) | Llama 3.2 3B reference track, if needed | Model format + tokenizer/template |
| **Runtime** | llama.cpp | MNN; later MLX on Mac | Model and backend support |
| **Backend** | CPU + ROCm, one preferred baseline | Alternative backend, if valid | GPU visibility / compiled support |
| **Quant** | Q4, Q8 | 2-bit where supported | Exact quant format + valid model |
| **Context** | 512, 2048 (input tokens) | 1024, 4096; served capacity fixed / recorded | Token count after tokenizer/template |
| **Decode** | Standard | N-gram, draft model | Runtime exposes feature |
| **Workload** | Mobile TinyMMLU + IFEval | Edge CNN/DM + BFCL; context stress; one image | Task modality and scorer |
| **Runs** | 2 warmups + 5 measured repeats | Longer repeats for high variance | Cooldown and baseline conditions |
| **Optimization knobs** | `{threads, batch, ubatch}` selected subset | `{flash_attention, gpu_layers}` if applicable | `RuntimeAdapter.capabilities()` |

**No full Cartesian product.** Experiments are suite-specific; one comparable baseline per suite, optional varied factors. Archive entries are partitioned by `(device, model, dataset/protocol, scoring)`; do not cross-rank devices or unrelated quality scales.

## C. MLPerf-derived input map (pinned task IDs, no hidden bespoke corpus)

| Group | Target count | MLPerf source | Metric | Notes |
|---|---:|---|---|---|
| Short QA | **20** | Mobile TinyMMLU | Multiple-choice accuracy | Preserve answer extraction and few-shot template metadata |
| Summarization | **15** | Edge CNN/DailyMail | ROUGE-L / reference scoring | Same prompt template across candidates |
| Tool calls | **10** | Edge Agentic BFCL v4 | Structured tool and argument accuracy | Single-turn subset; avoid judge-only scoring |
| Long-context / instruction | **4** | Mobile IFEval or Edge-style replay, input expanded reproducibly | Rule-based compliance plus latency | **Custom length stress**, not official MLPerf score |
| Image | **1** | Licensed image asset, provenance recorded | Small manually specified rubric | **Supplementary vision probe**, not official MLPerf LLM |
| **Total** | **50** | Fixed derived task IDs | Task-native metrics | Report categories separately; do not average incompatible metrics |

**Also run full canonical Mobile TinyMMLU/IFEval separately when feasible** to obtain stable task scores. The 50-task set is a *course cap*, not an adequate replacement for official MLPerf sample counts or confidence rules. MLPerf Mobile v6.0 defines single-stream LLM measurements and sample-count/duration requirements; the 50-task subset is intentionally non-compliant.

**Search vs evaluation split:** Search can use MLPerf performance/proxy inputs; final recommendations must be checked on pinned, previously unseen validation task IDs and repeated performance runs. No Advisor access to held-out task answers.

## D. Tracer selection matrix

| Signal | P0 / P1 Collector | Native output | Normalized metric | Accuracy / caveat |
|---|---|---|---|---|
| TTFT / token count | Runtime native timings + optional stream callback | JSON timings / events | `ttft_ms`, `generated_tokens` | Client-chunk TTFT ≠ necessarily true first-token event |
| Prefill & decode | `llama-bench`, `llama-server` | JSONL / native metadata | `prefill_ms`, `decode_tps` | Report timing source and formula |
| Peak memory | psutil `/proc`, optionally process tree | time-series | `peak_rss_bytes` | Distinguish process RSS vs GPU allocations/shared memory |
| GPU power/temp/frequency | AMD SMI | tool-native JSON/CSV | samples with units, power domain | GPU power ≠ whole laptop/battery energy |
| CPU package energy | RAPL / hwmon if exposed | cumulative counter | `energy_j`, domain | Check availability, counter rollover and scope |
| HIP/HSA API; kernel timeline | rocprofv3 | ROCpd / trace | API time, kernel duration, launch gaps | Instrumented times are diagnostic only |
| Memory copy / migration | rocprofv3 copy and KFD traces | ROCpd | explicit copies, mapping/migration events | Shared APU memory access not equivalent to DMA copy |
| CPU scheduling/faults | `perf` / BCC | perf.data / BPF output | faults, context-switches, CPU time | GPU page faults are a different event family |
| Disk I/O / page cache | BCC `biosnoop`/`biolatency`/`cachestat` | native log | I/O latency, read bytes, cache activity | Profiles run only when justified |
| Cache/CU/bandwidth | ROCm Compute Profiler | native counters | hardware metrics | May require replay, device-dependent support |

## E. Collection profiles

| Profile | Enabled | Purpose | Directly compared for ranking? |
|---|---|---|---|
| `benchmark` | Native inference timings + minimal RAM observations | Fair speed comparison | **Yes** |
| `telemetry` | Low-rate AMD SMI / energy counters / thermal sensors | Energy + thermal evidence | **Conditional:** overhead validated and domains comparable |
| `deep_profile` | rocprofv3 / perf / BCC / ROCm Compute | Explain anomalies | **No**, separate run |

Always save raw files, normalized metrics, tool version, sampling period, measured domain and collector overhead. Missing/unsupported is `null + reason`, never zero.
