---
id: v29-cordis-command-contract
revision: 4
type: contract-note
status: draft-for-egm-stage-5-6
date: 2026-12-18
gate: G2
migration_version: 7
supersedes: v29-cordis-command-contract-v2
---

# V29 Cordis Command Contract — G2 version-7 additive surface (rev 3)

| 项 | 值 |
|---|---|
| 状态 | **draft rev 4**；EGM Stage 7 round 3/4/5（29/36/21 blocker）已逐条处置；仍未冻结 |
| 权威来源 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5；`docs/designs/v29-g0/sql/{0001,0002,security_definer_api}.sql`；`v29/cordis/schema_v1.sql`（已执行 DDL，事实基准） |
| 落地 | `v29/cordis/schema_v2.sql` step `0007_cordis_kernel`，**单一 version 7** |
| 非授权声明 | 不证明任何 gate 通过，不改 G1 已签字节，不进入 G3/G4/G5 |

rev 4 修正 rev 3 的五处硬矛盾（round 5 指出）：

1. **closing 游标方向**：设计 §5.3 要求 `seq DESC`。rev 3 写成升序，与设计冲突。本版游标是**最高未处理 seq**，逐次向下降。
2. **pin 分类**：`pin_create` 增加 `consumer_kind ∈ {activation, run}` 与互斥字段，不再用"某字段是否为空"隐式区分。
3. **`receipt_ref` 归属**：不新增列，它是 `outcome_canonical` 的必填成员，`outcome_digest` 覆盖它。
4. **锁序**：`effect_begin` / `debt_open` 无条件先取所属 fiber 行锁；`13`/`17` 写成"install → 该 install 下全部 fiber（按 id 排序）→ 清空集重查"。
5. **轨迹**：重写为 staged 轨迹，含 `12`、`16`、`28` 先于 `17`/`13`、子先于父、`9` 最后。

同时按 round 5 修正：`scan_due` 移出 G2 method 面（改具名外部引用）；事件序口径恢复为设计原文；`§9` 给出精确函数计数与表级 ACL delta；stub 替换用**行为向量**验证而非 digest。

## 1. 范围与非范围

G2 做 Cordis 命令面与生命周期机制（设计 §5.3–§5.8）。以下在 version 7 中**保持 G1 stub 原样**：`approval_issue/get/revoke`（G3）、`session_*`、`run_*`、`barrier_resolve`、`request_resolve`、`v29_exec.obligation_*`（G3/G4）、wasm 执行（G5）。

**被替换的两个 G1 stub**：`v29_cordis.allocate_event_global_seq(bytea)` 与 `v29_cordis.debt_resolve(bytea)`。二者签名、`search_path`、owner 不变，函数体由 manifest 绑定替换；`_validate_g2_additions` 只断言"同名同签名 + target catalog 中的新 digest"；**语义替换必须由行为向量验证**（`debt_resolve` 用真实 input 走一次合法迁移；`allocate_event_global_seq` 在同一事务内取到单调递增值），不得用"不再抛旧异常"代替语义断言。其余 14 个 Cordis stub 不动。

任何外部 IO 不进 Cordis 事务（设计 §10.2）。

## 2. 信封

四份独立 schema，互不替换。exec-seam v1 与 `v29/contracts/envelope.py` 的字节**不变**。

### 2.1 Command request — `v29-cordis-command-request/v1`

```json
{"schema": "v29-cordis-command-request/v1", "v": 1,
 "principal": "v29_runtime", "request_key": "…", "method": "…", "payload": {...}}
```

- `request_key` 固定 **32 位小写十六进制**（16 字节），不做大小写或连字符归一。
- `principal` 是**持久主体**（真实 `session_user`）的声明值，**不参与授权**。授权依据是该登录主体在受控成员关系中的**授权组**（`v29_loader_admin` / `v29_runtime` / `v29_operator` / `v29_readonly`）；一个登录主体可同属多组，取并集。声明值与 `session_user` 不一致、或省略 → `rejected`/`not_authorized`。`request_key` 的 replay 命名空间属于持久主体（`session_user`），不属于授权组。
- 闭集字段；未知字段、`v != 1`、`schema` 不匹配、未知 method → `rejected`/`invalid_args`。

### 2.2 Command response — `v29-cordis-command-response/v1`

```json
{"schema": "v29-cordis-command-response/v1", "v": 1,
 "ok": true, "disposition": "committed", "result": {...}, "error": null}
```

### 2.3 Query request/response — `v29-cordis-query-request/v1`、`v29-cordis-query-response/v1`

查询没有 `request_key`、没有 `disposition`、不写 `requests` 行、不参与 replay。查询失败同样用 `v29-cordis-query-response/v1` 的 `{ok:false, error}`，`error.code` 域与命令相同。

```json
{"schema": "v29-cordis-query-request/v1", "v": 1, "method": "…", "payload": {...}}
{"schema": "v29-cordis-query-response/v1", "v": 1, "ok": true, "result": {...}, "error": null}
```

### 2.4 disposition × ok × 持久化

| disposition | ok | error | result | 写 `requests` 行 | 重试语义 |
|---|---|---|---|---|---|
| `committed` | true | `null` | 必填 | 是，`request_state=committed`，`resolve_attempts=0` | 同 key 同 bytes → `replay` |
| `replay` | true | `null` | 必填 | 否 | 幂等 |
| `deferred` | true | `null` | 必填（含 `deferred_reason`） | **否** | 可重试；barrier 满足后同 key 可转 `committed` |
| `conflict` | false | `conflict` | `null` | 否 | 换 key |
| `stale` | false | `stale_generation` \| `invalid_state` | `null` | 否 | 仅 `stale_generation` 可重读后重试 |
| `rejected` | false | `invalid_args` \| `not_authorized` \| `unknown_entity` \| `missing_dependency` \| `blocked_by_debt` \| `guard_artifact_invalid` | `null` | 否 | 按 `error.retryable` |

**字节相等的对象是 `result`，不是整个响应。** 规则：

- 请求侧相等：`(principal 的 session_user, request_key)` 上 canonical request bytes 逐字节相等。比较发生在解析与授权之后、业务 CAS 之前。
- 响应侧：`requests.response_envelope` 存 `jsonb`，无法保存原始信封字节。合同**只承诺 `result` 逐字节相等**；`disposition` 是信封层元数据，允许由首次 `committed` 变为 `replay`。`result` 由该 `jsonb` 重新 canonical 编码得到，canonical JSON 的唯一性保证其字节稳定。
- 同 key 并发：唯一胜者写行；败者在授权后命中已提交行 → `replay`（同 bytes）或 `conflict`（异 bytes），均零业务写。
- ACK 丢失：调用方以同 key 重试，得到 `replay`，不重复执行副作用。

### 2.5 无法承载有效 principal 的请求

解析失败、缺 `schema`/`v`/`method`、`schema` 不匹配这类**在建立身份之前**就失败的请求，返回 `rejected`/`invalid_args`，其 `principal` 字段为 `null`；这类响应不写 `requests` 行，也不构成任何后续 replay 依据。这是唯一允许 `principal=null` 的响应形态。

## 3. 方法闭集（28 个，全部在 version 7）

### 3.1 创建类

| # | method | 迁移 | payload | 身份与令牌 |
|---|---|---|---|---|
| 1 | `scope_create` | ∅ → scope | `parent_scope_id?, realm_overrides?, intercept?` | 服务端生成 `scope_id`；返回 `state_version=0` |
| 2 | `install_prepare` | ∅ → preparing | `scope_id?, identity, version, manifest_canonical, contracts_canonical, artifact_kind, logical_artifact_id, artifact_bytes_digest, build_id` | 服务端生成 `install_id`；`scope_id` 省略时绑定该 actor 的根 scope（由 `scope_create` 建立，`parent_scope_id IS NULL`） |
| 3 | `fiber_create` | ∅ → fiber | `install_id, scope_id, owner_fiber_id?` | 服务端生成 `fiber_id`；`control_seq=0` |
| 4 | `episode_create` | ∅ → reloading | `fiber_id, epoch` | 服务端生成 `episode_id`；`epoch` 必须 > 该 fiber 既往最大 `epoch`，否则 `conflict` |
| 5 | `contribution_publish` | ∅ → active | `fiber_id, episode_id, seq, kind, realm, key, descriptor_canonical, inverse_canonical, contract_version, contract_digest` | 服务端生成 `contribution_id`；`(episode_id, seq)` 与 `(episode_id, key)` 唯一 |
| 6 | `pin_create` | ∅ → pin | `consumer_kind ∈ {activation, run}, consumer_fiber_id?, consumer_episode_id?, consumer_run_id?, key, contribution_id, contract_digest` | 服务端生成 `pin_id`。`activation`：`consumer_fiber_id` 与 `consumer_episode_id` 必填、`consumer_run_id` 必空；`run`：`consumer_run_id` 必填、另两者必空。`frozen_descriptor` 由 provider contribution 的 `descriptor` 同事务复制，之后不可变 |
| 7 | `effect_begin` | ∅ → ready | `parent_effect_id?, ordinal?, fiber_id, episode_id?, run_id?, kind, input_canonical` | 服务端生成 `effect_id`；`ordinal` 当且仅当有 `parent_effect_id` 时必填且在父 effect 下唯一、范围 0–15。**先取 `fiber_id` 行锁** |
| 8 | `debt_open` | ∅ → open | `kind, fiber_id, episode_id?, run_id?, effect_id?, external_obligation_id?, reason_code, evidence_ref?` | 服务端生成 `debt_id`；`fiber_id` **必填**并先取其行锁（无 fiber 的语义在 G2 不存在）；`episode_id` 伴随 `fiber_id`（DDL 约束） |

`kind` 闭集沿用 DDL：`delivery|dispatch|inverse|compensation|execution|cleanup|settlement`。effect `kind` 闭集同样沿用 DDL 的 12 值。

### 3.2 迁移类

| # | method | 迁移 | 必填 CAS | 锁 |
|---|---|---|---|---|
| 9 | `scope_close` | → `closed_at` | `scope_id, expected_version` | scope 行 `FOR UPDATE`；锁内重查无活跃 install |
| 10 | `install_activate` | preparing → installed | `install_id, expected_version` | install 行 `FOR UPDATE`；同事务写 `installs.owner_fiber_id/owner_episode_id`，并创建 owner fiber + `reloading` episode |
| 11 | `install_fail` | preparing → prepare_failed \| prepare_unknown | `install_id, expected_version, outcome, reason_code` | install 行 |
| 12 | `install_request_dispose` | installed → dispose_pending | `install_id, expected_version` | install 行 |
| 13 | `install_complete_dispose` | dispose_pending → disposed | `install_id, expected_version` | install 行；锁内重查 §3.5 清空集 |
| 14 | `fiber_set_want_on` | want_on 翻转 | `fiber_id, expected_control_seq, want_on` | fiber 行；递增 `control_seq` |
| 15 | `fiber_retire_start` | 写 `retire_started_at` | `fiber_id, expected_control_seq` | fiber 行 |
| 16 | `fiber_request_dispose` | 写 `dispose_requested_at` | `fiber_id, expected_control_seq` | fiber 行 |
| 17 | `fiber_complete_dispose` | → `disposed_at`，清 `current_episode_id` | `fiber_id, expected_control_seq` | fiber 行；锁内重查 §3.5 清空集 |
| 18 | `episode_open` | reloading → active | `episode_id, expected_version` | episode 行；写 `fibers.current_episode_id` |
| 19 | `episode_begin_close` | active → closing(ok)；reloading → closing(error\|divert) | `episode_id, expected_version, outcome` | episode 行；初始化 `iterator.closing_cursor_seq` = 该 episode 的**最大已发布 seq**，空贡献集时为 `null` |
| 20 | `episode_apply_next_inverse` | 游标前进 | `episode_id, expected_version` | episode 行 `FOR UPDATE` → effect 行。处理当前 seq：host 类在 `26` 内同事务完成；external 类写 `linked` 后交 `27`；成功后游标降到下一个更小未完成 seq，没有则 `null`。**只有 `20` 写游标** |
| 21 | `episode_complete_close` | closing → closed | `episode_id, expected_version` | episode 行；锁内重查每个 seq |
| 22 | `contribution_withdraw` | active → withdrawn | `contribution_id, expected_version` | contribution 行 |
| 23 | `contribution_release` | withdrawn → released | `contribution_id, expected_version` | contribution 行；拒绝仍被 pin 引用者 |
| 24 | `pin_release` | → `released_at` | `pin_id, expected_version` | pin 行 |
| 25 | `effect_transition` | ready→claimed；claimed→succeeded\|failed\|not_sent\|unknown\|cancelled | `effect_id, expected_version, to_state, claim_owner?, lease_until?, attempt?, fence?, outcome_canonical?, outcome_digest?` | effect 行；结算外部 inverse effect 时采集序扩为 episode → effect。claim 必填 `claim_owner/lease_until/fence`。外部 kind（§3.6）到 `succeeded/failed` 时，`outcome_canonical` 必须含 `receipt_ref` 成员，`outcome_digest` 覆盖整段 canonical bytes；缺 `receipt_ref` 只允许 `unknown` 并**强制**在同事务 `debt_open`。**`linked → settled` 与 `linked → debt` 的唯一写者是本方法**（对同一 effect 携 `receipt_ref` 结算时回写 `iterator.seqs[seq]`），`19/20` 之外的任何方法都不得改该 seq 状态 |
| 26 | `effect_apply_host_inverse` | 应用 host inverse，写该 seq 的 `applied` 与该 effect 的终态；**不写 `contributions.released_at`**（那是 `23` 的职责，`contributions_state_times` 要求 released 时 `withdrawn_at` 已存在） | `effect_id, contribution_id, seq, inverse_digest, expected_version` | episode 行 → effect 行 |
| 27 | `effect_link_external_inverse` | 只链接 attempt，写该 seq 的 `linked` 与 `compensation_policy_id`（opaque 字符串，G2 不做存在性校验），**零 IO** | `effect_id, contribution_id, seq, inverse_digest, attempt, fence, compensation_policy_id` | effect 行 |
| 28 | `debt_resolve` | open/reconciling → resolved \| accepted_unknown | `debt_id, resolution_kind, resolution_ref, evidence_ref, expected_version` | debt 行；`accepted_unknown` 仅 `v29_operator` |

`accepted_unknown` 是**可再解**的：operator 可对同一 debt 追加一次 `resolved`（带新 `resolution_ref` 与证据），历史 resolution 行 append-only 保留；`resolved` 之后不可再改动。

### 3.3 查询

| method | 返回 |
|---|---|
| `install_get` / `fiber_get` / `episode_get` / `contribution_get` | 行 + `state_version` / `control_seq` / `epoch` / `iterator` |
| `pin_list` / `effect_get` | 行 + 冻结 pin 解析结果 |
| `debt_list` | 按 fiber/run/state 过滤 |

`scan_due` **不属于 G2 的 method 面**：它没有可冻结的到期谓词（各实体到期条件分散在 G3/G4 的驱动逻辑里），写进合同只会制造一个无人验证的函数。G2 只规定"scanner 以只读 query 角色读取上表"，具体谓词与调度由实现层决定，列在 §12。

### 3.4 closing 游标（`episodes.iterator`，**`seq DESC`**）

```json
{"closing_cursor_seq": 3,
 "seqs": {"3": {"state": "applied", "inverse_digest": "…", "effect_id": "…"},
          "2": {"state": "linked",  "inverse_digest": "…", "effect_id": "…", "attempt": 1, "fence": 4},
          "1": {"state": "debt",    "debt_id": "…"}}}
```

- `closing_cursor_seq` = **最高未处理 seq**；哨兵 `null` 表示没有未处理 seq。
- `episode_begin_close` 初始化：若该 episode 有已发布 contribution，取**最大 seq**；空贡献集时为 `null`。
- `episode_apply_next_inverse` 处理当前 `closing_cursor_seq`；成功后把它降到"下一个更小且未完成"的 seq，没有则设 `null`。方向恒为 DESC。
- `state ∈ pending | applied | linked | settled | debt`。`26`/`27` 只写该 seq 的状态，**不写游标**；只有 `20` 写游标。`linked → settled | debt` 由 `25` 写（结算或强制入债）；`27` 携带的 `compensation_policy_id` 作为 opaque 字符串存进该 seq，G2 不做存在性校验。
- `episode_complete_close` 合法条件：`closing_cursor_seq IS NULL` 且每个 seq 的 `state ∈ {applied, settled, debt}`。
- 无 inverse 的 contribution 不允许 `contribution_publish`（DDL 已要求 `inverse NOT NULL`）；`seq` 由调用方给出，`(episode_id, seq)` 与 `(episode_id, key)` 唯一性由 version 7 delta 的 partial unique index 保证。

### 3.5 清空集（dispose 前置）

`fiber_complete_dispose` 与 `install_complete_dispose` 在锁内重查。"该 fiber/install 下"的 join 定义：fiber 集合 = `fibers.install_id = install_id`，且 effect/pin/contribution/debt 均经 `fiber_id` 驱动。

| 对象 | 清空条件 |
|---|---|
| pin | 该 fiber/install 下无 `released_at IS NULL` 的 pin（含 activation 与 run 两类） |
| run | 经 `runs.owner_fiber_id` join，无仍持有 run pin 的未 seal run（G4 分支，G2 只按 pin 判定） |
| effect | 无 `status ∈ {ready, claimed}` 的 effect |
| debt | 无 `state ∈ {open, reconciling, accepted_unknown}` 且 `kind ∈ {dispatch, inverse, compensation, execution, settlement, cleanup}` 的 debt |
| contribution | 无 `state = active` 的 contribution |
| episode | 无 `state ∈ {reloading, active, closing}` 的 episode |
| fiber | `want_on = false`，且该 install 下无未 disposed 的子 fiber |
| 子 install | 该 install 下无未 disposed 的子 install、无未关闭的子 scope |

`scope_close` 的前置：该 scope 下无 `installs.state ∉ {disposed, prepare_failed, prepare_unknown}`，且无未关闭的子 scope。

### 3.6 internal / external effect 的判据

| kind | 归属 | 判据 |
|---|---|---|
| `command_install`, `command_reconcile`, `command_dispose`, `dispatch`, `listener_call`, `barrier` | internal | 效果完全由 Cordis 事务内可验证的状态承担 |
| `model_call`, `tool_call`, `host_io`, `run_start`, `inverse`, `compensation` | external | 需要 V25 external obligation 或进程外执行，`outcome_canonical` 必须带 `receipt_ref` |

判据是**闭集枚举**，不是推断：新增 kind 必须同时更新此表与 DDL 的 `effects_kind_closed`。

## 4. 可达轨迹（staged）

从空库到完整退役。每条标 method #，`G2 gate 正例` 逐条实跑。

### 4.1 阶段 A：建立

```text
1  scope_create
2  install_prepare → 10 install_activate      # 同事务建 owner fiber + reloading episode
18 episode_open                                # reloading → active
5  contribution_publish(seq=1..n, inverse 必填)
3  fiber_create(子 fiber) → 2 install_prepare(子, 同 scope) → 10 install_activate(子)
18 episode_open(子, epoch=1)
5  contribution_publish(子)
6  pin_create(consumer_kind=activation, consumer=父 fiber+episode, provider=子 contribution)
```

### 4.2 阶段 B：运行

```text
7  effect_begin(kind=tool_call, fiber=父) → 25 effect_transition(→claimed, claim_owner/lease/fence)
25 effect_transition(→succeeded, outcome_canonical 含 receipt_ref)
```

### 4.3 阶段 C：子先退役

```text
19 episode_begin_close(子, ok)                 # 游标初始化为子最大 seq，direction=DESC
20 episode_apply_next_inverse(子) × n          # 每 seq 一次事务：26 host / 27 external
21 episode_complete_close(子)                  # 游标 null 且每 seq ∈ {applied, settled, debt}
24 pin_release(父侧 activation pin)            # consumer 侧先释放，否则 23 被拒
22 contribution_withdraw(子) → 23 contribution_release(子)   # 每个 contribution；23 写 released_at
17 fiber_complete_dispose(子)                  # 清空集满足
13 install_complete_dispose(子)
```

### 4.4 阶段 D：父收尾

```text
14 fiber_set_want_on(父, false) → 15 fiber_retire_start(父) → 16 fiber_request_dispose(父)
19 episode_begin_close(父, ok) → 20 × n → 21
22/23 父 contribution → 24 剩余 pin → 17 fiber_complete_dispose(父)
12 install_request_dispose(父) → 13 install_complete_dispose(父)
9  scope_close
```

**债务支路**：任何 `13`/`17` 前若清空集因未结债务不满足，必须先 `28 debt_resolve` 把债务推进到 `resolved`，再执行 `17`/`13`。`28` 早于 `17`/`13`，不与之交错。

### 4.5 失败与重载

```text
无 fiber 的失败：2 install_prepare → 11 install_fail(prepare_failed | prepare_unknown)   # 无需 19
既有 fiber 重载：19 episode_begin_close(outcome=error|divert) → 21 → 4 episode_create(epoch+1) → 18 episode_open
```

### 4.6 退役顺序

**子先于父**：子 install 完成 `13` 之后，父 fiber 的 `17` 才满足清空集；父 `13` 之前必须 `12`。

### 4.7 pin 三类释放点

| pin 类型（`consumer_kind`） | 创建 | 释放点 | 释放前阻塞 |
|---|---|---|---|
| `activation` | 6，consumer fiber+episode | consumer episode `21` 之后的 `24` | `23` 拒绝仍有未释放 pin 的 contribution；`17` 拒绝仍有未释放 pin 的 fiber |
| `run` | 6，consumer run | G4 run seal（G2 只提供 `24`） | `17`/`13` 按 pin 判定阻塞 |
| provider-side 反向引用 | 不是独立 pin，是同一 pin 记录 | 随 consumer 的 `24` | 同上 |

`21`（episode close）**不重查 pin**：pin 属于 fiber 与 contribution 的退役条件，不属于 episode 关闭条件。`23` 重查 pin，`17`/`13` 重查 pin。

## 5. 并发令牌

| 对象 | 令牌 | 来源 |
|---|---|---|
| scope / install / contribution / pin / effect / debt / episode | `state_version`（`NOT NULL DEFAULT 0`） | version 7 additive 列 |
| fiber | `control_seq`（已有） | 复用，`14`/`15`/`16`/`17` 递增 |
| episode 关闭游标 | `episodes.iterator.closing_cursor_seq` + episode `state_version` | `state_version` 承担游标修订号 |
| `epoch` | 不可变绑定身份 | 只在 `4 episode_create` 写一次，不参与 CAS |

**线性化点**：同一 episode 的 `5`、`19`、`20`、`21` 共用 episode 行锁；`5` 在 `closing` 之后返回 `invalid_state`。同一 fiber 的 `14`–`18` 共用 fiber 行锁。

## 6. 锁序

统一偏序：`scope → install → fiber → episode → contribution → pin → effect → debt`。

每个 method 的实际采集序列（允许相邻跨层，禁止逆序）：

| method | 采集序列 |
|---|---|
| 1/9 | scope |
| 2/3/4 | scope → install（`4` 为 fiber → episode） |
| 10/11/12/13 | install → fiber（`10` 建 fiber 时 install → fiber → episode） |
| 14–17 | fiber |
| 5 | episode → contribution |
| 6 | fiber（consumer）→ episode（consumer，可选）→ contribution（provider）→ pin |
| 7/8 | fiber → （`7` 可选再取 episode）→ effect |
| 18 | fiber → episode |
| 19/20/21 | episode → （`20`/`26` 再取 effect） |
| 13/17 | install（或 fiber）→ 该 install 下全部 fiber（按 `fiber_id` 升序）→ 清空集重查 |
| 22/23 | contribution → pin（只读检查） |
| 24 | pin |
| 25 | effect |
| 26 | episode → effect |
| 27 | effect |
| 28 | debt |

`debt_open` 不取父对象锁，因此 `13`/`17` 的锁内清空集重查必须**先**完成 `debt_open` 的可见性判定：调用方若与债务插入并发，`debt_open` 用父 fiber 行的 `FOR SHARE` 作为串行化点（`fiber_id` 存在时），否则以 `debt_open` 自身的 insert 为准。竞态失败返回：CAS 不符 → `stale`/`stale_generation`；状态不允许 → `stale`/`invalid_state`；清空集不满足 → `rejected`/`blocked_by_debt`；barrier 未满足 → `deferred`。四者都零写。

## 7. 事务边界与不变量

- 每个 command 一次权威事务；提交后由 scanner 继续，事务内不循环推进下一阶段。
- `episode_apply_next_inverse` 每次只推进一个 seq；`episode_complete_close` 独立事务，锁内重查全部 seq。
- 外部 inverse 两阶段：`27` 只链接 attempt，零 IO；之后 G3 走 claim→boundary→execute→evidence→settle 产生 receipt，Cordis 只消费 receipt（`25` 带 `receipt_ref`）或登记 debt。**Cordis 永不合成外部 outcome。**
- 单写口：`v29_cordis` 表只由 §3 的 method 写；业务角色（含 `v29_loader_admin`）对该 schema 的 `INSERT/UPDATE/DELETE` 全部 REVOKE，"授权路径"**只**指 SECURITY DEFINER method 执行。
- pin 冻结：`6` 复制 `frozen_descriptor`，teardown 沿冻结 pin 解析。
- inverse 所有权：`26` 应用前校验 `(contribution_id, seq)` 仍属原 effect 观测域；不能原子绑定资源代次 → `rejected`/`invalid_state` 并入债，不得应用。
- 事件只追加：`events` 无 UPDATE/DELETE 路径。**口径与设计 §5.6 原文一致**：`global_seq` 由单行 `event_allocator` 在写事务内 `FOR UPDATE` 后递增，锁保持到 COMMIT，因此**分配序 = 加锁序 = 提交序**，cursor 不得越过未提交的低位。任何弱化必须同时改设计 §5.6 与 DDL 注释。
- 写事件的 method：`5`、`7`、`10`、`11`、`13`、`17`、`19`、`21`、`25`、`28`。其余 method 只改行不写事件；`deferred`/`rejected`/`stale`/`conflict` 一律不写事件。

### 7.1 debt 阻塞矩阵

| debt kind / state | 阻止 `ready` | 阻止 successor | 阻止 dispose | 阻止声明交付 |
|---|---|---|---|---|
| `dispatch/inverse/compensation/execution/settlement`，`open`/`reconciling` | 是 | 是 | 是 | 否 |
| 同上，`accepted_unknown` | 是 | 是（直到 resolved） | 是（直到 resolved） | 否 |
| `cleanup`，`open`/`reconciling` | 否 | 是 | 是 | 否 |
| `delivery`，任意非 `resolved` | 否 | 否 | 否 | 是 |
| 任意 kind，`resolved` | 否 | 否 | 否 | 否 |

已发布的 terminal 与 `barrier_digest` 不因后续 debt 或追加 resolution 改写；已完成的 resolution 本身不再阻塞。

`ready` 的锁内翻转与 successor 创建时的锁内重验属 G4 的 run authority。G2 只保证债务行与上述谓词可被 G4 在同一锁内重查，**不实现也不声称 run readiness**。

## 8. 错误码

`invalid_args`、`invalid_state`、`stale_generation`、`conflict`、`missing_dependency`、`blocked_by_debt`、`not_authorized`、`unknown_entity`、`guard_artifact_invalid`。`retryable=true` 仅限 `stale_generation`、`conflict`、`blocked_by_debt`。

## 9. DDL 落地：manifest 绑定 guard

- `G2_GUARDED_DDL_MANIFEST` 逐函数绑定 `(name, signature, create_or_replace, exact bytes, sha256, owner, search_path, required_acl)`；未列出者拒绝。
- 唯一 orchestrator 在**同一** advisory-lock 事务内完成：预检 manifest 完整性 → payload 与 manifest 逐字节相等 → 执行全部 DDL（28 个新函数 + 2 个 stub 替换 + 新表列）→ 应用 ACL → 校验 catalog（owner/search_path/签名/digest）→ 写 marker。任一步失败整体回滚，含 marker。
- `guard_artifact_invalid` 覆盖：未列出函数、字节不符、函数多/少、ACL 漂移。
- **拒绝 version 白名单豁免**：它会把函数体从 digest 绑定里放出来。
- G1 profile 的原始检查完全保留；G2 增加显式 delta 校验：
  - **baseline**（`1..5`，即 G1 已签形状）：38 表、47 索引、365 约束、**34 函数**（其中 `v29_cordis` 16 个、`v29_exec` 18 个）、11 角色、owner/GRANT 表。
  - **version 7 delta，精确清单**：
    - **27 个新函数**（28 个 command method 中，`debt_resolve` 是既有 stub 的替换，不算新增）+ **2 个替换**（`v29_cordis.allocate_event_global_seq`、`v29_cordis.debt_resolve`）→ target 函数总数 **61**（34 + 27）。
    - **7 个新列**：`scope.state_version`、`installs.state_version`、`episodes.state_version`、`contributions.state_version`、`pins.state_version`、`effects.state_version`、`debts.state_version`（均 `NOT NULL DEFAULT 0`）。
    - **2 个 partial unique index**：`contributions (episode_id, seq) WHERE state <> 'released'`、`contributions (episode_id, key) WHERE state <> 'released'`。
    - **表级 ACL delta**：对 `v29_loader_admin`、`v29_runtime`、`v29_operator`、`v29_readonly` 撤销 `v29_cordis.*` 的 `INSERT/UPDATE/DELETE`（`v29_loader_admin` 也不例外），写路径只经 SECURITY DEFINER；`compensation_policies` 的写入在 G2 **没有**合法路径，其创建归 G3 的 loader 流程（§12），G2 只 REVOKE 不提供替代路径。
    - 新增 `state_version` 列上的 `CHECK (state_version >= 0)`。
  - 断言：delta 之外的对象**不漂移**（逐对象 digest）；两个替换函数的 name/signature 不变而 digest 变。
  - `_validate_g2_additions` 断言 live catalog 等于 target、version 6 未标记、可丢弃库上的 Stage-0 marker 场景被显式拒绝。

## 10. 角色矩阵

| 调用方（`session_user`） | 可执行 method |
|---|---|
| `v29_loader_admin` | 1–3、9–13 + `install_get`/`fiber_get` |
| `v29_runtime` | 4–8、14–28 + 全部 query |
| `v29_operator` | 28（`accepted_unknown` 分支）+ `debt_list` |
| `v29_readonly` | 只读 query |
| `v29_cordis_executor` | 函数 owner，不可被 `SET ROLE` 冒用 |

`PUBLIC` 全部 REVOKE。非 owner 登录主体的 `not_authorized` 与 EXPLAIN/EXECUTE 层拒绝都必须有真实向量。

## 11. 验收映射

| 判据（G0 freeze §4 G2 行） | 落点 |
|---|---|
| 生命周期状态机正负例（§4 轨迹逐 method 点名） | `v29/tests/test_cordis_lifecycle.py` |
| 并发不绕过写口；replay/conflict/ACK 丢失；`seq DESC`；伪 pin/digest/fence 拒绝 | `test_cordis_lifecycle.py` + `test_cordis_events.py` |
| 无重复 effect / 丢 inverse / 非法 external IO 零外呼 | `test_cordis_inverse.py` |
| unknown listener 终止有界 | 归 G4；matrix 标注跨 gate，G2 只验债务可查 |

matrix 行保持 `not_run` 直到实跑。**G2 gate 只有在 28 个 method 全部实现、manifest 完整、三份测试实跑通过后才关闭。**

附加必须实跑的行为向量（round 5 要求）：

| 向量 | 断言 |
|---|---|
| `debt_resolve` 语义替换 | 用一个真实债务走 `open → resolved`，断言返回 committed 且 `debt_resolutions` 追加一行；不只断言不再抛异常 |
| `allocate_event_global_seq` 语义替换 | 同一事务内连续两次分配得到严格递增且无空洞；分配后回滚不消耗序号 |
| 主路径正例 | §4 阶段 A–D 逐 method 实跑，含 `12`/`16`/`28` |
| 父先退役被拒 | 子 install 未 disposed 时 `13` 返回 `rejected`/`blocked_by_debt` 或 `invalid_state` |
| 子先完成后父成功 | 子 `13` 之后父 `17`/`13` 通过 |
| 关闭游标方向 | 3 个 seq 的 episode 按 DESC 处理，断言处理顺序为 3→2→1 |
| 外部 effect 无 receipt | `25` 到 `succeeded` 且 `outcome_canonical` 缺 `receipt_ref` → `rejected`；到 `unknown` 则强制 `debt_open` 并插入债务行 |

## 12. 与 G3/G4 的具名接缝（不自扩张）

| 语义 | 具名归属 | G2 承诺 |
|---|---|---|
| 外部执行与 receipt 权威 | `docs/designs/v29-exec-seam-v1.md`（G3） | 只消费 `receipt_ref`，不合成 outcome |
| run readiness / successor / run 锁 | G4 session contract | 只保证 debt 谓词可在同锁内重查 |
| approval 签发与恢复校验 | `v29-obligation-api-v1.md`（G3） | `approval_*` 保持 stub |
| scanner 进程与调度 | 实现层，无合同 | 只读 query；到期谓词不进入 G2 合同 |
| `compensation_policies` 的创建 | G3 loader 流程 | G2 只 REVOKE 直写，不提供替代创建路径 |
| wasm 执行 | G5 | 不涉及 |

## 13. 提交 EGM 的裁决点

| id | 问题 | rev 3 立场 |
|---|---|---|
| Q1 | 四份独立 schema + `rejected` disposition；查询用独立响应 schema | 接受。deferred 不落 `requests` 行；`result` 字节相等，`disposition` 可变 |
| Q2 | 7 个 `state_version` 列 + `iterator` 游标 | 接受；`epoch` 只作不可变绑定 |
| Q3 | manifest 绑定多函数 guard，单事务落 DDL+ACL+marker | 接受 A，拒绝白名单豁免 |
| Q4 | 单一 version 7 一次发布（放弃 v7/v8 双版本） | 接受；双版本会让 v7 无法关闭 episode。Stage-0 的 version-7 marker 只存在于可丢弃库，正式升级基线只接受无 7 marker 的 `1..5` |
| Q5 | 28 个 method 一次性冻结 | 接受；§4 staged 轨迹已验证可达。§11 列出的行为向量是 G2 命令面的**必要子集**，不是 G2 关闭的充分条件；gate 关闭由 matrix 与 deviation ledger 共同控制 |
| Q6 | 两个 G1 stub（`allocate_event_global_seq`、`debt_resolve`）被替换 | 接受；签名/owner/search_path 不变 |
| Q7 | G2 不实现 run readiness / 外部执行 / approval / scanner 谓词 / compensation policy 创建 | 接受；§12 具名 |
