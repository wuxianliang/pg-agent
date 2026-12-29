# V29 遗留清理与同步 G7 开发计划

本文件是后续开发的工作流、排期和交付清单。基于 `5fd13885` 的审计与 Oracle 规划，结合后续冲突复查和用户确认的排期。同步 G7 可以与部分遗留清理并行。启动每个工作项时，以实际候选源码、现有合同和当前测试入口为准。[遗留审计](../reviews/v29-pre-g7-debt-audit-2026-12-28.md) · [G7 主设计 §6、§7、§13](../designs/v29-multilang-cordis-agent-2026-12-09.md) · [开发策略](v29-development-strategy-2026-12-18.md)

## 1. RepoPrompt 工作流用法

| RepoPrompt workflow | 用在什么地方 | 本次交付 |
|---|---|---|
| **Orchestrate** | 启动和协调第一批工作项，之后在多条实施线并行时继续使用。输入本文件和指定任务 ID。 | 分派独立写集，核对子任务实测结果，协调 README、迁移和正式绑定的合入顺序。 |
| **Plan & Build** | 表中标为此工作流的独立任务。输入对应任务行、审计小节和既有 plan，沿现有合同完成实施、验收和记录。 | 一次交付一个可验证切片，包括证据对账、测试补齐或已定义行为的实现。 |
| **Deep Plan** | 同步 G7、尚未定义的生产权威、跨模块事务和恢复协议。输入相关设计、源码、验收边界和本文件的依赖。 | 提交仓库内可执行的专项计划，明确接口、逐路径写集、依赖、验证矩阵与实施切片。按该计划另开 **Plan & Build** 实施。 |
| **Investigate** | 实跑发现既有合同与实际行为不一致、证据归因不清，或无法确认某项是否需要生产改动时。限定到一个问题。 | 给出可核对的原因、实际路径和影响。若涉及新事务或权威，交回相应 **Deep Plan**；若是已定义行为的局部缺口，回到原 **Plan & Build**。 |
| **Review** | 对 G2 后继绑定、G7 native/事务切片和最终综合验收做独立复核。使用实际候选及其 diff 和证据。 | 核对范围、负例、历史证据引用及回归。验收结果以实际测试为准。 |

启动时在 RepoPrompt 选择表中的工作流，任务消息写明 `读取 docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md，执行 <任务 ID>，基线为 <commit>`，附上对应专项计划、证据和当前上下游状态。Orchestrate 中可以并行派发独立任务。实施用各自工作树，涉及同一共享文件时由协调者指定写入顺序。

## 2. 第一批任务与合入顺序

| ID | 工作流 | 任务与范围 | 完成条件 |
|---|---|---|---|
| A1 | **Plan & Build**，完成后 **Review** | G2 M9 后继绑定与 M8-R。沿用 M9 派生设计和 M8-R 32 格，创建版本明确的后继绑定。负责 G2 矩阵及 ledger 的统一回写。 | 固定合入候选，重新枚举 selector，运行 base 八门、必要 supplemental 和 M8-R 的 `g4r` 32 格。校验 lane、命令、profile、cleanup、绑定和 22 行派生。M8-C 就绪时纳入同一候选，否则发布明确的 R-only 结果。 |
| A2 | **Plan & Build** | G2 M8-C 终态 successor 创建。只负责七格真实并发矩阵和独立结果。 | 三格 dual-steer 加四格 steer/barrier/resolve 双顺序，证明唯一 successor、generation 原子更新、败方零写，以及未 ready 时拒绝。若触及生产线性化点，先用 **Investigate** 确认缺口，再为该缺口开窄 **Deep Plan**。 |
| A3 | **Plan & Build** | G5 Wasmtime 52 / parser-v2 回归再资格化，连同 G5/G6、MoonBit 历史指针和版本摘要对账。 | 原 G5 要求逐项映射到后继证据，补跑未覆盖项并绑定当前候选。保留 44 的历史范围；核对 Wasmtime `52.0.1`、parser-v2 migration 25、当前 `g5h=1–5,7–25`、hole 6、probe 26。 |
| A4 | **Plan & Build** | G5H HM 退出表、H4 和 R1/R2 的证据对账。使用 A3 确认的执行坐标。 | 逐行记录实现与合格证据，缺证据的 HM 项保持 `PENDING`；保留 scoped acceptance、R1 最终 18/18 与 R2 的各自范围。将确实缺少的生产行为交 B7。 |
| A5 | **Plan & Build** | G0/G1/G1-R/G3/G3s/G4 历史台账与 scope 对账。 | 给过期状态、历史计数、已接受残余和后继实现补引用。G1-R DEV-06 回写 M2 已有实现及其生产边界。实际缺资产或能力交第二批。 |
| A6 | **Deep Plan** | 同步 G7 Host Import。把 G5 native 写域、host world、callback、capability、query 和验收放入同一专项计划。 | 对齐主设计 §7.3、§13 和 §13.4，明确逐路径写集、当前 G2/G5 输入、事务分界、外部目标处置和 §3 的实施顺序。 |

**启动顺序。** 用 Orchestrate 同时启动 A1–A6。A1 先做 selector、runner 和校验，A4 可先核对历史材料，A6 可先做设计。合入时先收齐会改变候选输入的 A2/A3 等工作，统一写 README，再冻结 A1 候选、执行正式绑定。A2 如果需要更长的生产修复，A1 可独立验收 R-only。A6 的最终上游表用实际验收坐标补齐。

**共享写集。** `v29/migrations.py`、对应 registrar、registry 测试与 manifest 按变更单写串行。`v29/README.md` 由指定收尾任务统一写入。A2 不直接回写 G2 matrix/ledger，A3 写 G5/G6 记录，A4 写 G5H 记录，A5 写自身 gate 记录，主设计由 A6 对齐。其他任务通过交付记录传递待回写内容。A1 对绑定候选的新文件和实际 blob 重新枚举，不仅更新已知失配摘要。后续任务修改 pinned 输入时，历史结果仍绑定原候选，在需要当前结论时重新派生。

G2 的历史分区为 `9/2/4/7`。正式绑定 R 且通过后预期 `10/1/4/7`，R/C 均绑定且通过后预期 `11/0/4/7`。四个 park 均满足后才可按当前分母结算 `15/0/0/7`。M8 的 `g4r` 和 G5H 的 `g5h` 分别保留自己的 profile 与探针。[G2 closure §6、§8–9](v29-g2-closure-deep-plan-2026-12-25.md) · [M8-R 计划 §9.3](v29-g2-m8-successor-ready-deep-plan-2026-12-25.md) · [G2 ledger §12–13](../reviews/v29-g2-deviation-ledger.md)

## 3. 同步 G7 启动与实施

**实现入口。** A6 给出 G7 native、admission、合同、测试和必要 SQL 的逐路径方案；A3 提供 G7 实际消费的 G5/52 回归；G2 提供当前候选的 principal、pin、effect、attempt 及选用的生命周期证据。G7 若消费 ready 或 terminal successor，分别要求 A1 的相应 readiness 和 A2 的 creation 证据。同步范围可以与第二批和四个 park 的清理并行。G2 Integrated 全量验收与 H1–H4 全退出各自保留独立排期。

| 切片 | RepoPrompt workflow | 顺序与验收 |
|---|---|---|
| G7-0 | **Deep Plan**（A6） | 明确现有 `contracts/**/expected.wit` 如何接入 `fiber-host@1.1.0`、与 `fiber-core@1.0.0` 的隔离、真实 Harness 或 runtime 路径，以及共用 registry 的写入顺序。 |
| G7-1 | **Plan & Build** | host world 与 admission。覆盖版本、world、import/export、approval 的正负矩阵，并保护 core world。 |
| G7-2 | **Plan & Build** → **Review** | native linker、回调错误边界、同 backend reentry。证明真实 guest→host→guest、fresh Store/Instance、子局部回滚、父 abort 和外层取消传播。 |
| G7-3 | **Plan & Build** | capability 与嵌套 invoke。证明执行身份、资源、有效期、父子权限交集、预算继承、深度与锁序。同步 invoke 的目标为 wasm-body。 |
| G7-4 | **Plan & Build** → **Review** | 已登记的只读 query、RLS、快照和 query log。证明 `REPEATABLE READ` 快照继承、上限及 log 与执行身份绑定；保持 Harness `observe` 的独立合同。 |
| G7-5 | **Orchestrate** → **Review** | 组合 G7-1 至 G7-4 的生产入口和故障矩阵，重跑受影响 G5/G6 回归，发布同步 G7 的限域验收。 |
| G7-X | **Deep Plan**，依赖外部执行合同 | 外部目标先返回 `external_target_requires_commit`。实际 post-commit continuation、独立 obligation、owner 恢复与补偿单独交付。完整 G7 总结按主设计清点这部分。 |

G7 query 使用 `REPEATABLE READ`，M8-R 新 debt writer 和首次 ready 发布需要 `READ COMMITTED`。A6 必须明确是否有组合路径；若有，定义事务分界、新 attempt 的归因或拒绝行为，并为这条组合路径设验收。未通过 reentry 矩阵前保持 Host Import 关闭。[G7 主设计 §7.2–7.3](../designs/v29-multilang-cordis-agent-2026-12-09.md#7-host-importcapability-与-reentry) · [M8-R 合同 §3](../designs/v29-g2-successor-ready-v1.md)

## 4. 可与同步 G7 并行的遗留工作

| ID | RepoPrompt workflow | 工作与出口 |
|---|---|---|
| B1 | **Plan & Build** | G0/G1 可执行向量与来源。补 `ES-CANON-001`、runner 范围、48 个 ID 的证据对账与实际复用来源，保留各条向量的真实执行状态。 |
| B2 | **Deep Plan** | trusted root、平台/UID 与证据合同。明确选定部署范围、跨 gate schema 缺口以及非文件证据可复算接口，再按切片实施。 |
| B3 | **Deep Plan** | 生产 Cordis Driver 与 V25 接缝。定义 descriptor、permit、durable result、projection 与 owner-lane 隔离，覆盖中断和恢复。 |
| B4 | **Deep Plan** | Cordis 生产恢复与 QueryPort。处理 scanner/upgrade、同 actor 与未知 blocker 边界及一般资源权限。G7 专用已登记 query 由 A6 设计，两者先明确是否共享权限与快照能力。 |
| B5 | **Deep Plan** | G3 执行恢复与 owner lifecycle。聚焦 owner 重启、operator reread/cancel、restore/reopen 与选定平台；与 B3 共用一个交接和结算契约。 |
| B6 | **Deep Plan** | G4 交互、请求历史、恢复与 lineage。D-G4-03/04/05/06/08 按当前权威拆切片；D-G4-07 订阅按产品范围延期，与 G8 stream wake 各自验收。 |
| B7 | **Deep Plan** | A4 识别的 G5H 生产缺口。逐项验收 late audit、真实结算或历史 replay；如果复用 G7 查验的身份或结算路径，共用既有权威。 |
| B8 | **Deep Plan** | G3s slot/phase 与 teardown 强制。如果 G7 决定依赖数据库级规则，应在消费该能力前落实。 |
| C1 | **Deep Plan** | G8 delivery declaration/completion。定义 identity、唯一 writer 与结果事实；通过 success/failure/unknown、replay/rollback/refusal 矩阵。 |
| C2 | **Deep Plan** | external inverse 与补偿。复用 B3/B5 接缝，定义 observation、原 effect、attempt 与 receipt 绑定，验收事务外 IO 与各阶段的中断恢复。 |
| C3 | **Deep Plan** | 完整 debt producer 矩阵。复用 migration 20 cleanup writer 与 21 event binding 的既有范围。等 C1/C2 和所需 settlement producer 明确后，验收四类 producer × 四状态及 replay、rollback、crash、并发 resolution。 |
| C4 | **Deep Plan** | fresh execution 策略。优先评估版本化禁止及完整拒绝矩阵；若产品选择受控准入，明确 admission、overlay 和 execution binding。合同修订若改变原 criterion，分别报告原分母与新分母。 |

B3、B5、B7、C2 先确定共同的 obligation、owner、投影与恢复接缝，随后按职责实施。C4 可独立规划，C1/C2 在各自写入边界清楚后并行，C3 最后集成。G7-X 消费外部续接所需条目。async/resource、`db.write`、retention 删除、JS/TS 与额外平台扩展按原范围保留，未来重开时记录触发条件。已接受的 C 级残余在触及对应 writer 或调用分支时定向复验。

## 5. 每次交付怎么结算

1. 固定候选、用到的前置结果和独占写集。记录实际命令、退出码、profile、lane/case、适用范围和 cleanup。已有 gate 在执行前核对 argv，新验收入口随任务交付。
2. 先验证适用的阶段 gate，再更新对应矩阵、ledger 与 README。能用现有证据对账的条目标明候选和条件；未执行或未满足的条目保留其原状态。
3. 如里程碑实际完成并且适用测试全绿，按仓库 AGENTS.md 的收尾、逐路径提交和推送约定处理；只入本里程碑文件。
4. 最后分别给出 G2 Core、G2 Integrated、G5H HM、同步 G7 和 G7-X 的结论。完整 integrated 的派生在相应生产工作合入后重跑。保留历史 receipt、旧分母和已接受的范围限定。

本计划记录排期决定。各任务的实现与验收由后续工作流完成。
