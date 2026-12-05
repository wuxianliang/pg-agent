# v26 W1 · 可行性命题与证据设计（Deep Plan）

日期：2026-12-05 · 状态：**W1 gate 通过（2026-12-05）：文档结构机检 exit 0 + owner 评审通过**；不授权实施 · 性质：纯文档计划，不授权实施
权威范围：`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §1、§5（W1）、§6
产出方式：RepoPrompt **Deep Plan** 工作流（Oracle plan 草案）+ 人工整合；所有运行结果标注为 `待实测`，未决绑定标注为 `missing`
下游：W2–W8 各自的 Deep Plan 以此文为输入；本文不写代码、不改合同。

---

# v26 W1 可行性命题与证据设计 Deep Plan

日期 2026-12-05 · 状态 草案，待文档结构机检与 owner 评审 · 性质 纯文档计划

## 1. 摘要与目标

W1 将 P1–P5 分解为可证伪的断言，为每条断言规定观测点、探针、独立预期值和机器比较规则，并按总计划分配 W2–W8 的对抗向量。方案沿用现有引擎、目录和事务合同，在制品校验、实例创建、错误返回、取锁、提交与恢复处布置观测。W1 的退出闸门是文档结构机检与 owner 评审。P1–P5 各自仍须在后续步骤取得至少一条实际正向证据和一条实际运行的对抗向量。本文中的运行结果均为 `待实测`，尚缺的物理绑定或评审决定标为 `missing`。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §1、§3、§5、§6

## 2. 当前状态与背景

### 2.1 权威范围

| 命题 | 总计划要求验证的行为 | 主要证据归属 |
|---|---|---|
| P1 | 受信纯计算 body 可以在 PG 库内加载执行，每 step、每 attempt 均不共享可变 guest 状态 | W2，W7 联合复核 |
| P2 | trap、PG ERROR、cancel 后原 backend 存活并可继续服务，残留可清理 | W3，W7 联合复核 |
| P3 | 组合面的权威可由 PG 行证明，并发下无旁路写，逆回放只回收自己的贡献 | W4、W5，W7 联合复核 |
| P4 | 至少两种不同语言的 body 共享同一 ABI，由同一引擎加载执行 | W6，W7 联合复核 |
| P5 | 崩溃后从 PG 行恢复，不重复效果、不丢逆、不把 `unknown` 当失败重试 | W8 |

总计划 §2、§4、§5 决定周次、范围和闸门。`v26/integration-debt.md` 仅用于排除正式版接缝。组合事务按 **transaction-boundary-v1 v0-draft + 2026-12-05 owner-decision addendum** 联合读取，重叠主题以 addendum 的精确覆盖条款为准。`logical-schemas-v2` 仍为 `v2-draft`。总计划的范围、实施身份与放行节奏已获 owner 批准（2026-12-05）；本文已通过文档结构机检与 owner 评审（2026-12-05）。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §1–§5、§8；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §0–§2

### 2.2 调用链、状态所有权与观测边界

| 边界 | 合同约束与观察位置 |
|---|---|
| 制品 → 加载 | `pgagent_wasm.execute_step` 是逻辑引擎入口。逻辑制品身份与特定 engine/compiler 的 build 分开。加载前须核验 source、cwasm、engine fingerprint、compiler options、approval 和 attestation，并区分运行时兼容性与批准真实性。W2 沿用 `artifact → approval → build` 主链及 v2-draft 的 attestation 绑定。 |
| 加载 → guest 调用 | W2 采用 zero-import component。每 step、每 attempt 创建独立 Store 和 Instance。可复用的是 backend 本地 Engine、不可变 Component 和已验证编译缓存。线性内存、mutable global、可变 table 属于实例。实例丢弃只回收实例私有状态。 |
| 调用 → 错误返回 | SQL 可见入口是唯一 outer boundary。内部子事务是局部错误边界。普通可分类错误可以返回 typed outcome。cancel、statement timeout、FATAL 和外层 abort 按 F5 传播。 |
| outcome → PG 持久事实 | 受信 `CordisTxOwner` 会话拥有顶层事务，每事务至多一个逻辑根入口。组合面决定 effect 并落账。`step_receipt` 由受控 host 写入，主键为 `(execution_id, attempt)`。成功 effect、对应逆、receipt 和 progress 在其顶层事务内原子提交。普通失败诊断写入存活的根帧，外层 abort 连诊断 receipt 一并回滚。 |
| 已提交事实 → 退役与恢复 | 权威写入在合同规定的锁下发生。逆消费按 seal 后的 `seq DESC` 前缀恢复。COMMIT 应答丢失时，在新事务中先取权威锁，再按稳定 `step_key + input_hash` 查验。 |

`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §3–§5、§7–§10；`v26/contracts/schema/logical-schemas-v2.md` §1–§2；`v26/contracts/transaction-boundary-v1.md` TB1.4–TB1.14、TB2.1、TB3、TB4

物理 DDL 可观测到内联 source/cwasm 字节的 SHA-256 检查、复合外键和 receipt 形状。它未实施装载校验、角色授权或组合面写入口。`CordisAuthority`、`FiberRegistry`、`Episode`、`PinC`、`EffectJournal`、`InverseLedger`、`StepCheckpoint`、`LifecycleProgress`、`EffectTarget` 是事务合同的逻辑投影。它们的实际关系、列、权限和入口由负责周次的 Deep Plan 绑定，目前为 `missing`。`pgagent_wasm_loader` 与 `pgagent_wasm_receipt_writer` 在逻辑合同中是不同角色，实际授权须由观测证明。`v26/contracts/schema/0002_pgagent_wasm_catalog.sql`；`v26/contracts/schema/logical-schemas-v2.md` §1–§2；`v26/contracts/transaction-boundary-v1.md` §6.3

### 2.3 证据风格与复用范围

沿用 Z2 的 `case → cell → expected/observed` 层次。语料、比较规则和预期拒绝类别先冻结，语料勘误与候选偏差单独登记。沿用脚手架摘录的 Z3 target/observer 双连接与恢复基线。沿用 Z4 将矩阵四态、review 标签和 capture-only 完整性分别记录的做法。Z3 README 与对应 closeout、Z4 README 与独立 deviation ledger 未随本次附件提供正文，对这些文件的新增细节核对为 `missing`。本文只采用脚手架已提炼的口径和所附 Z4 裁决可核对的证据说明。`v26/z2/README.md`；`v26/z2/evidence/m2-spec-conformance-matrix.json`；`v26/z3/README.md`；`v26/z4/README.md`；`v26/designs/epoch-interrupt-decision-v1.md` §0.1、§1、§12；`docs/reviews/v26-z4-epoch-interrupt-spike-conformance-matrix-2026-12-04.md`

## 3. 证据设计

### 3.1 证据记录与比较规则

每个 case 固定输入、角色和调度。一个 cell 比较一项命名断言，例如同一 case 的 `same_backend`、`no_lock_residue` 和 `next_guest_ok` 分开判定。每次运行使用独立 `run_id`，原始附件以运行区分，修复性重跑保留首次记录。机器证据以 `v26/w<n>/evidence/<run-id>/<case-id>.json` 为建议落点。各周如采用等价的既有布局，矩阵必须能定位到确定的运行、case 和 cell。

| 记录 | 必填字段与规则 |
|---|---|
| case | `case_id`、`week`、`propositions`、`source_refs`、`evidence_level`、`kind`（`positive`、`adversarial` 或 `control`）、`actors`、`fixture_refs`、`schedule`、`expected`。在运行前冻结输入、expected 与比较器口径，登记摘要。 |
| run | `run_id`、`plan_revision`、`environment`、`fixture_digests`、`execution_status`、`observed`、`raw_refs`、`boundary_text`。记录 PID 与启动身份、事务角色、隔离级、屏障命中、因果次序以及对应 SQL 或探针原始结果。 |
| cell | `assertion_id`、`expected_ref`、`observed_ref`、`comparison`、`state`、`reason`、适用的 `stop_condition_ref`。支持精确值、集合、多重集、顺序和允许区间比较。区间须预登记来源。 |
| closeout | 按命题、证据等级与四态汇总。矩阵保存运行和 cell 引用。deviation ledger 保存未命中窗口、探针缺口、环境限制、勘误、首轮否决事实和修复性重跑关联。 |

四态严格为 `pass`、`fail`、`not-applicable`、`missing`。`pass` 表示有效观察满足命名断言。`fail` 表示有效观察推翻断言，是有效否决证据。`not-applicable` 必须附可核对的根因。未运行、注入未命中、原始凭据丢失或无法判定的必要格记 `missing`，计划中的运行状态写 `待实测`。业务结局 `unknown` 单独记录在 `observed`，例如 W8 预期业务保持 `unknown` 且没有重派，观察满足时该 cell 为 `pass`。总计划的“只有 `missing` 算未过”用于证据完备性。候选能否推进另按各步 gate 和 §6 判断。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §3.2–§3.3、§5–§6

并发和故障 case 由目标 backend 之外的驱动持有调度与证据。关键窗口用屏障或可独立复核的事件定位。跨进程时间戳用于诊断，因果顺序以屏障确认、等待关系和事务可见性为准。观察连接和测试控制分开标识。恢复后的 PG 快照应在目标事务结局可观察后重新采集。未终结事务、权限不足、观察连接误用或目标身份不符均须记录到对应 cell。

### 3.2 P1 · 观测每 step、每 attempt 的可变 guest 状态隔离

**观察路径。** 在 W2 的受信 `execute_step` 纵切中，固定同一已批准的 zero-import 探针 component，先验证完整信任链并执行一次正向调用。在 backend 主执行路径记录与 `(execution_id, attempt)` 和逻辑 step 关联的 Store/Instance 创建、进入、退出及清理事件。创建标识使用本次创建的关联 ID，保留 backend 启动身份。同一地址可被分配器重用。`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §3、§7、§10

**guest 探针。** 在同一调用内先读取确定初值，再写入当次唯一标记并读回。探针覆盖线性内存、mutable global、可变 table 中可辨别的函数引用，逐个返回标量或规范化 bytes。句柄以实例私有可变状态观测，探针保持 zero-import。若某类探针无法在选定夹具中暴露，该类别记 `missing`。同 backend 至少跑两种序列：

1. 同 fiber 的不同 step 依次调用同一 component，前一 step 成功写入标记，后一 step 首读必须为夹具初值。
2. 同 `execution_id` 的新 attempt 在前一 attempt 修改状态并 trap，或在上层确认 rollback 后执行。用 trap 前的测试观测或等价的已验证探针路径证明写入已发生。新 attempt 首读必须为初值，且装载路径可复用已验证 Component。

另以两个 backend 执行相同夹具并使用不同标记，分别记录归属与读回值。它补充 backend 边界证据，同 backend 序列承担发现 warm-cache 路径污染的断言。

| 断言 | expected | observed |
|---|---|---|
| `guest_initial` | 每个 step/attempt 对每类状态的固定初值 | guest 首读值，按类别记录 |
| `guest_write_readback` | 本次标记精确读回 | 写入后读值，或失败前独立探针事件 |
| `guest_inherited_markers` | fresh 路径无上一调用标记 | 后续首读与先前标记的比较 |
| `fresh_creation` | 每次调用各有一组与当前身份绑定的 Store/Instance 创建记录，前次实例退出后不再被调用 | 后端生命周期事件、缓存命中及调用身份 |
| `sensitivity_control` | 已知复用的测试控制中，第二次首读出现第一次标记，比较器报告继承 | 同一探针经过测试专用已知复用夹具的原始输出与比较结果 |

敏感性负对照仅在隔离夹具中建立，使用与候选路径同一探针和比较器。若负对照漏检或写入探针无读回证据，对应候选隔离断言记 `missing`。若有效候选观察显示继承或复用，记 `fail`。持久 effect 的恢复另由 P3 和 P5 验证。

### 3.3 P2 · 共同判定进程、连接、残留与下一请求

W3 分别为 trap、受保护的普通 PG ERROR、cancel 冻结独立循环及其 `N`。每轮记录调用前基线、注入命中、分类、同连接恢复与下一请求。普通 PG ERROR 只在后续 Deep Plan 确定的受保护边界注入，实际入口与 PG memory context/RSS 阈值为 `missing`。外层 SQL ERROR 与普通 PG ERROR 分格，前者执行合同规定的外层 abort。显式事务如进入 failed transaction，驱动先按协议 `ROLLBACK`，再验证原连接。`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §4、§10；`v26/contracts/transaction-boundary-v1.md` TB1.9–TB1.10、TB3.2

| 维度 | 观测点与探针 | expected 与 observed 比较 |
|---|---|---|
| 进程 | target 读 `pg_backend_pid()`。observer 取 `pg_stat_activity.backend_start`，外部观察器记录进程创建身份、存活和退出事件。 | 注入后仍为同一活进程，PID 与启动身份均匹配，无异常退出。 |
| 连接 | target 固定客户端会话 ID，关闭自动重连，记录连接错误、事务状态及恢复操作，再读 `pg_backend_pid()`。 | 原物理连接保持，恢复后仍映射原 backend。重连成功另记恢复事实，原连接断言仍以原连接观测为准。 |
| 残留 | observer 比对 `pg_stat_activity` 的 `state`、`xact_start`、`backend_xid`、`backend_xmin`，并按目标 PID 比对 `pg_locks`。target 在等价采样点记录子事务深度、PG memory context、活跃 Store、调用资源及 PG 写集。外部记录 RSS。 | 无本轮新增且应释放的锁、xid/xmin、子事务或活跃调用资源。PG 行符合 failure-commit 或 abort。内存与 RSS 分别比较预登记的 warm baseline、容许区间与跨轮趋势。仅采到 PG memory context 时，native heap/RSS 断言按实际覆盖记 `missing`。 |
| 下一请求 | 在原连接依次执行 `SELECT 1` 和固定已知成功的 `execute_step`，记录输出、实例身份与应有 PG 行。 | 普通 SQL 返回 `1`，guest 请求输出匹配预期，使用 fresh instance，允许的 receipt/effect 差量准确。 |

trap 期望为 `guest_trap`。受保护的普通 PG ERROR 比较源 SQLSTATE、`host_sql_error` 与子事务回滚。cancel 和 statement timeout 必须在外层保真为 `57014` 或使外层事务按 F5 失败，观察不得出现可吞噬的 typed outcome 或取消后的 guest 输出。并发发生 cancel 与 epoch/fuel trap 时，分别采集发送方请求、backend 可见的 pending cancel、trap 与外层分类。已证实 prior cancel 的格期望 `57014` 优先。仅记录发送成功无法证明 backend 已观察到取消。`v26/contracts/schema/logical-schemas-v2.md` §4.1、§6；`v26/designs/epoch-interrupt-decision-v1.md` §0.1

W3 预算格记录必填预算、guest entry、实际计量、拒绝阶段与结果。fuel 始终必填，缺失时关闭执行，耗尽时按合同分类。启用 epoch 的普通调用记录 finite deadline、floor tick budget 与 armed fuel，拒绝无效或要求硬墙钟保证的输入。epoch 的延迟数据只支持粗粒度、非确定性的 best-effort 中断。未启用 epoch 的隔离控制单独登记适用范围。探针本身的运行超时不充当墙钟保证。`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §5；`v26/designs/epoch-interrupt-decision-v1.md` §0.1；`v26/contracts/schema/logical-schemas-v2.md` §4.1

### 3.4 P3 · 机检旁路写与精确逆

#### 3.4.1 写面清单、持锁因果链和 PG 差分

W4 Deep Plan 将 `FiberRegistry`、`Episode`、目标与生命周期推进、`InverseLedger`、对应 effect/progress 及用到的发布控制面映射为 `write_surfaces`。每项绑定物理对象、操作、授权入口、允许角色、事务类型、首锁谓词、后续锁和保护行。读取 `pg_class`、`pg_proc`、`pg_namespace` 与实际角色成员关系和权限投影，将可达关系写、可写视图、触发器或可写函数逐项分类。`LifecycleTx`、`RetirementTx` 等需要 authority 的入口，先锁相应 `CordisAuthority` 行并在锁后重读。`InvokeRootTx` 按其合同取 consumer `Episode FOR SHARE` 与所需 canonical key 锁。机检分别验证这两类入口。`v26/contracts/transaction-boundary-v1.md` TB1.4–TB1.8、TB2.2、TB4.12、TB5.6、TB5.8–TB5.9；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` OD-Z5-4

1. 用受信合法入口和匹配的事务环境做正对照，确认观察器能识别预期提交差量。对同类对象用普通 caller 做越权负例，输入应在有权路径上确实会改动目标，保留实际角色、入口、SQLSTATE、命令结果和影响行数。
2. 用 backend A 持有合同所指的具体权威行，按屏障驱动 backend B 和 C 竞争同一保护域。记录锁点、权威行坐标、`pg_blocking_pids(<pid>)`、等待事件和 PG 快照。观察可通过事务等待呈现，将等待边与实际锁点关联。仅有关系锁或单次 `pg_locks` 快照不足以证明持有正确行锁。
3. A 分别走 COMMIT 与 ROLLBACK 两种调度，记录 B/C 何时恢复、锁后读到的前提及实际提交写集。每次从独立 READ COMMITTED 观察点读 registry、effect、逆和 progress 的稳定排序投影。期望等待期间无竞争者权威提交，释放后按锁后状态推进。权威锁须早于可回滚 attempt 边界，在普通失败诊断提交前仍有效。
4. 比较 `uncovered_write_surfaces = ∅`、`unauthorized_accepted = ∅`、`unauthorized_committed_delta = ∅`、`writes_without_required_lock = ∅`、`unexplained_committed_rows = ∅`。拒绝但有越权持久差量，或入口已接受写而恰好零行变化，均推翻对应断言。写面未绑定、角色或等待归属不明时，相关格为 `missing`。

#### 3.4.2 逆账本与所有权

在同一 `(fiber, episode)` 内取 seal 后已提交逆行，以 `seq DESC` 重建全序并保留原 effect 身份。观察每次 `RetirementTx` 前后逆状态、补偿目标、receipt 和 progress。expected 由 fixture 的前向写入与合同独立推导。

| 断言 | expected | observed |
|---|---|---|
| 选择与 seal | 未排空或未 seal 时不得消费。seal 后不得追加正向逆。合法消费从剩余后缀头部选择。 | episode seal、准入锁等待、已提交账本与逐次选择记录。 |
| 顺序与损坏 | 正常消费序列严格 `seq DESC`。精确 `consumed` 为封存序列前缀。已消费位置缺口、实际逆序或重复消费触发 `CORRUPT_STOP`。 | 对完整账本、逐次消费事件和提交差量复算。序号值有空洞时仍按实际行位置判断。 |
| 精确所有权 | 补偿前按 stable key 取目标锁，比较原 effect ID、版本与观测域。身份不符或目标缺失时按合同写 `inverse_failed`，保持后缀与关闭阻塞。 | 锁点、逆描述符、锁后 owner/version/domain、目标前后快照、失败标记、诊断和 progress。 |
| 原子消费与观察隔离 | 成功补偿、`consumed` 和 progress 同事务落定。普通观察者在逐逆期间只能得到 `Unloading` 的允许结果，或最终关闭结果。 | 权威审计连接读取逐逆前缀，普通连接核对其可读投影和结果，最终关闭由独立 `L-Unload` 提交。 |

存在 `inverse_failed` 时，自动路径禁止跳过、重试或标成 consumed。若发现 `compensated_unknown`，单独核对原身份、owner 授权、失败 receipt、隔离或安全清偿证据与降级标识。精确前缀不计该条。没有合同要求的解除阻塞证据时，后缀与关闭保持阻塞。逐逆期间若普通读者可依赖部分补偿前缀，该格为 `fail` 并回设计/owner。`v26/contracts/transaction-boundary-v1.md` TB4.7–TB4.14；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` OD-Z5-2、OD-Z5-3

### 3.5 P4 · 正例与交叉负例共同验证同 ABI

W6 冻结同一引擎、同一 `abi_version`、同一 world 和 `standard32` profile，记录两种不同语言各自的工具链、适配器、制品摘要与外部结构检查结果。实际语言组合、组件字节及 ABI 比对命令参数为 `missing`。两个构建路径须确实提供两种不同语言的 body 才能关闭 P4。语料至少包含空/非空 bytes、长度边界和对调后结果必然不同的一对输入。每种语言通过同一加载入口运行正例，输出精确 bytes 和合同分类均与预冻结 oracle 比较。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §1、§5 W6；`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6.1–§6.2

| 断言 | expected | observed |
|---|---|---|
| 两种语言的正例 | 同一 profile 下结构相同，每条输入得到独立 oracle 的结果 | world、签名、imports/exports、加载分类、输出 bytes 及精确摘要 |
| 双向交叉负例 | A 使用 B 路径产生的错误形状时，在指定 ABI 阶段拒绝。B 使用 A 路径产生的错误形状时同理。每格仅改变一个 ABI 维度。 | 正常信任链校验记录、shape 差异、准确拒绝阶段与分类、无 guest entry 或效果 |
| 封闭形状与语料敏感性 | 未知 export 与 legacy 形状按装载合同拒绝。仅改变语义、且类型仍合法的样本由独立输出 oracle 检出。 | 结构拒绝和输出差异各自记录。输出不等的控制格验证语料可区分输入语义。 |

结构负例使用自洽、经测试批准的制品链，确保命中 ABI 检查。若只观察到更早的信任链拒绝，该 ABI cell 记 `missing`。Z2 的 host 编解码矩阵用于参考语料组织。装载与 guest 调用证据由 W6 实际产生。`v26/z2/README.md`；`v26/contracts/schema/logical-schemas-v2.md` §1.4、§1.5、§7

### 3.6 P5 · 从 PG 行独立复算不重复效果、不丢逆

恢复决策与证据复算分别进行。恢复方按 TB4.5 以新事务和锁后读作决定。独立观察器在事务结局明确或已记录为 `unknown` 后，从一致的只读 PG 快照导出基线与终态。故障控制日志用于定位窗口，最终效果结论来自 PG 行。

| 事实 | 可用身份与 SQL 观察形状 |
|---|---|
| 尝试 | 按 `execution_id` 读取 `pgagent_wasm.step_receipt`，按 `attempt` 排序。投影 `input_hash`、`output_hash`、`output_commitment_contract` 及制品/批准链坐标。receipt 主键只保证同一 attempt 的唯一性。 |
| 已提交结局 | 按 `<step_key>` 读 `StepCheckpoint` 的 `input_hash`、原结局、effect 关联及提交进度。适用身份包括 lifecycle 的 `(fiber,episode,rule_id,progress_index)`、根步稳定身份与退役的 `(fiber,episode,seq)`。 |
| 实际效果与逆 | 按 `<step_key>` 和原 effect 身份从 `EffectJournal` 连接对应目标贡献、逆描述符和 progress。导出每项 `target_key`、原 effect ID/版本、可比较贡献、应有逆身份和消费进度。逆条目按同 episode 的 `seq DESC` 导出。 |
| 保留与负证据 | 记录取锁、查验身份、成功必留 checkpoint 的依据、合法对账窗口以及保留完整性。缺窗口内完整性，或无法证明成功必留行时，保持 `unknown`。 |

组合面物理映射与实际 retention window 为 `missing`，分别由 W4/W7/W8 随其观察面绑定。SQL 观察以稳定键显式投影，保留原始行和重复项。采用同一快照关联关系，避免跨语句按不同时间点拼装结果。`v26/contracts/transaction-boundary-v1.md` TB3、TB4.1–TB4.10；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` OD-GEN-1–OD-GEN-4、OD-Z5-6

1. 先由 fixture 输入和 PG 基线独立列出一次逻辑步产生的 effect 多重集、每个 effect 对应的逆、目标行净差量和最后已提交 progress。允许一个逻辑步产生多个合法 effect，允许多个失败尝试存在各自合规的诊断 receipt。
2. 对每个稳定步键，把所有 attempt 对应的已提交 effect 合并，以效果类型、目标及语义贡献分组保留计数。比较实际 effect 多重集与一次执行的 expected，并核对每个实际 effect 的原始身份对其应有逆的关联。用历史 effect 行与目标差分相互校验。只有覆盖所有效果写点且测试效果可区分重复施加时，才关闭“不重复效果”断言。覆盖式更新若可能抹去重复痕迹，该子格记 `missing`。
3. 按最后已提交 progress 与已提交 `consumed` 前缀复算恢复起点。核对原 effect 历史未消失、对应逆未丢失、补偿目标差分与 progress 在同一次消费中提交。对 `n` 条已 seal 逆覆盖 `k=0…n` 的恢复类别，`k<n` 指向剩余首条，`k=n` 指向关闭或确认关闭。空账本按 `n=0`。前缀由实际行和状态复算。
4. 对账读取到同键同 `input_hash` 的提交结果时采信原结局。读取到同键异摘要时返回 `idempotency_conflict`，effect 差量为空。缺行且能够证明原事务未提交时，对账仅输出允许新 attempt 的决定，实际重试另开顶层事务并使用 fresh instance。证据不足时，显式保留 `unknown`，不发起新执行，也不补写确定失败。若 resolution 改变了 generation/pin，先按旧身份对账，后续新操作使用新的逻辑执行身份。

逐 case 保存 `expected_effect_multiset`、`observed_effect_multiset`、`target_delta`、`missing_inverse_ids`、`recomputed_consumed_prefix`、`last_committed_progress`、`reconcile_decision`、`post_reconcile_new_effects` 和 `attempts_started_after_unknown`。对于预期保持 `unknown` 的格，最后两个值分别为空集和 `0`。

### 3.7 W2–W8 对抗向量

以下向量均为 `待实测`。证据落点以 §3.1 的同名 case JSON 为索引。表中“拒绝”“恢复”“显式 `unknown`”是业务预期。机器状态按实际比较产生。

#### W2 · 制品信任链与最小执行纵切

**Gate**　篡改 artifact、cwasm、engine fingerprint 任一环节即拒，探针证明跨 step 无可变状态继承。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W2-01` | 测试制品提供者 → artifact/source | 改变夹具的 source 字节并保留原声明。分别覆盖 DDL 能检查的内联形状及实际加载路径中可观察的来源。 | 拒绝。记录最早承担拒绝的边界。信任链未完成时无 step receipt。 | 实际字节 SHA-256、`source_digest`、约束或加载阶段、guest entry 和 receipt 零差量。 |
| `W2-02` | 测试构建产物提供者 → cwasm/build/attestation | 两个合法夹具的 cwasm 与 build 坐标不匹配，另设一格核对 approval 或 attestation 坐标不匹配。 | 拒绝。运行时负例须在反序列化前失败，无 guest 执行。 | `cwasm_digest`、完整 build tuple、`approval_id`、`build_attestation_id`、拒绝位置。 |
| `W2-03` | 测试元数据提供者 → engine fingerprint | 以格式合法但不匹配当前运行时的 fingerprint 提供 build。 | 拒绝，无反序列化或执行。 | runtime fingerprint、目录 fingerprint、compiler options、比较结果及 receipt 快照。 |
| `W2-04` | 前一 step/attempt 的探针 body → 后续可变状态 | 写入独占标记后成功退出，另格写入后 trap 或回滚，再于同 backend 调用。 | 恢复并 fresh 执行。后续首读为初值。已知复用控制能检出继承。 | P1 四类状态与生命周期 cell、控制格结果。 |

#### W3 · 错误防火墙与预算

**Gate**　trap、PG ERROR、cancel 三类各 `N` 次循环后 backend 存活且无残留，超帽路径全部 fail-closed。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W3-01` | 测试 guest → trap 边界 | 在已确认进入 guest、已建立测试资源后触发 trap。 | `guest_trap`，局部失败按合同结算，原 backend 和连接恢复。 | trap 分类、资源清理、四维存活与下一请求。 |
| `W3-02` | 受控注错夹具 → 受保护 PG 错误边界 | 在后续计划确定的受保护探针点触发可分类 PG ERROR。另以外层 abort 格验证诊断消失。 | 普通失败按合同回滚局部状态并可提交诊断。外层 abort 零授权事实残留。 | 边界事件、SQLSTATE、子事务、锁、诊断 receipt 与 PG 差量。 |
| `W3-03` | 独立取消会话或测试超时 → target | 在已命中的执行窗口注入 cancel，覆盖 prior cancel 与 fuel/epoch trap 重叠，另列 statement timeout 格。 | `57014` 按 F5 传播，原连接按规定恢复。无可吞噬 outcome。 | 取消请求、backend 可见取消、trap、外层分类和四维恢复。 |
| `W3-04` | 测试调用者 → 预算边界 | 缺 fuel、耗尽 fuel、逐项超过适用帽，另含 hard-deadline 请求和启用 epoch 时的无效 deadline。 | 在对应阶段关闭执行或拒绝。无未授权效果。 | 预算输入、实际计量、guest entry、错误分类和允许的诊断事实。 |

#### W4 · 权威行锁与逆账本

**Gate**　多 backend 并发推进无法绕过权威锁，逆序严格 `seq DESC`。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W4-01` | 普通 SQL caller → 受保护关系及可达写入口 | 用各写面清单中的实际操作尝试改变一行具有辨别力的权威事实。 | 拒绝。命令结果和 PG 差量均无越权写。 | 角色、权限投影、操作与入口、SQLSTATE、行差分及合法写正对照。 |
| `W4-02` | 两个受信竞争 backend → registry/目标/progress | A 持正确权威行，B/C 对同保护域推进。分别释放为 COMMIT 与 ROLLBACK。另测不符合根入口/首锁要求的调用。 | 竞争等待后按锁后事实推进或确定拒绝。无锁前权威写。 | PID 与锁对象、等待边、锁后读值、提交次序、effect/逆/progress 行。 |
| `W4-03` | 竞争消费者或测试数据夹具 → seal 与逆选择器 | 两个消费者请求同首条逆。独立夹具提供状态前缀缺口、实际逆序请求或重复消费请求。 | 合法选择严格降序。同身份已消费采信原结算，实际损坏触发 `CORRUPT_STOP`。 | 封存序列、请求/选择轨迹、逐事务快照、消费计数。 |

#### W5 · 退役与逆回放

**Gate**　A→B→C 反例全部拦截，退役不损毁新版本效果，只回收自己的贡献。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W5-01` | 携带旧逆的 A/B 退役请求 → C 已落账的目标 | 夹具依次提交 A→B→C 对同 stable key 的可辨别贡献，分别尝试落后两代与一代的旧逆。 | 锁后 owner/version/观测域不匹配，写 `inverse_failed` 并阻塞。C 效果完整。 | 三代 effect、逆描述符、目标锁与锁后比较、C 行与旧逆终态。 |
| `W5-02` | 旧逆解释器 → 缺失或被更换的目标 | 目标缺失、同 ID 异版本、观测域内部分目标不匹配，各独立成格。提供全部匹配的正对照。 | 负例拒绝补偿且保留诊断。正例只回收自己的贡献，补偿/consumed/progress 同提交。 | target key、原 effect 与当前 owner、逐目标差分、失败或消费三元组。 |
| `W5-03` | 竞争退役者与普通读者 → 在飞 step、pin 和逐逆前缀 | 消费者持有效 pin，退役期间插入普通新请求、合法 `teardown_safe` 读和关闭尝试。每次逆提交后从普通读面采样。 | 旧准入完成，普通新请求按合同拒绝，合法收尾沿旧 pin，`relied` 未清不得关闭。部分补偿前缀不得成为普通观察结果。 | consumer/provider episode、pin 与 relied 行、seal、普通与权威快照、最终关闭事务。 |

`W5-01` 将 A→B→C 具体化为同一目标的三代已提交所有权，用于检查旧逆误回收新贡献。W5 Deep Plan 须将它与总计划引用的原反例逐项对照，原反例的完整输入与覆盖对照当前为 `missing`。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 W5；`v26/contracts/transaction-boundary-v1.md` TB4.11–TB4.13、TB5.4–TB5.5

#### W6 · 双语言载体

**Gate**　两种不同语言各自正例通过，同 ABI 的交叉负例被精确拒绝。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W6-01` | 两种语言的测试制品提供者 → 同一 ABI | 两种语言各提供正例，再双向提交单变量错误形状，信任链保持有效。 | 正例同引擎执行并匹配 oracle。交叉负例在目标形状校验处拒绝。 | 双向矩阵、工具链、ABI 检查、阶段、输出摘要。 |
| `W6-02` | 测试适配器 → `standard32` 和封闭 export | 分别提交 legacy、未知 export 和类型合法但语义错误的控制样本。 | 结构负例准确拒绝。语义控制的差异由独立 oracle 检出。 | 实际 world/exports、拒绝类别、语料区分力及无意外效果的观察。 |

#### W7 · 双语言端到端 fiber 链

**Gate**　`body1(语言 A) → invoke → body2(语言 B)` 整链成功落账，凭 receipt + envelope 可复现且无旁路写。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W7-01` | 并发目标推进者 → 已捕获 pin | 在根步准入、pin 捕获后切换候选目标。分别覆盖已准入继续及后续普通首次准入。 | 已准入路径使用捕获的 episode/contract；后续入场按合同处理，无步内重查 latest 导致的混绑。 | `PinC` 六元组、准入快照、实际执行坐标与效果行。 |
| `W7-02` | 外层事务 owner 与故障夹具 → 整链落账 | 两个 body 均产生可辨别结果后，在顶层 COMMIT 前 abort。另格走正常提交。 | abort 后整链授权写集消失。正常格同一提交批次具备 effect、逆、receipt、progress。 | 两个调用身份、顶层事务与错误边界、独立 PG 快照、P3 写面复核。 |
| `W7-03` | 测试制品或 envelope 提供者 → 重放输入 | 保留原 receipt，提供异 `input_hash` 的 envelope 或与 receipt 坐标不匹配的制品。 | 拒绝重放或明确报告不匹配，无新权威写入。正确配对在隔离环境复算相同 output commitment。 | receipt 坐标、原始 envelope、重算输入/输出 hash、差异和 PG 零差量。 |

W7 用受信测试驱动承担探索性编排。W2/W3 的 P0 仍保持 guest→host→guest 重入关闭。W7 Deep Plan 须明确总计划的 `invoke` 嵌套如何在已允许边界内形成同一组合事务与子错误边界，并提交 owner 审阅。当前执行形状为 `missing`。只跑两个独立顶层事务时，W7 联合闸门为 `missing`。重放以 receipt 和每步原始 envelope 作为运行证据输入，经 receipt 坐标解析已保留的不可变批准制品与 ABI，核对 `input_hash`，再按 `output_commitment_contract` 独立重算 outcome/typed error 的 `output_hash`。receipt 没有 output bytes。证据记录需能定位各捕获 envelope 和对应 receipt，缺失项显式登记。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 W7；`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §3.3、§8；`v26/contracts/schema/logical-schemas-v2.md` §1.5、§7.3–§7.4；`v26/designs/epoch-interrupt-decision-v1.md` §0.1

#### W8 · 崩溃与对账矩阵

**Gate**　执行中回滚、提交后退役、执行中途强杀 backend 后，系统从 PG 行重建，不重复效果、不丢逆、`unknown` 不作失败重试。

| 向量 | 攻击者 → 对象 | 输入 | 期望结局 | 证据落点 |
|---|---|---|---|---|
| `W8-01` | 测试事务 owner 或外部故障驱动 → 未提交 step | 在已产生事务内写入、顶层提交前分别注入 rollback 和目标 backend 中途 `kill -9`。强杀只针对专用测试实例中已核验 PID、启动身份及归属的目标。 | 未提交批次无持久残留。恢复从最后已提交行起步。证明原事务未提交后才允许另事务新 attempt。 | 外部故障标记、目标进程与连接终止、恢复连接、checkpoint/receipt/effect/逆/progress 差量。 |
| `W8-02` | 测试应答拦截器 → COMMIT 认知边界 | 让数据库完成提交，调用方观察不到 COMMIT 应答。观察器独立证明 PG 提交可见。再查同键同摘要与同键异摘要。 | 调用方先为 `unknown`。同摘要采信原结局，异摘要拒绝。无新 effect。 | 应答丢失事实、独立提交可见性、锁后读取、原结局与效果多重集。 |
| `W8-03` | 测试故障驱动 → 提交后退役 | 对同一 seal 后账本覆盖每个已消费前缀 `k=0…n`，含最后一条逆提交至 `L-Unload` 间。另设中途未提交的逆消费格。 | 从 PG 复算正确下一条或关闭，已提交逆不重做，未提交消费不丢逆。 | 原逆序列、各前缀、目标差分、补偿/consumed/progress、关闭行。 |
| `W8-04` | 测试证据可见性夹具 → COMMIT 对账 | 提供查无结果且保留完整性不可证明的输入，或使权威读取暂不可用。 | 显式 `unknown`。无失败结算、自动重试、补偿重发或跳过逆。 | 锁与读取结果、retention 依据、`reconcile_decision` 与零派发、零新效果观察。 |

W8 强杀格验证新连接上的数据库和 PG 行恢复，原 backend 退出属于预期故障。W3 的存活格保留独立判定。`W8-02` 中的确定性应答丢失探针目前为 `missing`。Deep Plan 须证明调用方未收到应答和独立观察器已见提交两件事，再将该格归入提交后窗口。仅见到断连的运行按其实际证据归类。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 W3、W8；`v26/contracts/transaction-boundary-v1.md` TB3、TB4.5–TB4.6

### 3.8 闸门级、参考级与 §6 停止条件

| 等级 | 纳入规则 | 推进规则 |
|---|---|---|
| 闸门级 `gate` | 承担 W2–W8 gate、P1–P5 最小正反证或 §6 决策的格。须有冻结的 expected、可归因输入与注入、原始记录、机器比较及适用的停止映射。 | 必需格 `missing` 时停止依赖该结论的推进并登记补证。有效 `fail` 保留为否决事实，按各步 gate 与 §6 处理。`not-applicable` 附根因，不能承担总计划明确必跑的正反证。 |
| 参考级 `reference` | capture-only、观察器自测、未定位窗口的压力运行、跨环境成本样本、未绑定候选路径的历史证据。 | 标记样本与覆盖边界。它们可解释现象或帮助定位，候选裁决仍由直接闸门格承担。 |

各步 `run_checks.py` 的记录须同时给出退出码、逐格四态统计、各周 gate 状态与否决证据引用。退出码 0 按检查器声明的作用域解读，并结合逐格状态审阅。W1 的文档结构机检至少校验 P1–P5 齐全、每项有观测/探针/expected/observed 和正反证映射、W2–W8 向量字段齐全、每步必答问题为 3–5 项、四态及边界模板有效、§6 四条映射存在。建议接口形状为 `<文档结构检查器> --plan docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md`。检查器实际路径、机检结果与 owner 评审记录均为 `missing`。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §3、§5 W1

| 总计划 §6 停止条件 | 判定证据 |
|---|---|
| 1. P1–P5 任一条被对抗向量证伪且无法在两次修复内闭合 | 原始与重跑矩阵保留同一向量映射，记录有效 `fail`、修复与结论。 |
| 2. W2 fresh-instance 成本使每 step 新实例在实际负载下不可接受，以 W7 端到端耗时相对冷启动基线判定 | W7 冻结同平台、工具链、制品、负载与计时边界，登记冷启动基线、端到端逐样本及分布、实例化分段、相对差异和 owner 判定。沿用总计划的不设绝对阈值口径。缺可比基线时成本结论为 `missing`。 |
| 3. W3 backend 崩溃且不可在 pgrx 边界内闭合 | 原进程退出、原连接失效与日志/信号相互印证，保留故障注入、pgrx 边界和修复记录。W8 预注入的进程退出单独归类。 |
| 4. W4 出现可复现的旁路写 | 写面、角色、入口、锁点与已提交 PG 差量共同构成复现证据，记录可重复触发所需的 case 身份与调度。 |

任一停止条件成立即停止后续 W 步，直接进入 W9 出否决结论。预算沿用 W0–W9 合计不超过 **10 个里程碑提交**、每步至多 **一次修复性重跑**、第二次仍红按停止条件处理。§6 第 1 条的“两次修复内”与预算的一次修复性重跑均原样保留。台账分别记录修复次数与重跑次数，任何运行安排受一次修复性重跑上限约束。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §6

### 3.9 后续 Deep Plan 必答问题

每个答案须落到合同定位、实际入口、SQL 谓词、探针事件或矩阵列。物理绑定未决时列 `missing` 并说明受影响的闸门格。

#### W2

1. artifact、approval、build 与 attestation 的校验顺序和失败阶段是什么，何处证明被校验字节即实际使用字节？
2. runtime fingerprint 与 compiler-options 使用哪些已绑定的输入，DDL 拒绝与加载器拒绝如何区分？
3. Store/Instance 的实际创建与释放点如何关联 step、`execution_id` 与 `attempt`，何时允许不可变缓存复用？
4. 各 guest 状态类别的初值、写入标记、失败后观察和已知复用负对照分别如何落盘？

#### W3

1. trap、普通 PG ERROR、cancel/statement timeout 的注入点各在哪里，如何确认错误命中受控边界并按 F5 传播？
2. 三类故障各跑多少轮，原进程/连接、xid/xmin/锁、子事务、内存与 RSS 的基线和采样点如何固定？
3. 哪些帽适用于纵切的实际路径，如何逐项检查缺失、越界和 fail-closed？不适用项由哪条合同支撑？
4. 如何证明 prior cancel 可见性及其对 epoch/fuel trap 的分类优先级，如何识别探针超时与候选挂起？

#### W4

1. 哪些实际表、视图、函数和角色可触发受保护写入，各入口的事务类型、首锁谓词和后续锁序是什么？
2. 如何建立写面覆盖清单并证明同一权威行上的等待边，如何观察锁前与锁后的不同事实？
3. 普通 caller、上下文不合规的受信调用与合法正对照如何比较调用结果、提交写集和副作用？
4. `seq` 在什么锁后分配，rollback、并发消费、已消费前缀缺口及数值序号间隔如何分别判定？

#### W5

1. 权威 A→B→C 反例有哪些，怎样映射为可核对的 effect ID、目标版本、观测域和 pin/episode？
2. 哪些目标在同一 `RetirementTx` 中按什么顺序锁定，所有权不匹配、目标缺失和普通逆失败各留下什么行？
3. 每次消费和最终关闭如何重读 seal、guard、relied 与账本，普通读面如何证明看不到可依赖的部分补偿前缀？
4. 如何证明失败逆未被自动跳过、重试或伪装成 consumed，并让降级证据与精确逆分开可审计？

#### W6

1. 两种不同语言及其锁定工具链如何选定，候选失败或环境阻断如何分类？
2. 同一 `standard32` world 的参数、结果、导入/导出和 legacy 拒绝依据如何形成可比较形状？
3. 两个交叉方向如何各构造单变量形状错配并证明命中装载校验，未知 export 记录哪个准确的拒绝类别？
4. 独立语料如何识别语义碰巧一致，如何保留每种语言的输出 bytes、摘要与差异？

#### W7

1. 受信测试驱动如何衔接两个语言 body 与 `invoke`，如何证明一棵调用树的顶层事务和子错误边界并满足既有启用门槛？
2. 如何以 PG pin/episode 行和实际执行坐标证明捕获绑定、并发目标切换和无旁路写？
3. 两步各自的 receipt 与原始 envelope 如何定位不可变制品并独立复算 output commitment，如何防止重放产生新 effect？
4. 冷启动基线及端到端计时如何同口径采样，owner 如何按 §6 审阅 fresh-instance 相对成本？

#### W8

1. checkpoint、effect、逆、receipt 与 progress 对应哪些实际 PG 列，如何从行复算一次逻辑步应有的全部效果？
2. 如何确定性区分提交前中止、已提交但应答丢失、以及提交后退役的 `k=0…n` 窗口？
3. 哪些锁后和 retention 证据允许对缺行作负推断，何时必须保留 `unknown`，如何观察没有新派发？
4. 如何核验中途强杀的目标身份、保全外部证据，并从新连接复算恢复结果与前缀？

### 3.10 每条证据的不授权边界

每条独立 case、conformance matrix 证据记录与可独立引用的结果附件，结尾均使用下列句式。机器证据将同一文本保存为 `boundary_text`。

> 本证据仅支持【命题与断言】在【版本、夹具、角色、调度及故障窗口】下的【pass／fail／not-applicable／missing】判断。证据等级为【闸门级／参考级】，执行状态为【待实测／实际状态】，未覆盖项为【逐项列举／已核对为空】。对应总计划 §6【条目／不适用及理由】。本证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。

有效否决保留原断言和复核证据。`not-applicable` 和 `missing` 填写具体根因。业务 `unknown` 同时记录其对账依据与仍阻塞的动作。修复性重跑逐条追加结论与边界，保留首轮记录。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §2.3、§3、§6、§8

## 4. 文件级影响

| 路径 | 本次文档或后续计划归属 | 依赖 |
|---|---|---|
| `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` | 本草案落点。登记 P1–P5、周次向量、闸门、停止映射、必答问题与标准句式。 | 总计划、引擎设计、schema、事务合同与 owner addendum。 |
| `docs/plans/v26-w<n>-*-plan-2026-mm-dd.md`，`n=2…8` | 各步后续计划。冻结其实际入口、物理映射、夹具、注入窗口、SQL 投影、比较器及闸门断言。 | W1 文档 gate 与各步前置。|
| `v26/w<n>/README.md`、`v26/w<n>/run_checks.py`、`v26/w<n>/evidence/` | 后续步骤的证据索引、检查入口与逐运行机器记录。实际执行入口及实现文件由后续 Deep Plan 绑定。 | 各周已审阅的 Deep Plan 和总计划要求的开工授权。 |
| `docs/reviews/v26-w<n>-conformance-matrix-2026-mm-dd.md`、`docs/reviews/v26-w<n>-deviation-ledger-2026-mm-dd.md` | 后续收尾分别登记命题 × 证据及偏差、缺口、重跑。 | 对应 case 原始记录、每条不授权边界与 §6 状态。 |

## 5. 整合与交接顺序

1. 将本文整合入 W1 文档，保留总计划原有命题、周次闸门和 §6 停止条件，核对引用路径与 `missing` 项。文档结构机检与 owner 评审共同构成 W1 gate。
2. W1 通过后，W2、W4、W6 可按总计划并行准备各自 Deep Plan。W2 绑定信任链与实例探针，W4 绑定物理写面、锁与逆身份，W6 绑定两种实际语言和 ABI 语料。
3. W2 证据交给 W3 检查防火墙与预算。W4 证据交给 W5 检查退役、所有权与观察隔离。分别保留候选反证和各自的 §6 状态。
4. W3、W5、W6 关闭前置后进入 W7，联合审阅执行形状、pin、原子落账、重放和冷启动相对成本。W7 验收证据给 W8 提供真实 PG 行映射与冻结夹具。
5. W8 按已证实的故障窗口与持久行复算恢复结果。任一总计划 §6 条件成立时转 W9 否决；其余结果依四态连同失败清单、缺口和证据索引交给 W9 裁决。`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §4–§6

End of Oracle group: 2 lanes above.
