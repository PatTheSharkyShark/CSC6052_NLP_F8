# 09a · LLM 与 Heuristic Feedback 对照开发计划

**状态：待实现。** 本文补充 [09 · 固定环境搜索矩阵](09_map_elites_matrix.md)，保留其 108×27 搜索空间和九个 Round 0 seeds，替换后续轮次的候选生成与停止规则。当前 ROCm 能力检查得到的 1,728 个合法配置是候选池。正式对照每条路径最多新增 36 个配置。

## 1. 对照设计

| 项目 | LLM-Guided Search | Heuristic Local Search |
|---|---|---|
| Round 0 | 同一批 9 个 seeds，读取同一份只读测量快照 | 同左 |
| 候选生成 | 根据 F0 中的速度、通过率和 trace 摘要，从合法候选中直接选择 | Best-First、单参数扰动、必要时 Restart |
| 搜索空间 | 同一份 CapabilityGate 过滤后的配置池 | 同左 |
| 每轮和总预算 | 每轮最多 9 个，最多 4 个反馈轮及 36 个新增候选 | 同左 |
| 测量协议 | 2 次预热、5 次无 trace 测速、开发集通过率、3 次独立诊断重复 | 同左 |
| 搜索归档 | 独立实验 ID、候选记录、trace 和搜索状态 | 独立实验 ID、候选记录、trace 和搜索状态 |
| 最终确认 | 同一套确定性推荐规则，5 次新鲜无 trace 测速和留出集评估 | 同左 |

先执行一次 Round 0，封存九个配置的输入、已验证测速和开发集结果、已采 trace、证据 ID，以及设备、模型、构建、工作负载、评分版本和合法候选池指纹。两条路径引用带哈希的同一只读快照。原始 manifest 保留来源实验身份。分支只写自己的新增证据，后续 F0 只读「基线快照 + 本分支测量」，最终确认也分别归档。跳过已测配置按完整参数指纹判定。

**可搜索参数**限定为 threads、batch、ubatch、GPU layers、Flash Attention、量化、解码和 KV 精度。ROCm、llama.cpp 构建、目标模型、草稿模型、32K context、实际输入长度、MLPerf 数据与划分、256-token 输出上限及采集协议由实验锁定。两条策略的 C0 都由同一个 CapabilityGate 检查这些边界。

## 2. 策略接口与候选规则

继续用 `propose_round` 返回 `CandidateProposal` 批次。Planner 提供已过滤的未测候选池，Scheduler 提供本轮额度、F0 与探索状态。策略返回候选和提案来源，测量、归档、排名和最终确认沿用现有路径。Heuristic 无需加载模型。F0 只含开发集和诊断摘要，留出样本及参考答案只由最终确认流程读取。

```mermaid
flowchart LR
    B["无 trace 测速和开发集评分"] --> T["独立 trace"]
    T --> A["Configuration Archive"]
    A --> F["F0 与剩余额度"]
    F --> P{"SearchPolicy"}
    P --> H["Heuristic"]
    P --> L["Local LLM"]
    H --> C["C0 CandidateProposal"]
    L --> C
    C --> G["CapabilityGate"]
    G --> B
    A --> S["Scheduler 判定是否停止"]
    S --> V["独立测速和留出集确认"]
```

| 策略 | 开发内容 |
|---|---|
| **Heuristic** | 在完成有效测量且满足现有门槛的父配置中，按现有目标顺序做确定性排名。依次枚举恰好改变一个可搜索参数的邻居，从合法池中去重并填满本轮额度。当前父配置没有新邻居时移到下一个父配置。所有合格父配置的邻居用完，或当前还没有合格父配置时，从合法未测池按固定 seed 选 restart 候选。保存父配置、修改项与提案来源。 |
| **LLM** | 复用现有本地 Advisor 和 F0 的 token 预算保护。给模型看同一合法池中有明确别名的有限候选，直接接纳最多 9 个经校验的不同选项。淘汰两锚点扩展。将本轮目标数、最近改进情况和探索提示交给模型，重启与停止由 Scheduler 处理。需要同时放宽当前每轮 2 个的设置上限、结构化回复最多 6 项的限制，并验证 9 项短回复能放入预留输出预算。 |
| **Restart** | 首次完成一个无显著改进的反馈轮后，给下一轮一次主动探索机会。Heuristic 优先转到下一个合格父配置，有空位再探索其他合法配置。LLM 收到同一轮的探索提示和停滞记录。每条路径最多一次主动 restart，计入原有轮次和候选预算。邻居耗尽时的合法池补位是 Heuristic 的常规行为。 |

正式对照单独记录 LLM 提案被拒、模型错误与实际接纳数，禁止把 Heuristic 补位静默计作 LLM 推荐。若本轮只有部分有效提案，按实际接纳数测量。若有剩余合法候选却完全拿不到有效提案，记录 `no_valid_proposals`，与合法池耗尽区分。

## 3. 搜索预算与停止

两种策略共用同一套控制逻辑，并在进入下一轮前检查剩余额度。

| 条件 | 固定预算对照 | 自适应运行 |
|---|---|---|
| 最多 4 个反馈轮、36 个新配置 | 启用 | 启用 |
| 合法池耗尽或策略无法产生有效提案 | 提前结束并记录原因 | 提前结束并记录原因 |
| 连续 2 轮无显著改进 | 继续跑，记录停滞和探索切换 | 至少完成 2 个反馈轮、且下一轮前已用过主动 restart 或没有可用 restart 时停止 |
| 3 小时时间上限 | 默认关闭 | 可配置，默认关闭。启用后，在候选边界检查累计搜索用时，保留已完成结果 |

Round 0、重试同一配置和最终确认与新增候选预算分开。首次接纳的不同候选占一个名额，失败或中断后重试仍使用同一名额。`candidates_evaluated` 单独统计实际完成有效测速和评分的候选。记录每轮完成状态，续跑复用已保存的提案、预算、停滞计数和 restart 状态。刚好 9 个种子时，最多测 45 个不同配置。如果 Round 1 未改善、Round 2 restart 后仍未改善，自适应模式最早在 Round 2 结束，共测 27 个配置。

**显著改进以本轮开始前的已验证结果为参照。**

- TPS：新候选通过既有质量和延迟门槛，且无 trace 解码 TPS 的中位数相对轮前最佳有效 TPS 提高至少 **3%**。记录重复测速波动，用于解释接近门槛的结果。
- Pareto：新候选通过同样的门槛，进入可比的非支配集合，并相对轮前可行前沿上的配置实现有意义的资源收益。建议初始阈值为 **TTFT 降低 3% 或可比内存峰值降低 5%**，TPS 降幅最多 3%，其余已启用目标不得超出预先固定的容差。只有来源、测量域和协议一致的实测指标参与。缺少可比内存数据时，跳过内存维度并记录原因。
- 如果此前没有可行配置，首次测得可行配置视为改进。达到任一改进条件则清零停滞。连续几轮赢家 ID 不变只作为诊断信息。

**固定预算对照以相同新增候选数下的结果为主。** 报告两条路径在共同实际测量前缀上的最佳开发集结果，列出预算和停止原因。独立的最终留出集确认只在各路径搜索结束后执行，结果单列。

## 4. 配置映射

以下是拟议的注册配置。两个新实验只更换 `experiment_id` 和 `search.name`，共用其他配置。把选项放入现有 `search.settings`，把确认次数放入现有 run profile。

```yaml
search:
  name: heuristic_local_search  # 对照分支使用 llm_guided_search
  settings:
    seed: 42
    batch_size: 9
    budget_mode: fixed           # adaptive 启用停滞早停
    round0_snapshot: results/<baseline_id>/round0_snapshot.json
    stopping:
      max_rounds: 4
      max_new_candidates: 36
      min_rounds_before_early_stop: 2
      stagnation:
        patience_rounds: 2
        min_relative_tps_improvement: 0.03
        consider_pareto_improvement: true
        min_relative_ttft_improvement: 0.03
        min_relative_memory_improvement: 0.05
      time_budget:
        enabled: false
        max_hours: 3
    exploration:
      max_stagnation_restarts: 1
      restart_from: next_best_feasible_parent

profiles:
  confirmation_benchmark:
    repeats: 5
```

既有 `confirmation_quality` profile 继续使用锁定的 held-out split。搜索结果记录 `stop_reason`、`candidates_evaluated`、`rounds_completed`、`best_valid_configuration`、`improvement_over_baseline`，以及已用预算、停滞计数、restart 和每轮新增配置来源。建议扩展现有 `analysis/feedback_stop.json`，保留旧归档可读。

## 5. 架构设计修订位置

| 文档位置 | 当前内容 | 计划修改 |
|---|---|---|
| [04 §B Main data path](04_architecture.md#b-main-data-path) | Explorer / Advisor 直接发提案；示意图在单个流程中启停 telemetry | 把反馈轮拆成无 trace benchmark、独立 trace、归档更新、策略提案、CapabilityGate。用单独的候选确认分支标出五次独立测速和留出集。 |
| [04 §C Logical components](04_architecture.md#c-logical-components) 与 [§D Source and configuration tree](04_architecture.md#d-source-and-configuration-tree) | SearchPolicy 主要展示 Grid / Optuna，Advisor 独立列出 | 把 Heuristic 和 LLM 放在同一 SearchPolicy 下。控制层负责预算、停滞、restart 和停止，标出新增策略文件与两个对照配置。继续使用现有 Runner、Tracer、Analyzer 和 Archive。 |
| [04 §E Input and output conventions](04_architecture.md#e-input-and-output-conventions) 与 [§F Implementation standards](04_architecture.md#f-implementation-standards) | 记录预算、seed、拆分和运行状态 | 写明共享只读 Round 0 快照与分支隔离，新增停止摘要、等候选数的对照结果与基线改进率。 |
| [03 §A Ownership](03_function_blocks.md#a-build-ownership-single-main-developer--parallelizable-blocks) 与 [§B Interfaces](03_function_blocks.md#b-minimal-interfaces-python-like-contract-not-implemented-code) | Explorer 和 Advisor 接口分开，示例为单次 `propose` | 增补轮次契约 `propose_round`，注明 F0、合法池、剩余额度、探索状态输入，以及 C0 和提案来源输出。保留旧 Grid 接口。 |
| [06 §1 Schematic](06_dataflow.md#1-complete-schematic-components-and-data-carried-by-each-connection)、[§2 Contracts](06_dataflow.md#2-data-contract--ownership-matrix) 与 [§6 Feedback loop](06_dataflow.md#6-feedback-loop-with-decision-ownership) | F0 分发给 Advisor 或 Grid / Optuna，停止条件较粗 | 画出两策略共同入口、快照的单向读取和 Scheduler 的停止判断。给 G1/F0 增补预算与探索状态，C0 继续承载合法配置及来源。同步 Mermaid 与相关 SVG 的生成源。 |
| [06 §7 Persistence](06_dataflow.md#7-persistence-filenames-and-re-analysis) | 各实验存原始数据、索引和分析产物 | 写明基线快照引用、独立的提案和测量目录、停止摘要及相同预算的比较口径。 |
| [02 §5 YAML](02_matrices.md#5-建议采用的-yaml-结构)、[§6 Feedback Loop](02_matrices.md#6-feedback-loop-保持不变) 与 [09 Round 0 and feedback rounds](09_map_elites_matrix.md#round-0-and-feedback-rounds) | 02 的反馈段尚未定义对照规则，09 将两锚点扩展列为后续步骤 | 链接本页，标明 09 的 MAP-Elites 为已实现的历史路径，后续对照直接生成候选。补充 1,728 合法候选和 36 个新增预算的区别，保留 108×27 的矩阵定义。 |
| [07 §4 Sequence](07_feedback_3x3_integration.md#4-exact-end-to-end-feedback-sequence) 与 [§6.1 Acceptance tests](07_feedback_3x3_integration.md#61-acceptance-tests-minimum) | 记录历史 3×3 实验和赢家稳定退出 | 为新策略和新停止规则增加指向本页的版本说明。历史实验的参数、记录及复现实验入口继续保留。 |
| [总览绘图脚本](render_schematic.py)、[架构图](architecture.svg) 与 [数据流图](dataflow_detailed.svg) | 作为 04/06 和 README 的可视化入口 | 更新总览生成源以显示两策略和共享 Scheduler，再重新生成总览 SVG。同步详细数据流图中的共享快照、独立分支归档与停止箭头。 |

## 6. 开发顺序与验收

| 顺序 | 代码接入位置 | 验收 |
|---|---|---|
| 1. 共用 seeds 和隔离归档 | `explorer/map_elites.py` 的 seed 选择抽为共享入口；`experiment.py::_planned_space` 和 `core/scheduler.py::_map_seeds` 接入同一快照；现有 ResultStore 和 Archive 负责读验证数据及分支本地写入 | 两分支的 seed ID、证据 ID 和快照哈希一致。先给一分支增加测量，另一分支的 F0、候选去重和最佳结果均不变。 |
| 2. 两个策略 | 新增 `explorer/heuristic.py::HeuristicSearchPolicy`；复用 `explorer/search.py::propose_round` 与 `explorer/local_advisor.py::AdvisorReply`；在 `plugins.py` 注册两个策略 | 单参数变化、次优父转移、确定性 restart、无可行父、合法池只剩少量候选都覆盖。LLM 每轮能返回最多 9 个有效候选，重复或固定字段越界会被拒绝。 |
| 3. 统一停止与续跑 | 在 `core/scheduler.py::_feedback_rounds` 接入共用控制逻辑。停用新对照路径的 `self.search.expand(...)` 与 `stable_winner` 退出。运行、采集、指标和持久化契约沿用现有实现 | 固定模式最多 4 轮、36 个新配置。自适应模式覆盖两轮停滞、一次 restart、TPS 或 Pareto 改进后清零、预算耗尽和候选耗尽。重放相同输入不追加已测配置。 |
| 4. 正式可比输出 | 两个新实验 YAML 共用测量 profile；`analysis/compare.py` 和 `analysis/run_log.py` 展示候选数对齐的最佳结果和最终确认；README 增补启动方式 | 缩小版真机验证两条策略均走无 trace → trace → F0；核对最后 5 次无 trace 确认和 held-out 程序隔离。对照报告标明采样数与停止原因。 |
