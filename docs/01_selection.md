# 01 — Model / Runtime / Tracer / Workload Selection

**Decision status:** AMD-first development baseline. All compatibility is checked at runtime; options below are a plan, not claims that every combination is already supported.

## 1. Primary hardware and models

| Role | First choice | Why | Fallback / gate |
|---|---|---|---|
| Development + measurement host | **AMD Ryzen AI Max+ 395**, local Linux, ROCm | One machine for performance, ROCm trace, OS/I/O trace | Capture actual RAM, driver, ROCm version, thermals in `manifest.json` |
| **SUT** (model being compared) | **[Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B)** | Small enough for a broad Q8/Q4/2-bit sweep; native image/text capability | Validate *this* model/format on each runtime. Vision preprocessor can be unavailable even when text works. |
| **Local Advisor** | **[Qwen3-8B-GGUF](https://huggingface.co/Qwen/Qwen3-8B-GGUF)**, Q4_K_M | Better structured analysis / candidate generation than a tiny SUT; separate from measurements | Optional: deterministic grid / Optuna; advisor never judges its own performance results |
| Optional reference SUT | **Llama 3.2 3B Instruct** | Same model family as MLPerf Mobile v6.0 reference, improves protocol alignment | Requires appropriate model-access/license compliance; not necessary for initial feedback loop |

**Why two models:** SUT is immutable during each controlled comparison; Advisor reads summary data *between* benchmark runs, proposes only supported knobs, and is stopped/unloaded before measured inference. Running both simultaneously on the same APU invalidates a clean baseline unless interference is explicitly the subject of the experiment.

**Caution on nomenclature:** `Q8`, `Q4`, `2-bit` are comparison buckets. Always store exact format (`Q8_0`, `Q4_K_M`, `IQ2_XS`, etc.) and source/model hash; the low-bit bucket is conditional on actual model and runtime support. Quantization may use different recipes or calibration data, which must be logged.

## 2. Runtime and external tools

| Layer | AMD main path | Use | Mode |
|---|---|---|---|
| Runtime / model | [llama.cpp](https://github.com/ggml-org/llama.cpp) | `llama-server` for real prompts, `llama-bench` for controlled prompt/decode; ROCm/HIP or CPU | P0 |
| Second runtime | [MNN / MNN-LLM](https://github.com/alibaba/MNN) | Runtime comparison *if Qwen3.5-2B loads and metrics are available* | P1 / gated |
| Runtime timing | `llama-bench` JSONL; native `llama-server` timings | Prefill, decode, token counts; client streaming TTFT as separate timing class | P0 |
| AMD telemetry | [AMD SMI](https://rocm.docs.amd.com/projects/amdsmi/en/latest/); Linux `psutil`/hwmon | Utilization, clock, selected power/temperature domains, process RAM | P1 |
| ROCm timeline | [rocprofv3](https://rocm.docs.amd.com/projects/rocprofiler-sdk/en/latest/) | HIP/HSA calls, kernel dispatch, memory-copy events; raw ROCpd | P1 |
| CPU / I/O | [perf](https://perf.wiki.kernel.org/), [BCC/eBPF](https://github.com/iovisor/bcc) | Scheduling, page faults, syscall and block-I/O; targeted only | P2 |
| Deep GPU microarch | [ROCm Compute Profiler](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/latest/) | Cache / CU / occupancy counters when supported on gfx1151 | P2 |
| Search | [Optuna](https://github.com/optuna/optuna) / finite candidate generator | Narrow legal parameter space; optional local LLM feedback | P1 |

**No source patching, custom kernel profiling instrumentation, or RSI.** A `RuntimeAdapter` wraps CLI/API; a `CollectorAdapter` launches an external tool and stores its native output. Never use rocprof-heavy timing as the headline throughput value.

## 3. MLPerf Mobile / Edge: input-workload decision

| Input track | Official reference / dataset | What we reuse | Status in our project |
|---|---|---|---|
| **Mobile LLM** | [MLPerf Mobile v6.0](https://mlcommons.org/2026/06/mlperf-mobile-v6/) — Llama 3.2 1B/3B, Llama 3.1 8B; TinyMMLU + IFEval | Prompts, task-specific scorer/validators, single-stream methodology | **Primary**, adapted to Qwen SUT = *MLPerf-derived*, not official results |
| **Edge summarization** | [MLPerf Inference Llama 3.1 8B / CNN-DailyMail](https://github.com/mlcommons/inference/blob/master/language/llama3.1-8b/README.md) | Article/summary inputs, ROUGE-based scoring methodology | Supplementary F8 summarization tasks |
| **Edge tool calls** | [MLPerf v6.1 Edge Agentic / BFCL v4](https://github.com/mlcommons/inference/blob/master/language/edge-agentic/README.md) | BFCL-style function-calling cases, structural evaluation | Supplementary F8 tool-call tasks; large official 27B model **not** required |
| **Long context / 1 image** | Derived controlled stress case; licensed image from MLPerf-referenced vision assets only if permitted | Explicitly marked custom extensions | Not official MLPerf task scores |

**Dataset strategy:** dataset adapters pin an upstream version, sample ID list, transformation code, license/access instructions and SHA-256. Keep upstream data external; repository tracks only manifest/loader scripts and (where permitted) IDs. Do not silently alter original prompts, scoring rules or few-shot templates.

**Official-score boundary:** Subsetting MLPerf datasets, changing model, adapting prompt format or running on laptop without official procedures means outputs are **course-project measurements using MLPerf-derived inputs**, not MLPerf submissions or directly comparable published results.

## 4. Other platforms: reserve interfaces, not implementation work

- Intel Lunar Lake 258V: `RuntimeAdapter` (llama.cpp CPU/Vulkan/SYCL as validated) + `CollectorAdapter` (RAPL, intel_gpu_top, VTune).
- Apple M4: `RuntimeAdapter` (llama.cpp Metal / MLX Swift) + `CollectorAdapter` (powermetrics / Instruments).
- Phone: future Android/iOS device runner; **the original F8 deliverable explicitly requires a phone-runnable script**. A laptop-only prototype does not demonstrate that requirement. Keep `DeviceRunner` pluggable and disclose status to course staff.

**Promotion criterion:** Never commit to a second backend, quantization or modality until it passes `probe → load → prompt → output → measurements` smoke tests.
