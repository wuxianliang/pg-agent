# V29 Obligation API v1（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认；签认前不是只读合同 |
| 上游 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §4.3、§8.7、§9.5、§10.3、§17.2 |

## 1. 范围

冻结 `ExternalObligationService` 的 SQL/API 逻辑合同、状态迁移、CAS/replay、compensation admission、approval 撤销/过期和 crash-window 向量。本文是逻辑 schema 合同；精确 SQL 类型、约束和 migration 文件由 `v29-authority-matrix.md` 与 0001–0006 migration 映射锁定。

## 2. 逻辑表

### 2.1 `v29_exec.external_obligations`

关键字段：

```text
obligation_id uuid pk
external_execution_id text unique
origin_execution_id text not null
effect_id, run_id, episode_id, fiber_id logical references
attribution_state ∈ unattributed|adopted
state ∈ planned|boundary_committed|executing|evidence_ready|settled|
      visibility_unknown|unknown|compensating|compensation_not_sent|
      resolved_not_sent|resolved
generation bigint not null
compensation_policy_id text not null
compensation_parameters jsonb not null
created_at, updated_at, resolved_at?
```

关键约束：

- `external_execution_id` 在 claim 前预生成并唯一；
- identity、origin execution、policy binding immutable；
- `generation` 单调递增，是所有 CAS 的版本；
- Cordis 引用是逻辑引用，不建跨 schema FK；adoption 只能由 Service 验证原 identity 后写入。

### 2.2 `v29_exec.compensation_attempts`

关键字段：`compensation_execution_id, obligation_id, attempt, state, boundary_ref?, evidence_ref?, admission_receipt_ref?, created_at, settled_at?`。

- compensation 必须拥有独立 execution/attempt/boundary/evidence，不复用原执行身份；
- admission 失败回执与 attempt 行在同一事务提交；
- 每 obligation 最多 3 次 compensation attempt、总墙钟 5min；新 request_key 不重置预算。

### 2.3 `v29_cordis.operator_approvals`

关键字段：`approval_ref pk, run_id, obligation_id, compensation_policy_id, issued_by, expiry_ms, revoked_at?, consumed_boundary_ref?, created_at`。

- approval 绑定 run/obligation/policy；
- boundary 消费与 `approval_revoke` 写同一行，冲突写锁保持到事务结束；
- expiry 只在持锁检查点和动作紧前检查点解释，不承诺 COMMIT 前墙钟过期使 boundary 为零。

## 3. API envelope

使用 `v29-exec-seam/v1` envelope。所有写方法携带 `request_key`；CAS 方法携带 `expected_version`。

方法闭集：

```text
create, mark_boundary_committed, mark_executing, mark_evidence_ready,
mark_settled, mark_visibility_unknown, mark_unknown, start_compensation,
mark_compensated, mark_compensation_failed, mark_compensation_not_sent,
mark_not_sent, resolve, classify_visibility, reconcile_orphan, get
```

错误：`invalid_args, request_conflict, policy_mismatch, approval_invalid, invalid_state, not_found_or_denied, permission_denied, stale_generation, unknown`。

## 4. 状态迁移

```text
planned → boundary_committed → executing → evidence_ready → settled
planned → visibility_unknown → boundary_committed | resolved_not_sent | unknown
planned → resolved_not_sent                         # 与首次 claim 共享 CAS
visibility_unknown → resolved_not_sent              # 确认无 claim 且无 boundary，且 CAS 胜出
boundary_committed/executing/visibility_unknown → unknown
evidence_ready → settled | compensating
settled → resolved | compensating
unknown → settled | resolved | compensating | unknown
compensating → resolved | unknown | compensation_not_sent
compensation_not_sent → compensating                # 预算未尽
```

语义：

- `mark_not_sent` 只用于原动作 obligation `resolved_not_sent`，必须走首次 claim 共享 CAS；compensating 不得调用。
- `mark_compensation_not_sent` 只表示当前 compensation attempt 未发送；不改 effect 为 not_sent，不清除原 boundary，不把原 debt 标 resolved。
- `settled → compensating` 合法；`known_not_sent/resolved_not_sent` 不可补偿。
- `unknown → compensating` 仅 policy `unknown_safe=true` 且动作可证明 no-op/幂等。

## 5. Admission、approval 与 receipt

- 参数非法、`policy_mismatch`、状态不允许：不插入 attempt、不扣预算、不写 receipt，返回 `disposition=invalid`；error.code 分别为最具体的 `invalid_args/policy_mismatch/invalid_state`。
- 批准缺失、撤销或过期且仍有 admission 预算：同一事务插入 compensation attempt、计预算、写 `ok=false,error.code=approval_invalid,disposition=committed` 失败回执；不改原 obligation/debt。
- 同 principal、同 key、同 payload 重放只返回原回执，不插第二行、不再扣预算；异 payload conflict。
- 持锁检查点：boundary 事务锁定 obligation、approval、policy，重验绑定、未撤销、检查点可见时刻未过期，然后写 boundary 并消费 approval。
- 动作紧前检查点：外部动作前用保守时间上界重验有效期与 lease；失败不发起动作，保留已提交 boundary。
- `approval_revoke` 确定结果只有 `revoked` 与 `already_crossed`；提交结果不可见则按 Request `unknown` 规则。

## 6. Crash-window vectors

| vector | 通过条件 |
|---|---|
| OA-CLAIM-CAS-001 | 首次 claim 与 planned→resolved_not_sent CAS 互斥，败方零写 |
| OA-CLAIMED-NO-BOUNDARY-001 | 已有 claim 无 boundary 时只能在 V25 fence 上 known_not_sent/commit_boundary 二选一 |
| OA-VISIBILITY-001 | ledger 不可读时 visibility_unknown，禁止外呼或补偿猜测 |
| OA-COMP-NOTSENT-001 | compensation_not_sent 不改写原 effect/boundary/debt |
| OA-ADMIT-001 | approval_invalid 与 admission attempt/预算/失败回执同事务 |
| OA-ADMIT-REPLAY-001 | ACK 丢失后同 principal/key/payload 不重插、不二次扣预算 |
| OA-APPROVAL-001 | revoke-first 与 boundary-first 两方向按同一行锁串行 |
| OA-EXPIRY-001 | 持锁检查点已过期零 boundary；通过后 COMMIT 前到期允许提交 |
| OA-EXPIRY-002 | COMMIT 后动作前到期则不发起动作，boundary 保留 |
| OA-RESTORE-001 | 跨 restore 后缺行不得作为 not-sent 证据 |
| OA-CANCEL-001 | 已提交 cancel intent 后 found 不恢复 running |

## 7. 非目标

不新增 compensation policy 字段；不自动重发 `send_uncertain`；不创建第二套 obligation 写者；不把跨层全表写在主设计正文，跨层写者矩阵见 `v29-authority-matrix.md`。
