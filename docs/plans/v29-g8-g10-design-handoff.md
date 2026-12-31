# V29 G8–G10 跨轨设计审核入口

本文保留跨轨审核的原始输入索引，并追加本轮交付入口。文档中的原基线、计划状态与实测范围是历史坐标。G10 暂为原生插件轨道的建议名称，尚未登记为正式 Gate。

## 本轮交付索引

产品代码/迁移基线 `f73faab2`；下列交付是基线上**未提交的工作树文档候选**，仅 checkout 基线不会看到新节。两轮 Review 记录的摘要绑定上一版候选；随后用户将真实 DeepSeek Flash 提为 G8-A 联验硬门槛，以当前 G8 计划与路线图为准。尚无产品实现、真实调用结果、生产启用或新 Gate 结果。

| 文档 | 负责什么 |
|---|---|
| [现状审核与证据分账](../reviews/v29-g8-g10-baseline-review.md) | 代码/迁移/测试入口、历史验收边界、冲突与未解决实施风险 |
| [共同合同](../designs/v29-g8-g10-common-contract.md) | 权威表、调用/提交时序、事务和撤销不变量 |
| [统一路线图](v29-g8-g10-roadmap.md) | DAG、阶段验收、前置分类、首批并行分派和共享写点 |
| [G8-A / G8-F 实施计划](v29-g8-agent-delivery.md) | DeepSeek Flash 真模型联验、离线 fake 回归、CopilotKit/CLI 与原 G8-F；§D 冻结 A1 provisioning、effect lane、adapter、A3 判定与 S1/S2 文本流接口；§D.6 记录 B3-M 前置 |
| [G8-S Deep Plan §16](v29-g8-durable-run-streams-deep-plan-2026-12-26.md#16-f73faab2-重审首版与完整矩阵) | WP0–WP7 对账，首版文本/重读/terminal 与完整矩阵拆分 |
| [G9 草案 §14](v29-g9-async-multilang-plugins-gate-2026-12-29.md#14-f73faab2-重审和可派工切片) | 真实 PG、工具链 probe 退出、运行时、调度与原 G7-X 的 post-commit 续接 |
| [G10（暂名）§9](v29-native-tool-plane-2026-12-29.md#9-f73faab2-修订g10暂名首版派工) | macOS host-owned 真 Swift 的两工具与 native lifecycle 接线 |
| [持久执行先例与延期决定](../reviews/v29-durable-execution-prior-art-2026-12-31.md) | 五个外部系统的候选机制、两轮 Oracle 复核，以及"当前不做持久化增强"的范围声明 |
| [两轮独立只读 Review](../reviews/v29-g8-g10-doc-review.md) | 边界/DAG 与可派工性，及整合处置，不是产品评审 |

## 按轨道阅读

| 轨道 | 先读 | 审核时要区分 |
|---|---|---|
| G8 产品纵切 / G8-F | [V29 主设计 §13](../designs/v29-multilang-cordis-agent-2026-12-09.md#13-实施阶段与硬门槛)、[CopilotKit 与 Provider 配置研究](v29-g8-copilotkit-frontend-research-2026-12-26.md) | 现有 G4 run/worker 与第一个可用 Agent；原 G8 故障、安全、恢复及冻结；前端研究不等于实施。 |
| G8-S Durable Run Streams | [Deep Plan（WP0–WP7）](v29-g8-durable-run-streams-deep-plan-2026-12-26.md)、[G5H/G8-S 接口](../designs/v29-g5h-g8s-interface-addendum-2026-12-27.md)、[Hatchet 流式研究](v29-hatchet-streaming-research-2026-12-26.md) | migration 17 与内部 append/CAS 证据不同于客户端可回放的持久文本流。先核对 [stream registry](../../v29/tests/test_stream_registry.py) 和 [append gate](../../v29/tests/test_stream_append.py)，再划分 Agent 首版与完整 G8-S。 |
| G9 异步 Wasm | [Gate 定义草案](v29-g9-async-multilang-plugins-gate-2026-12-29.md)、[G9-0 计划](v29-g9-0-toolchain-spike-plan-2026-12-29.md)、[工具链 spike](../reviews/v29-g9-0-toolchain-spike-report-2026-12-29.md)、[语言扩展调查](../reviews/v29-g9-0-language-expansion-2026-12-29.md)、[WASI 0.3 上游研究](../investigations/v29-wasi03-multilang-harness-research-2026-12-26.md) | 区分宿主实验、真实 PG 内执行、Cordis 调度与跨事务续接。该草案将历史 G7-X 并入 G9-5。工具链条件未闭合时，不从 spike 推导三语言通过。 |
| G10（暂名）Cordis 原生插件 | [RepoPrompt 域划分](v29-repoprompt-port-split-2026-12-29.md)、[原生工具面计划草案](v29-native-tool-plane-2026-12-29.md)、[Provider Registry 提案及复核](v29-provider-plane-2026-12-30.md#9-oracle-评审2026-12-30)、[Swift 工具 spike](../reviews/v29-repoprompt-tool-spike-2026-12-29.md) | 前两篇有演进中的候选方案，不择句当作冻结合同。Swift sidecar 可运行不等于它已经由 Cordis 管理；统一插件生命周期不等于新建 provider 权威。 |

## 收敛时必须带上的现有约束

- 阅读 [仓库约定](../../AGENTS.md)、[权威矩阵](../designs/v29-authority-matrix.md)、[威胁模型](../designs/v29-threat-model.md) 和 [保留与恢复](../designs/v29-retention-restore.md)。
- 用 [G7-5 交付](../reviews/v29-g7-5-integrated-delivery-2026-12-30.md) 与 [偏差台账](../reviews/v29-g7-deviation-ledger.md#3-未覆盖延期与禁止扩写) 区分同步 G7 qualification、生产启用、fixture-only 绑定和未交付项。
- 用 [pre-G7 排期 §4](v29-pre-g7-cleanup-and-sync-host-import.md#4-可与同步-g7-并行的遗留工作) 核对 A/B/C 依赖；只把新路径实际消费的能力列为硬前置。Harness 约束另见 [Cordis Harness 计划](v29-cordis-harness-plan-2026-12-26.md)。
- `v29/.scratch/`、私有 Oracle 导出及本机外部仓库未随本文移交。报告中的本机路径是复现线索，不是当前可用输入。缺物件时注明不可复验，不补造证据。

建议下一轮先核对现树和冲突，再写总体设计与依赖排期；随后逐轨增订或新建实施计划。第一个联合验收候选是：受控模型驱动同一 run 调用 pinned 只读 Swift 工具，Cordis 留 receipt，客户端重连能补读已提交文本，dispose 后工具拒绝新调用。该建议不替代审核，也不把 G8-F、完整 G8-S 或 G9 变成前置或已通过项。
