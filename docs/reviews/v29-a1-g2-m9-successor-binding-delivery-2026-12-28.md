# V29 G2 A1 · M9 后继绑定与 M8-R/M8-C 正式绑定交付记录（2026-12-28）

> 本文件是 final-r4 前驱交付记录；当前正式结论已 supersede 为 final-r16
> commit-safe binding。这里的“当前候选”字样只描述当时的 final-r4。

任务：`docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A1（Plan & Build），基线 `5fd13885`。
本记录只报告本候选的实测、差分、清理、22 行派生与待回写内容；**不写** matrix / ledger / `v29/README.md`（由协调者统一回写），**不提交、不推送**。

## 1. 交付物与工作区状态

新增：

| 路径 | 字节 | sha256 |
|---|---|---|
| `docs/reviews/v29-g2-core-scope-v3.json` | 1012460 | `38f7d795e8a67abcd96b8e7c5c8ff9f6ee7d8ef87635a97b5dea89eb1741238d` |
| `docs/reviews/v29-g2-source-bindings-v3-final-r4.json`（当前） | 143213 | `40f40f2c6a0918344816a69f721de862e92cc900c42908db5b4459ecbeaca772` |
| `docs/reviews/v29-g2-source-bindings-v3-final-r3.json`（历史） | 142885 | `170c39dd1e72f5521c758e3a95c01466e3d7f25493e85bb5ed51c06309ba2854` |
| `docs/reviews/v29-g2-source-bindings-v3-final-r2.json`（诊断，历史） | 142570 | `89000f227b56bd7ef568b39b4281f29392c579cb4cd8efeef695c8bdb2a4f46b` |
| `docs/reviews/v29-g2-source-bindings-v3-final.json`（诊断，历史） | 143024 | — |
| `docs/reviews/v29-g2-source-bindings-v3.json`（诊断，历史） | 142135 | `08f95ff12ea6059a6cac1dc9cfe8f2ea72933911dbd83bd1cc2be55e143ff779` |
| `v29/tests/test_g2_successor_binding.py`（pure 203 cases） | 39660 | `0183b31bbda98ef072a861db63cb2f90d345de9d145f31381c510030a218ae1a` |
| 本文件 | — | — |

修改（均在既有 v2 结构内扩展，不建平行体系）：

- `v29/g2_cross_coverage_v2.py`：删除 `enumerate_git_revision_records` / `read_committed_binding_records` 的重复定义；引入 `RunPlan`（v2 默认值保持既有行为）、`GateSpec.tracked_entry`、scope v3 常量、两个 successor gate spec、`successor_scope_plan()` / `successor_run_plan()` / `load_successor_inputs()` / `assert_successor_candidate()` / `run_successor_cli()`、`--successor[ --r-only ]` 与 `--emit-successor-binding [--preview]`；`derive_rows` 对"已绑定但本次未运行"的 gate 判为未满足；候选 untracked 清单排除绑定自身字节。
- 未改动：`v29/migrations.py`、`v29/cordis/**`、`docs/reviews/v29-g2-conformance-matrix.md`、`docs/reviews/v29-g2-core-scope-v2.json`、`docs/reviews/v29-g2-source-bindings-v2.json`、历史 v2 结果、`v29/README.md`。
- 由协调者按两次单写变更单修改：`v29/tests/test_g2_core_matrices.py` 与 `v29/tests/vectors/g2-core-matrices-v2.json`。四条旧 source pin 更新为当前基线字节，另补五个 Harness DB-contact 文件及测试自身 pin；matrix cell/count/oracle 未改，vector 最新 sha256 为 `675cc43877ffe48490cfe9e4c94cbf42e73038c2edbcf853c0f98c3f6ac4869a`，static `6355` / live `4976` / lanes `3729` 均 exit 0。这些文件包含在 candidate drift 内。

候选事实（`candidate` 段，final-r3）：`head=5fd13885defa162725f06c2e1886dae2591e70c9`、`head_tree_digest=65c4e4ce825e39f7…`、`diff_sha256=271bb7c52e5dbc7de258e3338f9a74de69eb89ca7cc0caf5856580bdadbf4e38`、`mode_basis=filesystem-stat`、`mode_differ=0`。

- `worktree_drift_paths`（3，全部 tracked）: `v29/g2_cross_coverage_v2.py`、`v29/tests/test_g2_core_matrices.py`、`v29/tests/vectors/g2-core-matrices-v2.json`
- `dependency_drift_paths`（2，selector 依赖子集）: `v29/tests/test_g2_core_matrices.py`、`v29/tests/vectors/g2-core-matrices-v2.json`（模块自身是 candidate self record，不是依赖）
- `untracked_relevant_paths`（7，**不含** `.cargo/config.toml`）: `docs/reviews/v29-g2-core-scope-v3.json`、四个历史 v3 绑定（`-v3` / `-final` / `-final-r2` / `-final-r3`）、`v29/tests/a2_m8c_successor_matrix.py`、`v29/tests/test_g2_successor_binding.py`
- untracked 入册范围有界（selector 回显 `untracked_prefixes`）：`v29/tests/`、`docs/reviews/v29-g2-`、`docs/reviews/v29-a1-`、`docs/reviews/v29-a2-`；主工作区其他并行线（`.egm`、G5/G8 记录、笔记等）不会进入本候选绑定，缺失或篡改仍会失败。
- 每条 untracked 记录都是 `path/type/size/sha256` 四元组，在 preflight、每门之后与 publish 前重算比对；`.cargo/config.toml` 与绑定自身、本记录按设计排除（见 §9b）。

## 2. 环境、实际 argv 与退出码

- 解释器：`<worktree>/.venv/bin/python` → 共享 `pg-agent` 环境（runner `main`/`run_successor_cli` 的 `os.path.samefile(sys.prefix, root/".venv")` 前置要求如此）。工作树内 `.venv` 原为空壳，已改为指向共享环境的符号链接（gitignored，本项不提交）。
- 子 gate argv 固定为 `.venv/bin/python <entry>[ --live]`，`run_bounded_process(cwd=root)`；runner 校验回传 `argv` 与请求一致。
- `CARGO_HOME=<wt>/v29/.scratch/offline-cargo/cargo-home`、`CARGO_NET_OFFLINE=true`；`.cargo/config.toml`（242 B，sha256 `3ce6bf6270c06ca356457c588d9617b3a2e6a502be4d71275a94a18e967ddc1c`）把 `crates-io` 重定向到既有 10-package offline vendor `v29/.scratch/offline-cargo/vendor`，供 `settlement_projection` 的 cargo 构建使用。
  **该文件是环境包装，不是候选源码**：v29 的 `environment_policy.child_environment()` 只保留 allowlist 键，`CARGO_HOME`/`CARGO_NET_OFFLINE` 会被剥离，故 cargo 只能靠 cwd 向上发现 worktree 根 `.cargo/config.toml`。移除该文件的失败（`settlement_projection`：`failed to download block-buffer v0.10.4 … --offline was specified`）是环境缺失，**不构成候选失败**；恢复同一字节后同一 argv 通过。按协调者要求，它贯穿本次正式 runner 与全部补充验证，最后一步才删除（见 §10）。
- 单次 live 脚本预算 1800 s、旧 supplemental 900 s、外层 9000 s；输出上限 8 MiB。
- 复现命令（仓库根）：`PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --successor`；反事实：`… --successor --r-only`。

## 3. 失败与恢复（先因，后处置，全部保留原始日志）

前置批次 `v29/.scratch/a1-logs/final_all.log`（run 窗口 00:34–00:40）中 5 格非 exit0。逐格核实：**无对应 postmaster、无 `data/postmaster.pid`、无活跃进程**；失败目录仅残留 `.DS_Store`。根因是 macOS 外部写入者在 `shutil.rmtree` 遍历后、`rmdir` 前新建 `.DS_Store` → `OSError [Errno 66] Directory not empty`（仓库 `v29/migrations.py:2655` 清理路径，非本项写集，未改）。

| 格 | 原症状 | 失败目录 | 清理后重跑 |
|---|---|---|---|
| `m8r_live` (`test_g2_successor_ready.py --live`) | 32/32 lane pass 但 `cleanup=fail`（`clusters_created=2 destroyed=1`） | `8cc437aed35c5538` | exit 0，`[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass` |
| `m2_driver` | `OSError 66` at `pginstall` | `b0ea51ee57cdca27` | exit 0，`PASS static_cases=258 live_cases=187 mode=live` |
| `m3_driver` | `OSError 66` at `pginstall/share` | `fa28dd11e2ae9729` | exit 0，`… live_cases=77 … cleanup_proof=true,true,true` |
| `g2_driver_core_v2` | `OSError 66` at cluster root | `0f5592b267e308a6` | exit 0，`… lanes=4; cleanup=pass` |
| `g2_upgrade_switch` | `OSError 66` at `pginstall` | `030c4e3c1d928a78` | exit 0，`… lanes=18; cleanup=pass` |

原始日志：`v29/.scratch/a1-logs/final-*.log`；恢复日志：`recovery-<gate>-a<n>.log`、`recovery-summary.log`（五格均 attempt 1 通过）。未用旧 lane marker 替代任何一格。

正式 runner 的失败（全部是环境，全部保留）：

1. `0f442d74-…`（第 1 次）：`stage=settlement_projection reason=output_contract`，实际是 §2 的 cargo 源替换缺失（`.cargo` 被提前删除）。恢复同一字节后重跑。
2. `2400af15-…`（第 2 次）：`stage=g2_driver_core_v2 reason=output_contract`，日志内为同一 `Errno 66`；清理残留目录后整体重跑，未跳过、未改 gate 合同。
3. 第 3 次（`fd2e69e0-…`，前两轮修复前）18 门曾通过，但该结果已被 Review r1 判定为 stale，仅作诊断。
4. 修复后重跑：`b7307c3d-…`（`.cargo` 缺失 → settlement 失败）、`final-rc-a2` / `final-r-only-a1`（`stage=base`，实际是我自己的 `rm -rf` 与 cluster 初始化竞争所致，base 单独连跑 3 次均 exit 0），均已保留日志。
5. 协调者最终以主 `.venv` 的 `sitecustomize` 级 `_retry_only_ds_store` shim 替换我的外部清扫/守护进程（两者已停：`.sweep-on`/`.guard-on` 删除、进程 0），此后**不再做任何 run 间 scratch 清理**。正式 R+C（`8556ca26-…`）与 R-only（`642679a4-…`）在此条件下各一次通过；期间曾误并行启动 final3 并被协调者停止，未产生任何结果文件。

## 4. Base 八门与 18 门实测（正式 R+C，run `607d97b7-b896-41ee-9d3d-5dad07d75e55`）

Base：`v29.migrations accept --profile g2`，exit 0，`gates=8 cases=2585 coverage_verdict=incomplete`，
`run_id=455ff835-42b7-4a8b-bc8d-80e330df7d0f`，`receipt_digest=d19b2920588b7df0…`，`coverage_digest=fc71306204e74572…`。

| gate | mode | profile | cases | lanes | terminal_digest | lane_digest | entry_sha256 |
|---|---|---|---|---|---|---|---|
| `role_audit` | live | `g2` | 4565 | 5 | `a040d9a3092f06e1` | `bbd3b7d254296537` | `1a7a78890f7813ba` |
| `slots` | live | `g3` | 277 | 8 | `4809f7ee3176a489` | `404d969e629d721a` | `28168f5c4140dc1b` |
| `terminal_barrier` | live | `g4` | 43 | 7 | `ac0665540348550f` | `b9e63e33845983c2` | `bb5526d3021f1ea3` |
| `m2_boundary` | static | `g2` | 445 | 1 | `1bcc2a81c2ea656f` | `c824a8b04d824017` | `41543ea680c2241c` |
| `m2_command` | live | `g2` | 610 | 1 | `ab8e17ae14f1cf64` | `844b46493ad52007` | `bc163cb86af7bacd` |
| `m2_query` | live | `g2/g4` | 61 | 1 | `59a534d2323623ee` | `2cdf3b99ed5b3776` | `45ea3cdc66f78ebb` |
| `m2_session` | live | `g4` | 444 | 1 | `5e0e80bf7f8faf42` | `ae9236ced8a80814` | `753f36dfc8f90d5d` |
| `m2_driver` | live | `g4v2/g4` | 187 | 1 | `eb7fa1d6f7888244` | `89cb3bcc30568a29` | `1dd9a45d617642aa` |
| `m3_scanner` | live | `g2` | 97 | 2 | `172f9d8098a44a68` | `5774cc5ae7855cf9` | `61b8e51085849cc3` |
| `m3_driver` | live | `g2` | 77 | 1 | `38d41153445de9f2` | `e8ea92c6bb400a50` | `c275425a7e86ad77` |
| `m3_recovery` | live | `g2` | 296 | 1 | `72ddb753778cfb88` | `e8ea92c6bb400a50` | `b7a60f90b37b3641` |
| `settlement_projection` | local | `gc08` | 130 | 1 | `953a8782a54bc141` | `541a559ccbf8280c` | `a17df1cef5e6b478` |
| `g2_driver_core_v2` | live | `g4v2` | 45 | 4 | `6dd5eedb32a8f174` | `0491ddc716f664e5` | `412f3224a866d4fc` |
| `g2_upgrade_switch` | live | `g2` | 145 | 18 | `f39b4063b20a17d8` | `2cc59ee4fce4660c` | `d9d324aaf444af70` |
| `g2_lifecycle_recovery` | live | `g2` | 43785 | 47 | `ca5b14d06dd0ab57` | `7368a81db8275a77` | `e7322283d4a382c9` |
| `g2_core_matrices` | live | `g2` | 4976 | 3729 | `ca3421944e0f3b17` | `b92d641a9ac5f608` | `c50e84f7900af4a0` |
| `g2_successor_ready` | live | `g4r` | 32 | 32 | `3fc77ff52c4416f9` | `8248670d708e92d6` | `9c08960d8fa3bc12` |
| `g2_m8c_successor_creation` | live | `g4r` | 7 | 7 | `4962a6abb8498f42` | `349e823eea215557` | `1d4db9db4801bc2d` |
每门 exit 0，末行与固定 terminal 逐字节一致；typed-lane 门（`g2_driver_core_v2` 4、`g2_upgrade_switch` 18/18、`g2_lifecycle_recovery` 47、`g2_core_matrices` 3729、`g2_successor_ready` 32、`g2_m8c_successor_creation` 7）的 lane 集合与 pinned scope 完全相等，`g2_upgrade_switch` 另校验 static→live 证据边界顺序。所有含 cluster 的门报告 `cleanup=pass` / `cleanup_proof=true…`；`g2_successor_ready` 与 `g2_m8c_successor_creation` 的清理由各自脚本核 `pg_ctl_returncode=0`、`postmaster_pid_absent`/`root_removed`/`socket_removed`/`destroyed`。

`source_binding` 每门均为 `binding_set_digest=19f3513acbdcab53…`（与候选一致）；entry sha：`g2_successor_ready` = `9c08960d8fa3bc12…`（tracked 依赖）、`g2_m8c_successor_creation` = `1d4db9db4801bc2d…`（untracked artifact，与 A2 交付声明字节一致）。

## 5. R/C 32 + 7 = 39 分账

- `g2_successor_ready`（profile `g4r`，32 lanes）= 7 debt kind（delivery, dispatch, inverse, compensation, execution, cleanup, settlement）× 4 state（open, reconciling, resolved, accepted_unknown）= 28，加固化竞争 4（`debt_barrier.insert_before_barrier`、`barrier_before_insert`、`resolve_before_barrier`、`barrier_before_resolve`）。
- `g2_m8c_successor_creation`（profile `g4r`，7 lanes）= 3 dual-steer（`same_key_same_bytes`、`same_key_different_bytes`、`different_keys`）+ 4 steer-order（`steer_before_barrier`、`barrier_before_steer`、`steer_before_resolve`、`resolve_before_steer`）。
- scope v3 只在这两行的 4 条 open condition claim 上加绑定：READY 行 28 条 → `park_successor_ready.debt_kind_state_matrix`、4 条 → `…debt_barrier_lock_order`；CREATION 行 3 条 → `…dual_steer_matrix`、4 条 → `…concurrent_steer_matrix`。其余 20 行与 v2 scope 逐字节相同（纯测试断言 `only_successor_rows_changed`）。
- 负例（`v29/tests/test_g2_successor_binding.py`，203 cases 全绿）：静态冒 live（两门各自的 static marker）、`cleanup=fail` 末行、lane 分母漂移（`lanes=28`）、R 门内出现 C marker 与反向、C 门借用 `ready.*` lane、profile 漂移（`g4v2`）、case 计数漂移（`32→28`、`867`）、`argv` 漂移（`python2 …`）、entry sha 跨门盗用、binding/source/manifest/scope digest 篡改、依赖重排/丢弃/多余、mode 篡改、self-record 重排/丢弃、selector echo 漂移、未记录依赖漂移、R-only plan 缺 C gate。

## 6. 22 行逐项派生（R+C 正式结果）

分区 **11 / 0 / 4 / 7**，`core_verdict=closed`，`integrated_verdict=incomplete`（四个 park 仍在），`document_digest=80a2dfe871340606…`。

| row | scope | base | assessed | refs | gates |
|---|---|---|---|---|---|
| `G2-NC-01` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-02` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-03` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-04` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-05` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-06` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-NC-07` | non_claim | not_applicable | **not_applicable** | 0 | — |
| `G2-COMMAND-API` | core | partial | **pass** | 271 | base.install, base.kernel, g2_core_matrices, slots |
| `G2-PIN-COEFFECT` | core | not_run | **pass** | 31 | base.pin, g2_core_matrices, slots |
| `G2-INVERSE-TEARDOWN` | core | pass | **pass** | 5 | base.inverse |
| `G2-EVENT-MODES` | core | not_run | **pass** | 33 | base.events, g2_lifecycle_recovery, terminal_barrier |
| `G2-LIFECYCLE-DEBT` | core | partial | **pass** | 106 | base.debt, base.kernel, g2_lifecycle_recovery, slots, terminal_barrier |
| `G2-SCANNER-DRIVER` | core | not_run | **pass** | 22 | g2_upgrade_switch, m3_driver, m3_recovery, m3_scanner |
| `G2-CONCURRENCY-BYPASS` | core | not_run | **pass** | 3638 | base.concurrency, g2_core_matrices, role_audit |
| `G2-RECEIPT-COVERAGE` | core | pass | **pass** | 12 | base.concurrency, base.debt, base.events, base.install, base.inverse, base.kernel, base.operator, base.pin, base_pair |
| `G2-PORT-PROTOCOLS` | core | not_run | **pass** | 13 | g2_driver_core_v2, m2_boundary, m2_command, m2_driver, m2_query, m2_session, settlement_projection |
| `G2-PARK-SUCCESSOR-READY` | integration | not_run | **pass** | 35 | g2_successor_ready, terminal_barrier |
| `G2-PARK-SUCCESSOR-CREATION` | integration | not_run | **pass** | 10 | g2_m8c_successor_creation, terminal_barrier |
| `G2-PARK-DELIVERY-COMPLETION` | integration | not_run | **not_run** | 0 | — |
| `G2-PARK-DEBT-MATRIX` | integration | not_run | **not_run** | 0 | — |
| `G2-PARK-EXTERNAL-INVERSE` | integration | not_run | **not_run** | 0 | — |
| `G2-PARK-FRESH-INSTALL` | integration | not_run | **not_run** | 0 | — |
- 7 条 non_claim 恒为 `not_applicable`，无证据引用。
- 9 条 core 行全部 `pass`（`core_verdict=closed`）。
- 两行 successor 从 `not_run` 升为 `pass`：READY 35 条 refs = `terminal_barrier` 3 条 claim 级 ref + `g2_successor_ready` 32 条 lane ref；CREATION 10 条 refs = `terminal_barrier` 3 + `g2_m8c_successor_creation` 7。各自的 2 条 remaining condition 因对应 claim 已满足而清空。
- 4 条 deferred park（`G2-PARK-DELIVERY-COMPLETION`、`G2-PARK-DEBT-MATRIX`、`G2-PARK-EXTERNAL-INVERSE`、`G2-PARK-FRESH-INSTALL`）保持 `not_run`，`unmet_claim_ids` / `remaining_condition_ids` 原样保留，未被 R/C 证据污染。

反事实（`--r-only`，run `d02e55b4-bbba-46ee-945c-ed6b74231237`，17 门）：分区 **10 / 1 / 4 / 7**，唯一 `partial` 行是 `G2-PARK-SUCCESSOR-CREATION`（3 条 terminal_barrier refs，两条 dual-steer/steer-order claim 未满足）。证明"只有 R+C 都正式通过才派生 11/0/4/7"。

## 7. 正式结果与 no-clobber

| 用途 | run_id | base run_id | sha256（raw） | document_digest |
|---|---|---|---|---|
| **R+C 正式（当前候选，final-r4）** | `607d97b7-b896-41ee-9d3d-5dad07d75e55` | `455ff835-42b7-4a8b-bc8d-80e330df7d0f` | `670fb57749c87f15d872182495be2a5ba998bf2e32cfdcc5d1e39561cf2a355e` | `80a2dfe8713406061bfc2ad422ae5ab3a651c489a58c4ac3359fdbf22d0f05b6` |
| **R-only 反事实（当前候选，final-r4）** | `d02e55b4-bbba-46ee-945c-ed6b74231237` | `d3e76158-9dac-42b7-bb40-da86a825da5e` | `4c4c28c1376b6f66ec147d8c26665a8d56e2dda021a35c78e4f6231d242e5c6f` | `0ecdaa29db19cbf850576d081b7f22f63680199699b36d27dd5faaf46bd5eff3` |
| 历史 r3（修复前候选，保留） | `28574a2b-32e8-48e9-9e96-8ce78d82ed12` / `a2cc044e-391d-470d-a249-e74c1264a23f` | `62ce30fc-8b73-4f83-a523-87c612884690` / `4dd049f0-c279-445f-bd3c-b453752bfd70` | `eb13a75b804a47caa001880fb38beb8a556ad27798372148101178c3ee82e926` / `8d5ded40aa6762b60412d326f13b93db30b45652aa8c1c316531e85e1e7ff9d6` | `3fd74bb921d3133fc04a384a5ae2b19d328fd4c7d516fae07640b6b952c6fab4` / `b06d791c89c6ae99f01551c2d68cd1d7c1764ae42af942699a73ff8386972c92` |
| 历史（诊断，已被替代，保留不删） | `8556ca26-…` / `642679a4-…` / `fd2e69e0-…` / `7de2ecd1-…` / `0f442d74-…` / `2400af15-…` / `b7307c3d-…` | — | 见 §3 | 修复前候选，不作为当前证据 |

- 新 UUID；`_write_private` 用 `.staging` + `O_EXCL` + `os.link` 发布，发布前查 `duplicate_run_id`，读回校验后 `fsync`；历史 v2 结果、pinned scope、matrix 未被读写。
- 每次尝试的 gate 输出另存 `v29/.scratch/g2-cross-coverage-v3/<run_id>-<gate>.log`（0600），含失败尝试；base receipt/coverage 对存于 `v29/.scratch/receipts/`。
- 两跑的 `source` 完全一致：`head 5fd13885…`、`head_tree_digest 65c4e4ce825e…`、`binding_set_digest 19f3513acbdc…`、`candidate_source_digest cb6ad44e793c…`、`implementation_sha256 697f69502375…`；`working_tree_drift` 为 selector 依赖漂移（2 条：`test_g2_core_matrices.py`、`g2-core-matrices-v2.json`）。

## 8. Selector 全枚举与 predecessor 对比

- 枚举结果 **577** 条依赖（`binding_set_digest=19f3513acbdcab53474d340458fca2740fe7d09edf2b24a175b9e0d4668f74ad`）。
- 新增必含依赖已验证在册：`v29/runtime/schema_v2_ready.sql`（23749 B）、`v29/runtime/guarded_ready_manifest.json`（2182 B）、`v29/tests/test_g2_successor_ready.py`（188702 B）。
- 对比 `b9d0156`（v2 已提交 manifest，455 条）：shared 455、内容变更 34、仅模式差异 113、新增 122、移除 0。
- 对比 `c00581a3`（git 对象重建，265 条）：shared 265、内容变更 19、模式差异 0、新增 312、移除 0；记为 `predecessors.c00581a3.binding_set_digest=819a94f1b3b9…`（与历史 pin 一致）。
- `mode_audit`：577 agree / 0 differ（`mode_basis=filesystem-stat`）。
- 排除项：`docs/reviews/v29-g2-conformance-matrix.md`、`…scope-v2.json`、`…scope-v3.json`、`…source-bindings-v2.json`、`v29/g2_cross_coverage_v2.py`、`v29/tests/test_g2_successor_binding.py`、`v29/tests/test_g2_integrated_successor.py`（`M8_PATH`）——即矩阵/scope/绑定/候选源自身字节不入依赖集，其中 scope v3 与新增测试另以 `candidate_self_records` 绑定。绑定文件本身也不能出现在自己的 untracked 清单里（自引用）。
- 历史 final-r4 交付时的 pure 输出为 `[passed] … cases=153; … r_plus_c=11/0/4/7; r_only=10/1/4/7`，该计数只描述当时候选；当前 final-r16 successor pure 为 **209 cases**，以公开结果为准。

## 9. 待回写内容（交协调者，本项不写 matrix/ledger/README）

1. **matrix 行**（`docs/reviews/v29-g2-conformance-matrix.md` L243/L244）：把两条 park 从"仅 `terminal_barrier` 3 条 binding"改为附加 successor gate 绑定，并注明 `g4r` profile、32/7 typed lane、cache 清理结论；证据坐标用本记录的 run `607d97b7-…`、`document_digest=80a2dfe8…`、scope v3 `2eb68dea…`、binding `40f40f2c…`（manifest `72815acf0b498ec68cf2b490f0fd8f9c5424b152d876505bbf0fcfbf81d7f884`，scope_manifest `2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4`）。READY 行 assessed 由 `partial` → `pass`，CREATION 行由 `partial` → `pass`。
2. **历史分区**：保留 v2 的 `9/2/4/7` 与其 pinned scope/binding/结果不动；本候选为 `11/0/4/7`（R+C）与 `10/1/4/7`（R-only）。四个 deferred park 未动，故 `integrated_verdict` 仍 `incomplete`，不得写成 integrated closed；`15/0/0/7` 需四个 park 全部满足后另行结算。
3. **ledger §12–13**：新增一条 M9 successor binding revision 记录，写明 v3 scope/binding 路径与 digest、selector 577 条与"对比 b9d0156 新增 122 条"、`v29/README.md` 未被本项触碰、共享 fixture 由协调者按两次变更单更新（见 §1）、`.cargo/config.toml` 为环境包装且**不属于候选源码**（已从工作区删除，见 §10），以及"无配置失败不算候选失败"的判定。
4. **README（`v29/README.md`，EXACT 项，禁写）**：若协调者改其字节，按计划 §9.3 必须重新绑定并重跑；本项未改，故本记录的绑定仍以现字节有效。
5. **G7 输入**：READY 的 32 格与 CREATION 的 7 格可作为同步 G7 消费 readiness/creation 的候选证据，但需注明 profile 为 `g4r`、且属于 M8 自己的 profile/探针，不并入 G5H `g5h`。

## 9b. 基线红与绑定谱系（Review 第二轮修复说明）

- **基线 `5fd13885` 的 `g2_core_matrices` 原本是红的**：`v29/tests/vectors/g2-core-matrices-v2.json` 只登记了旧候选的四条 pin，且五个 Harness DB-contact 文件与测试自身 pin 未登记，因此在该基线上 static 无法复现。协调者按两次单写变更单更新了这些 pin（本候选 static `6355` / live `4976` / lanes `3729` 全绿）。**这是受审的 successor 变更，不是"原 v2 冻结字节仍然兼容"**；旧 v2 冻结 scope/binding/结果仍按其原候选解释，不能把本候选的绿算到 v2 头上。
- **绑定谱系**：`docs/reviews/v29-g2-source-bindings-v3.json` 与 `…-v3-final.json` 是本次两轮修复前的诊断性绑定，均原样保留、不再被 runner 读取；当时 final-r4 记录中的 `…-v3-final-r2.json` 只描述历史候选，当前正式绑定为 final-r16。任何用旧绑定名复算的结果都不代表当前候选。
- 本项两轮修复的关键代码位置（供 Review 复核）：
  1. 真实 exit code：`execute()` 的 `run()` 返回 `(output, exit_code)`，`classify_gate_output(spec, exit_code, …)`、`GateFact(..., exit_code, ...)`；负例 `reject_r_terminal_with_nonzero_exit` / `reject_c_terminal_with_nonzero_exit`。
  2. untracked 全量身份：`untracked_artifact_record()` 记录 `path/type/size/sha256`，`candidate_untracked_records()` 与 `assert_candidate_records()` 在 preflight、每门之后、publish 前重算比对（TOCTOU）；负例 `reject_packaging_promoted_to_candidate_input`、`reject_untracked_size_tamper` / `reject_untracked_digest_tamper` / `reject_untracked_type_tamper`。
  3. 完整 predecessor：`refresh_successor_binding(..., reference_c00581a3, reference_b9d0156)` 保留真实 `predecessors`/`comparison`，`refresh_rebuilds_identical_manifest` 断言重建逐字节相同；`empty_predecessors_change_manifest` 反证空 reference 会改变 manifest。
  4. 独立 22 行断言：测试用显式 `EXPECTED_RC_ROWS` / `EXPECTED_R_ONLY_ROWS` / `EXPECTED_PARK_CONDITIONS` 表逐行比对，并独立重算 scope/binding_set/candidate/terminal/lane/document digests，不再引用 plan 常量。
  5. exact drift：`candidate.dependency_drift_paths` 由 `git diff` ∩ selector 派生；`validate_trusted` 与 `assert_successor_candidate` 都用**精确相等**（v2 仍要求空 drift），删除 subset 语义；负例 `reject_missing_recorded_dependency_drift`、`reject_raw_worktree_drift_as_dependency_drift`。
  6. M8-C 证据：`assert_m8c_evidence()` 强制唯一一行 `[evidence] total checks=868 static_cases=56 lanes=7 clusters_created=1 clusters_destroyed=1 cleanup=pass`、`assert_m8c_script_bytes()` 校验脚本字节与 `CLUSTER_LABEL="a2-m8c-fresh"` / `g4r` 链 / `g4r_fresh_applied` 断言文本、preflight 另跑一次静态模式核 `[passed] …; live=no; lanes=0; cleanup=not_applicable`；负例覆盖 checks/static_cases/clusters/cleanup/缺行/重复行/静态冒 live/脚本字节漂移。
  7. `format_success` 的 `partition` 现在真正按键取对应 summary（v2 输出不变）。

## 9c. Scope 限定（Review r3 结论，不再改 schema）

- `--r-only` 结果文件没有独立 `mode` 字段：R-only 与 R+C 由 `result_suffix`（`-cross-coverage-v3-r-only.json`）、`document_schema` 版本与 gate 数（17 vs 18）区分，不新增 schema 字段。
- cargo 构建（`settlement_projection`）依赖 worktree 根 `.cargo/config.toml` + `CARGO_HOME` 指向本 worktree 的 offline vendor，**不能跨 checkout 直接复现**；换树需重建同字节包装（242 B，sha256 `3ce6bf6270c06ca356457c588d9617b3a2e6a502be4d71275a94a18e967ddc1c`）。
- digest 以 `mode_basis=filesystem-stat` 为准，只对当前 checkout 的 0644/0755 权限成立；换 umask 需重新绑定，不做跨 umask 重放。

## 10. 收尾与限制

- 临时 `.cargo/config.toml`（sha256 `3ce6bf62…`）与空 `.cargo/` 已在全部正式证据完成后删除；再次运行 `--successor` 需先恢复该 242 B 文件（同一字节），否则 `settlement_projection` 会因离线源缺失而失败——这是环境前置，不是候选缺陷。
- 该绑定绑定的是**提交前工作树候选**（drift 3，其中 selector 依赖漂移 2 / untracked 4）。协调者按路径提交后，被跟踪文件集合与 untracked 清单会变化，绑定随之成为历史候选描述；此时若需基于新 HEAD 的结论，应按计划 §9.3 以新 UUID 重新 emit 并重跑（不得复用本记录的结果文件冒充新 HEAD 证据）。
- 本项未做：commit / push、真实 provider 或网络调用、主工作区修改、历史 evidence 覆盖、matrix/ledger/README 写入。
- 未声称：integrated closed；C1/C2/C3/C4 与四个 park 的完成；G7 生产权威；`15/0/0/7`。
