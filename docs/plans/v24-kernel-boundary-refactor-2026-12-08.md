# V24 Kernel Boundary Refactor 实施计划（M0-M4）

- 日期：2026-12-08
- 权威输入：`docs/designs/v24-kernel-boundary-refactor-2026-12-08.md`、`docs/designs/v27-session-control-runtime-2026-12-08.md`、`docs/investigations/v24-v27-boundary-code-audit-2026-12-08.md`、`AGENTS.md`
- 输出范围：只覆盖 V24 Kernel Boundary Refactor 的 M0-M4；不覆盖 v26/W9，不实现 V27 产品运行时全文。
- 状态：implementation plan，尚未授权开始改代码。

## 0. 计划的边界、生成依据与关键裁量

### 0.1 生成依据

本计划由以下一手证据合成：三份指定设计/审计文档、仓库根 `AGENTS.md`、`v24/sql`、`v24/host`、`v24/session`、`v24/ui` 的当前源码、现有 M4 验收 runner、frozen byte-lock/provenance gates，以及只读接缝探针。Context Builder 在本会话中返回 `Context Builder discovery finished without its MCP route`，因此没有 Context Builder export；不把该失败重试扩大为额外交付，也不使用任何 W9 历史。

### 0.2 范围裁量

设计文档明确把 PostgreSQL `v24` 与 `v27` 分成两个 schema、两个模块树、两个里程碑线。此计划只实施 **V24 侧**：

1. Python kernel ports/adapters；
2. SQL session-aware command/binding 扩展；
3. v24 运行时的协调迁移、legacy import、兼容收口；
4. V24 的验收/文档/frozen-set 更新。

`v27/session` 公共 API、run-dedicated worker registry、UI/API adapter 是 V27 N0-N2 的工作，不在本计划中重写。但 M3/M4 的联调验收必须等待按 V27 设计实现的 same-process executor 与 N2 兼容入口存在。为避免范围蔓延，本计划把 V27 只作为**外部依赖和测试消费者**，不把完整 V27 实现列成 v24 的实施任务。

### 0.3 对设计的六处必要澄清/修正

这些不是可选增强，而是当前 SQL/代码证明出的实现前置条件；实施时必须写入 deviation ledger：

1. **`session_steer` 必须携带 successor input/budget。** 现有 `v24.start` 要求精确 `scope_id/owner_fiber_id/input/budget` payload（`v24/sql/40_interpreters.sql`）。原设计的 `session_steer(principal, session_id, instruction, expected_generation, request_key)` 无法在 terminal 分支创建 successor run。计划采用：
   `session_steer(principal, session_id, instruction, successor_input, successor_budget, expected_run_id, expected_generation, request_key)`；cancel/respond 同样携带 `(expected_run_id, expected_generation)`。
   V27 每次 steer 都预先构造 terminal 分支候选；active 分支只使用 `instruction`，但 successor 字段仍进入 canonical payload，保证重放语义不因竞态改变。
2. **session-aware CAS 必须是 composite fence。** 单独的 `driving_generation` 会在 successor run 上从 1 重启，旧客户端可能误中新 run。因此 `session_cancel/session_steer/session_respond` 除 `expected_generation`（当前 run 的 driving generation）外还必须携带 `expected_run_id`；wrapper 先确认 binding current run 等于 expected run，再把 run generation 交给 run-level CAS。`binding_generation` 是返回游标和审计序号，不替代 run identity fence。
3. **必须增加 session-command 外层回执表。** active steer 与 terminal steer 分别映射到既有 `command_steer` 与 `command_start`，而 effect id 含 kind。若没有外层 `(principal_id, request_key)` 回执，客户端在响应丢失后重试同一 key 时，run 状态可能已从 active 变 terminal，从而走另一种 inner kind，不能返回原回执。因此最小 schema 不是只有 `session_bindings`，还需要 append-only `session_commands`。这不改变 run/effect 语义；它只稳定 session-aware RPC 的精确一次客户端语义。
4. **terminal drain 不是 V24 SQL 可独立证明的谓词。** 终态 run 结构上不再有 `interaction/pending_steer`，而 drain/publish/teardown 是 V27 `TerminalCommitBarrier` 的公共层职责。V24 只在同一事务内权威复核 terminal status、generation、successor start 与 binding switch；M3 hard gate 验证 V27 在调用前完成 `drain → recheck → stage → publish → teardown`。除非后续明确把 drain cursor 加入 SQL 合同，不得声称 V24 enforcing “调用者已读”。
5. **`recoverable_effects` 的 cursor 设计与现状不一致。** 设计写的是 `(scope, after_created_at, after_effect_id, limit)`，但当前 SQL 只有 `(scope, limit)` 且 cap 16；带 `created_at/effect_id` cursor 的是 `host_effects` 等 host read。M1 只能先封装现有有界 recovery read；cursor-shaped recovery pagination **确定纳入 M2 additive SQL 扩展**，但这相对设计的 M1 时序是 deviation，必须进 ledger。
6. **V27 N2 与 V24 M3 是 joint gate，不是互相实现。** V27 N2 的兼容 facade/UI/CLI integration 必须先作为 V27 里程碑落地；V24 M3 不替它实现产品入口，只在 v24 侧冻结 legacy 写面、执行 import、验证联调证据。

### 0.4 不可违反的仓库约束

- 每个 milestone 全部测试绿、收尾工件更新后立即按路径提交并推送；不得 `git add -A`，不得 force-push。
- 外部 IO 不进数据库事务；gate 使用 fake provider，不做真实网络调用。
- 测试是独立脚本 `uv run python ...`，不是 pytest 套件。
- 任何 SQL 变动都是显式 frozen-baseline 变动，必须单独成 milestone 并更新 hash、结构 fingerprint、provenance allowlist、README、conformance matrix 与 deviation ledger。
- 不把未完成工作标成完成；frozen gate 红就是红。

## 1. 当前事实基线

### 1.1 SQL 写入边界

- `v24.start/cancel/steer/respond/install/fiber_control/dispose/scope_control/recover` 都只是构造 canonical payload 后调用唯一写入口 `v24.advance`。
- `advance` 从 `session_user` 派生 principal（`md5(role)::uuid`），执行 role/kind 权限、canonical bytes/digest 校验、`(principal_id, request_key)` exact replay/conflict、全局 `pg_advisory_xact_lock(24,1)`、闭包发现与有序行锁，然后写入 `requests/effects/events/domain rows`。
- `poll/wait_check/run_projection/host_*` 是 `STABLE SECURITY DEFINER` 只读面；应用 role 没有表访问权限。
- `50_permissions.sql` 对 DEFINER allowlist、PUBLIC EXECUTE、ownership/search_path、只读 DEFINER 与 write verb 合约做 fail-closed drift 检查。
- 当前 `v24/sql` loader 有 12 个文件，`v24/load.py` 的 `CANONICAL_ORDER` 与 `SQL_LOAD_ORDER` 是完全相同的 12 项 prefix 关系；`v24/s1/setup_db.py --self-check` 还硬编码第三份顺序。

### 1.2 frozen 和 fingerprint 事实

- `v24/cordis/dp4/test_closeout.py`、`dp5/test_boundaries.py`、`dp6/test_boundaries.py` 三处独立 pin 住 12 个 SQL 文件 sha256；没有共享常量。
- DP4/DP5/DP6 还用 `git diff` allowlist 限制相对 baseline 的 SQL/load 变化；当前新增 SQL 文件会以 `A` 状态失败。
- `EXPECTED_TABLES` 是 10 表闭集，出现在 `v24/s1/setup_db.py` 并被 s1/s2/s3/s4/s5/s9/ui 多处 gate 引用。
- `v24/ui/env.py` 持久化 `loaded.json` 中的 file digest、SQL manifest digest、DB fingerprint、database oid；任何 schema 变化都会报 `schema_drift`，`migrate_env` 明确 unsupported，当前运维路径是 drop/rebuild。
- `run_m4_checks.py` 是 34-command authoritative gate，带私有 PGDATA、禁止 `[SKIP]`、逐命令 hash/source drift receipt；`test_m4_checks.py` pin 住精确命令列表、manifest include 列表和 `len(CHECKS)==34`。

### 1.3 host/runtime 事实

- `HostDB` 只有两条固定 LOGIN 连接：control（admin/scope owner，whitelisted reads + `command_recover`）和 service（`v24_service`，claim/settle）。写面仅 claim/settle/recover；每次 RPC commit/rollback，并在外部 IO 前 assert IDLE transaction。
- `HostWorker` 已有 prepare/execute/finish 三相；`execute_dispatch` 不做 DB/journal 写入。dispatch token 是同进程 capability（closure + live objects），第一阶段保持 in-process，不伪装成跨进程协议。
- `DriverBackend` protocol 已在 `v24/session/models.py`；实际实现是 `v24/ui/session_backend.py` 的 `AgentRuntimeBackend`。SessionService/SessionDriver 还 duck-type `observe/has_history/replay_page/interaction_payload/dispose_session/recover_start` 等非 protocol 方法。
- Host journal v1 已接近最小格式：append-only JSONL，closed event set，含 effect/request/claim/payload，不存 session binding，不存 provider secret；M4 的任务是证明并收口，而不是重写 journal。

### 1.4 legacy session control 事实

- v24 现在有两个产品控制面：legacy `Backend`/`v24/ui` 路径，以及 `V24_SESSION_API=1` 时的 `SessionService + SessionDriver + sessions.json v2`。
- `sessions.json` v2 行含 bindings、active binding/run、counters、receipts、start_index、pending intent、owner principal、revision、model 等；`principal_id` 通常是不透明字符串 `local`，不是 SQL UUID。
- v1→v2 migration 的 `counter_origin=legacy_approx` 行缺少 receipts/start_index/pending intent，legacy bindings 缺 `at`；很多行的 current run 无法离线权威推导，必须 fail closed，不得猜。
- `SessionStore` atomic replace + `.prev` 只是文件级保护，不能继续作为新模型中的 session binding authority。

## 2. 目标架构

### 2.1 Python kernel ports

新增 `v24/kernel/`，只暴露 transport-neutral value types 与窄接口。M1 的方法名/参数必须保持设计合同中的 `submit_*` 形状；principal 是端口合同的显式上下文，但 SQL 仍从 `session_user` 重推，调用者不能自提权。

- `CommandPort`（M1 仅 run 级四写）
  - `submit_start(principal, scope_id, owner_fiber_id, input, budget, request_key)`
  - `submit_cancel(principal, run_id, expected_generation, request_key)`
  - `submit_steer(principal, run_id, instruction, expected_generation, request_key)`
  - `submit_respond(principal, run_id, interaction_id, response, expected_generation, request_key)`
  - M2 才增加：`session_start/session_cancel/session_steer/session_respond`，不改写 M1 签名。
- `QueryPort`
  - `snapshot(run_id)`（基于 `run_projection` 的封闭读）
  - `poll(run_id, after_revision)`
  - `wait_check(run_id, registration_generation, epoch_no, after_event_seq)`
  - `debt_state(scope_id) -> pending_work: bool|None, recovery_has_more: bool|None`
  - `host_scope/host_run/host_effects/host_effect/host_installs`（只暴露现有白名单读）
  - M2 才增加 `resolve_session(principal, session_id)`。
- `DriverPort`
  - `recover(binding) -> RecoveryPlan`
  - `step(scope_id, allow_dispatch)`
  - `complete(scope_id, token, outcome)`
  - `observe(run_id)`
  - `journal_debt_scopes()`
  - `rehydrate(scope_id, realm, toolset)`
  - `close()`
- `SettlementPort`
  - 本阶段不是独立 RPC；作为 DriverPort `complete` 的封闭子合同在 `settlement.py` 中类型化 original identity/current fence/outcome digest/receipt replay/late evidence 转发。
- `RecoveryPort`
  - M1：`recoverable_effects(scope_id, limit)`，忠实暴露现有 bounded surface；
  - M2：升级为 `recoverable_effects(scope_id, after_created_at, after_effect_id, limit)`；
  - `recover(scope_id, budget, fence, request_key, candidates=None)` 仍走 `command_recover` 与 SQL recovery surface；不吞掉 unknown。
- `SessionBindingPort`
  - M2 起提供 resolve/import/status 所需窄方法，不给通用 SQL。

所有返回都用 dataclass / typed immutable value，不把 psycopg connection、cursor、raw SQL、live adapter object 或 handler closure 泄漏给 V27。in-process dispatch capability 可以存在于 DriverPort 内部 token 中，但必须明确标注 non-serializable、same-process-only。

### 2.2 SQL session binding authority

M2 新增最小权威表：

```sql
v24.session_bindings(
  principal_id uuid NOT NULL,
  session_id uuid NOT NULL,
  current_run_id uuid NOT NULL REFERENCES v24.runs,
  binding_generation bigint NOT NULL CHECK (binding_generation >= 1),
  last_command_id uuid REFERENCES v24.effects DEFERRABLE INITIALLY DEFERRED,
  import_provenance jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (principal_id, session_id)
);

v24.session_commands(
  principal_id uuid NOT NULL,
  request_key text NOT NULL CHECK (length(request_key) BETWEEN 1 AND 512),
  session_id uuid NOT NULL,
  op text NOT NULL CHECK (op IN ('start','cancel','steer','respond')),
  canonical_bytes bytea NOT NULL,
  request_digest bytea NOT NULL CHECK (length(request_digest) = 32),
  inner_request_key text NOT NULL CHECK (length(inner_request_key) BETWEEN 1 AND 512),
  response jsonb NOT NULL CHECK (jsonb_typeof(response) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (principal_id, request_key)
);
```

约束要求：

- `session_commands` append-only；`session_bindings` 的 `(principal_id, session_id)` identity immutable，只允许 current run/generation/last command/updated_at/provenance 的受控迁移更新。
- 所有索引/约束命名沿用 `c_`、`u_`、`i_`、`f_`、`pk_` 规则。
- `EXPECTED_TABLES` 从 10 变为 12；所有 catalog/index/trigger/ACL fingerprint 同步更新。
- binding 表不复制 run status/result、budget、input、session draft、UI state 或 provider catalog；这些仍分别属于 v24 run/effect kernel 或 V27 产品状态。

### 2.3 SQL session-aware command 事务

新增 `v24/sql/48_session.sql`。注意 loader 已存在 `48_loop.sql`；`48_session.sql` 的确定位置是 **`48_loop.sql` 之后、`49_recovery.sql` 之前**，并同步写入 `CANONICAL_ORDER` 与 `SQL_LOAD_ORDER`。新增：

- `v24.resolve_session(p_principal uuid, p_session_id uuid)`：`STABLE SECURITY DEFINER`，非 owner 只返回 `not_found_or_denied`，返回 binding + current run projection + revision 游标。
- `v24.session_start(...)`、`v24.session_cancel(...)`、`v24.session_steer(...)`、`v24.session_respond(...)`：`SECURITY DEFINER`、固定 `search_path=pg_catalog, v24`，只允许直接写 `session_bindings/session_commands` 两张 session 表；所有 run/effect domain write 仍必须调用既有 public verbs/`v24.advance`。
- `v24.session_import_binding(...)`：admin-only migration RPC，只插 binding，不调用 start、不写 run/effect；它是 legacy migration 的显式例外，不是公共命令面。

共同算法：

1. 校验参数形状、UUID、request key 长度、canonical input/budget object；`p_principal` 必须等于 `v24.principal_id(session_user)`，调用者不能自我授权。
2. 先取 deterministic transaction-scoped session advisory lock。锁表达式必须是 PostgreSQL 可解析的单 bigint 形式：`pg_advisory_xact_lock(hashtextextended('v24-session:' || p_principal::text || ':' || p_session_id::text, 24))`；不得把 `hashtextextended` 的 bigint 直接塞进 `(integer,integer)` 双键形式。再读/锁 `session_commands` 与 `session_bindings`。
3. canonical payload 必须包含 `op`、`session_id` 与全部语义参数（start/cancel/steer/respond 各自字段；steer 含 successor candidates），但不包含 principal——principal 已由 key partition 与登录身份固定。外层 replay：若 `(principal_id, request_key)` 已有 `session_commands` 行，canonical bytes/digest 完全相同则原样返回 response；不同则 `request_conflict`。
4. 派生 inner key：`v24sess:` + sha256(canonical identity tuple `(principal_id, session_id, op, request_key)`) hex。长度固定且低于 512。inner key 不含可变 payload，使 payload 变化仍能在 inner request receipt 层形成冲突。
5. 分支解析并调用既有 verb：
   - start：无 binding 才允许；调用 `v24.start(scope, owner, input, budget, inner_key)`；成功后插入 binding，`binding_generation=1`。
   - cancel/respond：binding 必须存在；先校验 `binding.current_run_id == expected_run_id`，不在 wrapper 预校验 driving generation；随后调用对应 run-level verb，让既有 kernel 产生/重放 durable receipt；不切换 binding。
   - steer active：run status 非 terminal；先校验 `binding.current_run_id == expected_run_id`，只用 status 选择分支，不在 wrapper 预校验 driving generation；调用 `v24.steer`，由 kernel 执行 run-generation CAS；不切换 binding。
   - steer terminal：run status terminal 时；必须先校验 `binding.current_run_id == expected_run_id` 且 `expected_generation == driving_generation`，因为 `v24.start` 没有 generation 前置条件。terminal run 的 generation 不再推进，因此该 mismatch 是稳定 rejection：写入 outer `session_commands` receipt，exact replay/conflict，但不写 run/effect。若匹配，要求 `successor_input/successor_budget` 为 object，使用当前 run 的 `scope_id/owner_fiber_id` 调用 `v24.start`；成功后同事务更新 binding 到 successor run，`binding_generation += 1`，`last_command_id` 指向新 command effect。
6. outer receipt 只允许两类写入：**(a)** inner verb 已在 `v24.requests` 留下 `(principal_id, inner_request_key)` durable receipt 的 response（成功或 durable failure）；**(b)** terminal-path 的 stable stale/run-incarnation rejection（terminal generation 不再推进且 binding 不会回退，因此结果永久稳定）。除此之外，`invalid_args`、一般 pre-admission validation、`blocked_unknown`、non-owner/missing 等暂时或安全性失败不得写入 `session_commands`。实现必须逐类列 matrix，不能一律吞掉，也不能把普通 precheck 伪装成 durable receipt。
7. 任一异常/错误不得部分提交 binding；函数返回错误 envelope 时不猜测、不补写、不把 unknown 当完成。

### 2.4 迁移后的权威关系

- PostgreSQL `v24.session_bindings` 是 session→run binding 的唯一权威。
- PostgreSQL `v24.runs/effects/events` 是 run/effect/revision 的唯一权威。
- Host journal 只是 in-flight external IO crash recovery authority，不存 session binding，不作为 run/query authority。
- `sessions.json` 在 cutover 后只是 legacy evidence/import input/兼容快照；不得再对同一 session 做 mutating control authority。
- V27 产品状态可拥有 draft、owner metadata、UI annotations，但不能覆盖 SQL binding。

## 3. Milestone M0 — baseline、inventory、迁移治理

### 3.1 目标

冻结当前事实基线，证明现有 34-command gate 绿色，建立 port/consumer inventory 与 frozen-baseline 变更程序。M0 不改 SQL schema，不改产品行为。

### 3.2 文件级工作

新增：

- `v24/kernel/__init__.py`
- `v24/kernel/contracts.py`（只放类型，不接 DB）
- `v24/kernel/inventory.py`（机器可读 inventory builder）
- `v24/kernel/test_m0_inventory.py`
- `v24/kernel/README.md`（本 milestone 起持续维护）

修改：

- `v24/ui/m4_source_manifest.json`：纳入 `v24/kernel/*.py`。
- `v24/ui/run_m4_checks.py` 与 `v24/ui/test_m4_checks.py`：把 M0 inventory test 加进 authoritative checks；同步调整精确数量/列表。
- `docs/reviews/v24-ui-conformance-matrix-2026-11-01.md`、`docs/reviews/v24-ui-deviation-ledger-2026-11-01.md`：追加 kernel-boundary M0 行/偏差。

### 3.3 baseline 内容

`test_m0_inventory.py` 必须输出并断言机器可读 inventory，至少包括：

1. 当前 HEAD、工作区 dirty 状态、12 SQL 文件 sha256、`v24/load.py` hash、`run_m4_checks.py` hash；
2. public SQL entrypoint 表、每个函数 security/volatility/grant role；
3. `HostDB` 允许 RPC/读函数清单；
4. `AgentRuntimeBackend` 实现的 DriverBackend/duck-typed 方法矩阵；
5. SessionService/legacy UI 对 backend 的直接调用点；
6. 所有引用 `sessions.json` active binding 的写路径；
7. 所有 frozen hash/provenance/count 位置清单。

该 inventory 是后续「所有生产调用点迁移完成」的对照表，不是文档装饰。

### 3.4 M0 验收命令

```bash
uv run python v24/kernel/test_m0_inventory.py
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m0-checks
```

第二项必须产生完整 receipt；`--only` 不能作为完成证据。接受标准：

- 34+1（或更新后的精确数）commands 全绿；
- 无 `[SKIP]`、无 source drift；
- inventory 中不存在遗漏的 `v24/session` backend 调用点；
- M0 commit 不包含 SQL hash/provenance baseline 修改。

### 3.5 M0 收尾

更新 README/matrix/ledger 后，按 AGENTS 逐路径提交并推送。commit 建议：`v24: inventory kernel boundary baseline`。

## 4. Milestone M1 — Python kernel ports 与 host/session 接缝抽离

### 4.1 目标

在不改 SQL、不改外部行为的前提下，把 SessionBackend/AgentRuntimeBackend 中可复用的 kernel runtime 逻辑抽成 `v24/kernel` ports/adapters。M1 是同行为重构，不是 V27 实现。

### 4.2 文件级工作

新增：

- `v24/kernel/commands.py` — `HostCommandAdapter`
- `v24/kernel/queries.py` — `HostQueryAdapter`
- `v24/kernel/recovery.py` — `HostRecoveryAdapter`
- `v24/kernel/driver.py` — `KernelDriverAdapter`
- `v24/kernel/settlement.py` — complete 的封闭结算子合同类型/校验
- `v24/kernel/bindings.py` — M2 binding port 的 typed contract 占位，不接 SQL
- `v24/kernel/test_m1_contracts.py`（DB-free shape/type tests）
- `v24/kernel/test_m1_driver.py`（私有 DB + fake provider）
- `v24/kernel/test_m1_hostdb_surface.py`（静态/动态权限 surface）

修改：

- `v24/host/db.py`
  - 增加显式、逐方法审计的 control-command 调用封装（`start/cancel/steer/respond/poll/wait_check`），删除或激活当前死亡的 `_ALLOWED_SQL_FUNCTIONS`，绝不允许调用方传 raw SQL；
  - service connection 仍只用于 claim/settle，不让 product command 混入 worker role。
- `v24/ui/session_backend.py`
  - `AgentRuntimeBackend` 改为薄兼容壳，内部委托 `KernelDriverAdapter`；保留现有公开方法以通过 S0 测试。
- `v24/ui/control.py`
  - 只把 `_rpc` 的底层访问替换/约束到 HostDB 封装，不改变 UI 行为。
- `v24/session/models.py`
  - 可引用/重-export `v24.kernel.contracts` 类型，但不留下反向 import。
- `v24/ui/run_m4_checks.py`、`v24/ui/test_m4_checks.py`、`v24/ui/m4_source_manifest.json`：纳入新增 kernel 文件和 tests。

### 4.3 接口实现细则

1. `HostCommandAdapter` 只接受 typed parameters；负责生成 exact canonical payload 所需字段，但 SQL 函数仍做最终 validation。adapter 不拼接 SQL 文本。
2. `HostQueryAdapter` 对 `not_found_or_denied` 不补读、不用第二条 SQL 探测存在性，避免泄露。
3. `KernelDriverAdapter` 直接搬移/重构当前 AgentRuntimeBackend 的 phase fence、dispatch task ledger、contradictory completion、journal debt unknown-retains-debt 语义；不得把 debt=False 在 exception/unknown 时发出。
4. `execute_dispatch` 仍在 owner thread 外不做 DB/journal；`complete` 必须 fence token/task/driver_epoch，并只在成功 finish 后更新 offsets。
5. dispatch token 标注 same-process-only；M1 不引入 socket/server/multiprocess。
6. `recoverable_effects` 先保持 SQL 现有 `(scope, limit)` 签名；cursor 分页确定在 M2 additive schema 扩展；M1 不做 schema 变更，因此相对设计 M1 时序是 deviation 并必须进 ledger。M1 的 pagination fixture 只证明 bounded/limit/has_more 语义，不谎称 cursor 已完成。

### 4.4 测试要求

`test_m1_contracts.py`：

- value object freeze/deep-copy 行为；
- error/disposition closed sets；
- adapter 不暴露 connection/cursor/raw SQL；
- token 不可 pickle/不可 JSON 序列化时 fail closed（同进程能力而非协议）。

`test_m1_driver.py` 必须覆盖：

- prepare → dispatch → complete happy path；
- stale/contradictory completion 不重放副作用；
- process crash 后 journal debt scope 保留；
- unknown outcome 不隐式清债；
- allow_dispatch=False 只做 recovery/reconcile，不准备 fresh/recovered IO；
- external IO 前两条连接 IDLE；
- 同 scope 双 owner/双 driver epoch 拒绝，旧 owner 不继续 fresh dispatch。

`test_m1_hostdb_surface.py`：

- control/service 连接 role 与实际 EXECUTE 权限矩阵；
- product command 不走 service connection；
- raw table access denied；
- read-only definer surface没有 write/advisory token；
- `_ALLOWED_SQL_FUNCTIONS` 不再是失效装饰。

### 4.5 M1 验收命令与收尾

```bash
uv run python v24/kernel/test_m1_contracts.py
uv run python v24/kernel/test_m1_driver.py
uv run python v24/kernel/test_m1_hostdb_surface.py
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m1-checks
```

接受标准：旧 S0/session/host/UI 测试全部保持绿；无任何 SQL 文件 hash 变化；inventory 中的 SessionBackend 调用点仍可工作但实现已委托 kernel adapter。更新 README/matrix/ledger 后按路径提交推送，建议 commit：`v24: extract kernel runtime ports`。

## 5. Milestone M2 — SQL session bindings 与 session-aware commands

### 5.1 目标

把 session→run binding 移入 PostgreSQL `v24`，新增 session-aware RPC，保证 binding mutation 与 command acceptance/response 同事务。M2 是唯一允许改 SQL schema/byte-lock 的 milestone；不得在 M1 或 M3 夹带 schema 变化。

### 5.2 SQL 文件级变更

修改：

- `v24/sql/10_schema.sql`
  - 新增 `session_bindings/session_commands` 两表、约束、索引、FK；
  - 仍遵循 domain rows first、effect refs deferrable 的布局。
- `v24/sql/20_triggers.sql`
  - `session_commands` append-only guard；
  - `session_bindings` identity immutability guard。
- `v24/sql/49_recovery.sql`
  - 以 additive/backward-compatible 调用方式扩展 `recoverable_effects` cursor 参数、stable ordering、has_more/next_cursor；现有 `(scope, limit)` 调用语义不变。
- `v24/sql/50_permissions.sql`
  - 新函数 grants；
  - DEFINER allowlist 按字母序插入；
  - write/advisory 合约扩展为只允许明确列出的 session verbs 写 session 表/使用 session advisory lock；
  - 不授予任何应用 role 表访问。
- `v24/load.py`、`v24/s1/setup_db.py`
  - 在 `48_loop.sql` 后、`49_recovery.sql` 前插入 `48_session.sql`；两份顺序保持一致。

新增：

- `v24/sql/48_session.sql`
- `v24/kernel/m2_migration.sql`
- `v24/kernel/migrate_schema_m2.py`
- `v24/kernel/import_sessions.py`

### 5.3 函数和事务矩阵

实现时必须提供如下 matrix 的测试证据：

| case | first attempt | retry same key/payload | retry same key/different payload | binding mutation |
|---|---|---|---|---|
| session_start success | start committed + insert binding | outer exact replay，无新 run | `request_conflict` | 仅首次 |
| session_start existing session | write:false error，无 inner start | 同状态可重试/按设计错误 | 不固化错误 | 无 |
| active session_steer success | command_steer committed | outer exact replay，不创建 successor | `request_conflict` | 无 |
| terminal session_steer success | successor start committed + binding switch | outer exact replay，不再创建 run | `request_conflict` | generation +1 |
| session_cancel success | cancel committed | outer exact replay | `request_conflict` | 无 |
| session_respond success | respond committed | outer exact replay | `request_conflict` | 无 |
| active-path stale generation | inner durable failure receipt | outer exact replay inherited from inner receipt | `request_conflict` | 无 |
| terminal-path stale/run-incarnation rejection | stable outer receipt，无 inner start、无 run/effect | outer exact replay | `request_conflict` | 无 |
| non-owner/missing binding | `not_found_or_denied` | same | same | 无 |
| crash before commit | 全 rollback | 重新执行同一分支 | n/a | 无 partial |
| response lost after commit | outer receipt durable | exact replay | conflict | 不重复 |

额外要求：

- active/terminal 分支使用同一 outer key 时，外层 `session_commands` 是 branch-stable replay authority；inner receipt 只是 domain receipt。
- `session_start` 拒绝为已有 binding 的 session 再开一个 unrelated run；防止同 session 多 active run。
- terminal successor 继承 current run 的 scope/owner fiber；`successor_input/successor_budget` 由 V27 产品层构造，V24 不懂消息历史格式。
- terminal drain 规则：V24 不声称知道调用者是否已读；它只在同事务内复核旧 run terminal/generation并原子创建 successor。drain 与重验由 V27 TerminalCommitBarrier 在调用前完成，M3 hard gate 证明该公共层顺序；若后续要求 SQL 强制 drain，必须另加显式 drain cursor 参数并重新评审。

### 5.4 frozen-baseline、迁移与权限变更程序

M2 commit 必须按顺序完成并记录证据：

1. 计算所有被改 SQL 与新 SQL 的 sha256，同步更新 dp4/dp5/dp6 三处 `FROZEN` dict。
2. 不再依赖 plain `git diff` 看不见 untracked 文件的状态模型。provenance gate 改成两层：
   - 文件系统层：对 approved post-M2 manifest 中的每个路径记录 status/hash，直接 hash worktree，因此测试前（untracked/unstaged）、暂存后和提交后得到同一事实；
   - git 层：用 `git status --porcelain=v1 --untracked-files=all` + tracked diff 证明除了 approved manifest 列出的 `A/M` 外没有其他 SQL/load/frozen 路径变化。
   继续拒绝未列出的任何 `A/M/D`。这替代 dp4/dp5/dp6 当前“唯一 substitution/no diff”模型，是明确 deviation。
3. 不再保留 `git diff --exit-code 17c855d -- v24/load.py` 这种禁止任何 loader 演进的检查；替换为上述 manifest hash/status 匹配。
4. 更新 `EXPECTED_TABLES`、ddl structural fingerprint、ACL execute inventory、`search_path`/STABLE 检查、`pg_trigger` 精确集合、partial index 集合；同时更新 `s1/test_g1.py`、`s9/test_g8.py`、`ui/test_ui_gate.py`、README substitution pins，不只看 dp4/5/6。
5. 更新 `v24/ui/d_ui_6_acl.py` 或明确退役其一次性修复路径；新 schema 下不得继续 pin 旧 `50_permissions.sql` hash 并误导操作员。
6. **增加受控 additive in-place migration 路径**，否则 legacy import 在重建后的空库中没有可绑定 run：
   - 新增 `v24/kernel/m2_migration.sql`（或等价 migration artifact），只含 additive DDL/grant，不 DROP/重写既有 run/effect；该 artifact 必须与 fresh-load 来源保持机械一致（生成或逐 byte 对照），不得手工维护两份会漂移的 DDL；
   - 新增 `v24/kernel/migrate_schema_m2.py`，只在当前 catalog fingerprint 精确等于 M0/M1 baseline 时执行；任一额外 drift fail closed；
   - migration 后重新计算 `env.py` fingerprint 并原子更新 `loaded.json`；fresh-load 与 migrated catalog 必须 byte-for-byte fingerprint 相等；
   - 仍保留 backup/restore 与 drop/rebuild 逃生路径，但不得把“生产 legacy 无法迁移”隐瞒成完成。
7. 更新 `m4_source_manifest` 与 M4 authoritative runner；新增 SQL 自动纳入 `v24/sql/**` 后，还要把 kernel tests/migration artifact 纳入 source identity。
8. 修改 `v24/ui/env.py`：`migrate_env` 只识别精确 M1→M2 additive migration 并委托 `migrate_schema_m2.py`；其他 drift 仍 fail closed。不得把通用自动迁移偷偷引入产品。

权限矩阵必须显式实现并测试：

| function | v24_admin | v24_operator | v24_service | 说明 |
|---|---:|---:|---:|---|
| run-level wrappers | 保持现状 | 保持现状 | 保持现状 | M2 不改变既有合同 |
| `session_start/cancel/steer/respond` | yes | yes | **no** | product control 不混入 worker service role |
| `resolve_session` | yes | yes | **no** | worker 不需要 session 解析 |
| `session_import_binding` | yes | no | no | owner-approved migration only |

`session_import_binding(p_session_id uuid, p_run_id uuid, p_binding_generation bigint, p_last_command_id uuid, p_provenance jsonb)` 是 M2 必须新增的 migration RPC：`SECURITY DEFINER`、仅 admin 可执行、principal 仍从 `session_user` 重推；它校验 run 存在且 owner 匹配、binding 不存在、generation/provenance 形状合法，然后只插入 `session_bindings`，不创建/修改 run/effect，不调用 `start`。没有它，legacy import 只能绕过权限模型直接 INSERT，这是不可接受的。

### 5.5 M2 测试

新增：

- `v24/kernel/test_m2_session_sql.py`
- `v24/kernel/test_m2_permissions.py`
- `v24/kernel/test_m2_concurrency.py`
- `v24/kernel/test_m2_migration.py`
- `v24/kernel/test_m2_import.py`

覆盖：

1. 上表所有 replay/conflict/crash 分支；
2. advisory lock ordering：session lock → advance global lock，不出现反向；并发首次 session_start 只产生一个 binding/run，并发 terminal successor 只产生一个 successor/current run；commit 前崩溃无孤立 run 或 partial binding；
3. non-owner 不泄露存在性；admin/operator/service role 矩阵精确，特别是 service 对 session product commands/import 全拒绝；
4. `resolve_session` STABLE、无 write/advisory；session write verbs 不写 run/effect 直接表，只调用 advance/verbs；
5. append-only/immutable triggers 拒绝 UPDATE/DELETE/TRUNCATE；
6. exact catalog 12 tables、index/trigger/FK fingerprint；
7. `v24/load.py` self-check、setup_db self-check、dp4/dp5/dp6 frozen gates全绿；
8. legacy run-level verbs 行为不变（回归现有 s1-s12/ui tests）；
9. fresh-load 与 additive-migrated catalog fingerprint 完全一致；migration 遇到非 baseline fingerprint fail closed；
10. `session_import_binding` 只插 binding、不写 run/effect、非 admin 拒绝、重复/歧义不覆盖；
11. cursor-shaped `recoverable_effects`：空页/单页/多页、精确 keyset boundary、同 `created_at` 下 effect_id tie-break、limit cap、无重复/无漏行、`has_more/next_cursor` 与再次查询一致；
12. recovery/unknown：`expired claim` 被发现后只用原 effect recovery，不用新 key 重发；`send-uncertain` settlement 保持 unknown/debt；`settlement_committed` 后响应丢失可 exact replay；cleanup 部分完成仍保留 debt。

### 5.6 M2 验收命令与收尾

```bash
uv run python v24/kernel/test_m2_session_sql.py
uv run python v24/kernel/test_m2_permissions.py
uv run python v24/kernel/test_m2_concurrency.py
uv run python v24/kernel/test_m2_migration.py
uv run python v24/kernel/test_m2_import.py
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m2-checks
```

接受标准：M4 runner 中 frozen/manifest/session/host/UI 全部绿；schema drift 测试按新 12-table/13-SQL 基线更新；docs 记录本次 schema hash。建议 commit：`v24: add session binding commands`。

## 6. Milestone M3 — coordinated migration、legacy import 与控制面切换

### 6.1 前置依赖

M3 不得在一个不存在的 V27 上空转。开始条件：

- V27 **N2** 兼容 facade/UI/CLI host integration 已按 `docs/designs/v27-session-control-runtime-2026-12-08.md` 先落地；N0/N1 same-process executor 纵切片只是前提的一部分。V24 M3 不实现 V27 N2，只验证 joint gate；若只有 N1，M3 保持 blocked；
- V27 adapter 不知道 psycopg DSN/connection/cursor，只拿到 kernel port object；
- V27 仍无独立异步 dispatch 层，run-dedicated worker registry 可以不完整，但 same-process 测试路径必须完整。

本 milestone 的 v24 侧工作是迁移/收口/联调，不是替 V27 写完整产品。

### 6.2 文件级工作

新增：

- `v24/kernel/test_m3_import.py`
- `v24/kernel/test_m3_cutover.py`
- `v24/kernel/test_m3_v27_contract.py`

修改/执行：

- `v24/kernel/import_sessions.py`：实现已在 M2 随 schema 落地；M3 只协调执行/验收，不首次实现。
- `v24/session/service.py`、`v24/session/driver.py`、`v24/session/store.py`：进入 compatibility/read-only 收口；不得新增功能。
- `v24/ui/session_app.py`、`v24/ui/app.py`、`v24/ui/real.py`：这些入口的 V27 cutover 属于 V27 N2，不在本计划中实施；V24 M3 只做兼容冻结/静态审计，确认没有新的 legacy mutating path。
- `v24/ui/session_backend.py`：deprecated compatibility shim，只允许旧测试或 read-only inspection；不得成为新 session 的写入口。
- `v24/kernel/README.md`、matrix/ledger、M4 runner。

### 6.3 legacy import 规则

`import_sessions.py` 必须是 offline-capable、fail-closed、可重复 inspect 的工具，至少提供：

```bash
uv run python v24/kernel/import_sessions.py --input <sessions.json> --report <report.json> --inspect
uv run python v24/kernel/import_sessions.py --input <sessions.json> --report <report.json> --apply
uv run python v24/kernel/import_sessions.py --input <sessions.json> --report <report.json> --verify
```

规则：

1. 永不改写 input `sessions.json`；report 用 `O_EXCL` 新建，0600。
2. SQL binding principal 只能来自导入时使用的 DB login（`v24.principal_id(session_user)`）。legacy 字符串 `owner_principal_id`（通常 `local`）只写入 `import_provenance`，不得当作 UUID principal。
3. 若 report/operator mapping 无法把一个非 `local` owner 映射到当前导入 login，行进入 `quarantined`，不得猜。
4. 只导入可唯一决定的 current binding：active_run_id 与 active_binding 必须一致，run 必须在 SQL 中存在且 owner 匹配；terminal/ambiguous/multiple candidates 进入 quarantine。
5. `legacy_approx` 行缺 `at`、缺 receipts/start_index 时，只有单 binding + active_run_id 一致才可导入；否则 quarantine。
6. `binding_generation`：唯一绑定时为 1；多 bindings 且 active binding 在数组中有唯一 ordinal 时使用 ordinal+1；否则 quarantine。导入值必须写 provenance，注明 approximate/derived。
7. `last_command_id` 无法权威证明时保持 NULL；不得伪造 effect id。
8. 已存在 `(principal, session_id)` binding 时不覆盖；report 为 `already_imported` 或 `conflict`。
9. 导入不创建/修改 run/effect，不调用 start；只通过 admin-only `v24.session_import_binding` 把已存在 run 的 binding authority 登记进 kernel。

### 6.4 控制面切换规则

- 新 session 只能经 V27 → V24 session-aware commands 创建；legacy `SessionService.start` 不再作为产品新写入口。
- 对已导入 session，legacy store/service 必须 refuse mutation；read-only 检查可以保留。
- 对未导入 legacy session，不得让两个控制面同时写。实现选择必须二选一并写入 deviation ledger：
  1. import 前冻结 legacy mutation；或
  2. import 前允许 legacy-only，但导入后立刻冻结。
  推荐前者，更容易证明 no-shadow。
- UI/CLI hard gate 必须证明同一 public behavior 在 UI 与 CLI 两条 adapter 下一致；adapter 不直接访问 SQL。
- cold start recovery 必须重新读 SQL binding/run projection，并把 deferred intent 标成需要用户/owner 决策；不得猜测完成。

### 6.5 M3 hard gate

`test_m3_v27_contract.py` 与 `test_m3_cutover.py` 至少覆盖：

1. cold start：进程重启后 binding 仍来自 SQL，run projection 无丢页；
2. waiting respond：waiting interaction 不被 steer 覆盖，respond 精确一次；
3. terminal barrier ordering：V27 必须按权威顺序 `drain → recheck → stage → publish → teardown → successor` 执行；任一前序步骤未完成不得发起 successor。完成后 terminal steer 只创建一个 successor（V24 负责原子 terminal+run identity/generation+binding switch，不负责证明客户端已读）；
4. crash in terminal steer：commit 前崩溃无 binding/commit 后崩溃 replay，不产生双 successor；
5. same key 跨 active/terminal 时间窗重放：返回原 response；
6. legacy imported row：导入后 legacy mutation refused，V27 mutation allowed；
7. ambiguous legacy row：quarantine，不 import、不猜；
8. no shadow：静态扫描产品路径不再 import/使用 `SessionService` mutating API 创建或切换 binding；
9. external IO 仍在 DB transaction 外；所有 provider 为 fake。

### 6.6 M3 验收命令与收尾

```bash
uv run python v24/kernel/test_m3_import.py
uv run python v24/kernel/test_m3_cutover.py
uv run python v24/kernel/test_m3_v27_contract.py
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m3-checks
```

接受标准：冷启动、waiting respond、terminal drain、crash/replay、legacy import/no-shadow 全绿；若 V27 dependency 尚不存在，本 milestone 保持 blocked，不得降低标准假装完成。建议 commit：`v24: migrate session control authority`。

## 7. Milestone M4 — 最小 journal、兼容收口、文档与最终验收

### 7.1 目标

完成边界 refactor 的 closeout：证明 journal 只保留 crash recovery 必需信息，legacy compatibility 不再扩张，所有文档/matrix/ledger/source manifest/frozen evidence 与新边界一致。

### 7.2 文件级工作

新增/修改：

- `v24/kernel/test_m4_closeout.py`
- `v24/kernel/README.md`
- `v24/ui/README.md`
- `docs/reviews/v24-ui-conformance-matrix-2026-11-01.md`
- `docs/reviews/v24-ui-deviation-ledger-2026-11-01.md`
- `v24/ui/m4_source_manifest.json`
- `v24/ui/run_m4_checks.py` / `v24/ui/test_m4_checks.py`

如发现 journal 中仍有非必要 run/session projection 字段，允许在 M4 做 host-only 收紧；但不得把 binding/run authority 写入 journal，也不得为了「最小化」删除 crash recovery 必需的 effect/claim/outcome 事实。

### 7.3 closeout 检查

`test_m4_closeout.py` 必须机器化断言：

1. journal closed event set 仍只含 recovery 所需事件；无 session_id binding mutation、无 draft/input、无 provider secret/token/DSN；
2. journal debt 三源（prepared_without_dispatch/pending_settlements/unfinished_dispatches）仍可由 DriverPort 报告，unknown 不清债；
3. `sessions.json` 不在新产品写路径；grep/AST inventory 无新增 legacy control import；
4. V27 adapter 不持有 DB connection/cursor/raw SQL；
5. `v24/session` compatibility API 标记 deprecated，且无新 feature surface；
6. README/matrix/ledger 已包含 M0-M4 每行 gate、commit、deviation；
7. source manifest 覆盖全部 kernel/sql/host/session/ui 变更；
8. frozen dp4/dp5/dp6、loader self-check、catalog fingerprint 全部绿；
9. 完整 M4 receipt 无 skip/source drift。

### 7.4 M4 验收命令

```bash
uv run python v24/kernel/test_m4_closeout.py
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m4-checks
```

接受标准：完整 authoritative runner 绿；最终文档不再描述两个并存 authority；deviation ledger 至少记录本计划的六项设计澄清、frozen governance 变更、schema migration/drift 运维事实、V27 N2 joint-gate 边界。建议 commit：`v24: close kernel boundary refactor`。

## 8. 关键 unknown/recovery 测试向量、提交与回滚边界

### 8.1 必须出现的 unknown/recovery 向量

以下向量分布在 M1 driver、M2 SQL/concurrency、M3 cold recovery 测试中，缺一不得验收：

| 向量 | 精确期望 |
|---|---|
| claim 后、dispatch 前崩溃 | recovery 枚举原 effect；不得用新 request key 重发；journal debt 保留到原 effect 被对账 |
| dispatch 已发出但结果不确定 | outcome=`send-uncertain`/unknown；不得推断未发送；不得自动重试副作用 |
| settle committed、response lost | 同 original identity/outcome digest exact replay；不得生成第二个 settlement effect |
| cleanup 部分完成 | debt 不隐式清空；cleanup 只能幂等继续；run 终态不等于 cleanup 完成 |
| journal 内部损坏 | fail closed；不得 silent reset/重建 journal；scope debt 状态为 unknown/保留 |
| `recoverable_effects` 分页 | keyset cursor 无重复/漏行；unknown/异常时 `pending_work=None`，不得返回 False |
| stale/contradictory completion | 不重放副作用；旧 owner/fence stale；相同 identity+digest replay |

### 8.2 逐里程碑提交边界

- **M0**：只含 inventory/contracts/test runner/manifest/docs；不得含 SQL byte hash、schema、fingerprint 或 runtime 行为变化。
- **M1**：只含 Python port/adapter 同行为重构与 tests；不得含任何 `v24/sql/*.sql`、`v24/load.py`、loader 顺序、catalog fingerprint 变化。
- **M2**：唯一允许包含 SQL schema、loader、byte-lock/provenance、catalog fingerprint、`env.py` additive migration hook、import/migration tool 的提交。该提交必须一次带齐 fresh-load 与 in-place migration 证据，不得先改 schema 后补 gate。
- **M3**：只含 legacy freeze/import execution/joint-gate validation 与兼容收口；不得含新 schema，不得实施 V27 N2 本体。
- **M4**：只含 journal minimality proof/可能的 host-only tightening、文档、matrix、ledger、manifest/final runner；不得借 closeout 混入控制语义变化。

### 8.3 回滚边界

- M0/M1 可通过普通 revert 回滚，因为 schema 未变。
- M2 in-place migration 只能在 fingerprint 精确匹配 baseline 时执行；执行前必须有可恢复备份。fresh/test DB 的推荐 rollback 是 drop/rebuild。
- real DB 若已 migration 但尚未执行任何 session-aware command/import，可通过明确 drop-new-objects + 恢复 `loaded.json` 的受控逆向脚本回滚；一旦已有 binding/receipt 写入，**不得 DROP 新表当作回滚**，只能恢复备份或 forward-fix。
- M3 cutover 后不得通过重新启用 legacy mutating path 回滚同一 session；那会产生第二 authority。无法证明一致时保持 read-only/blocked，回滚到备份或 forward-fix。
- unknown/journal debt 永远不是 rollback 的清理对象；不得用删除 journal、清空 debt、重写 effect 来恢复绿色。

## 9. 文件影响总表

| 路径 | M0 | M1 | M2 | M3 | M4 |
|---|---:|---:|---:|---:|---:|
| `v24/kernel/*` | 新增 inventory/contracts | ports/adapters/tests | SQL/migration/import implementation + tests | cutover execution/tests | closeout tests/docs |
| `v24/host/db.py` | inventory only | command/query methods | 可能新增 session RPC method | 收紧兼容 | audit only |
| `v24/host/worker.py` | inventory only | delegate/reorganize only if needed | 不变 | 不变 | journal/debt proof |
| `v24/host/journal.py` | inventory only | 不变 | 不变 | 不变 | minimality proof/possible tightening |
| `v24/ui/session_backend.py` | inventory only | compatibility shim over driver | 不变 | deprecate/freeze | closeout docs |
| `v24/session/*` | inventory only | type compatibility only | 不变 | import/read-only freeze | deprecated proof |
| `v24/ui/control.py` | inventory only | route through HostDB methods | 不变 | product cutover | audit |
| `v24/sql/10_schema.sql` | 不变 | 不变 | +2 tables | 不变 | 不变 |
| `v24/sql/20_triggers.sql` | 不变 | 不变 | guards | 不变 | 不变 |
| `v24/sql/48_session.sql` | 无 | 无 | 新增，位于 `48_loop.sql` 后 | 不变 | 不变 |
| `v24/sql/50_permissions.sql` | 不变 | 不变 | grants/contracts | 不变 | 不变 |
| `v24/load.py` / `v24/s1/setup_db.py` | 不变 | 不变 | register 13th SQL | 不变 | 不变 |
| `v24/ui/env.py` | inventory only | 不变 | exact M1→M2 additive migration hook only | 不变 | audit |
| `v24/cordis/dp4/5/6` | inventory only | 不变 | frozen hashes/provenance | 不变 | final proof |
| `v24/ui/run_m4_checks.py` / manifest | add M0 test | add M1 tests | add M2 tests | add M3 tests | add M4 test/final |
| docs reviews/READMEs | M0 rows | M1 rows | M2 rows/hash evidence | M3 rows/import evidence | final rows |

## 10. 风险与禁止事项

1. **禁止隐藏 schema 变更。** 只有 M2 可改 SQL；M1/M3/M4 若发现必须改 schema，停止并回到 M2 变更程序。
2. **禁止在 Python 重新实现 verb 语义。** canonicalization、permission、replay、closure、锁顺序以 SQL 为准；Python adapter 只是窄传输。
3. **禁止泄露存在性。** non-owner/missing session/run 统一 `not_found_or_denied`，不用后续查询区分。
4. **禁止把 unknown 当失败或成功。** recovery/journal debt 在 unknown 时保留；不得隐式清债。
5. **禁止同 session 多 active run。** terminal successor 是同一 binding generation+1，不是并行 run。
6. **禁止 cross-process dispatch 伪装。** M1/M3 第一阶段仍是 same-process capability；跨进程 protocol 是后续独立 milestone。
7. **禁止真实 provider/network 进 gate。** 所有验收使用 fake provider/private PGDATA。
8. **禁止 W9 文件或历史进入本工作。** 本计划不引用、不修改、不复用 W9。

## 11. 完成定义

整个 V24 Kernel Boundary Refactor 完成，当且仅当：

- M0-M4 每个 milestone 的验收命令实际运行且全绿；
- 每个 milestone 单独提交并推送，无多 milestone 积压；
- SQL binding 是 session→run 唯一权威，run/effect 是 run/revision 唯一权威，journal 仅是 crash recovery authority；
- legacy `sessions.json` 不再对同一 session 形成第二个 mutating authority；
- V27 N2 compatibility facade/UI/CLI 通过 V24 ports 完成 start/poll/steer/cancel/respond/recovery 冷启动 hard gate；
- frozen byte-lock、provenance、catalog fingerprint、M4 source manifest、conformance matrix、deviation ledger、README 均反映新事实；
- 没有新增 shadow write path、raw SQL escape、cross-process dispatch 假设或真实 provider 依赖。
