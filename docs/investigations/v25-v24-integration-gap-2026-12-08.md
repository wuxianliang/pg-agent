# V25 与 V24 整合缺口调查

日期：2026-12-08
性质：只读调查与开发范围建议；不授权实施生产 adapter、schema、worker 改线或 V26 seam。

## 0. 结论

**V25 的核心模块已经完整，但 V24+V25 的物理集成尚未开始。**

当前状态应精确表述为：

- V25 已有可信的纯 Rust core、本地 process invoke profile、reference owner 和 V24 neutral/fixture seam；E1–E4a 已在 fake/reference/offline scope 通过最终 review。
- V24 已有成熟的 PostgreSQL effect 账本、claim/settle/recover、单写者 JSONL journal、获批插件 registry 和可运行 worker。
- 两者之间目前只有静态逻辑映射，没有生产 adapter、物理 schema、真实 owner runtime、身份/授权/证据桥接或端到端验收。

因此，“还缺什么”不是继续补 V25 core 语义，而是开发一层正式的 **V24↔V25 集成层**，并补齐生产运行所需的安全、恢复、运维和验收体系。

## 1. “完整”应分四个层级

### 1.1 V25 核心模块完整：已经达成

V25 当前已具备：

- 显式 ledger 状态机与三态外部结局：`known_not_sent`、`responded{ok|error}`、`send_uncertain`；debt 是正交 annotation。
- 不可克隆、不可序列化的 `DispatchPermit`，以及独立 `BoundaryReceipt`。
- exact wire digest、artifact/runtime/ticket/outcome 的 domain-separated digest。
- verified-bytes 私有 fd 执行，关闭 artifact verify 后替换窗口。
- 严格 invoke frame、process 分类、cleanup/debt metadata。
- evidence-before-settle、ack-loss 重读、successor reconcile、零隐式重试。
- E1/E2/E3/E4a gate 与 post-commit focused review accept。

证据：[V25 post-commit review](<docs/reviews/v25-post-commit-focused-review-2026-12-08.md#L281-L297>)。

### 1.2 V24+V25 受控集成 MVP：尚未开始

最小可物理接线版本应是：

- 单主机、单进程、单 active owner、同步执行；
- 仅可信 script artifact、固定 interpreter/cwd/env；
- 真实 PostgreSQL LedgerPort 与 V25 sidecar schema；
- 独立 claim 与 committed boundary 两段短事务；
- V24 registry/descriptor/args/outcome 的受控 adapter；
- 真实 Clock、IdleGuard、最小 EvidenceStore；
- 先接 read-only/idempotent 工具 canary。

这一层只能称为“可物理接线的受控集成版本”，不能称为多租户生产沙箱。

### 1.3 V24+V25 生产完整：尚未开始

生产完整还必须增加：

- 正式 owner daemon/supervisor、队列、取消、drain、恢复与债务处置；
- 认证授权、fencing/incarnation 安全模型、IPC/API 安全；
- 不可信代码 sandbox、cgroup/namespace/seccomp、网络/文件/CPU/内存/PID/磁盘限制；
- executable verified-fd 或不可变 approval directory，闭合 runtime 替换窗口；
- 高可用策略；若要求多主机，需重新设计；
- evidence/journal 完整性锚定、备份恢复、保留与审计；
- 可观测性、SLO、告警、runbook、容量规划；
- 真实 DB、崩溃、并发、负载、安全对抗和跨平台 gate。

### 1.4 V24+V25+V26 完整：额外受 V26 Fiber 门槛阻塞

如果最终目标是三方整合，V26 不是可绕开的依赖。当前 E4b 七项门槛中：

- closed：Fiber 逻辑身份、单权威写口、W4/W5 missing disposition；
- open：真实逆/退役与 A→B→C、观察隔离、并发/崩溃 gate、owner 显式批准；
- W7 已是 spike-only PASS，但 W8 只有 Deep Plan review PASS，尚无实施 gate/evidence。

证据：[V25 E4b 门槛](<docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md#L692-L755>)、[W7 final review](<docs/reviews/v26-w7-final-review-2026-12-08.md#L18-L22>)、[W8 final plan review](<docs/reviews/v26-w8-final-deep-plan-review-2026-12-08.md#L15-L19>)。

## 2. V24+V25 集成必须开发的功能

### 2.1 正式集成合同与身份映射

必须先写一份权威集成设计，明确：

- V25 `execution_id/attempt/idempotency_key/original_fence/original_owner` 与 V24 `effect_id/request_key/attempt_no/fence/claim_owner` 的稳定映射；
- V24 `run/scope/pin/install/fiber/episode` 与 V25 owner incarnation/current auth 的关系；
- V25 `KnownNotSent` 在 V24 没有精确终态时的权威记录方式；
- V24 success/failure/unknown 与 V25 responded/uncertain 的映射边界；
- 哪些 V24 表沿用、哪些新建 sidecar 表、唯一写口如何机检。

不能把 V24 claim token 当 V25 permit，也不能把 V24 本地 journal 的 `dispatch_started` 当 committed boundary。

证据：[V24 effect schema](<v24/sql/10_schema.sql#L67-L110>)、[V24 claim](<v24/sql/30_advance.sql#L880-L895>)、[V25 permit/boundary](<v25/core/src/types.rs#L425-L512>)。

### 2.2 PostgreSQL LedgerPort 与生产 schema

V25 三个 crate 当前没有 DB driver，也没有生产账本 schema。至少需要：

| 对象 | 必需内容 |
|---|---|
| owner incarnation | owner、fence、activated_at、admit_after、max_action_deadline、cleanup_margin、termination evidence |
| execution attempt | immutable `ExecutionRecord` 全字段、canonical bytes、ticket digest、core state |
| authorization | 每个 fence 下不可延长的 expiry，供 failover 求 max |
| boundary | boundary_id、execution/attempt、ticket digest、fence、committed_at、authorization_expiry |
| settle receipt | original identity、outcome、outcome_digest、current fence、committed_at |
| evidence index | store id、offset/len/sha256、execution/attempt/boundary 关联 |
| debt/quarantine | artifact/profile、residual reason、处置状态、批准记录 |
| exact request recovery | exact wire bytes，或可确定重建 wire 的 descriptor+args 快照 |

LedgerPort 必须实现 `claim/commit_boundary/revalidate/settle/reconcile_original/reread_record/reread_boundary`，以及 owner 扩展端点的 visibility/incarnation/core-state/receipt 读取。

证据：[V25 LedgerPort](<v25/core/src/ports.rs#L57-L98>)、[OwnerLedgerPort](<v25/owner/src/owner.rs#L30-L53>)、[V25 ExecutionRecord](<v25/core/src/types.rs#L211-L348>)。

### 2.3 独立 dispatch boundary 与 attempt/fence 协议

V24 当前 claim 已提交，但 V25 要求：

1. claim 只取得临时 permit；
2. `commit_boundary` 独立短事务原子消费 permit；
3. boundary COMMIT ack-loss 后重读 boundary；
4. 无 committed boundary 不得外呼；
5. successor 不得重新 dispatch 原 attempt；
6. failover `admit_after = max(旧 fence authorization_expiry) + cleanup_margin`。

这需要新增 V25 专属 boundary 写入与读取，不能复用 V24 claim 或 journal 事件替代。

证据：[V25 dispatch 顺序](<docs/designs/v25-external-execution-core-design-2026-12-06.md#L142-L203>)、[V24 dispatch_started](<v24/host/worker.py#L1159-L1165>)。

### 2.4 V24 Executor / Registry / Descriptor adapter

需要开发正式 adapter，完成：

- V24 approved registry entry → V25 `ProcessDescriptorV1`/`ArtifactRef`；
- V24 artifact plain SHA-256 → V25 domain-separated artifact/runtime digest；
- V24 动态 environment allowlist → V25 exact env snapshot；
- V24 JSON Schema args → V25 descriptor-closed args，并处理 V25 保留 `input`；
- V24 reservation `v24:tool_call:<effect_id>` → V25 `v25:<execution_id>:<attempt>`；
- V25 response value → V24 tool result `{value,content,meta}` / failure / unknown；
- V25 `stderr_truncated`、cleanup debt、manual/residual debt 的 annotation 保留；
- `known_not_sent` 不得静默折成 V24 success/failure/unknown；
- V24 prepare/release/inspect 在 V25 invoke-only profile 中明确 unsupported，或另立 profile，不得隐式降级。

证据：[V24 registry](<v24/host/registry.py#L47-L93>)、[V24 descriptor](<v24/host/descriptor.py#L40-L64>)、[V25 descriptor](<v25/process/src/descriptor.rs#L217-L355>)、[E4a 差异表](<docs/reviews/v25-v24-neutral-seam-2026-12-07.md#L123-L134>)。

### 2.5 Owner runtime：从 reference 库变成受控运行进程

当前 `v25-owner` 是同步、单线程 reference，不含 daemon、async runtime、连接池或生产 durability。需要开发：

- 单 active incarnation 的启动/接管 supervisor；
- 真实 PostgreSQL Clock：ledger 时间样本 + RTT upper bound + monotonic elapsed；
- 真实 IdleGuard：枚举所有受控连接、确认 IDLE、外呼期间禁止借用；
- 执行队列、取消/超时、优雅 drain；
- 启动 recovery scan、debt 队列、quarantine；
- 结构化日志、metrics、trace、健康检查；
- 配置与 approval 加载、版本固定、审计。

若引入 async runtime 或连接池，必须额外实现 borrow gate，不能照搬同步 reference owner。

证据：[owner crate 边界](<v25/owner/src/lib.rs#L1-L6>)、[V25 Clock](<v25/core/src/ports.rs#L142-L157>)、[V25 IdleGuard](<v25/core/src/ports.rs#L189-L195>)。

### 2.6 EvidenceStore 与 V24 journal 桥接

不能原样复用 V24 journal 作为 V25 EvidenceStore：

- V24 journal 会截断并丢弃不完整尾行；V25 evidence 对 partial append fail-closed；
- V24 journal 可保存 request、raw response base64、assistant message、tool calls；V25 evidence 只存最小 metadata/digest；
- V25 当前 exact wire 只存在于 executor 内存，EvidenceRecord 只有 digest；生产恢复必须持久化 exact wire 或确定性重建快照。

需要：

1. 独立、单写者、可恢复的 V25 minimal evidence store；
2. V24 journal → V25 evidence 的受控、单向、最小化投影；
3. evidence offset/len/sha256 receipt 与 ledger index；
4. exact wire 的持久化或确定性重建合同；
5. successor 跨 journal/evidence 的关联、冲突与 debt 规则。

证据：[V24 journal](<v24/host/journal.py#L143-L173>)、[V25 EvidenceStore](<v25/core/src/ports.rs#L224-L239>)、[V25 exact wire 内存位置](<v25/process/src/profile.rs#L73-L110>)、[V25 recovery 关联](<v25/owner/src/recovery.rs#L496-L512>)。

### 2.7 认证、授权与权限模型

需要正式绑定：

- V25 owner/current fence 必须来自受认证 service principal / incarnation CAS，不能由调用方任意填写；
- V24 `v24_service`、scope owner principal、admin/operator 的权限映射；
- boundary receipt 的签发、传递和验证边界；
- successor reconcile 权限与重新 dispatch 权限分离；
- 本地 IPC/daemon API 的认证授权；
- 新增 RPC/schema 的 ACL allowlist，禁止 adapter 直写 V24 表。

V25 当前 `CurrentAuth`、`BoundaryReceipt` 是逻辑结构，不是密码学认证；process executor 只检查 boundary 的 execution/attempt/ticket 绑定，expiry/fence 依赖 owner。

证据：[V24 permissions](<v24/sql/50_permissions.sql#L1-L12>)、[V25 CurrentAuth/BoundaryReceipt](<v25/core/src/types.rs#L415-L512>)、[V25 executor boundary 检查](<v25/process/src/profile.rs#L302-L320>)。

### 2.8 安全沙箱与资源限制

当前 process profile 不是通用 sandbox：

- 无 namespace、cgroup、seccomp、文件系统白名单、网络隔离或跨租户隔离；
- process-group cleanup 是 best-effort；
- runtime verify 后仍按 path exec，真实 runtime replacement race 依赖 approval 目录不可写；
- 私有 execution file 不防同 UID 主动攻击者；
- env deny-list 不是 secret 防泄漏证明；
- 只有 timeout、stdout/stderr cap，无 CPU、内存、RSS、PID/thread、open files、磁盘写入、临时空间、总进程数或并发配额。

生产完整需要补 sandbox、资源配额、artifact size cap、secret redaction、同 UID 对抗测试。

证据：[V25 process 限制](<v25/process/README.md#L153-L162>)、[V25 spawn](<v25/process/src/spawn_unix.rs#L1-L8>)。

### 2.9 真实恢复、并发与故障验收

当前证据主要是 fake ledger、本地 fixture、离线 process 和 owner crash harness。仍缺：

- 真实 PostgreSQL adapter 的 COMMIT/ROLLBACK、ack-loss、可见性、CAS、并发 claim/settle、权限/RLS；
- 真实 V24 worker/registry/journal 的端到端集成；
- exact wire 跨重启恢复；
- 多连接 IdleGuard borrow race；
- boundary 前、boundary 后、evidence 后、settle 前后的真实崩溃矩阵；
- successor failover、late result、unknown 零重试；
- 真实主机断电/内核崩溃/磁盘故障；
- macOS/Linux CI、负载、启动延迟、资源压力；
- sandbox 对抗：逃逸、symlink、同 UID 篡改、secret 泄漏、网络/文件访问。

### 2.10 运维与迁移

生产完整还需要：

- owner 启动/接管/退出 runbook；
- recovery/debt/quarantine 管理接口；
- evidence 保留、分段、备份、恢复、完整性巡检；
- 磁盘满、权限漂移、journal 损坏告警；
- 配置/descriptor/approval 的版本管理与审计；
- 优雅停机、drain、崩溃后的安全再启动；
- V24 继续服务期间的迁移策略：哪些表沿用、是否双写/双读、如何避免双权威；
- 历史 journal/effect 的可审计保留；
- 回滚与兼容窗口。

## 3. V26 额外阻塞

若最终目标是 V24+V25+V26，除上述集成层外，还必须完成：

1. **真实逆补偿与 owner failover**：真实 CompensationSpan/provider settlement、A→B→C 接管、late-result fence、unknown 不重派。
2. **观察隔离实现及 gate**：普通 SQL/其他 episode 不可读依赖部分补偿前缀。
3. **W8 实际实施**：权威 crash matrix gate、run-scoped evidence、独立 review；并补多连接并发 crash。
4. **完整合同升版**：合并 transaction-boundary v1、walkthrough、roadmap §9 和组合面物理 schema。
5. **D1–D5 正式回应**：账本↔组合面、receipt↔effect journal、host import、L3 host/pump、运行时迁移。
6. **Owner 对 E4b 的显式启动授权**；即使 E4b ready-for-review，也只产生 gap/readiness report，生产 SQL/角色/adapter 仍需另立计划。

如果只做 V24+V25，上述 V26 七项门槛应标 `not_applicable`，不应等待它们闭合。

## 4. 推荐开发顺序

1. **集成 Deep Plan**：先回答身份/状态/权限/事务/恢复/threat model，冻结 MVP 与生产边界。
2. **PG LedgerPort + sidecar schema**：真实 claim/boundary/revalidate/settle/reconcile/reread，先做 DB 级 gate。
3. **V24 adapter canary**：registry/descriptor/args/outcome 翻译，先接 read-only/idempotent 工具。
4. **Owner runtime + evidence bridge**：真实 Clock/IdleGuard、exact wire 持久化、恢复扫描、journal 最小投影。
5. **端到端崩溃/并发验收**：V24 worker → V25 owner/executor → V24 settle 的真实链路。
6. **生产硬化**：sandbox、资源限制、认证授权、可观测性、runbook、备份恢复。
7. **迁移与 cutover**：V24 兼容窗口、历史审计、回滚。
8. **三方整合另立项**：V26 Fiber 门槛、D1–D5、host import、组合面物理绑定。

## 5. 完成判据

### 5.1 V24+V25 受控集成 MVP 的 Done-when

- 一个真实 V24 tool effect 经 V25 claim → committed boundary → process executor → evidence → settle 回到 V24 effect/run；
- 无 boundary 时零外呼；boundary ack-loss 后重读，不重复 dispatch；
- evidence durable 后、settle 前崩溃，恢复只 settle，不重新外呼；
- `known_not_sent` 在 V25 权威记录中保留，V24 侧不静默改写成 success/failure/unknown；
- `send_uncertain` 零自动重试；
- authorization expiry 在 executor 前强制检查，failover quarantine 公式成立；
- artifact 替换、stderr/meta/debt 语义按 adapter 合同保留；
- 所有写经受控 RPC/单写口，权限负例通过；
- V24 现有 gate 与 V25 E1/E2/E3 gate 全绿。

### 5.2 生产完整的 Done-when

在 MVP 基础上还必须满足：

- 不可信代码 sandbox 与资源配额 gate；
- 正式 owner daemon、HA/接管、优雅 drain；
- 认证授权与 IPC/API 安全 gate；
- 真实 PostgreSQL 崩溃/并发/权限矩阵；
- evidence/journal 备份恢复、完整性巡检、保留审计；
- 可观测性、告警、runbook、容量与跨平台验收；
- V24 迁移/回滚/历史数据审计。

### 5.3 三方完整的 Done-when

再增加：

- V26 E4b 七项门槛全部 closed；
- D1–D5 全部形成权威设计与实现；
- host import/capability/budget/callback firewall；
- wasm/process 混合步的单一 owner/fencing/deadline 模型；
- 组合面、账本、执行层、receipt/journal 的端到端原子性与恢复矩阵；
- owner 显式生产批准。

## 6. 最终判断

V25 最值得复用的是 identity/permit/boundary/state/outcome 纪律、严格 frame、verified-bytes process execution、evidence-before-settle、零隐式重试和恢复算法。

最不能被高估的是：

1. FakeLedger 不是生产账本；
2. E4a neutral seam 不是 V24 物理 adapter；
3. reference owner 不是生产 owner runtime；
4. POSIX process group 不是 sandbox；
5. 当前 green 不证明真实数据库、断电、并发或生产安全。

**因此，V24+V25 集成的下一项开发不是“再接一个 seam 报告”，而是正式集成设计 + PostgreSQL LedgerPort/sidecar schema + V24 adapter + 生产 owner runtime + evidence/journal 桥接 + 真实端到端故障验收。**
