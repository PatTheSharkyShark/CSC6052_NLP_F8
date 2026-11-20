# On-Device LLM Benchmark

> **Experiment-driven, plug-in architecture for reproducible local LLM inference research.**  
> **Status:** architecture proposal; integrations shown below are planned, not all implemented.

## Full Architecture Schematic

![Full benchmark framework schematic](docs/architecture.svg)

**Design flow:** **Research goal → Experiment specification → Run orchestration → Dataset / Runtime / Profilers → Immutable evidence → Validation / Analysis → Figures & findings.**

The core orchestrates experiments and preserves provenance. Inference engines execute models; existing profiling tools provide low-level traces. Deep profiling runs are **separate** from low-overhead benchmark measurements.

## External Tool Integrations

| Integration | External tools |
|---|---|
| **Inference engines** | [llama.cpp](https://github.com/ggml-org/llama.cpp) · [MLX / MLX-LM](https://github.com/ml-explore/mlx-lm) · [MNN](https://github.com/alibaba/MNN) · [MLC-LLM](https://github.com/mlc-ai/mlc-llm) · [ExecuTorch](https://gi# On-Device LLM Benchmark

> **Experiment-driven, plug-in architecture for reproducible local LLM inference research.**  
> **Status:** architecture proposal; integrations shown below are planned, not all implemented.

## Full Architecture Schematic

![Full benchmark framework schematic](docs/architecture.svg)

**Design flow:** **Research goal → Experiment specification → Run orchestration → Dataset / Runtime / Profilers → Immutable evidence → Validation / Analysis → Figures & findings.**

The core orchestrates experiments and preserves provenance. Inference engines execute models; existing profiling tools provide low-level traces. Deep profiling runs are **separate** from low-overhead benchmark measurements.

## External Tool Integrations

| Integration | External tools |
|---|---|
| **Inference engines** | [llama.cpp](https://github.com/ggml-org/llama.cpp) · [MLX / MLX-LM](https://github.com/ml-explore/mlx-lm) · [MNN](https://github.com/alibaba/MNN) · [MLC-LLM](https://github.com/mlc-ai/mlc-llm) · [ExecuTorch](https://github.com/pytorch/executorch) |
| **Runtime metrics** | [llama-bench](https://github.com/ggml-org/llama.cpp/tree/master/tools/llama-bench) · [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) |
| **AMD profiling** | [ROCprofiler-SDK / rocprofv3](https://rocm.docs.amd.com/projects/rocprofiler-sdk/en/latest/) · [ROCm Systems Profiler](https://rocm.docs.amd.com/projects/rocprofiler-systems/en/latest/) · [ROCm Compute Profiler](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/latest/) · [AMD SMI](https://rocm.docs.amd.com/projects/amdsmi/en/latest/) |
| **OS / I/O** | [Linux perf](https://perf.wiki.kernel.org/index.php/Main_Page) · [BCC / eBPF](https://github.com/iovisor/bcc) · [bpftrace](https://github.com/bpftrace/bpftrace) |
| **Other platforms** | [Intel VTune](https://www.intel.com/content/www/us/en/developer/tools/oneapi/vtune-profiler.html) · [Apple Instruments / Metal Tools](https://developer.apple.com/metal/tools/) |
| **Trace viewers** | [Perfetto](https://ui.perfetto.dev/) · [ROCm profiling tools](https://rocm.docs.amd.com/en/latest/components/profiling-tools-overview.html) |

## Core Plug-in Contracts

`ExperimentSpec` → `RunSpec` · `DatasetPlugin` → `TaskSample` · `RuntimePlugin` → `GenerationResult + RuntimeEvents` · `Collector/ProfilerPlugin` → **native traces + metadata** · `AnalyzerPlugin` → **metrics, comparisons, figures, findings**.

The architecture image is a vector SVG suitable for GitHub. Its editable generator is [`scripts/render_schematic.py`](scripts/render_schematic.py).thub.com/pytorch/executorch) |
| **Runtime metrics** | [llama-bench](https://github.com/ggml-org/llama.cpp/tree/master/tools/llama-bench) · [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) |
| **AMD profiling** | [ROCprofiler-SDK / rocprofv3](https://rocm.docs.amd.com/projects/rocprofiler-sdk/en/latest/) · [ROCm Systems Profiler](https://rocm.docs.amd.com/projects/rocprofiler-systems/en/latest/) · [ROCm Compute Profiler](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/latest/) · [AMD SMI](https://rocm.docs.amd.com/projects/amdsmi/en/latest/) |
| **OS / I/O** | [Linux perf](https://perf.wiki.kernel.org/index.php/Main_Page) · [BCC / eBPF](https://github.com/iovisor/bcc) · [bpftrace](https://github.com/bpftrace/bpftrace) |
| **Other platforms** | [Intel VTune](https://www.intel.com/content/www/us/en/developer/tools/oneapi/vtune-profiler.html) · [Apple Instruments / Metal Tools](https://developer.apple.com/metal/tools/) |
| **Trace viewers** | [Perfetto](https://ui.perfetto.dev/) · [ROCm profiling tools](https://rocm.docs.amd.com/en/latest/components/profiling-tools-overview.html) |

## Core Plug-in Contracts

`ExperimentSpec` → `RunSpec` · `DatasetPlugin` → `TaskSample` · `RuntimePlugin` → `GenerationResult + RuntimeEvents` · `Collector/ProfilerPlugin` → **native traces + metadata** · `AnalyzerPlugin` → **metrics, comparisons, figures, findings**.

The architecture image is a vector SVG suitable for GitHub. Its editable generator is [`scripts/render_schematic.py`](scripts/render_schematic.py).
