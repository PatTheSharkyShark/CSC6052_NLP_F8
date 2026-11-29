# 10 · 下一步开发计划

本阶段调整目标排序、LLM 的 F0 反馈输入和 Round 0 种子采样，并补充 CPU 侧诊断、APU 功耗、分阶段 trace 和跑后配置影响报告。沿用现有无 trace 测量协议、候选归档和反馈循环。

## 1. 通过率优先，TPOT 第二，能耗第三

- Advisor prompt、归档排名和最终推荐采用同一顺序。先最大化开发集总通过率，通过率相同时再最小化 TPOT（每个输出 token 的生成时间）。通过率相同、TPOT 落在并列区间时，优先选择整颗 APU 的每 100 个输出 token 能耗更低的配置。
- 按上述优先级逐项比较，确保后序指标的改善无法抵消前序指标的下降。TTFT、内存等其他指标延后进入优化目标，现有门槛是否调整单独确认。Trace 继续作为提出参数变更的依据。
- 开发集同时记录通过题数、总题数和通过率。在当前 39 题的开发集里，一道题约对应 2.6 个百分点。先用重复测速估计 TPOT 波动，再为正式对照预先固定并列区间和比较规则。

## 2. 32K 上下文拼接和重复提案重选

先用 Advisor 的 tokenizer 计算完整请求，包括指令、聊天模板、反馈 JSON 和预留的输出空间。完整请求在 32K 内时，传入全量反馈 JSON。超出时，指令、目标、约束和允许的参数轴仍完整保留，历史记录按剩余 token 预算抽取。

| 历史分组 | 剩余 token 预算 | 选取规则 |
|---|---:|---|
| 全局排名最高 | 1/3 | 按第 1 节的通过率、TPOT、能耗顺序选取 |
| 最近实测 | 1/3 | 从最新完成的配置往前选 |
| 全局排名最低 | 1/6 | 从排名末尾选取，保留低通过率和性能退化的实测样本 |
| 预留 | 1/6 | 暂定留给重复配置的实测反馈和拼接余量 |

同一配置跨组出现时只传一次。按 token 数装入完整记录，每次拼接后重新检查预算。

LLM 提出配置后，补齐父配置中的参数并用完整配置指纹查询本分支的 DP 归档。命中已有实测结果时，把该配置的通过率、TPOT、可用的整颗 APU 能耗和 trace 摘要追加给 LLM，要求改选一个合法且未测的配置。同轮已接受的提案继续有效，只补重选的位置。重选请求也使用同一 token 预算，并归档命中的旧结果与重选回复。

给每轮重选次数设上限。达到上限且仍未产生有效新提案时，单独记录重选耗尽及尝试次数，保留与赢家稳定退出的区别。

## 3. Round 0 在矩阵角点和中心均匀采样

- 按合法配置矩阵分层采样。有序轴的两端用于角点，靠近中位的位置用于中心。量化格式、解码模式等离散类别分别覆盖。
- 将采样名额在角点区和中心区之间尽量均分，在各区内用固定种子伪随机抽取。能力约束导致某个区域缺少合法配置时，记录补位来源并选择最近的合法配置。两条策略共享同一组种子与测量快照。

## 4. 有 CPU 卸载时启用 CPU perf

- 诊断轮按实际卸载情况启用 `perf`。只要有模型层留在 CPU 执行，就启动 CPU 采集，包括 ROCm 部分卸载（如 `gpu_layers: 12`）和纯 CPU 模式。
- ROCm 部分卸载的诊断轮同时采集 CPU `perf` 和 GPU trace，并把 CPU cycles、缺页次数和上下文切换写入诊断摘要，保留原始 trace 引用。

## 5. 采集整颗 APU 的 package 功耗

- 用单独的轻量功耗采样轮获得排名所用的整颗 APU package 数据，避免 `rocprofv3` 和 `perf` 的采集开销影响能耗比较。需要比较能耗的候选使用同协议采样，包括 Round 0 赢家。
- 原始记录包含单调时间戳、功耗（W）、传感器来源和测量域。先确认传感器覆盖整个 package，包含 CPU 和集成 GPU 的功耗。
- 以实际推理请求的开始和结束为积分区间，记录平均功耗、采样峰值、总能耗（J）和实际输出 token 数。排序使用 `总能耗 × 100 ÷ 实际输出 token 数`，即 J/100 tokens。诊断摘要和 F0 同时保留采样来源与归档引用。
- 能耗比较使用同一测量域、同一 workload 和同一采样协议，并控制同一 package 上的后台负载。缺少 package 数据或请求窗口内采样覆盖不足时标记 `UNAVAILABLE`。进入能耗比较的候选都需要可比数据。

## 6. 新规则的正式对照

使用新的实验 ID，LLM 和 Basic 共享按新规则采样并实测的 Round 0，后续归档各自独立。报告记录各自的停止原因，并按相同的累计实测配置数比较通过率、TPOT 和可比能耗。

## 7. 用分阶段 trace 定位慢在哪里

- 第一版在框架的 llama.cpp 适配层和 Analyzer 接入现有证据。读取 HTTP `timings` 的 prefill、decode、TPOT、草稿数和接受数。解析 `--log-verbosity 4` 的 `statistics` 和 `dur(b,g,a)` 累计值，以同一个进程内请求前后的差值计算单请求耗时。隔离复现时按需用 `LLAMA_TRACE=1` 和 `--log-verbosity 5` 查看匹配、接受和恢复日志。验证步数及按位置接受计数可通过 `--metrics` 的 `/metrics` 获取。
- 在摘要中保留每项统计的来源和口径。HTTP 草稿接受数与日志中的草稿侧计数分别记录。`dur(b,g,a)` 是草稿侧的刷新、生成和状态更新耗时，目标模型验证耗时仍需结合其他证据判断。
- 在可对齐的请求窗口内，结合 CPU `perf` 与 `rocprofv3` 的 HIP API、GPU kernel、拷贝和同步事件缩小瓶颈范围。保留运行 ID、请求 ID、原始时间戳和时钟域。时间重叠单独标注。缺少可靠边界的阶段标记为未定位。
- 对同一配置的 `standard`、`ngram_simple` 和 `draft_simple` 做配对比较，只切换解码模式。无 trace 测速确认差异，再用原生诊断判断开销可能来自草稿生成、GPU 验证、拷贝同步或恢复重放。如果原生证据仍不足，再评估是否在 llama.cpp 服务端补少量阶段时间标记。按服务端阶段定位，同一后端更换 kernel 时复用现有采集和分析。

## 8. 两条策略结束后生成配置影响报告

Observatory 如有现存的跑后 Advisor 报告，会链接其源文件。单轴配对视图从归档的开发集测量和记录的协议签名构建，显示每对配置及原始证据。导出不会再次调用 Advisor。见 [11 Observatory](11_observatory_plan.md)。

- 等 LLM 和 Basic 都退出、最终确认记录写入归档后，自动运行一次 Advisor 跑后分析。读取两条策略全量 dump，包括 Round 0、逐轮候选和父子关系、无 trace 性能、逐题通过率、诊断 trace、能耗和独立确认。共享 Round 0 只计一次，同时保留后续独立测量的来源。
- 先由 Analyzer 遍历全部证据，按配置轴生成可追溯的对照表。优先找只改一个参数的同协议配对，报告变化方向、幅度、样本数和波动。多参数同时变化的记录用于提示可能的交互。缺少可比样本的参数和值明确标记为证据不足。
- Advisor 综合上述证据，逐项讨论量化、解码、KV 精度、线程数、batch、ubatch、GPU 卸载和 Flash Attention 对通过率、TPOT、能耗及主要耗时阶段的影响。数据超出 32K 时按配置轴分批分析再汇总，每条结论附配置值、实测差值和归档引用。
- 在实验结果目录保存 `configuration_impact_report.md`，并归档生成报告使用的证据摘要和 Advisor 输入输出。

## 验收

- 构造通过率和 TPOT 相互冲突的候选，验证通过率更高的配置排在前面。
- 重放 32K 以内、超预算和重复提案三种请求，核对全量输入、分组比例、去重及带旧结果的重选，同时覆盖重选上限。
- 固定种子重建 Round 0，核对角点和中心都有覆盖、配置均合法、两条策略拿到同一份快照。
- 验证 ROCm 部分卸载和纯 CPU 的诊断轮都能产出 `perf_stat.csv`、`perf.data` 和 CPU 指标摘要，确认无 trace 基准轮独立执行。
- 验证 package 传感器覆盖范围、功耗积分和按实际输出 token 数归一化。在 TPOT 并列区间内外分别验证排序，并覆盖功耗采样不足的情况。
- 用同配置的三种解码模式回放归档。验证请求级累计值差分、HTTP 与日志计数各自的口径、能对齐的 CPU/GPU 事件，以及未定位阶段的标记。结论可回查原始记录。
- 用两条策略的完整归档重放跑后分析，验证报告只在两边退出后生成，覆盖所有可搜索轴并标明缺乏单变量证据的结论。


这份 **10 · 下一步开发计划** 实际上已经不只是 Feedback Policy 的改进了，而是涉及 **决策层、测量层、分析层和报告层** 的一次功能扩展。

不过总体架构仍然可以保持不变。大部分改动可以在现有 Function Blocks 内完成。

## 1. 改动范围总览

| ID | Development Task | 涉及模块 | 改动规模 | 类型 |
|---|---|---|---|---|
| T1 | 通过率 → TPOT → 能耗排序 | Analyzer / Archive / Recommender / Advisor | 中 | 修改现有逻辑 |
| T2 | 32K Feedback Context Management | Local Advisor / F0 | 中 | 扩展现有功能 |
| T3 | 重复提案反馈与重选 | SearchPolicy / Local Advisor | 中 | 扩展现有功能 |
| T4 | Round 0 角点与中心采样 | Seed Selector | 小 | 替换采样策略 |
| T5 | CPU perf 自动采集 | Collector / CapabilityGate | 小至中 | 扩展插件 |
| T6 | APU Package Energy | Collector / Analyzer / Run Profile | 中至大 | 新增测量能力 |
| T7 | LLM vs. Basic 正式对照 | Experiment Config / Reporter | 小 | 复用现有功能 |
| T8 | 分阶段性能 Trace | Runtime Adapter / Trace Analyzer | **大** | 扩展诊断能力 |
| T9 | Configuration Impact Report | Analyzer / Advisor / Reporter | **大** | 新增分析功能 |

其中，**T6、T8、T9 是三个主要新增功能**。其余基本属于现有模块的完善。

---

## 2. Architecture 层面的变化

下面是基于原有架构的增量设计。绿色节点代表主要扩展部分。

```mermaid
flowchart TD
    A["Input Config"]
    B["Existing Planner / CapabilityGate"]

    subgraph BENCH["Benchmark & Measurement"]
        C["No-Trace Benchmark<br/>TPOT + Pass Rate"]
        D["Traced Performance Test"]
        E["GPU Trace"]
        F["CPU perf · T5"]
        G["Stage-level Trace · T8"]
        H["Independent APU Energy · T6"]

        C --> D
        D --> E
        D --> F
        D --> G
    end

    subgraph ANA["Analyzer & Archive"]
        I["Metric Normalizer"]
        J["Quality-first Ranking · T1"]
        K["Configuration Archive"]
        L["F0 Context Management · T2"]
    end

    subgraph FB["Feedback"]
        M["LLM Advisor"]
        N["Basic Feedback"]
        O["Duplicate-aware Retry · T3"]
        P["Existing Candidate Expansion"]
    end

    Q["Round 0 Sampling · T4"]
    R["Final Confirmation"]
    S["Configuration Impact Analyzer · T9"]
    T["LLM Post-run Analysis"]
    U["Configuration Impact Report"]

    A --> Q --> B --> C
    C --> I
    E --> I
    F --> I
    G --> I
    C --> H --> I

    I --> J --> K --> L
    L --> M
    L --> N
    M --> O --> P
    N --> P
    P --> B

    K --> R --> S --> T --> U

    style J fill:#dcfce7
    style L fill:#dcfce7
    style O fill:#dcfce7
    style Q fill:#dcfce7
    style F fill:#dcfce7
    style G fill:#dcfce7
    style H fill:#dcfce7
    style S fill:#dcfce7
    style T fill:#dcfce7
    style U fill:#dcfce7
```

原来的每轮执行顺序仍然保持：

**Read Config → No-Trace Benchmark → Traced Performance Test → Advisor → New Config。**

新增的 Energy Measurement 是独立的测量任务，在需要能耗参与排名时，于 Advisor 决策前完成。

---

## 3. 具体涉及哪些代码改动？

以下文件位置按照之前 04/06/09a 的架构推断，具体名称以当前 Repository 为准。

| Function Block | Existing / New File | Modification |
|---|---|---|
| **Ranking** | `analysis/compare.py` | 实现 Pass Rate、TPOT、Energy 优先级 |
| | `analysis/recommend.py` | 复用统一排名规则 |
| | `analysis/pareto.py` | 适配新目标，保留原有多目标数据 |
| **Feedback** | `explorer/local_advisor.py` | 32K Token Budget、历史筛选、重复提案重选 |
| | `explorer/search.py` | 已测配置查询、重选控制及提案来源 |
| | `explorer/heuristic.py` | 复用新的目标排序 |
| **Seed Selection** | `explorer/map_elites.py` | Corner + Center 分层采样 |
| **CPU Tracing** | `collectors/perf.py` | 支持部分 GPU Offload 场景 |
| **GPU Tracing** | `collectors/rocprofv3.py` | 请求时间窗口及事件关联 |
| **Energy** | `collectors/energy.py`（建议新增） | Package Power Sampling |
| | `analysis/energy.py`（建议新增） | 功耗积分、J/100 tokens |
| **Runtime** | `runtimes/llamacpp.py` | HTTP timings、日志和 metrics 解析 |
| **Trace Analysis** | `analysis/trace.py` 或对应现有模块 | CPU/GPU 事件关联与阶段分析 |
| **Impact Analysis** | `analysis/configuration_impact.py`（建议新增） | 单变量配对与配置影响分析 |
| **Reporting** | `analysis/run_log.py` | 新指标、重选记录及决策来源 |
| | `analysis/report.py` 或对应模块 | 跑后 Advisor 分析与报告生成 |
| **Scheduler** | `core/scheduler.py` | 独立 Energy Profile 调度、两策略完成后的报告触发 |
| **Configuration** | `configs/experiments/*.yaml` | 新目标、采样协议、Token Budget、Retry Limit |

**Planner、Runtime Plugin Interface、Result Store 的主体逻辑不需要重新开发。** 但 Schema 需要允许新增指标、来源及诊断字段。

---

## 4. 我认为几个需要特别注意的改动

### T1 — 统一 Objective Comparator

不应该在 Advisor、Archive、Heuristic 和 Recommender 中分别实现一套排名逻辑。

建议建立唯一的确定性 Comparator：

```text
Objective Comparator

1. Existing Hard Constraints
2. Maximize Dataset Pass Count
3. Minimize Decode TPOT
4. Minimize APU Energy / 100 Tokens
```

所有模块共享这套规则。

需要注意，TPOT 的并列区间不能简单实现成任意两个候选相差 3% 就视为相等，否则可能产生非传递排序。建议先按通过率筛选，再围绕该组最佳 TPOT 确定并列候选集合，最后比较能耗。

### T2/T3 — Feedback Context Management

这两个可以合并成一个开发任务。

```mermaid
flowchart TD
    A["Full F0 History"]
    B["Calculate Actual Token Budget"]
    C{"Fits 32K?"}
    D["Full Feedback JSON"]
    E["Ranked / Recent / Worst Sampling"]
    F["LLM Advisor"]
    G["Candidate Fingerprint Lookup"]
    H{"Already Measured?"}
    I["Existing Measurement Evidence"]
    J["CapabilityGate"]
    K["Accepted Candidate"]

    A --> B --> C
    C -->|Yes| D --> F
    C -->|No| E --> F
    F --> G --> H
    H -->|Yes| I --> B
    H -->|No| J --> K
```

这里主要改动的是 **Advisor 输入构建和提案重试**，而不是 Feedback Loop 本身。

但必须确保重选次数有限，并且不能因为重复提案而触发重复 Benchmark。

### T6 — APU Energy Measurement

**这是目前最大的不确定性之一。**

不是计算公式复杂，而是需要确认当前 AMD AI Max+ 395 是否能暴露可信的整颗 APU Package Power。

建议先进行 Capability Probe，确认：

| Check | Requirement |
|---|---|
| Sensor availability | 能否读取有效功耗 |
| Measurement domain | GPU-only / CPU / APU package |
| Sampling frequency | 能否覆盖完整请求 |
| Reproducibility | 重复运行是否稳定 |
| Background interference | Advisor 和其他负载是否隔离 |

如果无法取得可信的 Package Power，就暂时标记为 `UNAVAILABLE`，不能把 GPU Power 直接当作 Package Power，也不能因为缺失数据就给候选一个零能耗值。

能耗可能成为第三排序目标，但前提是数据可比。

### T8 — Stage-Level Trace

这是整份计划里**技术难度最高的一项**。

我建议分三级完成，而不是一开始修改 llama.cpp。

| Level | Evidence | Development |
|---|---|---|
| L1 | HTTP timings、原生 Runtime Statistics | 日志解析 |
| L2 | Draft Statistics、Acceptance Rate、Request-level counters | 结构化阶段分析 |
| L3 | CPU perf + HIP API + GPU Kernel Timeline | 跨工具时间关联 |

最终目标是尽可能得到：

```text
Request
├── Prefill
└── Decode
    ├── Draft Generation
    ├── Target Verification
    ├── Acceptance / Rejection
    ├── State Update / Recovery
    └── Unattributed Time
```

其中有些阶段无法通过现有 Trace 精确分离，就应该保留 `Unattributed Time`。

**我建议第一版仍然坚持不修改 llama.cpp 源码。** 先看原生证据是否足够支撑课程报告，再决定是否需要额外的 Instrumentation。即使增加时间标记，也不属于 Kernel 优化，但会增加维护成本。

---

## 5. T9：跑后 Configuration Impact Report

我认为这是这次计划中最值得增加的功能之一。

之前 Framework 主要回答：

> 哪个配置最好？

新增的 Impact Report 则回答：

> 为什么某些配置更好？每个参数对性能与质量有什么影响？

建议拆成两层：

| Layer | Responsibility |
|---|---|
| **Deterministic Analyzer** | 查找可比配置、单变量配对、计算实测差值和波动 |
| **Local LLM Advisor** | 综合证据、解释结果、生成报告 |

Advisor 不应该直接读取所有原始 Trace 后自行归纳结论。应由 Analyzer 先遍历完整归档，生成 Evidence Matrix。

最终报告应覆盖：

| Search Axis | Pass Rate | TPOT | Energy | Bottleneck | Evidence |
|---|---|---|---|---|---|
| Threads | Δ | Δ | Δ | CPU | Run IDs |
| Batch | Δ | Δ | Δ | Prefill / Launch | Run IDs |
| Ubatch | Δ | Δ | Δ | Compute | Run IDs |
| GPU Layers | Δ | Δ | Δ | CPU/GPU | Run IDs |
| Flash Attention | Δ | Δ | Δ | Attention | Run IDs |
| Quantization | Δ | Δ | Δ | Memory / Compute | Run IDs |
| Decoding | Δ | Δ | Δ | Draft / Verify | Run IDs |
| KV Precision | Δ | Δ | Δ | Memory / Attention | Run IDs |

这里的 Δ 全部来自真实可比实验。没有足够单变量配对的地方，报告标明证据不足，而不是强行得出因果结论。

---

## 6. 我建议重新划分开发阶段

不建议把整个 10 当作一个大的 Coding Task。

| Phase | Development | Priority | Dependency |
|---|---|---|---|
| **10A** | 统一目标排序 | P0 | Existing Analyzer |
| **10B** | 32K Context Management + Duplicate Retry | P0 | Existing Advisor |
| **10C** | Corner / Center Round 0 Sampling | P0 | Existing Seed Selector |
| **10D** | CPU perf + Package Energy Probe | P0 | Existing Collectors |
| **10E** | Energy Measurement & Ranking Integration | P1 | 10D |
| **10F** | Stage-Level Trace Analysis | P1 | Existing Runtime / Tracer |
| **10G** | LLM vs. Basic Formal Experiment | P1 | 10A–10F |
| **10H** | Configuration Impact Report | P1 | Complete Experiment Archive |

依赖关系：

```mermaid
flowchart LR
    A["10A Ranking"]
    B["10B Feedback Context"]
    C["10C Seed Sampling"]
    D["10D CPU / Energy Probe"]
    E["10E Energy Measurement"]
    F["10F Stage Trace"]
    G["10G Formal Comparison"]
    H["10H Impact Report"]

    A --> B
    A --> G
    B --> G
    C --> G
    D --> E --> G
    D --> F --> G
    G --> H
```

## 7. 我的总体判断

| Aspect | Assessment |
|---|---|
| 是否需要重构 Framework | **不需要** |
| 是否需要修改部分 Scheduler 逻辑 | 需要，主要是新增 Energy Profile 和报告触发 |
| 是否增加新的 Search Algorithm | 不需要 |
| 是否需要扩大 108×27 Matrix | 不需要 |
| 是否需要修改 Kernel | 不需要 |
| 最大技术风险 | Package Power、阶段 Trace 的准确性 |
| 最大新增价值 | Configuration Impact Report |

**我认为完成 10 之后，Framework 在功能层面就应该基本冻结了。**

届时我们不仅能在固定环境下找到最佳配置，还能通过 Trace 解释性能瓶颈、通过 Basic Feedback 与 LLM 对照展示决策差异，并通过跑后报告分析八个配置参数的影响。

后续应该主要投入真实实验、Runtime Comparison 和原始 F8 要求的 10 分钟 Thermal Evaluation，而不是继续增加 Framework 功能。
