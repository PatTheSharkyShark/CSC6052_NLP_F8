# On-Device LLM Benchmark & Optimization Framework

> **Architecture proposal · Work in progress.** A modular framework for comparing local LLM inference configurations, collecting existing profiler traces, and recommending verified configurations through a lightweight feedback loop.

## Architecture schematic

![End-to-end framework architecture](docs/architecture.svg)

**Original project contract:** **Compare** runtimes, quantizations, context sizes and decoding approaches → **Measure** latency, speed, memory, energy, quality and 10-minute stability → **Deliver** a reproducible measurement script, trade-off table and recommended configurations for latency targets.

### How the feedback loop works

1. **Explore:** capability checks + local LLM guidance + optional [Optuna](https://github.com/optuna/optuna) generate valid candidate configurations.
2. **Benchmark & profile:** run identical model/task inputs; use runtime-native statistics and existing external profilers. Store both results and original traces.
3. **Analyze & archive:** score NLP outputs, compute performance metrics, retain Pareto/non-dominated and per-target best candidates.
4. **Refine:** feed measured evidence back to the local LLM/searcher to select the next trials. Final recommendations use **measured constraints**, not model guesses.

**Optional human-in-the-loop path:** an LLM suggests an implementation improvement → a developer manually patches the runtime/kernel → register a new source variant → re-run the *same* benchmark and correctness checks. No automatic code editing or new kernel generator is required.

## Scope: Compare → Measure → Deliver

| Compare | Measure | Deliver |
|---|---|---|
| llama.cpp / MLC-LLM / ExecuTorch / MNN / MLX / Android AICore (as supported) | TTFT and decode tokens/s | Reproducible measurement script (**phone support is a project target**) |
| Q8 / Q4 / 2-bit; standard / speculative / n-gram decoding | Peak memory; energy per 100 tokens | Configuration trade-off table |
| Context lengths, same model and prompt set | Task accuracy; 10-minute thermal stability | Recommended configuration per latency target |

The fixed task suite includes QA, summarization, tool calling, long-context tasks, and one image input where a vision-capable model/runtime is available. Development can start on AMD AI Max+ 395, Intel Lunar Lake 258V and Apple M4 laptops; **phone compatibility must be validated separately** to satisfy the original deliverable.

## External integrations (we reuse these tools)

| Interface | Tools / documentation |
|---|---|
| **Inference runtimes** | [llama.cpp](https://github.com/ggml-org/llama.cpp), [MLC-LLM](https://github.com/mlc-ai/mlc-llm), [ExecuTorch](https://github.com/pytorch/executorch), [MNN](https://github.com/alibaba/MNN), [MLX](https://github.com/ml-explore/mlx), [Android AICore](https://developer.android.com/ai/aicore) |
| **Native benchmarks** | [llama-bench](https://github.com/ggml-org/llama.cpp/tree/master/tools/llama-bench), [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) |
| **AMD tracing** | [rocprofv3 / ROCprofiler-SDK](https://rocm.docs.amd.com/projects/rocprofiler-sdk/en/latest/), [ROCm Systems Profiler](https://rocm.docs.amd.com/projects/rocprofiler-systems/en/latest/), [ROCm Compute Profiler](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/latest/), [AMD SMI](https://rocm.docs.amd.com/projects/amdsmi/en/latest/) |
| **OS / I/O tracing** | [Linux perf](https://perf.wiki.kernel.org/index.php/Main_Page), [BCC / eBPF](https://github.com/iovisor/bcc) |
| **Other devices** | [Intel VTune](https://www.intel.com/content/www/us/en/developer/tools/oneapi/vtune-profiler.html), [Apple Instruments / Metal tools](https://developer.apple.com/metal/tools/) |
| **Trace exploration / search** | [Perfetto](https://ui.perfetto.dev/), [Optuna](https://github.com/optuna/optuna) |

Deep profiling runs are distinct from timing benchmark runs because instrumentation can perturb throughput. Hardware-specific counters and energy domains are recorded, not silently treated as equivalent.

## Proposed inputs and outputs

```text
INPUTS                                      OUTPUTS
experiment.yaml (comparison matrix)  -->    manifest.json (provenance)
model + fixed NLP-50 dataset          -->    runs.jsonl (outputs + native timings)
latency / accuracy / energy targets   -->    traces/ (raw external-tool artifacts)
                                           tradeoffs.csv / figures/
                                           recommendations.json + optimization_guide.md
```

**Planned module interfaces:** `ConfigurationExplorer` · `DatasetProvider` · `RuntimeAdapter` · `ProfilerAdapter` · `Analyzer` · `LocalLLMAdvisor`.

**Editable diagram source:** [`scripts/render_schematic.py`](scripts/render_schematic.py). Rebuild with `python scripts/render_schematic.py`; a simplified Mermaid equivalent is in [`docs/architecture.mmd`](docs/architecture.mmd).

**Guiding principle:** existing engines execute inference, existing profilers capture evidence, and *our framework* owns the experiment protocol, data normalization, comparison, feedback and recommendation.