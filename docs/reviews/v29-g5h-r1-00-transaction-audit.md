# V29 G5H-R1-00 — 事务可行性审计与默认重复执行复现（2026-12-27）

**Todo：** `R1-00 事务可行性审计与默认重复执行复现`（LoopX goal `v29-g5h-r1`）
**结论：** **PASS（GO，带 1 项强制 provisioning 前提与 3 项 R1-02 设计修正）**。A1–A9 全部 PASS；默认 `HarnessGateway` 的顺序重复与并发重复都在真实 G5 上复现为两次 `execute_step`。没有新增 migration、没有修改冻结 SQL、没有修改任何 `v29/runtime/**`。
**基线：** `main` / `ebfbd4b1`。
**证据根：** `v29/.scratch/r1-00/`（ignored）。主证据：
`v29/.scratch/r1-00/run-20261227T081405Z-1329fd0f/evidence.json`（原始 JSON）与同目录 `summary.txt`；
重复性复跑：`v29/.scratch/r1-00/run-20261227T080952Z-fbab9386/evidence.json`。
**Gate 脚本：** [`v29/tests/test_harness_dispatch_repro.py`](../v29/tests/test_harness_dispatch_repro.py)
（默认 `--expect=defect`；`sha256=c16a867aea418f036d1566a1add5ea7ca175fc8358b0a76a518a40a62fb26153`）。

---

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 默认顺序重复（同 `(effect_id, attempt, fence)` 连续两次 `send`） | 复现：`invoker.calls=2`，两次真实 `execute_step` 的 `step_execution_id` 不同，`step_receipts` 从 1 → 2 → 3 |
| 两进程并发同一 claim | 复现：barrier 后两个进程各执行 1 次，合计 `execute_step=2`，receipt 3 → 5，两条 step id 不同 |
| A1–A9 | 9/9 PASS |
| 新增 migration / 冻结 SQL 变更 | 无 |
| 运行时实现改动 | 无（R1-00 只是审计与缺陷复现） |
| 仍需裁决 | **A5-P 权限前提**（见 §3）：`v29_runtime` 不能执行 `execute_step`，单连接 T2 需要一个 additive 函数级 `GRANT EXECUTE`；这不是 migration，但扩大 G5 入口的 principal 范围，必须由 R1-02 明确接受 |
| 对 T1/T2 设计的直接修正 | ①`G5Invoker` 不暴露 `step_execution_id`（需 API 扩展，不是 SQL）；②`effects.outcome` 不含原始 output bytes，`output_digest` 绑定只在 S1 canonical JSON 业务输出下成立；③`run_stream_state` 目前没有生产 writer，T2 的 stream projection 依赖该行存在 |

---

## 1. 环境、命令与退出码

| 项 | 值 |
|---|---|
| 命令 | `uv run --frozen python v29/tests/test_harness_dispatch_repro.py` |
| 退出码 | `0`（缺陷按预期复现 + A1–A9 全 PASS） |
| 脚本 case 计数 | `cases=30` |
| PostgreSQL | 18.4（relocatable scratch，`v29_bootstrap` 初始化，unix socket only，`listen_addresses=''`） |
| 连接 login（writer / T2） | 每轮随机 `v29c_<hex>`，`GRANT v29_runtime`（单一直连成员），`session_user = <login>` |
| migration profile | `g5h`，applied `1–5,7–21`，probe `22` |
| G5 宿主库 | `v29/.scratch/h2a-harness-guests/c17/bin/libpgagent_wasm.dylib`，`sha256=808fb002fb5d687a7f3f0cb25062da27deaa63defc3d6d441d0889413fbe23b9`（wasmtime 52.0.1，与 `runtime_manifest.json` 的 `engine_fingerprint` 匹配；先做一次真实 `_execute_step_native` warm-up 校验，不匹配即 `BLOCKED`） |
| 真实 guest | 测试内编译的固定响应 component（`wasm-tools 1.263.0` + 真实 cwasm 预编译），走完整 artifact_admit / approval / build / attestation / CAS 链 |
| 真实执行 | `pgagent_wasm.execute_step(bytea)`（不是 fake） |

**为什么用 scratch lane 的宿主库：** 本机离线 cargo registry 无法解析 `ensure_library()`/`ensure_helper()` 的依赖（`cranelift-assembler-x64 0.139.1` 不在缓存），因此 gate 按以下顺序取库里**已构建且与 manifest 匹配**的 artifacts：`v29/.scratch/g5-executor-wp4/target/release/...` → `v29/.scratch/h2a-harness-guests/c17/bin/...` → package dylib。任一候选在 warm-up 阶段报 `engine_fingerprint_mismatch` 即 `BLOCKED`（退出码 3），不会用 fake 顶替。这是 S10 的“live 不可用则 BLOCKED”路径，本轮 live 可用。

**退出码语义（脚本 docstring 同步）：** `0` = 缺陷按预期 + A1–A9 全 PASS；`1` = 计数/模式不符（gate failure）；`2` = BLOCKED（A1–A9 有 FAIL）；`3` = BLOCKED（live 环境不可用）。迭代过程中 A5 的一次断言错误（把 `run_stream_producers.next_seq` 期望写成了已写行数）触发了真实的 `2`/BLOCKED 路径，说明该分支有效；最终三次完整运行均为 `0`。

---

## 2. 缺陷复现（否决步骤的第一项证据）

### 2.1 默认 gateway 的顺序重复

配置：`HarnessGatewayConfig` 的 `slot_lookup/slot_store/replay_result` 全为 `None`（gate 断言 `config.slot_lookup is None and config.slot_store is None and config.replay_result is None`）。同一个 `GatewayDispatch`（同 `effect_id`、`attempt=1`、`fence=1`、同 `binding_digest`、同 `harness_attempt_id`）连续 `send` 两次；`G5Invoker(commit=False)`，每次 `send` 后由审计脚本显式 `commit()`。

| 证据 | 值 |
|---|---|
| `invoker.calls` | **2** |
| 两次 public result `disposition` | `ok` / `ok` |
| 两次 `step_execution_id` | `4c6e5c88-c3af-4273-8c9e-5410c7e91a20` / `7a7e996e-c2e3-4343-bbc6-7cb7ccdfb6e5`（不同） |
| `step_receipts` 行数 | 1 → 2 → 3（每次 send +1，全部 `outcome=ok`） |
| 两次 `ExecutionResult.disposition` | `responded_ok` / `responded_ok` |
| request bytes `sha256` | `e3ec0a494343cbc262f55b0d9495bdba30061f71a816cabf5fcb49339e09917f`（两次完全相同） |

结论：默认路径没有任何 admission/幂等检查，**同一授权身份被执行了两次真实 G5**，且两次都被 gateway 判定为成功。这与 `v29/tests/test_harness_negative.py:409-451` 的 `NOT_IMPLEMENTED` 观察一致，只是本次是在真实 PG + 真实 `execute_step` 上取得 receipt 级证据。

### 2.2 两进程并发同一 claim

两个独立进程（`multiprocessing` spawn；各自 `ScratchCluster.connect(login=<runtime login>)`；`multiprocessing.Barrier(2)` 同步，禁止 sleep），同一 claim token / 同一 dispatch。

| 证据 | 值 |
|---|---|
| barrier 释放时间跨度 | `0.029 ms`（两进程 `started` 差） |
| 每进程 `invoker.calls` | 1 / 1，合计 **2** |
| 每进程 step id | `4985c68e-e4e9-4b2a-8183-0b0902e531ff` / `62e6881c-5d78-4fd5-ab49-8fbbb310add6`（不同） |
| 每进程 `ExecutionResult` | `responded_ok` / `responded_ok` |
| `step_receipts` | 3 → 5（+2，均为 `ok`） |
| 单次 execute 耗时 | 50.509 ms / 51.066 ms |
| commit 返回时间 | 333941.715441 / 333941.715862 → **winner pid 23971**（最早 commit） |
| 重复性（另一轮完整运行） | barrier 跨度 `0.197 ms`，`execute_calls=2`，receipt 3 → 5，winner pid 17833，两条 step id 不同（`e655e1d3…`/`94135772…`） |
| 提交后各自可见 receipt 数 | 均为 5（两次 commit 相差远小于 0.1 ms，READ COMMITTED 计数无法区分；winner 以 commit 时间判定，计数用于交叉核对） |

结论：G5 侧没有 dedupe，两个并发调用者都进入 `execute_step`；即使把 `execute_calls` 与 receipt 交叉核对也无法区分“谁执行了哪一次”。这正是 R1 要求在 G5 之前完成准入的原因。

---

## 3. A1–A9 逐项审计

**统一观测口径：** 所有 append/settle 都由 `v29_runtime` 登录（随机 `v29c_*` login，单一直连 membership）执行；计数在 `v29_bootstrap` 连接上读取；事务状态用 `psycopg2.connection.info.transaction_status`（`IDLE/INTRANS/INERROR`）；失败时记录 SQLSTATE。

### A1 `harness_event_append(prepared)` 以 `v29_runtime` 可提交 — **PASS**

| 项 | 值 |
|---|---|
| 命令 | `SELECT v29_cordis.harness_event_append(%s::bytea)`（canonical JSON prepared） |
| 退出码 / case | 0 |
| login | `v29c_d06d03a6675843e09243`（`v29_runtime`） |
| disposition | `committed`，`entity_seq=1`，`global_seq=21` |
| 计数 | `harness_attempt` events = 1；`run_stream_entries`（producer `harness:<attempt>`）= 1 |
| 事务状态 | `IDLE`（函数返回后独立 commit） |
| 失败 SQLSTATE | 无 |

证据：prepared 写入成功，且 run-scoped 事件在同一调用内投影了 1 条 stream entry。`harness_event_append` 的 `SECURITY DEFINER` + `GRANT EXECUTE ... TO v29_runtime` 有效（`v29/cordis/schema_v4_harness.sql:842-845`）。

### A2 重复 prepared → `replay`；不同 `request_digest` → `conflict` — **PASS**

| 项 | 值 |
|---|---|
| 命令 | 同 A1 两次：同 payload；再把 `request_digest` 改为 `d…d` 后第三次 |
| disposition | `replay`（`entity_seq=1`，`reason=NULL`）；`conflict`（`reason=event_conflict`） |
| 计数 | 三次调用后 events 仍 = 1 |
| 事务状态 | `IDLE` |
| 失败 SQLSTATE | 无 |

证据：exact replay 不消耗 allocator、不新增 event；同 slot 不同 canonical payload 返回 `conflict/event_conflict`，没有写入。

### A3 `harness_attempt_fold` 区分四种状态 — **PASS**

| attempt | events | `execution_state` | `outcome` | `last_entity_seq` |
|---|---|---|---|---|
| prepared-only | 1 | `prepared` | `null` | 1 |
| dispatched-only | 2 | `dispatched` | `null` | 2 |
| settled | 3 | `completed` | `succeeded` | 3 |
| unknown | 3 | `unknown` | `unknown` | 3 |

命令：`SELECT v29_cordis.harness_attempt_fold(%s::uuid)`；四次查询，`operation` 均为 `dispatch`，`cleanup_result=not_applicable`。login 同上；失败 SQLSTATE 无。fold 返回 jsonb（本机驱动返回 dict），脚本已做双形态解码。

### A4 `execute_step` 在调用方事务内可 rollback — **PASS**

| 项 | 值 |
|---|---|
| 命令 | 真实 `SELECT pgagent_wasm.execute_step(%s)`（`G5Invoker(commit=False)`）→ `connection.rollback()` |
| 事务状态 | `INTRANS`（execute 后）→ `IDLE`（rollback 后） |
| `step_receipts` | 5 → 5（未提交行在 bootstrap 连接不可见：`uncommitted_visible=5`；rollback 后仍 5） |
| 真实 step id（响应文档） | `17c0bcfb-ebf4-40ec-b4ca-e3f8de236d68` |
| 失败 SQLSTATE | 无 |

结论：`execute_step` 没有自治事务/隐式 commit，receipt 随调用方 rollback 消失，满足 T2 的原子性前提（`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:253-301` 只调用 `_execute_step_native`，未见独立提交）。

### A5 T2 单连接 / 单事务 / 一次 commit — **PASS（带 A5-P 前提）**

真实场景：G2 run 中一个**真实 claimed tool_call effect**（`status=claimed, attempt=1, fence=1`），T1 先单独提交 prepared，T2 在**同一个 `v29_runtime` 连接、同一个事务**内按序执行：

`harness_event_append(dispatched, expected_seq=1)` → `execute_step`（真实）→ decode/validate response → `harness_episode_snapshot_cas`（revision 1→2）→ `advance_v2(success)` → `harness_event_append(settled, expected_seq=2)` → **一次 `commit()`**。

| 项 | 值 |
|---|---|
| commit 次数 | **1**（脚本计数 `commits=1`；异常路径 0） |
| `step_receipts` | +1（真实 receipt） |
| `advance_v2` | `disposition=committed`，`emitted=[29b38beb-…]` |
| effect | `status=succeeded`，`settled=true`，`outcome_digest=e864f439…`，`claim_owner=NULL` |
| 事件 | `harness.prepared / harness.dispatched / harness.settled`，`entity_seq=[1,2,3]` |
| stream | `run_stream_entries` +2（prepared 已 1，最终 3）；`run_stream_producers.next_seq=4` |
| 事务状态 | commit 后 `IDLE` |
| T2 内真实 step id | `a5668025-5d8c-4c44-ad21-ebbf7db7dd58` |
| `output_digest` / `response_digest` | `da822b12…` / `38b56a83…` |
| 失败 SQLSTATE | 无 |

**A5-P（强制 provisioning 前提，非 migration）：** 基线实测 `v29_runtime` 调用 `execute_step` 返回 **SQLSTATE 42501**（`has_function_privilege=false`）；而 `execute_step` 的 EXECUTE 只授予 `v29_wasm_executor`（`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:299-301`）。把 `v29_wasm_executor` 角色授予 `v29_runtime` **不可行**：`v29_cordis.role_family()` 会因固定组出现 membership 而整体返回 NULL，`role_allowed()` 又要求 login 恰好一个直连 membership（`v29/cordis/schema_v2.sql:136-157,162-181`）。因此单连接 T2 的最小可行前提是**函数级 additive ACL**：

```sql
GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime;
```

实测该 GRANT 之后：`membership_count=1`、`role_family()='v29'`、`role_allowed(claim/success)=true`、`has_function_privilege(execute_step)=true`，A5 通过。该 GRANT 不新增 migration、不改冻结 SQL 文件、不新增 role/表/函数，但**扩大了 G5 入口可被谁调用**，属于 authority provisioning 决策，R1-02 必须显式接受并写入 composition 文档/部署说明。若拒绝该前提，则 T2 的“单连接”目标在现有权限模型下不可达（S04 类的 BLOCKED）。

### A6 A5 各阶段注入异常并 rollback — **PASS**

5 个阶段各自在一个新事务中执行到指定阶段后抛异常并 `rollback()`；每次都复用同一个 claimed tool effect 与同一个 prepared attempt：

| 注入点 | 已提交的阶段 | rollback | 残留 events | 残留 stream | 残留 receipts | effect |
|---|---|---|---|---|---|---|
| after dispatched | dispatched | yes | 1（仅 prepared） | 1 | 5 | `claimed` |
| after execute | dispatched + `execute_step` | yes | 1 | 1 | 5 | `claimed` |
| CAS conflict | dispatched + execute | yes | 1 | 1 | 5 | `claimed` |
| after advance_v2 | dispatched + execute + CAS + advance | yes | 1 | 1 | 5 | `claimed` |
| after terminal | … + settled | yes | 1 | 1 | 5 | `claimed` |

结论：receipt / settlement / terminal event / stream entry 都随 T2 rollback 消失，prepared 保留（`events=1`、`stream=1`、effect 仍 `claimed`）。CAS 冲突点用真实 `conflict/revision_conflict` 触发，不做“成功但错误 state”的提交。

### A7 `harness_episode_snapshot_cas` 同事务可调用、冲突整体 rollback — **PASS**

| 步骤 | 结果 |
|---|---|
| 事务 1：`compare_and_set(expected_revision=0)` | `ok`，`revision=1`，`state_digest=79cff0a8…`，commit 后行存在（10 bytes） |
| 事务 2：先 `harness_event_append(prepared)`（`committed`），再 `compare_and_set(expected_revision=0)` | `conflict` / `revision_conflict`，`revision=1`；整体 `rollback()` |
| rollback 后 | snapshot revision 仍 1（未被覆盖）；attempt events=0；stream=0 |
| 事务状态 | `IDLE`；失败 SQLSTATE 无（业务 disposition=conflict） |

结论：CAS 是普通事务内函数（`v29/cordis/schema_v5_episode.sql:48-227`），可以在 T2 内与事件/G5 同事务组合；冲突可整笔 rollback，不会留下半份事件或 stream。

### A8 `advance_v2` 与 `harness_event_append` 的 `pg_advisory_xact_lock(24,1)` 嵌套 — **PASS**

| 证据 | 值 |
|---|---|
| 同事务嵌套 | prepared（`committed`，1.398 ms）→ dispatched（`committed`，0.936 ms）→ commit；无 40P01/55P03 |
| 两连接串行化 | holder 先取 `(24,1)`；waiter 的 `harness_event_append` 在 `lock_timeout=750ms` 下返回 **SQLSTATE 55P03**，事务状态 `INERROR` |
| holder rollback 后重试 | waiter 重新 append → `committed`，自身 commit |
| 死锁 | 从未出现 `40P01` |

结论：两个函数都在行锁前取同一个 transaction-scoped advisory lock（`schema_v2.sql:278`、`schema_v4_harness.sql:492`），同一事务内可重入/嵌套；跨事务表现为阻塞等待而非自死锁。注意这是**全局** `(24,1)`，T2 会把它持有到 commit，closeout 必须披露吞吐影响（A5 的 dispatch→settle 窗口 ≈ 50–100 ms 量级，本轮 execute 约 50 ms）。

### A9 `v29_runtime` 可读 `effects.outcome/outcome_digest`，terminal `output_digest` 可绑定 — **PASS（带口径说明）**

| 项 | 值 |
|---|---|
| 读取 | `SELECT status, outcome, outcome_digest FROM v29_cordis.effects` as `v29_runtime` → `succeeded` |
| `outcome.body.result` | `{"status":"ok","output":{"value":1},"usage":null}` |
| canonical 往返 | `canonical_json_bytes(outcome.body.result) == 真实 guest output bytes` → `True` |
| terminal `output_digest` | `da822b12…` |
| 由 outcome 重算的 `output_digest` | `da822b12…`（相等） |
| `effects.outcome_digest` | `e864f439…`；由 `canonical_json(outcome)` 重算 `e864f439…`（相等） |

**口径说明（对计划 D5 的修正）：** `effects.outcome` 并不含 `output`（base64 原始字节）字段；它是 `p_outcome - receipt_key`，即 `{v,class,claim,body}`，业务结果在 `body.result`（`v29/cordis/schema_v2.sql:6314-6317`）。因此：

* 对冻结 S1 tool 契约（output 必须是 canonical JSON object，HC §5 裁决），`body.result` 可无损重编码为 guest output bytes，`output_digest` 可以按 D5 的方式绑定；本轮就是这样 PASS 的。
* 若 guest output 不是 canonical JSON，或业务 decoder 与 bytes 不可逆，则 `hp.output_digest` 无法从 `effects.outcome` 重算 → 必须返回 `replay_unavailable`（计划 assumption 4 的 fallback），不得合成。
* 更强的绑定建议（R1-02）：terminal event 的 `receipt_digest` 直接写 `effects.outcome_digest`（本轮 A5 已经这样构造并通过 validator），这样即使 output 不可逆，事件也与 authority outcome 有密码学绑定。

---

## 4. 对 R1-01/R1-02 的直接影响（修正与缺口）

| ID | 发现 | 影响 | 最小修正（不新增 migration） |
|---|---|---|---|
| A5-P | `v29_runtime` 无 `execute_step` EXECUTE；`v29_wasm_executor` 无法与 Cordis family 合并（`role_family()`/`role_allowed()` 约束） | T2 的“单连接”在现有 grant 集下不可达 | `GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime`（additive ACL，部署/scratch 层；需 R1-02 明确接受） |
| F2 | `G5Invoker.invoke` 只返回 guest output bytes，丢弃 public result 里的 `step_execution_id`；而 `step_receipts` 对 `v29_runtime` 无 SELECT（`schema_v2_executor.sql:196-197`） | 设计 §8.5 要求“有真实 receipt 时必须保存 `step_execution_id`”；T2 无法从现有 API 取得它 | R1-02 扩展 `G5Invoker`（返回/暴露 parsed public document，或新增 `invoke_document`）；不是 SQL 变更。本轮证据用 `RecordingG5Invoker` 覆写 `_parse_public_result` 取到该字段，证明该值在响应里存在 |
| F3 | `effects.outcome` 不含原始 output bytes（见 A9 口径） | D5 的 `output_digest` 重算只在 canonical JSON 业务输出下成立 | R1-02 采用 `receipt_digest = effects.outcome_digest` 绑定，并把非 canonical output 映射为 `replay_unavailable`；不新增列 |
| F4 | `run_stream_state` 没有生产 writer（`v29/cordis/*.sql` 无 `INSERT INTO v29_cordis.run_stream_state`；现有 gate 都是 fixture 插入） | T2 的 terminal event 若带 `run_id`，`run_stream_project_entry` 会因 `stream_state_missing` 失败并让整个 T2 rollback | R1-02/R1-03 必须显式规定：run-scoped attempt 的 stream state 由 G8-S/既有 run 生命周期提供；本轮按既有 harness gate 的做法在 fixture 中插入，未修改生产代码 |
| F5 | 默认 `send` 的两次执行都被判 `responded_ok`，`slot_store` 不做任何跨进程去重 | 正是 R1 要修的缺陷；R1-02 的 fail-closed 必须让第二次返回 `withheld` 且 `execute_calls=1` | 计划 D7 已覆盖 |
| F6 | 全局 `(24,1)` 在 T2 内被持有到 commit | 吞吐风险 | closeout 披露；R1 不改 SQL |

---

## 5. 验收命令

```
$ uv run --frozen python v29/tests/test_harness_dispatch_repro.py
[PREREQUISITE] A5-P: v29_runtime cannot execute execute_step (42501); amendment=GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime
[PASS] A1 ... [PASS] A9
[pass] v29 g5h r1-00 transaction audit; cases=30; a1-a9={'A1': 'PASS', ..., 'A9': 'PASS'}; evidence=v29/.scratch/r1-00/run-20261227T081405Z-1329fd0f
exit=0

$ uv run --frozen python v29/tests/test_harness_negative.py
[not_implemented] gateway-level duplicate dispatch idempotency: NOT_IMPLEMENTED; same attempt/seq re-invokes G5 (owner H2a-05); ...
[passed] v29 g5h h2a negative unit; cases=118; not_implemented=1
exit=0

$ uv run --frozen python -m v29.migrations accept --profile g5h
g5h_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21 probe=22 cleanup=pass started=2026-12-27T08:13:14Z
exit=0
```

`test_harness_negative.py` 的 `not_implemented=1` 是缺陷基线的既有记录（`v29/tests/test_harness_negative.py:446-451`），本审计不修改它；R1-02 完成后它应改为“第二次 `send` 为 withheld、`invoker.calls == 1`”并删除该条目。

---

## 6. 证据与可复现性

* 四次完整运行（计数一致；文首 sha256 对应主证据这一轮的脚本字节）：
  * `v29/.scratch/r1-00/run-20261227T081405Z-1329fd0f/`（主证据，与提交的脚本字节完全对应；sequential step ids `4c6e5c88-…`/`7a7e996e-…`）
  * `v29/.scratch/r1-00/run-20261227T081059Z-c7eedfe7/`（同逻辑、早一版脚本字节；计数一致）
  * `v29/.scratch/r1-00/run-20261227T080952Z-fbab9386/`（重复性；sequential step ids `e655e1d3-…`/`94135772-…`；计数完全一致）
  * `v29/.scratch/r1-00/run-20261227T080620Z-12493a8b/`（更早一轮，计数一致）
  * 主证据的 step id / pid / digest 均取自 `run-20261227T081405Z-1329fd0f`；其余两轮只用于重复性，数值不混用
* raw JSON 含 `defect`、`audit`、`records`、`extra.world`
* 机器摘要：同目录 `summary.txt`
* 宿主库 / component / cwasm digest、scratch database 名、`run_id`、`episode_id`、`attempt_id`、`tool_effect_id` 都在 `evidence.json.extra.world`
* 所有 scratch cluster 位于 `v29/.scratch/r1-00/pg/**`（ignored），cleanup proof 在脚本内校验；本轮 `cluster.destroy()` 后 cleanup proof 通过
* 不包含 key、Authorization、prompt/content/reasoning、DSN 或密码

## 7. Verdict

**PASS / GO**：T1/T2 所需的 9 个现有原语全部可用，默认重复执行缺陷在真实 PG + 真实 G5 上复现（顺序 2 次、并发 2 次、两次 step id 不同）。**但 R1-02 开工前必须先裁决 A5-P 的 additive 函数授权**；若拒绝，则 T2“单连接/单事务”目标不可达，应回到 BLOCKED 而不是改用第二连接或 fake。F2/F3/F4 是 R1-02 必须写入实现与文档的设计修正，均不需要 migration。

## 8. R1-02 前置裁决（2026-12-27，lead）

**A5-P 接受为 R1-02 的 provisioning 前提**，但仅限以下边界：

1. `GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime;` 只作为 scratch/deployment ACL 前提应用，不写入冻结 SQL、不新增 migration、不新增 role/表/函数。
2. R1-02 必须在 composition 文档和部署说明中写出该 grant；若运行时 principal 没有该权限，T2 必须 fail closed（S04），不得改用第二连接、slot hook 或 fake。
3. 该 grant 扩大 G5 入口的 principal 范围，理由仅是 T2 需要在同一 `v29_runtime` 连接内完成 claim → execute → settle；G5 自身的 admission/approval/build/attestation/association 校验不得因该 grant 放宽。
4. F2（`G5Invoker` 不暴露 `step_execution_id`）、F3（`effects.outcome` 不含原始 output bytes）、F4（`run_stream_state` 无生产 writer）由 R1-02 在实现与文档中显式处理；F3 的 fallback 是 `replay_unavailable`，不得合成响应。
5. 本裁决不关闭 D-G5H-06 / D-G5H-14，也不表示 §13.4 写域已正式授权；R1-04 仍须保留这些 open 状态。
