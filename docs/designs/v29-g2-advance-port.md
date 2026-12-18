---
id: v29-g2-advance-port
revision: 1
type: contract-note
status: draft-for-egm-stage-5-6
date: 2026-12-18
gate: G2
migration_version: 7
---

# V29 G2 — `v24_cordis.advance` 移植规格

| 项 | 值 |
|---|---|
| 状态 | **draft rev 3**；EGM structural round 7 的 9 条事实 blocker 已修正；可达闭包已实测；未冻结 |
| 移植台账 | `docs/plans/v29-g2-port-ledger.json`（172 条逐函数记录） |
| 结论 | **G2 不是从零设计一套命令 API，而是把已经验证过的 `v24/cordis` 内核移植到 `v29_cordis`。** |
| 权威来源 | `v24/cordis/sql/{40_advance,41_lifecycle,42_teardown,44_events,30_triggers,50_permissions}.sql`（事实基准）；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5（语义）；`docs/designs/v29-g0/sql/{0001,0002}.sql`（v29 表） |
| 撤回 | `docs/designs/v29-cordis-command-contract.md`（28-method 合同）**已撤回**，理由见 §1 |

## 1. 为什么撤回 28-method 合同

上一版把 G2 设计成 28 个独立的 `v29_cordis.<method>(bytea)` 函数。EGM 四轮评审（blocker 28 → 36 → 21 → 15）里的绝大多数问题——"没有 `scope_create` 所以第一条正例走不通"、"`fiber_complete_dispose` 的前置永远无法满足"、"`linked → settled` 没有写者"、"pin 释放顺序矛盾"——**都是这个错误分解的产物**：方法级的可达性在 v24 的模型里根本不存在，因为根本没有方法级 API。

v24 的真实形态是：

- **`v24_cordis.advance(p_effect_id uuid, p_outcome jsonb) RETURNS jsonb` 是唯一的 `SECURITY DEFINER` 写口**，也是唯一的领域写者；
- 其余 **172 个** = `40_advance` 32 + `41_lifecycle` 58 + `42_teardown` 29 + `43_loop` 27 + `44_events` 18（共 164 个函数）+ `30_triggers` 的 8 个 trigger guard；全部是 private INVOKER；
- 命令不是"方法调用"，而是**一个声明式 payload → seed 出需要加锁的既有行 → admit_and_apply → 产出 effect 树 → 由 claim/success/failure/unknown 类推进**；
- 正确性由 **40 条串行 gate**（dp1–dp5 的 39 条 + `test_boundaries.py`）保证，dp6 的 `CDP6-S/R/U-H/B` 在 `v24/cordis/dp6/README.md` 记录为通过。

所以 G2 的设计工作量接近零，实现工作量是把内核移植到 v29 的表名、canonical bytea 信封和 `v29_cordis` 上。

**实测规模**（`docs/plans/v29-g2-port-ledger.json`，按 `v24_cordis.<fn>(` 文本调用的传递闭包计算）：

| 项 | 值 |
|---|---|
| 函数定义总数 | 172 |
| 可从 `v24_cordis.advance` 到达 | **159** |
| 不可达 | 13（其中 8 个是挂在表上的 trigger guard，仍必须移植；其余 5 个在任何 SQL 文本中都没有调用点） |
| 源 SQL 总行数 | 6278 |

这个数字否掉了"按文件切 G2/G4"的旧假设：**`43_loop` 的 27 个函数全部可从 `advance` 到达**，因为 claim/settlement 协议本身就在 `advance` 里。G4 不是"v24 的 loop"，而是 v29 自己的六动词 session/terminal barrier（来自 v27，见 §7）。

## 2. v24 的真实合同（逐项冻结）

### 2.1 请求信封

```json
{"v": 1,
 "class": "command | claim | success | failure | unknown",
 "claim": null | {"attempt": int, "fence": int, "owner": text},
 "body": {...},
 "receipt_key": "optional string"}
```

| class | `claim` | `body` 闭集 |
|---|---|---|
| `command` | 必须 `null` | `{op:"admit_and_apply", kind, request_key, canonical_bytes(base64), payload}` |
| `claim` | 必须 `null` | `{lease_ms}`，1–300000 |
| `success` / `failure` / `unknown` | 必须 `{attempt, fence, owner}` | 该 effect 的 outcome；`unknown` 额外禁止含 `successors`/`intents` |

`command.kind ∈ {command_install, command_reconcile, command_dispose}`。`command_reconcile` 的 `payload.action ∈ {on, off, retry, ensure, advance}`，并强制 `request_key` 必须以 `cordis/reconcile/` 开头当且仅当 `action='advance'`（`reserved_key_pairing`）。

`canonical_bytes` 必须是 `payload` 的 canonical JSON：函数内重算并逐字节比较，不符即 `invalid_args`。

### 2.2 响应

**两类互斥的响应形态**（v24 实际如此，不是我上一版发明的 `ok/disposition/error/result` 交叉表）：

成功：
```json
{"v": 1, "disposition": "...", "effect_id": "uuid", "emitted": [...], "revision": int, "claim": {...}|null, "ready_effects": [...]}
```

失败：
```json
{"v": 1, "error": {"code": "...", "detail": {...}}}
```

`disposition ∈ {committed, claimed, replay, deferred}`（**4 个**）。`blocked_unknown` 是错误码不是 disposition；`unsupported` 在 `42_teardown` 的 `command_control` 内部使用并以 SQLSTATE `0A000` 抛出，不进入响应 disposition 闭集。

### 2.3 错误码闭集（24 个，逐字来自 `v24_cordis.error_v1`）

`invalid_args`、`unauthorized`、`not_found_or_denied`、`request_conflict`、`effect_id_conflict`、`receipt_conflict`、`stale_generation`、`registration_stale`、`already_terminal`、`owner_closing`、`install_not_ready`、`interaction_mismatch`、`provider_unavailable`、`scope_closed`、`dependency_unresolved`、`provide_conflict`、`install_identity_conflict`、`budget_exceeded`、`invalid_outcome`、`stale_claim`、`cleanup_cycle`、`retry_with_closure`、`blocked_unknown`、`spawn_key_conflict`。

**不新增、不改名。** v29 若需要新码，必须是显式的合同升版。

### 2.4 幂等与 replay

- `effect_id = effect_id_for(principal, request_key, kind)` —— 由 principal、request_key、kind 确定性派生，因此**重放不需要额外查询**：`p_effect_id` 与派生值不符即 `effect_id_conflict`。
- `(principal_id, request_key)` 上先 `SELECT ... FOR UPDATE`：`kind`、`effect_id`、`request_bytes`、`request_digest` 全等 → 返回**存储的 response 原文**；否则 `request_conflict`。
- `principal = principal_id(session_user)`，`principal_id` 是 `md5(login)::uuid` 的确定性映射——**不接受 payload 声明的 principal**。

### 2.5 角色矩阵（`role_allowed`）

只接受：**恰好一个组成员**（`pg_auth_members` 计数 = 1）、`LOGIN`、`INHERIT`、非 `SUPERUSER`/`CREATEDB`/`CREATEROLE`/`REPLICATION`/`BYPASSRLS`，且 `pg_has_role(login, family||'_'||alias, 'USAGE')`，`alias ∈ {admin, service, operator}`。

| alias | 允许 |
|---|---|
| admin / operator | `class='command'` + `kind ∈ {command_install, command_reconcile, command_dispose}` + `action='admit_and_apply'` |
| service | 上述 **加** `class ∈ {claim, success, failure, unknown}` + `kind ∈ {host_io, run_start, model_call, tool_call, listener_call}` 且 `action = class` |

不满足 → `unauthorized`（不是 403，是响应体里的 error）。

**实际调用顺序（移植时必须保持）**：`40_advance.sql:1532` 在取目标行锁**之前**，用信封里的 `kind`（缺失时取 `'host_io'`）调一次 `role_allowed`；只有 `class='command'` 才继续校验 command kind 闭集。非 command 类在 `:1584–1587` 先 `SELECT effect FOR UPDATE`，再用**数据库里 effect 的真实 kind** 重新鉴权一次。两次鉴权都要移植，不能合并成一次。

### 2.6 事务纪律

`advance` 全程：pure preflight（无业务读、无显式锁）→ `pg_advisory_xact_lock` → 鉴权 → 目标行 `FOR UPDATE` → 状态机推进 → 返回。外部 IO 永不进入。

## 3. v29 移植目标

### 3.1 函数形态

```sql
CREATE FUNCTION v29_cordis.advance(request_canonical bytea) RETURNS bytea
  LANGUAGE plpgsql SECURITY DEFINER
  SET search_path = v29_cordis, v29_migrations, pg_catalog
```

- 入参是 canonical JSON bytes；出参是 canonical response bytes。
- 因为入参已经是 canonical 字节，`canonical_bytes` 字段在 v29 里**退化**为"整个入参的字节"，不再需要 base64 自证；但为了保护已被 v24 训练过的调用方，v29 保留 `canonical_bytes` 字段并校验 `decode(base64) = canonical_json(payload)`。
- 内部 helper 全部 `SECURITY INVOKER`，与 v24 一致。

### 3.2 列名映射（机械、必须逐项落实）

| v24 | v29 | 说明 |
|---|---|---|
| `<table>.id` | `<table>.<table>_id` | `installs.install_id`、`fibers.fiber_id`、`episodes.episode_id`、`contributions.contribution_id`、`pins.pin_id`、`effects.effect_id`、`runs.run_id`、`scopes.scope_id` |
| `effects.parent_id` | `effects.parent_effect_id` | |
| `fibers.owner_id` | `fibers.owner_fiber_id` | |
| `scopes.parent_id` | `scopes.parent_scope_id` | |
| `events.seq` | `events.entity_seq`；`events.global_seq` 新增 | v29 把实体内序与全局序拆开 |
| `requests.principal_id` | `requests.principal` | |
| `requests.kind` | `requests.verb` | |
| `requests.request_bytes` = `canonical_json(payload)` | `requests.request_canonical_bytes` | **列名有误导**：存的是 payload 的 canonical bytes，不是整个信封。v24 的 replay 相等判据建在这上面（`40_advance.sql:1477–1480, 1540`），移植必须保持同一对象，只换列名。 |
| `requests.response` | `requests.response_envelope` | |
| `installs.artifact_digest` | `installs.artifact_bytes_digest`（同值） | v24 **没有** `artifact_kind`，也没有另外两个 digest。拆分见 §3.3。`installs` 的 `policy_ref` / `overlay` 在 v29 无对应列，见 §3.3。 |
| `contributions.prev_contribution_id` | `contributions` 无对应列 | v29 用 `(fiber_id, episode_id, seq)` 表达次序；移植时确认 v24 该列的所有读点 |
| `runs.status` / `driving_generation` / `cancel_*` | v29 新增列 | v24 run 语义属 G4，G2 只保证列存在 |

| `events.seq` = `coalesce(max(seq),-1)+1`（从 0 起） | `events.entity_seq`（CHECK `>= 1`） | **必须 `entity_seq = v24 seq + 1`**；`global_seq` 由 `event_allocator` 在写事务内分配，不复用 v24 的 sequence。 |
| `episodes.outcome ∈ {ok, error, divert, retire}` | v29 `episodes.outcome` 闭集不含 `retire` | `retire` 投影为 v29 的 `fiber.retire_started_at` 路径：`episode_close_start` 同步置 fiber 退役状态，`episodes.outcome` 落 `ok`；事件 payload、`validate_delta`、postcondition 的期望值同步改。 |

`debts` 在 v24 **不存在**（债务是 dp6 驱动层的诊断对象）；v29 已有 `debts` 表。G2 移植时把 v24 的 `unknown_effect_debt` / `inverse_unknown_debt` 诊断降级为 `v29_cordis.debts` 的写入，**语义不变、载体改变**。

### 3.3 必须原样保留的语义

| 机制 | 位置 | 为什么不能重新设计 |
|---|---|---|
| `command_seed` → `discover_closure` → `continuation_state` | `40_advance` | 这是"命令如何变成 effect 树"的全部；上一版 28-method 的死锁就出在把它拆成方法 |
| `delta_write_closure_ok` / `assert_delta_applied` | `42_teardown` | 写入闭包自检；去掉就等于放弃单写口证明 |
| `reserved_key_pairing` | `40_advance` | 防止调用方伪造 reconcile 续跑 |
| `blocked_unknown / inverse` 子树屏障 | `42_teardown` | G2 gate 的"丢 inverse"判据本体 |
| `event_policy` / `disp` 折叠 | `44_events` | 事件模式与 listener 快照排序 |
| `role_family` 单组成员规则 | `40_advance` | 授权面的全部 |

### 3.3 v29 必填列的填充规则（v24 没有这些列）

v24 的 INSERT 直写 `v24_cordis.*` 时不需要下面这些列；v29 的 DDL 要求它们非空或有闭集。逐项冻结：

| v29 列 | 来源 | 规则 |
|---|---|---|
| `installs.artifact_kind` | **新增 payload 字段** | install payload 闭集增加**必填** `artifact_kind ∈ {wasm_component, process_invoke}`（Q7）。v24 无此字段，不能推断 |
| `installs.artifact_bytes_digest` | `payload.artifact_digest` | 同值直填；`artifact_kind='process_invoke'` 时 v29 CHECK 要求非空，已满足 |
| `installs.manifest_digest` | `sha256_hex(canonical_json(payload.manifest))` | 在 `advance` 内计算 |
| `installs.contracts_digest` | `sha256_hex(canonical_json(payload.contracts))` | 同上 |
| `installs.logical_artifact_id` | `sha256_hex("v29.artifact.v1\0" || canonical_json({artifact_kind, artifact_digest, manifest_digest, contracts_digest}))` | **v29 投影**，不是设计 §5.2 的完整公式；wasm 的完整公式（含 `abi_version`/`world_version`/`language`/`build_policy_digest`）留到 G5 |
| `installs.build_id` | NULL | G5 之前不填 |
| `installs.policy_ref` / `overlay` | 丢失 | v24 有、v29 无；`policy_ref` 的语义并入 `compensation_policies`（G3），`overlay` 不入库。移植时确认无状态判定依赖 `overlay` |
| `contributions.descriptor_digest` / `inverse_digest` / `contract_digest` | 对应 jsonb 列的 canonical digest | 每列都在写入后重算一次并断言相等 |
| `pins.provider_fiber_id` / `provider_episode_id` / `contract_digest` / `frozen_descriptor` | 从 provider contribution 行复制 | 同事务复制，之后不可变 |
| `effects.input_digest` / `outcome_digest` | `sha256_hex(canonical_json(input))` / `(outcome)` | 写入时计算 |
| `events.global_seq` | `event_allocator` 锁内递增 | 不复用 v24 的 `max(seq)+1` |
| `events.payload_digest` | `sha256_hex(canonical_json(payload))` | 写入时计算 |
| `runs.status` / `driving_generation` / `cancel_*` | G4 语义 | G2 只保证列存在并给默认；`runs` 的插入在 v24 `:1262–1264`，v29 需补 `status` 默认值 |

## 4. 文件级移植映射

| v24 源 | 函数数 | v29 目标 | G2 归属 |
|---|---|---|---|
| `sql/40_advance.sql` | 32 | `v29/cordis/advance.py` 的 SQL 常量块 + `schema_v2.sql` 的 `advance()` | G2 |
| `sql/41_lifecycle.sql` | 58 | `schema_v2.sql` 的 lifecycle helper 段 | G2 |
| `sql/42_teardown.sql` | 29 | `schema_v2.sql` 的 teardown/inverse 段 | G2 |
| `sql/44_events.sql` | 18 | `schema_v2.sql` 的 event 段 | G2 |
| `sql/30_triggers.sql` | 8 triggers | `schema_v2.sql` 的 trigger 段 | G2 |
| `sql/50_permissions.sql` | ACL | `schema_v2.sql` 的 ACL 段 | G2 |
| `sql/20_relations.sql` | 0 | 视图/索引 | G2 |
| `sql/43_loop.sql` | 27 | 全部 → `schema_v2.sql` | **G2**（27/27 可达） |
| `dp6/driver.py` | — | `v29/cordis/driver.py`（scanner/Executor） | 部分 G2（scanner 只读）、执行归 G3 |

移植不是"复制文本"：v24 的物理表名、列名、`jsonb` 用法、`search_path`、错误码位置都要改。**但语义不重新设计。**

**G2/G4 切分规则（唯一判据）**：`advance` 的传递调用闭包全部属于 G2，与文件归属无关。实测 159/172 可达，因此 G2 覆盖 `40_advance`+`41_lifecycle`+`42_teardown`+`43_loop`+`44_events` 的绝大部分。不可达的 5 个函数（`lifecycle_step`、`event_policy`、`fiber_lineage_open`、`activation_successors`、`dispatch_progress`）经核查在任何 SQL 文本中都没有调用点，按 `retire` 处置；8 个 trigger guard 通过 `CREATE TRIGGER` 挂表，仍属 G2。

## 5. G2 交付物（重定义）

| # | 交付物 | 判据 |
|---|---|---|
| 1 | `v29/cordis/schema_v2.sql` step `0007_cordis_kernel`：`advance()` + 172 个 helper 中属 G2 的部分 + 8 triggers + ACL | manifest 绑定（见 §6） |
| 2 | `v29/cordis/advance.py`：命令构造与响应解析（pure，无 IO） | 与 SQL 常量逐字节一致 |
| 3 | `v29/tests/test_cordis_advance.py`：把 dp1–dp5 + dp6 的 40 条 gate 改指到 v29 | 40/40 exit 0 |
| 4 | `v29/tests/test_cordis_envelope.py`：信封/错误码/disposition 闭集负例 | 24 错误码全覆盖 |
| 5 | conformance matrix + deviation ledger 增量 | |

## 6. DDL 落地

沿用 G1 之后已有的 guarded seam 规则：post-G1 的 function-creating DDL 必须走 manifest 绑定的单事务（预检 → 逐字节校验 → 全部 DDL → ACL → catalog 校验 → marker），失败整体回滚。G2 的 manifest 覆盖 §4 的全部函数与 trigger。

## 7. 不移植 / 不承诺

| 项 | 归属 | 说明 |
|---|---|---|
| `43_loop.sql`（run/model/tool loop、六动词） | G4 | G2 只保证 `runs` 表与 `run_start` effect 的**行形状** |
| `host_io` 真实执行、V25 obligation | G3 | G2 只做 claim → 返回 token，执行在 G3 |
| wasm | G5 | — |
| multi-host、exactly-once 跨主机、seamless HMR | 无 | v24 自己的 README 也未承诺 |

## 8. 裁决点

| id | 问题 | 建议 |
|---|---|---|
| Q1 | 接受"G2 = advance 移植"，撤回 28-method 合同 | 接受 |
| Q2 | v29 保留 `canonical_bytes` 字段（虽冗余）以兼容 v24 调用方 | 接受；S2 可选移除 |
| Q7 | install payload 增加必填 `artifact_kind` | 接受；v29 的 `installs` 三列是 NOT NULL + 闭集，v24 无对应字段，只能扩 payload。v24 的 gate payload 构造器要同步加字段 |
| Q3 | `events.seq` → `entity_seq` + 新 `global_seq` 的拆分 | 接受；v29 DDL 已如此 |
| Q4 | `debts` 由诊断对象升级为表；v24 诊断逻辑改为写表 | 接受；需在 conformance matrix 记录载体变化 |
| Q5 | `43_loop` 不移植 | 接受 |
| Q6 | 40 条 gate 直接改指 v29，不新写测试框架 | 接受；这是"不完全从零开始"的具体含义 |

## 9. 剩余风险

- `41_lifecycle` 的 58 个函数里有多少直接引用 `v24_cordis` 的表名/列名需要逐处改，尚未统计到行级；这是 G2 实现的主要工作量来源。
- v24 的 `contributions.prev_contribution_id` 在 v29 没有对应列；移植时要确认它是否参与任何状态判定，若参与则必须在 v29 增加等价表达（可能落在 version 7 delta 的列清单里）。
- `debts` 载体变化会改变 v24 的 unknown 诊断路径，需要专门的负例。
