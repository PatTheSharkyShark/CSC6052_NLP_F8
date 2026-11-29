对，这个调整是合理的。我们的目标应该是：

> **Given a fixed hardware/software environment, find the optimal inference configuration under performance and quality constraints.**

而不是通过切换 AMD/NVIDIA 设备寻找最优结果。

因此需要严格区分 **Static Environment、Benchmark Protocol 和 Searchable Configuration**。

## 1. Static Configuration（不参与搜索）

| Parameter | Value | 说明 |
|---|---|---|
| Device | 当前机器 | 自动识别 |
| GPU Backend | ROCm / CUDA | 根据环境固定 |
| Runtime | llama.cpp | 当前阶段固定，未来可单独比较其他 Runtime |
| Test Model | Qwen3.5-2B | 固定 |
| Advisor Model | Qwen3-8B | 固定 |
| Max Output Tokens | **256** | 固定上限，允许 EOS 提前结束 |
| Dataset | MLPerf Mobile / Edge-derived | 固定测试集 |
| Dataset Split | Development / Held-out | 固定 |
| Warmup | 2 | 固定 |
| No-Trace Repeats | 5 | 固定 |
| Trace Repeats | 3 | 固定 |

这些参数仍然需要记录到 `ExperimentSpec` 和 `RunManifest`，但 **Advisor 不能修改它们**。

特别是 ROCm/CUDA：

```text
AMD Machine    → ROCm Environment → Search Best Config
NVIDIA Machine → CUDA Environment → Search Best Config
```

两者使用相同 Framework 和 Data Contracts，但分别维护自己的 Configuration Archive 和 Recommendation。

---

## 2. M — Execution Configuration Matrix

GPU Backend 移除后：

| Dimension | Candidate Values | Count |
|---|---|---:|
| CPU Threads | 4 / 8 / 16 | 3 |
| Batch Size | 256 / 512 / 1024 | 3 |
| Ubatch Size | 128 / 256 / 512 | 3 |
| GPU Layers | Partial / Full | 2 |
| Flash Attention | On / Off | 2 |
| **M** | | **108** |

\[
\boxed{M=3\times3\times3\times2\times2=108}
\]

其中 CPU-only Baseline 可以独立保留，不混入 GPU 配置搜索。

---

## 3. N — Model & Decoding Configuration Matrix

| Dimension | Candidate Values | Count |
|---|---|---:|
| Quantization | Q8 / Q4 / 2-bit | 3 |
| Input Tokens | 512 / 1024 / 2048 / 4096 | 4 |
| Context Capacity | 2048 / 4096 / 8192 / 16384 | 4 |
| Decoding Strategy | Standard / N-gram / Draft Speculative | 3 |
| KV Cache Precision | FP16 / Q8 / Q4 | 3 |
| **N** | | **432** |

\[
\boxed{N=3\times4\times4\times3\times3=432}
\]

这里需要注意：**Input Tokens 是测试工作负载维度，不应该允许 Advisor 主动缩短输入以获取更好的性能结果。** 对某个固定 workload 进行配置优化时，Input Tokens 保持不变。

另外，`max_output_tokens=256` 不参与 N 的计算。

---

## 4. 更新后的 Configuration Space

归档的配置地图按实验锁定的轴和值重建网格，使用归档合法配置池的数量和摘要验证掩码。未验证、非法和未测量的格子分别显示。轴和状态定义见 [11a 配置矩阵](11a_config_matrix.md)。

| Space | M | N | Total |
|---|---:|---:|---:|
| 完整理论空间 | 108 | 432 | **46,656** |
| 过滤基础参数约束后 | 96 | 351 | **33,696** |

基础约束包括：

- `ubatch_size <= batch_size`
- `input_tokens + 256 <= context_capacity`

实际还要根据当前环境的 CapabilityGate 过滤不支持的量化、解码、Flash Attention 等组合。

**因此目前每个固定 GPU 环境下的理论配置空间是 46,656 个组合，而不是 AMD 和 NVIDIA 相乘后的配置空间。**

---

## 5. 建议采用的 YAML 结构

```yaml
environment:
  device: auto
  backend: auto          # Resolve once: rocm / cuda
  runtime: llamacpp
  test_model: qwen3.5-2b
  advisor_model: qwen3-8b

benchmark:
  dataset: mlperf_derived
  max_output_tokens: 256
  warmup: 2
  repetitions: 5
  trace_repetitions: 3

search_space:
  execution:
    threads: [4, 8, 16]
    batch_size: [256, 512, 1024]
    ubatch_size: [128, 256, 512]
    gpu_layers: [partial, full]
    flash_attention: [true, false]

  model_decoding:
    quantization: [Q8, Q4, Q2]
    context_capacity: [2048, 4096, 8192, 16384]
    decoding: [standard, ngram, draft_speculative]
    kv_cache_precision: [fp16, q8, q4]

workloads:
  input_tokens: [512, 1024, 2048, 4096]

feedback:
  enabled: true
  advisor: local
```

这里把 `workloads` 与 `search_space` 分开，避免 Advisor 通过改变测试难度来优化指标。

`backend: auto` 只在实验启动时解析一次；解析之后整个实验保持不变。

---

## 6. Feedback Loop 保持不变

```mermaid
flowchart TD
    A["Fixed Environment<br/>AMD ROCm or NVIDIA CUDA"]
    B["Searchable M×N Configuration"]
    C["No-Trace Benchmark<br/>Speed + Pass Rate"]
    D["Repeated Partial Trace<br/>Bottleneck Analysis"]
    E["Local Advisor"]
    F["New Configuration"]
    G["CapabilityGate"]

    A --> B
    B --> C --> D --> E --> F --> G
    G --> B
```

**最终确定：**

- **Device / Backend：** Static Environment。
- **Output Tokens：** Static Benchmark Protocol，最大 256。
- **Input Tokens：** Workload Axis。
- **Threads / Batch / Ubatch / GPU Layers / Flash Attention：** Searchable Execution Parameters。
- **Quantization / Context Capacity / Decoding / KV Precision：** Searchable Model Parameters。
- **Speed + Pass Rate + Trace Summary：** Feedback Inputs。

这样 Framework 的目标更加清晰：**在当前设备和 Runtime 环境内自动寻找合适的推理配置**，而不是进行跨设备竞赛。

**3×3 只是初始的 `Backend × Quantization` 投影视图。** 以上完整配置空间不要求全部做笛卡尔积搜索。

---

## Table 2 — Output Measurement & Trace Analysis Parameter List

| Category | Parameter / Metric | Unit / Format | Source / Tracer | Purpose |
|---|---|---|---|---|
| **No-Trace Performance** | Time to First Token (TTFT) | ms | Runtime / Token Stream | Prefill + 首 Token 延迟 |
| | Prefill Latency | ms | llama-bench / Runtime | Prompt Processing |
| | Prefill Throughput | tokens/s | llama-bench | Prompt Processing 性能 |
| | Decode Latency / TPOT | ms/token | Runtime Timing | 单 Token 生成延迟 |
| | Decode Throughput | tokens/s | llama-bench / Runtime | **主要性能指标** |
| | End-to-End Latency | ms | Benchmark Runner | 完整请求时间 |
| | Total Generated Tokens | count | Runtime | 归一化性能与能耗 |
| | Peak Process Memory | MB / GiB | psutil / procfs | 内存约束 |
| | Variance / CV / Median | ms / tokens/s / % | Analyzer | 结果稳定性 |
| **Dataset Quality** | Dataset Pass Rate | % | MLPerf-derived Evaluator | **主要质量约束** |
| | QA Accuracy | % | TinyMMLU Evaluator | 问答正确率 |
| | Instruction Following | % | IFEval Evaluator | 指令遵循 |
| | Summarization Quality | ROUGE-L / Task Score | CNN-DM Evaluator | 摘要质量 |
| | Tool Call Accuracy | % | BFCL Evaluator | Function Calling |
| | Quality Delta | percentage points | Analyzer | 相对 Baseline 的质量变化 |
| **HIP / HSA Trace** | HIP API Call Count | count | rocprofv3 | Runtime Overhead |
| | HIP API Duration | μs / ms | rocprofv3 | API 开销 |
| | HSA API Duration | μs / ms | rocprofv3 | Runtime 调度开销 |
| | Kernel Launch Count | count | rocprofv3 | Launch Overhead |
| | Kernel Launch Gap | μs | rocprofv3 | GPU 空闲间隙 |
| | Kernel Execution Duration | μs / ms | rocprofv3 | Kernel 瓶颈 |
| **GPU Kernel Analysis** | Top-k Slowest Kernels | Name + Duration | rocprofv3 | 主要耗时 Kernel |
| | MatMul / GEMM Time | ms / % | Kernel Classification | 矩阵运算瓶颈 |
| | Attention Kernel Time | ms / % | Kernel Classification | Attention 开销 |
| | Sampling / Other Kernel Time | ms / % | Kernel Classification | Decode Overhead |
| | GPU Busy / Idle Ratio | % | GPU Timeline / SMI | GPU 利用情况 |
| | CU / Wavefront Utilization | % | ROCm Compute Profiler | 计算资源利用率 |
| | Occupancy | % | ROCm Compute Profiler | Kernel 并行度 |
| | Memory Bandwidth | GB/s | Hardware Counters | 内存带宽瓶颈 |
| | Cache Hit / Miss | % / count | Hardware Counters | Cache 效率 |
| **Memory Trace** | Host-to-Device / Device-to-Host Copy | Bytes / ms | rocprofv3 | 数据传输 |
| | Memory Allocation / Free | Bytes / count | ROCm Trace | 分配开销 |
| | GPU Memory Usage | MB / GiB | AMD SMI | GPU 内存压力 |
| | GTT / Shared Memory Usage | MB / GiB | AMD SMI / OS | APU 共享内存 |
| | Page Faults | count | perf / OS | CPU 缺页开销 |
| | GPU Page Migration / Mapping | count / bytes | ROCm / KFD（如支持） | GPU 内存映射及迁移 |
| | Page Cache Activity | Bytes / Events | perf / eBPF | 文件缓存行为 |
| | Disk I/O Read Volume | MB / GB | perf / eBPF | 模型加载及换页 |
| **CPU / OS Trace** | CPU Utilization | % | perf / OS | CPU 压力 |
| | CPU Cycles / Instructions | count | perf | CPU 执行开销 |
| | IPC | ratio | perf | CPU 效率 |
| | Context Switches | count | perf | 调度开销 |
| | CPU Scheduling Latency | μs / ms | perf / eBPF | CPU 等待 |
| | System Call Activity | count / duration | perf / eBPF | OS Overhead |
| **Speculative Decoding** | Draft Tokens Generated | count | Runtime Statistics | Draft 工作量 |
| | Accepted Draft Tokens | count | Runtime Statistics | Draft 效率 |
| | Acceptance Rate | % | Runtime Statistics | **Speculative 效果** |
| | Draft / Verify Time | ms | Runtime / Kernel Trace | 分阶段开销 |
| | Effective Tokens per Verification | tokens/step | Runtime Statistics | 验证效率 |
| | Speculative Speedup | ratio | No-Trace Analyzer | 相对 Standard 的真实收益 |
| **Energy / Thermal** | GPU / APU Power | W | AMD SMI | 功率分析，注明测量域 |
| | Energy per 100 Tokens | J/100 tokens | Power Integration | **能耗指标** |
| | GPU Temperature | °C | AMD SMI | 热状态 |
| | GPU Core Frequency | MHz | AMD SMI | DVFS 行为 |
| | CPU Frequency | MHz | OS / perf | CPU DVFS |
| | Sustained TPS | tokens/s over time | Runtime + AMD SMI | 10 分钟性能稳定性 |
| | Thermal Throttling Indicators | Frequency / TPS Trend | Analyzer | 热降频分析 |
| **Feedback Analysis** | Speed Ranking | rank | A2/A3 Analyzer | 配置选择 |
| | Pass-Rate Gate | PASS / FAIL | Evaluator | 质量约束 |
| | Bottleneck Category | Compute / Memory / Launch / CPU / I/O | Trace Analyzer | **Advisor 输入** |
| | Bottleneck Evidence | Structured Summary + Trace Refs | A2 / F0 | 可追溯诊断依据 |
| | Pareto Status | Dominated / Non-dominated | Configuration Archive | 多目标推荐 |
| | Recommended Next Knobs | Parameter + Legal Values | Local Advisor | 下一轮 Config Generation |

**采集原则：** 每轮按照 `Config → No-Trace（速度＋通过率）→ Repeated Partial Trace（瓶颈）→ Advisor → New Config` 执行；硬件计数器与运行模式均由 CapabilityGate 检查，不支持的指标标记为 `UNSUPPORTED`，不以零值替代。
