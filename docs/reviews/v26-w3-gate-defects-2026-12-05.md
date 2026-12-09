# v26-W3 gate 缺陷记录（Review must-fix）

- 日期：2026-12-05
- 范围：`v26/w3/run_checks.py` 及其 `v26/w3/harness/` 依赖的 gate 判据
- 性质：**缺陷记录，仅文档**；本次未修改任何源码、未重跑 gate，也不构成修复、验收或生产批准
- 来源：RepoPrompt Review（2/2 oracle lanes）；结论 `verdict=reject`，原文摘要 `gate green invalid, doc facts confirmed`
- 关联架构文档：`docs/designs/v26-w3-harness-architecture-2026-12-05.md`
- 关联计划：`docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`

## 0. 结论

Review 确认架构文档所引用的模块职责、调用链与数据流事实成立；但 gate 的 `RESULT PASS` 目前**不能直接作为 W3 证据**。下列 5 个 must-fix 会让绿灯在目标不变量未被证明的情况下成立，或让收尾/工件完整性问题不进入红色判定。

本记录只把缺陷固定下来，供后续修复任务使用。它推翻的是“绿灯可作为证据”这一结论，**不是**断言历史 evidence 文件造假；缺陷位于比较器与判定路径，需修复后重新运行 gate 才能重新取得有效结论。

| ID | 严重度 | 位置 | 一句话 |
|---|---|---|---|
| DEF-W3-R01 | High | `execution_adapter.py:1220,1227,1231`（另见 `:1250`、`:1306`） | 任何 `!result.ok` 都被算作 admission closed，基础设施失败可被记成 fail-closed 证据 |
| DEF-W3-R02 | High | `install_cache.py:78-85`（meta 写入 `:110-116`） | 缓存命中只比对 `source_digest`，不校验缓存文件的 `sha256`/`bytes` |
| DEF-W3-R03 | Medium-High | `pg_scratch.py:406-447`、`run_checks.py:432-439`、`:582` | fast/immediate stop 都失败时只记事件，`close_errors` 不参与 `result_pass` |
| DEF-W3-R04 | Medium | `matrix.py:764-765`（另见 `:708-724`、`run_checks.py:369`） | invalid-timing 文档的全部 cell 被跳过，且尝试上限差一（`max+1`） |
| DEF-W3-R05 | High | `sql_surface.py:31-35,110-147,149-177` | 必需函数签名不校验 schema，运行期调用也不带 schema 限定 |

Review 同时记录了 3 条 suggestion；LoopX 回执只给出数量，未逐条列明，本记录不臆造其内容。

## 1. DEF-W3-R01 — `!result.ok` 被当作 admission closed

**位置**：`v26/w3/harness/execution_adapter.py:1220`、`:1227`、`:1231`；同一布尔值还进入 `:1250` 的 `admission_fail_closed` cell 与 `:1306` 的 `budget.fail_closed`。

**现状**

```python
1219        typed_budget = status == "typed_error" and typed_code == "budget_exhausted"
1220        admission_closed = status in ("admission_error", "typed_error") or (not result.ok)
...
1226        if case.case_id == "W3-04A":
1227            hit_confirmed = bool(admission_closed and not guest_entered)
1228            invalid_reason = None if hit_confirmed else "invalid budget did not fail closed before guest entry"
1229        elif case.case_id == "W3-04C":
1230            if construct in ("invalid_finite_deadline", "nonfinite_deadline"):
1231                hit_confirmed = bool(admission_closed and not guest_entered)
...
1250                make_cell("admission_fail_closed", "pass" if admission_closed else "fail", ...)
```

`status` 只在 JSON 解析成功时从 `parsed.get("status")` 取得（`:1202`）。当 `result.ok` 为假时 `parsed is None`，`status` 为 `None`，`admission_closed` 完全由 `not result.ok` 决定，`guest_entered` 也为假，于是 `hit_confirmed = True`。

**为什么是缺陷**：以下任一 `ok=False` 情况都会被 W3-04A / W3-04C(invalid|nonfinite deadline) 记成“admission fail-closed 通过”：

- frozen 签名不符、函数缺失、权限错误等 SQL 级错误；
- target 连接中断、libpq 客户端超时；
- 其它任何让 `execute()` 以 `ok=False` 返回的传输/宿主异常，或返回的错误文本不是 JSON。

反向说明：`ok=True` 但返回行不是 JSON、或 JSON 缺少 `status` 时，`admission_closed` 为假（保持 red/missing），不属于本条缺陷；缺陷只在 `!result.ok` 这一支。

`executor_result_status`（`:1308`）虽然记录了 `sql_error`/`missing_result`，但比较器不读取它；`parse_error`（`:1195`）也只进入 cell evidence，不参与判定。结果是“失败原因未知的 execute 失败”与“executor 按冻结接口主动拒绝”共享同一个 pass 分支。

**必须修复的方向**：`admission_closed` 只接受 typed 证据（`status == "admission_error"`，或与 case 期望码/阶段一致的 `typed_error`）；`not result.ok` 必须归入基础设施失败（fail/missing），不得作为正向证据。修复后需要一条负向测试：强制 `execute()` 返回 `ok=False`，断言 04A/04C 变红或 missing，而不是 pass。

## 2. DEF-W3-R02 — 缓存命中不校验工件摘要

**位置**：`v26/w3/harness/install_cache.py:78-85`；meta 的哈希记录在 `:110-116`。

**现状**

```python
77        meta_path = cache / "install-cache-meta.json"
78        if meta_path.is_file() and all((cache / name).is_file() for name in self.wanted):
79            try:
80                meta = json.loads(meta_path.read_text(encoding="utf-8"))
81            except json.JSONDecodeError:
82                meta = {}
83            if meta.get("source_digest") == digest:
84                evidence.event("w3-install-cache-hit", ...)
85                return cache
...
110        meta = {
111            "schema": "v26-w3-install-cache-v1",
112            "created_at": utc_now(),
113            "source_digest": digest,
114            "files": {name: {"sha256": sha256_file(cache / name), "bytes": (cache / name).stat().st_size} for name in self.wanted},
115        }
116        write_json(meta_path, meta)
```

缓存根由 `run_checks.py:251` 固定为 `v26/w3/evidence/build-cache/default/`，位于单次 run 目录之外并跨运行复用。命中路径只验证三件事：meta 文件存在、三个预期文件存在、`meta["source_digest"]` 等于当前 Lane B 源摘要；**没有**用 `meta["files"][name]` 中的 `sha256`/`bytes` 校验实际缓存文件，也没有校验 meta 本身是否被替换。

**为什么是缺陷**：被截断、损坏或被替换的 `w3_pgrx.dylib` / `w3_pgrx.control` / `w3_pgrx--0.1.0.sql`，只要 meta 中的 `source_digest` 仍匹配，就会被拷入 scratch 并实际执行。绿灯因此不能证明“运行的扩展工件就是记录中的工件”。`inspect()`（`:121-146`）虽然计算了文件哈希，但 `ensure()` 不调用它，属于有数据、无闸门。

**必须修复的方向**：命中时逐个比较 `meta["files"][name]["sha256"]` 与实际文件哈希、`bytes` 与实际大小；不一致时 fail closed（重建或抛 `InstallCacheError`），并校验 meta schema。修复后需要一条负向测试：篡改缓存文件后断言不会走 hit 分支。

## 3. DEF-W3-R03 — scratch stop/close 失败被吞掉

**位置**：`v26/w3/harness/pg_scratch.py:406-447`（`stop`）、`:449-455`（`close`）；`v26/w3/run_checks.py:432-439`、`:545`、`:582`。

**现状**

```python
425            if fast.exit_code != 0 or pid_file.exists():
426                immediate = self._run(
...
439                )
440                self.evidence.event(
441                    "scratch-postgres-fast-stop-incomplete",
442                    fast_exit=fast.exit_code,
443                    immediate_exit=immediate.exit_code,
444                    pid_file_exists=pid_file.exists(),
445                )
446        self.started = False
447        self.evidence.event("scratch-postgres-stopped", data_dir=str(self.data_dir))
```

即使 fast 与 immediate 都失败、`postmaster.pid` 仍然存在，`stop()` 也不抛错；`:446-447` 无条件把 `started` 置假并写入 `scratch-postgres-stopped` 事件。`close()`（`:449-455`）只在 `finally` 里清理临时目录，因此可能在 postmaster 仍存活时删除其数据目录。

`run_checks` 一侧：

```python
432        if pg is not None:
433            try:
434                pg.close()
435                evidence.event("w3-scratch-postgres-closed")
436            except Exception as exc:  # noqa: BLE001
437                error = f"scratch PostgreSQL close failed: ..."
438                close_errors.append(error)
439                evidence.event("w3-scratch-postgres-close-error", error=error)
...
545        "close_errors": close_errors,
...
582    result_pass = summary.get("result") == "pass" and summary_written and handoff_written and harness_log_written and not evidence_write_errors
```

`close_errors` 只进入 `summary` 的 extra 字段，`summarize_case_documents()` 不把它折算进 `result`；`:582` 的 `result_pass` 也只检查 `evidence_write_errors`，不检查 `close_errors`。另外，`:435` 的 `w3-scratch-postgres-closed` 与 `pg_scratch.py:447` 的 `scratch-postgres-stopped` 都是无条件成功事件，会与 `close-error` 事件相互矛盾。

**为什么是缺陷**：泄漏的 postmaster 不会被判红，green run 不能声称“scratch 集群已干净停止”。临时目录在进程存活时被删除还会影响后续诊断与残留风险判断。

**必须修复的方向**：fast/immediate 都失败且 `pid_file` 仍存在时，`stop()` 必须抛出（或返回并检查 typed 失败），不得写 `stopped`；`close_errors` 必须参与 `result_pass`（或至少让 summary result fail）。修复后需要一条负向测试：模拟 stop 失败，断言 gate 红。

## 4. DEF-W3-R04 — invalid-timing 跳过 cell 且尝试上限差一

**位置**：`v26/w3/harness/matrix.py:764-765`；相关计数在 `:708-724`，尝试上限在 `:105`，循环条件在 `v26/w3/run_checks.py:369`。

**现状**

```python
761        for document_index, document in enumerate(docs):
762            for error in validate_iteration_document(document):
763                schema_errors.append({"case_id": case_id, "error": f"document {document_index}: {error}"})
764            if document.get("attempt_kind") == "invalid_timing":
765                continue
766            cells = document.get("cells") if isinstance(document.get("cells"), list) else []
```

`summarize_case_documents()` 对 `attempt_kind == "invalid_timing"` 的文档直接 `continue`：不累计 `cell_counts`，不累计 `case_fail`，不登记 `emitted_required_cell_ids`，只有 `count_iterations()`（`:715-716`）把它计为 invalid 次数。

**为什么是缺陷**：

1. **显式 fail 被丢弃**：invalid-timing 尝试如果暴露了真实失败 cell（例如 guest entry 已发生、residue 不干净、某个 required cell 为 `fail`），这些失败不会进入 `failures`/`case_fail`，绿灯仍可成立。
2. **上限差一**：`CaseSpec.max_invalid_timing_attempts` 默认 5（`matrix.py:105`），但 `run_checks.py:369` 的条件是 `invalid_count <= spec.max_invalid_timing_attempts`。当 `invalid_count == 5` 时循环仍继续，允许第 6 次 invalid-timing 尝试，直到 `invalid_count == 6` 才退出，实际上限是 `max+1`。
3. **required cell 记账不一致**：只在 invalid-timing 文档中出现过的 required cell 不会登记为已 emit，`:800-811` 的“静默不是 pass”合成逻辑会把它算成 unexpected missing；同一份文档的 fail 又被忽略，判定方向取决于 cell 是否只出现在 invalid 文档里。

**必须修复的方向**：所有文档都做 schema 校验与 cell 记账（至少 fail/missing），只把 invalid-timing 排除在 valid iteration 计数之外；上限条件改为 `<`。修复后需要一条负向测试：构造含显式 `fail` cell 的 invalid-timing 文档，断言 summary 变红。

## 5. DEF-W3-R05 — 冻结函数面不校验 schema，调用也不限定 schema

**位置**：`v26/w3/harness/sql_surface.py:31-35`、`:110-147`、`:149-177`；调用点为 `execution_adapter.py:113,162,198,458,634,782,879,1171`。

**现状**

```python
31  REQUIRED_FUNCTION_SIGNATURES = {
32      "w3_execute_step": "artifact_digest text, execution_id text, ...",
33      "w3_debug_take_events": "",
34      "w3_debug_internal_state": "",
35  }
...
113    sql = (
114        "SELECT p.proname, n.nspname, pg_get_function_identity_arguments(p.oid) "
115        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
...
130        matches = [row for row in rows if row["name"] == name and row["identity_arguments"] == expected_args]
...
137    return {
138        "status": "available" if result.ok and not missing and not ambiguous else "missing",
...
166    prefix = "w3_execute_step" if function_schema is None else f"{quote_ident(function_schema)}.w3_execute_step"
```

`inspect_required_functions()` 虽然查询了 `n.nspname`，匹配时只比较 `proname` 与 `identity_arguments`，从不比较 schema；`ambiguous` 只覆盖同名同签名的多行，不覆盖“名字对、schema 不对”。`build_execute_step_sql()` 的 `function_schema` 默认 `None`，而 `execution_adapter.py` 的 8 个调用点全部未传该参数，因此运行期 SQL 是不带 schema 的 `SELECT w3_execute_step(...)`，由 `search_path` 解析。

**为什么是缺陷**：任意 schema（例如 `public` 或更早出现在 `search_path` 中的 schema）里只要存在同名同签名函数，`inspect_required_functions()` 仍会报 `available`，执行也可能命中该函数。冻结接口的 registry DDL 固定在 `w3_spike`，但函数面没有同样的 schema 绑定，绿灯不能证明执行的是冻结接口。

**必须修复的方向**：在 `REQUIRED_FUNCTION_SIGNATURES` 中固定期望 schema，并在 `inspect_required_functions()` 中校验 `nspname`；`build_execute_step_sql()` 要么强制 schema 限定，要么显式设置并校验 `search_path`。修复后需要一条负向测试：在另一个 schema 创建同名同签名函数，断言 surface 判为 missing/fail。

## 6. 复现与影响范围

本次只做静态核对，未运行 gate。核对方式（行号以本记录编写时的文件为准）：

```bash
sed -n '1218,1232p' v26/w3/harness/execution_adapter.py
sed -n '78,116p'    v26/w3/harness/install_cache.py
sed -n '406,455p'   v26/w3/harness/pg_scratch.py
sed -n '760,812p'   v26/w3/harness/matrix.py
sed -n '369p'       v26/w3/run_checks.py
sed -n '31,35p;110,177p' v26/w3/harness/sql_surface.py
```

影响范围：

- 现有 W3 文档中的“authoritative gate green”结论（`docs/reviews/v26-w3-conformance-matrix-2026-12-05.md`、`docs/reviews/v26-w3-deviation-ledger-2026-12-05.md`、`v26/w3/COORDINATION-LOG.md`）在修复并重跑前只能读作“该 run 的比较器输出 PASS”，不能读作“W3 目标不变量已被证明”。
- 这些缺陷都在 gate/判定路径，不在 evidence 写入路径；本记录不声称已有 evidence 文件被伪造或篡改。
- 修复属于后续任务；本次 must-not 改源码，`v26/w3/**` 保持原样。

## 7. 未覆盖项

- Review 的 3 条 suggestion 未在 LoopX 回执中逐条展开，本记录不重建。
- 未做动态复现：5 条均通过源码阅读在记录位置确认，未构造失败注入运行。
- 未重跑 `uv run --frozen python v26/w3/run_checks.py`；重跑本身也不能清除上述缺陷，因为缺陷位于判定逻辑。
- 未评估 Lane A / Lane B 内部实现；范围仅限 gate 判据与收尾路径。

## 8. 修复后的最小验收

1. 对 DEF-W3-R01：execute 失败注入（签名错误/连接断开）必须让 04A/04C 红，而不是 `admission_fail_closed` pass。
2. 对 DEF-W3-R02：篡改缓存工件字节后不得命中缓存；重建或显式失败。
3. 对 DEF-W3-R03：stop 失败必须让 `result_pass` 为假，且不得写 `scratch-postgres-stopped`。
4. 对 DEF-W3-R04：invalid-timing 文档中的 fail cell 必须进入 summary；invalid 次数不得超过上限。
5. 对 DEF-W3-R05：异 schema 同名同签名函数不得让 surface 判 `available`，执行必须命中固定 schema。
6. 全部修复后重跑 authoritative gate，并更新 conformance matrix / deviation ledger 的结论与本次缺陷状态。

## 9. P1 行号交叉核对记录

对本文全部 `file:line` 引用做了一次机械核对（2026-12-05）：

- **逐行断言**：按引用行号读取源文件，确认该行包含记录所述的语句/符号；范围引用确认起止行落在同一构造内。
- **AST 核对**：解析 `execution_adapter.py`，确认 `build_execute_step_sql` 共 8 个调用点（`113/162/198/458/634/782/879/1171`），且 8 个都未传 `function_schema`。
- **反向核对**：确认 `install_cache.py:78-85` 命中路径不含 `sha256`/`files`；`run_checks.py:582` 不含 `close_errors`；`matrix.py:735-859` 不引用 `close_errors`。
- **摘录一致性**：本文 6 个判定摘录共 50 个带行号的行，与源文件对应行逐字一致（`...` 仅作省略标记，省略处不参与断言）。

核对结果全部通过；过程中修正了 3 处摘录行号/范围：

| 位置 | 修正前 | 修正后 |
|---|---|---|
| DEF-W3-R02 `inspect()` 范围 | `:121-140` | `:121-146`（`require_usable` 从 `:148` 开始，原范围截短） |
| DEF-W3-R05 `return`/`status` 摘录 | `139/140` | `137/138`（`return {` 实际在 `:137`，`"status"` 在 `:138`） |
| DEF-W3-R03 immediate stop 摘录 | 单行压缩 `:426` | `:426` 起始、`...` 省略、`:439` 结束，保留多行结构 |

核对命令（可重放；行号以本记录为准）：

```bash
python3 - <<'PY'
# 逐条断言示例：其余引用同一方式核对
from pathlib import Path
p = Path('v26/w3/harness/execution_adapter.py').read_text().splitlines()
assert 'admission_closed = status in ("admission_error", "typed_error") or (not result.ok)' in p[1219]
assert 'executor_result_status' in p[1307]
PY
```

## 10. 最小复现命令（只读）

以下命令只读取源码，从仓库根执行；不运行 gate、不连接数据库、不写文件、不发起网络请求。每条 must-fix 一条命令（复合命令用 `&&` 串联），输出中的关键行即“当前实现为何不满足判定”。行号可能随代码演进漂移，漂移时以命令中的符号名为准。

| ID | 只读命令 | 预期观察 |
|---|---|---|
| DEF-W3-R01 | `sed -n '1219,1231p' v26/w3/harness/execution_adapter.py` | `admission_closed = ... or (not result.ok)`；04A/04C 的 `hit_confirmed` 直接由它和 `not guest_entered` 组成，`result.ok=False` 即可通过。 |
| DEF-W3-R02 | `sed -n '77,85p;110,116p' v26/w3/harness/install_cache.py` | 命中分支只比较 `meta["source_digest"] == digest`；`meta["files"]` 虽写入 `sha256`/`bytes`，命中路径不读取、不比对。 |
| DEF-W3-R03 | `sed -n '425,447p' v26/w3/harness/pg_scratch.py && sed -n '582p' v26/w3/run_checks.py` | immediate stop 失败只写 `scratch-postgres-fast-stop-incomplete` 事件并继续置 `started=False`；`result_pass` 不含 `close_errors`。 |
| DEF-W3-R04 | `sed -n '764,765p' v26/w3/harness/matrix.py && sed -n '369p' v26/w3/run_checks.py` | invalid-timing 文档在 cell 记账前直接 `continue`；循环条件 `invalid_count <= max_invalid_timing_attempts`（默认 5）允许第 6 次。 |
| DEF-W3-R05 | `sed -n '130p;166p' v26/w3/harness/sql_surface.py && grep -n 'build_execute_step_sql(' v26/w3/harness/execution_adapter.py` | 匹配只看 `row["name"]` 与 `row["identity_arguments"]`，不看 `nspname`；`function_schema` 缺省时前缀为裸 `w3_execute_step`，8 个调用点均未传 schema。 |

这些命令证明的是“判定路径可按上述方式被满足”，不是“已用故障注入复现出错误绿灯”；后者需要修复任务中的负向测试（见 §8）。
