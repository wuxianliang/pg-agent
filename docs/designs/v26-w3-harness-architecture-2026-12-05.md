# v26/w3 harness 架构（spike 级）

- 日期：2026-12-05
- 范围：`v26/w3/harness/` 全部模块、`v26/w3/run_checks.py`、`v26/w3/handoff/`
- 性质：**spike-only 架构说明**，不是生产实现或生产授权
- 权威计划：`docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`

## 1. 目的与边界

本文回答三个问题，读者不需要先读全部源码：

1. `run_checks.py` 这个 gate 实际执行了什么；
2. 每条证据由哪个模块、在哪一步产生；
3. 绿灯能证明什么、不能证明什么。

**非目标**：不描述 Lane A（`v26/w3/injectors/`）和 Lane B（`v26/w3/pgrx/`）的内部实现，只描述 harness 消费的接口；不提出代码修改方案；不重跑 gate；不授权任何生产结论。

**引用约定**：正文中的 `run_checks.py:NN` 均指 `v26/w3/run_checks.py`；`matrix.py:NN` 等短名均指 `v26/w3/harness/<短名>`。模块职责表首列即文件全路径，括号内数字是该文件的行号。

授权边界常量是 `spike_only_not_production`（`v26/w3/harness/evidence.py:27`），在 iteration schema 中强制校验，在 handoff 顶层重复声明。本文所有“通过”只能读作 **spike 范围内通过**。

## 2. 系统上下文

```
Lane A injectors/ ──catalog+component──▶ harness（Lane C）
Lane B pgrx ──扩展源码──▶ InstallCache ──▶ scratch PostgreSQL 副本
                                              │  target 连接（被测）
                                              │  observer 连接（外部观察）
                                              ▼
                              W3ExecutionAdapter ──▶ iteration documents
                                              │
                                   EvidenceWriter / summary / handoff
```

- **scratch 集群**：`ScratchPostgres` 复制锁定的 PostgreSQL 18.4 安装，只开私有 Unix socket，结束后整体清理（`v26/w3/harness/pg_scratch.py:30`）。
- **两条独立连接**：target 承载被测执行，observer 只做外部查询与采样；两者 backend PID 必须不同。
- **冻结接口**：ABI `w3-pgagent-fiber-step-v1`；SQL 面为 `w3_execute_step` / `w3_debug_take_events` / `w3_debug_internal_state`（`v26/w3/harness/sql_surface.py:110-147`）。
- **工具链锁定**：`load_toolchain()` 强制 PostgreSQL 18.4 与精确 `bin_dir`，缺一即抛错（`v26/w3/harness/toolchain.py:55-105`）。

## 3. 运行生命周期

`main()` 的顺序（`v26/w3/run_checks.py:171-604`）：

1. **建 run 目录**：`new_run_id()` 后 `mkdir(exist_ok=False, mode=0o700)`；目录已存在直接 `RESULT FAIL` 返回 2（`:172-183`）。
2. **发现 Lane A catalog**：`discover_fault_catalog(W3_DIR)` 在 toolchain 加载之前执行（`:218`），结果决定后续 registry 是否注册。
3. **加载工具链并启动 scratch**：`load_toolchain()` → `ScratchPostgres.start()`（`:226-245`）。
4. **安装扩展**：`InstallCache.install_into()`，命中缓存则复用，失败只记 `infra_errors` 并继续（`:251` 起）。
5. **建立连接**：加载副本 libpq，建立 target / observer 并校验 backend PID 不同（`:272` 起）。
6. **registry 与 SQL 面**：`create_artifact_registry()` / `verify_artifact_registry()`，catalog 可用时 `register_artifact_catalog()`；observer 上 `inspect_required_functions()`（`:279-311`）。
7. **warmup**：`W3ExecutionAdapter.warmup()` 连续 3 次（`:322`），全过才进入矩阵，否则矩阵跳过、case 落到 scaffold。
8. **矩阵执行**：按 `CASE_ORDER` 循环，每类 case 把 document 收集进内存列表（`:335-413`、`:475-515`）。
9. **收尾**：`finally` 采 `S_FINAL`、关闭两条连接与集群（`:415-439`）。
10. **证据写盘**：此时才创建 `EvidenceWriter`，逐文档校验并 O_EXCL 写入（`:516`）。
11. **汇总与 handoff**：`summarize_case_documents()` → `summary.json` → `build_w7_handoff()` → 原子替换 `handoff/w3-to-w7.json`（`:552-582`）。
12. **结果行**：`RESULT PASS` / `RESULT FAIL`（`:592`）。

> 关键时序：**所有 iteration document 先在内存累积，连接全部关闭后才写盘**。中途被杀不会留下半套 iteration 文件（推断，依据 `:415-516` 的顺序）。

## 4. 模块职责

| 文件 | 职责 | 关键符号 |
|---|---|---|
| `harness/__init__.py` | Lane C 包说明，无逻辑 | — |
| `harness/toolchain.py` | 读锁文件，校验 PG 18.4 与 `bin_dir`；提供清洗过 `PG*` 的环境 | `Toolchain`、`load_toolchain`、`pg_clean_env`、`offline_env`（`26`/`55`/`107`/`119`） |
| `harness/pg_scratch.py` | 一次性 scratch 集群：复制安装、initdb、私有 socket、启停清理 | `ScratchPostgres`（`30`） |
| `harness/install_cache.py` | 按 Lane B 源摘要复用/离线构建扩展缓存，拷入 scratch | `source_digest`、`InstallCache`（`27`/`49`） |
| `harness/pq_ctypes.py` | scratch libpq 的最小 ctypes 绑定，暴露 SQLSTATE、事务状态、backend PID | `CopiedLibpq`、`QueryResult`、`LibpqConnection`（`81`/`158`/`184`） |
| `harness/fault_catalog.py` | 只读发现并校验 Lane A catalog：schema、ABI、digest、路径、字节 | `validate_catalog_document`、`discover_fault_catalog`、`CatalogDiscovery`（`97`/`172`/`41`） |
| `harness/sql_surface.py` | 冻结 registry DDL、必需函数签名、execute SQL 构造、artifact 注册 | `create_artifact_registry`、`inspect_required_functions`、`build_execute_step_sql`、`register_artifact_catalog`（`58`/`110`/`149`/`180`） |
| `harness/matrix.py` | 四态词汇、case 规格、iteration schema 校验、valid 计数、summary 聚合 | `CELL_STATES`、`PREAUTHORIZED_MISSING`、`CaseSpec`、`CASE_SPECS`、`validate_iteration_document`、`is_valid_iteration`、`summarize_case_documents`（`16`/`77`/`97`/`138`/`419`/`697`/`735`） |
| `harness/execution_adapter.py` | 执行具体故障，产出 iteration document | `W3ExecutionAdapter`（`74`；分派与 warmup `74-187`，各 case 执行方法 `188-1368`） |
| `harness/sampler.py` | 从 target 外部采 process/connection/residue/next-request | `SurvivalSampler`、`unavailable_sample`（`37`/`234`） |
| `harness/evidence.py` | schema 常量、排他写盘、事务守卫、iteration/summary/log 写入 | `AUTHORIZATION_BOUNDARY`、`write_json_new`、`EvidenceLog`、`EvidenceWriter`（`27`/`72`/`105`/`252`） |
| `harness/runner.py` | 通用迭代 runner 与 adapter 协议；**当前入口未接线** | `ExecutionAdapter`、`IterationRunner`（`19`/`53`） |
| `run_checks.py` | 权威 gate 入口：编排、矩阵、证据、summary、handoff、结果 | `main`、`build_w7_handoff`、`write_w7_handoff`（`171`/`99`/`162`） |
| `handoff/w3-to-w7.json` | 最近一次 gate 写入的 W7 交接快照 | `gate_result`、`supported_spike_invariants` |

## 5. 调用链

### 5.1 启动与初始化

`main()` → `discover_fault_catalog()` → `load_toolchain()` → `ScratchPostgres.start()` → `InstallCache.install_into()` → `CopiedLibpq` → target/observer 连接 → `create_artifact_registry()` / `verify_artifact_registry()` →（catalog 可用）`register_artifact_catalog()` → `inspect_required_functions()` → `SurvivalSampler` → `W3ExecutionAdapter.warmup()` ×3 → 矩阵。

注意两处顺序：catalog **发现**在 scratch 启动之前（`:218` vs `:233`）；artifact **注册**在连接建立之后（`:279`）。

### 5.2 单次迭代（以 W3-01 为例）

1. `run_checks` 调 `adapter.execute_iteration(case, construct, iteration, attempt_index)` 分派（`execution_adapter.py:74-187`）。
2. `capture("S_PRE")`。
3. `build_execute_step_sql()` 拼出冻结签名的 `SELECT w3_execute_step(...)::text`（`sql_surface.py:149`）。
4. target 同步 `PQexec`（`pq_ctypes.py:184`）。
5. 采 `S_POST_ERROR` → `w3_debug_take_events()` → `S_POST_RECOVERY` → `next_request_probe` → `S_NEXT`。
6. 组装 cells、`four_dimensional_survival`、samples，返回 document；`run_id` 由 `run_checks` 回填。

### 5.3 中断并发路径（W3-03A/03B）

- 03B 先在 target 上 `SET statement_timeout` 并 `SHOW` 确认；03A 不发超时。
- daemon 线程在 target 上执行 `w3_execute_step(spin, fuel=10_000_000_000)`。
- 主线程用 observer 每 5 ms 轮询 `pg_stat_activity`，最长 1.0 s，等 `state='active'`。
- 03A 由 observer 发 `pg_cancel_backend(pid)`；03B 等服务端超时。
- `join(3.0)`，未结束再取消并 `join(1.0)`，仍未结束抛 `ExecutionAdapterError`。
- 命中判据：原始 SQLSTATE `57014`；03A 还要求事件序 `guest_entered` < `cancel_pending_observed` ≤ `classification`。

（`v26/w3/harness/execution_adapter.py:864-1041`）

### 5.4 收尾、证据、汇总、handoff

1. `finally`：采 `S_FINAL` 并写回 `adapter.final_sample`；关闭 target/observer；关闭集群（`run_checks.py:415-439`）。
2. 按 `CASE_ORDER` 组装文档；没有真实文档的 case 用 `make_scaffold_iteration_document()` 补位（`:441-515`）。
3. `EvidenceWriter` 逐条 `write_iteration()`：先 `validate_iteration_document()`，再 O_EXCL 写 `<case>/<label>.json`（`evidence.py:295-302`）。
4. `summarize_case_documents()` 生成 `summary.json`（`matrix.py:735`）。
5. `build_w7_handoff()` 绑定 `summary.json` 的 SHA-256，`write_w7_handoff()` 用 tmp + `os.replace` 原子发布（`run_checks.py:99-169`）。

## 6. case matrix 与四态账本

- 四态词汇是 **连字符** 拼写：`pass` / `fail` / `not-applicable` / `missing`（`matrix.py:16`），其他值被 schema 校验拒绝（`matrix.py:419`）。
- case 清单：W3-01、02A、02B、03A、03B、03C、04A–04G、05（`matrix.py:138`；`CASE_ORDER` 在 `run_checks.py:475` 消费）。
- **valid iteration** 需同时满足：非 `wi1_scaffold_only`、`attempt_kind == "valid"`、`hit_confirmed` 为真或命中的 `injection_hit_confirmed` 是对应预授权缺失（`matrix.py:697`）。
- **预授权缺失**：只有带匹配 `preauthorized_missing_id` 的 `missing` 才进入台账；required cell 在所有文档中都没出现会合成 unexpected missing，case 判 fail（`matrix.py:77`、`735`）。
- `not-applicable` 在 summary 里计为 `not_applicable`，与 `missing` 分开统计。

## 7. 证据模型

- iteration document 顶层固定样本点：`S_WARM`、`S_PRE`、`S_ARMED`、`S_DURING`、`S_POST_ERROR`、`S_POST_RECOVERY`、`S_NEXT`、`S_FINAL`（`matrix.py:419` 的 schema 校验）。
- 写盘路径：`evidence/<run_id>/<case_id>/<label>.json`，O_EXCL 新建，绝不覆盖（`evidence.py:72-87`、`295-302`）。
- `EvidenceWriter` 的事务守卫：已关闭连接放行，未关闭连接必须是 `PQTRANS_IDLE`（`evidence.py:253-285`）。**当前入口在关闭连接之后才创建 writer**（`run_checks.py:516`），所以守卫实际接受的是 closed 连接——这是真实生命周期，不应被描述成“运行中事务守卫”。
- schema 无效的 iteration document **不会落盘**（先校验后写，`evidence.py:298-301`）。
- `harness-log.json` 汇总 `EvidenceLog` 事件（`evidence.py:105-236`、`309-312`）。

## 8. 观察数据流

| 维度 | 判据 | 数据来源 | 已知盲点 |
|---|---|---|---|
| process | `S_PRE`/`S_POST_RECOVERY`/`S_NEXT` 的 target backend PID 相同且 `pid_exists` | target SQL + `os.kill(pid,0)` + observer `pg_stat_activity` | 只证明同一 PID；`PermissionError` 也视为存在 |
| connection | 恢复点 libpq `CONNECTION_OK` 且 `PQTRANS_IDLE` | target libpq 本地状态 | `automatic_reconnect_used` 是常量 `False`，不是测量值 |
| residue | `pg_locks` 零行、无 `backend_xid/xmin`、`active_call_count == 0` | observer 查询 + `w3_debug_internal_state()` | internal state 由 observer 连接调用，是否反映 target 未在本文断言 |
| next request | 同一 target 上 `SELECT 1` 返回 1，echo-control 成功 | target | `result_ok` 只表示 SQL 级成功，不校验 JSON `status` 与输出 |
| liveness | 后续 `SELECT 1` 返回 1 且 execute 耗时 < 2000 ms | target | 只覆盖 W3-04E 的活性探针 |
| RSS | `ps -o rss=` × 1024，记录 min/max/delta | 本机进程观察 | 观察性，不推出泄漏或生产阈值 |

routine case 同时写 `four_dimensional_survival` 与 `survival_*` cells；budget/观察行的 survival 可以为 `not-applicable`。`S_FINAL` 在 `finally` 里就地写回 adapter，因此所有文档引用的是同一个最终样本。

（`v26/w3/harness/sampler.py:37-232`、`execution_adapter.py:188-1368`、`run_checks.py:415-439`）

## 9. 错误、取消、超时

| 路径 | 客户端看到 | 关键证据 |
|---|---|---|
| guest trap | typed `guest_trap`，无输出 | 事件因果序 + 四维存活 |
| protected host PG error | 保留源 SQLSTATE `22012`，typed `host_sql_error` | 内部子事务回滚 |
| outer PG error | 清理后 raw SQLSTATE `38000`，不包装 | 无授权事实残留 |
| explicit cancel（03A） | raw `57014` | observer 的 active row + cancel 时序 |
| statement timeout（03B） | raw `57014` | `SET`/`SHOW` 100ms + 耗时窗口 |
| fuel 耗尽 | typed `budget_exhausted` | fuel metering + fresh instance |
| 04C/04G 等构造 | 按计划 fail-closed 或预授权 missing | `PREAUTHORIZED_MISSING` 台账 |

取消优先级由 handoff 固定：`priority_over_budget_classification: true`、`never_swallowable_as_typed_outcome: true`（`run_checks.py:144-149`）。确定性 overlap、timeout 中断源的机器区分仍属预授权缺失。

## 10. handoff 与 spike-only

- `gate_result` 只有两种：`pass_green_spike_only` / `fail_red_stop_not_green`（`run_checks.py:122`）。
- `supported_spike_invariants` 是静态列表，仅当 `summary.result == "pass"` 时填充（`:102-116`）；红灯 handoff 的该字段为空。
- `summary_sha256` 绑定本次 `summary.json` 的字节摘要（`:569`），`preauthorized_missing` 只携带本次实际出现的 ID（`:142`）。
- `forbidden_dependencies` 明确列出：hard wall-clock guarantee、production epoch、production host import/capability/resource transfer、production memory/RSS threshold、native heap real exhaustion、nested/reentry/threaded fibers、FATAL/crash recovery、multi-backend/platform soak、deterministic cancel/fuel/epoch overlap、timeout interrupt source machine distinction、production SQLSTATE/typed-error metadata mapping（`:129-141`）。
- **快照 ≠ 规则**：`handoff/w3-to-w7.json` 是最近一次写到 summary 的运行产物；红灯运行也会覆盖它（因为 `write_w7_handoff` 不看 `gate_result`），所以引用具体结论时必须同时看 `run_id` 与 `summary_sha256`。

## 11. 易误读事实与已知缺口

> **gate 判据缺陷（2026-12-05 Review，OPEN）**：RepoPrompt Review（2/2 oracle lanes）verdict=`reject`，结论 `gate green invalid, doc facts confirmed`。5 个 must-fix（DEF-W3-R01…R05）已记录在 [`v26-w3-gate-defects-2026-12-05.md`](../reviews/v26-w3-gate-defects-2026-12-05.md)：任何 `!result.ok` 被当作 admission closed、缓存命中不校验工件摘要、scratch stop/close 失败被吞、invalid-timing 跳过 cell 且尝试上限差一、函数签名不校验 schema。在缺陷修复并重跑 gate 之前，`RESULT PASS` 不能作为 W3 证据；下文条目只描述模块事实，不构成对这些判定缺陷的验收。

1. **过时注释**：`run_checks.py` 顶部与 `execution_adapter.py` / `runner.py` / `sql_surface.py` 的部分 docstring 仍写着 “WI1 scaffold / 仅 guest-trap / 未执行”。当前入口实际执行 warmup 与完整 case 循环（`:322`、`:335-413`）。以代码行为为准。
2. **`IterationRunner` 未接线**：`runner.py:53` 的通用 runner 没有被 `main()` 调用；主循环在 `run_checks.py:335-413` 自行展开。不要把它画进主调用链。
3. **关闭后写证据**：`EvidenceWriter` 在连接关闭后才创建（`:415-439`、`:516`），事务守卫对 closed 连接直接放行。实际保证是“写盘时没有打开的事务”，不是“运行中持续守卫”。
4. **`infra_errors` / `close_errors` 只进 summary**：它们不参与 `result_pass` 判定（`:441-599`），收尾阶段错误不会让 gate 变红。
5. **`wi1_scaffold_only` 是功能字段**：`is_valid_iteration` 据它拒绝 scaffold 文档（`matrix.py:697`），不是阶段名。
6. **`S_ARMED` 基本不可用**：同步执行路径通常写 `unavailable_sample`；只有中断 case 的 `S_DURING` 有实际内容。
7. **next-request control 只看 SQL 级成功**：`result_ok` 不校验 JSON `status` 与输出；输出校验只发生在 warmup。
8. **`runner.py` 的 label 风格**（`case-000001`）与 `run_checks` 的 `000000/00000N` 不同，不能混用。
9. **handoff 的更新时机**：只有成功写到 `summary.json` 才会更新 handoff；中途崩溃不留新 handoff，但上一次的文件仍在。
10. **RSS 行是观察行**：`sample_count` 统计的是各文档对样本的引用，不是独立采样次数；`final_rss_bytes` 可能回退到最后一次迭代样本。

以上缺口均按 spike 范围如实记录，本文不提出修复方案。gate 判据层面的 5 个 must-fix 另见上列缺陷记录。
