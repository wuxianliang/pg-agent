# V29 G8-S 计划独立评审（2026-12-31）

**评审对象：** [`docs/plans/v29-g8-s-implementation-plan-2026-12-31.md`](../plans/v29-g8-s-implementation-plan-2026-12-31.md)（673 行，工作树未提交）
**基线：** HEAD `9aaa0acb`（G8-A + B3-M 已交付）；G8-S 首版 S1/S2/S3/S4-min/S5/S6 已实现，S0/S4-full/S6-final-only/S7 未完成。
**评审方式：** 只读；逐条对照实际 SQL/Python/测试/台账，没有只信计划自述；未运行真实 provider、未跑会写 scratch 的重 gate。

## verdict

**`accept_with_fixes`** —— 计划的方向、分母、波次和 G8-S→G8-F 顺序基本成立；但有 **2 个 blocker**（restore 测试无写集归属；probe 翻转清单不完整且字面量歧义）和 **2 个 major**（cold-copy restore 缺可执行细节；DAG 有一条假依赖）。修掉 blocker 后可开工 W1；majors 应在对应波次的事实确认里闭合。

## blockers

### B1. `test_stream_restore.py` 被 gate 引用，但没有任何切片创建它

- 计划 §4.4.2（约 468 行）和 §4.4.4（约 517 行）的 gate argv 都执行 `v29/tests/test_stream_restore.py`；§4.4.1（约 444 行）说"由 W4 的 `test_stream_restore.py` 引用；本片只交 fixture 自检"。
- 但各切片独占写集里没有它：§4.4.1 只写 `v29/tests/stream_restore_fixture.py`；§4.4.2 只写 `v29/tests/test_stream_faults.py`；§4.4.3 只写 `v29/tests/test_stream_performance.py`。全树也不存在该文件（`ls` 为空）。
- 后果：S7d 的 required gate 会因文件缺失直接失败，或 `G8S-RR-003/004` 的 restore 向量没有承载文件；这正是 F2b "restore drill" 的硬输入。
- 最小修法：把 `v29/tests/test_stream_restore.py` 明确加入 **S7b** 的写集（S7a 只交 fixture，S7b 建测试并承载 `G8S-RR-003/004`），并在 §4.4.2 的正例/负例里列出 cold-copy 与截断字节两类向量。

### B2. §5.2 的 probe 翻转清单不完整，且列的是"当前 32"而不是"登记 32 后应为 33"

- §5.2 标题写"登记 32 后，probe 变 33"，但表中 `v29/migrations.py` 的 `INSERT … VALUES (32, '0032_unknown', …)`、`test_contracts.py` 的 `unknown_version == 32` / `rows = [(32, '0032_unknown', …)]` 等是**当前**值，不是翻转后的目标值；照抄会把 probe 留在 32，登记 step 32 后 `test_contracts` / 各 registry 全部失败。
- 清单也不完整。实际存在的 probe 32 站点至少还包括：
  - `v29/tests/test_harness_attempt.py:695-696`
  - `v29/tests/test_harness_lifecycle.py:1019`
  - `v29/tests/test_episode_snapshot.py:267`
  - `v29/tests/test_g2_successor_ready.py:358`（label 仍是 `unknown_probe_30`，但检查 `max+1`）
  - `v29/migrations.py` 的 accept 打印：`:12883`、`:13020` 等 `probe=32`；以及 `:13111`/`:13169` 的 `0032_unknown` 插入点（计划只列了部分行）
- 后果：migration 单写人按表操作会漏改，`accept --profile g8s-next/g8-local-agent` 与 registry 回归在 step 32 后红。
- 最小修法：把表改成"当前 → 目标（33）"两列；用 `grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 32\|probe=32"` 全量列站点，逐条判定"真 probe/无关"；补上上述缺失文件与 accept 打印行；明确 `0033_unknown` 与 `unknown_version == 33`。

## major

### M1. S7a 的 cold-copy restore 缺少可执行的 stop/start/reconnect 细节

- 计划 §4.4.1 写 `stop → copy datadir → start`，但 `ScratchCluster` 只有 `create/connect/close/destroy`（`v29/migrations.py:2651+`），没有 stop/start API；fixture 必须直接用 `install_dir/bin/pg_ctl` 操作 `data_dir`，并处理端口/socket/存活连接/reader 重连。
- 计划把"cold-copy 不可得"记为 `not_run: pitr_unavailable` 是诚实的；但在 W2b 开工前必须有一个 **F 系列式的事实确认**：用真实 scratch 试 `pg_ctl -m fast stop` → `cp -a data` → `pg_ctl start`，确认已提交 entry/marker 可读、截断 R2 走 quarantine、旧连接不复活、reader 用原 cursor 重连。
- 建议：在 S7a 增加"restore probe"任务与停止条件；fixture API 明确 `stop()/copy()/start()/reconnect()`，不要留给实现者边写边猜。

### M2. §3.1 DAG 把 W2b（S7a restore）画成 W3（S6-final-only）的前置，但正文说 W3 只等 W2a

- §3.1 的 DAG（约 205-215 行）把 `W2a S4-full` 与 `W2b S7a restore` 都汇入 `W3 S6-final-only`；同节文字明确写"W3 必须等 W2a 的 `subscriptions.py` 稳定"，并未要求 W2b。
- 后果：按图执行会把 S6-final-only 不必要地卡在 restore drill 后面，拉长关键路径；这不是正确性错误，但会误导排期。
- 最小修法：把 `W2b` 的箭头改为指向 `W4`（S7b faults），`W3` 只保留 `W2a` 入边；或在图旁注明"W2b 不阻塞 W3"。

## minor

1. §1.4 的 step 31 pin 行号写作 `:8824-8827`；实际 `G8S_NATIVE_SERVICE_STEP_SHA256/BYTES` 在 `v29/migrations.py:8826-8827`，`:8824` 附近是 step 名/常量区。不影响结论，建议校正。
2. `test_g2_successor_ready.py:358` 的 label 仍是 `unknown_probe_30`，与当前 probe 32 不同步；属于 §5.2 清单的一部分，翻转时一并改。
3. §1.6 的 gate 数字与台账 §2 一致（payload 127、provider 57、cursor 382、read_http 300、terminal 272、model_append 318、append 789、registry 197），本次抽查未发现夸大；但 `test_stream_payload` 的 `:613`/`:621` 行号依赖当前文件版本，后续改动需重核。
4. §4.4.3 的 p95 协议已定义（warmup/采样/报告项/噪声阈值），但没有规定用哪个 helper/函数计算 p50/p95/p99；实现时应在 `test_stream_performance.py` 内固定一个纯函数并自测，避免各波次口径漂移。

## 逐节核对表

| 计划节 | 结论 | 证据/说明 |
|---|---|---|
| §1 事实基线 | **基本准确**，有 1 处行号 minor | `max=31`/probe=32 实测；`g8s`/`g8s-next`/`g8-local-agent` 均存在；`pg_notify`/`LISTEN` 全树无；`ScratchCluster` 无 restore 原语；final-only 未实现；restore/faults/performance 测试不存在。 |
| §1.4 pin/guard | 准确（行号 minor） | `v29/migrations.py:8826-8827` 常量；step 31 guard 在 `:2445` 分派；17/22/29/30/31 均有 pin/token guard。 |
| §1.5 SQL/ACL/锁序 | **准确** | 17：`run_stream_project_entry` grant 给 `v29_runtime`，6 表 SELECT 给 runtime/readonly，无表 DML；`run_stream_append` 无任何 EXECUTE；30 文件内零 GRANT；29 的 `pg_advisory_xact_lock(24,1)`（`:197`）先于 `FOR UPDATE`（`:199+`）。 |
| §2 范围与分母 | **准确** | 首版与剩余项分列；S4-full/S6-final-only/S7 覆盖 WP4/WP6/WP7 的主要缺口；非目标与路线图 §5 延期声明一致。 |
| §3 波次/事实确认 | **基本准确**，DAG 有 M2 | 每波都有事实确认与停止条件；W1/W2a/W2b/W3/W4/W5 可执行；但 W2b→W3 的假依赖需修。 |
| §4 切片 | **有 B1** | S4/S6 写集清楚；S7a 只交 fixture，S7b/S7c 不建 restore test，导致 B1。 |
| §5 迁移/编号 | **有 B2** | 规则正确（32 起、单写人、additive）；probe 翻转表不完整且字面量歧义。 |
| §6 证据代数 | 准确 | 两轮 clean、argv/退出码/cases、observer 差分、payload digest、cursor、seal、restore/quarantine、性能预算、脱敏均有定义。 |
| §8 G8-F 交接 | **成立** | S-1…S-7 与 F1/F2 的硬输入一一对应；G8-S 延迟时 F 只能 `not_run` 的规则自洽；S7d 交 matrix/ledger/restore drill/hook/字段。 |
| §9 not_run | 准确 | 删除、PITR、wake 未决、final-only 未闭合、performance 噪声、residual 均有 reason 与补证任务；明确不计 PASS。 |

## 对 G8-F 交接的独立判断

**G8-S 先、G8-F 后成立。** G8-F 计划 F0 要求的矩阵/restore drill/故障 hook/证据字段，对应 G8-S W5/W2b/W4/§6；G8-F §7.3 已写"W5 未完成 → F1/F2/F3 全部 not_run，只保留 F0 只读准备"，与 G8-S §3 的顺序一致。唯一需要修的是 B1：restore drill 的测试承载文件必须在 G8-S 计划里有明确写集，否则 F2b 拿不到可复跑的 restore 证据。

## 未复核项 / 补证任务

- 没有重跑 `test_stream_restore.py`（不存在）与 cold-copy restore；W2b 必须先做 restore probe（见 M1）。
- 没有重跑性能基准；p95 预算需在 W4 用真实环境测噪声（Q6）。
- 没有验证 `test_stream_payload` 的 `:613/:621` 行号在后续编辑后是否仍指向预期输出；W4 开始前重核。
- 没有评估 `test_stream_faults.py` 的 §9 向量是否逐条可注入；W4 的 F4-1 事实确认会覆盖。

## 复核命令（只读）

```bash
ls v29/tests/test_stream_restore.py  # absent
grep -rn "test_stream_restore.py" docs/plans/v29-g8-s-implementation-plan-2026-12-31.md
grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 32\|probe=32" v29 --include=*.py | grep -v node_modules
grep -n "GRANT EXECUTE\|GRANT SELECT" v29/cordis/schema_v3_streams.sql
grep -n "GRANT" v29/cordis/schema_v12_terminal_seal.sql   # none
grep -n "pg_advisory_xact_lock\|FOR UPDATE" v29/cordis/schema_v11_model_text.sql
grep -rn "pg_notify\|LISTEN" v29 --include=*.py --include=*.sql | grep -v node_modules   # none
sed -n '2646,2700p' v29/migrations.py   # ScratchCluster: create/connect/close/destroy only
sed -n '70,76p' v29/cordis/stream_reader.py  # MAX_RUN_TEXT_BYTES
```

**说明：** 本评审是只读人工复核；RepoPrompt 的 Review 工作流在本次 App 会话中因 canonical workspace 未保存变更而无法完成（已终止在分析阶段，未写文件），因此未把其半成品作为证据引用。
