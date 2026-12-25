# V29 G2 closure — M8-R successor-ready

Status: **M8-R milestone closeout (R0–R4).** R1–R3 implementation and the full plan §8
acceptance matrix are measured and green; R4 records the measured evidence, the 32 lanes,
cleanup, protective regressions, the two narrow addenda, the four still-deferred parks,
the excluded M8-C cells, and the M9 impact.

M8-R closes **only** `G2-PARK-SUCCESSOR-READY`'s g4r-ready evidence chain (28-cell readiness
matrix + 4 real competition lanes). It does **not** claim integrated/full G2 closed, does not
enter M8-C, does not implement the four deferred parks, and does not recompute M9.

Base: `docs/plans/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md` (plan committed at
`7be919d9183cae066bb1eb67a0158b01eebf6c3a`, production baseline `2a794e1`).
Contract: [v29-g2-successor-ready-v1.md](../designs/v29-g2-successor-ready-v1.md).

## 0. Source pin addendum（窄范围 fixture 维护，用户 2026-12-26 明确指示）

`v29/tests/vectors/g2-core-matrices-v2.json` 的 `source_pins["v29/migrations.py"]` 原先钉在里程碑前字节
`e1761f5836110ce18ee6cccab84b97f7ddfdb6817e83ac1cf6019f80ff800e01`；R1 按计划合法编辑了
`v29/migrations.py`（g4r profile、g4r guarded manifest/validator、marked-catalog 校验、unknown probe 14），
导致 §8 item 8c `test_g2_core_matrices.py` 报 `source pin drift: v29/migrations.py`。

用户裁决：这是**计划遗漏的窄 fixture 维护**，不是 M9 runner/pin 变更。仅更新该一条 pin：

| 路径 | 旧值 | 新值 |
|---|---|---|
| `source_pins["v29/migrations.py"]` | `e1761f58…0e01` | `9edfac00911bdbb6ccdf77eca736b505587503f77145a5efaab492e2d4bbe009` |

约束：未改任何 cell、expected count、oracle 或 M9 runner/pins。实测确认该清单 28 条 pin 中仅此一条漂移（27/28 仍匹配）。
改后 `test_g2_core_matrices.py` 静态模式 exit 0（`static_cases=6345`）。

（M9 source pin / binding 影响见 §9：本 addendum 不重算 M9，历史 v2 `9/2/4/7` 不变。）

## 0.1 fv2 harness narrow baseline addendum（窄范围负例探针维护，用户 2026-12-26 指示）

`v29/tests/fv2_final_migration_revalidation_harness.py` 的 `_prepare_negative_fixture` 原先使用
固定 `(8, "0008_unknown", ZERO_DIGEST)` 作为“未知版本”探针。生产基线 `2a794e1` 的 harness 用已注册的
版本 8（`0008_exec_obligations`，自 `0d8fdbf` 起已注册）冒充未知版本，使 G3-S8
`test_g3_registry_catalog.py` 在基线即失败。

窄修补：改为动态派生首个超出当前目录的版本：

```text
unknown_version = max(migrations.MIGRATION_CATALOG) + 1
unknown_name    = f"{unknown_version:04d}_unknown"
```

并同步更新写入文本与 `FIXTURE_DEFINITIONS["unknown_higher_version"]["construction"]` 为
“当前 catalog 之后的首个版本”。

结果：`test_g3_registry_catalog.py` 通过（`[passed] v29 g3 registry catalog; cases=13; stage=G3-S8`）。
约束：未修改任何历史 candidate JSON 或既有 evidence；`test_fv2_validation.py` 在其引用的
未跟踪历史文档临时存在时本地校验通过 `595` cases —— 这些文档是主仓未跟踪文件，仅为本地校验临时
复制进 worktree，之后已删除，**不属于本里程碑写集**。

## 1. 本里程碑的生产变更（R1–R3，已实现并实测）

- migration 13 `0013_runtime_successor_ready`（`v29/runtime/schema_v2_ready.sql`）：
  `g4_barrier_blocking_debts(uuid)`、`barrier_stage(uuid,text)` 替换、以及新
  `g4_report_execution_debt(uuid,uuid,text,text)` execution-dispute authority。
- `v29/runtime/guarded_ready_manifest.json`：guarded step-13 manifest（owner/ACL/object_delta）。
- `v29/migrations.py` + `v29/runtime/migrations.py`：g4r registry profile（`depends_on=(9,11,12)`，
  拒绝 6，registrar 集合含 `{7,8,9,10,11,12,13}`），unknown probe 移到 14，
  `_validate_g4r_guarded_step` 无条件校验，step-9 字节/pin 与旧 profile 不变。
- `v29/tests/test_contracts.py`：固定静态合同常量 `STATIC_CONTRACT_CASES = 399`。
- `v29/tests/test_g2_successor_ready.py`：32-lane gate（静态 + live）。
- `v29/tests/vectors/g2-core-matrices-v2.json`、`v29/tests/fv2_final_migration_revalidation_harness.py`：
  见 §0 / §0.1 两条窄 addendum。

未改 `v8/load.py`、`uv.lock`、`v29/cordis/schema_v2*.sql`、step 9–12、旧 g4 测试装配、M6/M7 oracle、
生产 Session/Driver 或控制面；未改 `session_steer`。

## 2. 实测证据（plan §8 验收矩阵，按序串行执行，均 exit 0）

| # | 命令（前置 `.venv/bin/python`） | 实测 terminal / 核对项 |
|---|---|---|
| 1 | `-m py_compile v29/migrations.py v29/runtime/migrations.py v29/tests/test_contracts.py v29/tests/test_g2_successor_ready.py` | exit 0，无业务 marker |
| 2 | `v29/tests/test_g2_successor_ready.py` | `[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable`；无 `[lane]` |
| 3a | `v29/tests/test_g2_registry.py` | `[passed] v29 g2 sparse registry checks; cases=48; vectors_pass=0` |
| 3b | `v29/tests/test_cordis_port_rewriter.py` | `cordis_port_rewriter=pass cases=11` |
| 3c | `tools/compose_schema_v2.py --check` | `functions=175`；`schema_v2_sha256=ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`；`step_sha256=19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283` |
| 4a | `v29/tests/test_g2_evidence.py` | `[passed] v29 g2 evidence contract; cases=405 negative_matrix=pass vectors_pass=0` |
| 4b | `v29/tests/test_g2_accept.py` | `[passed] v29 g2 accept evidence; cases=60 missing_pg_no_write=pass mode_0600=pass` |
| 4c | `v29/tests/test_g2_cross_coverage.py` | `[passed] v29 g2 cross coverage pure validator; cases=344; vectors_pass=0` |
| 4d | `v29/tests/test_g2_cross_coverage_v2.py` | `[passed] v29 g2 cross coverage v2 pure; cases=73; case_ids=62; negative_matrix=pass` |
| 5 | `v29/tests/test_contracts.py` | 首 marker `[passed] v29 contract schema static checks; cases=399; coverage_rows=48; partition=5/8/35; vectors_pass=0`（固定常量 `STATIC_CONTRACT_CASES = 399`），随后 `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| 6 | `v29/tests/test_g2_successor_ready.py --live` | 32 条唯一 `[lane]`，R01–R32 精确顺序（首 `ready.delivery.open`，末 `debt_barrier.barrier_before_resolve`）；唯一末行 `[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass`；2 cluster（`g4r-upgrade`、`g4r-fresh`）创建并销毁，cleanup 证明全 true；约 49 s；无 39 / M8-C marker |
| 7a | `v29/tests/test_terminal_barrier.py` | `[passed] v29 g4 terminal barrier; cases=9; live=false` |
| 7b | `v29/tests/test_terminal_barrier.py --live` | `[passed] v29 g4 terminal barrier; cases=43; live=true`（旧 g4 链） |
| 8a | `v29/tests/test_g2_lifecycle_recovery.py` | `[passed] g2-lifecycle-recovery; static_cases=50; live_cases=0; live=no; cleanup=not_applicable` |
| 8b | `v29/tests/test_g2_lifecycle_recovery.py --live` | `[passed] g2-lifecycle-recovery; static_cases=50; live_cases=43785; live=yes; lanes=47; cleanup=pass` |
| 8c | `v29/tests/test_g2_core_matrices.py` | `[passed] g2-core-matrices; static_cases=6345; live_cases=0; live=no; lanes=0; cleanup=not_applicable` |
| 8d | `v29/tests/test_g2_core_matrices.py --live` | `[evidence] m7-core-matrices profile=g2 applied=1,2,3,4,5,7 command=87 coeffect=12 bypass=3630 incomplete=0 static_cases=6345 live_cases=4976`；`[passed] g2-core-matrices; live=yes; lanes=3729; cleanup=pass` |
| 9a | `v29/tests/test_cordis_role_audit.py` | `[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1` |
| 9b | `v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=610; live_cases=266; live=yes` |
| 9c | `v29/tests/test_m2_driver_port.py --live` | `PASS static_cases=128 live_cases=74 mode=live` |
| 9d | `v29/tests/test_settlement_projection.py` | `[passed] v29 settlement projection; cases=130` |
| 10 | `-m v29.migrations accept --profile g2` | 尾两行 `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=2026-12-25T19:47:29Z` 和 `g2_evidence=pass run_id=0a784694-05a2-4337-85d3-e4da9cee90fe gates=8 cases=2585 receipt_digest=24a7eabf3f7ad73c47977af023cd8f563874a4d95a57013947b1f0fea172ce1e coverage_digest=7473d2ec88192eabded0c6cee6790833e645d807ccc97ee1a9022dcbcd3c7cab matrix_row_set_digest=d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`（八门 96/188/82/405/1162/136/493/23，base 2/2/11/7） |
| 11 | `tools/check_g3_regression.py --through G3-S8 --full` | `g3_regression=pass through=G3-S8 gates=26 cases=1318`；`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true`；`g3_aggregate=pass commands=19`（含 `g4_agent_loop`、`g4_agent_loop_live`、`g4_terminal_barrier`、`g4_terminal_barrier_live`、`accept_g2`、`g1_vector_runner`） |

G1 SHA（未变）：`f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`。
stage case 累计 S0 202 / S1 263 / S2 359 / S3 375 / S4 391 / S5 597 / S6 1010 / S7 1155 / S8 1318。

## 3. 32 lanes（`test_g2_successor_ready.py --live`）

精确顺序 R01–R32；`[lane] <原始 ID> pass` 在每格全部断言完成后才发出。

- **R01–R28**：28 格消费矩阵，顺序为 §5 固定序（`{delivery,dispatch,inverse,compensation,execution,cleanup,settlement}`
  × `{open,reconciling,resolved,accepted_unknown}`）。合计 **21 B + 7 P**：
  - 21 B（`open`/`reconciling`/`accepted_unknown`）：第六阶段 `stale/blocked_unknown`，detail `debt_ids` 精确等于同 run 阻塞子集，恰 5 阶段、0 ready。
  - 7 P（`resolved`）：提交 ready，6 阶段，最终 `debt_ids` 为完整快照（含 resolved），ready stage input 的 `blocking_debt_ids=[]`。
  - 混合债子测（同 run 两阻塞 + 一 resolved、异 run 一控制债）在既有格内附加，不增加 28 分母。
- **R29–R32**：4 条真实竞争 lane（两个参与者 + 独立只读 observer，READ COMMITTED，独立 PID）：
  - R29 `debt_barrier.insert_before_barrier`：operator dispute 插入 d 持 run → runtime ready 等 run（`transactionid ShareLock`，tuple lock `v29_cordis.runs`）。
  - R30 `debt_barrier.barrier_before_insert`：runtime ready 发布持 run → operator dispute 等 run。
  - R31 `debt_barrier.resolve_before_barrier`：operator resolve 持 debt → runtime ready 等 debt（`v29_cordis.debts`）。
  - R32 `debt_barrier.barrier_before_resolve`：runtime ready 见 open、拒绝并持 debt → operator resolve 等 debt。
  - S0→S1→S2 顺序由独立只读 observer 证明（不以客户端时刻/事务号/时钟推断）；R29/R30 正式竞争前的
    writer/ready 回滚子测通过且不计入 lane。

**R31/R32 前置来源**：合同 §6.1 的首选 `production_debt_run` 路径经诊断为不可达 —— 真实 fake-tool
异常 → `advance` 写唯一 open execution debt，但 `session_refresh_run` 使 run 停在 `blocked_unknown`
且 `ended_at NULL`（只有该 run 的 open/reconciling 债清空后 run 才发布 `terminal_blocked`），五阶段
barrier 对 `invalid_state` 拒绝。按合同 fallback 条款，在 R29 已证明生产 dispute 入口后，R31/R32 在
另一干净 stage-5 run 上经同一生产 `g4_report_execution_debt` 入口种入 open debt，并记录来源
`production_dispute_after_r29`；**未使用 fixture fallback**。无遗留开放问题：这是已诊断的不可达路径 +
合同允许的解决方式。

**Cluster 装配**：

- **Cluster A `g4r-upgrade`**：g4v2→g4r 升级应用 `[13]`、ledger 精确、坏 ready 被拒（`g4r_upgrade_invalid`）、
  marker 前回滚、no-op 重应用 `[]`。
- **Cluster B `g4r-fresh`**：fresh g4r 应用 12 步、ledger 精确、重应用 `[]`、ACL/execution-dispute/
  debt_resolve 合同、R01–R28（21 B + 7 P）、混合债子测、R29–R32 竞争。

## 4. 清理

两 cluster 从创建起注册 finally；先回收参与者、observer、LOGIN，再销毁可识别 scratch；
逐 cluster 核对 `pg_ctl_returncode=0` 且 `postmaster_pid_absent/root_removed/socket_removed/destroyed`
全 true。最终 `cleanup=pass`（live 末行）。未清理旧 evidence、来源不明资源或生产库。

## 5. 保护回归（全部 exit 0）

- 静态合同/证据：`test_g2_evidence` 405、`test_g2_accept` 60、`test_g2_cross_coverage` 344、
  `test_g2_cross_coverage_v2` 73/62、`test_g2_registry` 48、`test_cordis_port_rewriter` 11；composer 175 functions。
- 契约：`test_contracts` 399（`migration_accept=pass_green`，`vectors_pass=5`）。
- 旧 g4 barrier：`test_terminal_barrier` 9 static / 43 live；`test_g2_lifecycle_recovery` 50 static / 43785 live
  （47 lanes）；`test_g2_core_matrices` 6345 static / 4976 live（3729 lanes）。
- 授权/端口/结算：`test_cordis_role_audit` 4565、`test_m2_command_port --live` 610/266、
  `test_m2_driver_port --live` 128/74、`test_settlement_projection` 130。
- 接受与全量聚合：accept `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6`；G3 回归 26 gates / 1318 cases，
  19 aggregate commands，`execution_sha256_unchanged=true`，G1 SHA 未变。

## 6. 边界与未完成项

- **M8-C 排除**：7 个 ID（`dual_steer.same_key_same_bytes`、`dual_steer.same_key_different_bytes`、
  `dual_steer.different_keys`、`steer_order.steer_before_barrier`、`steer_order.barrier_before_steer`、
  `steer_order.steer_before_resolve`、`steer_order.resolve_before_steer`）保持 `not_run`，本项不调用、不改
  `session_steer`、不发这些 marker、不提供 `--skip-steer`。32+7 并集为历史 39，本项不重跑 39。
- **四个 deferred park** 保持 deferred/not_run，不转 NA、不删分母、不借 fixture 兑现：
  `G2-PARK-DELIVERY-COMPLETION`、`G2-PARK-DEBT-MATRIX`、`G2-PARK-EXTERNAL-INVERSE`、`G2-PARK-FRESH-INSTALL`。
- **M8-R 仅证明 `G2-PARK-SUCCESSOR-READY`**（g4r 链 28+4 格），不表示 delivery completion、后继创建、
  外部发送或外部观测可信化。

## 7. M9 影响（不重算）

M8-R 通过 ≠ M9 重算。历史 M9 保持完全不变：

- 22 行、marked rows、v1/v2 scope、verdict `9/2/4/7`（Core `closed` 9/9，integrated `incomplete`）不改。
- binding-set `819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03`、
  manifest `a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791`
  与本里程碑新增文件（`schema_v2_ready.sql`、`guarded_ready_manifest.json`、`test_g2_successor_ready.py`）
  无绑定关系；`v29/README.md` 是 EXACT 依赖，本次已改为新字节，因此旧记录不证明新树。
- **需要独立的 M9 successor binding revision**：先定 README 最终字节与新增脚本的精确 argv/profile/32 typed lane
  与两条件映射，再审查 selector 全量依赖、模式、排除自引用候选、独立 scope/manifest pins，补缺格/跨 C 盗用/
  静态冒 live/清理/source drift 负例，按原计划 §8–§9 同次重跑 base + 全 supplemental + R。
  本项不执行该 revision，也不把 `.venv/bin/python -m v29.g2_cross_coverage_v2` 冒充新 revision。

## 8. 身份与摘要

| 项 | 值 |
|---|---|
| HEAD | `7be919d9183cae066bb1eb67a0158b01eebf6c3a` |
| tree | `0169c461d0b022bd8f5bc43c112507741b321b48` |
| step 13 (`0013_runtime_successor_ready`) 提取 step digest | `0e967bf28170900d699f3af3c6c08a452964fd54ad60ae906f3f9e720812e3e7` |
| `v29/runtime/schema_v2_ready.sql` sha256 | `837ad0a098bf40b63a8ff795935aaf6b637e3690de01eedccc141a34196d430b` |
| `v29/runtime/guarded_ready_manifest.json` sha256 | `2e32a8b3634081e1f80ad0d8a816e415c7c763379e2b0d3e49bc6841255d896a` |
| `v29/migrations.py` sha256 | `9edfac00911bdbb6ccdf77eca736b505587503f77145a5efaab492e2d4bbe009` |
| `v29/tests/fv2_final_migration_revalidation_harness.py` sha256 | `ff079624926f9cd4de0e15f983c68edf17fef3d730eaaddfed27d5d4964d346e` |
| `v29/tests/test_g2_successor_ready.py` sha256 | `620f4ac5d438569fb8ec66454063751caf91ae2eb7ed4a46c3b01fb2b7e5382e` |
| marked matrix row-set digest | `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487` |
| G1 SHA | `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978` |

## 9. 结论

M8-R 里程碑在计划范围内**实测通过**：32 个唯一 lane（含 4 条真实竞争）全绿，双 cluster cleanup 证明
全 true，§8 验收矩阵与保护回归全绿，两条窄 addendum 已如实记录。这使 `G2-PARK-SUCCESSOR-READY`
在 g4r 链上具备独立 32-lane 证据；但 **integrated G2 未闭合**：M8-C 的 7 格、四个 deferred park 仍未交付，
M9 未被重算（保持 `9/2/4/7`），后续需独立 M9 successor binding revision。
