# V25 外部执行核心设计（External Execution Core）

日期：2026-12-06 · 版本：v25-core-design-r4 · 状态：**EGM 复核通过（blocker=0），可进入 RepoPrompt Deep Plan；未实施，非生产批准**

当前入口为本稿。旧 [execution host core](v25-execution-host-core-2026-12-03.md)、[process backend contract](v25-process-backend-contract-v1-2026-12-03.md)、[Rust control pump 设计](v25-rust-control-pump-2026-11-06.md) 与 [旧计划](../plans/v25-rust-control-pump-2026-11-06.md) 均为历史参考；完整存档规则见 [V25 存档索引](v25-archive-index-2026-12-06.md)。冲突时以本稿为准，历史 receipt 不得作为本稿验收证据。

## 1. 一句话目标

为 pg-agent 提供一个小而硬的**事务外执行核心**：任何 host/owner 在 PostgreSQL 事务之外发起不可回滚动作前，必须以可恢复、可对账、不可隐式重试的方式取得资格、记录边界、执行并结算。

本稿只定义外部执行机制，不定义 V24/V26 的 Fiber、episode、pin、inverse 或物理表。

## 2. 范围

### 2.1 交付范围

1. 语言无关的执行安全合同、逻辑账本合同与状态机；
2. `LedgerPort`、`Clock`、`Executor`、`EvidenceStore`、`IdleGuard` 五个最小端口；
3. 一个 Rust reference owner 与纯 core crate；
4. 一个自包含的 one-shot process `invoke` profile；
5. Fake ledger / Fake executor / 本地假 backend 的 conformance 向量；
6. V24/V26 集成边界与差距报告，不实现生产接线。

### 2.2 明确非目标

- 不迁移旧 V25 的 95k 行 Rust 工程；
- 不恢复 M0–M3 全量计划、Python byte parity、shadow tape 或 UI/provider 兼容；
- 不做多语言 owner；多语言只允许出现在 wasm plugin body 与 process backend；
- 不实现 Fiber/Cordis/episode/pin/inverse；
- 不绑定 V24 或 V26 的物理表、函数或角色；
- 不实现 PostgreSQL LedgerPort adapter、daemon/session、host import、wasm 执行、公平调度、多主机或并发多 owner；
- 不承诺外部 exactly-once 或多租户沙箱；
- 不把 reference owner 称为生产批准。

## 3. 分层与依赖

```text
ExternalExecutionCore（语言无关）
  identity / ticket / permit / state machine / three-state outcome
      │
      ├── LedgerPort     逻辑权威账本
      ├── Clock          ledger 时间样本 + monotonic elapsed
      ├── IdleGuard      owner 控制连接的 IDLE 临界区
      ├── Executor       一次已批准的 external action
      └── EvidenceStore  durable、最小化、可接管证据

RustReferenceOwner
  单 active incarnation / fencing / admission / recovery
      │
      └── ProcessInvokeProfile
          artifact identity / line-json invoke / spawn / deadline / cleanup

FutureAdapters（本稿不实现）
  PostgresLedgerAdapter / V24LedgerAdapter / V26CordisAdapter
```

依赖规则：

- core 只依赖端口语义，不依赖 Rust、PostgreSQL driver 或具体 schema；
- C1/C12 的 PostgreSQL 权威与公开 SQL/API 约束由未来 Postgres ledger adapter 承担；
- Fake ledger 必须实现与逻辑账本相同的 CAS、幂等和可见性义务；
- 在真实 adapter 验收前，reference owner 只能声称符合 **core port contract**，不能声称已满足完整 PostgreSQL 核心；
- process profile 不理解 Fiber/Cordis；adapter 不得把组合词注入 core；
- core 不得直接 DML 任何表。

## 4. 两类对象：持久执行记录与一次性许可

### 4.1 ExecutionRecord（可恢复、不可变身份）

```text
ExecutionRecord = {
  execution_id,
  attempt,
  idempotency_key,
  original_fence,
  original_owner,
  artifact_ref,
  input_bytes_sha256,
  budget,
  deadline,
  retry_policy
}
```

- `execution_id` 在首次 durable intent 前生成；
- `attempt` 从 1 开始，新物理尝试必须新 attempt；
- `idempotency_key` 在同一 execution 的 attempt 间稳定；
- `original_fence/original_owner` 只用于原身份匹配，不能给 successor 授权；
- `ticket_digest` 是 ledger 从完整 ExecutionRecord 计算的派生列，不嵌入 ExecutionRecord 本身；
- 记录可重读，用于审计、幂等 settle 和 reconcile；
- `retry_policy` 是账本/组合层批准的版本化声明，owner 不得自行推断。

### 4.2 DispatchPermit（临时、单次、不可克隆）

```text
DispatchPermit = {
  execution_record_digest,
  captured_fence,
  authorization_expiry,
  consumed_boundary_id?
}
```

- 只有 LedgerPort 的 `claim` 返回 permit；
- permit 绑定已提交 intent，不可序列化后跨重启恢复；
- `commit_boundary(permit)` 原子消费 permit 并返回 boundary；
- 同一 permit 重复提交只能返回原 boundary replay，不能产生第二个 boundary 或第二次外呼；
- 重启后只能读取 ExecutionRecord，不能重新制造 permit。

## 5. 三态与账本状态

### 5.1 外部结局闭集

```text
known_not_sent       可证明未发起任何 irreversible external action
responded{ok|error}  完整、合法、可关联的响应；业务错误属于 responded{error}
send_uncertain       不能证明未发生，也没有完整有效响应
```

`manual_debt` 是附加标记，不是第四态。cancel/timeout 不撤回已发生动作。

### 5.2 显式迁移表

| 当前状态 | 事件 | 后继 | 权威写入者 |
|---|---|---|---|
| `PLANNED` | claim/CAS 成功 | `CLAIMED` + permit | ledger |
| `CLAIMED` | boundary COMMIT 成功 | `DISPATCHED` | ledger |
| `CLAIMED` | 外呼前失败且无动作证据 | `SETTLED{known_not_sent}` | owner 提交，ledger CAS |
| `DISPATCHED` | 完整响应证据 durable | `RECEIPTED{responded}` | evidence + ledger |
| `DISPATCHED` | 可信负证据证明未开始 | `RECEIPTED{known_not_sent}` | evidence + ledger |
| `DISPATCHED` | 响应缺失/坏帧/超时/证据不足 | `RECEIPTED{send_uncertain}` | evidence + ledger |
| `RECEIPTED` | 原身份 settle | `SETTLED{outcome}` | ledger |
| `SETTLED` | 同身份重放 | 原记录 replay | ledger |
| `SETTLED` | late evidence | 只追加证据，不覆盖 outcome | evidence/audit |

- `RECEIPTED` 是 durable observation，不是成功标志；
- `responded{error}` 可结算为业务错误终态，不重发同一 attempt；
- `known_not_sent` 结算为确定未发送终局；
- `send_uncertain` 结算为 `UNKNOWN_DEBT` 账本终态，禁止自动重试；后续证据只能 annotate/reconcile，不能覆盖为成功；
- `SETTLED` 不表示外部动作成功。

## 6. Dispatch 顺序

1. `claim(record, current_auth)` 在同一短事务内写入 intent、CAS 原 fence/状态并提交；COMMIT 确认后返回单次 permit；
2. 核验 permit、artifact、input digest、retry policy 与 profile；
3. 在第二个独立短事务写入并 COMMIT dispatch boundary，原子消费 permit；
4. 确认 boundary 对接管者可见；
5. 进入 IdleGuard，确认 owner 控制集合内每连接 IDLE，并在外呼期间禁止其他 DB borrower；
6. Clock 用新鲜 ledger 样本计算保守剩余 lease；
7. 动作紧前 `revalidate(current_auth, record)`，要求 current fence 有效、样本新鲜、剩余 lease ≥ action deadline + cleanup margin；
8. 才允许发起 external action；
9. 响应/缺失证据先 durable，再以原身份和当前有效授权 settle/reconcile。

intent 与 boundary 是两个独立短事务。claim 回执丢失时，恢复者重读 ledger：已存在 intent 则按原身份继续，确认不存在才可重新 claim；不得依据本地是否收到回执猜测。

任何情况下无 committed boundary 都不得外呼。事后分类与 dispatch 授权必须分开。

## 7. Fencing、身份与对账矩阵

| 场景 | 原身份 | 当前授权 | 允许动作 |
|---|---|---|---|
| 原 owner 正常 settle | 原 execution/attempt/token/key | 原 fence 仍有效 | 幂等 settle |
| 原 owner fence 已失效 | 原身份 | stale fence | 拒绝 settle/dispatch |
| successor reconcile | 原身份/原 fence | successor 当前有效 fence | `reconcile_original` |
| successor 想重新 dispatch | 原身份 | 新 fence | 拒绝；只能由策略创建新 attempt |
| late response，attempt 未 settle | 原身份 | 当前有效 fence | 追加证据并幂等 settle 原 attempt |
| late response，attempt 已 settle | 原身份 | 任意 | 只追加证据，不覆盖 outcome |
| settle 回执丢失后重放 | 原身份 | 当前有效 fence | 返回原 settle receipt |

`reconcile_original` 的两个输入必须分离：

```text
original_identity = {execution_id, attempt, original_fence, idempotency_key}
current_auth     = {owner, current_fence, lease_observation}
```

## 8. Failover 与 quarantine

base profile 只支持**同主机、顺序接管**，不支持并发 active owner。

ledger 必须持久化 owner incarnation：

```text
OwnerIncarnation = {
  owner,
  fence,
  activated_at,
  admit_after,
  max_action_deadline,
  cleanup_margin,
  termination_evidence?
}
```

规则：

1. successor 必须先证明旧 owner 已终止；
2. 旧 fence 签发的每个 dispatch authorization 有不可延长的 `authorization_expiry`；
3. `admit_after = max(旧 fence 全部 authorization_expiry) + cleanup_margin`，使用保守 ledger 时间；
4. successor 在 `admit_after` 前不得 claim/dispatch；
5. A→B→C 快速接管时，每个新 fence 都必须等待前一 fence 的完整 expiry + cleanup；
6. 旧 owner 存活、时间样本未知、授权上界缺失或证据不可读时禁止接管并记 debt；
7. quarantine 只处理旧外呼窗口，不替代 evidence 可见性和 ledger 可见性检查。

## 9. 时间、IDLE 与 deadline

### 9.1 Clock 合同

```text
remaining_lease =
  max(0, lease_until - ledger_time_upper_bound
         - monotonic_elapsed_since_capture - rtt_upper_bound)
```

- 采样在 IdleGuard 内、revalidate 前进行；记录 `captured_at_mono`；
- `monotonic_elapsed_since_capture` 从 `captured_at_mono` 算到动作紧前的重新检查点；
- `rtt_upper_bound` 只覆盖该次 ledger 查询发送到返回后 IDLE 确认的区间，不与 elapsed 重复扣减；
- revalidate 若返回新样本，则用新样本替换旧值并重置 elapsed 起点；
- 样本过期、区间缺失、时钟回拨或无法保守扣除时返回 `unknown` 并拒绝 dispatch；
- quarantine 与 lease 使用同一时间模型。

### 9.2 IdleGuard 合同

- 覆盖 owner 控制且可能持有执行域资源的所有连接；
- 进入 guard 后禁止其他任务借用这些连接；
- 每连接必须确认 `transaction_status=IDLE`；
- 无法枚举、检查失败或状态未知即 fail-closed；
- guard 一直保持到外部动作结束并重新进入短事务前。

### 9.3 cancel/timeout 窗口

| 窗口 | 分类 | 清理/结算 |
|---|---|---|
| boundary 前取消 | `known_not_sent`（恢复后重读确认无 committed boundary） | 无外呼，settle not_sent |
| boundary 后、动作前取消 | 默认 `send_uncertain`，除非可信负证据 | 不重发 |
| 已发送后 timeout | `send_uncertain` | 终止等待、清理、记 debt |
| 完整响应后清理 timeout | `responded` + residual debt | 不改写响应，隔离 profile |
| 清理成功但响应缺失 | `send_uncertain` | 清理成功不证明未执行 |

恢复分类以重读 ledger 的 committed boundary 为准；claim/boundary COMMIT 回执丢失见 E1 `boundary-COMMIT-outcome-unknown` 向量，不得按崩溃前的本地程序位置分类。

## 10. Digest 与证据

### 10.1 Digest 规则

- `input_bytes_sha256 = SHA-256("v25.input.v1\0" || exact_wire_bytes)`；
- `artifact_digest = SHA-256("v25.process.artifact.v1\0" || raw_artifact_bytes)`；
- `runtime_digest = SHA-256("v25.process.runtime.v1\0" || runtime_identity_bytes)`；
- `ticket_digest = SHA-256("v25.ticket.v1\0" || canonical_json(ExecutionRecord))`；ExecutionRecord 不含 ticket_digest，ledger 派生保存；
- canonical JSON：UTF-8、键按 UTF-8 字节排序、紧凑分隔符、仅安全整数、无浮点/重复键/孤立代理项；
- 必须能从 evidence 找回 exact wire bytes 或确定重建规则；语义 JSON 重新规范化不能替代 exact bytes。

### 10.2 EvidenceRecord（逻辑 schema）

```text
{
  schema_version,
  execution_id, attempt, idempotency_key,
  original_fence, current_fence,
  ticket_digest, boundary_id,
  observation, response_digest?,
  wire_sha256, monotonic_ms, ledger_time_interval,
  exit_code?, signal?, timed_out?,
  stderr_truncated, cleanup_status, residual_debt?,
  artifact_digest, runtime_digest
}
```

- evidence 非权威，不替代 ledger outcome；
- 只存 digest、分类、计时和必要元数据，不存秘密/provider 原文；
- 本地 append-only JSONL 仅支持同主机接管；目录 0700、文件 0600、`O_EXCL` 新建；
- 写入失败、部分追加或 successor 不可读必须 fail-closed；
- 历史 evidence 不得覆盖重写。

## 11. Process invoke profile v1

profile id：`v25-process-invoke-v1`。帧形状复用 V24 `line-json.v2` 的 **invoke 子集**，但本稿是独立权威。

与 V24 当前实现的具名差异：

1. **stderr 超限**：V24 归 unknown；本 profile 截断并记 `stderr_truncated`，不改变合法响应分类；
2. **meta**：V24 只要求 meta 为 object；本 profile 收紧为仅允许非负整数 `wall_ms`。

因此 `v25-process-invoke-v1` 不是 V24 实现的逐字节兼容别名；共享的是 invoke 帧外形，不共享全部运行时分类策略。

### 11.1 ArtifactRef 与批准

```text
ArtifactRef = {
  artifact_digest, artifact_mode: script|executable,
  runtime_digest, approval_id, descriptor_digest
}
```

- `script`：`[absolute_interpreter, absolute_artifact]`；
- `executable`：`[absolute_launcher, absolute_artifact]`，launcher 只 execve；
- 禁止 shell/PATH 解析；
- 批准目录不可被 backend/非受信主体写；无法闭合替换窗口时，executable 必须使用已核验 fd；
- descriptor 必须声明 timeout、stdout/stderr cap、env/cwd/resource 与 retry policy；
- base profile 不提供对端幂等/inspect；`idempotency_key` 只用于 host 关联，不能假设 backend 去重。

### 11.2 精确请求

```json
{"v":2,"operation":"invoke","reservation":"v25:<execution_id>:<attempt>","args":{"input":{"...":"strict JSON"}},"tool":"approved_entry"}
```

- 顶层键闭集：`v,operation,reservation,args,tool`；
- `operation` 仅 `invoke`；
- `reservation` 为 UTF-8 string，1..256 bytes，匹配 `^[A-Za-z0-9][A-Za-z0-9._:@-]{0,255}$`；
- `tool` 匹配 `^[a-z][a-z0-9_.-]{0,127}$`；
- `args` 仅允许 descriptor 声明的键；base 保留 `input`，其余键由 descriptor schema 封闭；
- 请求含 LF ≤1 MiB；深度 ≤64；单对象键 ≤1024；总键数 ≤4096；
- strict J：拒绝浮点、非安全整数、`-0`、重复键、非法常量、BOM、孤立代理项；
- 请求字节由 canonical JSON + 单个 LF 构成。

### 11.3 精确响应

成功（exit 0）：

```json
{"v":2,"ok":true,"result":{"value":{"...":"strict JSON"},"meta":{"wall_ms":1}}}
```

- 顶层键恰为 `v,ok,result`；
- `result` 键闭集 `{value}` 或 `{value,meta}`；
- `meta` 若存在必须为 object，base 仅允许非负整数 `wall_ms`，且不是计费/deadline 权威。

已知业务错误（exit 3）：

```json
{"v":2,"ok":false,"error":{"code":"typed_error","message":"bounded untrusted text"}}
```

- 顶层键恰为 `v,ok,error`；
- `error` 键恰为 `code,message`；
- `code` 匹配 `^[a-z][a-z0-9_]{0,63}$`；
- `message` ≤1024 UTF-8 bytes，按不可信且可能泄漏文本处理。

响应含 LF ≤64 KiB；stderr 保留 ≤16 KiB。stdout 超限后继续 drain 并清理进程。

### 11.4 完整分类表

| 观察 | 分类 |
|---|---|
| exit 0 + 唯一合法成功帧 | `responded{ok}` |
| exit 3 + 唯一合法错误帧 | `responded{error}` |
| spawn/exec 错误管道证明目标未开始 | `known_not_sent` |
| boundary 前批准/预检/artifact 核验失败 | `known_not_sent` |
| timeout、signal、非 0/3 exit、EOF/半帧、坏 UTF-8、额外行、缺 LF、重复键、非法数值、stdout 超限 | `send_uncertain` |
| stderr 超限 | 截断并记 `stderr_truncated`，不改变合法响应分类 |
| 完整响应已取得但清理失败 | `responded` + residual/manual debt，隔离 artifact/profile |
| 无法证明直接子进程 reaped 且 process group/cgroup 无残留 | 无完整响应时 `send_uncertain`；有完整响应时保留 responded + debt |

### 11.5 关联与清理

- 一个进程/pipe 上下文独占绑定一个 attempt ticket；response 不需回显 reservation；
- 进程退出后必须 reaped 直接子进程，并尽量 kill process group、等待无残留；
- 无法清理时隔离该 artifact/profile，不得让 residual 无限扩大；
- late frame 只能作为原 attempt 证据。

## 12. LedgerPort 最小合同

```text
claim(record, current_auth) -> DispatchPermit | Invalid | Unknown
commit_boundary(permit) -> BoundaryReceipt | Replay | Conflict
revalidate(current_auth, record) -> Valid{lease_observation} | Invalid | Unknown
settle(original_identity, current_auth, outcome, outcome_digest)
    -> Committed | Replay | Conflict | StaleOwner
reconcile_original(original_identity, current_auth, evidence)
    -> Adopted | Debt | Conflict | StaleOwner
```

- 所有写操作必须 CAS 当前 fence；
- `original_identity` 永不被 current fence 改写；
- `commit_boundary` 的 replay 只返回原 boundary；
- `settle` 的 replay 只返回原 receipt；
- `reconcile_original` 不能 dispatch；
- 端口不暴露任意 SQL、裸连接或私有表写口。

## 13. Conformance 向量

每个里程碑必须保存版本化 manifest、逐向量结果、receipt 与覆盖矩阵；禁止只跑 happy path。

### E1 core / fake ledger

- 三态与全部合法/禁止迁移；
- permit 单次消费、重复 boundary replay、重启不恢复 permit；
- current fence 失效、successor reconcile、late response、settle-ack-lost；
- boundary-COMMIT-outcome-unknown：重读有 boundary 则 uncertain，确认无 boundary 才 not_sent；
- IdleGuard 非 IDLE、探针后并发 borrower、状态未知；
- Clock 样本过期、RTT 缺失、时钟回拨、quarantine 边界；
- A→B→C 快速 failover；
- evidence 写入失败、部分追加、successor 不可读；
- digest 对 exact wire bytes 的敏感性与不同序列化负例。

### E2 process profile

- 合法 invoke 正例、exit 3 业务错误；
- malformed、重复键、额外帧、缺 LF、非法 UTF-8、浮点、非安全整数、深度/键数/字节超限；
- artifact/runtime/argv 篡改、核验后替换、env/fd/secret 泄漏；
- spawn 前失败、timeout、signal、stdout/stderr 超限；
- 后代持 pipe、process group 清理、清理失败与 responded 正交；
- unknown 零自动重试、零第二次外呼。

### E3 Rust owner

- 上述 E1/E2 向量在 owner 编排层重放；
- 单 active incarnation、顺序 successor、admission 关闭与恢复；
- 证据/ledger 可见性失败时 fail-closed；
- 不链接 wasmtime、不依赖 V24/V26 物理表、不调用真实 provider。

## 14. 最小里程碑与出口

| 阶段 | 输入 | 具体产出 | 退出判据 |
|---|---|---|---|
| E0 合同冻结 | 本稿、EGM 报告、存档索引 | 冻结设计、裁决记录、归档声明 | blocker=0；§16 无未关闭项 |
| E1 纯 core | E0 | `v25/core/` Rust crate、neutral schema、fake ledger/clock/evidence、`e1_vectors.json` | E1 向量全绿；无 PG/process 依赖 |
| E2 process profile | E1 | `v25/process/`、假 backend、`e2_vectors.json` | E2 向量全绿；无真实 provider |
| E3 reference owner | E1+E2 | `v25/owner/`、崩溃/failover harness、`e3_vectors.json` | E3 向量全绿；仅 port-conformant |
| E4 接缝报告 | E0；V26 Fiber 门禁 | `docs/reviews/v25-v24-v26-seam-*.md` | 只读报告；无生产 SQL/角色/接线 |

E0–E3 是当前开发承诺。E4 拆为：

- **E4a V24 neutral/fixture seam**：可在 V26 Fiber 前做，只映射逻辑 outcome，不绑定物理表；
- **E4b V26 production seam**：必须等 V26 Fiber 逻辑合同完成，本稿不授权实施。

## 15. 与 V24/V26 的关系

- V24：未来 L1 effect/claim/receipt 账本；不把 V24 Fiber 当完成态；
- V25：只拥有事务外执行机制与 Rust reference owner；
- V26：拥有 wasm 机制与 Cordis 组合语义；本稿不理解 Fiber/pin/episode/inverse；
- wasm body 与 process body 并列，不共享 transport/artifact trust；
- 当前不决定 V26 组合物理表，也不决定 V24 表复用；
- E0 收尾必须把 V26 下游文档中对旧 V25 两份合同的精确引用更新为指向本稿；旧稿链接只能标为历史参考。

## 16. E0 裁决记录（本稿冻结的默认值）

| 项 | 默认值 | 阻塞阶段 |
|---|---|---|
| core 语言 | Rust 1.96.0，纯 crate，不依赖 PG/wasmtime | E1 |
| 真实 PostgreSQL adapter | 不在 E1–E3；只交付逻辑端口与 fake | E4b |
| process 范围 | 仅 one-shot `invoke`；无 prepare/release/inspect/daemon | E2 |
| wire 名称 | `v25-process-invoke-v1`，显式声明复用 v2 invoke 帧形状 | E2 |
| stderr 策略 | 截断、记标记、不改变合法响应分类 | E2 |
| evidence 物理形态 | 同主机 append-only JSONL，0700/0600/O_EXCL | E1 |
| failover 参数 | 必须由 descriptor 提供 `max_action_deadline` 与 `cleanup_margin`；缺失即 invalid，不内置生产默认值 | E1/E3 |
| 跨主机 | 不支持 | E1/E3 |
| V24 表复用 | 不在本稿裁决 | E4b |
| V26 Fiber 完成门槛 | 逻辑身份、权威写口、逆/退役、观察隔离、并发/崩溃 gate 全部闭合 | E4b |
| Deep Plan 首批交付 | manifest/receipt 最小 schema、descriptor digest 精确输入、E2/E3 fault-injection 清单 | E1/E2 计划前置 |

本稿 E0 冻结后不再保留“由实现者静默选择”的承重项；后续变更必须升版并重跑受影响向量。
