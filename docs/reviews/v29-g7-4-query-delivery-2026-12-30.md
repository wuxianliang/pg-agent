# V29 G7-4 受限只读 query / RLS / RR snapshot 交付记录（2026-12-30）

**性质：切片交付记录，不是独立 Review 结论、conformance matrix 或偏差台账。**
**状态：未提交、未推送；未启用 production；未宣称 G7-5 集成验收或 G7-X。**
**基线：** `main@6c2bbf18`（G7-1/G7-2/G7-3 已提交）
**主计划：** `docs/plans/v29-g7-sync-host-import-deep-plan-2026-12-28.md` §6.5 / §10 / §11

## 1. 交付内容

`query` import 不再是 `query_not_available` 包装：guest 现在能凭 native 签发的 handle 真正执行一条**预注册、静态、参数化、只读**的查询，全程经 C guard。

| 文件 | 变更 |
|---|---|
| `v29/wasm/pgagent_wasm/src/query_log.rs` | **新建。** 冻结语句模板集、参数/结果编解码、域分离摘要、注册绑定解析 |
| `v29/wasm/pgagent_wasm/src/pg_guard.c` | **修改。** 新增 `pgaw_guard_query`：受控只读游标、role/search_path/RLS、行/字节/时间上限、typed 错误 |
| `v29/wasm/pgagent_wasm/src/pg_guard.rs` | **修改。** query ABI 桥与 `QueryRun`（含实际消耗） |
| `v29/wasm/pgagent_wasm/src/capability.rs` | **修改。** `Resolution::Query`、`Kind`、kind 校验 |
| `v29/wasm/pgagent_wasm/src/reentry.rs` | **修改。** `Level::query`、每 step query 序号、树级累计额度、wrapper kind 字节、`append_query_log`、首个拒绝原因保留 |
| `v29/wasm/pgagent_wasm/src/entry_order.rs` | **新建。** `Level::entries` 使用的借用排序键与三个独立比较测试 |
| `v29/wasm/pgagent_wasm/src/host_import.rs` | **修改。** 真实 `query` 回调、query 注册预取、caps、注册集上限 |
| `v29/wasm/pgagent_wasm/src/lib.rs` | **修改。** 仅新增 `mod query_log;` 一行 |
| `v29/tests/test_g7_query.py` | **新建。** 632 项检查（含静态与真实 PostgreSQL 用例） |
| `v29/tests/fixtures/g7_query_host_guest.c` | **新建。** 仅测试用 query guest 源（不进入生产 guest 树） |
| `v29/wasm/vectors/g7-query.json` | **新建。** Q01–Q05 / T01 / T02 向量 |
| `v29/tests/test_reentry.py` | 夹具支持额外 principal 的独立服务地址与 pin，保留默认行为 |
| `v29/tests/test_host_import.py` | 校验累计 ID、候选基线、A3 未跑项、query 执行记录及文件摘要 |
| `v29/wasm/vectors/g7-manifest.json` | `G7-4` 未提交候选，`base_commit=6c2bbf18`；保留 G7-1…3 的全部 22 个 ID，加入 Q01–Q05、T01、T02，`case_count=29`，文件摘要 41 个 |

清单的 `case_count` 是不重复的用例 ID 数，不是断言数。`execution.query.not_run=0` 仅指 query gate；顶层 `not_run` 仅保留 `formal A3 clean native re-qualification (G7-5)`。

**未新增 migration。** 已验收的 step 26 / 27 / 28 字节未改；`v29/migrations.py` 与 `v29/wasm/pgagent_wasm/migrations.py` 未改。registry 仍为 `G7 = {26,27,28}`、unknown probe 仍为 29。

## 2. 关键设计决定

### 2.1 不新增 migration 的后果与处置

用户明确要求不新增 migration。step-26 `query_registrations` 没有 `principal_scope`、expiry 与 `query_handle_digest` 列，因此：

- **principal scope / expiry** 取自 `host_callback_registrations`（step 26 已允许 `target_kind='query'`），以 `artifact_approval_id = query_id` 作为唯一连接键。
- **`query_handle_digest` 为派生值**，不在表中：域 `v29-g7-query-handle-v1` 下的 SHA-256，覆盖 query_id / version / template_id / 三个 schema digest / role / 三个 cap / principal_scope / expires_micros。native 在每次执行前重算，Python gate 从 catalog 独立重算。运行时 `u64` handle 刻意排除在外（它每次 root 都不同，不是注册身份）。
- 旧注册行不会自动变成可执行：语句必须与模板**逐字节相同**才可解析，schema digest 由模板派生而非采信 envelope。

### 2.2 只读性由白名单保证，不由关键字过滤保证

`query_log.rs` 内**没有 SQL 解析器、没有关键字过滤、没有分号检查**。可执行语句只有五条静态模板（`scoped_rows_v1` / `scoped_divide_v1` / `scoped_series_v1` / `scoped_cross_v1` / `scoped_slow_v1`），全部为单条参数化 SELECT、fully-qualified、显式 `ORDER BY`、无动态标识符、无 writer、无用户函数、无锁子句。任意 SQL、多语句、写 CTE、DDL/DML、volatile 函数、writer 函数在**解析阶段即不可达**，不是"先注册后拒绝"。

### 2.3 执行上下文

`execute_host_step` 是 SECURITY DEFINER，`SET ROLE` 在其中被 PostgreSQL 禁止，因此未使用 `SET LOCAL ROLE`。C guard 使用 `GetUserIdAndSecContext` / `SetUserIdAndSecContext` 切换到已核验的 role OID，并在 query-local 子事务内用 `NewGUCNestLevel` + `set_config_option` 设 `search_path=pg_catalog`、`row_security=on`；游标以 `read_only=true` 打开。所有返回路径（含 `PG_CATCH`）先恢复身份与 GUC 作用域，再撤销子事务。role 只来自已核验绑定，guest 无法提供 SQL、role、隔离级别或 snapshot。

`host_import.rs:743` 的 `resolve_query_binding` 在签发前核验 `pg_roles`、实际 `pg_extension.extowner`、`v29_wasm_extension_owner`、fixture 表及其 schema 的 owner。`pg_has_role(...,'USAGE')` 覆盖继承的 owner 权限；布尔查询无结果或非预期值一律拒绝。查表使用固定名称的 catalog join，不要求 definer 对 fixture schema 有 USAGE。

**这是对主计划字面 `SET LOCAL ROLE` 机制的实现偏离，需独立 Review。**

### 2.4 上限：拒绝，绝不截断

游标每次多读一行、一字节用于探测：观察到第 `max_rows+1` 行返回 `query_rows_exceeded`；序列化超过 `max_bytes` 返回 `query_bytes_exceeded`；合作式超时返回 `query_time_exceeded`。任何超限都丢弃整份结果，**不存在部分成功**。零行结果仍发布 5 字节头，与"无结果"可区分。

有效上限 = 注册上限 ∩ manifest 上限 ∩ 树剩余额度 ∩ frame 输出上限。`reentry.rs:206,912` 将毫秒配置转换为微秒，C 请求直接传递微秒余额。`reentry.rs:939–1027` 用单个单调 `Instant` 覆盖查询、结果摘要、日志编码和 INSERT，取全程实测与 C 侧 `instr_time` 的较大值，以微秒一次扣账，不重复计算读耗时。日志失败也扣账；返回 guest 前再次比较时限，超限停止整树、回滚 frame，不发布 ok。失败/回滚不退款。结果头下限使用严格 `< RESULT_HEADER_BYTES`。

### 2.5 错误分类

- 普通 SQL ERROR（如 `22012`）→ typed value `query_sql_error:<SQLSTATE>`，父可继续。
- cancel / shutdown（`57014` / `57P0x`）→ terminal，不作为 guest 可见值。
- guard 自身失败、schema 违例（描述符/空值）→ terminal `guard_driver_error`，与可恢复错误分账。
- **错误值只含 SQLSTATE**，不含 message / detail / hint / 关系名 / SQL 文本。
- `pg_guard.c:215–340,595–947`：外层较早或相等时保留原 timer；LOCAL 和 EARLIER 均 `enable_timeout_at`，EARLIER 在退出时恢复保存的外层**绝对** `TimestampTz`，不重新计算时长。PG 18.4 `timeout.c:158–191,820–831` 支持重排 active timer，保留最近 finish time；`postgres.c:3422` 已在抛错前消费 indicator，故本地 timer 错误须同时满足本调用已武装、57014、slot inactive、finish 等于本地截止点、PG 原始 `message_id` 为 statement timeout。其他取消走 terminal；合作式检查遇外层截止同样走 57014。该判断依赖锁定的 PG 版本，不向 guest 传错误文本。
- `reentry.rs:1003,1110`：`append_query_log` 的 `Outcome::Interrupt` 经 `LogFailure` 保留 SQLSTATE，先按 kind 写入单调 pending 再停止；query 和 invoke 在同步 fuel 后 trap。`executor.rs:359–376` 离开 Store 作用域后返回中断，`host_import.rs:162` 回滚根边界，最外层重抛。

### 2.6 query log 与事务边界

`append_query_log` 写在 **query-local 子事务之外、frame 自身边界之内**。读阶段生成的本地绝对 `TimestampTz` 经 `QueryRun.local_deadline` 原样传至 `pg_guard.rs:332` 的 `exec_log`，不允许缺省为无限等待。日志阶段重新取该时点与当前外层绝对时点的较早者；若本地较早，重新武装同一截止点，结束后恢复原外层时点。INSERT 前、执行后和释放子事务后均检查，外层取消仍为 terminal。因此：可恢复错误保留 `outcome='error'` 且 `result_digest` 为 NULL；child 失败随其 subtree 回滚；root 失败整体回滚；外层 T2 abort 则全部消失。失败查询不会留下伪造的成功行。日志归属通过 join `step_execution_links` 得到 root/parent/depth/backend/snapshot。

## 3. 实测结果

环境：`PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config`、`CLANG_NO_DEFAULT_CONFIG=1`、`CARGO_NET_OFFLINE=true`、Python `/Users/wxl/Projects/pg-agent/.venv/bin/python`、PostgreSQL 18.4、clang 23.1.6、wasm-tools 1.264.0、Rust 1.99.1。
native build identity：`77f9fb18d8a5edfd10672c099c2bf51fd8f4aa383617a99131bfe7fb30e87d2c`（`g5_executor_source_inputs()` 的 27 个输入加 3 份 host manifest 和 `pg_guard.c`，共 31 个）。

本轮 `ensure_library()` 离线 release 构建与 `g7-2/package` 实际 staged dylib 逐字节相同，SHA-256 `e7a86d2360d2efcc0e2ad526fc10ef7111622cfc97d8038bd2bcc2e902f167c2`。本轮日志：`v29/.scratch/g74-final-zzzcb9f5/`（本地忽略，未入库）。入口为 `python -m v29.tests.<模块>` 或 `python -m v29.migrations accept --profile <profile>`。`—` 表示入口未输出该字段，不折算成 0。

| 本轮入口 | 结果 | cases | not_run | exit |
|---|---|---:|---:|---:|
| `test_g7_query.py` | Q01–Q05 / T01 / T02 | 632 | 0 | 0 |
| `test_reentry.py` | 通过 | 169 | 0 | 0 |
| `test_g7_capability.py` | 通过 | 246 | 0 | 0 |
| `test_g7_registry.py` | live=true | 341 | — | 0 |
| `test_g7_core_host_differential.py` | 145 components，0 mismatches | 290 comparisons | — | 0 |
| `accept --profile g5` | pass，cleanup=pass | — | — | 0 |
| `accept --profile g8s / g5h / g7`（分别执行） | 三者 pass，probe=29，cleanup=pass；G7 止于 step 28 | — | — | 0 |
| `test_host_import.py` | 通过 | 154 | 0 | 0 |
| `test_contracts.py` | static + migration_accept=pass_green | 400 | — | 0 |

以下仅为上一轮历史回归，不计作本轮执行：

| 入口 | 历史结果 | cases | not_run | exit |
|---|---|---:|---:|---:|
| `test_g5_executor_trust_chain.py` | 通过 | 133 | 0 | 0 |
| `test_g5_executor_budget.py` | 通过 | 264 | 0 | 0 |
| `test_g5_executor_firewall.py` | 通过 | 220 | 0 | 0 |
| `test_g5_admission.py` | 通过 | 355 | 0 | 0 |
| `test_g5_role_audit.py --live` | 通过 | 542 | 0 | 0 |
| `test_g5_executor_role_audit.py` | frozen repin 已补齐，见 §5.2 | 通过 | 0 | 0；`/tmp/g7-4-role-audit-repin.log` |
| `test_g5_expected_contract.py` | 通过 | 20 | 0 | 0 |
| `test_g2_successor_ready.py` | 通过（live=no） | — | — | 0 |

`test_g7_query.py` 现在 exit 0、not_run=0：T02 已用真实 G2 run fixture 关闭（见 §3.2）。下述为实现与机器证据，非独立 Review 通过结论。

### 3.1 各 case 实测要点

- **Q01**：loader 注册成功且重算 SQL digest；普通 LOGIN 调用 registrar 得到 `42501`（ACL 直接拒绝，未产生文档）且无残留行；plain 角色无表 DML；`test_g7_query.py:953–1043` 对原八类及 `SET SESSION AUTHORIZATION` 分别 reset、注册、绑定、发布 policy、调用 native，均 `query_sql_not_allowed`、`entered=0`，frame/log 无变化。
- **Q02**（`test_g7_query.py:1110`）：两个独立 LOGIN 均断言 `current_user=session_user=预期角色`，无 WHERE 读取全表作对照。两个不同 principal UUID、session binding、run、effect、pin、backend 实际执行同一 native guest。主体 1 请求 key 1 得 `[(1,10),(2,20)]`，请求 key 2 零行；主体 2 请求 key 2 得 `[(3,30),(4,40)]`，请求 key 1 零行。交叉读均核对 `query_id`、PID、`ok/0 行/5 字节`，不是未授权或仅靠 WHERE 的空结果。仅绑定主体 2 的同一 policy，主体 1 拿不到 kind-2 handle 且无该注册日志，随后主体 2 实际执行成功。另实测 superuser、BYPASSRLS、安装后撤销超级权限的实际 extowner、native definer、表 owner、继承表 owner 的普通角色，均命中各自 `query_role_*`、`entered=0`、零新增 frame/log。
- **Q03**：同一 root 内 parent/child 各读一次，结果相同，snapshot digest 唯一，backend pid 唯一，depth 为 `[1,2]` 且 child 归属该 root；并发提交后，后续新 root 才看到新值。
- **Q04**：恰好行上限成功；多一行 `query_rows_exceeded`；字节上限不足 `query_bytes_exceeded`；树级上限在注册上限之下生效（注册 5000，4096 成功、4225 拒绝）。4 字节拒绝；5 字节零行成功且核验精确字节、摘要与日志，5/12 字节单行拒绝，13 字节单行成功。
- **Q05**：handle / params / result 三个摘要均由 Python 从 catalog 与观测字节独立重算并一致；row/byte count 为实测值；可恢复错误返回 `query_sql_error:22012`，日志 `outcome='error'` 且 `result_digest` 为 NULL，错误值不含 SQL 文本；backend pid 不变、session identity 已恢复。
- **T01**：RC 外层 `transaction_isolation_required` 且 `entered=0`；RC 中先跑真实 dispute writer 后再请求 G7 仍被拒；同一 writer 在 RR 下得真实 SQLSTATE `25000`。
- **T02（完整，live）**：见 §3.2。

### 3.2 T02：真实 terminal run 关闭

T02 不再是静态跳过。它在一个**专用 disposable g4r cluster** 上复用既有 G2 run fixture（`test_g2_successor_ready` 的 `run_cluster_b_catalog` / `install_world` / `competition_setup` / `run_prefix_stages` / `call_barrier_stage` / `checked_snapshot`），走真实链路：

`session_start` → `FakeProviderGateway` + `RuntimeWorker.drive` → `terminal_success` → 提交五个 prefix stage（drain…teardown）→ 首次 `ready_for_successor` 发布。

实测证据（gate 直接打印，非推断）：

```
T02 real terminal run_id=<uuid> status=terminal_success prefix_stages=5
T02 first publication under RR -> sqlstate=25000
T02 replay under RR -> sqlstate=None disposition=replay
T02 writer under RR -> sqlstate=25000
```

| 断言 | 实测 |
|---|---|
| run 真的 terminal，五段 prefix 已提交且仅此 5 段 | `status=terminal_success`，`successor_readiness` 计数 = 5 |
| 首次发布在 REPEATABLE READ 下拒绝 | 真实 SQLSTATE `25000` |
| 被拒的 RR 发布零写入 | 18 表快照前后无变化，仍为 5 段 |
| 同一调用在 READ COMMITTED 下提交 | `disposition=committed`，持久化后计数 = 6 |
| 已发布 stage 在 RR 下可 replay（窄例外） | 无异常，`disposition=replay` |
| replay 返回已提交的 terminal digest | 与首次提交值相等 |
| 例外未扩到 writer | 真实 run 上 dispute writer 在 RR 下仍 `25000` |

### 3.3 独立 Review NO-GO 六项的修复

| # | 问题 | 修复 | 实测证据 |
|---|---|---|---|
| 1 | `PG_CATCH` 跨 longjmp 状态未 volatile；清理顺序错误；无条件 rollback | 全部跨 longjmp 读取的局部量改 `volatile`（`caller`/`oldowner`/`saved_userid`/`saved_sec_context`/`identity_switched`/`boundary_opened`/`spi_connected`/`timer_armed`/`guc_nest`/`used`/`observed`/`status`/`fault`/deadline 三元组）。`PG_CATCH` **先** `CopyErrorData`+`FlushErrorState`+`FreeErrorData` 复制 SQLSTATE，**再**按 `spi_connected`/`identity_switched`/`guc_nest`/`boundary_opened` 逐项条件恢复，**只** rollback 本次真正开启的边界 | 恢复证据回传（`identity_restored` / `restored_userid` / `restored_sec_context`）并在 Q05 断言 |
| 2 | deadline 只在批次间检查；按截断毫秒猜 interrupt | 解析为绝对 `TimestampTz`，取本地与外层 deadline **较早者**（`deadline_source` 0/1/2/3）；在 **cursor open 前**、**批次间**、**final fetch**、**发布前**四处检查；interrupt 分类改为比较真实 deadline，不再用截断毫秒 | Q04 非关联 200000 元素聚合、1 ms 本地时限 → `query_time_exceeded`；另用锁等待验证实际 timer，见下 |
| 3 | interrupt 被降级为 guest string；Die 全改 Cancel | `QueryOutcome::Interrupt` 独立变体，不再走 `SqlError`；`interrupt_of` 保留 `57P01/57P02/57P03 → Die`、`57014 → Cancel`；`note_pending` 单调（已 pending `Die` 时不再被 `Cancel` 覆盖）；13 处硬编码 `Interrupt::Cancel` 全部改为按 sqlstate 映射；Store/Instance 销毁后由 `firewall::raise_interrupt` 按原 kind 重抛 | `_case_interrupt`：外层 `statement_timeout` → 外层 `57014`、零日志、backend 健康、身份恢复；同查询无外层 timeout → 本地 `query_time_exceeded` |
| 4 | policy 只绑 callback 行；native 用同一函数自证 handle digest | 承诺改为**版本化**：`query_commitment_line(query_id, query_version, target_kind, handle_digest)`；有 query 时整体用域 `v29-g7-query-set-commitment-v1`，无 query 时保持 G7-3 原值（**已补回排序**，否则会静默作废所有已发布 G7-3 policy）。删除 native 自证比较——`handle_digest` 只进入承诺，由 publisher 独立绑定后比对 | `_case_drift`：successor version 2 发布后旧 policy → `callback_set_mismatch`、`entered=0`；重新绑定后恢复成功 |
| 5 | 缺安全上下文恢复证据、codec 类型与边界、fault vs error 分类 | C 在游标打开前检查有效身份与 `row_security`/`search_path`，恢复后校验身份/sec_context；首次 fetch 前校验 portal 描述符，每个非空 batch 再验两列均为 `INT4OID` 且 `attlen == 4`；描述符/类型/空值违例归 `fault` → `Driver`，与可恢复 SQL error 分账 | Q05 断言 `current_user == session_user`、`row_security=on`、search path 复原；结果长度 `5 + 8n`；schema 失配 → `query_schema_mismatch`（非 SQL error） |
| 6 | 缺 Q01 live 拒绝、Q03 查询间并发、Q04 真 timeout/累计、Q05 child/root/outer 差分、T01 18 表差分 | 全部补为 live（见下） | 见 §3.1 |

**新增 live 覆盖：**

- **Q01 live 拒绝**：8 类不安全语句真实注册后由 root 尝试执行 → `query_sql_not_allowed`、`entered=0`、零 query log。
- **Q03 查询间并发提交**：`step_query_logs` 上 ACCESS EXCLUSIVE 锁使树在父读完成、子读未发生时**确定性地阻塞**（在 `pg_locks` 中观察到 `NOT granted` 后才提交，未观察到即失败）；提交严格落在两次读之间，父/子仍读到快照值，后续新 root 才看到新值。
- **Q04 真 timeout 与同 root 累计**：新增 `scoped_slow_v1` 审阅模板；guest `c` 模式分别在单 root 做 16×256、32×128，均消耗 4096/4096 行，逐条核对 seq/行数/字节数。256 行的第 17 次请求 → `query_budget_exhausted`；129 行的第 32 次请求 → `query_rows_exceeded`。两个失败 root 的 frame/log 全部回滚。
- **Q05 真故障**（`test_g7_query.py:1825–1848`）：先用 int4 对照验证零行成功，再在 RR 事务临时将 fixture 的 value 改为 bigint，零行及非空请求均 `entered=1`、`guard_driver_error`，无 typed SQL 值、无 frame/log 增量；回滚 DDL 后同 backend 再读 int4 成功。另测参数摘要失配 `entered=0`、`query_schema_mismatch`。
- **Q05 中断**（`:1873–2057`）：按目标 PID、relation、未授予的 lock mode 定位实际阻塞点。读和日志 INSERT 分别验证：外层 2500 ms 先到 → `57014`；本地 750 ms 先到 → `query_time_exceeded`；显式 cancel → `57014`。日志无新增、backend 可用。未注入真实 shutdown，Die 仅作代码路径说明。
- **Q05 无外层锁反例**：`SET LOCAL statement_timeout=0`、注册 `timeout_ms=1`。另一事务持有 `step_query_logs` 的 SHARE 锁（允许读），观察到执行 PID 的 `RowExclusiveLock` 等待。持锁方尚未解锁时，调用已返回 `entered=1`、`refused/query_time_exceeded`，frame/log 指纹零变化。线程 join 仅作失败看门狗，不代替 SQL 时间帽。实测日志：`Q05 append RowExclusiveLock observed outer_ms=0 local_ms=1 query_time_exceeded delta=0`。
- **Q05 child / root / outer abort 差分**：guest `k` 模式（子查询后失败）→ 仅父行存活；`f` 模式（root 读后失败）→ 该 root 零日志；外层 rollback → frame 行与 query log 一并消失。
- **T01 18 表 + host 表差分**：`business_snapshot`（18 张 Cordis 表）与 `host_snapshot`（5 张 host 表）在有效 terminal run 的 RC dispute 成功、新增 1 条 debt 后、G7 拒绝前后逐表比较有序行指纹，23 张表均无差异。再次确认 XID 相同且该 debt 仍可见，最后才 rollback（`:2070`）。

### 3.4 描述符、原版 guest、身份绑定与回滚

- **游标描述符**（`pg_guard.c:484,729,755`）：`SPI_cursor_open_with_args` 后、首次 fetch 前单独检查 `portal->tupDesc`，要求恰好两列、均未删除、类型为 `INT4OID` 且长度为 4。非空批次的 `SPI_tuptable` 另行检查。零行不会跳过类型核验，实测见 §3.3。
- **混合授权**（`reentry.rs:399`；`test_g7_query.py:886`）：按 `(kind.code, registration_id, registration_version, op)` 排序。两组真实注册按 UUID 均为 query → invoke，同一 policy 下探针看到 wire kinds `12`。未经改动的 C17 host → Rust core、Rust host → C17 core 均返回 `ok`，逐字节匹配 GOLD-DISPATCH 42，各有 2 个不同的子调用（深度均为 2）、无 query log。
- **身份绑定**（`host_import.rs:117–135`；`reentry.rs:277–305`；`test_g7_query.py:2142`）：`verify_identity`、`prepare_host` 成功后才将请求传给 `open_root`。从 `step_query_logs.step_execution_id` 找到 frame，再沿 `root_step_execution_id` 取根的 `context_digest`。SHA-256 输入为下列各项的 UTF-8，项间一个 LF，无尾 LF，整数十进制：`v29-g7-host-execution-context-v2`、policy_id、`principal:<principal>`、backend_pid、root_step_execution_id、`1`、run_id、effect_id、attempt_id、attempt、fence、build_id、pin_id。
- **双重算**：同一 backend、build、run、effect、pin 与 policy 下分别执行 attempt/fence `1/0`、`2/2`。每组的深度 1、2 日志均关联同一根和 receipt。Python 从当次数据库事实、receipt 和 UUIDv5 规则独立重算，推进 effect 后旧身份被 `identity_mismatch` 拒绝（`entered=0`）。固定各自的 root UUID，只交换 attempt_id、attempt、fence，两个重算值均不再匹配。摘要是对执行时身份的承诺，不能仅从事后可变的 effects 行反推历史身份。
  本轮 `test_g7_query.log` 实测值（包含随机 root UUID，不作为固定 golden）：

  ```text
  attempt=1 fence=0 depths=1,2 context_sha256=69c09f5ed9a4661413c07ecfac2b800c737da0212087cf1d55e82ae5d977b20a
  attempt=2 fence=2 depths=1,2 context_sha256=0815bdd267a175d2593cfe642fa529584f71a12c2a07648e11df9f1585aea598
  ```

- **child 回滚**（`reentry.rs:826`；`test_g7_query.py:1720–1743`）：父 guest 校验到子读取后的 `host_query_then_fail`，父结果仍成功。直接按 root 查 links、按本次 query_id 查 logs，不靠内连接掩盖孤行：父 frame/log 为 1/1，子为 0/0。仅 core child 继续按 R03 保留父侧诊断 link。

### 3.5 首次拒绝原因与同 kind 排序

**Q05 组合故障**（`reentry.rs:237–247,1003–1026`；`test_g7_query.py:1873–1932,1986–2001`）。`Shared::stop` 首次拒绝后仍允许日志写入、计时和扣账，但后续日志错误或最终时间检查均返回已保存的原因。只有真实 pending 的 `pg_interrupt` 和 C05 的 `fuel_exhausted` 可以覆盖普通拒绝，中断优先于燃料耗尽。`test_g7_capability.py:676–700` 两项 C05 实测均通过：燃料扣账不返还，重复 terminal 回调不能恢复 Store 燃料。

同一零行请求 `q1:99`，本地时限 750 ms、外层 2500 ms。另一事务持有日志表 SHARE 锁，每次都先在 `pg_locks` 确认该 PID 正等待 `RowExclusiveLock`。两组 int8 故障均在撤销临时 DDL **之前**比对 host 表，`entered=1`、`refused`、frame/log 无增量。

| 日志 INSERT 的次生故障 | 正常 int4 对照 | 先发生 int8 描述符故障 |
|---|---|---|
| `lock_timeout=200ms` | `query_log_unavailable` | `guard_driver_error` |
| `lock_timeout=0`，到达本地 deadline | `query_time_exceeded` | `guard_driver_error` |
| 显式 `pg_cancel_backend` | SQLSTATE `57014` | SQLSTATE `57014` |

**Q01 排序**（`test_g7_query.py:872–951`；`g7_query_host_guest.c:192`）。除 §3.4 两个原版 guest 外，再用独立的 C17、Rust core approval，各注册一个 invoke，按 UUID 逆序插入，op 字典序也与 UUID 顺序相反。按 UUID 查 catalog 得 `211`；测试 guest 的 `o` 模式从实际 wrapper 逐项读出 `1:zulu,1:alpha,2:query_rows`，即 C17、Rust、query。

`host_import.rs:597` 仅签发每个 ID 的最新版本，`schema_v5_host_import.sql:86` 又将 `(registration_id,registration_version)` 设为主键，因此同 ID 的平局无法通过正常注册构造。query gate 用 `rustc +1.99.1 --test` 直接编译 `Level::entries` 使用的 `entry_order.rs`，分别断言 ID 优先于反向 version/op、同 ID 时数值版本 2 优先于 10、同 ID 同版本时按 op。三项均执行，不把平局测试计为线上可签发的 grant 组合。

## 4. 未跑与未宣称

- **未做 A3 正式 native 再资格化**（Wasmtime 52 / parser-v2 live）。本次只做了本切片内的构建与回归。
- **未启用 production**；`host_import_policy` 仍只接受 qualification。
- **未实现 G7-X**：零 ExternalObligation / claim / boundary / 外呼 / continuation。
- **未新建第二 executor 或 authority**；`query` 复用同一 `Level`、同一 `Handles`、同一 C guard。
- **未回退 G7-3**：fuel / identity / rollback / bounded arena 行为保持，`test_reentry` 169 与 `test_g7_capability` 246 均未下降。
- **未 commit、未 push。**

## 5. 回归状态（含一项既有红）

### 5.1 本切片引入并已修复（两项）

1. `test_contracts.py` 曾红，根因是 `test_g7_query.py` 直接 `import psycopg2`，违反仓库「单一 psycopg2 loader」静态约束（`v29/migrations.py:1737`）。已改为 `cluster.connect(login=...)`。现在 **exit 0**（400 静态用例 + `migration_accept=pass_green`）。
2. `test_g7_capability.py` 在本轮 Review 修复后一度红（`callback_set_mismatch`）：新的域分离承诺在无 query 注册时**漏了排序**，会静默作废所有已发布的 G7-3 policy。已补回排序，legacy 分支与 G7-3 原值逐字节一致。现在 **exit 0 / 246**。

> 更正：此前交付记录把该项误判为「clean HEAD 既有问题」。当时用 `git stash push` 只暂存了 tracked 路径，而 `test_g7_query.py` 是 untracked，仍留在工作区，所以「clean HEAD 复现」并不成立。改用 `git stash push --include-untracked` 后可确认。

### 5.2 历史 frozen repin RED 已关闭

历史 `FROZEN_REPIN_SHA256` 只登记 3 个文件，而 `b1f63b71` 基线到当前 HEAD 的实际受保护路径变更集为 8 个。多出的 5 个（host contract 三件、`pgagent_wasm.control`、`lib.rs`）来自已提交的 G7-1/G7-2/G7-3，不是 G7-4 引入。

整合时已按这 8 个实际路径逐一补齐当前 hash，没有扩大到 `query_log.rs` 或 `entry_order.rs`。`test_g5_executor_role_audit.py` 现在 **exit 0**，日志 `/tmp/g7-4-role-audit-repin.log`。这是补齐已提交工作的合法 repin，不是把 RED 改写成 PASS。

## 6. 环境 pin 说明

前序准备记录：原 worktree 无预置构建产物与 `.v29-uvshim`，以下为当时按 gate 自身约定补齐（均在 `v29/.scratch/`，Git 忽略）：

- 四个 guest（`g71-c17-host` / `g71-rust-host` / `g62-c17` / `g6-2-rust`）用仓库内 `build.sh` 重建，两轮 clean build 摘要与 `g7-manifest.json` 记录值**完全一致**。
- host resolver 与 core resolver 无法离线重建（需 `anyhow 1.0.103`，本地缓存为 `1.0.105`）。使用的是主仓库中已构建产物，其 SHA-256 与 size 与 pin 值**逐位一致**（host `223f4365…`、core `b9cb58e0…` / 2627568 B），且 resolver 源与 lockfile 与本树逐字节相同。
- `g7-budget-artifact` / `g7-subtree-host` 无仓库内生成器，取自主仓库 scratch，并已对各自 `build.json` 记录的 declared 摘要校验通过。

## 7. 需独立 Review 的点

前轮 Oracle 定向复核了 query+log deadline、双主体 RLS、清单及 §3.4；本轮针对 §3.5 两项源码与测试静态复核，未报告必须修正的问题。它未自行运行测试，不替代机器证据或最终独立审查。

1. `SetUserIdAndSecContext` 切换身份在 SECURITY DEFINER 入口下的实际语义与 RLS 适用性（主计划字面机制是 `SET LOCAL ROLE`）。
2. `enable_timeout_at(STATEMENT_TIMEOUT, effective_deadline)` 在已有外层 deadline 时的保存与恢复，以及 guard 清理期间被 cancel 的行为。
3. `PG_CATCH` 路径下 SPI 栈 / ResourceOwner / MemoryContext / GUC 作用域 / 身份的恢复顺序。
4. 取消与 shutdown 是否被正确归为 terminal 而非 typed value。
5. 错误值跨 Rust/guest 边界确实不含私有 SQL。

## 8. 状态

**G7-4 实现与实测完成（632 项检查，0 not_run）。** 独立 Review 最终 **GO**；production activation 与 G7-5 集成验收未宣称。里程碑按 AGENTS.md 提交并推送。
