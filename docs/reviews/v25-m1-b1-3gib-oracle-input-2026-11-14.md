# B1 RSS 3 GiB — Oracle 输入报告（只读窄调查）

**状态**：`READ_ONLY_AUDIT / IMPLEMENTATION_OPEN / NO_PRODUCTION`。本轮未运行生产、finite、测试、PG、ps/GONE/signal、cleanup probe 或联网；未改源码、预算、私有包、冻结文档与既有记录；仅新建本文件。授权修约见 `docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md`（`M1-ADJ-B1-RSS-3GIB-20261114`），新值 3221225472 B。

## 0. 身份与基线

- worktree `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`（M0 baseline）。B1 source/gate/test 在当前 worktree 为未跟踪工作区字节；identity 以字节/pins 为准，不以 HEAD 内容为准。
- 当前 B1 source：**750 文件 / aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`**（ruling §1 与 lanes-v05 一致）；closure46；DP2 v5 静态已接受：`prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/ROOT-DP2-ACCEPTANCE-v5.json` = `ROOT_ACCEPTED_DP2_CURRENT9691_STATIC_CLOSURE`，但 `launch_authorized_by_this_receipt=false`、FULL1/FULL2_unlocked=false、B1_release=false。
- **关键**：该 DP2 receipt 的 constraint 明列 “No source or frozen/guard/budget/Q/acceptance changes”。3 GiB 是 guard/budget 变更，故 9691 的 DP2 runtime 资格不能沿用；静态逻辑、689、三函数、reader 逻辑可复用（见 §1.4）。
- 唯一当前 P 失败：`prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/lanes-v05/prefix/run-01/`（candidate 9691，2026-11-14 12:58）。独立失败 final 在 `v25-m1-b1-original-prefix-independent-20261114-bf4lrecd/actual-failure-avzqf8pb/final-01/`，root 窄收据在 `v25-m1-b1-prefix-failure-root-acceptance-20261114-01/`。旧 `v25-m1-b1-validation-preparation-20261113-01/finalized/prefix-03`（749/`e14a181b…`）是**历史旧失败**，不是本轮失败，其 line 144/资源数字不得替代当前记录。

## 1. 实际 owned/inner 预算的硬编码与传播

### 1.1 源码（唯一强制点）

| 域 | 位置 | 现内容 |
|---|---|---|
| GIB 常量 | `v25/harness/m1_b1_process.py:17` | `GIB = 1024**3` |
| inner group 上限 | `v25/harness/m1_b1_process.py:18-20`（`LIMITS`） | `group_rss_bytes=2 * GIB` |
| inner 执行点 | `v25/harness/m1_b1_process.py:674` | `row['group_rss_bytes'] > limits['group_rss_bytes']` → `b1_resource_group_rss`；`<=` 即通过 |
| owned 上限记录 | `v25/harness/m1_b1_outer.py:633` | `limits=dict(..., owned_rss=2*GIB, ...)`，写入 `guardian-capability.json` |
| owned 执行点 | `v25/harness/m1_b1_outer.py:752` | `resource_required(rss <= 2 * GIB, 'b1_guardian_rss_resource')`；`rss` 为该 tick 的 guardian+worker+已登记组/live parent 之和 |
| 磁盘/墙钟（不变） | `v25/harness/m1_b1_outer.py:632-634,750`；`m1_b1_process.py:18-21` | start 13 GiB、free floor 8 GiB、scratch 6 GiB/abort 5.5 GiB、wall 14400/14430 s、output 32 MiB |

注意：outer 的 `limits.owned_rss` 只是 capability 声明；真正判定是 `:752` 的同一 `2*GIB`。inner 的 `limits` 不是从 lane spec 传入，而是运行期从 `m1_b1_process.LIMITS` 取。

### 1.2 profile 与私有 lane

- `v25/gate/b1_build_profile.json`：**无 RSS 字段**（仅有 `b1_resource_measurement_version: 2` 等）；当前 SHA256 `bc3f56dd7ae35dd5…`。3 GiB 不必改 profile 字节；但 `candidate_key` 含 source aggregate，故 candidate 会变。
- `lanes-v05/{prefix,full1,full2}/LITERAL-SPEC.json`：`budget.inner_rss_bytes` 与 `budget.owned_rss_bytes` 均 `2147483648`；`source_aggregate=9691…`、`source_count=750`、status `STATIC_CURRENT9691_NOT_RUNTIME_RELEASED`。
- `lanes-v05/*/ROOT-OWNER-LAUNCH.json`：`limits.*` 同组旧值；`state=STATIC_ONLY_NOT_ADMITTED`、`release_exists=false`。
- `lanes-v05/prefix/preflight-01/FROZEN.json`：`budget` 同旧值；`free_bytes=15809896448`；`pg_owner_before='NONE'`。
- DP2 级 `recipes/SOURCE-FINALIZATION.json`：`budgets` 同旧值。
- **私有 validator 只执行磁盘项**：`lanes-v05/prefix/ROOT-OWNED-VALIDATION.py:57`、`PREPARE.py:79` 只核 `budget.start_free_bytes`；没有任何 `owned/inner` 相等断言。`PREPARE.py:123` 另有硬编码 `pg_owner_before='NONE'`。
- lane payload 是 outer 源文件的字节副本：`lanes-v05/prefix/LITERAL-SPEC.json` 的 `payload = v25/harness/m1_b1_outer.py`，`size 59308 / sha256 a6f7eb71a0686c8e10c5…`（与当前文件一致）。因此只改仓库源码不会自动改变已构建 lane；lane 必须重建才能带上 3 GiB。

### 1.3 reader/schema

- `m1_b1_phase_facts.py:292,311` 只转存 `owned_rss_bytes`/`group_rss_bytes`，无阈值。
- DP2 的 `DELIVERY-SCHEMA.json`、`reader-controls-v4.py`、`supplemental-reader-v2.py` 无 owned/inner 阈值（`supplemental-reader-v2.py:34` 仅 1 MiB metadata 上限）。故新 reader/schema 无需新增阈值逻辑；但旧 delivery 按旧 profile 解释，新 acceptance 必须接受 3 GiB 值。
- 旧 evidence（含 `owned_rss_bytes=2147483648` 记录）只能按旧合同解释，不得重判。

### 1.4 改 3 GiB 后需重建 / 可复用

**需重建（新版本、不得原地改旧包）**：
1. source aggregate/closure（750 文件集合不变，两个文件字节变化）；新 `source_aggregate`、新 candidate_key。
2. 新 DP2 静态包与独立接受（因上述 constraint 与 guard/budget 变更）：`LITERAL-SPEC`（payload+`budget`）、`ROOT-OWNER-LAUNCH.limits`、`PREPARE.py`/`FROZEN.json` 的 `budget`、package manifest/caller launch/delivery、新 reserve 账（磁盘项不变但 F_launch 需重测）。
3. 新 lanes-v05 三份 lane（fresh 目录）；`v25/tests/test_b1_recovery_controls.py:475` 的 `group_rss_bytes=2*GIB` PLAN fixture（按 amendment §4）及其 expected/pin。
4. 新 guard：`m1_b1_outer.py:633,752`、`m1_b1_process.py:20`（建议具名单一常量 3 GiB，避免两处漂移）。

**可复用（仅前向 supersede，不改旧字节）**：
- 三函数 `run_prior`/`run_a4`/`_request_bytes_equal` 的现字节（`m1_b1_regression.py`；W1R `SOURCE-RECHECK.json` function_pins 与当前 AST 行跨完全一致：1550/1569/713 B，R4 谓词范围不变）。
- 689 prior-A4 Rust 源（`SOURCE-RECHECK.json` `frozen_exact=689`；Python 预算改动不触及这些字节）、canonical/lib insert-only 证明。
- reader/validator 的判定逻辑（仅需新 pins/新 delivery）；supplemental reader 与 DELIVERY-SCHEMA 无预算字段。
- Python closure/venv（未变）、A4 的 `2147483648`（`m1_a4_suite.py:36`，不属 B1）。
- 旧 2 GiB 记录、旧失败证据、旧 Q 边界：原样保留。

## 2. 3 GiB 的宿主可行性（只读）

实测（本轮只读）：

| 项 | 值 |
|---|---|
| `hw.memsize` | 17179869184 B（16 GiB），page 16384 B |
| `vm_stat` free / inactive / speculative | 6224 / 205643 / 4375 pages = 97.2 MiB / 3.14 GiB / 68.4 MiB |
| compressor | occupied 357171 pages（5.45 GiB）；stored 794216 pages（12.12 GiB 逻辑量）；swapouts 103756 |
| worktree filesystem | 12,674,812 KiB avail = **12.98 GB / 12.09 GiB**，95% used |

- 当前失败 owned 峰 `2407383040 B`（2.242 GiB；`lanes-v05/prefix/run-01/guardian/heartbeats/004846.json`，与 ruling R02 一致）；worker `2366685184 B`。3 GiB 在该点余量 813,842,432 B（0.758 GiB）。
- **磁盘是硬阻断**：start gate `13958643712 B`（13 GiB）> 当前 free `12978687488 B`，缺口 979,956,224 B（约 0.91 GiB）。即使内存足够，新 lane 的 `PREPARE.py:79` / `ROOT-OWNED-VALIDATION.py:57` 会直接拒绝。新 batch 还需 run free 8 GiB、scratch 6 GiB/abort 5.5 GiB 的同一 filesystem 空间。
- **内存是边缘条件**：可回收的 free+inactive+speculative 约 3.30 GiB，而该机 compressor 已占 5.45 GiB、swap 已用；3 GiB 只是 sampled ceiling，不是分配上限。FULL 阶段还要把 PG fixture/已登记组计入 owned（`known` 含 registered groups），因此仅凭当前只读数据**不能**证明 FULL 可行；只能证明 prefix 峰值的 0.758 GiB 余量。
- 3 GiB 可行条件（不新增门槛，仅物理条件）：(a) 同一 filesystem 先回到 ≥13 GiB free，并满足 F_launch−R 的 reserve；(b) 宿主为 3 GiB owned + guardian/foreground + FULL 的 PG/helper 保留可用物理内存（当前不足 3.3 GiB 可回收，压缩已重）；(c) 新 lane 用新 payload 与 3 GiB profile 实跑自己的采样，不以旧峰值外推 FULL。

### 2.1 新 fresh278 / FULL1 / FULL2 的现有入口

- 实际 worker：`v25/tests/test_b1_contracts.py`（`--mode full`，`--pg-owner B1_COORDINATOR_SOLE_PG_OWNER`；fresh278 用 `--diagnostic-stop-after-prior`，FULL 不用）；payload 由 lane spec 绑定 `worker_payload`。
- 实际 outer/guardian：`v25/harness/m1_b1_outer.py` `main()`（`--evidence-dir`、`--prepared-cargo-home`、`--mode full`、closure pins）；lane 通过 `ROOT-OWNER-LAUNCH.json`→`EXECUTE-ONCE.py`→`ROOT-OWNED-VALIDATION.py` 的 owner 链执行，`PREPARE.py` 只做 preflight/freeze。
- 最小依赖：批准解释器 `/Users/wxl/Projects/pg-agent/.venv/bin/python`（3.12.11）+ 已 pin 的 `psycopg2/psutil/platformdirs/fasteners` site closure + prepared cargo-home + external binding + `--python-closure` triple；真实路径/argv 必须取自新 lane 的 `ROOT-OWNER-LAUNCH`/`RUNTIME-CALLER-LAUNCH`，不得手拼。
- 独立审计配方：DP2 根 `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/recipes/PREFIX-INDEPENDENT-AUDIT.json` 与同目录 `FULL-INDEPENDENT-AUDIT.json`；DP2 另有 `reader-controls-v4.py`、`supplemental-reader-v2.py`、`verify-static-v5.py`。
- **失效包**：`lanes-v05/prefix/run-01` 是唯一 P 失败，已消耗、只能保存；`lanes-v05/{prefix,full1,full2}` 的 9691 静态包在 3 GiB source 变更后全部 stale（DP2 v5 constraint 已排除 runtime 复用）；`lanes-v05/full1|full2` 尚无 preflight/run。历史 `finalized/prefix-03|full1-03|full2-03`（749/`e14a181b…`）明确为旧包，不可运行；`full1-02/full2-02` 同理。
- 新 batch 必须新建 lane 目录（不能复用 `lanes-v05/prefix/run-01` 或其 guardian/PG 身份）；`ROOT-CANDIDATE-RELEASE`/`ROOT-LANE-RELEASE`/`ROOT-RELEASE` 均绑定 9691，且该 lane 的 fresh prefix 机会已随失败用尽。

## 3. 旧失败 writer 状态与最小新增检查点

事实：当前失败在 `lanes-v05/prefix/run-01/guardian/batch` 中**没有 `result.json`，也没有 `b1-prior-private/` 目录**；只有 `case-set.json`（57 MB）、`a2-regression-inputs.json`、`expectation-identity.json` 等。即失败发生在 A2 expected/spill 之前或之初，首个持久 marker（`01-a2-released`）尚未写出。`store.poisoned` 是内存态（`common.py:204-226`），写失败后同 store 不能再写；`preserve_failure`（`m1_b1_emergency.py`）已提供 store 外的失败目录。

现有可复用骨架：`m1_b1_regression.py:407-421` `_b1_marker`（事件 01–07、O_EXCL、只含 binding/event/sequence/monotonic/counts/restores），调用点在 `:445,452,462,469,479,483,488,491`；`_b1_spill`（`:116-166`）与 `_b1_pin_a3`/`_b1_restore_*` 是全部 fallible writer 入口。

新批次的最小增补（只写入新 batch，不改旧记录/不重编号 01–07）：
1. 在 `_b1_spill` 首次 fallible 操作（`_b1_json_types`/`scan_secrets`/`parent.mkdir`）前写一个 `00-a2-spill-intent` 事件（binding/source/batch/candidate/count/phase；小文件 O_EXCL），使“进入了 spill”可证；写失败即 poison、不 release。
2. 在 partial fsync/scan、link/unlink、final capture/pin 后各写一个短 phase 事件（或至少 partial-staged + final-captured 两个）；只记 stat/计数，不记 payload。
3. 捕获 `BaseException` 时，在 poison 前/后用 `preserve_failure` 的 store 外路径写 `POISON/ABORT`（operation、error_class、phase、partial/final 的 size/SHA/身份、poison=true）；不得伪造 receipt 或 success marker。
4. `_b1_pin_a3`/restore 的失败同样走上述 abort 路径；`_b1_finish` 仍是唯一完成 manifest，不新增完成门。
5. 旧失败缺失的 00/abort 记录不补写、不回填；旧 01–07 语义与字节保持。

## 4. 原 PG 责任的安全隔离

- 当前失败 owner state 明写 `NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`（`lanes-v05/prefix/run-01/owner/launcher-failure.json`），owner postflight `AssertionError`（operation `postflight.original_outer_terminal`，`ROOT-OWNED-VALIDATION.py:158`）。ruling §3 的有限 PG 说明：`explanatory_only=true, receipt=false, changes_PG_owner_state=false`；fixture request 0、outer.fixture_runtime=null，未到 A4/PG。
- **风险点**：新 lane 的 `PREPARE.py:123` 与 `FROZEN.json` 会写 `pg_owner_before='NONE'`；若直接复用，等于把旧的 NOT_RETURNED 抹成 NONE。建议在新 lane 的 spec/preflight 中逐字携带旧值（或单列 `original_pg_responsibility` 对象），新 lane 的 `PG_after` 只声明本 lane 自身 owner；不写旧 completion、不生成 RETURNED_UNUSED、不修改旧 ledger。
- 隔离/有界处置：新 batch 使用 fresh guardian root、fresh home/workspace/target/build/binary/PG lifecycle；`EXACT_RUNTIME_AND_PROCESS_HANDSHAKE` 且唯一 `B1_COORDINATOR_SOLE_PG_OWNER`；不复用旧 `/tmp/v25-m0-pg-*`、旧 PID/PGID/birth 或旧 fixture runtime。旧责任只做只读说明；若未来要真正交还，须另立具名修约并凭精确 cleanup evidence，不以 GONE/新 probe/signal 推断。

## 5. 具体不确定项

1. 3 GiB 对 FULL 是否足够：当前只读到 prefix 峰值 2.407 GB；PG/helper 计入 owned 后的峰值无现成样本，不能由 prefix 外推。
2. `vm_stat` inactive 的可回收量不等于可用量；compressor/swap 已重，3 GiB 上限的运行稳定性未知。
3. lane spec 的 `budget.inner/owned` 与 runtime 强制点没有 validator 等值校验；重建时若只改源码而漏改 spec，会出现“记录 2 GiB、实际 3 GiB”的文档/运行偏差。建议新包同时更新，但这不是新增阻断门。
4. DP2 v5 的 constraint 明确排除 budget 变更；新 source 是否需要完整第二次 DP2 独立接受，还是只重签受影响 pins，属 Oracle/协调者决策，本轮不预设。
5. 旧 `prefix-03` 的 `failure-delivery-01/RESOURCE-SUMMARY.json` 报 owned peak 2,306,867,200 B、worker 2,265,481,216 B，与当前 lanes-v05/run-01 的 2,407,383,040 / 2,366,685,184 B 不同；前者是历史 749 批次，后者才是本轮失败。引用时必须分列，避免混用。
