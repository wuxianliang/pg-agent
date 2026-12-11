# V29 Exec Seam v1（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认；签认前不是只读合同 |
| 上游 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §4.3、§8.2–§8.7、§17.2 |

## 1. 范围

本合同冻结 Cordis↔V25 adapter 的公共 envelope、方法闭集、字段所有权、replay/conflict、outcome 映射、retry policy 翻译和版本兼容。它不授权实现，不扩 v1 process 帧，不把 V26 r2 `acquire/inspect` 纳入必选帧。

## 2. Canonical envelope

```json
{
  "v": 1,
  "request_key": "string",
  "method": "string",
  "obligation_id": "uuid?",
  "expected_version": "integer?",
  "payload": "object"
}
```

```json
{
  "v": 1,
  "ok": "boolean",
  "disposition": "committed|replay|conflict|stale|unknown",
  "obligation": "object?",
  "receipt": "object?",
  "error": "null|{code,retryable,detail?}"
}
```

规则：

- 顶层字段闭集；未知字段、`v!=1`、未知 method 均 `invalid_args`。
- canonical JSON 采用主设计 §5.2：UTF-8、键按字节排序、紧凑分隔符、只允许安全整数、字符串唯一转义式、拒绝重复键/浮点/指数/孤立代理项。
- identity、original execution、policy binding 字段 immutable；CAS 失败 `disposition=stale,error.code=stale_generation`；非法状态 `disposition=stale,error.code=invalid_state`。
- `record_outcome_receipt` 只写原 attempt outcome receipt；`settle` 只消费 visible receipt，二者不得颠倒。

## 3. 方法闭集

### 3.1 LedgerPort

| method | payload 关键字段 | 成功语义 | 主要失败 |
|---|---|---|---|
| `claim` | `record,current_auth` | 写 intent+CAS fence，返回单次 permit | stale fence、identity conflict、ledger unknown |
| `commit_boundary` | `permit` | 原子消费 permit 并写 boundary | permit stale/consumed、ledger unknown |
| `revalidate` | `current_auth,record` | boundary/execute 前重验授权 | stale、revoked、visibility failure |
| `settle` | `original_identity,current_auth,outcome,outcome_digest` | 消费 visible outcome receipt 并 settle | missing receipt、stale、duplicate outcome |
| `reconcile_original` | `original_identity,current_auth,evidence[]` | 用原身份对账，不创建新 attempt | evidence mismatch、visibility failure |
| `reread_record` | `execution_id,attempt` | 只读重查执行记录 | visibility failure |
| `reread_boundary` | `execution_id,attempt` | 只读重查 boundary | visibility failure |

### 3.2 OwnerLedgerPort

| method | 语义 |
|---|---|
| `probe_visibility` | ledger 可见性探针；失败时禁止派发分类 |
| `active_owner_incarnation` | 返回当前 owner incarnation |
| `reread_core_state` | 返回指定 execution/attempt 的核心状态 |
| `record_outcome_receipt` | 写原 attempt 的 outcome receipt，不执行 settle |

### 3.3 ExternalObligationService

`create / mark_boundary_committed / mark_executing / mark_evidence_ready / mark_settled / mark_visibility_unknown / mark_unknown / start_compensation / mark_compensated / mark_compensation_failed / mark_compensation_not_sent / mark_not_sent / resolve / classify_visibility / reconcile_orphan / get`。

所有写方法：

- 请求含 `request_key`；同 principal、同 key、同 canonical payload replay，异 payload conflict；
- 需要 CAS 的方法含 `expected_version`；失败返回 `stale_generation`；
- 非法迁移返回 `invalid_state`；
- `claim` 与 reconciler 的原动作 `resolved_not_sent` 共享 obligation-state CAS/线性化点。

## 4. 字段所有权与写入顺序

| 事实 | 权威写者 | 禁止 |
|---|---|---|
| Cordis effect/run/episode/fiber 身份与组合生命周期 | Cordis command executor / ExternalObligationService 映射字段 | V25 core 理解或改写组合词 |
| external execution、attempt、boundary、outcome、evidence | V25 LedgerPort/OwnerLedgerPort | adapter 复制权威字段形成双写 |
| obligation 状态 | ExternalObligationService | adapter/reconciler/operator 直接写表 |
| ToolResultRecord | V25OwnerRuntime guard/settle 路径 | Cordis 重发以重建输入 |

写入顺序固定：`intent → boundary → execute → evidence → V25 settle → Cordis settlement/projection`。

## 5. Outcome 映射

| V25 core | seam wire | Cordis |
|---|---|---|
| responded_ok | `responded_ok` | `succeeded` |
| responded_error | `responded_error` | `failed` |
| known_not_sent | `known_not_sent` | `not_sent` |
| send_uncertain | `send_uncertain` | `unknown` |

这是 wire 标签拆分，不改变 V25 三态语义。`send_uncertain` 结算为 unknown/UNKNOWN_DEBT 后不得自动重发。

## 6. Retry policy 翻译

- 只有账本批准的版本化策略可创建新 attempt；adapter 不得推断自动重试。
- v1 不得假设 backend 按账本 `idempotency_key` 去重；`reservation = v25:<external_execution_id>:<attempt>` 不是跨 attempt 去重键。
- 依赖对端去重才安全的策略必须满足三项：descriptor 指明现有 wire 字段；该键字节跨 attempt 相同；对端承诺同键不重复执行。缺任一条件拒绝。满足条件也不新增重发许可。
- 有可信负证据的 `known_not_sent` 仍可按既有安全类开新 attempt。
- v1 帧字段闭集不变，不纳入 r2 `acquire/inspect`。

## 7. 版本兼容

| seam | V25 core | Cordis schema | 规则 |
|---|---|---|---|
| v1 | v25-core approved digest | v29 0001–0006 | 未知高版本、digest 不匹配、method 缺失均 fail-closed |

additive 兼容只允许新增 optional 字段且必须升 envelope；闭集字段、method、错误码变化必须升版本。

## 8. Golden/negative vector manifest

| vector | 类型 | 通过条件 |
|---|---|---|
| ES-CANON-001 | golden | canonical request/response bytes、digest、键序、字符串转义稳定 |
| ES-REPLAY-001 | golden | 同 principal/key/payload 返回原 receipt，无第二次状态迁移 |
| ES-CONFLICT-001 | negative | 同 key 异 payload 返回 conflict，零写 |
| ES-STALE-001 | negative | expected_version 旧值返回 stale_generation，零写 |
| ES-CLAIM-CAS-001 | golden | claim 与 resolved_not_sent 同一线性化点；败方不得生成 V25 claim/boundary |
| ES-BOUNDARY-001 | golden | permit 单次消费；boundary 后不可重复 commit |
| ES-OUTCOME-001 | golden | outcome receipt 先于 settle；settle 消费 visible receipt |
| ES-UNKNOWN-001 | negative | send_uncertain 不得自动重发或伪造 success |
| ES-RETRY-001 | negative | 仅账本 key、无 wire 字段的去重策略拒绝新 attempt |
| ES-RETRY-002 | negative | wire 键字节跨 attempt 不同则拒绝该策略 |
| ES-RETRY-003 | golden | 可信 known_not_sent 安全类可开新 attempt |
| ES-VERSION-001 | negative | 未知 method/未知字段/版本不兼容 fail-closed |

## 9. 非目标

不定义 SQL DDL，不定义 process frame 新字段，不允许 provider gateway 绕过 V25，不提供对端 inspect/acquire 义务。
