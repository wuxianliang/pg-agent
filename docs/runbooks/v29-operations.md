# V29 运维手册（G8-S / G8-F 切片）

适用：本机离线 / scratch 与既有受控入口。**不含生产启用、PITR 或恢复点承诺。**
状态：G8-F / G9 / G10 未完成；本手册中的任何命令都不构成 Gate PASS。
约定：所有命令在仓库根 `/Users/wxl/Projects/pg-agent` 执行；`exit 0` 才算通过；`exit 2` 是 `not_run`（PG 18 不可用/主版本不符）或 argv 用法错误（`v29/README.md:117`；`v29/migrations.py:13775-13776`）。

## 1. 迁移与 profile

### 1.1 应用与验收

```bash
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python -m v29.migrations accept --profile g8s-next
uv run --frozen python -m v29.migrations accept --profile g8-local-agent
```

- 三个 profile 都由 `main()` 精确匹配 argv 后分派（`v29/migrations.py:13765-13774`），不接受其它拼写。
- 版本集合：`g8s = g5 ∪ {17}`、`g8s-next = g5h ∪ {29,30,32,33}`、`g8-local-agent = g8s-next ∪ {31}`（`v29/migrations.py:294`、`:308`、`:312`）。
- 每个 accept 都在 disposable `ScratchCluster` 上跑一次全量 apply + replay（replay 必须为空）+ 契约断言 + cleanup proof（`v29/migrations.py:13449-13481`）。

### 1.2 读 `applied_versions` 与 `probe_version`

命令成功时打印单行（字段固定）：

```text
g8s_next_accept=pass applied=1,...,33 probe=34 cleanup=pass started=<iso>
```

来源：`v29/migrations.py:13488`（g8s-next）、`:13375`（g8s）、`:13432`（g8-local-agent）。

手工核对账本（只读）：

```sql
SELECT version, name, digest FROM v29_migrations.schema_migrations ORDER BY version;
```

- `applied_versions` 就是该表按 `version` 排序的行（宿主读取入口 `_ledger_rows`，`v29/migrations.py:2000`；DDL `v29/cordis/schema_v1.sql:55-63`）。
- 当前 `max(MIGRATION_CATALOG) = 33`（`v29/migrations.py:259-260`），`probe = max+1 = 34`；probe 的验证方式是插入 `version=34` 的假行后要求 apply 以 `unknown_higher_version` 拒绝（`v29/migrations.py:13466-13476`、`:2187-2190`）。**34 不是预留 migration。**

### 1.3 digest / guard 失败的处置（停止条件）

| 症状 | 含义 | 立即动作 |
|---|---|---|
| `MigrationApplyError("digest_mismatch")` | 账本行与可执行 step 字节不一致 | 停；保存完整 stderr；上报 |
| `MigrationApplyError("guard_artifact_invalid")` | guarded manifest/DDL 形状或字节不符 | 停；比对 manifest 与实际 DDL；上报 |
| `replay_not_idempotent` / `apply_incomplete` | 版本链不闭合 | 停；不要手工补账本行 |

证据：`v29/migrations.py:2198`、`:2517`（digest）、`:5477-5496`、`:5671-5689`（guard）。**禁止**重签 manifest、覆盖 pin、改 guard 常量、手写 `schema_migrations` 行；冻结 step 也不允许（`docs/reviews/v29-g8s-authority-addendum.md:57`）。

## 2. 日常读取与断线重连

### 2.1 cursor 语义

- token schema `v29-stream-cursor/v1`，字段闭集 `{schema, session_id, run_id, binding_generation, after_global_seq}`，`after_global_seq` 为非负安全整数（`v29/streams/cursor.py:50-57`、`:98-131`）。
- cursor 是**位置不是授权**：run/session/generation 任一不符 → `binding_mismatch`（`v29/cordis/stream_reader.py:605-612`）；`after_global_seq > 已证明水位` → `cursor_expired` 并回 hint（`:634-639`）。
- 重连只做「按最后已应用 cursor 顺序补读」：不重新 `start`、不 cancel（`docs/designs/v29-g8-g10-common-contract.md:60-68`）。

### 2.2 读取形状（仓库无 stream CLI，使用真实 API）

```python
# 与 v29/tests/test_stream_restore.py:159-171 相同的形状
from v29.cordis.stream_reader import ReadPrincipal, SqlStreamPageSource, StreamReader
reader = StreamReader(SqlStreamPageSource(lambda: connect(login=runtime_login)), store)
principal = ReadPrincipal(principal_id=login, session_id=S, run_id=R, binding_generation=G)
page = reader.read(principal, cursor=last_token, limit=64)   # store/connect/login 定义省略
```

判读字段：`tail_state ∈ {open, paused, terminal}`；`terminal` 只在「已 seal + 无更多 + `after_global_seq == terminal_global_seq`」成立（`v29/cordis/stream_reader.py:687-693`）；`paused` 永不发 terminal（`:702-705`）。

### 2.3 `payload_unavailable` / `payload_quarantine`

| stop_reason | 触发 | 处置 |
|---|---|---|
| `payload_unavailable` | 读 R2 字节抛异常（文件缺失/不可读） | 停在该条目前；记 debt；不合成、不重发 |
| `payload_quarantine` | 短字节 / digest 不符 / 非严格 UTF-8 | 同上；重复读必须返回同一 reason |

- 只返回坏条目之前的 prefix，cursor 停在最后一条好 entry（`v29/cordis/stream_reader.py:780-794`；`v29/tests/test_stream_restore.py:183-196`）。
- 不越过坏条目、不改写已发布 outcome、不重发；已提交引用坏字节**不能**借 `replace` 跳过（`docs/reviews/v29-g8s-retention-addendum.md:95-110`；`docs/reviews/v29-g8s-authority-addendum.md:246`）。
- `payload_index_missing` / `payload_not_visible` / `retention_blocked` 不是缺字节，不得降级为 quarantine 读取（`v29-g8s-retention-addendum.md:106-110`）。

## 3. Restore drill（scratch，cold copy）

```bash
uv run --frozen python v29/tests/stream_restore_fixture.py     # 原语自检
uv run --frozen python v29/tests/test_stream_restore.py        # RR-003 + RESTORE-001
```

1. `ColdCopyRestore.drill()` = `pg_ctl -m fast stop` → `cp -a data_dir` → 同 socket/port/database `pg_ctl start`（`v29/tests/stream_restore_fixture.py:43`、`:66-71`、`:74-117`、`:120-137`）。
2. 收据字段：`restore_method=cold_copy`、`restore_elapsed_ms`、`copy_dir`、`socket_dir`、`port`、`database`（`:126-136`）。
3. 通过判据：entries/events/marker/`closed`/outcome digest 恢复前后一致；原 cursor 能读回同一正文；截断一个 R2 chunk → `payload_quarantine`、prefix 可读、零重发（`v29/tests/test_stream_restore.py:143-196`）。

**PITR / 生产恢复点未实现。** 常量 `PITR_STATUS = "not_run: pitr_unavailable"`（`v29/tests/test_restore.py:89`）；仓库没有 WAL archive/basebackup 原语（`v29/migrations.py:2676-2820` 只有 create/connect/close/destroy）。**不得**把 cold copy 说成「PG 恢复点已验」。

### 3.1 恢复后 dispatch 默认关闭 + 五项对账

设计规则：跨 PG restore 或 JSONL/CAS/owner generation 不一致后 **dispatch 默认关闭**（`docs/designs/v29-retention-restore.md:43`），重开前必须在同一 epoch 内确认五项（`:31-36`），operator 检查单未完成不得宣称 restore 完成（`:77`）。

- 授权载体：`v29_exec.restore_epochs`（`pg_restore_point`、两个 high watermark、`owner_generation`、`status ∈ open|reconciling|reconciled|fail_closed`）与 `restore_epoch_checks`（`v29/exec/schema_v1.sql:820-859`）。
- 检查项闭集：`pg_evidence_index_match`、`jsonl_high_watermark_readable`、`cas_manifest_reconciled`、`owner_generation_continuous`、`open_dispatch_classified`，外加 `operator_checklist_complete`（`:855`）。
- 测试侧 gate 的五项同构：`pg_restore_point`、`entry_watermark`、`cas_manifest`、`owner_generation`、`dispatch_classification`；`dispatch_open` 要求 epoch 已 record 且五项全真（`v29/tests/test_restore.py:91-97`、`:497-522`）。
- 生产侧真实闸门：只要 `v29_exec.restore_epochs` 有任意行，retry admission 直接以 `invalid_state`（"restore or owner-generation ambiguity"）拒绝（`v29/exec/schema_v3_retry_base.sql:703-721`）。因此只要存在未收口的 epoch 行，retry admission 会持续拒绝；不能因为「读得通」就自行 reopen。
- 恢复前出现任何新派发：立即停并上报（判据「restore 前新派发 → fail」见 `docs/reviews/v29-g8s-retention-addendum.md:162`）。
- 存在 `v29_exec.restore_epoch_record_check(bytea)`，但它只校验 `check_name` 并回 `{recorded:true}`，**不落盘**（`v29/exec/schema_v2.sql:496-524`）；不要把它的返回当对账证据。

## 4. 收殓失败与 debt

1. 观察点：`NativeServiceExecutor.cleanup_status ∈ {none, pending, unknown, confirmed}`（`v29/native/executor.py:44`）。只有 reap 成功才 `confirmed`（`:416-455`）；未在 reap 窗口内退出则 `unknown` 并拒绝声称进程已消失（`:459-469`）。
2. gateway 侧：任一 slot 状态不为 `none/confirmed` → `{state:"unknown", residual_debt:{reason:"cleanup_incomplete", states:{...}}}`（`v29/runtime/native_tool_gateway.py:508-516`）。
3. 流侧：`cleanup` 类 debt **不**暂停终态流（`BLOCKING_DEBT_KINDS = DEBT_KINDS - {"cleanup"}`，`v29/cordis/stream_reader.py:90-101`）；其余 6 类任一 >0 → `tail_state=paused`、`stop_reason=debt_pending`（`:697-699`）。
4. debt 处置必须幂等：按既有 debt id / reason_code 重读后追加或解析，不新建第二 debt 权威；空 `reason_code` 视为不合格（测试判据 `v29/tests/test_restore.py:443`）。
5. **`finalize_dispose` 不存在**（仓库仅有一处断言其缺失的测试证据 `v29/tests/test_security_matrix.py:461`）。不要凭「应该有个收尾接口」去写新函数或手工改状态。
6. 人工升级条件：`cleanup_status=unknown` 持续、`reason_code` 缺失、同一 dispatch 出现第二次结算、或需要新增 migration 才能收尾 —— 全部停并上报。

## 5. 观测与计数器（真实来源）

| 计数器 | 权威来源 | 证据 |
|---|---|---|
| `provider_sends` | transport wrapper 的 `post_stream_calls` | `v29/tests/g8_joint_fixture.py:1780`、`:1790-1792` |
| `native_sends` | `NativeGatewayStats.send_count` | `v29/tests/g8_joint_fixture.py:1781`；`v29/runtime/native_tool_gateway.py:168-182` |
| `settle_receipts` | `v29_exec.settle_receipts` 行数 | `v29/runtime/g8_deepseek_live.py:225`、`:518`、`:552-553` |
| `start_calls` | 进程内 `LocalControl.start_calls` / `LocalAgent.start_calls` | `v29/runtime/local_control.py:150`、`:185`；`v29/runtime/local_agent.py:604`、`:612` |
| `attempts` | `v29_cordis.effects.attempt`（claim 时 +1） | `v29/cordis/schema_v2.sql:404-405` |
| `entries` | `count(*) v29_cordis.run_stream_entries` | `v29/tests/test_stream_restore.py:52-61` |
| `post_terminal_appends` | 期望恒 0（seal 后不得再 append） | `v29/tests/test_crash_matrix.py:619`、`:897` |
| `dispatch_open` / `new_dispatches` | restore gate 状态 + `ready_claimed` 差值 | `v29/tests/test_restore.py:503-504`、`:549`、`:839` |

**dead counter 反例**：`NativeGatewayStats.resends` 只有声明（`v29/runtime/native_tool_gateway.py:181`）和在 `summary()` 里被读出（`:678`），全仓库**没有任何自增点**，因此恒为 0、恒真。凡「某计数器为 0」的结论，必须先找到自增点；找不到就写「无自增点，不可作为证据」。正确的重发证据是 `provider_sends <= model_effects` 与 `native_sends <= tool_effects`（`v29/tests/g8_joint_fixture.py:1790`）。

## 6. 故障处置 playbook

| 症状 | 立即动作 | 禁止 | 证据 |
|---|---|---|---|
| 模型/工具已发送但结果未知 | 按原身份重读 receipt（同 `(activation_id, owner_epoch, generation_id, effect_id, attempt_fence)`）；读不到就记 `unknown`/debt | 重发；伪成功；用「查不到行」判 not-sent | `v29/runtime/native_tool_gateway.py:524-534`；`v29/cordis/schema_v2.sql:411-413` |
| settle 已提交但 ACK 丢失 | 用原 request/receipt 身份重读；replay 返回原响应 | 新开 effect；改 attempt/fence | `v29/cordis/schema_v2.sql:288-295`；`docs/reviews/v29-g8s-authority-addendum.md:57` |
| native 迟到 / 被撤销 | 视为不产生新成功；保留既有结局，按 `withheld/stop_recovery` 收口 | 以迟到帧新建成功；二次结算 | `docs/designs/v29-g8-g10-common-contract.md:23-24`、`:28` |
| observer 试图 drive | 立即停；observer 只允许 SELECT 5 张 `DRIVER_TABLES` | 用 readonly 连接执行 `advance`/`session_*` | `v29/runtime/cordis_sql_driver.py:373-376`、`:287-306` |
| 工具链/环境缺失（PG 18.4、cargo、node） | 记 `not_run`（环境原因，标签 `environmental`），退出码 2 | 记成 PASS；用 fake 替代真实门 | `v29/README.md:117`、`v29/migrations.py:13368-13370` |
| 需要新增 migration 才能继续 | 停并上报，按单写人流程另立 step | 改 17/29/30/31/32/33 字节 | `docs/reviews/v29-g8s-authority-addendum.md:57` |

## 7. 证据与脱敏

- 成功只打印单行：`[passed] v29 g8f <slice>; cases=<N>; live=<bool>`（现有同族格式见 `v29/tests/test_security_matrix.py:490`、`v29/tests/test_restore.py:1380`）。
- 失败走 stderr + 非零退出码；`not_run` 必须带 reason，不得计入 passed。
- 原始证据放 `prompt-exports/`（`.gitignore:21` 已忽略），目录 `0700`、文件 `0600`，用 `O_EXCL` 新建，不覆盖既有证据。
- 公开文档只保留：状态、计数、digest、argv、字节数、耗时。**不含** key、`Authorization`、prompt、正文、reasoning、tool payload、resume token。
- 私密 receipt/coverage 落在 `v29/.scratch/receipts/`，`0600` 且不跟踪（`v29/README.md:119`）。

## 8. 回滚 / 停止条件（任一命中即停并上报）

1. 同一 effect/dispatch 出现**二次结算**或第二份 receipt。
2. restore 前出现**新派发**，或恢复后未完成五项对账即重开 dispatch。
3. observer 获得任何写权限或 `advance`/`session_*` EXECUTE。
4. 冻结 step 字节、manifest 或 guard 常量发生变化（`digest_mismatch` / `guard_artifact_invalid`）。
5. 需要新增 migration / 新 SQL step 才能继续。
6. 出现「缺字节即重发」「not-sent 由缺行推断」「NOTIFY 当交付」三类做法中的任意一类。

## 9. 未实现 / 未验证

- PITR、WAL archive、生产恢复点：`not_run: pitr_unavailable`（`v29/tests/test_restore.py:89`）。
- 真实删除 / R4 reclamation：`DELETION_ENABLED=False`（`v29/streams/retention.py:40`、`:121-136`）。
- restore epoch 的**生产写入路径**：`restore_epoch_record_check` 目前不落盘（`v29/exec/schema_v2.sql:496-524`），所以「五项对账已记录」只能由测试 gate 或手工 SQL 证明；本手册不宣称已完成。
- 本手册未实跑任何 gate；命令与行号需在提交后重核。
