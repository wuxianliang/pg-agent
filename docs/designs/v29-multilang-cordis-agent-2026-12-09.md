# V29 多语言 Cordis 插件 Agent 系统设计

| 项 | 值 |
|---|---|
| 日期 | 2026-12-09 |
| 状态 | EGM Stage 5–9 设计评审已完成；当前文本不可签认 G0 Reference Freeze，只可进入 G0 修订/冻结工作；不是实现授权 |
| 性质 | **从零构建 V29**；V24/V25/V26/V27 仅作为代码、合同与测试参考 |
| 目标 | 可独立运行的多语言 Cordis 插件 Agent 系统 |
| 核心组成 | Cordis 组合面 + pgagent_wasm 多语言执行 + V25 强制外部执行后端 + V27 式会话控制 |
| 上游参考 | V24 Kernel/Cordis、V25 External Execution Core、V26 pgwasm/r2、V27 Session Control |
| EGM | Stage 5–9 评审已完成；该结论不是 G0 Reference Freeze 签认 |

---

## 0. 一句话定义

V29 是一个以 PostgreSQL 为唯一**语义权威**的插件 Agent 系统；不可变 artifact、build 和 evidence 字节可保存在内容寻址存储中，但其身份、可见性、批准、结算和生命周期事实必须由 PostgreSQL 裁决：

- **Cordis** 管理插件安装、依赖、生命周期、pin、逆账本、事件和 run；
- **pgagent_wasm** 在 PostgreSQL backend 内执行多语言 WASM 插件 body；
- **V25** 是 process body 与受管外部 IO 的执行纪律；v1 只控制 one-shot 启动，子进程随后的网络、文件和 exec 不逐项经过 V25，也不写成已隔离（§8.1）；
- **Agent Runtime** 通过 V27 式六动词会话 API 驱动 model/tool 循环；
- 插件只能通过宿主签发的 capability 获得能力，不能直接持有数据库凭据或任意执行外部动作。

V29 不是 V24/V26 的目录合并，也不是 V26 spike 的增强版。它新建 schema、合同、运行时和验收门，只借鉴参考版本中已经验证的语义、代码和反例。

---

## 1. 目标与非目标

### 1.1 目标

1. 形成完整的 Cordis 插件模型：install/scope/fiber/episode/contribution/pin/run/effect/event/request。
2. 支持多语言 WASM body，首发最小集为 C17、Rust、JS/TS；C++20 为推荐扩展，Swift Embedded 延期。
3. 支持真实 guest→host→guest 的 `invoke/query`，而不是 host-mediated 手工串数据。
4. 所有 process body、网络、文件、Git、provider 等外部 IO 必须经 V25 执行核心。
5. 支持 model→tool→plugin→receipt→model 的 Agent run 闭环。
6. 支持插件升级、退役、dispose、逆回放、unknown debt 和崩溃恢复。
7. 支持 start/poll/wait/cancel/steer/respond 六动词公共会话控制。
8. 提供可复现的构建、批准、安装、调用、审计和开发体验。

### 1.2 非目标

首版明确不做：

- 多租户 hostile-code 沙箱；
- 多主机、HA、分布式 exactly-once；
- 自动 terminal-unknown resolution；
- 任意 guest SQL；
- 任意 WASI/network/filesystem/environment 能力；
- daemon process body 的完整生命周期；
- 完整 DuckDB/CAD 检索层；
- 完整 RepoPrompt 迁移；
- 真实 provider 网络作为确定性 gate；
- V24 byte parity、shadow compatibility 或旧 schema 迁移。

### 1.3 设计原则

1. **单一语义权威**：所有权威可变状态在 PostgreSQL；projection 可丢弃重建。不可变字节存于内容寻址存储，但批准、可见性、结算和保留状态必须在 PG 留有可验证索引。
2. **机制/策略分离**：pgagent_wasm 不知道 fiber/episode/pin；Cordis 不直接执行进程或网络。
3. **外部 IO 必经 V25**：不得由 Cordis、Agent Runtime 或插件直接 spawn/provider 调用。
4. **默认拒绝**：capability、host import、process profile 均默认关闭，显式批准后开放。
5. **unknown 是一等状态**：异常、超时、ACK loss 不证明未发送，不自动重试副作用。
6. **新系统新合同**：不继承 V24/V26 的物理 schema、旧 envelope 或 scratch 角色。

---

## 2. 参考版本的使用边界

| 参考 | 可借鉴 | 不直接继承 |
|---|---|---|
| V24 Kernel | run/effect/claim/receipt/journal、窄端口、IDLE 纪律、session binding、恢复矩阵 | `v24.*` 物理表、旧 `advance` envelope、legacy UI/session store |
| V24 Cordis | install/scope/fiber/episode/contribution/pin/run/effect/event/request 语义、单写口、生命周期、事件五模式、scanner、upgrade/dispose | `v24_cordis.*` 表、helper budget、frozen gates、`host_io` 限制 |
| V25 | ExecutionRecord、DispatchPermit、BoundaryReceipt、三态 outcome（`responded{ok|error}` 在 V29 接缝拆为 `responded_ok/responded_error`）、LedgerPort/Clock/IdleGuard/EvidenceStore/Executor、process invoke profile | FakeLedger 作为生产账本、reference owner 作为 daemon |
| V26 | WIT/ABI、fresh instance、artifact trust、firewall、budget meet、多语言 corpus、host import 设计、spike 反例 | `w4spike/w5spike/w7spike/w8spike` schema、host-mediated chain 作为 host import 证明 |
| V27 | 六动词 API、cursor、attempt/fence/delivery/terminal barrier、provider gateway、冷恢复 | V24 私有对象、第二套持久 binding、本地 projection 作为权威 |

V28 不属于本设计的核心参考；V29 的公共 API 和持久模型应允许未来 EOS（Epic Operating System）控制面作为消费者接入。

参考入口：

- [V24 Kernel Boundary](<v24-kernel-boundary-refactor-2026-12-08.md>)
- [V24 Cordis Plugin System](<cordis-plugin-system-2026-10-25.md>)
- [V25 External Execution Core](<v25-external-execution-core-design-2026-12-06.md>)
- [V26 Cordis r2](<cordis-multilang-interplugin-r2-2026-12-02.md>)
- [V26 pgwasm 1.0](<../../v26/designs/pgwasm-1.0-engine-2026-12-03.md>)
- [V26 Feasibility Verdict](<../../v26/designs/feasibility-verdict-2026-12-08.md>)
- [V27 Session Control](<v27-session-control-runtime-2026-12-08.md>)

---

## 3. 总体架构

```text
┌─────────────────────────────────────────────────────────────┐
│ L4 公共入口                                                  │
│ CLI / HTTP API / UI / MCP / SDK                             │
│ start / poll / wait / cancel / steer / respond              │
└──────────────────────────────┬──────────────────────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────┐
│ L3 Agent Runtime（V27 式）                                   │
│ Session API、InputRouter、Attempt/Fence、Delivery、Terminal  │
│ Provider Gateway、Workspace、Compaction、Event Publisher    │
└──────────────────────────────┬──────────────────────────────┘
                               │ 仅调用 Cordis 公共命令/查询
┌──────────────────────────────▼──────────────────────────────┐
│ L2 Cordis 组合面                                             │
│ Install / Scope / Fiber / Episode / Contribution / Pin       │
│ Run / Effect / Event / Request / Inverse / Lifecycle         │
└───────────────┬──────────────────────────────┬───────────────┘
                │                              │
┌───────────────▼────────────────┐ ┌───────────▼────────────────┐
│ L0a pgagent_wasm               │ │ L0b V25 External Execution │
│ 库内 WASM body                 │ │ process/external IO        │
│ execute_step / invoke / query  │ │ claim→boundary→execute→   │
│ capability / budget / receipt │ │ evidence→settle/reconcile  │
└────────────────────────────────┘ └────────────────────────────┘
                │                              │
                └──────────────┬───────────────┘
                               │
┌──────────────────────────────▼──────────────────────────────┐
│ PostgreSQL：唯一持久权威                                      │
│ Cordis schema + wasm catalog/receipt + V25 ledger/evidence    │
└─────────────────────────────────────────────────────────────┘
```

### 3.1 依赖规则

- L4 只能依赖 L3 公共 API，不得直接访问 Cordis 表或 executor。
- L3 不得直接持有 psycopg/HostDB 对象，只调用 Cordis Command/Query/Driver/SessionCommand 端口；session binding 与 session command receipt 由 Cordis 单写者维护。
- Cordis 不得 import pgagent_wasm 私有状态或 V25 core 类型；只通过版本化合同接缝。
- pgagent_wasm 不得出现 fiber/episode/pin/run 等组合语义。
- V25 core 不得理解 Cordis；组合语义只存在于 adapter。
- 外部 IO 不得发生在数据库事务内；V25 boundary 后必须确认受控连接 IDLE。

---

## 4. 核心对象与身份

### 4.1 Cordis 对象

| 对象 | 含义 | 关键不变量 |
|---|---|---|
| `Install` | 插件声明、版本、artifact、contracts、approval、安装代次 | 身份不可变；升级创建新 install |
| `Scope` | 能力与配置解析命名空间 | 父子继承；关闭后只读 |
| `Fiber` | 插件实例逻辑身份 | 终身身份不变；dispose 后不可复活 |
| `Episode` | 一次 activation 的持久状态 | 同一 fiber 至多一个 open episode；epoch 单调 |
| `Contribution` | service/listener/cell/reservation/child 注册 | 归属 fiber+episode；inverse 与 effect 同事务 |
| `Pin` | consumer 对 provider contribution 的冻结引用 | 绑定 provider episode/contract digest；release 前不可删除 provider |
| `Run` | 一次 Agent/插件逻辑执行 | step budget 单调；terminal seal 后不可重开；`cancel_intent` 持久记录 requested/accepted/operator 来源 |
| `Effect` | 可 claim/settle/reconcile 的执行义务 | 单次 attempt 身份不可变；status 闭集为 ready/claimed/succeeded/failed/not_sent/unknown/cancelled；unknown 不自动重试 |
| `Event` | 组合面事实变更 | append-only；`global_seq` 全局单调，`(entity_type,entity_id,seq)` 为实体内顺序 |
| `Request` | principal 级幂等入口 | 同 key 同 payload replay；异 payload conflict；是 session command 的唯一回执 |
| `SessionBinding` | principal+session→current run 的持久绑定 | 与 run 创建/terminal successor 同事务；只引用 Request，不复制第二份 command receipt |
| `SuccessorReadiness` | 旧 run 的 terminal barrier durable witness | 记录 run_id、stage、barrier digest、ready 状态、teardown/debt evidence；每阶段提交，successor 事务重验 |

### 4.2 执行对象

| 对象 | 含义 |
|---|---|
| `Artifact` | 逻辑插件制品身份 `logical_artifact_id`：source/descriptor/ABI/language/build policy；与 raw bytes digest 分离 |
| `ArtifactBuild` | `build_id` + 唯一坐标 `(logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)` |
| `Approval` | `approval_id`，绑定 logical_artifact_id、approved_builder_identity、policy_version、build_policy_digest |
| `Attestation` | `attestation_id`，绑定 build_id、approval_id、builder_identity、cwasm_digest 与构建证据 |
| `ExecutionRecord` | V25 持久执行记录：execution/attempt/key/original fence/artifact/input/budget |
| `DispatchPermit` | 单次、不可克隆、不可序列化的临时许可 |
| `BoundaryReceipt` | 已提交 dispatch boundary 的 durable 证据 |
| `StepReceipt` | pgagent_wasm 步执行 receipt 与 query log；`step_execution_id` 是 host 生成的 wasm step identity，不是 V25 external execution id |
| `ExternalObligation` | V25 外部执行与 Cordis effect/run/episode 的持久归因；在 boundary/execute 前独立提交，父事务回滚后仍存在 |
| `DebtRecord` | delivery/dispatch/inverse/compensation/execution/cleanup/settlement 的未决责任；SQL 表 `v29_cordis.debts`，由 Cordis 单一记录，V25 residual debt 只作为外部证据引用 |
| `CompensationPolicy` | immutable template；`compensation_policy_id = policy_digest`，version 参与 template canonical bytes/digest；obligation 冻结 policy_id 与 parameters |

### 4.3 身份映射合同

- Cordis `effect_id` 是组合面执行义务身份；V25 `external_execution_id` 是外部执行身份；wasm `step_execution_id` 是机制层步身份。三者通过 adapter 显式映射，不要求相同。
- `ExternalObligation` 在 V25 claim 前由 adapter 通过 Service.create 独立提交，预先生成 `external_execution_id` 并绑定 Cordis effect/run/episode/fiber、compensation policy 和状态；该记录不随父 Cordis 事务回滚，也不依赖 V25 intent 先存在。
- Cordis `attempt/fence` 与 V25 `attempt/original_fence/current_auth` 必须同时保留，不能互相覆盖。
- `pin` 冻结 provider contribution、episode、contract digest；process descriptor 从该 pin 派生，不能重新读取最新配置。
- ExternalObligation 对 Cordis effect/run/episode/fiber 使用逻辑引用，不建跨 schema FK；字段允许 `unattributed → adopted`，adoption 必须由 Service 验证原 identity 后写入；
- `external_execution_id` 在 claim 前由 Cordis effect_id 确定性派生，同一 execution 的策略批准重试保持该 id 与账本 `idempotency_key` 不变，物理 attempt 递增；obligation 记录 origin execution + 各 attempt 引用。v1 不得假设 backend 按该键去重；该键不证明对端收到它。依赖对端去重的策略条件见 §8.4，不改变本段身份派生，也不把 `reservation` 当成跨 attempt 去重键；

---

## 5. Cordis 插件系统

### 5.1 Plugin Manifest

每个插件必须声明：

```text
identity / version / scope / requires / provides / priority
body: { kind, logical_artifact_id, abi_version, language, entrypoint }
contracts: { capability, contract_version, handler_digest, replay rights }
capabilities: requested grants
budget: default limits
policy: mutability / independence / teardown_safe
```

未知字段拒绝；manifest 与 contracts  canonical bytes 和 digest 必须可独立重算。

`phase` 是 host 侧的 service contribution 类型标签，不是新增的 manifest 顶层字段：它由 `provides[].key = 'slot:<phase>:<stack>'` 派生。G3s v1 的闭集为 `driver/input/context/model/tools/gate/output`；`prompt` 与未知值不得进入词表。v1 只有 `model → model_call` 与 `tools → tool_call` 可 live 注册，其余相位保留到 G4 冻结对应 host contract capability；manifest 仍只有 `requires/provides/priority/check`（可含 `listeners`）。

### 5.2 Body 描述符

```text
BodyDescriptor =
  wasm_component:
    logical_artifact_id, build_id, source_digest, cwasm_digest,
    engine_fingerprint, compiler_options_digest,
    abi_version, world_version, approval_id, attestation_id
  process_invoke:
    logical_artifact_id, artifact_bytes_digest, runtime_digest,
    descriptor_digest, profile=v25-process-invoke-v1, approval_id
```

Digest 域必须显式区分：

- `logical_artifact_id = SHA-256("v29.artifact.v1\0" || canonical_json({source_digest, descriptor_digest, abi_version, world_version, language, build_policy_digest}))`；
- `source_digest = SHA-256(raw source bytes)`；
- `cwasm_digest = SHA-256(raw cwasm bytes)`；
- `artifact_bytes_digest = SHA-256("v25.process.artifact.v1\0" || raw_artifact_bytes)`；
- `runtime_digest = SHA-256("v25.process.runtime.v1\0" || runtime_identity_bytes)`；
- `descriptor_digest = SHA-256("v25.process.descriptor.v1\0" || canonical_json(ProcessDescriptorV1))`，该域前缀只用于 process descriptor。wasm 使用单独的域前缀，不进入 process descriptor，也不随 build/approval 改变身份公式的形状；域前缀字节与字段闭集由 G0 冻结，不在本文展开；
- `compensation_policy_digest = SHA-256("v29.compensation-policy.v1\0" || canonical_json(CompensationPolicyTemplate))`，`compensation_policy_id` 为该 digest 的稳定标识；obligation 另行冻结 policy 参数。

V29 `canonical_json` 固定为：UTF-8、对象键按 UTF-8 字节排序、紧凑分隔符、只允许安全整数、拒绝浮点/指数/重复键。字符串按 Unicode scalar 的 UTF-8 原样写出；只转义引号、反斜杠和 U+0000–U+001F，分别用 `\"`、`\\` 和小写 `\u00xx`；禁止 `\/`、禁止对非控制字符使用 `\u`、禁止 surrogate pair 代替原始 UTF-8；孤立代理项拒绝。canonical bytes 不追加 LF。manifest、contracts、inverse descriptor、adapter envelope 和 session request 均使用该编码。wasm outcome envelope 使用独立的 deterministic CBOR profile，不得把 JSON canonical 规则直接套到 CBOR。该 profile 字节由 G0 冻结；未冻结前不得从 JSON 推断 CBOR。

Cordis 只保存和校验描述符；实际装载/执行分别归 pgagent_wasm 和 V25。

### 5.3 生命周期

状态分属不同对象，不合并为一条状态链：

```text
Install.state:
  preparing → installed → dispose_pending → disposed
  preparing → prepare_failed | prepare_unknown

Fiber:
  want_on / control_seq / retire_started_at / dispose_requested_at / disposed_at

Episode.state:
  reloading → active → closing → closed
  reloading → closing(outcome=error|divert) → closed

Contribution:
  active → withdrawn → released
```

`inverse_failed` 是 `DebtRecord.kind=inverse, reason_code=inverse_failed`，不是 Episode.state，也不是 DebtRecord.state。`divert/error` 是 Episode.outcome，不是 Install.state。

硬规则：

- 除下面的 `closing` 分游标外，每阶段一次权威事务，提交后由 scanner 继续；
- `deferred` 是 V29 scanner/driver 的显式零写结果：barrier 未满足时不推进状态、不写 effect/event、不持锁等待外部 IO；
- `closing` 期间按 seq DESC 用持久游标推进 inverse，不是 `closing → closed` 一次事务里的循环。事务内可验证的 host inverse：一次权威事务应用该 seq、检查后置条件、写 `released_at`；“同事务”只覆盖这一类。外部 inverse：短事务只链接绑定原 effect 与观测域的 attempt，不做 IO；之后走现有 V25 claim→boundary→execute→evidence→settle，后续事务只消费 receipt 或登记 debt，重试对账同一 attempt。`closing → closed` 只在每 seq 已应用、已结算或已入债时合法，不发起外部 IO；
- provider 在 pin 释放前不可物理删除；
- unknown effect/inverse debt 阻塞 dispose 完成；
- 升级先安装新版本、drain 旧版本、切换、再退役旧版本，不双写。

### 5.4 Pin 与 Coeffect

- activation pin：consumer fiber+episode 对 provider contribution 的依赖；
- run pin：run 对 provider 的冻结引用；
- pin 绑定 provider fiber/episode/epoch/contract digest；
- teardown invocation（consumer 退役时的收尾调用）沿已冻结 pin 解析，不重新解析 latest target；inverse 应用前仍校验原 effect 所有权与观测域；
- 非 teardown_safe 调用在 provider retiring 后拒绝；
- 路径、能力、预算随 pin 一起冻结。

### 5.5 Inverse 与 Compensation

`逆账本` 是 Contribution.inverse 描述符按 `(fiber_id, episode_id, seq)` 派生的只读集合，不新建第二张权威表；inverse 描述符必须版本化、canonical、带原 effect 身份和所有权约束。执行前验证目标仍属于该 effect 的观测域，防止旧 episode 覆盖新版本结果。

- host 原生 inverse：事务内可验证。一次权威事务应用该 seq、检查后置条件、写 `released_at`；“同事务”只覆盖这一类；
- 外部 inverse：短事务只链接绑定原 effect 与观测域的 attempt，不做 IO；之后走现有 V25 claim→boundary→execute→evidence→settle。后续事务只消费 receipt 或登记 debt。重试对账同一 attempt。不把 r2 `acquire`/`inspect` 纳进 v1 必选帧；
- withdraw、新 pin 与 release 持同一 contribution 行锁。teardown pin 保持到 attempt 终局，或按 `isolate_dependency` 降级为 debt。不能把资源代次原子绑到执行上时，拒绝并入债，不得应用；
- 失败进入 `inverse_failed` 或 compensation/unknown 台账；
- 不得把外部补偿伪装成数学逆。

`CompensationPolicy` 由 loader/admin 在插件安装时创建，immutable、版本化，存于 `v29_cordis.compensation_policies`；obligation 冻结 `compensation_policy_id + parameters`，不再复制第二份 policy_digest。policy 模板不绑定具体 obligation，参数绑定在原 obligation 上，因此 `compensation_policy_digest` 只覆盖 template canonical bytes。operator 通过 `obligation_get` 读取已绑定 policy。

### 5.6 事件

`v29_cordis.events` 是 append-only 权威事件日志；`global_seq` 由单行 `event_allocator` 在写事务内 `FOR UPDATE` 后递增，锁保持到 COMMIT，因此分配顺序等于提交顺序，cursor 不会越过未提交低位。`(entity_type,entity_id,seq)` 保留实体内顺序。`v29_obs` 只是可重建的物化视图/outbox，不拥有 event seq。listener 快照按 priority DESC、seq ASC、fiber_id、episode_id、contribution_id 稳定排序。

| 模式 | 语义 |
|---|---|
| emit | 生成全部 planned child；“不等待”只指 emit effect 自身结算，不适用于 run 的 drain 或 seal；返回 generated 列表 |
| parallel | 等待所有 planned child terminal；聚合成功结果，failed/unknown 进入摘要/debt |
| serial | 按冻结顺序执行；failed 短路；unknown 立即 blocked_unknown |
| bail | 与 serial 类似，但仅当成功结果显式 `bail=true` 时提前成功结束 |
| waterfall | DB 内实现受限瀑布：按顺序传递 acc/error；**不提供同步 next 调用栈**，该限制与 V24/Cordis 一致 |

**终止记账与结果聚合分离**：`succeeded/failed/not_sent/unknown/cancelled` 都是 terminal child，均计入 dispatch 的 terminal-child 计数；`unknown` 不参与成功结果聚合，但不得阻止 parallel/join 屏障终止。

- planned listener 集合在 dispatch commit 时冻结；dispatch 运行期间新注册的 listener 进入下一次 dispatch，不改变当前屏障；
- parallel/join 的完成条件是 `terminal_child_count == planned_listener_count`；
- child 崩溃未结算时，由 recovery scanner 在 owner stop/lease expiry + grace 后将其显式记为 `unknown`，不得永久等待；
- 结果判定：全部 succeeded→`complete`；无 unknown 但有 failed/not_sent/cancelled→`partial`；任一 unknown→`blocked_unknown`；
- serial/bail 遇到 failed 按模式短路；遇到 unknown 立即停止后续普通调用并进入 `blocked_unknown`；
- serial/bail 只派生下一个未调用 ordinal；短路或 unknown 时结算该 dispatch，不再派生；未创建的 ordinal 不是 `not_sent` 行；`terminal_child_count == planned_listener_count` 不用于 serial/bail；
- event dispatch 的 aggregate 返回调用方 fiber，不直接成为 model tool result；若某个 tool 内部使用 event fan-out，必须把 aggregate 封装成单一 pin-scoped tool envelope 后返回 model；
- tool envelope 必须包含 `tool_result`、成功值或 failed/not_sent/unknown/cancelled 摘要和 debt ids；`blocked_unknown` 不返回伪造 tool success。

### 5.7 Run

- `run_start` 创建 run、run pins 和首个 model effect；
- model/tool settlement 按冻结 contract 和 digest 校验；
- tool batch 在全部 sibling terminal 之后才决定出口；出口见下条，不在未知 sibling 上生成成功 continuation；
- terminal seal 的 pin 释放见下面的 drain/seal 句；provider activation pins 保留；
- budget exhaustion、model failure、final 都是显式 terminal 路径。

`DriverPort` 最小合同：

```text
step(run_id, allow_dispatch) -> {effect_id, attempt, fence, dispatch?}
complete(run_id, token, outcome) -> receipt
observe(run_id) -> authoritative snapshot
recover(run_id) -> recovery plan
```

- in-flight 集合包含 ready/claimed model_call、tool_call、listener_call 与未 resolved ExternalObligation；
- tool batch：任一 sibling 为 unknown → run 进入 `blocked_unknown`。无 unknown 但有 failed/not_sent/cancelled → 一条失败 envelope 回到 model，run 保持 `running`，除非同时命中已写明的 budget exhaustion、model failure 或 final。event fan-out 仍按 §5.6 收口，本条只约束 tool batch；
- emit 的“不等待”只适用于 emit effect 自身的结算，不适用于 run 的 drain 或 seal。ready 和 claimed 的 `listener_call` 仍按既有规则纳入 drain；claimed child 必须到达终局。seal 不得释放仍在使用的 run pin，也不得早于仍持有该 pin 的 teardown 与 child 的终局。本版不支持从父 run 脱离的 child；
- continuation 与 drain 使用同一 run lock/authority transaction，禁止并行写入。

**Seal、debt 与 successor：** debt 插入、seal、pin 释放、`ready` 翻转和 successor 创建共用同一 run 锁。阻塞 successor 的 debt 在锁内将 `ready` 置为 false 后才可见；创建 successor 时须在该锁内重验 `ready` 和阻塞条件，不得使用锁外读到的 `ready=true`。

- 未结清的 `cleanup` 和已发布终态上尚未处理完成的追加 resolution 不阻止发布终态，但阻止创建 successor。已完成的 resolution 记录本身不再阻塞。
- `accepted_unknown` 在 resolved 前阻止创建 successor。
- `dispatch`、`inverse`、`compensation`、`execution`、`settlement` 的 open 或 reconciling debt 阻止 `ready=true`，因而阻止创建 successor；终态仍按既有生命周期规则决定。
- `delivery` 未交付只阻止声明交付完成，本身不阻止发布终态、置 `ready=true` 或创建 successor。终态、`ready` 或 successor 均不是交付完成的证据。

已发布的 terminal 和 `barrier_digest` 不因后续 debt 或追加 resolution 改写。

### 5.8 Debt Ledger

`v29_cordis.debts` 是 Cordis 内唯一债务账本，写者是 Cordis command executor。字段至少包括：

```text
debt_id, kind, state, principal, fiber_id, episode_id, run_id,
effect_id, external_obligation_id?, evidence_ref?, reason_code,
created_at, updated_at, resolved_at, resolution_ref?
```

- `kind ∈ delivery | dispatch | inverse | compensation | execution | cleanup | settlement`；
- `state ∈ open | reconciling | resolved | accepted_unknown`；
- V25 residual debt 必须通过 `external_obligation_id` 引用，不在 Cordis 复制第二份外部 outcome；
- unknown dispatch child、inverse failure、compensation failure、cleanup debt 都在此登记；
- `accepted_unknown` 只由 operator `debt_resolve` 带 `accepted_unknown` resolution 写入，表示风险被显式接受但 outcome 不改写；它仍阻塞 dispose，并在 resolved 前阻止创建 successor。`ready` 与 successor 的锁内重验见 §5.7；
- resolved 必须带 receipt/evidence/operator 审批引用，append-only 保留历史。

---

## 6. pgagent_wasm 多语言执行层

### 6.1 WIT/ABI v1

G5 冻结 core world（zero-import）：

```wit
package pgagent:fiber-core@1.0.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

G7 冻结 host world（在 core 通过后开放）：

```wit
package pgagent:fiber-host@1.1.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
  import invoke: func(handle: u64, op: string, payload: list<u8>)
      -> result<list<u8>, string>;
  import query: func(handle: u64, params: list<u8>)
      -> result<list<u8>, string>;
}
```

- G5 只批准 `fiber-core@1.0.0`；G7 才批准 `fiber-host@1.1.0`，不允许 core artifact 静默获得 host import；
- 未知 import/export 在 load 时拒绝；
- canonical ABI、string encoding、return area 规则必须由 wasm-tools 固定版本校验并写入向量；
- envelope 使用版本化 deterministic CBOR profile；不得依赖宿主语言 JSON 序列化。profile 字节由 G0 冻结；未冻结前不得从 JSON 推断 CBOR。

### 6.2 执行语义

- 每个 step、每个 attempt 使用 fresh Store/Instance；
- 可共享不可变 Engine、Component、编译缓存；
- WASI 默认全关；
- guest 不能直接写库、联网、读文件或获取环境；
- 普通 trap/业务错误转 typed error；QUERY_CANCELED/FATAL/外层 abort 必须在最外层重抛；
- PG ERROR 不得穿透 wasmtime/Rust 栈帧；host import 内部使用子事务 + PG_TRY/PG_CATCH。

### 6.3 Artifact Trust Chain

执行前必须验证：

1. `logical_artifact_id` 与 source/descriptor digest；
2. ABI/world/language/entrypoint；
3. `build_id` 对应的 cwasm/engine/compiler 坐标；
4. `approval_id` 的 logical_artifact_id、approved_builder_identity、policy；
5. `attestation_id` 与同一 build_id/approval_id/builder/cwasm 的绑定；
6. 当前 engine 能安全反序列化该 build。

任一环节失败不得进入 guest，也不得伪造完整 step receipt。

### 6.4 预算

budget 至少包含：

- wall_clock_deadline；
- fuel；
- guest memory/table；
- host SQL time/rows/bytes；
- input/output/serialization bytes；
- compile/instantiation time；
- max nesting depth。

嵌套调用使用 meet：deadline 取较早、数值帽取较小、capability 取交集，子用量计入父余额。库内 wall-clock 仅为 coarse epoch；硬墙钟需求拒绝或路由 V25 external executor。

| 资源 | 强制强度 | 机制 | G5 必须证明 |
|---|---|---|---|
| fuel | hard in-guest work bound | wasmtime fuel | 耗尽即 trap，fresh attempt 不继承 |
| guest memory/table | hard Store limit | ResourceLimiter + 初始内存计入 | 超限在实例化/执行前失败关闭 |
| input/output/serialization bytes | hard admission/output cap | host 编解码边界 | 超限零 guest 或零发布 |
| compile/instantiation | hard admission cap；in-progress best-effort | 编译队列/并发/尺寸上限 + 计时拒绝 | 超限在 admission 拒绝；不承诺 mid-compile 硬中断 |
| host SQL time | cooperative + outer cancel fallback，非 hard per-call | query handle deadline/statement_timeout | 超时按 QUERY_CANCELED 外层失败；硬 deadline 路由 V25 或拒绝 |
| nesting depth | hard | host callback 计数 | 超限拒绝，无重入爆炸 |
| wall-clock | coarse/best-effort | epoch ticker | 不承诺 hard bound；取消优先传播 |
| RSS/native heap | 观测/运维帽，非 hard guest limit | backend 采样/进程治理 | 只报告实测，不冒充 guest 硬限制 |

任何标为 hard 的项若无对应故障向量，G5 不得通过；标为 coarse/observed 的项必须在公开文档和 receipt 中保持同一口径。

### 6.5 多语言矩阵

首批要求：

| 语言 | 目标 | 当前参考 |
|---|---|---|
| C17 | 首发必需，低层 ABI 基准 | W6 已有 spike |
| Rust | 首发必需，主机生态与 cargo-component | 仅有方向性设计，无 V29 可直接复用的 wasm pipeline；G6 必须新建 |
| JS/TS | 首发必需，唯一非 LLVM 独立生态前端 | jco 仅为候选路线，尚无 V29 spike；G6 只证明 core world 纯字节 step，invoke/query 在 G7 验证 |
| C++20 | 推荐扩展，不计入最小通过集 | W6 已有 spike |
| Swift Embedded | 战略备选，不作为首发门槛 | 保留最小 spike；Foundation/Codable 与工具链成熟后单独立项 |

最小通过集中的每种语言必须提供：toolchain lock、build script、golden corpus、ABI negative、artifact digest、compiler options、CI 复现入口；推荐扩展语言不计入 G6 硬门槛。

---

## 7. Host Import、Capability 与 Reentry

### 7.1 Capability Handle

- host 签发不透明、不可伪造、绑定执行上下文的 handle；
- handle 至少绑定：principal、run/effect/attempt、fiber/episode、allowed op、resource scope、expiry、budget；
- SQL 函数名不是 capability；
- callback 注册是特权安装操作，与 artifact approval 同级审计。

### 7.2 Query Handle

- 只允许预注册只读查询；
- 绑定 SQL digest、参数 schema、返回 schema、search_path、RLS、time/row/byte cap；
- 禁止任意 SQL、多语句、写 CTE、volatile/危险函数、未声明身份切换；
- host import 事务统一使用 REPEATABLE READ；query 在调用者事务快照内执行，内部子事务继承同一快照；
- 若部署无法保证 snapshot 继承或需要跨 host import 的 READ COMMITTED 新快照，必须 fail-closed 或显式创建新的 execution/attempt，不得在 receipt 中声称同一快照；
- 每次查询写 query log：handle digest、params hash、result hash、row/bytes、snapshot evidence。

### 7.3 Invoke 与 Reentry

- 同步 `invoke` 只允许 wasm-body provider；process/provider 外部目标返回 `external_target_requires_commit` intent，当前 step 必须结束并提交父事务，host 在 post-commit V25 dispatch 后创建新 step/attempt 继续，不得在 guest 等待期间持有 PG 事务；
- 对**纯库内 wasm 调用树**，子步局部失败回滚局部 effect，typed error 返回父步；父步失败或外层 abort 时整棵库内逻辑树回滚；
- 对 **V25 外部 child**，其 intent/boundary/evidence/settlement 是独立 durable 事实，父事务回滚不能撤销已发生的外部动作；adapter 必须在 boundary/execute 前独立提交 `ExternalObligation`，绑定 Cordis effect/run/episode 与 V25 external_execution_id。父步失败后由 `ExternalObligationReconciler` 扫描该记录，进入 compensation 或保留 committed/unknown debt；不得依赖父事务内的 Cordis receipt 保存归因，也不得宣称整树原子回滚；
- 失败诊断 receipt 写在子错误边界之外、外层事务之内；
- 嵌套深度与预算必须有硬上限；多 key 调用按 canonical key 顺序预取锁，无法预取时禁止嵌套扩张并失败关闭；
- 未通过 reentry 矩阵前，host import 保持关闭。G7 必须获准改 G5 native，至少包括 linker、回调错误防火墙和同 backend 重入。不要把实重入证明留在 G5。

---

## 8. V25 强制外部执行后端

### 8.1 适用范围

Cordis 和 Agent Runtime 不得直接 spawn 或调用 provider。process body 与 gateway 受管外部 IO 经 V25。v1 只控制 one-shot 启动：路径、env、cwd、fd、process group、timeout。子进程随后的网络、文件和 exec 不逐项经过 V25，v1 不写成已隔离。部署若要求该隔离，profile 在可验证控制冻结前不得启用。

### 8.2 PostgreSQL LedgerPort

V29 新增 `v29_exec` sidecar schema，至少包括：

- owner incarnation；
- execution attempt；
- authorization expiry；
- dispatch boundary；
- settle receipt；
- evidence index；
- debt/quarantine；
- ExternalObligation（Cordis effect/run/episode 与 V25 external_execution_id 的持久归因）；
- exact wire 或确定性重建快照。

`LedgerPort` 实现 `claim/commit_boundary/revalidate/settle/reconcile_original/reread_record/reread_boundary`，`OwnerLedgerPort` 额外实现 `record_outcome_receipt/probe_visibility/active_owner_incarnation/reread_core_state`。

**该接缝是 G0/G1 的前置合同，不是 G3 的普通实现任务。** G0 必须冻结 `v29-exec-seam/v1`：canonical adapter envelope、字段所有权、角色、状态迁移、replay/conflict、outcome 映射、retry policy 翻译、evidence/receipt 写入顺序和版本兼容矩阵。G1 必须用 V25 core conformance 验证 adapter 的形状与失败语义；G3 才实现真实 PostgreSQL adapter。adapter 必须复用或证明与 V25 core port semantics 一致，不得在 V29 内重新实现一套 fencing/receipt/retry 规则。

### 8.3 Dispatch 顺序

0. adapter 预生成 `external_execution_id`，通过 `ExternalObligationService.create` 独立提交 Cordis 归因；此后 V25 claim 只能使用该 identity；
1. `claim` 短事务与 reconciler 的原动作 `resolved_not_sent` 共享同一个 obligation-state CAS/线性化点：写 V25 intent 与 CAS fence 之前，在同一事务内要求 obligation 仍为 `planned` 并推进其 generation；该 CAS 失败则不得 claim。提交后返回单次 permit；
2. 校验 permit、artifact、input digest、retry policy 与 process profile；
3. 第二个短事务提交 boundary，原子消费 permit；
4. 确认 boundary 可见；
5. 进入 IdleGuard，确认所有受控连接 IDLE；guard 保持到外部动作结束，期间禁止其他任务借用这些连接；
6. 用 ledger 时间样本计算保守剩余 lease；
7. 动作紧前 revalidate；
8. 执行唯一一次外部动作；
9. guard 保持期间追加本地 observation evidence 与 ToolResultRecord（不得借用 DB 连接）；
10. 外部动作与本地 evidence 完成后退出 IdleGuard；
11. 在新短事务写 PG evidence index、ToolResultRecord、`record_outcome_receipt`、obligation evidence_ready/settled 与 settle/reconcile。

claim 前崩溃只留下 planned obligation。reconciler 只有在上述同一 obligation-state CAS/线性化点胜出时，才可把该 obligation 标为 `resolved_not_sent`；这次提交同时关闭迟到的首次 claim，此后不得再产生 V25 claim 或 boundary。首次 claim 一旦在该点提交，reconciler 不得再因 ledger 无 record 标 `resolved_not_sent`，必须重读已提交的 V25 record 并按其核验、结算。已有 claim、尚未 committed boundary 时，`known_not_sent` 与 `commit_boundary` 在 V25 fence 上互斥，不能改走无 record 的 `resolved_not_sent`。claim 已提交但 obligation 不存在的情况仍由 pre-generated identity 与 create-before-claim 协议排除。obligation 状态只由 ExternalObligationService 写，V25 ledger 只由 LedgerPort 写。

无 committed boundary 不得外呼；ACK loss 只重读 ledger；successor 只能 reconcile original，不得重新 dispatch 原 attempt。

### 8.4 Cordis↔V25 Adapter

adapter 负责：

- Cordis effect/attempt/fence ↔ V25 execution/attempt/original fence/current auth；
- pin/contract/digest ↔ ProcessDescriptor/ArtifactRef；
- run/episode owner ↔ V25 owner incarnation；
- V25 core 三态在 V29 接缝中拆为四标签：`responded_ok → Cordis succeeded`；`responded_error → failed`；`known_not_sent → not_sent`；`send_uncertain → unknown`。这是 wire 标签拆分，不改变 V25 三态语义；
- inverse/compensation ↔ V25 debt/recovery。

`v29-exec-seam/v1` 必须冻结以下内容：

1. **canonical bytes**：adapter request/response 的封闭 schema、排序、digest domain；
2. **字段所有权**：Cordis 拥有组合身份与生命周期，V25 拥有外部执行身份、boundary、outcome 与 evidence；adapter 不得复制权威字段形成双写；
3. **单一 writer**：每个 receipt 只有一个写者；Cordis effect settlement 必须引用 V25 receipt，不得独立改写外部 outcome；
4. **写入顺序**：intent → boundary → execute → evidence → V25 settle → Cordis settlement/projection；
5. **replay/conflict**：同 identity/digest 返回原 receipt；同 key 异内容 conflict；stale fence 零写；
6. **retry policy**：只有账本批准的版本化策略可创建新 attempt；adapter 不得推断自动重试。v1 不得假设 backend 去重；账本 `idempotency_key` 不证明对端收到该键，`reservation` 也不是跨 attempt 去重键。依赖对端去重才安全的策略，必须在获批 descriptor 中指明现有 wire 合同中承载去重键的字段，确认该键在各 attempt 上的字节相同，并写明对端对同键不重复执行的保证。缺任一条件即拒绝该策略；满足条件也不新增重发许可。有可信负证据的 `known_not_sent` 仍可按现有安全类开新 attempt；`send_uncertain` 仍为 `UNKNOWN_DEBT`，不得自动重发。v1 帧字段闭集不变，不纳入 r2 `acquire` / `inspect`；
7. **版本兼容**：seam、V25 core、Cordis schema 的兼容矩阵与 fail-closed 升级规则。

`v29-exec-seam/v1` 的公共 envelope 固定为：

```text
request  = {v:1, request_key, method, obligation_id?, expected_version?, payload}
response = {v:1, ok, disposition, obligation?, receipt?, error?}
```

- `method` 闭集为 LedgerPort/OwnerLedgerPort/ExternalObligationService 的 G0 冻结方法；未知方法 `invalid_args`；
- `disposition ∈ committed | replay | conflict | stale | unknown`；CAS 失败为 `stale + stale_generation`，非法状态为 `stale + invalid_state`；
- `record_outcome_receipt` 只写原 attempt 的 outcome receipt，`settle` 只消费已 visible receipt；二者不得颠倒；
- payload 字段按方法封闭，identity/policy binding immutable；G0 输出必须包含逐方法 JSON Schema 与 golden vectors。

V25 core 不理解 fiber/episode/pin；adapter 不得把这些组合词注入 core。

### 8.5 Evidence 与 Debt

V29 明确两类存储，不能混称：

1. **V25 observation evidence**：保持 V25 `EvidenceStore` 合同，同主机 append-only JSONL、0700/0600、O_EXCL 初始创建；partial append/unreadable/digest mismatch fail-closed。G1 必须重新验证 EvidenceStore port conformance。
2. **Content-addressed immutable store**：保存 artifact/source/cwasm 和可选 evidence payload 字节；PG 保存 digest、offset/length、可见性、保留和结算状态。CAS 不替代 V25 observation evidence 的 append-only 语义。

**权威划分**：PostgreSQL 权威记录 evidence 的 identity、digest、visibility、retention 和 settlement；CAS 权威保存不可变字节。store 丢失时，只允许从已保存的 exact request/input 和确定性规则重建**请求字节**；外部响应/观察字节不可重建，不得合成 evidence。

**恢复与 absence（§8.5、§10.3、§12 同一句）：** owner generation 连续、仍使用同一本权威账本、未跨 PG 恢复点且 evidence store 无断档时，沿用同世代重读规则；PG 恢复、JSONL/CAS 与 PG 不一致或 owner generation 不连续后，dispatch 默认关闭，缺行不得作为未发送的证据；若外呼可能已经发生且恢复后的账本不能权威判明其结局，则对尚无不可变结局的 dispatch 记 `unknown` 并隔离，不得判为 not-sent；已有不可变 settled 或 published outcome 的，保留原结局，缺字节只追加 debt 或 quarantine，不改为 `unknown`、不重发；重新开放 dispatch 前，必须在 restore epoch 内对账确认 PG 恢复点、evidence 高水位和 owner generation。W9 committed-branch 仍是证据项，不补写成定理。

- `ToolResultRecord` 由 V25OwnerRuntime 在 guard 内先写本地 append-only buffer，exit guard 后在同一 settle 事务写入 `v29_exec`；绑定 external_execution_id/attempt/effect_id，保存规范化 tool value 或 exact response bytes + digest；Cordis settlement 后通过 PG record 恢复 model input，不得重发；
- 本地 ToolResultRecord buffer 必须 fsync 后在 guard 退出；crash recovery 读取 buffer、校验 attempt/digest 后提升为 PG record，再 settle；尚无不可变结局时，buffer 缺失/损坏则保持 unknown，不得重发或合成结果。已有不可变 settled 或 published outcome 的，保留原结局，缺字节只追加 debt 或 quarantine，不改为 `unknown`、不重发；
- cleanup pending/unknown 进入 `v29_cordis.debts`，通过 ExternalObligation 关联 V25 residual debt；不因 run terminal 清除。

### 8.6 Process Profile

首发只支持 `v25-process-invoke-v1` one-shot：

- 绝对 interpreter/launcher/artifact；
- 无 shell/PATH；
- exact env/cwd/resource；
- verified-bytes 私有 fd；
- script launch 仅在 interpreter/runtime 与 cwd 根目录由 admin 拥有、service/plugin UID 不可写、canonical 组件无 symlink 时允许；平台无法提供可信根校验时 script mode fail-closed；
- process group cleanup；
- stdout/stderr/timeout/signal 分类；
- executable mode 在未闭合 runtime 替换窗口前 fail-closed。

daemon、prepare/release/inspect、多 host 不属于首版。

**V29 Process Profile Contract v1（继承 V25 frame v2）**（request canonical JSON + exactly one LF，response strict JSON + exactly one LF，request ≤1MiB，response ≤64KiB）：

```text
request  = {v:2, operation:"invoke", tool:<descriptor.tool>, reservation, args:{input:<object>, ...closed args}}
response = {v:2, ok:true, result:{value:<any>, meta?:{wall_ms:<nonnegative safe int>}}}
response = {v:2, ok:false, error:{code:<lowercase identifier 1..64 bytes>, message:<≤1024 UTF-8 bytes>}}  # exit 3
```

- request 必须是 canonical JSON + exactly one LF；response 只要求 strict JSON + exactly one LF，不要求 response canonical bytes；
- request/response 顶层键闭集，拒绝重复键、浮点、`-0`、BOM、NaN/Infinity、非法常量、未知字段、额外帧、非法 UTF-8；整数必须为 safe integer；`tool` 必须与批准 descriptor 一致，不能由 op name 替换；
- reservation 1..256 UTF-8 bytes，首字符 ASCII 字母/数字，其余仅 `[A-Za-z0-9._:@-]`；tool 1..128 bytes，匹配 `^[a-z][a-z0-9_.-]{0,127}$` 且不得为 `agent.spawn`；
- JSON depth ≤64、单对象 keys ≤1024、总 keys ≤4096；args 必须通过 descriptor-closed schema；response value 受同一 strict JSON 限制；
- stderr 保留上限固定为 16KiB，descriptor 更小值优先；stdout 使用 `min(descriptor_cap, 64KiB)`，超限后继续 drain 并按 V25 分类清理进程，不得提前遗留子进程；
- request/response byte cap 包含 terminal LF；response 允许空 `meta={}`，拒绝 lone surrogate escape；所有 at-limit/over-limit 向量必须在真实 owner→process 路径运行；
- reservation 必须精确为 `v25:<external_execution_id>:<attempt>`；它不是跨 attempt 去重键（§8.4）。Cordis pin-scoped op 映射到 descriptor 批准的 `args.input.op`，不进入 reservation；
- V29 在 descriptor admission 强制 `input` 为 object；这是 V29 的有意收窄，非 object input 在安装/批准阶段拒绝；
- 生成 outbound frame 后、boundary/dispatch 前必须重新执行完整 byte/shape 校验；非法请求零 spawn；
- error.code 继承 V25 校验：`^[a-z][a-z0-9_]{0,63}$`；不是有限枚举；
- `known_not_sent/responded/send_uncertain` 分类沿用 V25，stderr truncation 与 cleanup debt 作为 metadata 保留。

### 8.7 ExternalObligation 状态与对账

`v29_exec.external_obligations` 状态闭集：

```text
planned → boundary_committed → executing → evidence_ready → settled
planned → visibility_unknown → boundary_committed | resolved_not_sent | unknown
planned → resolved_not_sent（与首次 claim 共享 obligation-state CAS）
visibility_unknown → resolved_not_sent（确认无 claim 且无 boundary，且与首次 claim 共享的 obligation-state CAS 胜出）
boundary_committed/executing/visibility_unknown → unknown
evidence_ready → settled | compensating
settled → resolved | compensating
unknown → settled（仅 V25 原 attempt 尚未 terminal settle）| resolved（仅 annotate）| compensating | unknown
compensating → resolved | unknown | compensation_not_sent
compensation_not_sent → compensating（仅当既有 3 次 compensation attempt / 5min 预算未耗尽）
```

- `ExternalObligationService` 是 obligation state 的唯一数据库写者，属于 Cordis 执行接缝服务；adapter/reconciler/operator 都通过 `v29-obligation-api/v1`，不直接写表；
- Service API：`create / mark_boundary_committed / mark_executing / mark_evidence_ready / mark_settled / mark_visibility_unknown / mark_unknown / start_compensation / mark_compensated / mark_compensation_failed / mark_compensation_not_sent / mark_not_sent / resolve / classify_visibility / reconcile_orphan / get`；请求/响应使用 `v29-obligation-api/v1` canonical envelope，CAS 失败返回 `stale_generation`，同 request_key 重放不重复状态迁移；
- `mark_not_sent` 只把原动作 obligation 写成 `resolved_not_sent`，且必须走与首次 claim 共享的 obligation-state CAS；`not_sent` 只是 Cordis Effect.status，不是 obligation state。`compensating` 不得调用 `mark_not_sent`；
- `mark_compensation_not_sent` 把 obligation 写成 `compensation_not_sent`。该状态只表示当前 compensation attempt 未发送，不是原动作的 `resolved_not_sent`：不把 Cordis effect 改为 `not_sent`，不清除已提交的原 boundary，不把原 debt 标成 resolved。debt 保持 open；预算未耗尽时可再进入 compensating，预算耗尽则 run→blocked_unknown；
- adapter 在 V25 claim 前调用 create，boundary 后 mark_boundary_committed，execute 前 mark_executing，evidence 后 mark_evidence_ready，settle 后 mark_settled；reconciler 只调用 reconcile_orphan；
- `v29-obligation-api/v1` 请求/响应字段闭集；未知字段/方法返回 `invalid_args`，CAS 版本冲突返回 `stale_generation`，非法状态迁移返回 `invalid_state`；identity、original execution、policy binding 字段 immutable；
- scanner cadence=5s，lease=30s；同一 obligation 同时只有一个有效 reconciler owner；
- `DebtRecord.external_obligation_id` 必须指向有效 obligation，resolved debt 必须带 obligation terminal receipt。

下表“确认无 record → `resolved_not_sent`”只在 §8.5 的同世代重读条件成立时适用。恢复或断档后，缺行不得作为未发送的证据。

| 观察 | 动作 |
|---|---|
| obligation=planned，确认 V25 record 不存在，父已失败 | 仅当与首次 claim 共享的 obligation-state CAS 胜出时，Service 标记 resolved_not_sent，Cordis effect→not_sent；CAS 失败则重读，不得伪造 V25 intent，也不得覆盖已提交的 claim |
| obligation=planned，V25 record=CLAIMED 且无 committed boundary | 与 `commit_boundary` 互斥后，V25 settle `known_not_sent`，obligation→resolved_not_sent，Cordis effect→not_sent；不得在 boundary 已提交后改标未发送 |
| obligation=planned，V25 ledger 不可读/可见性未知 | obligation→visibility_unknown，禁止外呼与补偿猜测 |
| obligation=planned/visibility_unknown，boundary 可见性未知 | obligation→visibility_unknown，禁止外呼与补偿猜测；operator `obligation_reconcile` 只提供 evidence_ref，Service 重读 V25 ledger 后分类：确认无 claim 且无 boundary，并且与首次 claim 共享的 obligation-state CAS 胜出→resolved_not_sent；确认 boundary→boundary_committed；仍不可判定→unknown |
| boundary_committed，无 execute 证据 | obligation→unknown，debt open，禁止自动重发 |
| evidence_ready，父已失败 | 原身份 settle；obligation→settled；按 compensation policy 进入 compensating 或 resolved |
| settled，父已失败 | 不重复执行；obligation→resolved 或 compensating |
| compensating 成功 | obligation→resolved，debt→resolved，run→terminal_failure |
| compensating 失败/unknown | obligation→unknown，debt 保持 open，run→blocked_unknown |
| compensation attempt 确认未发送 | obligation→compensation_not_sent；不把原 effect 改为 not_sent，原 boundary 与 debt 保留；预算未耗尽可再 compensating，耗尽则 run→blocked_unknown |

**Compensation 安全限制**：

- `unknown → compensating` 只允许 policy 声明 `unknown_safe=true` 且补偿动作对“原动作未发生”可证明 no-op/幂等；否则必须保持 unknown；
- 每个 obligation 最多 3 次 compensation attempt、总墙钟 5min；新 request_key 不重置预算；
- compensation 必须通过 V25，拥有独立 `compensation_execution_id/attempt/boundary/evidence`，不得复用原执行身份；
- `approval_required=true` 的 policy 禁止自动进入 compensating，必须 operator `run_compensate`。参数非法、`policy_mismatch` 或状态不允许时，不插入 attempt、不扣预算、不写 receipt，返回 `disposition=invalid`。`error.code` 仍取已有最具体的一项：参数非法为 `invalid_args`，`policy_mismatch` 保持 `policy_mismatch`，状态不允许为 `invalid_state`；不并成同一个 code。在尚有 admission 预算时，若 admission 检查发现批准缺失、已撤销或已过期，则在同一事务中插入 compensation attempt、计入既有的 3 次 / 5min 预算，并写入 `ok=false`、`error.code=approval_invalid`、`disposition=committed` 的失败回执。该拒绝不消耗 execute attempt，不改写原 obligation 或 debt；`known_not_sent` 仍只落在 compensation attempt。对同一 obligation，按 §9.1 判定为同一请求的重放只返回原回执，不插第二行、不再扣预算；异 payload 仍为 conflict。该提交的 ACK 丢失按 §9.1 处理；
- 补偿批准的到期、撤销与 boundary 消费使用两个明确检查点，不再承诺“撤销或过期先于 COMMIT 则零 boundary”。持锁检查点：boundary 事务锁定 obligation、approval 与 policy 直到本事务结束，在该点重验 approval 的 `run_id/obligation_id/compensation_policy_id` 与当前执行完全一致、尚未撤销，并按该检查点可见的时刻尚未过期，然后在同一事务写 boundary、消费 approval。绑定不匹配，或该检查点已观察到撤销，则本事务零 boundary，原 obligation/debt 不变。到期只在这个检查点判断，不在之后的 COMMIT 时刻重判；检查通过后、COMMIT 前墙上时钟到期，仍允许提交已通过检查的 boundary。动作紧前检查点：执行者在外部动作前用保守时间上界再次检查该批准的有效期与 lease；不通过则不发起动作，保留已提交 boundary，只有可信负证据才把该 compensation attempt 结算为 `known_not_sent` / `compensation_not_sent`。boundary 提交之后的撤销或到期不撤回已提交 boundary，也不把原 obligation 改成 `resolved_not_sent`；
- 撤销与 boundary 消费在同一 approval 行上串行化，冲突写锁持有至事务结束；撤销事务结束且其提交结果可确认前，不得返回确定的撤销结果。到期仍按本节既有两段检查点处理，不另写到期机制；
- G3 必须覆盖自动拒绝、admission 后撤销、持锁检查点已过期、检查通过后 COMMIT 前到期、COMMIT 后动作前到期、boundary-first/撤销后到；

### 8.8 V25 Owner 与调用链

V29 在 L0b 设置同进程 `V25OwnerRuntime`，固定为 Rust crate + Python FFI binding（不是 daemon、不是独立 service）；它是 DispatchPermit 与 IdleGuard 的唯一持有者，L3 只通过 Cordis DriverPort/ExecutionPort 间接调用：

```text
Cordis Command/DriverPort
  → ExecutionPort（版本化窄接口，只传 canonical bytes/identity）
  → V25OwnerRuntime
      claim → permit custody → commit_boundary → IdleGuard
      → Executor.invoke → evidence append → settle/reconcile
```

- DispatchPermit 不序列化、不跨 SQL/API 边界；ExecutionPort 只在同进程内调用 OwnerRuntime；
- Cordis 不 import V25 core 类型，只依赖 `v29-exec-seam/v1`；
- OwnerRuntime 负责任务队列、单 active incarnation、lease/fence、recovery scan、metrics；
- process/wasm/provider executor 只实现 V25 Executor 端口，不能自行 claim 或 settle；
- 首版允许同进程单 owner；跨进程 Owner IPC 是后续里程碑，不在 G3 范围。

**Permit custody**：G3 将审核过的 `v25-core` 源码 vendor 到 `v29/exec/native/v25-core/`，仅增加 crate 内可信 `issue_permit/consume_permit` 构造/消费入口；permit 仍不可克隆、不可序列化、不可跨 SQL/API。生产路径禁止 FakeLedger。G3 必须运行 V25 E1 vectors 与新增 permit custody 负例。

---

## 9. Agent Runtime 与公共会话 API

### 9.1 六动词公共合同

所有写命令携带 `request_key`；同键同 canonical payload 返回原 receipt，异 payload conflict，结果 unknown 保留原 key 对账。principal 来自已验证身份，不能由 payload 自提权。

| API | 请求关键字段 | 行为 |
|---|---|---|
| `start` | principal、client_session_key、input、budget、request_key、endpoint/catalog | 确定性派生 session_id；在单事务内创建首个 run 与 session binding |
| `poll` | principal、session_id、cursor? | resolve binding；返回权威 snapshot、有界事件窗口、下一 cursor |
| `wait` | principal、session_id、cursor、timeout_ms | 检查→订阅→权威重读；timeout 返回 `ok=true` 与当前 snapshot |
| `cancel` | principal、session_id、expected_run_id、expected_generation、request_key | 原子取消当前 run；受理不等于 provider 已停止 |
| `steer` | principal、session_id、instruction、expected_run_id、expected_generation、successor_input、successor_budget、request_key | active 走 run steer；terminal 在同一事务创建 successor 并切换 binding |
| `respond` | principal、session_id、interaction_id、response、expected_run_id、expected_generation、request_key | 精确匹配 waiting interaction；不伪造模型响应 |

**Generation 与 key 语义**：

- `expected_generation` 是当前 run 的 `driving_generation`；`driving_generation` 在每次被接受的 run 级 cancel/steer/respond 推进时递增，`binding_generation` 只在 terminal successor 切换时递增，二者不可互换；
- `session_id` 仍由 UUIDv5 在既有固定 namespace 下生成，名称字节为 `canonical_json([principal, client_session_key])` 的 UTF-8 字节。两段均不做 normalization，且必须能从名称字节唯一恢复有序的两段输入。不把 `session_id` 改成 JSON 文本，也不改 namespace；
- `request_key` 是 principal 级幂等键；`client_session_key` 是 session 身份输入。同 request_key 异 payload conflict；同 client_session_key 已存在 binding 时，新 request_key 返回 `session_exists/conflict`，不得创建第二 session；
- 并发重复 start 由 advisory lock 串行化，后到者只做 exact replay 或 conflict；
- `successor_input/successor_budget` 在 active/terminal 分支都必须是 canonical payload 的一部分；active 分支不消费其语义，但不能从 digest 中省略。

**Request receipt 持久化规则**：`disposition=unknown` 只表示这次提交不可见。同键在事务锁或等价唯一约束上先读已提交回执：有则 replay；没有且无仍能提交的前序事务，才准入一次。不得用补写 pending 覆盖成功回执。只有权威读到已提交 pending 时，同键才固定返回该 pending 且不得重执行；终局只追加 linked terminal receipt，原 pending 不改写。未确认且无回执时 `request` 缺省。`committed` 与确定性 durable failure 仍写 receipt。零写的 `invalid`、pre-identity、`teardown_*`、临时 `stale` 仍不写 receipt。已写 receipt 的同键异 payload 返回 `conflict`。同键同 payload 在终局回执已存在时按既有 replay 返回该回执。

**响应信封 v1**：

```text
{
  v, ok, disposition, session_id?, run_id?, binding_generation?,
  snapshot?, cursor?, events?, window_start?, wake?, delivery?, control?, debt?, request?, result?, error
}
```

- 顶层字段闭集；未知字段拒绝。`v=1`；`error` 必须存在，成功时为 `null`。
- `disposition ∈ committed | replay | conflict | stale | invalid | unknown`；读动词成功使用 `committed`，wait timeout 也是 `committed + wake.ready=false`。
- `ok=true` 必须 `error=null`；`ok=false` 必须带非 null `error`。`replay` 可保留首次已持久化回执的非 ok 错误；`conflict/stale/invalid/unknown` 均为 `ok=false`。
- `delivery ∈ accepted | not_dispatched | delivery_uncertain`，只描述 runtime 交付，不改变持久 disposition。
- `snapshot` 在 accepted session write 与成功 read 中必填；`cursor` 在成功 poll/wait 中必填；`wake` 在 wait 中必填，其他动词默认缺省。
- `session_id/run_id/binding_generation` 在 session verb 已解析身份后必填；invalid/pre-identity 与 operator verb 可缺省。`result` 只用于 operator verb。
- `events` 在成功 poll/wait 中出现，元素为 `{global_seq, entity_type, entity_id, seq, kind, payload_digest}`，按 global_seq 升序，最多 64 条；`window_start` 在 cursor_expired 时返回当前全局可读起始 global_seq；
- `control = {cancel_requested: bool, cancel_accepted: bool, provider_interrupted: bool, run_terminal: bool, operator_action_required?: obligation_reconcile|run_reconcile|run_compensate|run_cancel|barrier_resolve|debt_resolve|request_resolve}`，在 cancel、terminal、blocked_unknown、compensating 响应中必填，其他响应可缺省；新增值必须升 envelope 版本；
- `wake = {ready: bool, reason: terminal|interaction|epoch|event|none}`，wait 必填，其他动词默认缺省。
- `delivery` 在写动词成功/unknown 时出现，读动词默认缺省。
- `debt = {open_debt_ids: string[], summary: {delivery:int, dispatch:int, inverse:int, compensation:int, execution:int, cleanup:int, settlement:int}}`，terminal/blocked/unknown 响应必填，其他响应可缺省。
- `result` 只用于 operator verb，形状为 `{obligation_id?, run_id?, state, receipt_ref?}`。未确认且无回执时 `request` 缺省。只有权威读到已提交 pending，或已追加 linked terminal 时，才使用 `request={request_key,state:pending|resolved,reconcile_attempts,last_error_code?}`，不重复放 result.state。
- `error = {code, retryable, detail?}`，不含 prompt/content/reasoning/key。

`error.code` v1 闭集：`invalid_args, request_conflict, policy_mismatch, approval_invalid, invalid_state, not_found_or_denied, permission_denied, stale_generation, already_terminal, session_exists, interaction_pending, redirected, cursor_stale, cursor_expired, teardown_pending, teardown_uncertain, blocked_unknown, config_unknown, provider_unavailable, unknown`。新增 code 必须升 envelope 版本。

`snapshot = {status, scope_id, driving_generation, waiting_interaction_id, digest}`；`scope_id` 是 run 所属 Cordis Scope 的稳定 UUID；`status` 闭集为 `running|waiting_interaction|awaiting_reconciliation|blocked_unknown|compensating|terminal_success|terminal_failure|terminal_cancelled|terminal_blocked`；`waiting_interaction_id` 在非 waiting 时为 null。`digest = SHA-256("v29.snapshot.v1\0" || canonical_json(snapshot_without_digest))`，用于变更检测，不是 cache 授权。

**Cursor v1**：

```text
{
  v, session_id, run_id, binding_generation,
  registration_generation, epoch_no, after_event_seq,
  after_revision, incarnation_id
}
```

- `registration_generation`：run projection 当前注册代次；`epoch_no`：当前 driver epoch；`incarnation_id`：Runtime 进程代次，只拒绝旧 endpoint；
- `after_revision` 是 run projection revision；`after_event_seq` 是权威事件 `global_seq` offset；二者不互换，通知不推进 cursor；
- run/binding 变化返回 `disposition=stale, error.code=redirected` 与新 cursor，事件窗口不跨 run；
- registration/epoch/incarnation 不匹配返回 `disposition=stale, error.code=cursor_stale`；
- 请求早于可读窗口返回 `disposition=stale, error.code=cursor_expired` 与窗口起点，不伪造历史；
- `expected_run_id/expected_generation` 不匹配返回 `disposition=stale, error.code=stale_generation`；
- 同 client_session_key 已存在 binding 且新 request_key 返回 `disposition=conflict, error.code=session_exists`。

`poll` 或 `wait` 返回的页必须从同一次权威快照读取 binding、可读起点、已提交水位和事件页。只要该页交付了可见事件，下一偏移就等于最后一条已交付事件的 `global_seq`；满 64 条时也一样。仅当返回空页，且同一快照确认截至该水位已无该 binding 的未交付可见事件时，下一偏移才推进到该水位，包括过滤后的空页；其他空页不推进。通知不推进 cursor，也不得使用另一次读取的水位推进当前页的偏移。

**Binding 与 terminal 线性化**：

- `SessionBinding` 与 `Request` 归 Cordis 所有，存储在 `v29_cordis`；不存在独立 `v29_session` schema，也不存在第二套 command receipt；
- session→current run binding 是唯一持久权威；Cordis `SessionCommandPort` 是 L3 唯一写入口，Cordis command executor 是唯一写者；
- start 首次创建使用 `(principal, session_id)` transaction-scoped advisory lock，SessionBinding 插入、run 创建与 Request receipt 同事务；
- terminal steer 必须先通过旧 run 的 TerminalCommitBarrier；barrier 未完成时返回 `disposition=stale, error.code=teardown_pending|teardown_uncertain`，零 successor/binding 写入，客户端沿用同一 request_key 重试；
- barrier 完成后，Cordis command executor 在同一事务内复核旧 run terminal、expected run/generation、`SuccessorReadiness.ready=true`、teardown/debt evidence，创建 successor、递增 binding_generation、切换 current run、写 Request receipt。该复核与 debt 插入、seal、pin 释放、`ready` 翻转共用 §5.7 的同一 run 锁，不得使用锁外读到的 `ready=true`；
- V29 Runtime 不得先读终态再分派两个不同命令；
- 冷恢复 resolve SessionBinding，并从 `SuccessorReadiness` 重建 barrier/teardown 证据；不扫描或伪造 active session；

**Waiting 与 terminal**：

- waiting 普通输入必须 respond；显式 steer 返回 `interaction_pending`；
- terminal barrier 顺序固定为 drain→recheck→assemble→publish→teardown→ready_for_successor；每阶段由 Cordis command executor 提交 `SuccessorReadiness.stage`，最后阶段置 `ready=true`；
- `terminal_digest` 是 terminal snapshot 的 `v29.snapshot.v1` digest；`ordered_stage_receipts` 元素为 `{stage,seq,effect_id,digest}`，按 seq 升序；stage receipt `digest = SHA-256("v29.barrier-stage.v1\0" || canonical_json({run_id,stage,stage_input_digest,effect_id}))`；
- `stage_input_digest = SHA-256("v29.barrier-input.v1\0" || canonical_json(stage_input))`；`debt_ids` 在 ready 时冻结并按 UUID 字符串升序，后续 debt 变化不重写 barrier_digest，而是另起 readiness 校验；
- `SuccessorReadiness.barrier_digest = SHA-256("v29.barrier.v1\0" || canonical_json({run_id, terminal_digest, ordered_stage_receipts, debt_ids, ready}))`；stage receipt 不嵌入 barrier_digest，避免自引用；
- 冷恢复从最后已提交 stage 继续；缺 witness 表示 barrier 未开始，可重新启动；`teardown_uncertain` 由 operator `barrier_resolve` 提供 evidence 后继续，不得直接创建 successor；
- 每个 barrier phase 的 effect 先于 phase commit，幂等键为 `(run_id, phase, stage_input_digest)`；恢复重放同一 effect，不重复 append event 或 teardown；publish 使用稳定 event id，teardown 使用原 resource identity；
- 发布失败不撤销已提交 terminal；teardown unknown 阻塞 successor；
- cancel accepted、provider interrupted、run terminal 是三个不同事实。

### 9.2 Runtime 模块

- Session API 与 InputRouter；
- SessionIncarnationIndex；
- AttemptLifecycleTracker；
- StartStopFence；
- DeliveryCoordinator；
- TerminalCommitBarrier：drain→recheck→assemble→publish→teardown→ready_for_successor；
- LivenessMonitor；
- RecoverySanitizer；
- RequestReconciler：扫描 pending/unknown Request receipt，使用原 key 对账并追加 linked terminal receipt；每 request 最多 8 次/60s，之后由 operator `request_resolve` 处理；
- ExternalObligationReconciler：扫描父事务回滚后仍存在的 V25 obligation，执行对账、compensation 或保留 debt；
- EventPublisher；
- OperatorApprovalService：签发/校验/撤销 `v29-approval:<uuid>`，绑定 run/obligation/policy；
- Provider Gateway；
- Workspace Manager；
- Compaction Scheduler。

### 9.3 Provider Gateway

```text
capabilities() -> {model, tool, process, wasm, interrupt, cleanup, subscribe, status, reconcile}
start(owner, fence, catalog) -> ProviderOwner
send(owner, dispatch) -> ExecutionResult
interrupt(owner, request_key) -> InterruptReceipt
cleanup(owner) -> CleanupReceipt
subscribe(owner) -> ordered events
status(owner, dispatch_identity) -> found | known_not_sent | pending | unknown
reconcile(owner, dispatch_identity, late_evidence) -> ExecutionResult
close(owner)
```

- 总规则不变：process/provider 外部 IO 必须经 `V25OwnerRuntime`；gateway 不得直接 spawn/provider 调用。各方法的 v1 落点：

| 方法 | v1 |
|---|---|
| `capabilities` | 本地声明 |
| `start` | 本地 admission，不单独构成外呼 |
| `send` | 受管 V25 动作 |
| `status` | 本地读 ledger/evidence；四个标签是账本分类，不是对端探活 |
| `reconcile` | 把调用方的 late evidence 交给 `reconcile_original`，不新派发 |
| `interrupt` | 只打向本次 one-shot 已有的 process group；证明不了就禁用 |
| `cleanup` | 本地 residual 记账加已有收殓；收不干净保持 debt |
| `subscribe` | 本地事件；尾随 provider 流则 v1 禁用 |
| `close` | 本地关闭，不隐含 exactly-once |

- `ExecutionResult.disposition ∈ responded_ok | responded_error | known_not_sent | send_uncertain`，cleanup pending/unknown 进入 residual debt；
- `DelegationAuthority` 管理 run 内子 agent/capability grant，cold recovery 不恢复权限，revoked 不复活；
- 无法支持的能力明确 false/unknown，不得虚报；`send_uncertain` 使用原 dispatch identity 对账，不自动重发。`status` 的 `found` 与 §9.4 的 run 后继使用同一个账本分类：不得把它读成探活，也不得在 `UNKNOWN_DEBT` 之后把 run 送回 `running`。

### 9.4 Agent Loop 与 Unknown Run 策略

1. model outcome 产生 tool call；
2. Cordis 解析 provider pin；
3. 按 body kind 分派 pgagent_wasm 或 V25；
4. receipt/evidence durable；
5. 将 pin-scoped tool envelope 返回 model，budget 扣减；event dispatch aggregate 不直接充当 tool result；
6. terminal barrier 收口。

Run 状态必须显式包含：

- `running`：可继续 model/tool；
- `waiting_interaction`：等待 respond；
- `awaiting_reconciliation`：外部调用 send_uncertain，正在有界 status/reconcile；
- `blocked_unknown`：reconcile 不可用或预算耗尽，禁止自动重发；
- `compensating`：已提交外部 child 需要补偿；仅 `approval_required=false` 时可由 ExternalObligationReconciler 在父失败后自动进入，`approval_required=true` 必须等待 operator `run_compensate`；
- `terminal_success/terminal_failure/terminal_cancelled/terminal_blocked`：权威终态；`terminal_blocked` 必须带 unresolved debt ids。

| 状态 | steer/respond | cancel | poll/wait | 退出条件 |
|---|---|---|---|---|
| running | steer 允许；respond 返回 `disposition=stale, error.code=invalid_state` | 允许 | 允许 | terminal 或进入 waiting/reconciliation |
| waiting_interaction | 只允许 respond；steer 返回 `disposition=stale, error.code=interaction_pending` | 允许 | 允许 | respond、cancel 或 terminal |
| awaiting_reconciliation | steer/respond 返回 `disposition=stale, error.code=invalid_state` | session `cancel` 记录 intent；不撤回在途 child | 允许，返回 debt 摘要 | 本状态正在给 attempt 结算：无阻塞取消终态的 debt 且有 cancel intent → `terminal_cancelled`。新结算为 `UNKNOWN_DEBT` 或仍有阻塞性 debt → `blocked_unknown`，不在本行发布 `terminal_blocked`。上限耗尽 → `blocked_unknown`。已在 `blocked_unknown` 且 attempt 已是 `UNKNOWN_DEBT` 时，`found` 只 annotate |
| blocked_unknown | steer/respond 返回 `disposition=stale, error.code=blocked_unknown` | operator `run_cancel` | 允许 | `found` 不是成功：仅无已提交 `Run.cancel_intent` 且结局允许继续才回 `running`；失败不回 `running`；intent 已提交则不得回 `running`，后继按下方取消规则。`UNKNOWN_DEBT` 只 annotate，经 `debt_resolve` 才可 `terminal_blocked`。compensation→terminal_failure |
| compensating | steer/respond 返回 `disposition=stale, error.code=invalid_state` | operator `run_cancel` 记录 intent；不停止 compensation | 允许 | compensation 成功→terminal_failure（cancel_requested=true）；失败/unknown→blocked_unknown |
| terminal_* | steer 走 terminal successor；respond 返回 `disposition=stale, error.code=already_terminal` | 返回 `disposition=stale, error.code=already_terminal` | 允许 | 不离开，除非显式 successor |

session `cancel` 在 `blocked_unknown/compensating` 返回 `disposition=stale, error.code=invalid_state`，必须由 operator `run_cancel` 处理；`run_cancel` 在 compensating 中只抑制 successor 并记录 `Run.cancel_intent`，不中止补偿。

**`found`（reconcile）：** `found` 只表示账本找到了原 dispatch，不表示动作成功。原 attempt 尚未 terminal settle 时，按证据以原身份 settle；仅当结局允许继续且没有已提交的 `Run.cancel_intent` 时，run 才回到 `running`。失败不得回到 `running`；已有 cancel intent 时，按下面的 `blocked_unknown` 取消规则选择后继。原 attempt 已是 `UNKNOWN_DEBT` 时，`found` 只追加 annotation，不改写原结局，不回到 `running`；run 保持 `blocked_unknown`，经 `debt_resolve` 才可进入 `terminal_blocked`。

**`blocked_unknown` 的取消规则：** `run_cancel` 在提交 operator 回执的同一事务中持久化 `Run.cancel_intent`；它不撤回在途 child，也不启动 compensation。intent 提交后，即使重启，后续 `found` 也不得使 run 回到 `running`。原 attempt 尚未 terminal settle 时，按原身份对账；证据足以结算且没有阻塞取消终态的 debt 时，进入 `terminal_cancelled`。仍有阻塞取消终态的 debt 时，保留 `blocked_unknown`，直至可按既有债务终局规则进入 `terminal_blocked`。原 attempt 已是 `UNKNOWN_DEBT` 时，`found` 只追加 annotation，经 `debt_resolve` 才可进入 `terminal_blocked`。`compensating` 的取消规则不变。不新造第二套字段。

**Reconcile 上限 v1**：自动 reconcile 每个 ExternalObligation 生命周期内最多 8 次、总墙钟 60s；operator 额外最多 2 个独立窗口，每窗口最多 4 次、30s。operator window 不重置 external attempt/retry count，也不重置自动预算；窗口耗尽后只能 compensation 或创建新 policy-approved execution。退避 base=100ms、factor=2、max=5s。配置项为 `runtime.reconcile.auto_max_attempts/auto_max_elapsed_ms/operator_max_windows/operator_window_max_attempts/operator_window_max_elapsed_ms/backoff_base_ms/backoff_factor/backoff_max_ms`。child 崩溃未结算时，recovery scanner 在 owner stop 或 lease expiry + 30s grace 后将其显式记为 `unknown`。自动预算耗尽进入 `blocked_unknown`，operator 可使用独立窗口继续对账，禁止自动重发。

**策略**：

- `send_uncertain` 后不把未知结果当 tool success 返回 model；
- `found` 与 `blocked_unknown` 的后继以上面两段为准，不得无条件写成 `found → running`；
- reconcile 不可用或超过上限进入 `blocked_unknown`，保留 debt，等待 operator/compensation；
- cleanup pending/unknown 不阻止 run 进入 terminal，但阻止 successor/最终资源完成声明；
- terminal publication 必须带 debt 摘要；`blocked_unknown` 不是 success，也不是 silent pending。

### 9.5 Operator 合同

`operator` 是独立受认证角色，不属于 agent，也不隐含 loader/admin 权限。operator 可执行：

| Verb | 请求 | 行为 |
|---|---|---|
| `obligation_reconcile` | principal、obligation_id、request_key、evidence_ref | 继续接受 `planned` / `visibility_unknown`。提供证据引用；Service 重读 V25 ledger 后将 obligation 转为 resolved_not_sent/boundary_committed/unknown。转到 `resolved_not_sent` 必须走与首次 claim 共享的 obligation-state CAS，不创建新 boundary |
| `obligation_get` | principal、obligation_id | 返回 obligation 状态、完整 CompensationPolicy 模板与绑定参数、compensation attempt 与 debt 摘要 |
| `approval_issue` | principal、run_id、obligation_id、compensation_policy_id、request_key、expiry_ms | OperatorApprovalService 签发绑定 run/obligation/policy 的 approval_ref |
| `approval_get` | principal、approval_ref | 返回 approval 的 run/obligation/policy 绑定、签发者、expiry、撤销状态 |
| `approval_revoke` | principal、approval_ref、request_key | 两个确定结果均为 `disposition=committed`：`result.state=revoked` 表示撤销已生效且该 approval 尚未消费；`result.state=already_crossed` 表示该 approval 已由提交的 boundary 消费，不返回 `invalid`，不撤回 attempt，也不改写已结算结局；已有 unknown debt 继续按原规则对账。提交结果不可见时按 §9.1 返回 `unknown` |
| `run_reconcile` | principal、run_id、obligation_id、request_key、evidence_ref? | 只要求 run 为 `blocked_unknown`，不因已 `settled` 而新建外部 attempt。创建独立 operator 对账窗口（最多 2×4 次/30s）；不重置外部 attempt/retry count |
| `run_compensate` | principal、run_id、obligation_id、compensation_policy_id、request_key、approval_ref | 只接受下面的 outcome 前置；命中后 run→compensating。批准缺失、撤销或过期的失败回执见 §8.7 |
| `run_cancel` | principal、run_id、request_key | 不撤回在途 child。compensating 记录 cancel_requested、抑制 successor 并继续 compensation，不中止补偿。blocked_unknown 在回执事务写入 `Run.cancel_intent`，不启动 compensation；后继见 §9.4，intent 提交后不得回到 `running` |
| `barrier_resolve` | principal、run_id、request_key、evidence_ref | 为 teardown_uncertain 提供可信证据，Cordis command executor 提交下一 barrier stage；不创建 successor |
| `request_resolve` | principal、operator 自己的 `request_key`、`target_principal`、`target_request_key`、`target_verb`、`resolution_ref` | 只给已确认 pending 追加终局，不重新执行原命令 |
| `debt_resolve` | principal、debt_id、request_key、resolution_ref | 追加 debt resolution；只可在 run 尚未 terminal publication 时把 blocked_unknown 标记为 terminal_blocked，terminal 后不改写 run 终态/result/digest |

规则：

- `compensation_policy_id` 就是 policy template 的 digest；`run_compensate` 必须与 obligation 冻结的 `compensation_policy_id` 完全一致，否则不插入 attempt、不扣预算，返回 `disposition=invalid, error.code=policy_mismatch`；operator 不能覆盖 policy。同键异 payload 仍是 §9.1 的 conflict，不并进本条；
- `approval_ref` 在 policy `approval_required=true` 时必填；policy 允许无批准时必须显式 `approval_required=false`，不能隐式省略；
- approval 由 OperatorApprovalService 通过 `approval_issue` 签发，格式 `v29-approval:<uuid>`，绑定 run/obligation/policy，默认 expiry=15min，可撤销。`run_compensate` 在尚有 admission 预算时，批准缺失、已撤销或已过期按 §8.7 写入 `ok=false`、`error.code=approval_invalid`、`disposition=committed` 的失败回执，不返回 `invalid`。参数非法、`policy_mismatch` 或状态不允许仍是 `disposition=invalid`，不插入、不扣预算、不写 receipt；`error.code` 分别保持 `invalid_args`、`policy_mismatch`、`invalid_state`。
- `run_compensate` 只接受 `unknown` 且 `unknown_safe=true`，或 `settled` 且 outcome 为要补偿的 `responded_ok` / `responded_error` / policy 允许的 `UNKNOWN_DEBT`（后者沿用现有 no-op/幂等，不新设旗标），或已是 `compensating` 且预算未尽。`known_not_sent` 与 `resolved_not_sent` 返回 `disposition=invalid, error.code=invalid_state`，不写 admission，不扣预算。状态前置先于 §8.7 的 admission 回执；
- `run_reconcile` 只要求 run 为 `blocked_unknown`，不因已 `settled` 而新建外部 attempt；
- `obligation_reconcile` 继续接受 `planned` / `visibility_unknown`；
- operator reconcile 每次创建独立 audit window，受 2 窗口×4 次/30s 的 operator 总预算约束；不重置自动 8 次/60s 预算、external attempt 或 retry count；
- 这些 verb 使用与六动词相同的 ResponseEnvelope、Request replay/conflict 和审计规则，但属于 L4 management API，不改变 session 六动词闭集；
- terminal publication 后的 run result/digest/event 不可变；后续 debt resolution 只追加 resolution event，不撤销 terminal、不修改已创建 successor；
- `terminal_blocked` 是 terminal publication 前的显式终态选择；一旦发布，后续 operator 动作只能追加 debt/compensation 证据；

---

## 10. 数据与事务边界

### 10.1 Schema 分组

- `v29_cordis`：Cordis 组合面、SessionBinding、SuccessorReadiness、Request、DebtRecord、CompensationPolicy、OperatorApproval、event_allocator；
- `pgagent_wasm`：扩展、SQL schema 与 catalog 的 canonical 名称；Python 包可用 `v29_wasm` 作为 import alias，但不得改变 SQL-visible 名称；
- `v29_exec`：V25 ledger/boundary/settle/evidence index/ExternalObligation/ToolResultRecord/compensation_attempts；
- `v29_migrations`：唯一 migration version ledger；
- `v29_obs`：可丢弃 projection/outbox（如需要），不是 event/cursor 的权威来源。

### 10.2 事务规则

- 所有领域写经唯一权威入口；
- request replay 先于 lease/terminal 检查；
- 事务内可验证的 host inverse 与该 seq 的 effect 同事务；“同事务”只覆盖这一类。外部 inverse 的短事务只链接 attempt，不做 IO（§5.3、§5.5）；
- receipt 与 domain write 同事务；
- 外部 IO 不在事务内；
- wasm 库内纯计算可与组合事务同事务，但错误边界必须显式；
- V25 intent 与 boundary 是两个独立短事务；
- V25 外部 child 一旦越过 committed boundary，就不属于父 PG 事务的回滚域；父失败只能 compensation 或保留 committed/unknown debt；
- 不可变 artifact/evidence 字节存于内容寻址 store，PG 保存 digest、索引、可见性、保留和结算状态；store 与 PG 的恢复顺序必须显式定义；
- `v29_cordis.events` 是权威 append-only 事件日志；`v29_obs` projection/outbox 可重建，但不得改变 event seq 或 cursor 证据；
- projection 可重建，不得决定命令合法性。

### 10.3 Crash Windows

| 窗口 | 恢复动作 | 禁止 |
|---|---|---|
| obligation=planned，V25 claim 未提交，父已失败 | 同世代重读条件成立，且与首次 claim 共享的 obligation-state CAS 胜出时，Service 标记 resolved_not_sent，Cordis effect→not_sent | CAS 未胜出时仍标 resolved_not_sent；直接外呼或新建 identity；恢复或断档后用缺行标 not-sent |
| intent 前 | 无副作用，可重新规划 | 伪造 attempt |
| claim 后、boundary 前 | 同世代重读条件成立时，重读 ledger，确认无 boundary 才可继续 | 直接外呼；恢复或断档后把缺行标成 not-sent |
| boundary 后、execute 前 | 视为 dispatched，按策略清理/对账 | 当作 known_not_sent |
| execute 后、evidence 前 | unknown debt | 自动重发 |
| V25 child 已提交、父 Cordis 事务回滚 | ExternalObligationReconciler 读取独立提交的 obligation，对账/compensation/保留 debt | 依赖父事务内 receipt 保存归因 |
| compensation boundary 已提交、outcome unknown | 用 compensation_execution_id/attempt 原身份对账，保留 debt；不自动重发 | 复用原 external execution 身份或新 key 重试 |
| evidence 后、settle 前 | 原身份 settle/reconcile | 新 attempt 重跑 |
| settle 后、projection 前 | 重读权威补投影 | 本地覆盖账本 |
| cleanup 部分完成 | 保留 residual debt | 宣称完成 |

**恢复与 absence（与 §8.5、§12 同一句）：** 上表在“确认无 record / 确认无 boundary”时标 `resolved_not_sent` 或继续，只在同世代条件成立时适用。owner generation 连续、仍使用同一本权威账本、未跨 PG 恢复点且 evidence store 无断档时，沿用同世代重读规则；PG 恢复、JSONL/CAS 与 PG 不一致或 owner generation 不连续后，dispatch 默认关闭，缺行不得作为未发送的证据；若外呼可能已经发生且恢复后的账本不能权威判明其结局，则对尚无不可变结局的 dispatch 记 `unknown` 并隔离，不得判为 not-sent；已有不可变 settled 或 published outcome 的，保留原结局，缺字节只追加 debt 或 quarantine，不改为 `unknown`、不重发；重新开放 dispatch 前，必须在 restore epoch 内对账确认 PG 恢复点、evidence 高水位和 owner generation。W9 committed-branch 仍是证据项，不补写成定理。

### 10.4 Schema Migration 合同

- 唯一 orchestrator 为 `v29/migrations.py`；`v29/cordis/migrations.py`、`v29/exec/migrations.py`、`v29/runtime/migrations.py`、`v29/wasm/pgagent_wasm/migrations.py` 只注册本域输入，不单独运行；
- 唯一 version ledger：`v29_migrations.schema_migrations(version, name, digest, applied_at)`，由 migration owner/admin 管理，advisory lock 串行，DDL 与 marker 同事务；
- 固定顺序：`0001_cordis_base → 0002_cordis_lifecycle → 0003_exec_base → 0004_exec_runtime → 0005_runtime_projection → 0006_wasm`；
- `schema_v2.sql` 是 additive migration，不替换 `schema_v1.sql`；fresh install 按顺序执行全部，upgrade 只应用缺失版本；
- digest 不匹配、未知更高版本、部分 marker 或跨 schema 依赖缺失均 fail-closed；
- rollback 只允许未发布版本的回放修复，不删除已发布权威数据；破坏性回退必须新 migration 与审批；
- `v29/runtime/schema_v1.sql` 只允许 `v29_obs` projection/outbox 表，SessionBinding/Request/SuccessorReadiness 仍由 `v29_cordis` 单写者维护。

---

## 11. 安全与信任模型

### 11.1 威胁模型

首版是**受信插件体系**，不是多租户敌对代码平台。但受信不等于无约束：

- artifact 必须批准、不可变、可审计；
- 插件不持 PG 凭据；
- capability 默认拒绝；
- process env 剥离 provider/PG secrets；
- wasm 资源按 §6.4 的 hard/cooperative/coarse/observed 分级；process 首版控制为 absolute argv、env_clear、cwd allowlist、verified-bytes 私有 fd、process group、timeout/cap、credential stripping，executable mode 在 runtime 替换窗口未闭合前 fail-closed；
- v1 不提供结构性同 UID fail-closed。G8 只覆盖 symlink、runtime 替换、credential stripping、executable mode，以及收殓失败时的 residual debt。需要同 UID 隔离的 profile 保持关闭，直到 threat model 冻结可验证控制。不补 namespace/cgroup/seccomp。G5/G7 不是 UID 边界。

### 11.2 角色

- loader/admin：安装、approve、callback 注册；
- receipt writer：写 step receipt/query log；
- service：claim/settle V25 execution；
- owner-runtime service：V25OwnerRuntime 持有 permit/IdleGuard，执行 claim/boundary/executor/settle；
- migration owner/admin：运行唯一 migration orchestrator，审批破坏性回退；
- obligation writer：ExternalObligationService 是唯一数据库写者；adapter/reconciler 都通过 Service API，不直接写表；
- observer：只读投影；
- operator：obligation_get/obligation_reconcile/approval_issue/approval_get/approval_revoke/request_resolve/run_reconcile/run_compensate/run_cancel/barrier_resolve/debt_resolve；
- approval issuer：OperatorApprovalService，只签发绑定 run/obligation/policy 的补偿批准；
- agent：只能调用公开 capability。

角色不能由插件自选；SQL 从登录身份重推 principal。

### 11.3 Sandbox 基线

- wasm：zero-import/WASI-off、fuel/memory/table/bytes/depth；
- process：absolute argv、env_clear、cwd allowlist、verified-bytes 私有 fd、process group、timeout/cap、credential stripping；executable mode fail-closed；
- 首版不承诺 namespace/cgroup/seccomp 完整隔离；需要不可信代码时必须另立生产 sandbox gate。需要同 UID 隔离的 profile 保持关闭，直到 threat model 冻结可验证控制。不补 namespace/cgroup/seccomp。

---

## 12. 可观测性与运维

- 每个 install/run/effect/execution/attempt 有稳定 identity；
- receipt 记录 artifact/build/ABI/input/output/fuel/budget/query log/debt；
- 公开日志不含 prompt/content/reasoning/key/Authorization/DSN；
- 指标：run latency、plugin latency、queue depth、unknown debt、cleanup debt、budget exhaustion；
- 健康检查：DB、schema version、engine fingerprint、owner fence、evidence store；
- 备份与恢复分开声明：PG（含 `v29_exec` evidence index）恢复语义状态；V25 observation evidence 为 append-only JSONL；content-addressed store 按 digest 校验，外部响应字节不可重建。**与 §8.5、§10.3 同一句：** owner generation 连续、仍使用同一本权威账本、未跨 PG 恢复点且 evidence store 无断档时，沿用同世代重读规则；PG 恢复、JSONL/CAS 与 PG 不一致或 owner generation 不连续后，dispatch 默认关闭，缺行不得作为未发送的证据；若外呼可能已经发生且恢复后的账本不能权威判明其结局，则对尚无不可变结局的 dispatch 记 `unknown` 并隔离，不得判为 not-sent；已有不可变 settled 或 published outcome 的，保留原结局，缺字节只追加 debt 或 quarantine，不改为 `unknown`、不重发；重新开放 dispatch 前，必须在 restore epoch 内对账确认 PG 恢复点、evidence 高水位和 owner generation。W9 committed-branch 仍是证据项，不补写成定理。保留范围与恢复顺序由 G0 `v29-retention-restore.md` 冻结，G8 执行一次 restore drill；
- runbook：install/upgrade/dispose、owner 接管、debt/quarantine、回滚。

---

## 13. 实施阶段与硬门槛

| 阶段 | 交付 | 硬门槛 |
|---|---|---|
| G0 Reference Freeze | V24–V27 资产清单、冻结合同 v1、权威矩阵、语言/threat model、retention/restore、`v29-exec-seam/v1`、`v29-obligation-api/v1` | 所有 G0 路径存在且 digest 入 freeze；未列入清单的参考代码不得进入 V29；owner 批准后只读 |
| G1 独立骨架 | 新 package/schema/namespace、单写口、identity/receipt/envelope、CLI doctor、V25 port-conformance fixtures | 干净 checkout 可安装启动；adapter 形状/失败语义与 V25 core 一致；artifact/evidence symlink 与 runtime 替换拒绝 |
| G2 Cordis 内核 | install/scope/fiber/episode/contribution/pin/run/effect/event/request、lifecycle/inverse | 并发不绕过写口；replay/conflict；seq DESC；伪 pin/digest/fence 拒绝；unknown listener 终止有界 |
| G3 V25 后端 | PG LedgerPort、Cordis adapter、V25OwnerRuntime、process invoke、evidence/debt | create-before-claim；无 boundary 零外呼；ACK loss 不重复；unknown 零自动重试；verified-bytes fd、可信 runtime/cwd 根与 executable fail-closed 在真实 launch 验证；父失败不伪称外部回滚 |
| G4 Agent Run | 六动词、model/tool loop、event 五模式、terminal barrier | 单 session→单 run→model/tool→terminal 垂直闭环；batch/terminal/unknown/blocked_unknown 矩阵 |
| G5 pgagent_wasm | 真实 PostgreSQL 18.4 backend executor、trust chain、fresh instance、budget/firewall | 每个 hard admission/in-guest cap 有故障向量；compile mid-flight 只承诺 best-effort；trap/ERROR/cancel 后 backend 存活；coarse/observed 项不冒充 hard |
| G6 多语言 | C17、Rust、JS/TS pipeline 与 golden corpus；C++20 为推荐扩展 | 最小通过集为 C17+Rust+JS/TS，且 JS/TS 非 LLVM 前端；ABI 负例全拒 |
| G7 Host Import | invoke/query、capability、callback、reentry、query log | 越权/伪造/RLS/预算逃逸全拒；真实 guest→host→guest。G7 必须获准改 G5 native，至少包括 linker、回调错误防火墙和同 backend 重入。不要把实重入证明留在 G5 |
| G8 故障与冻结 | crash/concurrency/observer/resource/security 矩阵、教程、runbook、独立 review | 无重复 effect/丢 inverse/伪 success；G8 只覆盖 symlink、runtime 替换、credential stripping、executable mode，以及收殓失败时的 residual debt。v1 不把同 UID 逃逸写成 fail-closed；reference freeze |

每个阶段必须实跑全部相关 gate，更新 README、conformance matrix、deviation ledger，并按仓库约定逐路径提交。

### 13.1 备选方案与拒绝理由

| 决策 | 采用方案 | 可行备选 | 拒绝理由 |
|---|---|---|---|
| 执行位置 | wasm 库内 + V25 外部执行 | 全部 process body | 全部外置会失去库内纯计算事务原子性与低延迟；全部库内无法安全承接网络/文件/Git |
| Cordis 写口 | 单权威写口 + 分阶段事务 | 多服务直接写表 | 多写口无法证明 lifecycle/inverse/event 一致性，形成双权威 |
| SessionBinding | Cordis 所有 | 独立 session runtime | 独立 runtime 会复制 run/binding 权威，terminal steer 与冷恢复出现第二状态机 |
| Artifact/Evidence | PG 语义索引 + 内容寻址字节 store | 全部字节内联 PG | 大字节会膨胀事务、备份与 receipt；全部外置又会失去批准/可见性/结算权威 |
| V25 Owner | 同进程单 owner library | 跨进程 daemon | 首版不需要多 host；daemon IPC 会扩大 permit/fence/恢复攻击面 |
| 多语言最小集 | C17 + Rust + JS/TS | 仅 C/C++ | C/C++ 同属 LLVM 家族，不能证明独立生态；JS/TS 提供非 LLVM 前端 |
| Host Import | G7 受控 invoke/query | 仅 host-mediated | host-mediated 无法实现真正插件间调用、capability 传播与 reentry |
| 查询快照 | REPEATABLE READ + 快照继承 | READ COMMITTED 子事务 | READ COMMITTED 子事务可能看到新快照，破坏 coeffect 与 replay 证据 |

### 13.2 参考资产映射与再资格化

| 参考资产 | V29 用途 | 必须重新验证 |
|---|---|---|
| `v24/kernel/**`、`v24/host/**` | Command/Query/Driver/Settlement 端口与 IDLE/journal 纪律 | V29 schema/API 合同、crash/unknown 矩阵 |
| `v24/cordis/**` | lifecycle、pin、inverse、event modes、scanner、upgrade/dispose 语义与反例 | 不得复用物理表；全部迁移到 V29 合同后重跑 |
| `v25/core/**`、`v25/process/**`、`v25/owner/**` | vendor/复用 core/process/owner crate 与 E1–E3 vectors；V29 native 内增加可信 permit custody 入口 | 新 PG LedgerPort、OwnerLedgerPort、ToolResultRecord、create-before-claim；禁止 FakeLedger |
| `v26/w2/**`、`v26/w3/**` | trust chain、fresh instance、firewall、budget 负例 | 新 world `fiber-core@1.0.0` 与 `pgagent_wasm` schema |
| `v26/w6/**`、`v26/integration/**` | 多语言 ABI/corpus 方法 | 旧 `pgagent:fiber@0.1.0` vectors 只能作语义参考，不能直接当 V29 gate |
| `v26/w7/**`、`v26/w8/**` | host-mediated chain 与 transaction-boundary crash 反例 | 真实 host import、in-backend executor、compensation identity |
| `v27/session/**`、`v27/runtime/**` | 六动词、cursor、attempt/fence、terminal barrier | V29 Cordis SessionBinding/Request 与 SuccessorReadiness |
| `v27/providers/v25_executor.py`、`v26_executor.py` | 仅作 offline conformance translator 参考 | 不得当生产 bridge；必须由 V25OwnerRuntime 替代 |

G0 输出必须包含精确 path/commit/vector 清单与每个 gate 的 port/requalify 决策；未列入清单的参考代码不得进入 V29 实现。

### 13.3 G0–G1 写入边界

操作标记：`C`=Create，`M`=Modify；未列 Delete。G0 freeze 完成后，`docs/reviews/v29-g0-reference-freeze.md` 及其明确列出的 `v29-exec-seam-v1.md`、`v29-obligation-api-v1.md`、`v29-authority-matrix.md`、`v29-threat-model.md`、`v29-retention-restore.md` 只读；本设计文档保留为架构说明，冲突时以 G0 冻结合同为准。

**G0**：

```text
M docs/designs/v29-multilang-cordis-agent-2026-12-09.md
C docs/designs/v29-exec-seam-v1.md
C docs/designs/v29-obligation-api-v1.md
C docs/designs/v29-threat-model.md
C docs/designs/v29-authority-matrix.md
C docs/designs/v29-retention-restore.md
C docs/reviews/v29-reference-asset-map.md
C docs/reviews/v29-g0-reference-freeze.md
C docs/reviews/v29-g0-conformance.md
C docs/reviews/v29-g0-deviation-ledger.md
```

**G1**：

```text
C v29/__init__.py
C v29/contracts/__init__.py
C v29/contracts/identity.py
C v29/contracts/envelope.py
C v29/contracts/errors.py
C v29/cordis/__init__.py
C v29/cordis/ports.py
C v29/cordis/schema_v1.sql
C v29/cordis/migrations.py
C v29/migrations.py
C v29/exec/__init__.py
C v29/exec/seam.py
C v29/exec/obligation.py
C v29/exec/schema_v1.sql
C v29/exec/migrations.py
C v29/runtime/__init__.py
C v29/runtime/session.py
C v29/runtime/worker.py
C v29/runtime/gateway.py
C v29/cli.py
C v29/tests/test_contracts.py
C v29/tests/test_seam.py
C v29/tests/test_session.py
C v29/tests/test_v25_port_conformance.py
C v29/tests/test_evidence_store.py
C v29/tests/test_artifact_paths.py
C v29/README.md
C docs/reviews/v29-g1-conformance.md
C docs/reviews/v29-g1-conformance-matrix.md
C docs/reviews/v29-g1-deviation-ledger.md
M pyproject.toml
M uv.lock
```

G1 不得修改 `v24/**`、`v25/**`、`v26/**`、`v27/**`、`v28/**`；不得创建第二套 SQL loader、第二 session authority 或 production V25 adapter。

### 13.4 G2–G8 拟定写入边界

| 阶段 | Create | Modify |
|---|---|---|
| G2 | `v29/cordis/lifecycle.py`、`v29/cordis/inverse.py`、`v29/cordis/events.py`、`v29/cordis/scanner.py`、`v29/cordis/schema_v2.sql`、`v29/tests/test_cordis_lifecycle.py`、`v29/tests/test_cordis_events.py`、`docs/reviews/v29-g2-conformance-matrix.md`、`docs/reviews/v29-g2-deviation-ledger.md` | `v29/cordis/migrations.py`、`v29/README.md` |
| G3 | `v29/exec/ledger.py`、`v29/exec/owner.py`、`v29/exec/process.py`、`v29/exec/evidence.py`、`v29/exec/tool_result.py`、`v29/exec/schema_v2.sql`、`v29/exec/native/Cargo.toml`、`v29/exec/native/Cargo.lock`、`v29/exec/native/src/lib.rs`、`v29/exec/native/build.rs`、`v29/exec/native/v25-core/Cargo.toml`、`v29/exec/native/v25-core/Cargo.lock`、`v29/exec/native/v25-core/src/lib.rs`、`v29/exec/native/v25-core/src/types.rs`、`v29/exec/native/v25-core/src/ports.rs`、`v29/exec/native/v25-core/tests/permit_custody.rs`、`v29/exec/native.py`、`v29/tests/test_v25_owner.py`、`v29/tests/test_process_wire.py`、`v29/tests/test_process_security.py`、`docs/reviews/v29-g3-conformance-matrix.md`、`docs/reviews/v29-g3-deviation-ledger.md` | `v29/exec/migrations.py`、`v29/README.md` |
| G4 | `v29/runtime/barrier.py`、`v29/runtime/schema_v1.sql`、`v29/runtime/migrations.py`、`v29/tests/test_agent_loop.py`、`v29/tests/test_terminal_barrier.py`、`docs/reviews/v29-g4-conformance-matrix.md`、`docs/reviews/v29-g4-deviation-ledger.md` | `v29/runtime/session.py`、`v29/runtime/worker.py`、`v29/runtime/gateway.py`、`v29/README.md` |
| G5 | `v29/wasm/pgagent_wasm/Cargo.toml`、`v29/wasm/pgagent_wasm/Cargo.lock`、`v29/wasm/pgagent_wasm/rust-toolchain.toml`、`v29/wasm/pgagent_wasm/pgagent_wasm.control`、`v29/wasm/pgagent_wasm/toolchain.lock`、`v29/wasm/pgagent_wasm/executor_ddl_manifest.json`、`v29/wasm/pgagent_wasm/runtime_manifest.json`、`v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0.sql`、`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql`、`v29/wasm/pgagent_wasm/src/lib.rs`、`v29/wasm/pgagent_wasm/src/runtime.rs`、`v29/wasm/pgagent_wasm/src/resolver.rs`、`v29/wasm/pgagent_wasm/src/trust_chain.rs`、`v29/wasm/pgagent_wasm/src/executor.rs`、`v29/wasm/pgagent_wasm/src/budget.rs`、`v29/wasm/pgagent_wasm/src/firewall.rs`、`v29/wasm/pgagent_wasm/src/receipt.rs`、`v29/wasm/pgagent_wasm/resolver/**`、`v29/wasm/pgagent_wasm/resolver_manifest.json`、`v29/tests/test_wasm_executor.py`、`v29/tests/test_g5_executor_registry.py`、`v29/tests/test_g5_executor_role_audit.py`、`v29/tests/test_g5_executor_trust_chain.py`、`v29/tests/test_g5_executor_budget.py`、`v29/tests/test_g5_executor_firewall.py`、`docs/reviews/v29-g5-conformance-matrix.md`、`docs/reviews/v29-g5-deviation-ledger.md` | `v29/migrations.py`、`v29/wasm/pgagent_wasm/migrations.py`、`v29/tests/test_contracts.py`、`v29/tests/test_g5_registry.py`、`v29/tests/test_g5_expected_contract.py`、`v29/tests/test_g5_resolver_pin.py`、`v29/tests/test_g5_admission.py`、`v29/tests/test_g5_role_audit.py`、`v29/tests/test_g5_approval.py`、`v29/tests/test_g5_trust_chain_matrix.py`、`v29/tests/test_g5_cbor_profile.py`、`v29/README.md`（既有 `v29/tests/test_g5_*.py` 仅在确需新增 executor 断言时修改） |
| G6 | `v29/wasm/languages/c17/build.sh`、`v29/wasm/languages/c17/toolchain.lock`、`v29/wasm/languages/c17/probe.c`、`v29/wasm/languages/rust/Cargo.toml`、`v29/wasm/languages/rust/Cargo.lock`、`v29/wasm/languages/rust/build.sh`、`v29/wasm/languages/rust/toolchain.lock`、`v29/wasm/languages/rust/src/lib.rs`、`v29/wasm/languages/js/package.json`、`v29/wasm/languages/js/package-lock.json`、`v29/wasm/languages/js/build.sh`、`v29/wasm/languages/js/toolchain.lock`、`v29/wasm/languages/js/probe.js`、`v29/wasm/languages/js/probe.ts`、`v29/wasm/languages/js/tsconfig.json`、`v29/wasm/vectors/golden.json`、`v29/wasm/vectors/abi-negative.json`、`v29/tests/test_multilang.py`、`docs/reviews/v29-g6-conformance-matrix.md`、`docs/reviews/v29-g6-deviation-ledger.md` | `v29/README.md` |
| G7 | `v29/wasm/host_import.py`、`v29/wasm/capability.py`、`v29/wasm/query_log.py`、`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/{expected.wit,contract.json,provenance.md}`、`v29/wasm/pgagent_wasm/host_expected_contract_manifest.json`、`v29/wasm/pgagent_wasm/host_runtime_manifest.json`、`v29/wasm/pgagent_wasm/src/{host_import,capability,query_log,reentry,pg_guard}.rs`、`v29/wasm/pgagent_wasm/src/pg_guard.c`、`v29/wasm/pgagent_wasm/resolver/src/bin/pgagent_wasm_resolver.rs`、`v29/wasm/pgagent_wasm/build.rs`、`v29/wasm/pgagent_wasm/sql/schema_v5_host_import.sql`、`v29/wasm/pgagent_wasm/sql/schema_v6_host_admission.sql`、`v29/wasm/pgagent_wasm/host_import_ddl_manifest.json`、`v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql`、`v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql`、`v29/wasm/pgagent_wasm/pgagent_wasm.control`、`v29/wasm/languages/c17/host/{README.md,build.sh,toolchain.lock,src/guest.c}`、`v29/wasm/languages/rust/host/{README.md,Cargo.toml,Cargo.lock,build.sh,toolchain.lock,src/lib.rs}`、`v29/wasm/vectors/g7-host-world.json`、`v29/wasm/vectors/g7-reentry.json`、`v29/wasm/vectors/g7-query.json`、`v29/wasm/vectors/g7-manifest.json`、`v29/tests/test_host_import.py`、`v29/tests/test_g7_core_host_differential.py`、`v29/tests/test_g7_registry.py`、`v29/tests/test_g7_host_admission.py`、`v29/tests/test_reentry.py`、`docs/reviews/v29-g7-conformance-matrix.md`、`docs/reviews/v29-g7-deviation-ledger.md`、`docs/reviews/v29-g7-2-native-reentry-delivery-2026-12-29.md` | `v29/README.md`、`v29/migrations.py`、`v29/wasm/pgagent_wasm/migrations.py`、`v29/wasm/pgagent_wasm/src/{executor,trust_chain,budget,resolver,lib}.rs`、`v29/wasm/pgagent_wasm/src/runtime.rs`（仅限文档所述 Engine/cache 不变时的必要接线，禁止改写 core 预算）、`v29/wasm/pgagent_wasm/resolver/**`、`v29/wasm/pgagent_wasm/resolver_manifest.json`、`v29/runtime/{harness_runtime_compose,harness_composition,harness_dispatch,harness_attempts,harness_protocol,harness_runtime_identity}.py`、`v29/tests/{test_g5_executor_registry,test_g5_executor_trust_chain,test_g5_executor_budget,test_g5_resolver_pin,test_g5_registry,test_contracts,test_g3_registry_catalog}.py`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md`（本节逐路径修订） |
| G8 | `v29/tests/test_crash_matrix.py`、`v29/tests/test_observer_isolation.py`、`v29/tests/test_security_matrix.py`、`v29/tests/test_restore.py`、`docs/tutorials/v29-plugin-authoring.md`、`docs/runbooks/v29-operations.md`、`docs/reviews/v29-conformance-matrix.md`、`docs/reviews/v29-deviation-ledger.md`、`docs/reviews/v29-final-review.md` | `v29/README.md` |
| G8-S | `v29/tests/test_stream_backpressure.py`、`v29/tests/stream_restore_fixture.py`、`v29/tests/test_stream_faults.py`、`v29/tests/test_stream_restore.py`、`v29/tests/test_stream_performance.py`、新 SQL（step 32 wake / step 33 final-only，仅 migration 单写人）、`docs/reviews/v29-g8s-authority-addendum.md`、`docs/reviews/v29-g8s-retention-addendum.md`、`docs/reviews/v29-g8s-conformance-matrix.md`、`docs/reviews/v29-g8s-deviation-ledger.md` | `v29/streams/subscriptions.py`、`v29/cordis/stream_reader.py`、`v29/streams/sink.py`、`v29/runtime/provider_stream.py`、`v29/tests/test_stream_{provider,payload,registry,model_append,terminal}.py`、`v29/tests/test_g8_joint.py`、`v29/tests/g8_joint_fixture.py` 及 G8-S §5.2/§5.3 的 probe/profile 镜像、`v29/migrations.py`、`v29/cordis/migrations.py`（仅 migration 单写人）、`v29/README.md` |

**G8-S（durable run streams）Forbidden。** 不得改 17/22/29/30/31 与 14/18/19/20/21/23/25/26/27/28 的任何字节；不得新增第二 stream 权威（offset/cursor/receipt/event log/scheduler/server）；不得把 `pg_notify` 当交付路径；不得做真实删除/R4 reclamation、HTTP/SSE/前端、生产启用/签名/隔离；不得改 G4 `after_event_seq` 或 session v1 信封；测试不得联网或调用真实 provider。S0 只冻结写边界与六项裁决，不代表已实施或 Gate PASS；细节见 [authority addendum](../reviews/v29-g8s-authority-addendum.md) 与 [retention addendum](../reviews/v29-g8s-retention-addendum.md)。

G7 的上述逐路径修订落实 §7.3 对 G5 native linker、回调错误防火墙和同 backend reentry 的明确要求：允许定向扩展同一 `pgagent_wasm` crate 与真实 Harness composition，不新建第二套 executor、loader 或 Cordis/V25 authority。`fiber-core@1.0.0` 的 expected.wit、contract/provenance、runtime manifest、depth=1、zero-import 和既有预算/receipt 语义保持原字节与原合同；host 使用独立 `fiber-host@1.1.0`、admission/runtime identity 和 `contracts/**/expected.wit`，不创建另一份 `wit/fiber-host.wit`。migration 26 只增加默认关闭的 host world/callback/query 注册，reentry 矩阵和指定独立 Review 通过前不得启用 Host Import。

G0 可因合同变更调整任一阶段路径，但调整必须在 G0 freeze 文档中逐路径裁决；G1 及后续阶段不得自行扩张。`toolchain.lock` 必须记录 compiler/adapter/library 精确版本与 integrity hash，Cargo.lock/package-lock.json 为必需产物。

#### 13.4.1 G8–G10 后继设计入口（设计审核，未实施）

上表 G8 是 [G8-F 原始故障/冻结范围](../plans/v29-g8-agent-delivery.md#c-g8-f原-g8故障恢复安全与-reference-freeze)，不是产品纵切的路径表。G8-S 的写边界已在上表 G8-S 行与其 Forbidden 段冻结；G8-A、G9、G10（暂名）的目标写集仍按[路线图的共享单写点](../plans/v29-g8-g10-roadmap.md#3-并行分派与单写点)与[各轨切片](../plans/v29-g8-g10-design-handoff.md#本轮交付索引)登记；实施以候选逐路径清单和不可修改面为准。历史 §13.4 不被默认为扩大；规划路径不代表功能、启用或生产资格，也不增加 AGENTS 之外的审批层。冻结 migration/manifest/receipt 保持，新增合同只能按明确归属 additive 落盘。

---

## 14. 主要风险

1. **Cordis 与 V25 双权威**：必须明确 effect 第一写入者和 receipt 权威，禁止双写。
2. **spike 误读**：W6/W7/W8 绿不能替代 in-backend、host import、production crash 证据。
3. **PG ERROR 穿透**：siglongjmp 不得穿过 wasmtime/Rust 栈，host import 错误边界是第一风险。
4. **capability 伪安全**：SQL 函数名、普通 JSON token、可序列化 handle 都不能作为能力凭据。
5. **多语言 ABI 与工具链漂移**：工具链、canonical ABI、envelope 必须版本化并进 CI；jco/JS 路线尚无 spike，G6 失败必须阻塞并重裁，不得用 C/C++ 冒充独立生态；
6. **V25 semantic leak**：adapter 不得把 fiber/episode/pin 注入 V25 core。
7. **unknown 被重试掩盖**：所有外部动作必须保留 unknown debt，不能自动重发。
8. **schema 分裂**：V29 只允许一套组合权威和一套执行账本，projection 必须可丢弃。
9. **范围膨胀**：首版拒绝 daemon、多 host、完整 CAD、完整 RepoPrompt 迁移。
10. **参考化失败**：没有冻结合同/vectors/non-goals，V29 会重新发现同样问题。

---

## 15. 已冻结裁决与残留未决项

| 状态 | 项目 | 裁决/失败路径 |
|---|---|---|
| open | jco/JS 工具链可行性 | owner 在 G6 前确认；失败则 G6 阻塞并按 G0 变更流程重裁，不得降级为 C/C++ |
| open | evidence 保留与恢复顺序 | owner 在 G0 `v29-retention-restore.md` 冻结；未冻结则 G0 不通过 |
| decided | V25OwnerRuntime 形态 | Rust crate + Python FFI binding，同进程单 owner，不走 daemon |
| decided | process body | 首发只支持 one-shot；daemon 另立里程碑 |
| decided | V24 Cordis 表 | 不物理沿用；只借鉴语义和测试 |
| decided | evidence 存储 | PG 语义索引 + V25 append-only observation evidence + 内容寻址不可变 store；恢复顺序由 G0 合同冻结 |
| decided | wall-clock | 库内 coarse epoch；硬墙钟拒绝或走 V25 |
| decided | 多租户敌对代码 | 非目标；受信批准制 |
| decided | V28/EOS | 作为 V29 公共 API 的上层消费者，不进入核心 schema |

---

## 16. 完成定义

V29 第一完整版本完成当且仅当：

1. 干净 checkout 可构建、安装、启动；
2. Cordis 插件可 install/activate/invoke/upgrade/dispose；
3. C17、Rust、JS/TS 三种 body 共享同一 ABI 并通过 golden/negative 矩阵，其中 JS/TS 提供非 LLVM 独立生态证明；
4. 真实 PostgreSQL 18.4 backend 内完成 wasm step；
5. 真实 guest→host→guest invoke/query 与 capability/reentry 矩阵通过；
6. 所有 process/external IO 经 V25 claim→boundary→execute→evidence→settle；
7. Agent run 完成 model→tool→plugin→receipt→model 闭环；
8. start/poll/wait/cancel/steer/respond 六动词、Request replay/conflict、SessionBinding 线性化与冷恢复通过；
9. TerminalCommitBarrier 各阶段、SuccessorReadiness、terminal steer successor 与 teardown debt 阻塞通过；
10. 崩溃、并发、unknown、cleanup debt 不产生重复副作用或伪成功；unknown listener 计入 terminal-child 计数并产生 `blocked_unknown`；V25 外部 child 在父失败时只 compensation 或保留 debt，不宣称随父事务回滚；
11. 合同、vectors、教程、runbook、conformance matrix、deviation ledger 完整，且 G8 restore drill 通过；
12. G8 `docs/reviews/v29-final-review.md` 对实现与证据 accept，零未解决 blocker/major。

---

## 17. EGM 评审处置与 G0 交接

### 17.1 已关闭的设计级问题

- Stage 5：V25 外部 child 与父回滚边界、unknown listener 终止、PG 语义权威与字节存储分离；
- Stage 6：ExternalObligation durable attribution、Cordis SessionBinding/Request 单写者、closed envelope、run-state/operator 合同、terminal-child 记账、debt ledger、四标签 outcome、identity/digest、IdleGuard、event authority、generation/key；
- Stage 7：备选方案、create-before-claim、V25OwnerRuntime 调用链、terminal 不可变、query snapshot、schema 命名、process wire、DriverPort/drain、provider gateway、多语言最小集；
- Stage 8：Provider Gateway `responded_error` 闭集；
- Stage 9：approval 在 compensation boundary 原子重验、exact reservation、outbound frame 全量校验、permit custody vendor、runtime/cwd 可信根、additive migration、G0–G8 文件边界。

### 17.2 保留给 G0 的实现级冻结项

以下不是设计缺口，而是 G0 必须产出的可执行合同：

1. `v29-exec-seam/v1` 逐方法 JSON Schema、golden vectors、错误与 replay/conflict 矩阵；
2. `v29-obligation-api/v1` 逐字段 SQL/API 合同与状态迁移向量；
3. `0001`–`0006` migration 与 exact SQL 文件/列/约束/角色一一映射；
4. 完整 vendored V25 core/process/owner 源清单、permit custody API 与 FFI 生命周期；
5. PostgreSQL role/GRANT/SECURITY DEFINER/search_path 矩阵；
6. G0–G8 逐 gate 命令、vector manifest、receipt/coverage schema；
7. G3 支持平台、owner/child UID、trusted-root 建立与原子路径校验方案；
8. evidence 保留范围、高水位、restore epoch 检查单与 restore drill 判据。W9 committed-branch（COMMIT-in-flight）仍是证据项，不补写成定理。
9. compensation admission 回执与 §9.1 的 principal 作用域一致：同一请求按 principal、同键、同 payload 关联，不以裸 `(obligation, request_key)` 跨 principal 去重。ACK 丢失后同一请求只扣一次 admission；异 payload 不误 replay。
10. 依赖对端去重的负向量只覆盖该路径：只有账本 key、没有现有 wire 字段，或承载键字节跨 attempt 不同，则拒绝该策略。可信 `known_not_sent` 仍按既有安全类开新 attempt。不扩 v1 帧，不纳入 r2 `acquire`/`inspect`。
11. 跨层写者/提交点全表（V25 attempt、原 obligation、compensation attempt、Cordis effect/run/debt，以及 boundary 前的 `known_not_sent`）留在 G0。本设计不新增该表。不要因表未冻结而删除 `settled → compensating`，或让 `send_uncertain` 自动重发。

### 17.3 评审通道说明

Stage 6 与 Stage 9 style 曾出现 reviewer timeout，未将 timeout 视为通过；最终结论基于已成功返回的 design、structural、comprehension、zoom-out、implementation-readiness 与 codebase-details 报告。早期同名 stale 报告（目标为 V27/V24/v15）已排除，不计入 V29 评审。
