# 09a · Pluggable Feedback Policy & LLM vs. Basic Feedback Comparison

**范围：本阶段只调整反馈决策。** 沿用 [09 · 固定环境搜索矩阵](09_map_elites_matrix.md) 的 108×27 搜索空间、Round 0 选择器和现有运行循环。ROCm 设备、llama.cpp 构建、目标和草稿模型、32K context、测试输入、数据集划分及 256-token 输出上限继续由现有实验配置锁定。开发进度记录在 [next 开发](<next 开发.md>)。

## 正式交付目标

1. 只修改 `search.name` 即可在 `llm_guided_search` 和 `heuristic_local_search` 之间切换。两者共用 F0 → `propose_round` → C0 → CapabilityGate。
2. 两种策略都走完整的真机反馈循环，每轮最多提交两个锚点，使用同一扩展器形成最多九个实测候选。
3. 两条路径共享同一批九个 Round 0 seeds、同一份测量证据及合法候选池。后续测量和历史各自归档。阶段 1 用一轮跟进作为共同预算，采用下表的 Hardware Smoke 协议。
4. 自动生成对照表和逐轮轨迹，记录最佳有效 TPS、开发集通过率、相对 Round 0 改进、实际测试配置数、合法提案率、策略决策耗时。
5. 保存决策输入、原始提案、拒绝原因和候选来源，支持从归档重放。以实测报告胜负或持平。

## 1. 本阶段的测量协议

两种策略使用**同一套已有协议**。本阶段的真机验收沿用 Hardware Smoke。正式实验配置继续单独保留，后续正式比较时两条路径都使用正式协议。

| 项目 | Hardware Smoke · 本阶段验收 | 正式配置 · 保持现状 |
|---|---|---|
| 无 trace 测速 | 每个配置 1 次，无预热 | 每个配置 2 次预热、5 次测速 |
| 独立诊断 | 安排诊断的配置各采 1 次 AMD SMI | 安排诊断的配置各采 3 次，沿用已配置采集器 |
| Development | 同一批 4 道已固定的 TinyMMLU QA | 现有固定 Development Dataset |
| 最终确认 | 沿用 Smoke 的 1 次无 trace 测速和现有 held-out 评估 | 沿用 2 次预热、3 次独立无 trace 测速和现有 held-out 评估 |

阶段 1 先按对照配置实测共享 Round 0，保存九个配置的输入、已验证证据、构建与协议指纹。两种策略从同一份基线证据和合法候选池开始。对照启动器为两条路径创建独立归档，仅复用这组共同证据。任何一方的后续结果都只进入自己的 F0。已有 Smoke 配置或证据只有在设备、构建、完整候选空间与种子、测速和 trace profile、开发集样本 ID 和评分器均匹配时才可复用。

## 2. 只替换候选怎么选

```mermaid
flowchart LR
    B["现有无 trace 测速与通过率"] --> T["现有独立 trace"]
    T --> F["现有归档与 F0"]
    F --> P{"决策策略"}
    P --> H["Heuristic：近邻与 pool 补位"]
    P --> L["LLM：直接生成参数"]
    H --> C["C0 CandidateProposal"]
    L --> C
    C --> G["现有 CapabilityGate"]
    G --> B
```

两种决策通过同一 `propose_round` 接点提交 `CandidateProposal`。可搜索参数是 threads、batch、ubatch、GPU layers、Flash Attention、量化、解码和 KV 精度。沿用现有能力校验、完整配置指纹、归档去重和推荐规则。F0 只使用开发集测量与可用的 trace 摘要。

| 策略 | 本阶段修改 |
|---|---|
| **Heuristic Local Search** | 从有有效测量且满足现有质量与延迟门槛的配置开始，按现有目标确定性排序。每个近邻只改一个可搜索参数，跳过非法或已测配置。当前父配置的近邻用完就看下一名，所有可行父配置的近邻用完时，从合法未测池按固定 seed 补位。无可行父配置时也可用该补位。全程无需加载模型。 |
| **LLM-Guided Search** | 保留现有 Advisor 的结构化回复、F0 token 预算和模型隔离。由 LLM 输出已测父配置、一个或多个可搜索参数的变更和理由，无需预先给出候选 ID 菜单。决策接点补全参数，基于完整合法池校验、去重和记来源。固定字段变更、未知父配置和越界组合均拒绝。 |
| **共同输出** | 候选批次沿用当前轮次给出的额度，记录提案来源、父配置及实际参数。若合法提案不足，只提交有效提案。对照记录应能区分 LLM 提案、规则补位和后续扩展。 |

现有 M×N loop 仍由当前入口接收至多 2 个锚点，并按现有扩展阶段构成最多 9 个实测候选。**本阶段对照的是锚点决策**。扩展规则、轮次和停止条件保持一致。Heuristic 的合法池补位属于候选决策，与按停滞轮次触发的 Scheduler restart 分开。

## 3. 架构标注位置

| 位置 | 本阶段拟修改 | 保持现状 |
|---|---|---|
| [03 §A Ownership](03_function_blocks.md#a-build-ownership-single-main-developer--parallelizable-blocks) 和 [§B Interfaces](03_function_blocks.md#b-minimal-interfaces-python-like-contract-not-implemented-code) | 在 Explorer 下标注 Heuristic 与 LLM 共用的 `propose_round` 及 C0 归属 | Runner、Tracer、RuntimeAdapter 和原有通用接口 |
| [04 §C Logical components](04_architecture.md#c-logical-components) 和 [§D Source tree](04_architecture.md#d-source-and-configuration-tree) | 在 SearchPolicy 节点标出两种可替换决策及文件位置 | [§B Main data path](04_architecture.md#b-main-data-path) 的执行顺序及测量阶段 |
| [06 §2 Contracts](06_dataflow.md#2-data-contract--ownership-matrix) 和 [§6 Feedback loop](06_dataflow.md#6-feedback-loop-with-decision-ownership) | 标出同一 F0 进入两种策略、C0 经同一合法性检查。写明 LLM 生成参数与提案来源 | [§3 Per-candidate execution](06_dataflow.md#3-per-candidate-execution-exact-sequence-and-data-flow) 的执行和采集流程，[§7 Persistence](06_dataflow.md#7-persistence-filenames-and-re-analysis) 的归档结构 |
| [09 Round 0 and feedback rounds](09_map_elites_matrix.md#round-0-and-feedback-rounds) | 引用本计划，并标注对照点只在锚点决策 | Round 0、候选扩展和现有停止规则 |

## 4. 开发与验收

| 步骤 | 代码位置 | 验收 |
|---|---|---|
| 实现 Heuristic | 新增 `src/edgellm/explorer/heuristic.py`，在 `plugins.py` 注册 `heuristic_local_search` | 合法单参数近邻、次优父转移、无可行父、确定性补位、固定字段锁定和去重均有检查。Heuristic 无模型进程。 |
| 实现 LLM 参数生成 | `explorer/search.py::propose_round` 与 `explorer/local_advisor.py` 的结构化回复 | 从同一份 F0 直接生成此前未展示的合法配置。旧 ID 菜单无需参与新决策，非法组合无法进入测量。 |
| 接入同一决策点 | 复用 `core/scheduler.py::_feedback_rounds` 现有提案调用。必要的策略选择或锚点合法性映射限于这个调用边界 | 通过同一 C0 和 CapabilityGate。Runner、Tracer、轮次推进、候选扩展、预算、早停、续跑和最终确认协议保持原样。 |
| 验证对照 | 先重放同一份 Smoke F0。需要真机验收时，两条路径沿用 §1 的同一 Smoke 协议 | 从相同配置、相同记录出发，只比较决策输出。核对提案来源、合法性、去重及历史隔离，每次决策使用相同额度。 |

对照报告将开发集搜索轨迹与独立留出集确认分开。合法提案率按有效、去重的锚点除以策略实际提交的锚点计，扩展器生成的后续候选单独计数。决策时间从策略调用开始，到返回经校验的锚点为止，包含 LLM 的启动、推理和退出时间。

`./boot.sh` 启动或续跑对照。对照的两条路径共用同一测量身份，便于原样复用 Round 0 manifest，并用独立结果目录、索引和搜索历史隔离后续证据。报告位于 `results/amd_feedback_09a_phase1/comparison.md`。使用 `./boot.sh --report-only` 能校验归档参数变更与提案来源，并重新生成报告。

**延期项目**包括直出整轮候选并移除现有扩展、共享正式 Round 0 快照导入、4 轮／36 候选的硬预算、基于 3% TPS 或 Pareto 收益的停滞早停、Scheduler restart、时间上限和 5 次最终确认。后续需要这些功能时再单独变更运行循环与实验协议。
