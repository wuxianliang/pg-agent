---
id: v29-core-tightening-v1-g4
type: core-patch
status: DRAFT / technical proposal only / no separate owner authorization required
target_design:
  - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §5.7, §7.2, §9.1-§9.5, §10.1-§10.4, §11.2, §13-§15"
  - "docs/designs/v29-authority-matrix.md §1-§6"
  - "docs/designs/v29-threat-model.md §1-§6"
oracle_ids: [NW-01, NW-02, NW-04, NW-05, NW-06, NW-07, NW-08, NW-10]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-nonwasm-adjudication-2026-12-14.md
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-nonwasm-deep-research-2026-12-14.md
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - "v29/cordis/schema_v1.sql: 0002_cordis_lifecycle exists; no authoritative interaction/delivery_ledger/terminal_publication/cancel_receipt table"
    - "docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql: same absence confirmed in the G0 reference SQL"
    - "docs/designs/v29-authority-matrix.md §6: AM-WRITER-001 exists"
    - "v29/migrations.py: v29_obs.run_projection has epoch_no, but it is explicitly rebuildable projection state, not command authority"
    - "docs/designs/v29-g0/sql/0006_wasm.sql + v29/migrations.py: pgagent_wasm.query_registrations is an existing G0 candidate reference contract; version 6 is deferred/not applied, not a live table"
    - "v29/migrations.py: sparse migration catalog registers deferred version 6 and version 7 0007_cordis_kernel"
    - "v29/cordis/schema_v1.sql: v29_cordis.requests uses PRIMARY KEY (principal, request_key); v29_cordis.runs.cancel_intent exists"
    - "v29/cordis/schema_v1.sql: runs/requests/session_bindings/successor_readiness are owned by v29_cordis_executor"
    - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §10.4 and v29-authority-matrix.md §4: migration digest/marker fail-closed rules verified"
depends_on: []
blocks: []
owner_decisions: [OD-1, OD-3]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 core tightening v1 — G4/session control（草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件不授权代码修改，不替代 owner 裁决，不修改 frozen `docs/designs/*`。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5.7、§7.2、§9、§10-§15；`docs/designs/v29-authority-matrix.md`；`docs/designs/v29-threat-model.md`。  
关联：`docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md`（P1：guest/raw query import boundary）；`docs/plans/v29-principal-boundary-decision-skeleton-2026-12-15.md`（S3：NW-09 owner 决策）；`docs/plans/v29-deferred-and-rejected-note-2026-12-15.md`（defer/reject 范围）。

## 1. Scope / Non-scope

### 1.1 Scope

本包只起草 G4/session control 与 query context 的 core tightening：

- NW-01 query context invariant；
- NW-02 hostile-SQL negative vectors 的限定子集；
- NW-04 exact respond；
- NW-05 cancel captured target；
- NW-06 steer delivery ledger / key spent；
- NW-07 terminal publication exactly-once；
- NW-08 wait wake/cursor；
- NW-10 liveness rejection。

所有设计变更均以“拟增补 / 拟替换 / 拟收紧”表达；在 owner 批准前不具有效力。

### 1.2 Non-scope

- 不写 NW-09 的 normative delta；operator/end-user principal 边界先由 `v29-principal-boundary-decision-skeleton` 中的 owner decision memo 处理。
- 不授权、不设计 `db.write`；v1 继续保持无数据库写 capability。
- 不为 AG-UI 或 ACP 改写 waiting interaction、run boundary、driving generation、cancel 或 respond 核心语义。
- 不覆盖 Wasm executor、ABI、admission、capability policy、MCP adapter；这些属于并行起草包。Wasm sibling package `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` 拥有 executor/import ABI、guest/raw query import boundary 与 P1-G7-QUERY-001..003；本包只拥有已注册 query 的 `context_digest`、host 侧 admission compilation 与 session hygiene vectors（G7-QCTX/G7-QNEG）。两组 vectors 是互补分层，不形成第二套 query registration 或 import authority。
- 不创建第二套 command receipt store、第二套 session authority、独立 `v29_session` schema，或把 `v29_obs` projection 升级为权威。
- 不照搬 RepoPrompt 的 app 内存 authority、SQLite 形状、同步等待 terminalPublished、固定 300s TTL、continuityGeneration 或 multi-target wait。

### 1.3 已核对的对象状态

- `0002_cordis_lifecycle` 已存在：`v29/cordis/schema_v1.sql` 与 `docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql` 均包含该 migration step。
- `AM-WRITER-001` 已存在：`docs/designs/v29-authority-matrix.md` §6 已定义该 vector。
- `v29_cordis.interaction`、`v29_cordis.delivery_ledger`、`v29_cordis.terminal_publication`、`v29_cordis.cancel_receipt` 均**不存在**。
- 因此，前列前三项 `interaction`、`delivery_ledger`、`terminal_publication` 是本文仅有的三张 `proposed-new` 表；第四项 `cancel_receipt` 不新建，理由见 §3.4。
- `pgagent_wasm.query_registrations` 已定义于 `docs/designs/v29-g0/sql/0006_wasm.sql`，是 **existing G0 candidate reference contract**；`v29/migrations.py` 注册的 version 6 `0006_wasm` 为 deferred/not applied，所以它不是 live table。INV-NW-01/02 只拟收紧该 candidate 的 query context/session hygiene，不声称新建该表或修改已应用表。
- `v29_obs.run_projection.epoch_no` 存在，但 `v29_obs` 是可重建 projection，不得作为命令合法性或 terminal publication 的权威来源。

## 2. Normative delta

### INV-NW-07 terminal publication exactly-once

- 目标章节：主设计 §5.7、§9.1、§10.2（收紧）；`v29-authority-matrix.md` §3、§5、§6（拟增补）。
- 拟文本：每个 run MUST 最多有一个 terminal publication，且 `terminal_publication` MUST 以 `run_id` 为唯一 publication key；`epoch_no` 是首次发布时捕获的权威 fence 证据，不是第二个 publication identity 或 conflict target。对同一 run 已存在的 publication row，MUST 先做 replay/conflict resolution：`commit_id` 相同则重放返回原发布结果，即使权威 epoch 已经前进；`commit_id` 不同则 MUST conflict，不得覆盖已发布 terminal。当前 epoch/stale 检查只适用于该 run 尚无任何 terminal publication row 的首次发布 attempt；非当前 epoch 的首次发布 MUST 返回 stale，不得创建 successor。仅当 terminal steer 创建 successor 时，terminal publication、successor 创建、`binding_generation` 递增、current-run 切换、Request receipt 写入 MUST 在同一个 PostgreSQL 事务中完成。terminal 发布后，run result、`terminal_digest`、event 与 barrier digest MUST NOT 被后续 debt resolution 或 operator action 改写。
- 理由：把现有 TerminalCommitBarrier 的隐式 exactly-once 语义落成可测试的 PG 约束与事务边界。Oracle 来源：NW-07 `ACCEPT-CORE`。
- 实施约束：`epoch_no` MUST 来自同一权威事务内的 driver/fence 状态；MUST NOT 从 `v29_obs.run_projection` 复制后用于命令合法性判断。若 G4 实现时尚无权威 epoch/fence 来源，则该 gate 阻塞，而不是改用 projection。

### INV-NW-04 exact respond

- 目标章节：主设计 §9.1、§9.4、§10.2（收紧）；`v29-authority-matrix.md` §3、§5、§6（拟增补）。
- 拟文本：waiting interaction MUST 由权威 interaction row 表达。`respond` MUST 在一个事务内锁定 run 与 interaction，重验 principal、session/run binding、request-supplied exact `interaction_id`、`expected_run_id`、`expected_generation`、run status、interaction state、generation 与 fence；验证通过后 MUST 以 CAS 将 interaction 从 `pending` 原子 consume 为 `consumed`，CAS predicate MUST 包含 exact `(run_id, interaction_id)`、`state='pending'`、generation 与 fence，并在同一事务写入 domain effect、event 与 Request receipt。`manual_only=true` 的 interaction MUST NOT 由自动或 machine responder 消费。one-time options 只能消费一次；schema 外响应或 option 外选择 MUST reject。迟到的、跨 run 的、interaction_id 不精确匹配、generation/fence 过期或已 consume 的 respond MUST NOT 修改 interaction，不得伪造模型响应。
- 理由：exactly-once respond 可以直接由 PG row state、CAS 与唯一约束保证，避免 app 内存匹配迁移成双权威。Oracle 来源：NW-04 `ACCEPT-CORE`。

### INV-NW-05 cancel captured target

- 目标章节：主设计 §9.1、§9.4、§10.2（收紧）。
- 拟文本：cancel acceptance MUST 在提交 receipt 的同一事务中捕获不可 retarget 的目标：`session_id`、`run_id`、`binding_generation`、`driving_generation`、epoch/fence identity 与 request digest。捕获字段 MUST 写入原 run row 的 `runs.cancel_intent` canonical JSON object，至少含 `session_id`、`run_id`、`binding_generation`、`driving_generation`、`epoch_no`、`fence_digest`、`request_digest`、source 与 accepted timestamp；一旦 committed，target identity MUST NOT 被 overwrite 或 retarget。同事务 effect/event 只保留该 cancel acceptance 的 digest/reference；Request receipt 仍写入既有 `v29_cordis.requests`。cancel accepted、provider interrupted、run terminal MUST 是三条独立事实；cancel receipt 本身不是 terminal publication。cancel MUST NOT 同步等待 terminal 才返回；客户端通过 poll/wait 观察后续 terminal。pending start withdrawal 或 pending withdrawal MUST NOT 被报告成 provider 已 stopped。successor run MUST NOT retarget 原 cancel request；terminal race 只能产生 INV-NW-07 定义的一个 canonical outcome。
- 理由：受理与终态分离可避免 provider/process 停止不可控时 cancel 卡死，同时保留可审计目标。Oracle 来源：NW-05 `ACCEPT-CORE`。

### INV-NW-06 steer delivery ledger / fail-safe spent

- 目标章节：主设计 §9.1、§9.2、§10.2（收紧）；`v29-authority-matrix.md` §3、§5、§6（拟增补）。
- 拟文本：steer delivery MUST 由 `(principal, request_key)` 唯一的 delivery ledger 约束。ledger row 是 delivery 事实，不是第二套 command receipt；Request receipt 仍只归既有 `v29_cordis.requests`。ledger reservation 最多授予创建它的权威事务/fence 一次原始 dispatch attempt；`reserved` 不是可重复获取的 dispatch right。recovery/replay 不得仅凭 `reserved` 重新 dispatch；若 crash/restart 发生在 provider handoff 后、outcome 记录前，或无法同事务证明零 durable delivery，MUST fail-safe 记为 `spent` 且不重发。`provider_prompt_written` 只表示 provider transport 写入迹象，MUST NOT 映射为 externally visible `accepted`；它只能呈现为 `delivery_uncertain` 或非权威 delivery detail。v1 MUST NOT 定义自动 release 路径，不得删除 reservation/ledger row，也不得因为后续 evidence 自动释放已 spent key。新 key MUST NOT 自动补发同一 steer 语义。
- 理由：保守 spent 语义用不可重试换取无双发，符合 v29 unknown 不自动重试的安全立场。Oracle 来源：NW-06 `ACCEPT-CORE`。

### INV-NW-08 wait wake / cursor non-advancement

- 目标章节：主设计 §9.1、§10.2（收紧）；`v29-threat-model.md` §5 TM-CURSOR-001（拟引用，不修改）。
- 拟文本：v1 `wake` 保持主设计 §9.1 冻结的闭集形状 `{ready, reason}`；本草案不新增 `detail`，也不扩充 `reason` 枚举。任何未来 `wake.detail` 或新增 `reason` 值均只是非 normative future work，必须另经 owner 批准、升级 response envelope 版本并冻结对应字段/值闭集与未知字段处理；不得在 v1 以“非权威诊断”为由自由添加。notification、LISTEN/NOTIFY、pending wake、waiter registration 或 runtime/outbox 状态 MUST NOT 推进权威 cursor，也不算 authoritative event。cursor 只能按 §9.1 的同一次权威快照事件页规则推进。terminal authority MUST NOT 采用固定 300s TTL；terminal 是 durable PG 事实。multi-target wait 不属于 v1。
- 理由：保留 UI/运维可观察性，同时防止通知机制绕过 authoritative event/cursor 证据。Oracle 来源：NW-08 `ACCEPT-CORE`（有限）。

### INV-NW-10 liveness rejection

- 目标章节：主设计 §9.2、§9.4、§10.2（收紧）；`v29-threat-model.md` §3 session/API 边界（拟引用，不修改）。
- 拟文本：heartbeat MUST NOT 被计为 run progress。progress 只能由权威 durable fact 推进，例如已提交 effect/event/receipt、driver step settlement 或 terminal barrier stage。duplicate、out-of-order、stale ownership/fence、非单调 sequence/timestamp 的 liveness report MUST reject。ownership/fence CAS MUST 在 PostgreSQL 权威事务内完成；`v29_obs` projection、runtime 内存状态或 outbox MUST NOT 决定命令是否合法。
- 理由：心跳只能证明某个进程仍可见，不能证明 agent run 的权威状态推进。Oracle 来源：NW-10 `ACCEPT-CORE`（vectors）。

### INV-NW-01 query context invariant

- 目标章节：主设计 §7.2、§10.2、§12（收紧）；G7 query-context/session-hygiene vectors。
- 交叉引用：`docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` INV-W6 拥有 guest/raw query import boundary 与 P1-G7-QUERY vectors；本包不复制该边界。`pgagent_wasm.query_registrations` 是 `docs/designs/v29-g0/sql/0006_wasm.sql` 中 existing G0 candidate reference contract（deferred/not applied），本条只拟增补 context/session hygiene，不把它描述为 live table 或 proposed-new table。
- 拟文本：预注册只读 query handle MUST 冻结可 canonical serialize 的 query context，并计算 `context_digest`。context 至少包括 host principal/role 映射、`row_security`、`session_replication_role`、`search_path`、custom placeholder 全集或明确空集、输入输出表示 settings（至少 `DateStyle`、`IntervalStyle`、`TimeZone`、`standard_conforming_strings`、`extra_float_digits`、`bytea_output`、`client_encoding`）、catalog/schema fingerprint 与 snapshot identity。host MUST 至少在 admission、每次 execution/replan 前、query execution 后、result delivery 或 query-log commit 前重验 context/settings/catalog/snapshot；若无法在 plan/execute 前完成验证，MUST fail-closed。任何漂移 MUST fail-closed，不得交付结果、复用 result digest 或声称同一 snapshot/context；rejection evidence MUST 通过权威 query log 路径记录。runtime resource index 或本地 handle 表示 MUST NOT 进入 context/evidence digest。
- 理由：query evidence 的确定性不仅依赖 SQL 文本，也依赖解析、编码、安全与 snapshot context。Oracle 来源：NW-01 `ACCEPT-CORE`。

### INV-NW-02 hostile-SQL negative vectors（限定子集）

- 目标章节：主设计 §7.2、§13 G7（收紧）；`v29-threat-model.md` §5（仅作为未来 threat-vector 增补的只读目标；本草案不修改冻结文本）。
- 拟文本：G7 MUST 将 hostile-SQL negative vectors 限定为预注册 query admission compilation 与 host session 卫生，不得解释为开放 arbitrary SQL 防御。v1 子集至少覆盖：exactly-one-statement；拒绝 writing CTE、`FOR UPDATE`、`SELECT INTO`/CTAS；拒绝 hidden SQL entry point；拒绝 volatile、SECURITY DEFINER 或 agent-alterable function；危险对象必须先验证后 plan，不得先 EXPLAIN/plan 后验证；`estimated_rows` 默认不得暴露；host session 被 startup parameter、driver options、`set_config`、自定义 placeholder、`pg_temp` shadowing 或 search_path 污染时 MUST fail-closed。trigger/cascade/rule 放大与写 SQL 语义不属于本子集，留给未来独立 write-capability 裁决。
- 理由：这些 vectors 在 v29 中测试的是 host-managed preregistered query 的 admission 与 session hygiene，而不是插件可见的 SQL 面。Oracle 来源：NW-02 `ACCEPT-CORE`（子集）。

## 3. Schema / authority-matrix delta

### 3.1 Migration placement and object status

逻辑归属仍为 `v29_cordis` 的 `0002_cordis_lifecycle` 合同范围；但现有 `0002_cordis_lifecycle` 已存在且 migration digest/marker 规则要求不可静默改写。当前唯一 migration catalog 已采用 sparse versioning：version 6 `0006_wasm` reserved/deferred，version 7 `0007_cordis_kernel` 已注册。若任何数据库可能已经应用现有 0002，物理落地 MUST 走唯一 migration orchestrator/ledger 下的 `proposed-new` additive migration，版本 MUST 为未使用的 **8 或更高**，并声明显式依赖；不得复用 6/7、假设版本连续或另建 runner/ledger。只有当 owner 明确宣布当前 0002 仍是 pre-release 可更正对象时，才可把以下 DDL 并入 0002 本体。本文不替 owner 作此决定。

以下 DDL 是逻辑形状，不是可执行 migration，不授权创建对象。

### 3.2 `proposed-new` tables

```text
v29_cordis.interaction (
  run_id uuid NOT NULL,
  interaction_id uuid NOT NULL,
  epoch_no bigint NOT NULL,
  driving_generation bigint NOT NULL,
  fence_digest text NOT NULL,
  kind text NOT NULL,
  schema_digest text NOT NULL,
  options_digest text,
  manual_only boolean NOT NULL,
  state text NOT NULL,              -- pending | consumed | withdrawn
  consumed_by text,
  consumed_at timestamptz,
  created_at timestamptz NOT NULL,
  PRIMARY KEY (run_id, interaction_id)
)
```

必备约束：`state` 闭集；状态迁移只允许 `pending -> consumed` 与 `pending -> withdrawn`，`consumed`/`withdrawn` 均为 terminal state；`pending` 与 `withdrawn` 时 consumed 字段为空，`consumed` 时二者非空；digest 字段为 SHA-256 hex；`epoch_no` 与 `driving_generation` 为正；`run_id` 引用 `v29_cordis.runs`。本草案不加入 time-based `expired` 状态；若未来需要 expiry，必须另行 owner-approved additive delta。

```text
v29_cordis.delivery_ledger (
  principal text NOT NULL,
  request_key text NOT NULL,
  verb text NOT NULL,
  request_digest text NOT NULL,
  run_id uuid,
  epoch_no bigint,
  state text NOT NULL,              -- reserved | provider_prompt_written | accepted | spent
  delivery_detail text,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY (principal, request_key)
)
```

必备约束：`(principal, request_key)` 与既有 `v29_cordis.requests` 主键一致或兼容；`request_digest` 为 SHA-256 hex；`spent` 是 fail-safe terminal key state，v1 无 release transition；状态迁移只允许 `reserved -> accepted|provider_prompt_written|spent` 与 `provider_prompt_written -> accepted|spent`，`accepted`/`spent` 不得回到其他状态，也不得删除 row。`provider_prompt_written` 不得在外部 envelope 呈现为 accepted；只有后续权威 outcome 在同一 delivery identity 上被接受后，row 才可迁移为 `accepted`。

```text
v29_cordis.terminal_publication (
  run_id uuid NOT NULL,
  epoch_no bigint NOT NULL,
  commit_id text NOT NULL,
  outcome text NOT NULL,            -- terminal_success | terminal_failure | terminal_cancelled | terminal_blocked
  terminal_digest text NOT NULL,
  successor_run_id uuid,
  published_at timestamptz NOT NULL,
  PRIMARY KEY (run_id)
)
```

必备约束：`outcome` 闭集；`terminal_digest` 与既有 `runs.terminal_digest`/`successor_readiness.terminal_digest` 使用同一 terminal digest 语义，且为 SHA-256 hex；`successor_run_id` 如存在必须引用 `v29_cordis.runs`；`run_id` 同时是主键与每 run 一次发布约束，`epoch_no` 只记录首次发布的权威 fence；更新/删除不向非 owner role 开放。

### 3.3 Authority matrix before/after rows

| 对象/vector | Before（已核对） | After（proposed-new / proposed tightening） | 唯一写者 | GRANT 原则 |
|---|---|---|---|---|
| `v29_cordis.interaction` | 不存在 | proposed-new authoritative interaction row | **OD-3 pending**；默认建议 `v29_cordis_executor` | 非 owner 无直接 INSERT/UPDATE/DELETE；仅 SECURITY DEFINER narrow API |
| `v29_cordis.delivery_ledger` | 不存在 | proposed-new delivery fact ledger | **OD-3 pending**；默认建议 `v29_cordis_executor` | 非 owner 无直接 INSERT/UPDATE/DELETE；仅 SECURITY DEFINER narrow API |
| `v29_cordis.terminal_publication` | 不存在 | proposed-new terminal publication row | **OD-3 pending**；默认建议 `v29_cordis_executor` | 非 owner 无直接 INSERT/UPDATE/DELETE；仅 SECURITY DEFINER narrow API |
| authority matrix §3 | 无 interaction/delivery/terminal publication 行 | 增加三行：interaction consume、steer delivery、terminal publication，写明同事务事实与禁止事项 | 同上 | projection/runtime 不得决定命令合法性 |
| authority matrix §5 | `v29_cordis` 权威表只有总体 R/W 行 | 增加或细化三表行；`v29_runtime`/`v29_operator` 只能经 API，`v29_readonly` 只读 | 同上 | 不授予 DELETE；UPDATE 仅限 SECURITY DEFINER API 内的受约束状态迁移 |
| AM-WRITER-001 | 已存在，覆盖“receipt 写者与提交点矩阵无第二写者” | proposed tightening：显式覆盖上述三表及 cancel/respond/terminal 提交点 | 同上 | 非授权 role 写三表必须失败 |

这里的“默认建议 `v29_cordis_executor`”含义是：该 role 同时是 table owner 与唯一权威写者；生产写入仍应经 SECURITY DEFINER narrow API，而不是向运行时角色开放裸表写。OD-3 必须明确 owner=writer，还是 owner 指定一个独立 control writer；在裁决前不得实施 GRANT。

### 3.4 Cancel receipt placement decision

本草案选择**不新建** `cancel_receipt` 表。理由：

1. 主设计 §9.1 与 §10.1 已规定 `v29_cordis.requests` 是唯一 principal-scoped command receipt authority；新建第二张 receipt 表会形成第二 receipt store。
2. `v29_cordis.runs.cancel_intent` 已存在，用于 durable cancel intent；缺的是捕获目标、同事务 effect/event 与 terminal 分离的收紧语义，不是第二张表。
3. cancel accepted 的记录可以由既有 Request receipt、run `cancel_intent`、同事务 effect/event 共同表达；terminal publication 则由 `proposed-new terminal_publication` 独立表达。

捕获目标的权威存放位置是原 run row 的 `runs.cancel_intent` canonical JSON object；`requests` 只保存 command receipt，effect/event 只保存同事务审计 digest/reference。因此，“cancel receipt 与 terminal 是两条独立记录”在本草案中解释为：cancel command receipt/acceptance fact 与 terminal publication fact 不得互相替代；不是新增一个平行 receipt authority。

## 4. Conformance vectors

| Vector ID | Gate | Setup | Action | Expected | Covers INV |
|---|---|---|---|---|---|
| G4-TERM-001 | G4 | 同一 run 可触发两个 publisher | 并发发布 terminal | 只有一个成功；同 `commit_id` replay 返回原结果；不同 `commit_id` conflict | NW-07 |
| G4-TERM-002 | G4 | terminal barrier ready 且 terminal steer 待提交 | 单次 terminal successor steer | terminal、successor、binding generation、current-run switch、Request receipt 同 transaction 可见或同 transaction 回滚 | NW-07 |
| G4-TERM-003 | G4 | 已发布 terminal | 追加 debt resolution/operator action | terminal digest/result/event 不变；只追加 resolution evidence | NW-07 |
| G4-TERM-004 | G4 | terminal publication 已提交后权威 epoch 前进 | 同 `commit_id` replay；异 `commit_id` 再试 | 同 commit 返回原 terminal 而非 stale；异 commit conflict；均不产生新 successor/binding 写入 | NW-07 |
| G4-RESP-001 | G4 | pending interaction + 两个并发 respond | 同 key replay 与异 key/异 payload 竞争 | 只有一次 consume；同 key同 payload replay；异 payload conflict；第二个 consume 失败 | NW-04 |
| G4-RESP-002 | G4 | `manual_only=true` interaction | machine/automatic responder 尝试 respond | reject，interaction 仍 pending，无伪造模型响应 | NW-04 |
| G4-RESP-003 | G4 | pending one-time options interaction | 使用 option 外响应；再使用合法响应 | 非法响应 reject；合法响应只消费一次，后续 stale/conflict | NW-04 |
| G4-RESP-004 | G4 | 过期 generation/fence 或非当前 run | respond | stale/zero domain write；interaction 不 consumed | NW-04 |
| G4-RESP-005 | G4 | 原 interaction withdrawn 后同 run/generation/fence 内出现 replacement interaction | 用原 exact `interaction_id` 迟答 | exact id 不匹配 replacement；replacement 不被误 consume，零 domain write | NW-04 |
| G4-CXL-001 | G4 | active run | cancel 后立即制造 epoch succession | successor 不 retarget 原 cancel request；捕获目标保持原 run/generation/fence | NW-05 |
| G4-CXL-002 | G4 | cancel acceptance 与 terminal publication 竞争 | 并发执行 | 只产生一个 canonical terminal；cancel receipt 不等同 terminal | NW-05, NW-07 |
| G4-CXL-003 | G4 | pending start 或 provider stop 不可证 | cancel 后读取 control/delivery | 显示 accepted/withdrawn/uncertain 的真实类别，不报告 stopped | NW-05 |
| G4-STEER-001 | G4 | delivery outcome 不确定或 crash | 同 `(principal, request_key)` replay / 新 key 重试 | 状态 fail-safe `spent`；同 key 按 Request receipt replay/conflict 规则处理且不得重 dispatch，ledger 保持 `spent`；新 key 不自动补发 | NW-06 |
| G4-STEER-002 | G4 | provider transport 已写入但 outcome 未归 | 读取 delivery | 外部 envelope 不为 accepted；只能 `delivery_uncertain` 或非权威 detail | NW-06 |
| G4-STEER-003 | G4 | worker 在 provider handoff 后、outcome 记录前 crash | recovery/replay 读取 `reserved` row | 不得重新 dispatch；无法证明零 durable delivery 时转 `spent`，同 key replay 不得重 dispatch | NW-06 |
| G4-WAIT-001 | G4 | 已订阅 wait，尚未提交新 event | 发送 notification/pending wake | authoritative cursor 不变；notification 不作为 event | NW-08 |
| G4-WAIT-002 | G4 | 空页与满页事件窗口 | poll/wait | 仅按同一权威快照规则推进 cursor；跨 run/binding redirected | NW-08 |
| G4-LIVE-001 | G4 | 乱序、重复、stale ownership/fence、非单调 timestamp heartbeat/report | 提交 liveness report | 全部 reject；不推进 run state 或 command legality | NW-10 |
| G4-LIVE-002 | G4 | 只有 heartbeat、无 durable progress | 等待 budget/timeout | heartbeat 不算 progress；不得冒充 effect/event/receipt advancement | NW-10 |
| G7-QCTX-001 | G7 | 已 admission 的 query handle | 执行后改变 settings/catalog/search_path/RLS/custom placeholder | log commit 前 reject；结果不得交付；digest 不复用 | NW-01 |
| G7-QCTX-002 | G7 | host session 被 startup parameter、driver options、`set_config` 或 `pg_temp` shadowing 污染 | admission/query execution | fail-closed；不得声称同一 snapshot/context | NW-01, NW-02 |
| G7-QCTX-003 | G7 | admission 后、execution/replan 前 context/settings/catalog 漂移 | 尝试 plan/execute | 在 plan/execute 前 fail-closed；不执行查询、不交付结果、不写成功 query log | NW-01, NW-02 |
| G7-QNEG-001 | G7 | preregistered query admission | 提交 multi-statement、writing CTE、`FOR UPDATE`、`SELECT INTO` 或 hidden SQL entry | admission reject；不执行、不写成功 query log | NW-02 |
| G7-QNEG-002 | G7 | query 使用 volatile/SECURITY DEFINER/agent-alterable function 或可 plan 执行对象 | admission compile | 先验证后 plan；危险对象 reject；`estimated_rows` 默认不暴露 | NW-02 |
| G0-WRITER-001 | G0 | 三张 proposed-new 表已按批准 migration 创建 | 非授权 role 尝试 INSERT/UPDATE/DELETE | 全部失败；唯一批准写者路径成功；AM-WRITER-001 覆盖三表 | NW-04, NW-06, NW-07 |

## 5. Exclusions / no-go

- 自动释放 `spent` key、删除 ledger/reservation row、或用后续 evidence 自动清除 spent。
- cancel 同步等待 terminalPublished 才返回。
- 照搬 RepoPrompt 的 app 内存 authority、SQLite 持久化形状、固定 300s TTL、continuityGeneration、multi-target wait。
- `provider_prompt_written` 映射为 externally visible accepted。
- projection、runtime 内存状态、outbox 或 notification 决定命令合法性。
- arbitrary SQL/DDL、raw SQL、prefix-only SPI、pool、独立 transaction/connection、guest 持有 DB capability。
- v1 数据库写 capability；trigger/cascade/write amplification vectors 留在未来 write-capability 裁决。
- 为 AG-UI interrupt/resume 改写 waiting/run-boundary、 driving generation、successor、respond 或 cancel。
- 新建第二套 command receipt store 或独立 `v29_session` schema。
- heartbeat-only progress。
- resource index、runtime-local handle index 或 projection digest 进入 query context/evidence digest。

## 6. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞? |
|---|---|---|---|---|---|
| OD-1 | v1 是否继续明确不开数据库写 capability | 是 / 否 | 是；`db.write` 保持 DEFER | D1 no-go coverage + G7 negative vectors | 是，阻塞任何 write capability |
| OD-3 | `interaction`、`delivery_ledger`、`terminal_publication` 的唯一写者 role | `v29_cordis_executor` / 新 control role / 其他 owner 指定 role | `v29_cordis_executor`，与现有 `v29_cordis` 权威表一致 | AM-WRITER-001 扩展向量 | 是，阻塞 schema/authority 批准 |
| P2-U1 | 三张 proposed-new 表的物理 migration placement | 并入 owner 明确认定的 pre-release 0002 / 唯一 orchestrator 下 version ≥ 8 的 additive migration | 若任何数据库可能已有 0002 marker，走 version ≥ 8 的 additive migration；6 已 reserved/deferred、7 已占用，必须声明显式依赖且不得新建 runner/ledger | migration ledger digest/replay、稀疏依赖与版本冲突测试 | 是，阻塞实施但不妨碍本草案评审 |
| P2-U2 | interaction 是否需要 time-based `expired` state | 当前三态 / 增加 `expired` | 当前三态；v1 不新增 expiry 机制 | interaction lifecycle vectors | 否 |
| P2-U3 | G4 权威 epoch/fence 来源的最终列/函数表达 | 权威 run/fence 列 / SECURITY DEFINER envelope / 其他 G4 设计 | 必须在 `v29_cordis` 权威事务中可得；禁止从 `v29_obs` 复制 | G4-TERM-001、G4-CXL-001 | 是，阻塞实现但不改变本草案 invariant |
| P2-U4 | 是否未来另提 `wake.detail` envelope v2 | 不提出 / 另提 owner-approved envelope v2 小闭集 | v1 保持 `{ready, reason}`，本包不新增 detail；任何 future work 另裁 | v1 closed-envelope vectors + G4-WAIT-001/002 | 否；不阻塞 v1，未来扩展另行阻塞 |
| NW-09/S3 pointer | operator/end-user principal、三档 capability、redaction/byte budget 的 owner 决策入口 | 仅指向 `docs/plans/v29-principal-boundary-decision-skeleton-2026-12-15.md` 的 OD-2a…OD-2e；本包不提供选项或 normative delta | 等待 S3 owner 裁决 | S3 memo + owner decision record | 阻塞任何未来 NW-09 delta，不阻塞本包非 NW-09 项 |

## 7. Definition of done

本 core patch 只有在以下条件全部满足后才算可实施草案完成：

1. 每条 INV-NW-01/02/04/05/06/07/08/10 至少映射一个 vector；上表无空项。
2. 三张 proposed-new 表均有约束、唯一写者、GRANT 三项；OD-3 未裁决前不得实施。
3. authority matrix delta 以 before/after 行表达，并明确 AM-WRITER-001 扩展覆盖三表。
4. `cancel_receipt` placement 已明确选择复用既有 `requests` + `runs.cancel_intent` + effect/event，而不是新增第二 receipt authority。
5. 所有 schema 对象均标明 `proposed-new` 或“复用既有对象”；没有虚构当前存在的表。
6. 未写 NW-09 normative delta；principal/capability 分层仍等待 owner decision memo。
7. 未授权 `db.write`、AG-UI core modification、ACP dependency 或任何代码改动。

## 8. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | Initial draft-for-review created from Oracle plan and non-Wasm adjudication; object existence spot-checked against live schema/G0 SQL. |
| 2026-12-15 | Repair review findings: unify `terminal_digest`; keep v1 `wake` closed; clarify P1/P2 query ownership and deferred `query_registrations`; require additive migration ≥ 8; use per-run publication key; align ledger-state vocabulary and vector setup; add NW-09/S3 pointer and frontmatter/provenance hygiene. |

## 9. Owner 决策记录（待填写）

```text
decision: <pending>
approved_at: <pending>
approved_scope: <pending>
conditions: <pending>
```
