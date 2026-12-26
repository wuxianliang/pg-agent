# v25 M1 Rust 合同内核与隔离执行链：开发计划

日期：2026-11-08；修订：2026-11-09。版本：m1-plan-r3+PGNUM-20261109（原r3保留为历史身份）。状态：Oracle 裁决、有界设计审查及保真核对完成，可按前置停步条件施工；M1 未实施、未验收。

2026-11-09 日期化修订：**M1-ADJ-PGNUM-20261109 / DEV-M1-1 扩展**已登记，见§9及[完整裁决](../reviews/v25-m1-pgnum-adjudication-2026-11-09.md)。§1–8保留编制时语境；§3.6的负零限定范围及P0数值来源/准入要求按§9修订。当前P0仍BLOCKED，不把本次文档裁决当技术验收。旧P0证据中的计划SHA只指修订前原件，未来候选须冻结新规范身份。

本轮唯一交付为本计划。下文中的新增文件、接口、命令和测试均为未来施工规格，不表示已经存在或通过。

引用约定：

- **观察**：直接来自所给源码、冻结工件或验收记录；不表示本轮重新执行。
- **推断**：根据所列观察得出的设计判断。
- **裁决**：2026-11-08 Oracle 工程裁决及协调者证据复核，见 §5.3、§7；不授予 Git 操作权限。
- **排期假设／技术待证**：前者不构成人力承诺，后者有明确探针与停步条件；不冒充验收事实。
- 引用编号在文末对应具体文件与起始行。

## 1. 目标、工作范围与里程碑边界

M1 在已验收的 M0 基线上，实现独立 Rust control pump：两个 crate、两条 PostgreSQL 连接、原 journal v1、single/fair 共享执行与恢复链、六项 Rust 目标修复、六语言 one-shot、私有 IPC 和 ticket。采用新增 `v25/rust/` 与独立 `v25/compat/` 合同层的方式，冻结 Python/v24 作为 oracle；产品缺省继续使用 Python。M1a/b/c 仅表示内部依赖阶段，整个 M1 才是一个 milestone。〔观察 E01、E02、E03；推断：新增实现比重构旧 host 更能保持可复核的 oracle〕

### 1.1 Goal

整个 M1 同时交付：

1. `v25/rust/crates/pump`：library 与 `pg-agent-pump` binary。
2. `v25/rust/crates/backend-launcher`：`pg-agent-backend-launcher` binary。
3. control LOGIN 与 `v24_service` LOGIN 两连接，固定 SQL、短事务、IDLE 边界和 DB 时间采样。
4. 同一 journal 文件、同一原文件 flock、兼容读取、durable append 与 poison。
5. single/fair 共用 claim、准备、执行、finish、reconcile、recover 实现。
6. D-LEASE、D-RECOVER、D-TOKEN、D-NOIO、D-ERROR、D-TOOLLEASE 的 Rust 目标行为。
7. legacy wire v1 与 line-json.v2 两套解析行为；六语言批准、执行、隔离目录和 launcher 证明。
8. 私有 bootstrap、长度前缀 IPC、重复请求、ticket 生命周期及独立 Python 门面验证。
9. 新候选 source/build/contract identity、完整 M1 runner、当次继承回归和收尾证据。

### 1.2 非目标

- 不修改 `v24/**`，不修 Python 的六项缺陷。
- 不接 `v24/ui/control.py`、app、real、session 的产品组合根。
- 不改变产品缺省，不实施 M3 所有权接管。
- 不实施完整 M2 shadow、S/R 差分或 2×2 崩溃互操作矩阵。
- 不修 `v24.host.smoke` 的真实入口顺序冲突，不调用真实 provider。
- 不修改 SQL、权限、loader 或 M4 的 34 CHECKS。
- 不引入 DuckDB/PostgreSQL 执行后端、Cordis runtime、service proxy、daemon/hello。
- 不通过局部提交宣告 M1a、M1b 或 run_once 已完成 milestone。〔观察 E02、E03、E20〕

---

## 2. 已验收基线与当前实现

### 2.1 已冻结的 M0 身份

以下均为历史验收记录中的直接观察，本轮未复测。〔观察 E04、E05〕

| 项目 | 冻结值 |
|---|---|
| B-M4／Python fallback | `c1456908e3617a2e5382fbcb1bd681800269a9c3` |
| B-HIST | `994860d` |
| 当前任务提供的工作树锚点 | `v25/m0-baseline@324ca73`；施工开始时只读核实 |
| 最终 M0 receipt | `prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json` |
| receipt SHA-256 | `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599` |
| source aggregate，585 文件 | `d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3` |
| 当次检查 | 27 主检查、19 继承命令、嵌套 M4 34 条全部通过 |
| 当次 M4 receipt SHA-256 | `a8eca711e89535945be15c34cf1c7b2d43404075f220667ec927d585801a7b31` |
| M0 提交授权 | 单个本地 milestone commit，不 push；仅适用于 M0 |

M1 引用并复核这些历史文件的内容哈希，不改写原 receipt，也不要求新树 aggregate 等于旧值。新增源码、runner 和规范形成独立候选身份。`324ca73` 是本轮已观察的短 SHA；开工记录完整 commit/parents/branch/upstream，但不切换现有工作树来迁就计划。

### 2.2 现有职责与端到端链路

Python 当前执行链为：

```text
AgentRuntime／session
  → HostWorker 选择与准备
  → HostDB 公共 reader
  → service advance(claim)，COMMIT
  → 重读 effect／原 claim token
  → journal effect_prepared／dispatch_started durable
  → 捕获的 provider／plugin 执行
  → owner interpret
  → journal dispatch_finished durable
  → service advance(settle)，COMMIT
  → journal settlement_committed
```

`PluginDispatcher` 在工具路径中组合 install/pin 批准、schema、wire、进程执行、输出校验、page、renderer 和结果预算；`DeepSeekAdapter` 分离 build、send、interpret。M1 复用这些责任边界与向量，不复用 Python handler 执行业务。〔观察 E07、E08、E14、E15〕

状态和 mutation point：

| 状态 | 当前所有者 | M1 所有者 |
|---|---|---|
| effect、claim、receipt、预算、pin、后继 | PostgreSQL | PostgreSQL，不迁移 |
| 两连接与事务生命周期 | `HostDB` | Rust `HostDb` |
| journal fd、flock、seq、记录 | `HostJournal` | Rust `HostJournal` |
| registry 批准配置 | Python registry／catalog | Python 生产 snapshot，Rust 再验证并持有不可变 revision |
| 调度 cursor、streak、恢复序号、在飞槽 | `HostWorker` | Rust owner |
| transport facts | `execute_dispatch` 返回 owner | detached execution 返回 Rust owner |
| UI/session 状态 | Python | Python；M1 不接线 |

〔观察 E02、E07、E08、E15〕

### 2.3 可直接复用的资产

- `v25/harness/common.py`：三态结果、秘密扫描、证据 poison、私有目录、source identity。
- `network_guard.py`：`guarded_command()`、`probe_guard()`。
- `PrivateFixture`：私有 PG、真实 LOGIN、串行所有权与清理。
- `oracle.py`：104 selection、3,168 entry 的独立模型。
- `v25/vectors/v5/index.json`：列出30个payload及其SHA/size；连同index自身为31物理文件。当前执行按[M1-ADJ-V5-COUNT-20261109](../reviews/v25-m1-v5-count-adjudication-2026-11-09.md)分开业务审计与完整性绑定。
- `call_surface_v4.json`：接口、默认值、15 个裸 RPC 的机械适配依据。
- 19 条继承命令及嵌套 M4 runner。

不得为了 M1 改写这些资产的历史结果，或放宽已有失败断言。〔观察 E04、E09、E10、E17、E19〕

### 2.4 当前不能直接充当 M1 合同的部分

**runner。** `run_checks.py` 的命令校验、必需 27 项集合和验证逻辑专用于 M0；当前 `--milestone M1` 返回 exit 2。M1 必须新增实际执行分支，不能仅把 `milestone_not_implemented` 删除。〔观察 E09〕

**source manifest。** 现有 manifest 没有 Rust 源码、Cargo、toolchain、嵌入资源和 M1 文档规则。其 `v25/**/*.py` 递归规则会匹配未来 compat Python 文件，但这不等于已冻结或验证新的 compat 执行闭包。新 manifest 不应再重复添加重叠的 compat glob。〔观察 E09；推断：覆盖规则与已验收文件集合必须分开〕

**依赖。** stable 1.96.0 是已验证候选；默认 rustup toolchain 仍为 nightly。125 包 probe lock 是能力探针配方，不是 workspace lock。`rust_deps.json` 中个别原始 cache 字段与后续 prepared-cache 成功证据并存，因此施工时应核实指定缓存，不能据其中一个字段断言当前可用或不可用。〔观察 E13〕

**容量。** Python 已有 13 workload、1,365 总样本的基线；它说明采集规模，不证明 Rust 性能，也不形成 M1 速度/RSS 阈值。完整 Rust 同协议性能比较属于 M2。〔观察 E04；推断〕

### 2.5 开工前必须处理的合同输入冲突

这些是对所给证据的交叉检查，不撤销 M0 的历史验收结论。

| 编号 | 直接观察与推断 | 处理要求 |
|---|---|---|
| V1：journal event 向量 | `journal.py` 的闭集只有六事件；v5 `journal/records.json` 却将顶层 `settlement_conflict`、`dispatch_failed` 标为 accepted，并未在该文件展示两个 command 事件。〔观察 E06、E11〕 | 核实生成器与 oracle，保留 v5 原字节；修正后的 M1 向量单独版本化。Rust 不得据此扩充 event 闭集。 |
| V2：IPC 向量 | v5 的 `finish(prepared_round, dispatch_outcome)` 和 maintenance operations 是调用面材料；目标设计要求 owner 保存 facts，`finish` 只引用 ticket。〔观察 E02、E12〕 | 明确旧向量是“现状调用面”，另冻结目标 IPC schema；不得开放 Python outcome 写口。 |
| V3：字段数量 | 所给 `RoundStats` 源码实际列出 20 个字段；部分说明称 18 个。〔观察 E07〕 | 逐字段保留实际源码的 20 项，不按文字计数删字段。 |
| V4：Prepared 与 no-I/O | 设计允许 prepare 已完成必要的 started durable，同时要求 Prepared 在 EOF 时走已知 no-I/O；D-NOIO 又要求 no-I/O 不写 started。〔观察 E02、E07〕 | M1-ADJ-PHASE-20261108：保留 started 落点；started 后 owner 证明 execute 从未准入，写普通 KnownNotSent failure finished，省略 no_io。SIGKILL 不保留内存证明。详见 §3.11。 |
| V5：PG readiness | 候选依赖证明了离线能力，未证明目标 API 如何确认实际 ReadyForQuery=IDLE。〔观察 E08、E13；推断〕 | M1a 先检查缓存中的 `tokio-postgres 0.7.18` API/协议完成边界并做真实探针；本地布尔标志不能代替证明。 |

V1/V2 若只是错误期望或现状／目标标注修正，应登记为合同材料修正；若发现会改变有效基线行为，必须进入具名修订流程，不能借此绕过第七差异限制。

---

## 3. 组件、接口与执行合同

### 3.1 裁决边界

用户选择 Oracle adjudicates。§5.3 的工程选项已由 2026-11-08 具名裁决确定；V4 的单项分歧补裁后，依据源码采纳 KnownNotSent 收尾，未把失败 lane 记成同意。开工先完成裁决指定的身份／可达性核对，再冻结目标合同；无需重复选择方案。PG readiness、离线资源与旧批准项可达性仍是必须用实测解决的技术前置；失败即按具名停步条件停止依赖链。排期和未来 Git 路由不由 Oracle 代用户授权。

### 3.2 两 crate 与依赖方向

采用以下目标结构。〔观察 E02、E03〕

```text
v25/rust/
  Cargo.toml
  Cargo.lock
  rust-toolchain.toml
  crates/pump/
    Cargo.toml
    src/...
  crates/backend-launcher/
    Cargo.toml
    src/main.rs
```

模块依赖：

```text
types／canonical
  → db／clock／journal／registry／descriptor／schema
  → provider／line_json／process_io／renderers／tool_results／tool_pages
  → plugins／dispatch
  → scheduler／worker
  → supervisor／ui_control／ipc／main
```

约束：

- `db`、`journal` 不依赖 scheduler。
- scheduler 无 DB、journal、spawn、HTTP 能力。
- `process_io` 不接收 effect、claim 或数据库句柄。
- detached execution 不接收 owner、DB、journal、可变 registry。
- launcher 不依赖 pump 的领域类型，不解释工具参数。
- 不新增 crate 来对应每个 Python 模块。

这是新增执行侧实现，不对旧 host 做结构性重构；共享 spine 在 Rust 内统一，避免复制 single/fair 的恢复逻辑。〔推断，依据 E02、E07、E15〕

### 3.3 核心类型、所有权与接口

下表全部为未来接口。签名仅表示责任和输入输出，不是实现代码。

| 类型 | 状态与所有权 | 接口／必须性质 |
|---|---|---|
| `ClaimToken`，不可变值类型 | 原 `attempt/fence/owner`，保留精确整数与原 canonical 语义 | 严格相等比较；不从当前 DB token 重建旧 receipt 的 token |
| `RoundStats`，记录类型 | 20 项源码字段；计数可变，`manual_debt_ids` 为集合 | merge/progress 逐项复现；跨 IPC 集合稳定排序 |
| `Pump<S>`，sealed typestate | 唯一 `OwnerCore`，包含 DB、journal、registry、scheduler | `Idle` 才具有 model/tool admission 接口 |
| `ModelPermit`，线性资格 | 私有构造；槽位占用期间由 owner 持有 | 不实现 Clone/Copy，不序列化，不由 IPC 创建 |
| `PendingDispatch` | owner context 与拥有型 `ExecutionInput` 分开 | execution input 移交任务一次，不克隆执行资格 |
| `DispatchTicket` | effect/task/epoch/原 token 绑定；owner 表保存真实资格 | Python 只持有引用，不持有可自行提交的 outcome |
| `DispatchOutcome`，闭集枚举 | `Responded(facts)`、`KnownNotSent(reason)`、`SendUncertain(reason, available_facts)`；各含 wall_ms | 三态互斥；未知执行异常归 uncertain |
| `PreparedRound` | stats、可选 ticket、是否已完成本地处理 | 无外部调用时可直接返回完成 round；有 ticket 时由 owner 完成 |
| `HostDb` | 恰两连接、各自驱动任务、事务状态、RPC 观察 | 固定 reader、内部 claim/settle、结构化 recover；无任意 SQL API |
| `UiControl` | 借用同一个 control connection，不建立连接 | 封闭 UI verb → 固定 SQL 模板 |
| `HostJournal` | 原 fd/flock、seq、原记录、索引、poison 状态 | open/append/read snapshot/close；writer 不对 Python 暴露 |
| `ApprovedRegistry` | 不可变 revision、snapshot digest、五字段索引 | 全量验证后原子替换；批准输入被 dispatch 捕获 |
| `ToolBinding` | entry 与具体 tool 的不可变引用 | 校验 install/pin/key/descriptor/digest 一致 |
| `LeaseObservation` | server time、单调采样区间、epoch、effect/token 绑定 | 只能在当前 epoch 内计算下界，不从 IPC 反序列化成资格 |
| `RecoveryReport` | confirmed commands、applied、skipped、has_more、manual debt | 严格验证后更新 stats；命令数与动作数分开 |

〔规范直接观察 E02；字段依据 E07、E08、E15〕

`RoundStats` 精确保留：

`rounds`、`claimed`、`executed`、`settled`、`reconciled`、`recovered`、`skipped`、`idle`、`last_reply`、`scope_visits`、`new_opportunities`、`claim_conflicts`、`prepared_attempts`、`orphan_blocked`、`recovery_commands`、`recovery_applied`、`recovery_has_more`、`manual_debt_ids`、`pending_work`、`stop_reason`。

`progress` 保持：

```text
claimed + executed + settled + reconciled + recovered
```

fair 的循环推进另用实际执行、结算、恢复动作或本地债务核销判定，不用该兼容属性把空 recover 当推进。〔观察 E07；目标依据 E02、E10〕

### 3.4 owner、执行任务与生命周期

owner 使用 Tokio current-thread，不启用 `macros` 或 `rt-multi-thread`。PG connection driver 在同一 runtime 中推进；阻塞 HTTP 工作放到受控 detached 执行线程，不能阻塞 owner。工具和资源由 owner 串行编排有限进程执行。〔观察 E02、E13〕

| owner 状态 | 允许操作 |
|---|---|
| Idle | reader/UI、registry replacement、recover、worker admission、shutdown |
| Prepared／Running／Completed，占槽 | 原 ticket execute/status/finish；同 scope 无观察 skipped；其他 scope host-class；UI 控制/观察；shutdown |
| Poisoned／Stopping | 只允许有限清理与退出，不再 admission |

补充规则：

- busy 时拒绝 fair 顶层、第二个 model/tool dispatch、recover 和 registry replacement。
- 其他 scope 的 host-class 仅指 `host_prepare`、`host_release`、`inspect_resource`；不产生第二个 detached ticket，逐个内联执行。
- model 任务只能发送 facts/completion 消息；owner 在串行边界解释和写 journal。
- `cancel/steer/respond` 是领域操作，不取消原发送事实，不授予重发资格。
- 任何无法保存的事实、DB 状态不明或 journal failure 都不能归还 idle permit。
- 正常关闭先停 admission，再处理有限在途任务，最后关闭连接和 journal。
- SIGKILL/OOM 不补造 completed；重启从 DB/journal 恢复，不恢复 ticket 为执行许可。

### 3.5 DB、事务与时间

#### 固定数据库接口

Rust 内部新增：

```text
read(HostRead, typed arguments) → envelope + internal observation
claim(effect_id, lease_ms) → envelope
settle(effect_id, original token, class, kind, result) → envelope
recover(scope, original command key, limit=16) → RecoveryReport
```

执行异步，可以返回 domain envelope 或基础设施错误。`claim/settle` 不进入 IPC 公共写口。

九 reader 的名称、参数顺序与默认值保持：

| reader | 参数顺序 |
|---|---|
| `host_scopes` | scope?、after?、limit=64 |
| `host_runs` | scope、after_created_at?、after_run_id?、limit=64 |
| `host_effects` | scope、after_created_at?、after_effect_id?、limit=64 |
| `host_run_effects` | run、after_created_at?、after_effect_id?、limit=64 |
| `host_effect` | effect |
| `host_scope_installs` | scope、after?、limit=64 |
| `host_install_fibers` | install、after?、limit=64 |
| `host_run_pins` | run、after?、limit=64 |
| `host_request` | request_key |

〔观察 E08〕

每次调用必须：

1. 使用原 LOGIN，核验 `session_user`；不执行 SET ROLE。
2. 保留显式 `SET SESSION CHARACTERISTICS ... READ COMMITTED`，以及四项 session settings：`default_transaction_isolation=read committed`、`statement_timeout=30s`、`lock_timeout=5s`、`idle_in_transaction_session_timeout=5s`。即五次设置，不是五种独立配置。
3. 单个短事务执行固定模板。
4. 正常 envelope，包括 domain-error envelope，COMMIT。
5. 驱动异常尝试 ROLLBACK。
6. 完成协议消费并确认 IDLE，才返回可执行状态。
7. 不明状态进入 owner 停止流程。

control 负责 reader、recover 和 UI wrapper；service 负责 advance claim/settle。R15 表明 service 具有九 reader EXECUTE，但这不改变生产客户端路由。〔观察 E08、E19〕

`tokio-postgres 0.7.18` 的 readiness 证明是 M1a 首项能力检查（M1-ADJ-05）：先读固定缓存源码，核实 COMMIT/ROLLBACK future 与 ReadyForQuery 消费边界，不预设存在公开事务状态 API。owner 使用 Idle→InTx→Idle/Poisoned 状态机；future 取消、驱动状态不明或 rollback 失败后不得回 Idle。测试审计连接独立观察两个产品 backend PID 的 `pg_stat_activity`，在每个 IO 边界关联协议完成与实际 IDLE；该连接只属 fixture，不进入产品连接数。正常 envelope、domain error、驱动异常、取消和故意未关闭事务均注入，要求坏状态在外呼前检出且零外呼。不能以 `is_closed()==false`、本地布尔值或改变状态的 ROLLBACK NOTICE 代替证明。future 提前完成、取消后状态不可知、服务端与状态机不一致，任一即停止 A4/dispatch 依赖链，形成具名 driver 调整；不加第三产品连接或临时 SQL。〔裁决，依据 E08、E13〕

#### 时间样本

固定 reader SELECT 附带 `pg_catalog.clock_timestamp()`；原 envelope 不变，不额外增加一次 RPC。样本计时从 query 前开始，到 COMMIT/IDLE 确认后结束。〔观察 E02、E19〕

```text
R_receive = max(0, lease_until − server_time − full_RPC_RTT)
R_dispatch = max(0, R_receive − monotonic_elapsed_since_receive)
```

实现要求：

- 使用有符号整数微秒进行时间差计算，再按对应路径转换毫秒。
- 宿主墙钟不参与 lease 判定；provider 定价时钟与 lease 时钟分离。
- 样本绑定 effect、原 token、epoch 和当前 reader 观察。
- token 改变、重启、无效时间、单调采样异常或无法建立边界时拒绝 dispatch。
- 等待只能减少剩余值；不保存可跨重启复用的 `Instant`。
- “新鲜”指当前执行准入阶段重读并绑定当前资格，不另发明固定 TTL。
- 预检、journal fsync 和执行排队消耗均计入后续单调耗时。
- D-TOOLLEASE 的最终检查位于完整预检后、spawn 紧前；从检查到 spawn 不插入其他 admission。

### 3.6 canonical、journal 与持久化

2026-11-09修订指针：本节原DEV-M1-1负零范围由§9扩展为PGNUM；下述原文保留为历史，执行以§9及完整裁决为准。

#### 三套 codec

| codec | 用途与精确边界 |
|---|---|
| Python canonical | journal、request digest、provider bytes；排序、紧凑、Unicode 与 Python 数值格式兼容；不套 J 的整数上限 |
| compact J | descriptor/wire v2/预算等既有 J 用途；safe integer、无 float、拒重复键及孤立代理项 |
| PostgreSQL JSONB text | descriptor digest；键按 UTF-8 长度再字节排序，空格格式与真实 PG 一致 |

〔观察 E06〕

解析必须保留数值类别，避免将 `1`、`1.0`、`-0.0` 或大整数先转为同一种 `serde_json::Value` 再编码。legacy v1 的 last-key-wins、常量或 Unicode 接受行为按其专属向量复现；严格 J 在自己的入口拒绝这些值。

有限 binary64 的输出须覆盖 Python 的负零、指数符号与补零、普通／科学计数法切换和最短回读表示。补充向量用 Python oracle 生成，含 `1e-5`、`1e16`、次正规数、最大有限值、整数值 float、负零及 seeds=0/1/25 的有限数样本；JSON词法整数保持任意精度，含点或指数的数按Python浮点解析后编码，不能只保留输入词法。Rust 默认 formatter 只能作为被验证的基础，不能直接认定等价。超深 J 使用显式栈，解析、编码及释放路径均不得因递归栈溢出拒绝合同内输入。〔观察 E06；推断〕

**DEV-M0-5／M1-ADJ-01。** 真实 PG18.4 将 `-0.0` 输出为 `0.0`，旧 helper 输出 `-0.0`。采用具名 PG-text 修订 DEV-M1-1：PG 路径以真实 PG 为准；journal/request 的 Python codec 仍输出 `-0.0`，compact J 仍拒 float。v5 双侧字节原样保留，v6 单独固定目标真值。逐项审计 descriptor、schema/default/enum、直接构造及 legacy approval 的可达域；严格 parser 的拒绝不能证明所有构造入口均不可达。无差异域保留旧摘要；差异值可达旧批准项时阻断该项 Rust 准入，先提出具名身份迁移，不重算旧身份或双摘要择一匹配。未完成审计不得批准相关项；发现其他 PG 字节差异亦停步扩充修订。六 delta rules 原样保留。〔裁决，依据 E05、E06、E11〕

#### journal

持久化不改 schema：journal v1、同文件、同 flock、原顶层字段；不加 writer 字段、第二锁文件或 ticket 恢复表。〔观察 E02、E06〕

打开合同：新父目录以0700创建；已存在目录按原reader拒绝group/world权限，不静默重建。文件以 O_RDWR/O_CREAT/O_APPEND、0600 打开并 fchmod(0600)，在同fd上取得非阻塞独占 flock；锁失败关闭fd、零执行。保留原“初始size=0”的创建分支判据：加载／尾修剪后 fsync 文件及父目录项，任一步失败不得返回可用writer。尾行 ftruncate 后必须 fsync；空白完整行（包括 strip 后为空）为 JournalCorrupt。不因恢复或换语言另起文件。

读取：

- 保留旧 reader 对省略 claim、开放历史 payload 的接受范围。
- 未知版本为 `JournalVersionError`，完整坏行、seq 错误、非法顶层字段为 `JournalCorrupt`，均停止启动。v5 中两个伪顶层 event 的 accepted 与 bad_version 分类在 v6 勘误，不扩写入闭集。
- 仅修剪最后一个不完整尾行；不跳过内部坏行。
- 不重新编码或改写完整历史记录。
- 按 `journal.py:143` 的真实接受集冻结读取负例与正控：尾部完整性仍以LF判断，内部 `bytes.splitlines()` 的CR/LF/CRLF行为、blank strip、`v=true`／`seq=1.0`等Python数值相等接受行为逐项对照。不能把v2 wire的严格性施加到旧journal；任何收紧先具名修订。
- 历史 request digest 的校验须区分可重算的真实 request 与合成记录，不能错误地要求所有 payload 的 hash 等于 request_digest。

新写：

- 仅六事件；conflict 使用既有 settlement payload 变体，不新增顶层事件。
- host 外层按 event/effect kind 封闭；业务 request/result/value 按原合同验证。
- 先秘密扫描，再编码；append、fsync、原字节 read-back 成功后才推进 seq 和内存索引。
- 短写可以在本次 append 内完成剩余字节；任一步发生错误或无法确认结果即 poison。
- poison 后停止新外部 IO，保留原文件，不清空重建。
- effect/run/event 索引只索引原记录，不改变恢复顺序。

三项内部恢复查询必须精确复现（不是新IPC写口）：

| 查询 | 排除集合 | 去重与返回顺序 |
|---|---|---|
| `prepared_without_dispatch` | 任意已有dispatch_started或settlement_committed的effect | 按首个effect_prepared在原记录中的首次出现顺序，每effect一次 |
| `pending_settlements` | 任意已有settlement_committed的effect | 按首个dispatch_finished首次出现顺序，每effect一次 |
| `unfinished_dispatches` | 任意已有dispatch_finished的effect | 按首个dispatch_started首次出现顺序，每effect一次；不要擅自增加prepared-only规则或全局排序 |

fair可按原worker另排除已settled集合；不得把该额外过滤倒灌为三个journal查询的新定义。〔journal.py:273–316〕

### 3.7 registry、one-shot 与 launcher

批准采用不可变 snapshot：

```text
replace_registry(expected_revision, snapshot, snapshot_digest)
  → validate all entries
  → verify five-field identity uniqueness
  → atomic replacement
```

任一条失败，旧 revision 保持不变。相同五字段 key 不得绑定不同执行配置；`adapter_id` 不替代 install identity。dispatch 捕获批准输入，不在执行中重新查可变 registry。〔观察 E02、E15〕

legacy `"node"` 的 declaration digest 原样保留。新声明包含：

`adapter`、`version`、`protocol`、`language`、`artifact_mode`、`bundle_policy`、`runtime_digest`。

新语言与 mode：

| language | mode | argv |
|---|---|---|
| python | script | `[absolute interpreter, absolute .py artifact]` |
| javascript | script | `[absolute Node, absolute .mjs artifact]` |
| typescript | script | `[absolute Node, prebuilt absolute .mjs artifact]` |
| go／rust／swift | executable | `[absolute launcher, absolute native artifact]` |

artifact digest 始终覆盖 `argv[1]`；runtime digest 绑定 interpreter 或 launcher。argv 恰两项，无 shell/PATH 解释。〔观察 E02、E15、E16〕

执行前由 pump 完成批准、路径解析、cwd containment、regular file、runtime/artifact SHA、owner-exec权限和拒绝 setuid/setgid 检查。launcher 保持最小 execve 责任，不重新成为 registry 或领域解释器。重新核验失败时 launcher/backend spawn 为零。

测试应明确覆盖“批准后、最终预检前变更”；不把受信制品合同描述成可对抗任意并发文件替换的沙箱或原子 hash-exec 保证。〔推断，依据 E02、E15〕

环境与 fd：

- allowlist 后再次无条件剥离 provider key、PG*、DSN 及已知秘密值。
- 不继承 PG、bootstrap、host IPC fd。
- 不在子进程运行时编译、下载或调用包管理器。
- attestation 记录唯一 artifact、工具链、runtime、依赖清单；孤立目录只放 artifact，在声明 runtime 中执行。

#### wire 与进程

B2入口先用固定缓存版本做最小编译／本地运行探针：Tokio `process_group(0)` 或同等已证明API、rustix杀整组、直接child reap，以及后代持pipe的真实OS事实。不能仅因依赖已缓存便假定API可用；失败停B2并具名调整，不在线增加依赖。

- v1 按 Python 历史解析，包括其 `splitlines` 行为。
- v2 恰一帧和末尾 LF；严格 UTF-8/J；invoke 必须有 tool，其他 operation 禁止 tool。
- v2 exit 0 合法 success 才成功；exit 3 合法 error 才 known failure；其他退出或帧缺陷归 unknown。
- stdin ≤1 MiB，stdout ≤65,536 bytes，stderr ≤16,384 bytes。
- timeout 默认 5,000ms，通用范围 `(0,300000]`；v2 invoke 受 descriptor 和 registry cap 限制。
- deadline 覆盖准备后的进程创建、stdin、两路输出、退出和后代持 pipe。
- 不读 stdin、主进程退出后后代持 pipe、关闭输出但不退出均不能无限等待。
- 超时/超限杀整个进程组并回收直接 child；后代退出与 pipe 释放通过 OS 事实验证，不宣称父进程可以 wait 所有非直接子进程。

〔观察 E02、E15〕

### 3.8 provider、history 与 pricing

`provider.rs` 保留三个执行边界：

```text
build(effect, history, pins) → PreparedCall 或 known pre-send failure
send(owned PreparedCall) → TransportFacts
interpret(PreparedCall, TransportFacts) → domain outcome
```

`PreparedCall` 保存 body、tool map、messages、reserve/max tokens 与 estimate。HTTP status、原 bytes、response metadata 和 wall_ms 在 owner interpret 前保留；不得先解析后丢原响应。〔观察 E14〕

claim lease与执行准入是两条独立合同：model有adapter时，申请 `min((ceil(timeout_s)+60)*1000,300000)` ms；其他kind或无adapter使用原 `default_lease_ms=30000`。timeout拒绝bool、非数及原范围外值。不得将申请时长改成 `int(timeout_s*1000)+5000`；后者是 §3.10 的admission required。分数秒与cap边界均测。〔worker.py:1092；deepseek.py:203〕

provider工具名逐字节复现：v1 `_safe_name` 将 `[^A-Za-z0-9_-]` 替为下划线，strip首尾下划线、取base前80字符，空base回退 `tool`；附原key UTF-8 SHA-256的前8位小写hex，最终≤128。v2仅当替换/strip后与原key相同且长度≤80时原名放行，其余仍用_safe_name。保留by_provider、by_key、descriptors三映射及pin顺序；重复key为duplicate_pin_key，生成name碰撞为tool_name_collision，不自动改名。schema/descriptor校验与dispatch批准仍各自独立。〔deepseek.py:124–139、363–413〕

**M1-ADJ-N1：真实执行的deadline与迟到完成。** `ExecutionInput` 拥有timeout_s、ticket、driver_epoch及原token；execute准入时由owner生成绝对单调 `D=now+timeout`，包含派发／排队耗时，不能到线程真正发送时重置。transport用剩余预算约束connect/read/write/total期限，自身返回至多一份completion／SendUncertain（可携部分原bytes）；不能只取消接收future便放任发送继续。M1 profile固定默认收尾宽限J=5s，仅用于终止/join，不延长发送期限；是保守策略假设，写入bootstrap/build证据，变更须具名profile修订与重验。

- EOF/shutdown先停admission，沿用原D；任务已完成并终止后join，owner按原facts durable finish／原token对账；正常收尾完成后关闭两连接，最后关闭journal／释放flock。
- 到D仍无completion，不推定未发送，也不造完成通知。owner进入Stopping并最多等到D+J；有transport超时completion且任务已终止时可按SendUncertain写一次unknown finished／settle，不恢复admission。
- 到D+J仍无法确认任务终止或join：不凭owner计时器伪造finished／settle，不归还permit或主动释放锁；稳定分类join_timeout，非零退出整进程，由OS终止线程／socket并释放fd/flock。started-without-finished保留给重启unknown／债务；不称clean shutdown。
- 迟到facts只关联原ticket/epoch；终态之后不改history/outcome、不二次settle、不再外呼。任务未终止前不能回Idle或让其他owner取得同journal资格。

两lane均采“真实deadline＋未终止不放资格”；对尚无completion时是否先写unknown，采更保守的原facts／未完成留债边界，依据总设计owner-facts及无法保存则停的约束。不得把此边界当第七delta豁免。缓存ureq固定版本的timeout配置和源码语义须核对，live仍只编译／配置检查；Fake用延迟完成、无completion、EOF竞争、迟到消息和join-timeout子进程验证整个链。若库不能实施总期限，停C1并具名调整，不把Fake通过声称为真实provider验收。

history 只从原 journal 构造：

- 首份 seed；
- steer/respond appended；
- assistant 原 content/reasoning；
- 原 provider tool-call ID；
- parent ordinal 对应的 tool result。

不以 DB 投影补造原文。验收比较下一次请求 bytes。〔观察 E02、E14〕

**M1-ADJ-03：采用 `bigdecimal 0.4.11` 加显式 Python Decimal 兼容层。**

- precision=28，运算按 HalfEven；
- 最终 `1e-12` quantize 按 ROUND_HALF_UP；
- 保留负零、字符串与 InvalidOperation 行为；
- token count 是非负精确整数，bool 不算整数；
- 模型不匹配、naive datetime、非法 count 按原合同返回无价格；
- 峰值为 Asia/Shanghai 工作日 `[09:00,12:00)`、`[14:00,18:00)`。

36 个探针 case 是能力依据，不替代完整 pricing/provider 向量。〔观察 E13、E14〕

不采用固定 `+08` 替代完整时区语义。嵌入与 oracle `ZoneInfo` 实际来源一致的 Asia/Shanghai TZif，记录来源、tzdata 版本、SHA 和许可；最小 parser 覆盖 transition、首尾规则／footer。差分覆盖全部 transition ±1秒、最早／最远 aware 时间、非UTC偏移、日期边界和原函数异常；包含 1986–1991 夏令时。完整 pricing vectors 加 seeds 0/1/25 的 tie、负零、大 token 数、峰谷端点；逐步运算和 quantize 均与 oracle 比较，不能仅比较最终普通样例。拿不到资源来源、解析不能复现或离线闭包缺失即停止 C1；不静默添依赖、联网或依赖宿主可变文件。〔裁决 M1-ADJ-03，依据 E13、E14〕

### 3.9 gate transport 与 M2 ports

**M1-ADJ-04：两个互斥 feature，缺省 gate-fake。**

| 构建 | 行为 |
|---|---|
| `gate-fake`，缺省 | 只有 Fake transport 构造路径；live transport 代码不可达 |
| `live-http` | 显式构建的受控产品能力；M1 只编译检查，不实例化发送 |

同时启用或两者均未选时编译失败；环境变量、IPC、provider key 均不能将 gate binary 升级成 live transport。不得运行 `--all-features` 把互斥配置混为一体。

Fake script／fault 注入只存在于 gate 构建的 bootstrap/test seam，不增加普通 host operation，不允许绕过批准、lease、journal 或 settle。

保留以下 operation-first 端口词汇：

`scope_input`、`rpc:<name>`、`idle_check`、`lease_sample`、`adapter_build`、`adapter_send`、`adapter_interpret`、`process_spawn`、`journal_append`、`visit`、`round_stats`。

每个边界先产生包含完整参数／拟写 bytes 的 intent，再调用端口取得结果；生产端口立即执行，测试端口可拒绝 intent。不得把 selected effect、最终 stats 或未来响应作为 scheduler 输入。

M1 验证端口顺序、完整 intent 与独立能力计数：`db_connections_opened`、`process_spawns`、`http_requests`、`journal_writers`；零能力负例必须能检出绕过端口的真实 IO。完整 tape propose/compare/release、worker_child READY/go、S/R 与四格 SIGKILL 留 M2。〔裁决 M1-ADJ-06，依据 E02、E21〕

### 3.10 single/fair 共享 spine 与六修复

scheduler 只负责选择；worker 提供共同的：

`claim_and_reread`、`prepare_effect`、`execute_captured`、`finish_original`、`reconcile_original`、`validate_recovery`。

single 保持 reconcile → resume → orphan → expiry/recover → discovery 的顺序。fair 保持完整分页、RR、cursor/streak、burst=3、prepared/recover(16)/fresh 配额及每次调用每 effect 至多一次物理 claim。〔观察 E02、E07〕

| 修复 | Rust 精确行为 | 正例／边界／失败与后置条件 |
|---|---|---|
| D-LEASE | 共享 DB+monotonic 时间下界；不统一路径算子或 required 取整 | 墙钟 ±24h 不影响；RTT/等待只缩短；重启、坏样本、换 token 零外呼 |
| D-RECOVER | 两模式严格解析 RecoveryReport；`recovered/recovery_commands` 计确认命令，`recovery_applied` 计动作；不增加 settled | applied=0/16、has_more、manual-only；domain error 不计成功；malformed、重复 effect 停止而非接受；空 sweep 不制造 fair 推进 |
| D-TOKEN | 原 journal token 是旧 outcome 唯一 token；换 token 时不发旧 outcome settle | unchanged token 正常 settle；replacement token 零旧 outcome RPC、零外呼；conflict 记原 claim；terminal 同/异 outcome 分别核销／冲突 |
| D-NOIO | 已知 no-I/O 路径在 settle 前 durable finished，payload 为原形状 `kind/outcome/no_io:true`；不造 assistant/tool history | adapter absent、preflight/build、缺 parent、lease 不足均零 HTTP/spawn；prepared/finished/settle 回执丢失后恢复不执行第二次；started 后已知未发送按 §3.11 普通 finished，省略 no_io |
| D-ERROR | 已知 build 前未发送适配失败→failure；send 后未分类、坏返回、interpret 异常、执行 panic→unknown，保留可取得 facts | 分段注入；unknown 不重发、不生业务 successor；DB/journal/invariant 失败 poison owner，不能变成普通工具 failure |
| D-TOOLLEASE | 批准与完整预检后、spawn 紧前，新样本要求 `remaining >= timeout_ms+5000` | v1/v2 invoke 和 prepare/release/inspect 均跑 required−1／等于／+1；不足或无效样本零 spawn；mode/language 不改公式 |

〔观察 E05、E07、E10；目标规范 E02〕

D-LEASE 必须保留：

| 路径 | 判定 |
|---|---|
| single/fair resume prepared | 严格 `remaining > required` |
| prepare model | `remaining >= required` |
| `lease_ok` | `remaining >= required` |
| worker 内联 required | `int(timeout_s*1000)+5000`，保留截断语义 |
| 独立 `lease_requirement_ms` helper | `ceil(timeout_s*1000)+5000` |

非 model resume 的原 required=0 也保留；工具紧前 guard 另执行 D-TOOLLEASE，不用它改写 resume 算子。〔观察 E07、E08、E19〕

六规则的 `python_trace_ref` 继续校验 canonical trace 载荷的 hash，不误用整个向量文件 hash。`delta_rules.json` 与 v5 rules 字节保持。Rust 目标验证单独实现，不放宽 `normalize.apply_deltas()` 或 `compare_captures()`。〔观察 E01、E10、E21〕

### 3.11 IPC、ticket 与 Python compat

#### framing 与 bootstrap

host 协议为 `v25.host-control.v1`：

- stdin/stdout 匿名 pipes；
- 4-byte unsigned big-endian 长度；
- UTF-8 JSON；
- 单帧最多 16 MiB；
- stdout 只写协议帧，stderr 只写稳定、已清洗分类。

凭据经单独 inherited bootstrap pipe 一次传入，读写完成双方即关闭，二次读写为错误。P0冻结专属bootstrap schema：版本、control/service DSN、journal路径、不可变registry snapshot及digest/revision、worker/provider有限选项；provider key可选且只在此秘密域。Fake script仅gate构建接受，缺key的gate使用Fake，不尝试live fallback；live配置的缺key保持credentials_absent，不能构造发送能力。DSN/key使用不实现明文Debug/Display的秘密包装，解析／传输buffer不进日志或普通IPC；不新增zeroize依赖或声称完全内存擦除。argv只允许非秘密启动配置和fd编号。秘密不进入journal/receipt/backend env；关闭、错误、Debug与二次读写均用sentinel负例验证。〔观察 E02；Phase6保真补丁〕

host IPC 不整体套用严格 J 的 safe-integer/no-float 限制，因为 journal snapshots 和 provider 结果存在更宽数值域；按每个字段 schema 验证。重复键、非法 UTF-8、非法 JSON 常量和非法 envelope 必须拒绝。

#### 封闭 operation

**M1-ADJ-04 目标闭集：共 32 项。**

- registry：`replace_registry`。
- worker：`run_once`、`run_until_idle`、`run_scopes_until_idle`、`prepare`、`finish`、`lease_ok`。
- ticket：`execute_ticket`、`ticket_status`。
- 九个具名 host reader。
- recover：统一采用 `command_recover`，不另设任意 recover 写口。
- UI：`scope_control`、`install`、`fiber_control`、`dispose`、`start`、`cancel`、`steer`、`respond`、`poll`、`wait_check`。
- observation/lifecycle：`journal_snapshot`、`status`、`shutdown`。

maintenance 仅为内部方法，不公开成额外 IPC operation；不接受 SQL 文本、任意执行 argv、任意文件读取或 Python outcome。

UI 参数名称、顺序、默认值和 action 闭集机械转录自 `call_surface_v4.json` 的 15 处裸 RPC 及对应 wrapper；15 是调用点计数，包含 fixture 重复，不是 15 个不同 operation。P0 生成逐模板 schema 并逐项比对下表，不新增动态 operation。参数的 UUID、整数、JSON、bytea 和 key 验证沿用对应 SQL/codec；bytea 在 IPC 用带格式约束的十六进制表示、解码后绑定参数，不能将 JSON 对象代替原 canonical manifest bytes。

| UI operation | 必须覆盖的现有参数与行为 | 源码锚点 |
|---|---|---|
| `scope_control` | create_root：parent=NULL、routes={}、default realm、key；close：目标scope、routes/default=NULL、原key；action按观察到的闭集校验 | `v24/ui/control.py:97`、`:317`；`v24/sql/40_interpreters.sql:4090` |
| `install` | scope、parent=NULL、canonical manifest bytes、artifact SHA原bytes、key；不重新编码manifest后假装同一批准项 | `control.py:111` |
| `fiber_control` | fiber、on/off、expected_control_seq、key；不自动改seq重发 | `control.py:124`、`:149` |
| `dispose` | install、key；调用者承担有界循环，owner不自行放大一次请求 | `control.py:155` |
| `start` | scope、owner_fiber、payload、budget、key；payload含messages/requires/max_output_tokens，门面保留toolset、budget=None、key=None的现有默认构造 | `control.py:170` |
| `cancel` | run、expected_generation、key；门面缺generation时按原逻辑poll取得，再固定本次参数 | `control.py:261` |
| `steer` | run、expected_generation、instruction、key；相同generation默认逻辑 | `control.py:264` |
| `respond` | run、interaction、response JSON、expected_generation、key | `control.py:267` |
| `poll` | run、after_revision，门面默认0 | `control.py:180` |
| `wait_check` | run、registration_generation、epoch_no、after_event_seq；单次读取，不在事务中等待 | `control.py:183` |

M1 独立门面/UiControl 验证这些合同，现有产品调用点仍留 M3 接线。schema 与实际函数签名不一致即停 P0 冻结，不猜参数或扩大 action。〔观察 E12、E22〕

#### request 去重与容量（M1-ADJ-N2）

1. `request_id` 长度1–128个可打印非空格ASCII字符（0x21–0x7e）。先拒绝非法UTF-8、重复键、非法常量、非有限float、孤立代理与非法envelope/schema；未准入的语法／schema失败关通道，不登记或缓存。
2. 验证通过后，对原完整四字段对象 `v/request_id/operation/args` 用 §3.6 Python canonical 编码为C，按C的**全字节**判同（SHA仅作索引/证据，不能代替最终相等）。不预填默认值、不Unicode归一化；键重排相同，省略默认与显式默认、1与1.0、-0.0与0.0不同，宽整数保持精度。登记后才应用schema默认。
3. 所有admitted请求（reader、写操作、在途、completed及执行错误响应）在epoch内保留身份和首份响应。重复同ID同内容关联原任务/槽或返回首份；异内容关通道。新status刷新使用新ID，不改同ID首份响应。任何类别均无LRU淘汰。
4. M1 profile固定保守默认上限4096条及64MiB序列化配额，先触达者停止新admission；这是策略假设，不是RSS或用户容量承诺。限值写入receipt；M1不开放运行中或普通IPC调参，未来校准须具名profile修订与精确边界重验。
5. 每个新ID执行前预留 `|C|+16MiB+4字节`（完整最大响应帧）；完成后改计C和首份响应帧实际大小，释放余量。在途同ID不重复预留；计数含在途及终态。输出超帧则缓存稳定response_too_large错误；journal_snapshot按完整帧预算分页，单条超限返回错误而不截断原记录。
6. 预算不足时不登记、不执行该操作，发送有界稳定cache_capacity错误后关闭admission，按既有shutdown收尾；这个拒绝不进入去重缓存。出管道背压时停止读取，不另堆未界定的重发／响应队列；写出失败／断连触发同一有界收尾，不允许阻塞writer拖过owner关闭期限。
7. 不做持久cache、自动新epoch或换key重发。IPC ID不替代command key与原request bytes的DB幂等；响应丢失按原key/bytes对账。

4096/64MiB/5s均为可审计的保守默认，后续依据压力证据校准；不得靠丢弃写去重资格来省内存。

#### ticket 状态机

| 状态／操作 | 行为 |
|---|---|
| prepare → Prepared | 完成 model build／租约校验，effect_prepared、dispatch_started durable，确认两连接 IDLE；保存 immutable execution input、owner context 和原资格，占槽，尚未发送 |
| execute_ticket | 原资格至多被消费一次；重复请求关联原执行 |
| Running → Completed | 保存原 facts；不 interpret、不 finished、不 settle、不释放槽 |
| finish Running | 等待原任务完成，不启动新任务 |
| finish Completed | owner interpret → durable finished → 原 token settle/reconcile → 缓存首份 stats → 释放槽 |
| finish Prepared | 返回 `ticket_not_executed`，不隐式发送；关闭通道时按下述 owner 未执行证明收尾 |
| 重复 finish | 返回首份缓存 stats，零 IO |
| 未知／跨 epoch／异绑定 ticket | contract error，零 IO |
| 通道存活但未 finish | 保持 busy，不自动过期、不自动 settle |
| EOF/shutdown | 停 admission，Prepared 处理已知未发送事实，Running 等有限 deadline，Completed 使用原 facts 收尾；失败保留债务并停止 |

**M1-ADJ-PHASE-20261108（日期化澄清总设计 §3.1.2 EOF 与 §3.3.3 no-I/O 术语）：**

1. 正常 model 的 started 仍在 prepare 内 durable；不移动 prepare→execute→finish 的 cancel/steer 边界。工具／资源 inline 在完整预检后写 started，spawn 紧前执行 D-TOOLLEASE；不产生 detached ticket。
2. started 前本地确定不执行：durable `dispatch_finished` 含 `no_io:true`，再按原 token settle；没有 started，不造 history。
3. Prepared EOF/shutdown：owner 先串行停止 admission。仅当内部资格证明 `execute_ticket` 从未准入，产生 KnownNotSent failure，写原形状的普通 finished，**省略 no_io**，再按原 token settle／对账；token 已替换则零旧 outcome RPC、记录原 token conflict。
4. EOF 与 execute 竞争由同一 owner 排序。execute 已准入则进入 Running 收尾，不能再凭“没有完成通知”推定未发送；等待有限 transport deadline，用原 facts finish，无法确定为 unknown。Completed 使用原 facts，不再 IO。
5. SIGKILL 丢失内存证明：started 无 finished 按现有 unknown／债务恢复，不补发；已有 finished 仅用原 outcome/token 对账。prepared-only 仍核实资格，不能恢复 ticket 为可执行许可。
6. journal／DB／invariant 失败立即停止，保留事实与债务，不补造收尾。v6 固定 Prepared EOF 正例、execute 竞争、换 token、SIGKILL 和存储失败负例。

此澄清保留原正常阶段和六规则，不新增比较豁免；若真实可达差异超出六规则，仍 FAIL，必须另行具名修订。〔源码核实 E07：worker.py:1159、130；Oracle 补裁 L2，L1补裁失败，不记作一致意见〕

#### compat 外形

新 `v25/compat/` 独立测试，不由现有 `AgentRuntime` 构造：

```text
run_once(scope) → RoundStats
run_until_idle(scope, max_rounds=16) → RoundStats
run_scopes_until_idle(scope_ids=None, max_rounds=16) → RoundStats
prepare(scope, *, allow_dispatch=True, fair=False, offload_kinds=None)
finish(prepared, result) → RoundStats
lease_ok(effect_id, token, timeout_s) → bool
```

`PendingDispatch.call` 仅调用 `execute_ticket`，返回 ticket completion handle；`finish(prepared,result)` 验证 handle 绑定，发送 ticket 引用，不发送 Python result 内容。

`RustHostDB` reader/recover 保留外形；`claim/settle` 固定抛 `HostContractError(raw_write_unavailable)`，不发送 IPC。

`RustJournalView` 仅提供 records/has/last/records_for/records_for_run 快照；`RustRegistryView` 只读。journal 快照在单帧不够时分页，绑定快照上界 seq；单记录本身超过帧限则返回稳定错误，不截断记录。

client 使用一个 reader 分发响应、写锁保证帧不交错；不在 reader 线程执行业务。工作者调用方的 finally 必须 finish，或关闭通道触发 owner 收尾。M1 不新增生产 `compat/runtime.py` 组合根。〔裁决 M1-ADJ-04，依据 E02、E03〕

### 3.12 错误与中断判据

| 情况 | 分类与可执行行为 |
|---|---|
| 调用参数、未知 ticket、非法状态 | Contract → `HostContractError`；不发送外部 IO |
| 正常 DB domain-error envelope | 正常 COMMIT；保留 domain code；按现有 wrapper 外形返回或映射 `HostDBError` |
| PG 驱动／COMMIT 状态不明 | 基础设施错误；尝试 rollback；停止 admission；以原 key/token 对账 |
| Journal Locked/Version/Corrupt | 启动失败；不绕过锁，不跳行 |
| append/fsync/read-back 失败 | poison；停止新 IO；不重建文件 |
| NotApproved／制品变更 | `AdapterNotFound` 稳定 reason；零 spawn |
| pre-spawn 已知失败 | KnownNotSent；started 前按 no-I/O，started 后仅在 owner 证据完整时写普通 finished，省略 no_io |
| 可能发送／产生进程后的异常 | SendUncertain；unknown，不伪装未执行 |
| adapter panic | 执行任务 panic 归 uncertain；owner invariant panic 终止 owner |
| malformed IPC、半帧、超限、坏版本、未知 operation、ID 异内容 | 关闭通道、停 admission，执行有限收尾 |
| 秘密命中 | 不记录命中内容；停止采集；EvidenceStore poison 后不再写 receipt |
| source/build 漂移 | 停后续命令，receipt incomplete，结果 FAIL |
| 缺工具／缓存／任一语言／OS 拒网证明 | exit 2，UNVERIFIED；不自动下载 |
| 第七行为差异 | FAIL、阻塞；先具名修订设计/期望/负例及向量版本，再全量重验 |
| M1 attestation 仍为 `planned_M1` | 生成了占位报告判 FAIL；因能力缺失无法生成则 UNVERIFIED |
| timeout/cancellation | 不丢 transport 事实；kill/reap 有限执行，无法 durable 保存则停止并留恢复债务 |

空 collection、零 work、manual-only、全 blocked、分页空尾、duplicate effect、未知 effect、token 替换、重复完成通知均在对应 family 中验证；不得依赖非空输入。

### 3.13 M1 测试规格

2026-11-09补充：CANON-PG及原14主命令须纳入§9与完整裁决§7/7.1的精确PGNUM集合，不增加command ID。

所有新测试为独立 Python 脚本。正常 family 在缺前置时返回 UNVERIFIED；预期失败负控由父测试确认后返回 0。〔观察 E18、E19〕

#### `test_contracts.py`

| case family | 必需证伪断言 |
|---|---|
| `CANON-PY` | `1`/`1.0`/`-0.0`、大整数、指数格式或请求 digest 任一字节错即 FAIL |
| `CANON-J` | 接受重复键、float、`-0`、unsafe integer、孤立代理项即 FAIL；合同内深值栈溢出也 FAIL |
| `CANON-PG` | 键序、空格、真 PG bytes 不符即 FAIL；DEV-M0-5 可达审计／修订未落实不得放行 |
| `JOURNAL-OPEN` | mode/fchmod、同fd flock、空文件创建的file+directory fsync或尾修剪fsync缺失即 FAIL；注入每个失败点 |
| `JOURNAL-READ` | 跳过内部坏行、接受未知 event/version或完整blank行、收紧合法旧 claim/payload 即 FAIL |
| `JOURNAL-RECOVERY-INDEX` | 三查询排除集合、首现顺序、重复事件、已settled与交错effect任一不符即 FAIL |
| `JOURNAL-DURABLE` | 锁竞争仍启动、读回不同仍推进 seq、写失败后继续 IO 即 FAIL |
| `JOURNAL-PAYLOAD` | 未覆盖 command/prepared/started/finished/settlement 外层变体即 FAIL |
| `WIRE-V1` | 把 v2 严格性施加于 v1 合法输入即 FAIL |
| `WIRE-V2` | BOM、缺 LF、多行、坏 UTF-8/J、exit-envelope 不符被接受即 FAIL |
| `DESCRIPTOR-SCHEMA` | 闭集、深度/节点/enum/路径或稳定 reason 不符即 FAIL |
| `RESULT-RENDER-PAGE` | 错误 envelope、cursor/truncation 或超预算输出被接受/截断即 FAIL |
| `PROVIDER-BUILD` | body、tool name/map、reserve/max/lease 锚点不符即 FAIL；含fractional timeout/cap、Unicode/unsafe key、80/128长度、重复key/collision负例 |
| `PROVIDER-INTERPRET` | 坏 usage/tool-call/finish 分类不符、丢原响应即 FAIL |
| `HISTORY-NEXT` | journal 可 parse 但下一请求 bytes 不同，仍判 FAIL |
| `PRICING` | count bool/负数被接受、峰谷端点错、Decimal/时区/异常语义错即 FAIL |
| `SECRET-BOUNDARIES` | 编码前 bytes、body、stdout/stderr、env、错误串 sentinel 泄露即 FAIL |
| `M2-PORTS` | intent 前拿响应、漏参数或绕过端口仍无法发现即 FAIL；不运行完整 shadow |

v5全部30个payload须完整逐域业务适用性映射，index另作第31物理文件的完整性绑定，禁止冒充业务case（[计数裁决](../reviews/v25-m1-v5-count-adjudication-2026-11-09.md)）；V1/V2 等冲突经具名修正后在补充向量验证，不能“跳过后计通过”。

#### `test_pump.py`

| case family | 必需证伪断言 |
|---|---|
| `SINGLE-ORDER` | 改 reconcile/resume/orphan/recover/discovery 顺序即 FAIL |
| `FAIR-SELECTION-104` | 任一选择／cursor／streak 不同即 FAIL |
| `FAIR-ENTRY-3168` | 任一 visit、quota、claim guard、stop_reason 不同即 FAIL |
| `STATS-20` | 丢字段、merge/progress 或集合序列化不同即 FAIL |
| `PHASE-EQUIVALENCE` | 同步与拆分流程 outcome/journal/history 不等价即 FAIL |
| `OWNER-ISOLATION` | detached 任务访问 DB/journal/可变 registry 即 FAIL |
| `BUSY-ADMISSION` | 同 scope 发生观察、第二 model/tool 或 fair 被接受即 FAIL |
| `TOOL-INLINE-QUEUEING` | 工具及host_prepare/host_release/inspect_resource有界inline期间业务IPC不穿插、无第二ticket；排队不丢不重，finish/reap后才处理EOF/shutdown；无限阻塞即FAIL |
| `D-LEASE` | 算子/取整被统一、墙钟影响准入即 FAIL |
| `D-RECOVER` | applied=0 产生动作推进、recover 增 settled、malformed 被接受即 FAIL |
| `D-TOKEN` | 用 replacement token 提交旧 outcome 或新外呼即 FAIL |
| `D-NOIO` | 缺 durable finished、错误 started、生成假 history 即 FAIL |
| `D-ERROR` | send 后异常变已知未发送、unknown 重试或 invariant 后继续即 FAIL |
| `D-TOOLLEASE` | required−1 有 spawn、等于被拒、旧样本放行即 FAIL |
| `IPC-FRAMING` | 半帧/超限/坏版本后继续 admission 即 FAIL |
| `IPC-DEDUP` | 同ID异内容未关闭或同内容重复操作即FAIL；键重排、1/1.0、±0.0、大整数、Unicode、默认省略/显式、在途/首份错误响应均验证 |
| `IPC-CACHE-BOUND` | 4096条/64MiB边界、完整响应预留、snapshot分页、reader/error/status压力或管道背压漏控即FAIL；触限操作零执行，旧ID资格不淘汰 |
| `TICKET-LIFECYCLE` | Completed 提前 settle/释放；重复 execute 新 IO；Prepared finish 隐式发送，均 FAIL |
| `TICKET-EOF` | Prepared未执行证明/execute竞争、Running原deadline/EOF、迟到facts、无completion与join-timeout退出/锁释放任一违约即FAIL；不得只取消wait后回Idle |
| `COMPAT-READONLY` | raw claim/settle/append 可达写口、Python outcome 被接受即 FAIL |
| `LOCAL-RECOVERY` | prepared/started/finished/settle 回执丢失后重建造成未经授权第二外呼即 FAIL |
| `SHUTDOWN` | 先释放锁后保存结果、遗留进程/连接或伪造成功即 FAIL |

104/3,168 在 seeds 0/1/25 各完整运行；这是 Rust 算法验收，不代表 M2 shadow corpus 完成。

`LOCAL-RECOVERY` 使用受控子进程/故障注入验证 M1 实现路径，不宣称已完成四格 OS 崩溃互操作。

#### `test_sql_boundary.py`

| case family | 必需证伪断言 |
|---|---|
| `LOGIN-TWO` | 多于两条产品连接、SET ROLE、session_user 错即 FAIL |
| `SESSION-FIVE` | 任一隔离级别或 timeout 设置遗漏即 FAIL |
| `RPC-CLOSED` | core HostDb静态11函数精确集合（九reader+advance+command_recover）与运行观察逐项相等；任意SQL/私表/未批准函数可达即FAIL；独立UiControl另按十函数/十二生产模板验证，不把11误作全产品集合 |
| `ROUTE-R15` | service对九reader逐一EXECUTE正控及越权负例；生产reader只走control、claim/settle只走service，偏离即FAIL；SQL权限正控不替代内部路由证明 |
| `TX-COMMIT` | 正常 domain error 未 COMMIT→IDLE 即 FAIL |
| `TX-ROLLBACK` | 驱动异常后未 rollback／无法确认 idle 却继续即 FAIL |
| `CLOCK-BOUND` | RTT/等待增加剩余、样本跨 epoch/token 使用即 FAIL |
| `IO-IDLE` | provider/backend/文件 journal IO 时任一连接非 IDLE 即 FAIL |
| `COMMIT-UNCERTAIN` | 回执丢失后换 command key 或 replacement token 自动写即 FAIL |
| `UI-STRUCTURED` | P0从wrapper机械冻结的任一生产模板/schema缺失即FAIL；当前十二模板覆盖create_root/close/on/off等十verb；十五裸RPC含fixture不可用来凑数，action猜测扩展或第三产品连接亦FAIL |

fixture owner 审计连接只属于测试，单列计数；不能被算进产品“两连接”。

#### `test_languages.py`

| case family | 必需证伪断言 |
|---|---|
| `LANG-SIX` | 少语言、重复语言、以 Node/Python 代跑即 FAIL |
| `LANG-LIFECYCLE` | 每语言 prepare/invoke/inspect/release 或 Rust+PG 生命周期缺项即 FAIL |
| `SCRIPT-ARGV` | 非两项 argv、artifact 非 argv[1]、runtime digest 错即 FAIL |
| `EXEC-LAUNCHER` | Go/Rust/Swift 任一绕过实际 launcher 即 FAIL |
| `ARTIFACT-RECHECK` | runtime/artifact 修改、越界、非 regular、坏权限仍 spawn 即 FAIL |
| `APPROVAL-BINDING` | pin/key/provides/descriptor/manifest/digest 不符仍执行即 FAIL |
| `PROCESS-LIMITS` | 65536/65537 等限额边界错、超限伪 success 即 FAIL |
| `PROCESS-DEADLINE` | stdin 不读、后代持 pipe、主进程不退出导致无限等待即 FAIL |
| `PROCESS-GROUP` | kill 后仍有受测进程/pipe，或直接 child 未 reap 即 FAIL |
| `ENV-FD` | backend 获取秘密、PG/bootstrap/host IPC fd 即 FAIL |
| `ISOLATED-ARTIFACT` | 只拷 artifact 后依赖未声明 sidecar／用户模块才成功即 FAIL |
| `OS-GUARD-L123` | 缺无 guard 正控、guard 后有 accept、Unix 正控失败或后代未受限即 FAIL／UNVERIFIED |
| `ATTESTATION-REAL` | `planned_M1`、缺 argv/runtime/launcher/source/build identity 即 FAIL |
| `TS-CONTRACT` | 误称类型检查完成、构建器身份不符即 FAIL |

跨六语言同 run 单 continuation batch 保留为 M2 必需项；M1 各语言独立生命周期不替代它。〔M1-ADJ-06〕

#### 编译失败及 runner 测试

- `PERMIT-NO-CLONE`、`PERMIT-NO-COPY`：预期相应 trait 错误。
- `BUSY-NO-MODEL`、`BUSY-NO-TOOL`：预期方法不可用。
- `CAPABILITY-POSITIVE`：相同 imports、类型和依赖的正控必须成功，避免无关编译错误造成假绿。
- `FEATURE-EXCLUSIVE`：同时/均未选择 transport feature 必须失败。
- `RUNNER-EXACT`：漏命令、漏 case、只跑子集、错误 receipt、exit 2、source drift、日志 hash 错均不得 complete。
- `PRESERVATION`：受保护源码、历史 manifest/vector、旧证据引用变化必须被检出。

不引入新的 compile-fail 测试依赖；使用当前构建产物配合独立 `rustc` 正负控，并检查预期诊断类别。

### 3.14 M1 gate、manifest 与 receipt

2026-11-09续裁指针：[M1当前锚点恢复裁决](../reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md)新增 `m1_anchors.py`、`m1_anchor_profile_20261109.json` 和 `test_m1_anchor_recovery.py`，作为未来M1 source/inventory的一部分。M1-PRESERVATION以新入口导入执行原GROUPS全部非historical检查，并明确替换historical锚点责任；原M0入口/commands保留。`pre-a1`禁止正式Rust；有界review具名收紧 `M1-ADJ-ANCHOR-HISTORICAL-ONLY-20261109` 当前仅启用historical_exact/pre-a1，fresh_current明确拒绝、m1 phase明确未验证。后续正式M1须具名启用两成员及实际source manifest身份验证，不在锚点profile维护第二份manifest；当前不能声称m1 phase通过。

#### M1-ADJ-02 身份方案：独立新文件

- `source_manifest_m1.json`
- `commands_m1.json`
- `scenarios_m1.json`
- `contract_inventory_m1.json`
- `artifact_attestation_m1.schema.json`

原 M0 JSON、v5 和 probe lock 保持字节不变。`run_checks.py` 仅增加到独立 M1 runner 的分发；M0 validator、27 项集合和原验证语义保留。新增 gate 文件仍会被旧宽 glob 看见，因此未来 M0 重跑的 aggregate 自然变化；不要求它等于历史 M0 receipt。〔观察 E09；推断〕

M1 manifests 使用专属 format 名与 v:1（`v25-m1-source`、`v25-m1-commands`、`v25-m1-scenarios`、`v25-m1-contract-inventory`、`v25-m1-artifact-attestation`），保留 M0 行级字段结构；不得用新 format 放宽原 validator：

- command：`id/milestone/group/argv/environment_profile/expected_exit/required_case_ids/dependencies/timeout_s`；
- scenario：`id/family/source/milestones/lanes/seeds/input_vector/expected_case_count/applicability/required_observations/expected_postconditions/status`；
- source：原展开、缺失、重复、symlink、大小写、排序和 aggregate 算法。

新 source manifest 必须覆盖：

- Rust 源码、Cargo manifests/lock、toolchain、编译期资源；
- compat、M1 harness/tests、六语言和 compile-fail fixtures；
- 原 oracle/SQL/loader、v5 与 M1 补充向量；
- M1 规范、commands/scenarios/schema；
- manifest 自身。

构建输出、缓存、原始证据，以及实际执行 Result／README／matrix／ledger 不进入 source aggregate；工具、依赖归档、features、binary SHA 单独进入 build identity。已核实 `test_baseline.py:228/286/308/344` 按原路径读取 commands/scenarios/v5，并无整个 gate 目录文件数量断言；v5 31文件断言继续成立。`common.source_identity:229–235` 明确硬编码 M0 format，按 §4.2 的显式 expected_format 参数扩展，保留全部展开拒绝规则。G 的 `M1-PRESERVATION` 串行运行原 `uv run python v25/tests/test_baseline.py`（W0/W2/W4/W9/W11全部，包括 runner_contracts），复测 M0 纯合同／fixture检查；它不重跑 M0 容量测量，也不重验历史 M0 milestone。

#### M1-ADJ-03 Cargo.lock

必须比较：

1. 新生成的正式 workspace `Cargo.lock` 自身冻结 SHA。
2. 外部 package 的 name/version/source/checksum。
3. gate-fake 与 live-http 各自解析出的 feature graph。
4. 相对 probe 配方的新增、减少及理由。

不要求新 lock 与 probe lock 整文件相同；workspace 自身包名和可选 feature 结构就可能使字节不同。未登记的新外部包或 feature 即阻塞，不能联网补齐。〔观察 E13；推断〕

#### runner 目标接口

保留 M0 `--only Wn`；M1 使用独立 `--only-m1 <command-id>`，子集永远 incomplete/exit 2。增加显式 `--prepared-cargo-home`，不把 M0 临时缓存路径当长期配置。

M1 command rows 全部以 Python front-end 运行，由 front-end 调用 Cargo/Rust，避免现有 runner 自动加 `sys.executable` 后错误执行 Cargo。〔观察 E09；推断〕

精确 14 个主命令 ID：

| ID | front-end 与责任 |
|---|---|
| `M1-PREFLIGHT` | 工具身份、缓存、guard、规范裁决、冻结面 |
| `M1-LOCK` | workspace lock、package/checksum/feature 闭包、offline fetch |
| `M1-FMT` | rustfmt |
| `M1-CLIPPY` | gate-fake、warnings deny |
| `M1-RUST` | workspace gate-fake普通binary build＋Rust tests；末点冻结pump与launcher真实binary SHA |
| `M1-HTTP-COMPILE` | live-http 仅编译检查 |
| `M1-VECTORS` | M1 补充向量 check、v5 保全及适用性 |
| `M1-CONTRACTS` | `test_contracts.py` |
| `M1-PUMP` | `test_pump.py` |
| `M1-SQL` | `test_sql_boundary.py` |
| `M1-LANGUAGES` | `test_languages.py` |
| `M1-COMPILE-FAIL` | typestate/permit/feature 正负控 |
| `M1-PRESERVATION` | 只读保全及卫生 |
| `M1-RUNNER-CONTRACT` | completeness、source、receipt 负例 |

依赖按此表展开为拓扑有序列表；所有正常命令 `expected_exit=0`。不得仅比较命令数量，必须比较精确 ID 和全部必需 case 集。

#### 网络执行

复用 `probe_guard/guarded_command`：

- L1：gate 构建没有可达 live transport。
- L2：OS policy 实际包住 Rust owner 和 backend。
- L3：IPv4/IPv6 有监听器的无 guard 正控、guard 拒绝且 accept=0、Unix 正控、后代继承。

owner 仅放行私有 PG Unix socket。macOS 不支持重复 sandbox 初始化时，backend 继承 owner 实际 policy；独立 backend canary 从未 sandbox 的父测试启动，不能在已受限 owner 内再次套 sandbox。记录每次实际 profile SHA。〔观察 E17、E05〕

#### receipt

新 receipt 使用独立 format，例如 `v25-m1-acceptance`，包含：

- milestone、PASS/FAIL/UNVERIFIED、exit、complete/incomplete、`milestone_acceptance`；
- B-HIST、B-M4、fallback、候选 commit/worktree 状态；
- 历史 M0 receipt 路径和 SHA；
- 本次规范裁决、source/command/scenario/vector/delta/schema hashes；
- source before/after 和冻结面结果；
- stable toolchain、target、Cargo.lock、package/checksum/feature closure；
- 实际 binary SHA、构建命令、编译配置和 Fake identity；
- 每命令 argv、exit、timeout、case IDs/count/digest、日志 path/size/SHA；
- seeds、LOGIN、连接计数、IDLE/IO 观测、guard profiles、launcher attestation；
- 当次 19 继承结果及新 M4 receipt SHA/34 项结果；
- errors、unverified、限制、提交／push 授权状态。

source、toolchain/lock/features声明在每命令前后复验。binary生成分两阶段：M1-RUST前记录absent/pending，禁止功能命令消费；M1-RUST以普通cargo build生成pump/launcher，运行unit tests后冻结两binary的SHA、路径、source aggregate及准确构建argv；此后每命令前后核对该candidate identity，变化即停止。HTTP-COMPILE、clippy、unit/compile-fail产物使用独立scratch target，不覆盖已冻candidate；PUMP/LANGUAGES复用候选binary，compile-fail只读候选library/独立临时输出。合法首次生成不误判为漂移；未生成或缺任一binary绝不能complete。poison 时遵循原 store 禁止继续写证据的规则，不为了“必须有 receipt”再写秘密载荷。正常写入后发生错误可能已经留下部分字节；poison的保证是停止后续写/IO并保留现场，不谎称文件回到写前内容。

---

## 4. 逐文件施工范围

以下均为未来改动。阶段 A/B/C 对应 M1a/b/c；G 表示 gate 基础及收尾。

### 4.1 新建文件

| 文件 | 职责与原因 | 阶段／依赖 |
|---|---|---|
| `v25/rust/Cargo.toml` | 两成员 workspace、统一版本与 profile | A；O3 |
| `v25/rust/Cargo.lock` | 正式 workspace lock | A；workspace、离线解析 |
| `v25/rust/rust-toolchain.toml` | 固定 stable 1.96.0，避免默认 nightly | A；工具存在证明 |
| `crates/pump/Cargo.toml` | lib/binary、依赖与互斥 transport features | A；O3/O4 |
| `crates/pump/src/lib.rs` | 窄导出、sealed capability 边界 | A |
| `src/types.rs` | token/outcome/stats/error/recovery 类型 | A |
| `src/canonical.rs` | 三 codec、独立 legacy 解析行为 | A；O1、V1 |
| `src/db.rs` | 两连接、固定 SQL、事务、LOGIN、readiness | A；types、V5 |
| `src/clock.rs` | DB+monotonic 下界、路径算子/取整 | A；db |
| `src/journal.rs` | 原 fd/flock、v1、durable/poison、索引 | A；canonical、V1 |
| `src/registry.rs` | 五字段、snapshot/revision、runtime/artifact | B；canonical |
| `src/descriptor.rs` | descriptor 闭集、digest、限额 | B；canonical/schema/renderers |
| `src/schema.rs` | 冻结 schema 子集与 instance 路径 | B；types/canonical |
| `src/renderers.rs` | read/list/search/text 与 golden digest | B；canonical/results |
| `src/tool_results.rs` | result envelope、content、预算 | B；canonical |
| `src/tool_pages.rs` | page/cursor/truncation 合同 | B；renderers |
| `src/line_json.rs` | 分离 v1/v2 frame/parser/classifier | B；canonical/results |
| `src/process_io.rs` | 有限进程、deadline、整组 kill、child reap | B；types |
| `crates/backend-launcher/Cargo.toml` | 最小 executable runtime | B |
| `crates/backend-launcher/src/main.rs` | 两项 argv、受信 execve 链 | B；process/registry |
| `src/provider.rs` | build/send/interpret/history/pricing、Fake seam | C；A/B、O3/O4 |
| `src/plugins.rs` | install/pin/schema/process/page/render 组装 | C；B、db/clock |
| `src/dispatch.rs` | 拥有型输入与原 transport facts | C；provider/process |
| `src/scheduler.rs` | single/fair 纯选择与分页/配额状态 | C；types |
| `src/worker.rs` | 共用执行恢复 spine、typestate | C；db/journal/dispatch/scheduler |
| `src/supervisor.rs` | owner 生命周期、槽、有限 shutdown | C；worker |
| `src/ui_control.rs` | 十个 UI verb、共用 control connection | C；db、V2 |
| `src/ipc.rs` | framing、去重、ticket、稳定错误 | C；supervisor/ui_control |
| `src/main.rs` | bootstrap、current-thread runtime、关闭顺序 | C；全部 |
| `crates/pump/resources/asia_shanghai.tzif` | 嵌入的时区数据，不依赖宿主可变文件 | C；O3 |
| `crates/pump/resources/asia_shanghai.meta.json` | 时区来源、版本、SHA、授权信息 | C；O3 |
| `v25/compat/__init__.py` | 包入口，无启动副作用 | C；O4 |
| `v25/compat/client.py` | bootstrap/IPC/响应等待/断连 | C；IPC |
| `v25/compat/db.py` | reader/recover/UI facade，raw write 固定拒绝 | C；client |
| `v25/compat/worker.py` | worker 外形、ticket callable/finish/finally | C；client |
| `v25/compat/journal.py` | 只读快照与必要分页 | C；client |
| `v25/compat/registry.py` | snapshot 生产接口与只读 view | C；client/registry schema |
| `v25/harness/m1_build.py` | Cargo 正确调用、lock/features/binary identity、编译正负控 | G/A；O2/O3/O4 |
| `v25/harness/m1_support.py` | 四脚本共用 fixture、guard、child、证据适配 | G；复用 common/fixture |
| `v25/harness/m1_contracts.py` | M1 manifests、case 集和 artifact schema 校验 | G；O2 |
| `v25/harness/m1_runner.py` | 独立 M1 串行执行与 receipt | G；contracts/support |
| `v25/harness/delta_compare.py` | 六规则目标比较；不修改 Python repeat normalizer | C；delta_rules |
| `v25/tests/test_contracts.py` | §3.13 合同 families | A/B/C |
| `v25/tests/test_pump.py` | spine、调度、delta、ticket、compat | C |
| `v25/tests/test_sql_boundary.py` | LOGIN/SQL/事务/clock/UI | A/C |
| `v25/tests/test_languages.py` | 六语言、launcher、进程和 OS guard | B/C |
| `v25/tests/test_m1_gate_contract.py` | M1 runner/manifests/receipt 破坏负例 | G |
| `v25/tests/test_m1_evidence_preserved.py` | 历史及受保护路径只读保全 | G |
| `v25/tests/fixtures/compile_fail/*.rs` | 四类能力失败输入及匹配正控 | C；lib API |
| `v25/tests/fixtures/m1_cases.json` | 合成 IPC/故障/边界输入；每 case 唯一 ID | A/B/C |
| `v25/vectors/generate_m1.py` | 补充向量生成/check；不改旧生成器行为 | A；O1/O2、V1/V2 |
| `v25/vectors/v6/index.json` 及补充文件 | M1 补充版本；完整列 path/size/SHA/source/origin | A/B/C；O1/O2 |
| `v25/gate/source_manifest_m1.json` | 新候选闭包 | G；O2 |
| `v25/gate/commands_m1.json` | 精确 M1 命令集与继承映射 | G；O2 |
| `v25/gate/scenarios_m1.json` | M1 全部必需 case；引用旧集合不改历史 | G；O2 |
| `v25/gate/contract_inventory_m1.json` | 目标 schema、V1/V2 修正、合同→case 映射 | G |
| `v25/gate/artifact_attestation_m1.schema.json` | 真实 argv/launcher/runtime、六语言唯一性、guard/build 证据 | B；O2/O8 |
| `docs/reviews/v25-m1-rust-contract-kernel-2026-11-08.md` | 未来执行 Result；与本轮 critique 分文件，不充当本轮第二产品交付 | 收尾；O6 |

`src/` 均相对 `v25/rust/crates/pump/`。v6 补充文件的固定目录为 canonical/journal/ipc/provider/registry/wire/deltas；只生成裁决与新增合同需要的文件，index 精确列出，不用 glob 猜必需数量。

### 4.2 扩展文件

| 文件 | 精确改动 | 依赖／限制 |
|---|---|---|
| 当前 M1 计划 | 展开为本规格；裁决后冻结 | 本轮唯一最终交付 |
| `v25/run_checks.py` | 增加 M1 分发及参数；保留 M0 validator/集合/语义 | 与 M1 runner/commands 原子落地 |
| `v25/harness/common.py` | `source_identity` 增加关键字 `expected_format='v25-m0-source'`，仅允许明确的 M0/M1 名称；M1 caller显式传M1，默认及全部展开断言保持 | 已核实:229–235硬编码M0；格式参数不能由manifest自行放宽 |
| `v25/README.md` | 新增 M1 实际状态、命令、结果链接 | 验收前后分离 |
| conformance matrix | 新增 M1 合同→case→真实证据行 | 保留 M0 行与历史计数 |
| deviation ledger | 记录裁决、六目标实际结果、V1/V2/DEV-M0-5；保留旧状态历史 | 不添加第七运行时豁免 |
| 总设计／总计划 | 仅在 Oracle 批准具名澄清时日期化增补 | 验收前冻结；不在 receipt 后改规范 |

### 4.3 只读／保全文件

| 文件或路径 | 用途与限制 |
|---|---|
| `v24/**` | oracle、fixture、继承 gate；相对 B-M4 零修改 |
| `v15/provider/pricing.py` | pricing oracle，不修 |
| `v25/gate/{commands,scenarios,source_manifest,delta_rules,contract_inventory,real_entry_audit,toolchain,rust_deps}.json` | M0 历史／输入；新结果写 M1 工件 |
| `rust_probe_lock.txt` | probe 配方，不替代 workspace lock |
| `v25/vectors/v5/**`、旧版本向量 | 校验原 SHA，保留历史 |
| `normalize.py` | 保留 `python_repeat_delta_forbidden`、`broad_ignore_forbidden` |
| 原 `vectors/generate.py`、`test_baseline.py` | M0 合同，不重定义 31/27 等计数 |
| `network_guard.py`、`fixture.py`、`oracle.py` 等 | 原接口复用，优先不改 |
| 六语言 fixture 源码与 `recipes.json` | 复用；M1 特有输入另放新 fixture |
| `v24/ui/m4_source_manifest.json`、`run_m4_checks.py` | 不修改，不改 34 CHECKS |
| `audit_m5.py`、`test_audit_m5.py`、`resume-baseline.json`、`wi3-retained-manifest.json` | 明确不触碰；保全测试按现有真实路径冻结 |
| `AGENTS.md` | 不静默改真实入口或提交政策 |

---

## 5. 迁移风险与具名裁决

### 5.1 迁移策略

M1 不迁移数据库 schema，不修改 journal version，不把 ticket 写入持久化资格表，不接产品调用点。新 IPC 当前没有已发布消费者；目标 schema 的冻结必须明确区分 M0 调用面材料与未来协议。

Python↔Rust journal 互读在隔离 fixture 验证；新 executable 不构成旧 Python 可处理的批准项，不据此宣称已经具备 M3 回退能力。〔观察 E02、E03、E12〕

### 5.2 风险与退出条件

| 风险 | 处理与退出条件 |
|---|---|
| DEV-M0-5／V1／V2 被静默吸收 | 执行 M1-ADJ-01/02 修订与保全；可达性审计失败阻塞相关批准项 |
| V4 phase 语义冲突 | 按 §3.11 已裁轨迹；owner 证据不足不得按未执行结算 |
| PG API 无法证明 readiness | M1a 能力探针先行；不能以推测进入 dispatch |
| probe 与 workspace lock 不同 | 按闭包/feature/checksum 比较并冻结正式 lock |
| Decimal／浮点／时区兼容不足 | 完整字节向量与边界差分；36 例不能替代生产移植验收 |
| 缓存、Swift SDK、esbuild、OS guard 不可用 | UNVERIFIED/exit 2；不自动安装或联网 |
| Rust 类型安全被 IPC 绕过 | 编译失败与运行时 admission 两层验证 |
| 去重缓存／facts 生命周期错误 | epoch 内保留；重复消息不重执行；关闭时有限收尾 |
| no-I/O 或 token 修复改变恢复收敛 | M1 验证本地路径；M2 四格仍强制，不提前宣称通过 |
| 性能偏离 Python | 记录实际开销；无性能门槛，不以速度代替正确性 |
| 规模超过总计划估算 | 更新人力估算，不压 corpus 或减少语言 |
| M1 seam 被误写成 M2 已完成 | receipt 只列 M1；S/R、四格和接管保持后续状态 |

### 5.3 Oracle 裁决记录（2026-11-08）

2026-11-09：O1数值来源范围另由§9具名修订；本表为原日期裁决，不能用其负零限定覆盖后续PGNUM要求。

主裁两 lane 均完成；补裁仅针对 V4，L2 完成、L1 provider stream 提前结束。下表保留原选项和处置，具体实现合同已落在 §3；confidence 是工程判断，不是验收结果。

| 项目／裁决 ID | 最终选择与理由 | confidence／推翻或停步条件 |
|---|---|---|
| **O1／M1-ADJ-01** | A：具名 PG-text 修订 DEV-M1-1＋v6；拒绝改旧 v5 或双摘要匹配。PG 真值与 Python codec 分离。V1 两伪事件与版本异常在 v6 勘误，六规则不变。 | 高；旧批准项可达差异值或发现其他 PG 配对差异时，阻断相关项并具名迁移。见 §3.6。 |
| **O2／M1-ADJ-02** | C：独立 M1 manifests＋runner 分发；拒绝放宽原 M0 validator。精确 14 主 IDs，当前 19 继承＋当次 M4。 | 高；若旧文件集硬断言或 source API 不兼容，先补显式版本分支，不改旧语义。 |
| **O3／M1-ADJ-03** | A，额外差异按 C：比较外部包/version/source/checksum 与两 feature 图，正式 lock 另冻；不要求 probe lock 字节相等。完整 Decimal 兼容与同源 TZif。 | 中高；新增包、来源缺失或完整差分失败即停，不能联网或固定 +08 降级。 |
| **O4／M1-ADJ-04** | A+B+C：独立 compat、互斥 gate-fake/live-http、ticket-only finish 与完整目标 schema。没有 Python outcome 写口。 | 高；漏实际调用面或可绕过 owner 能力边界即 FAIL。 |
| **V4／M1-ADJ-PHASE-20261108** | 保留 prepare 内 started；Prepared EOF 由 owner 证明从未准入 execute，写普通 KnownNotSent failure finished（省略 no_io），原 token settle；SIGKILL 无内存证明则按 unknown／债务恢复。拒绝把仍存活且已证明未发送的 owner 一律当崩溃。 | 高；若存在绕过 admission 或无法串行判定竞争，禁止 failure 分支。补裁依据 worker.py:130、1159 和总设计 EOF 原意；不增加第七差异豁免。 |
| **V5／M1-ADJ-05** | 固定缓存 API/协议探针先行，测试侧独立事务见证；不使用 ROLLBACK NOTICE 证明此前 IDLE。产品仍两连接。 | 判断高、能力未验证；future 早于 ReadyForQuery、取消后状态未知、观察不一致，任一即停止 A4 与依赖链并具名调整。 |
| **O6／M1-ADJ-02** | A+C：M0 Result 体例＋独立执行 review，README/matrix/ledger 更新实际结果；不回填被哈希规范。 | 高；规范变更使候选 receipt 失效，重验。 |
| **O7／M1-ADJ-06** | A+B：M2 ports＋能力计数负例；不提前完整 worker_child、S/R、tape 或四格矩阵。 | 高；真实 IO 绕过端口则回 M1 修复。 |
| **O8／M1-ADJ-06** | B：六语言独立生命周期，三 native 实际 launcher＋真实 attestation；六语言同 run batch 留 M2，不能只填报告不执行。 | 高；绕过 launcher 或 planned_M1 占位即 FAIL。 |
| **N1／M1-ADJ-N1** | 真实transport截止＋未终止不放permit/锁；5s收尾宽限。保留原facts，无法join即非零退出留债，不凭空写finished。拒绝超时释放后仍让后台发送及新增HTTP子进程。 | 中高；ureq配置不能落实总期限即停C1具名调整；Fake不冒称live验收。 |
| **N2／M1-ADJ-N2** | 原请求Python canonical全字节身份；先登记后补默认；所有首份响应缓存，无LRU。M1 profile默认4096条/64MiB，按C＋最大响应帧预留，触限零执行并有界关闭。 | 高；数值/默认身份不一致、绕过预留或超限执行均FAIL。容量与5s是策略假设，须profile修订／重验后校准。 |
| **O5 Git 路由（非 Oracle 授权）** | 本轮计划 only。未来沿用 AGENTS 的整里程碑提交与推送纪律，M0 不 push 例外不延伸。执行前核实分支/upstream及明确的集成目标；当前工作树不授权切换、修改或推送 main。 | 操作前置，不是工程开放选项；若既有授权无法唯一确定隔离分支的集成路由，停在该 Git 操作并向用户澄清，不默认免 push 或擅自 push main。 |
| **排期假设** | 42–60 人日，逐行相加；不采纳无任务依据的 95–120，也纠正 45–65 算术错误。 | 假设而非承诺；A4/codec/完整pricing探针后用实际工量校准，不缩减验收范围。 |

### 5.4 尚需执行证据的前置

2026-11-09：数值前置扩为完整PGNUM reference/来源证据，顺序按§9及完整裁决§8；以下原负零审计不是充分条件。

没有待用户选择的工程方案。以下不是开放选项，必须执行后作出 PASS 或停步：负零批准可达性审计；tokio-postgres readiness 证明；离线依赖／TZif 来源与完整兼容性；32 operation 对实际调用面的逐参数核对。Git 集成路由只在未来收口操作前解决，不阻塞本轮计划或独立实现。

---

## 6. 执行索引、验证与收口

### 6.1 依赖图

续裁M1-ADJ-ANCHOR-RECOVERY-20261109：当前锚点保全是整体P0/A1必要条件；缺receipt不全局禁止独立临时探针/reference。不得修改原M0锚点或把恢复批次当完整P0放行。

2026-11-09修订：图中P包含§9的隔离临时raw-driver探针和Python/reference validator；它们不依赖正式A1/A2/A4/B3。P0仅允许已批准依赖的离线临时构建，独立冻结source/lock/build身份；正式产品依赖图保持如下。

```mermaid
flowchart TD
    P[合同裁决与输入核对] --> A1[workspace与正式lock]
    A1 --> A2[types与三codec]
    A2 --> A3[journal]
    A2 --> A4[DB与clock]
    A2 --> B1[descriptor/schema/result/render/page]
    B1 --> B2[registry/wire/process/launcher]
    A3 --> C1[provider/history/pricing]
    A4 --> C2[共享worker spine]
    B2 --> C1
    C1 --> C2
    C2 --> C3[single/fair与六delta]
    C3 --> C4[supervisor/IPC/ticket/compat]
    C4 --> G[完整M1与继承验收]
```

### 6.2 工作分解

2026-11-09补充：P0行的Key files/Done when还必须包含完整裁决§7/8的PGNUM规范、探针资源及reference corpus/validator/负控；产品Rust全corpus重放分别归A2、A4、B3。旧排期不含本修订新增工作量，须在探针后另行估算，不能当已更新承诺。

Size 为规划人日，不是已发生投入；不以自动运行墙钟换算人工。下表工作项逐行相加为 **42–60 人日**（排期假设，非验收事实），比总计划 4–8 人周更保守，来源是 M0 后已明确的合同、进程、时区与 gate 工作量；不得靠缩减 corpus 抹平差额。〔推断，依据 E01、E03、E04〕

| 工作项 | Goal | Done when：可证伪 | Key files | Dependencies | Size |
|---|---|---|---|---|---:|
| **P0 合同冻结** | 将已裁 O1–O8 落入目标合同，核对 V1–V5 | 32项schema、可达性审计、v6补充期望与失败断言冻结；技术未证不伪装通过 | 本计划、M1 inventory/vector schema | 无；只读核对现有锚点 | 2–3 |
| **A1 workspace/lock** | 两 crate、stable、离线正式 lock | 工具链非 nightly；正式 lock 与 probe 按批准口径比较；缺包不能联网 | Cargo 文件、m1_build | P0/O3/O4 | 1–2 |
| **A2 types/codec** | 类型与三编码 | 全部适用 byte vectors；数值/Unicode/depth 负例；20 stats 字段无遗漏 | types.rs、canonical.rs、contracts | A1/O1 | 3–4 |
| **A3 journal** | 原文件互操作与 poison | py/rs 互读、锁竞争、尾行/内部坏行、write/fsync/read-back 故障；poison 后零 IO | journal.rs、contracts | A2/V1 | 3–4 |
| **A4 DB/clock** | 两 LOGIN、短事务、可信 lease | 九 reader、R15、readiness、COMMIT/ROLLBACK→IDLE；墙钟/RTT/重启/token 负例 | db.rs、clock.rs、sql_boundary | A2/V5 | 3–4 |
| **B1 纯工具合同** | descriptor/schema/result/page/render | 冻结子集、字节预算、稳定 reason/path、golden digest 全部核对 | 五合同模块、contracts | A2 | 3–4 |
| **B2 wire/process** | v1/v2 分离与有限进程 | 超限、stdin 不读、后代持 pipe、signal、异常退出全分类；无无限 wait | line_json.rs、process_io.rs、languages | A2/B1 | 3–4 |
| **B3 registry/launcher** | 真实六语言批准与执行链 | runtime/artifact 变更零 spawn；三 native 真 launcher；六孤立目录完整生命周期 | registry、launcher、attestation、languages | B1/B2/O8 | 3–4 |
| **C1 provider/history/pricing** | 完整 adapter 合同与 Fake | 请求/下一请求 bytes、异常分段、完整 pricing；gate 无 live 可达路径 | provider.rs、resources、contracts | A3/B3/O3/O4 | 4–6 |
| **C2 共享 spine** | 单套 claim/prepare/execute/finish/reconcile/recover | 原 token、durable 顺序、recover report、owner 隔离和六规则路径通过 | dispatch/worker/plugins | A3/A4/B3/C1 | 5–7 |
| **C3 两调度器** | 保留策略、共用执行 | 104/3168×三 seed、分页/配额/claim guard/stats/stop_reason 全量 | scheduler.rs、pump | C2 | 3–5 |
| **C4 owner/IPC/ticket** | 有限生命周期与私有协议 | 全状态、重复/异内容、EOF、busy、secret/fd；Prepared 冲突已解决 | supervisor/ipc/ui_control/main | C2/C3/O4 | 4–6 |
| **C5 compat/capabilities** | 外形兼容、零 Python outcome 写口 | 门面独立运行；raw write 固定拒绝；compile-fail 正负控；无产品接线 | compat、compile_fail、pump | C4 | 2–3 |
| **G 完整验收收口** | 新身份、14 主命令、19继承与当次M4 | 精确集合全 exit0、源码稳定、无未验证/skip；真实 receipt 与 doc-sync | runner/manifests/tests/reviews | 全部 | 3–4 |

A/B/C 可按依赖开展局部开发测试，但不拆 milestone commit。A4 的一般固定版本 API/ReadyForQuery 能力探针在 A1 工具链确认后立即开展（PGNUM raw来源的P0隔离探针例外见§9；不提前正式HostDb），不等待 A2/A3 全量移植；A4 正式 HostDb 实现仍依赖 A2。探针未通过不得开始 DB/dispatch 依赖链，以免将 driver 可行性风险拖到 C2。

### 6.3 必须原子落地的组合

1. **M1 manifests、validator、runner 分发和 completeness 测试**：同步启用，不能先让 `--milestone M1` 接受空集合。
2. **正式 Cargo.lock、features、toolchain、build identity**：同步冻结。
3. **DEV-M0-5／V1/V2 修订与补充向量**：同次生效，不先删旧断言。
4. **ticket schema、Rust IPC 与 Python compat**：同次更新；不能出现 Python 传 outcome、Rust 已按 ticket 接受的中间合同。
5. **source manifest 与展开／导入检查**：同时覆盖实际闭包，不能先出漏 Rust 的 receipt。
6. **attestation schema 与实际 launcher 验证**：同时切到 M1 真值，不接受 `planned_M1` 兼容分支。

### 6.4 未来验证命令

以下接口当前未实施。本轮不运行。

前置环境必须使用已存在的 stable 1.96.0、隔离 `CARGO_HOME`、明确的 esbuild 和私有 target/evidence 目录。先核实工具存在，避免 rustup 自动安装。`UV_OFFLINE=1`、`UV_NO_SYNC=1`、`UV_NO_ENV_FILE=1`、`PYTHONDONTWRITEBYTECODE=1`；验收进程实际受 OS guard。

```bash
cargo +1.96.0 fmt \
  --manifest-path v25/rust/Cargo.toml --all -- --check

cargo +1.96.0 clippy \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --all-targets --no-default-features --features gate-fake \
  --locked --offline -- -D warnings

cargo +1.96.0 build \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --bins --no-default-features --features gate-fake \
  --locked --offline

cargo +1.96.0 test \
  --manifest-path v25/rust/Cargo.toml \
  --workspace --no-default-features --features gate-fake \
  --locked --offline
```

fmt 不解析依赖，不添加其不支持的 `--locked/--offline` 参数；仍在离线环境和 guard 下运行。

live-http 仅编译检查：

```bash
cargo +1.96.0 check \
  --manifest-path v25/rust/Cargo.toml \
  -p pg-agent-pump --bin pg-agent-pump \
  --no-default-features --features live-http \
  --locked --offline
```

禁止以 live feature 运行测试或真实入口。

```bash
uv run python v25/vectors/generate_m1.py --check

uv run python v25/tests/test_contracts.py \
  --seeds 0,1,25 --evidence-dir <fresh-private-directory>

uv run python v25/tests/test_pump.py \
  --seeds 0,1,25 --evidence-dir <fresh-private-directory>

uv run python v25/tests/test_sql_boundary.py \
  --seeds 0,1,25 --evidence-dir <fresh-private-directory>

uv run python v25/tests/test_languages.py \
  --seeds 0,1,25 --esbuild <absolute-esbuild> \
  --evidence-dir <fresh-private-directory>

uv run python v25/tests/test_m1_gate_contract.py
uv run python v25/tests/test_m1_evidence_preserved.py
uv run python v25/tests/test_baseline.py

uv run python v25/run_checks.py --milestone M1 \
  --prepared-cargo-home <absolute-prepared-cargo-home> \
  --esbuild <absolute-esbuild> \
  --log-dir <fresh-private-directory>
```

所有 evidence placeholders 使用不同的新目录；仓库内仅允许 `prompt-exports/`，0700/0600、O_EXCL。

### 6.5 当次完整继承回归

M1 runner 必须实际串行执行以下 19 条，不用历史 M0 或准备轮次拼接。前十一条保持原 closeout 顺序，M4 内部 34 条保持原集合。〔观察 E10、E19〕

```bash
uv run python v24/load.py
uv run python v24/s1/setup_db.py --self-check
uv run python v24/s1/test_ddl.py
uv run python v24/s1/test_g1.py
uv run python v24/s2/test_g3a.py
uv run python v24/s3/test_g2.py
uv run python v24/s4/test_g2b.py
uv run python v24/s5/test_g4.py
uv run python v24/s6/test_g5.py
uv run python v24/s8/test_g7.py
uv run python v24/s7/test_g6.py
uv run python v24/s9/test_g8.py
uv run python v24/s10/test_g9.py
uv run python v24/s11/test_g10.py
uv run python v24/s11/test_node.py --node
uv run python -m v24.host.plugin_smoke --multilingual-smoke
uv run python v24/s12/test_g11.py
uv run python v24/host/test_worker_phases.py
uv run python v24/ui/run_m4_checks.py --log-dir <fresh-private-directory>
```

继续复用私有 PGDATA 引导和串行 fixture 所有权；不使用共享 `.pgdata`，不修改继承脚本来适配 Rust。

### 6.6 冻结证明、卫生与保全

未来完整验收和提交前执行：

```bash
git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 -- v24

git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 \
  -- v24/sql v24/load.py v24/host/deepseek.py

git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 \
  -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 v24/s6 \
     v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12

git status --porcelain -- v24
git ls-files --others --exclude-standard -- v24
git diff --check
```

额外检查：

- 保护文件 before/after SHA，包括明确不碰的 M5 工件。
- v5、原 M0 manifests、probe lock 与冻结内容相同。
- 无原始证据、缓存、binary、target、密钥或未声明资源进入提交清单。
- 新增/消失文件、symlink、重复命中、大小写冲突均检出。
- M1 source/build before=after，子进程实际导入来源在闭包内。

M0 的 `test ! -e v25/rust` 是历史阶段断言。M1 实施后它**应失败**，不能继续当 M1 成功条件；改为核实两个预期 crate 存在，并验证无未登记成员。当前只计划轮次仍不创建该目录。〔观察 E19；推断〕

### 6.7 整个 M1 Done when

只有以下条件全部满足，M1 技术验收才为 PASS：

- Oracle 裁决、DEV-M0-5、V1/V2/V4/V5 已解决并冻结。
- 三 codec、journal、provider/history/pricing 和工具合同通过完整适用向量。
- 两连接 LOGIN/SQL/事务/IDLE/clock 证明通过。
- single/fair 共享 spine；104/3,168×三 seed、stats、busy 和六修复通过。
- 六语言实际 Rust 执行链、三 launcher、进程边界、环境/fd/秘密与 OS guard 通过。
- IPC/ticket/compat、compile-fail 正负控通过；Python outcome 无写口。
- 14 主命令精确集合、19 继承命令和当次 M4 34 条全部 exit 0。
- 无 skip、缺证据、未批准差异、source/build 漂移或 UNVERIFIED。
- `v24/**` 零修改，产品缺省 Python，无现有 UI 接线。
- receipt 可复核，README/matrix/ledger/Result 与真实结果一致。

这些条件不代表 M2 go，不代表四格崩溃互操作或 M3 接管通过。

### 6.8 收口与提交

本轮不暂存、不提交、不推送。

未来整 M1 全部通过后：

1. 冻结技术输入，生成完整 receipt。
2. 在 manifest 外更新 README、matrix、ledger 和执行记录的 Result。
3. 不在 receipt 后修改被哈希规范；若必须改，旧候选 receipt 失效并重验。
4. SQL_LOAD_ORDER 记 **N/A：无新增 SQL**。
5. 复查工作区归属、冻结证明、保全与秘密检查。
6. 按文件清单逐路径暂存，检查 staged diff。
7. 创建一个 `v25: <祈使句摘要>` milestone commit。
8. 按 §5.3 O5 核实 Git 集成目标并执行既有适用授权；路由无法唯一确定时停在该操作，不能擅自 push main，也不能把 M0 不 push 例外延伸为 M1 豁免。

逐路径清单从本计划文件表和实际受控差异生成，例如：

```text
v25/rust/Cargo.toml
v25/rust/Cargo.lock
v25/rust/rust-toolchain.toml
v25/rust/crates/pump/Cargo.toml
v25/rust/crates/pump/src/<逐个核实文件>
v25/rust/crates/backend-launcher/<逐个核实文件>
v25/compat/<逐个核实文件>
v25/harness/<逐个核实M1文件>
v25/tests/<逐个核实M1文件>
v25/gate/<逐个核实M1文件>
v25/vectors/<逐个核实补充文件>
docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md
<实际收尾文档>
```

不使用 `git add -A`、`git add .`、`--no-verify`、amend、force 或 `reset --hard`。hook 失败修根因；push 被拒先 fetch 查看差异，安全合并不了再由协调者处理。M0 的不 push 授权不自动延伸到 M1。〔观察 E18、E19〕

### 6.9 当前状态（规范冻结后不回填此表）

| 项目 | 本计划编制时状态 |
|---|---|
| M0 | 历史记录已验收；引用原 receipt |
| M1 实现 | UNVERIFIED，未实施 |
| M1 隔离验收 | UNVERIFIED，未运行 |
| M2 go/no-go | UNVERIFIED，未运行 |
| M3 接管 | UNVERIFIED，未实施 |
| 本轮代码／gate／Git 操作 | 无 |
| Oracle 裁决 | 主裁2/2、N1/N2补裁2/2完成；V4补裁L2完成、L1失败；采纳及拒绝见 §5.3、§7 |
| SQL_LOAD_ORDER | N/A |
| 产品缺省 | Python |

## 7. 证据核对、裁决对账与保真清单

**Oracle reconciliation**：Context Builder 两条 lane 均完成：L1 `claude-opus-5-5`，L2 `gpt-6.1-sol-xhigh`。下表是协调者对初稿主张的处置；accepted 表示采纳到计划，不表示实现或测试已通过。只有精确重复主张合并；原始导出在设计审查及最终保真核对前保留。

| 主张／覆盖项 | 来源 | 证据与处置理由 | disposition |
|---|---|---|---|
| M1为两crate独立Rust实现；旧Python冻结；产品接线留M3 | L1/L2 | 总设计§3.1–3.5、总计划§3.2/§4；§1保留全部边界 | accepted |
| M0完整身份、27+19/34、容量与失败证据 | L1/L2 | baseline最终Result；§2.1逐值保存，旧receipt不改写 | accepted |
| M0 source规则没有覆盖任何未来compat Python | L1 | `source_manifest.json:8`已有v25/**/*.py；纠正为未含Rust/Cargo/资源且compat不在历史已验收集合 | rejected |
| RoundStats为18字段 | L1 | `worker.py:47`实际20字段；§3.3逐名保存，不能按误数删字段 | rejected |
| journal合成向量accepted事件与真实六事件不符 | L1/L2 | 实读records.json与journal.py:143/174，§2.5 V1；另版修正不扩writer闭集 | accepted |
| IPC v5是现状材料，不能作为完整目标/开放Python outcome | L1/L2 | 实读host_control.json及设计§3.1.2；§3.11独立目标schema | accepted |
| 负零以真实PG为准且需适用域/批准可达性审计 | L1/L2 | 实读pg_jsonb_pairs与DEV-M0-5；不能只凭strict J假定不可达，交O1 | accepted |
| 三codec、Python float repr、宽历史读取、深度释放必须分别验证 | L1/L2 | canonical.py与journal.py:143/174；§3.6、CANON/JOURNAL families保留 | accepted |
| DB两LOGIN/五设置、短事务、R15、clock/IDLE与无旁路 | L1/L2 | db.py、M0 W7/R15；§3.5/SQL families保留 | accepted |
| 用ROLLBACK NOTICE 25P01作为默认IDLE证明 | L1 | 它可能先改变状态，不足以独立证明此前状态；不采用为默认，先做API/协议探针 | rejected |
| 六delta目标、三算子/取整、trace载荷哈希、零broad-ignore | L1/L2 | rules、worker/db精确分支、normalize.py:523/549；§3.10保留 | accepted |
| 每条Rust目标期望在M0已逐场景展开完毕 | L1/L2的风险提示 | expected_rust是约束而非全轨迹；实现前补独立目标表，原rules不改 | accepted |
| registry/snapshot五字段、argv[1]、runtime/制品核验、六语言与真实launcher | L1/L2 | 设计§3.5、registry.py；§3.7与LANG全部families保留 | accepted |
| launcher额外env传期望SHA并二次实现校验 | L1 | pump紧前核验+最小exec launcher满足同一受信合同/变更零spawn验证，无需新增配置通道或第二批准器 | rejected |
| launcher无条件拒绝所有symlink | L1 | 设计要求resolve后的containment/regular；不得擅自收紧旧有效路径。按批准解析规则验证，逃逸/变化拒绝 | rejected |
| process完整deadline、整组kill、直接child reap、fd/env、OS正负控 | L1/L2 | process_io.py、network_guard、DEV-M0-11；§3.7/§3.14保留且不声称wait所有后代 | accepted |
| provider/history/pricing完整移植，36 Decimal例不是完成证明 | L1/L2 | deepseek.py、pricing.py、M0报告；§3.8保存原bytes/下一请求、Decimal/时区边界 | accepted |
| gate-fake/live-http互斥，live只编译；符号扫描可独自证明不可达 | L1/L2 | 接受feature/依赖图/真实OS观测组合；符号扫描仅辅助，不能单独证明安全 | accepted |
| Prepared/started/no-I/O有规范冲突须明确轨迹 | L2 | 总设计§3.1.2/§3.3.3；O4必须给出正常与EOF/重启轨迹 | accepted |
| 共享spine、single/fair原策略、104/3168、busy/permit、ticket/EOF/去重 | L1/L2 | worker/设计；§3.3/3.4/3.10/3.11与全部PUMP families保留 | accepted |
| compat独立合同/UiControl，M2 operation-first与能力负例 | L1/L2 | 总计划§4.2、设计§3.6.1；§3.9/3.11，不提前实现完整shadow/2×2 | accepted |
| M1独立manifest/runner/v6/attestation，14主命令与receipt | L1/L2 | run_checks.py实际M0闭集；§3.14及逐文件表，待O2冻结 | accepted |
| M0函数体必须保持字节不变、整个M0 aggregate保持原值 | L1 | runner需新增分发且宽glob见新文件；保留行为与历史工件，不要求新树等于旧aggregate | rejected |
| workspace lock必须逐字节等于probe lock | L1的任务措辞／probe历史断言 | 根包身份必异，§3.14按外部package/checksum/feature图比较，交O3 | rejected |
| M0的test ! -e v25/rust继续作M1成功条件／Rust不能引用任何v24路径 | L1 | M1必建Rust且需消费oracle向量；改验两个成员、完整源码/资源身份及v24零diff | rejected |
| 四主脚本全部具名负例、compile-fail正控、完整19+当次34、保全/秘密 | L1/L2 | §3.13/§6.4–6.7保留；M0 retained纯合同检查纳入M1-PRESERVATION | accepted |
| Result写回已哈希计划 | L1部分措辞 | 会造成receipt漂移；规范冻结，实际结果只写manifest外review/README/matrix/ledger | rejected |
| 95–120人日 vs 42–60人日已成承诺／M0实际投入19–23人日 | L1/L2 | 都是估算，M0明确不以运行墙钟折算人天；逐行核算42–60，纠正45–65，§6.2仅作排期假设，探针后校准 | rejected |
| push适用M0例外可直接延续 | L1/L2均提示未定 | M0 R8限定M0；本轮只计划；未来执行遵守AGENTS与届时明确分支授权，不从Oracle获得权限 | rejected |

**具名裁决对账（主裁两 lane 完成；V4 补裁 L2 完成，L1 provider stream 提前结束，未作为赞成票）：**

| 裁决主张 | 来源 | 核实证据／处置 | disposition |
|---|---|---|---|
| v5保全、PG/Python codec分离、旧批准项差异阻断、v6勘误 | 主裁L1/L2 | canonical/journal源码、DEV-M0-5、双侧向量；§3.6/5.3 | accepted |
| 因strict parser拒float即可证明全部批准入口不可达 | 主裁L1的局部观察可能被泛化 | 直接dict/schema/legacy路径仍须审计；不预断审计结果、不一律扩大拒绝域 | rejected |
| 独立M1身份/14 IDs/规范与Result分离、M0 aggregate自然变化 | 主裁L1/L2 | runner固定M0集合、宽glob；§3.14/6.8 | accepted |
| 外包/checksum/features比较、正式lock另冻、新包需另行受控预取 | 主裁L1/L2 | probe根包不同；本轮无依赖预取授权；§3.14 | accepted |
| Decimal28/HalfEven、quantize HalfUp、完整pricing/next-request验证 | 主裁L1/L2 | pricing.py:31/84–94，deepseek历史链；§3.8 | accepted |
| 同源版本化TZif，含历史transition/footer、来源/SHA/许可，缺失停步 | 主裁L1/L2 | pricing.py使用ZoneInfo而非固定偏移；§3.8 | accepted |
| prepare保持started，三十二IPC闭集、owner facts、ticket-only、互斥features | 主裁L1/L2 | worker.py:1159及总设计；§3.9/3.11 | accepted |
| Prepared EOF只能无finished等待重启unknown | 主裁L1 | owner仍存活且证明未准入execute时不等同SIGKILL；总设计EOF要求已知未执行收尾 | rejected |
| Prepared EOF有证明则普通KnownNotSent finished、省略no_io，原token settle；SIGKILL无证明走债务 | 主裁L2、补裁L2 | worker.py:130/1159、D-ERROR、总设计EOF；补裁L1失败，不宣称两lane一致 | accepted |
| readiness先缓存源码/协议+独立测试见证；取消/错状态停链；不增产品连接 | 主裁L1/L2 | db.py、候选依赖只证离线；§3.5，能力仍UNVERIFIED | accepted |
| M2 ports/能力计数负例；完整S/R、worker_child/四格/batch留M2 | 主裁L1/L2 | 总设计§3.6；§3.9/6.7 | accepted |
| 六语言真实生命周期，三native实际launcher及非占位attestation | 主裁L1/L2 | 当前attestation planned_M1不能证明目标；§3.7/3.13 | accepted |
| 45–65算术 | 主裁L2沿用整合稿；主裁L1纠正 | 独立逐行求和42–60；仅假设，§6.2 | rejected |
| Oracle能延伸M0不push或授予main操作 | 两lane均否认 | AGENTS与本轮计划only；§5.3 O5 | rejected |

**Phase6 后两项补裁对账（L1/L2 均完成）：**

| 主张 | 来源 | 证据与处置 | disposition |
|---|---|---|---|
| ExecutionInput捕获timeout/epoch/ticket，execute起总deadline，真实transport限时，未终止不放资格；5s宽限 | N1 L1/L2 | deepseek.py:168/422及owner唯一资格；§3.8/5.3。5s为策略假设，未证ureq能力即停 | accepted |
| 无completion时先造timer-unknown finished再等线程 | N1 L2 | 原facts与任务尚活跃的证据边界未闭合；采N1 L1的fail-stop留债，只有真实transport completion才finish；不把计时器充作完成事实 | rejected |
| D+J仍无法join则非零exit、OS释放锁，started无finished恢复债务；迟到不二次提交 | N1 L1/L2 | 有界关闭和无第二IO要求；§3.8/3.13 | accepted |
| 正常关闭先释放flock再关两连接 | N1 L1 | 采L2的join→durable→关两连接→最后放锁，缩小双owner窗口 | rejected |
| IPC使用验证后的原四字段Python canonical，登记后补默认；数值/Unicode语义明确 | N2 L1/L2 | journal canonical宽域既有向量；§3.11，不能套J | accepted |
| 只存request摘要、不保留C | N2 L1 | 采L2全字节相等，完整C计入预算，避免把摘要当精确内容判同 | rejected |
| 4096/64MiB默认、全响应预留、reader/error首份缓存、无LRU、触限零执行后关闭 | N2 L1/L2 | 有界内存及重复执行约束；§3.11。采用包含C的完整预留，不声称RSS上限；M1 profile固定、调整需修订 | accepted |
| journal_snapshot一律压至1MiB页 | N2 L1 | 缺历史单记录域依据；采16MiB整帧预算分页，保留合法较大单记录，超限稳定错误 | rejected |
| schema/帧失败未准入即关闭；输出背压停读无无界队列；容量错误不缓存 | N2 L1/L2 | schema/生命周期关闭合同；§3.11，与已准入执行错误缓存区分 | accepted |
| core11函数、UiControl十函数/十二模板分开，32IPC不变 | N2 L1/L2补充 | db.py与UI源码；§3.11/3.13 | accepted |

### 7.1 Phase6 审查落实记录

审查报告：[v25-m1-plan-critique-2026-11-08.md](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-m1-plan-critique-2026-11-08.md:1)。它固定审查前计划SHA `79aa87f8ba6c5b5219856ee38969a6454cf9cf6464771e4ee32b6ce9dccf2bb4` 和完整原导出SHA `2c7331a17e00fd271a409c336dfb89948649464b5cbdd6bc17445618ba01c5bb`。报告完整落盘后结束其会话，未启动二次审查。

| 发现 | 核实及最终补丁 |
|---|---|
| #1 P0 binary/build身份断链 | §3.14/6.4恢复普通cargo build；保留14 IDs，M1-RUST末点冻结两个binary，此前pending、此后不可漂移；scratch检查不覆盖candidate |
| #2 P0十五RPC误作十五模板 | §3.11/3.13明确十五调用点、十二生产模板、十verb；32operation不变 |
| #3 P1 lease/工具名被泛化 | 对照worker.py:1092/deepseek.py:124/203/363；§3.8保留claim公式、各admission算子、sanitizer/三映射/collision及测试 |
| #4 P1 journal创建/恢复索引 | 对照journal.py:76/121/273；§3.6恢复mode、创建双fsync、blank错误、三索引首现/排除集；增加OPEN/RECOVERY-INDEX families |
| #5 P1 deadline/late facts | 新material决策送N1补裁，按§3.8明确定时、join、迟到及退出持锁边界；不是只取消wait |
| #6 P1 IPC身份/cache | 新material决策送N2补裁，按§3.11确定全字节、默认值、预留/首份/背压/容量关闭；增加压力与数值负例 |
| #7 P1 SQL/R15弱化 | 对照db.py:30–57及R15；§3.13分core精确11与UI闭集，补service九reader EXECUTE正控和路由/越权负例 |
| #8 P2保真三补丁 | §3.7/3.11/3.13补TOOL-INLINE-QUEUEING、固定process-group API技术探针、owner-exec权限和bootstrap秘密包装/关闭；不恢复已拒symlink禁令，不加zeroize |

### 7.2 最终保真核对

2026-11-08 已逐项走完以下覆盖账本，并按Phase6核实项回查导出：支持的事实、设计、边界、顺序和验证均已保留或按上表具名纠正，未以摘要替代详细规格。文件链接、符号锚点、14命令集合、19继承清单、Markdown围栏与空白已检查；本轮未执行实现gate。临时原导出在本检查后删除，其SHA与生成区间仍由审查报告保留，可追溯性不依赖把原始prompt/file dump留进计划。

覆盖账本：§1目标/非目标；§2身份/链路/资产/runner/输入冲突/容量；§3.2–3.4模块/全部类型/20字段/并发；§3.5 SQL/九reader/事务/clock；§3.6三codec/float/宽读取/六事件/durability；§3.7 snapshot/制品/launcher/wire/进程/attestation；§3.8 provider/history/Decimal/时区；§3.9 features/ports/能力计数；§3.10选择/spine/六delta；§3.11 bootstrap/32操作/去重/ticket/compat；§3.12中断/poison/缺前置；§3.13全部family与负例；§3.14 manifests/14命令/guard/receipt；§4逐文件新建/扩展/保全；§5风险/回退边界；§6依赖/工作项/原子组合/命令/19继承/冻结/收口/Result。L1额外的浮点差分、reader数值/CR quirks、工具inline排队、能力编译正控、M0保留纯合同检查已明确保留；notice探针、额外launcher通道、错误字段计数和不成立的字节相等要求按上表修正。

## 8. 引用与证据索引

以下链接标签保留仓库相对路径；起始行用于定位所给冻结证据。

- **E01 — 本计划证据归纳**：[docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1)，§2 当前状态与 §5.3 裁决；它是归纳索引，不能作为独立代码证据。
- **E02 — 总设计合同**：[docs/designs/v25-rust-control-pump-2026-11-06.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/designs/v25-rust-control-pump-2026-11-06.md:1)，§3.1–§3.5；M2/M3 边界见 §3.6–§3.7。
- **E03 — 总计划 M1／文件表／收口**：[docs/plans/v25-rust-control-pump-2026-11-06.md:128](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-rust-control-pump-2026-11-06.md:128)，§3.2、§4、§5。
- **E04 — M0 最终身份与容量**：[docs/reviews/v25-rust-control-pump-baseline-2026-11-07.md:116](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-rust-control-pump-baseline-2026-11-07.md:116)，最终 Result；Capacity measurement 同文。
- **E05 — 六 delta／DEV-M0-5／环境边界**：[docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:7](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:7)、[同文:17](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:17)。
- **E06 — codec 与 journal**：[v24/host/canonical.py:79](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/canonical.py:79)、[canonical.py:124](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/canonical.py:124)、[journal.py:26](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/journal.py:26)、[journal.py:64](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/journal.py:64)、[journal.py:174](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/journal.py:174)。
- **E07 — worker 类型、执行与 lease**：[v24/host/worker.py:47](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:47)、[worker.py:81](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:81)、[worker.py:107](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:107)、[worker.py:883](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:883)、[worker.py:1491](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:1491)、[worker.py:1513](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/worker.py:1513)。
- **E08 — DB 合同**：[v24/host/db.py:23](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:23)、[db.py:88](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:88)、[db.py:123](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:123)、[db.py:174](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:174)、[db.py:218](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:218)、[db.py:259](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/db.py:259)。
- **E09 — M0 runner 与 source 规则**：[v25/run_checks.py:30](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/run_checks.py:30)、[run_checks.py:38](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/run_checks.py:38)、[run_checks.py:269](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/run_checks.py:269)、[v25/gate/source_manifest.json:5](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/source_manifest.json:5)。
- **E10 — 命令与六规则**：[v25/gate/commands.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/commands.json:1)、[v25/gate/delta_rules.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/delta_rules.json:1)。
- **E11 — 冻结向量与负零真值**：[v25/vectors/v5/index.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v5/index.json:1)、[journal/records.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v5/journal/records.json:1)、[canonical/pg_jsonb_pairs.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v5/canonical/pg_jsonb_pairs.json:1)、[v25/harness/pg_canonical.py:21](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/pg_canonical.py:21)。
- **E12 — IPC 现状材料**：[v25/vectors/v5/ipc/host_control.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/vectors/v5/ipc/host_control.json:1)。
- **E22 — UI 结构化调用面**：[v24/ui/control.py:96](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/ui/control.py:96)、[control.py:170](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/ui/control.py:170)、[control.py:261](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/ui/control.py:261)、[control.py:300](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/ui/control.py:300)；15处裸RPC清单：[v25/gate/call_surface_v4.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/call_surface_v4.json:1)。
- **E13 — Rust 工具链与 probe 闭包**：[v25/gate/rust_deps.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/rust_deps.json:1)、[rust_deps.json:1273](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/rust_deps.json:1273)、[v25/gate/toolchain.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/toolchain.json:1)；probe lock 路径为 `v25/gate/rust_probe_lock.txt`。
- **E14 — provider 与 pricing**：[v24/host/deepseek.py:203](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/deepseek.py:203)、[deepseek.py:211](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/deepseek.py:211)、[deepseek.py:416](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/deepseek.py:416)、[deepseek.py:436](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/deepseek.py:436)、[v15/provider/pricing.py:31](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v15/provider/pricing.py:31)、[pricing.py:54](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v15/provider/pricing.py:54)、[pricing.py:94](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v15/provider/pricing.py:94)。
- **E15 — plugin、registry、wire、process**：[v24/host/registry.py:49](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/registry.py:49)、[registry.py:378](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/registry.py:378)、[plugins.py:137](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/plugins.py:137)、[line_json.py:112](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/line_json.py:112)、[line_json.py:164](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/line_json.py:164)、[process_io.py:89](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v24/host/process_io.py:89)。
- **E16 — artifact 与语言配方**：[v25/gate/artifact_attestation.schema.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/artifact_attestation.schema.json:1)、[v25/tests/fixtures/backends/recipes.json:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/tests/fixtures/backends/recipes.json:1)。
- **E23 — source格式与M0保留检查**：[v25/harness/common.py:229](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/common.py:229)、[v25/tests/test_baseline.py:228](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/tests/test_baseline.py:228)、[test_baseline.py:344](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/tests/test_baseline.py:344)。
- **E17 — OS guard**：[v25/harness/network_guard.py:26](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/network_guard.py:26)、[network_guard.py:42](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/network_guard.py:42)。
- **E18 — 仓库操作纪律**：[AGENTS.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/AGENTS.md:1)，里程碑提交、测试、真实入口、证据与推送条款。
- **E19 — M0 冻结合同**：[docs/plans/v25-m0-baseline-2026-11-07.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-m0-baseline-2026-11-07.md:1)、[同文:285](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-m0-baseline-2026-11-07.md:285)、[同文:529](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-m0-baseline-2026-11-07.md:529)、[同文:707](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/plans/v25-m0-baseline-2026-11-07.md:707)；§2.4/§2.5、R6–R15、manifest、工作项与验收合同。
- **E20 — 真实入口冲突**：[v25/gate/real_entry_audit.json:8](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/gate/real_entry_audit.json:8)。
- **E21 — normalizer 不可放宽边界**：[v25/harness/normalize.py:523](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/normalize.py:523)、[normalize.py:549](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/harness/normalize.py:549)。
- **结果工件格式**：[docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md:1)、[v25/README.md:1](/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/v25/README.md:1)。
- **未入选但必须按真实文件核对**：`v25/gate/call_surface_v4.json`、`scenarios.json`、`contract_inventory.json`、六语言 fixture、完整大向量和 M0 最终审查记录；不假定缺失，不重新做广泛探索。

## 9. 2026-11-09 日期化数值身份修订（M1-ADJ-PGNUM-20261109）

本节与[完整具名裁决](../reviews/v25-m1-pgnum-adjudication-2026-11-09.md)共同构成未来M1规范输入，须登记进 `source_manifest_m1.json`；调查记录另见[PG身份调查](../analysis/v25-m1-p0-pg-identity-investigation-2026-11-09.md)。Oracle 2 lane中L2完成、L1 stream失败，未宣称两lane一致。

**替代范围。** DEV-M1-1从§3.6仅负零扩为PG18.4 numeric来源、精度、指数展开和display scale。PG exact从实际来源token保真，不先转float；Python canonical仍按旧整数/binary64语义，J仍strict。Python内存输入先生成已验证Python bytes再解释为PG十进制；原PG返回则保留原token，独立产生旧reader语义视图。`1.2300`与经Python转换后的`1.23`来源不同，不做Decimal normalize、JSONB数值相等或跨codec精确数替换。

**DB技术前置。** 在原tokio-postgres结果列的FromSql边界捕获同次raw JSONB snapshot，核实wire version并提取精确descriptor bytes；其与fixture独立descriptor::text相等必须实测。不新增SQL/RPC/第三产品连接/未经批准依赖。缓存源码仅证明扩展点存在，尚无编译或运行证明。取消/截断/缺来源仍停止，不重建资格。

**批准门禁。** 对独立捕获批准A、原摘要D、旧helper bytes H(A)、新PG bytes N(A)、当前raw pin descriptor P，必须原构造/原匹配接受、原五字段身份一致、`H(A)=N(A)=P`全字节相等，且D与各bytes SHA和实际pin digest全部相等。保留match_pin/match_tool的各自检查范围、拒绝阶段/reason。新codec正确不得放行旧拒绝的`1e-5`。相容旧项保留原SHA；reader-derived输入须有独立批准来源，禁止把原A替换成当前pin。缺证/不相容按批准项阻断；必需旧有效项阻断则整体验收不通过，不能删例。不存在全局禁float、双摘要或身份别名。

**不增第七运行时豁免。** v24、M0 manifests、v5、原六delta/normalizer及历史结果不改。任何旧拒绝变新接受、必需旧接受变新拒绝、拒绝reason变化或journal/request/provider bytes变化均停步；本修订不覆盖。M1仅定义/测试拒绝，实际重新批准/新version/manifest/install身份迁移留后续显式工作，不改旧DB/slot/pin/journal。

**计数续裁。** [M1-ADJ-V5-COUNT-20261109](../reviews/v25-m1-v5-count-adjudication-2026-11-09.md)作为未来M1 source/inventory规范输入；PGNUM §7/7.1/8的31项执行为30 payload完整业务审计＋index原SHA/size/HEAD/原generator bytes完整性分支，schema/集合校验/负控同批启用；不改v5或既有门禁。历史对账不回写。

**新增待施工工件。** 保留§4补充目录与原子落地要求，v6另登记 `pgnum-cases.schema.json`、`canonical/pg_numeric.json`、`registry/pg_numeric_identity.json`、`v5-applicability.json`；新增 `m1_pgnum_gate.py`及必要负控。四类schema及来源字节、binary64 bits、raw PG、语义视图、A/D/H/N/P/I、旧新结果/阶段/reason/SQLSTATE均按完整裁决§7。30个v5 payload业务条目精确映射，另绑定index完整性（共31物理文件），PG精确替换字段另版固定，V1/V2仍独立处理。

**必需边界。** PG位数/scale边界、极端指数/零/下溢/错误、Unicode/NUL/代理项、深度/资源、source转换链及O/R×H/P真实生命周期、相容正控/旧拒绝/来源伪造/双摘要负控全部实测。seed0/1/25各4096个有限binary64 bit patterns（固定Python Random生成、记录跳过次数并冻结列表），各scalar+嵌套descriptor，以冻结Python和真PG双oracle验证；不替代确定性边界。新profile为裁决选定要求，不是既有探针覆盖事实。数值展开受检、无固定精度舍入、保scale；v2限额不倒灌legacy；全域parser/driver语义仍技术未证。

**来源与最低覆盖。** A仅来自匹配pin前捕获并验证的bootstrap/replace_registry不可变批准快照，绑定revision/来源bytes/digest；批准类型与raw pin类型分离，禁止生产P→A数据流。伪造revision、内部复制pin及快照突变均有负控。不新增旧合同没有的A↔manifest descriptor包含检查。六token的O/R×H/P共24格（16接受、8拒绝）及各适用constructor/match_pin/match_tool路径为必需集合；额外scale/精度case取并集。调查只实测adapter/match_pin，具体reason仍为源码推断。I须在后续SQL gate从host_scope_installs实际读回比对，不能只用提交manifest构造。

**14命令绑定。** 完整裁决§7.1将新增要求接入M1-PREFLIGHT、M1-VECTORS、M1-CONTRACTS、M1-SQL、M1-PRESERVATION、M1-RUNNER-CONTRACT；其余ID保持。commands_m1.required_case_ids、scenarios_m1、contract_inventory_m1精确交叉绑定十family/四schema/24格/seed/30 payload业务映射＋index完整性（共31物理文件）；文件表补入v6/gate及探针Cargo源/lock/build资源。缺任一case或证据必须失败，不得空通过。大写E/+指数和Python整数4300位/override边界亦属必测，不放宽Python/J或误限PG域。

**状态与顺序。** 本轮仅调查/规范裁决，P0 BLOCKED、M1 INCOMPLETE。P0显式允许隔离临时raw-driver能力探针：未来 `v25/tests/fixtures/pgnum_probe/{Cargo.toml,Cargo.lock,src/main.rs}` 复制到私有scratch，以既有已批准版本/checksum/features离线构建并独立冻结身份；不创建/启用正式workspace/runtime，不新增依赖/feature。随后冻结v6及Python/真PG完整边界/seed oracle，运行Python/reference兼容validator与负控，review后才可登记P0。P0通过才进入正式A1；A2/A4/B3再以同一完整corpus执行Rust产品差分，不用reference结果冒充产品验收。完整裁决§8全部满足才可解除本阻塞，其他P0合同仍须完成。旧 `m1_preflight.py` 8个FAIL不改为PASS、不覆盖旧证据；新前置结果不等于M1 acceptance。本节不拆出里程碑，不暂存/提交/推送。SQL_LOAD_ORDER=N/A。

**续裁（M1-ADJ-ANCHOR-RECOVERY-20261109）。** 当前锚点优先精确SHA恢复，不能恢复才逐槽独立完整M4替代并显式登记profile，不自动fallback；详见[完整锚点裁决](../reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md)。正式A1仍须当前保全和完整P0及review。PGNUM最低24格的16/8是完整链终态，阶段/reason不得前移；v1 ApprovedTool不冒充v2 plugin全链。reader-approved正控采用先参考fixture取R并独立冻结批准，再结束参考、以相同完整manifest/安装摘要输入启动新目标fixture，实际reader核I后匹配，禁止目标P回流A。PG direct exact成功与旧Python受整数限制而解码失败分域记录，不为通过临时取消限制。

