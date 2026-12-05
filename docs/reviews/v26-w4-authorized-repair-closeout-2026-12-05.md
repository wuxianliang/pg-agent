# v26 W4 authorized repair closeout

日期：2026-12-05 · outcome_class：**PRE-GATE-STOP** · gate_consumed：**false** · 性质：authorized repair cycle stopped before RW6；不是 green、不是 red gate outcome、不是生产批准

## 1. Final decision

执行停止于 **RW5 / T7 green-path preflight 之后、RW6 authoritative gate 之前**。

`uv run --frozen python v26/w4/run_checks.py` **从未执行**；本次授权的一次 authoritative gate **未消耗**。不存在 new run id、new summary、new handoff、gate stdout/stderr，也不存在 `v26/w4/repair/authorized-repair-binding.json`；按计划，pre-gate stop 不写 run binding sidecar。

T7 artifact `green-path-preflight.json` 的进程退出码为 1，机器结果为 `confirmed_failure`。同一 artifact 同时显示：

- runtime-shaped frozen evidence reconstruction 成功产生两个非空 append rosters（COMMIT len 3、ROLLBACK len 2）；
- 真实 `build_w5_handoff` green-branch 离线模拟返回 `gate_result=pass_green_spike_only`、`sealed_roster_count=2`、17/17 lock-tier rows observed；
- 唯一 confirmed failure 是 `handoff_write_path_static.summary_written_before_handoff` 静态字符串检查。

该静态检查的实现把 `run_checks.py` 中 `build_w5_handoff` 的**函数定义位置**纳入 `source.find()` 顺序比较，因此把 summary-write/handoff-call 顺序误判为失败。按现有证据，这不是 confirmed green-path runtime defect；它是 T7 preflight 实现中的 false-positive oracle。但计划明确禁止把 pre-gate stop 转化为测试重写循环，且 T7 未以 PASS 结束，所以执行在此处停止：**不修测试、不重跑 T7、不消耗 gate、不二次修复、不提交**。

是否报废本轮、授权新的 preflight/gate 周期、或允许修正 preflight oracle 后重新执行，只能由 owner 后续书面裁决。

## 2. Exact repair edit preserved in place

`v26/w4/harness/concurrency.py` 已保留现场，未 revert。授权的 exact edit 为两行新增：

```python
"evidence_origin": item["evidence_origin"],
"fixture_injected": item["fixture_injected"],
```

Unified diff：`v26/w4/repair/authorized-repair.diff`

- diff SHA-256：`c1446bbc8d150b3bd6868210a0e334c3d108413fc3ab8d00b14d28617a5244f0`
- diff 结构：exactly two added lines，zero deleted lines，zero modified existing lines
- target lines after edit：5037–5038
- pre-repair `concurrency.py` SHA-256：`43cf22507a3f844bf1fe1a1c190b43e205dbc762f930e634be17078758756482`
- post-repair `concurrency.py` SHA-256：`6c03a9afa4284c7dd9fb1eee089faaaa35fa3af87ef5683a4ab1601af3fbf832`
- diff manifest：`v26/w4/repair/authorized-repair-diff-manifest.json`
- diff manifest SHA-256：`8f6fb18e71f1ae51d577cd366df589b47fbead21df900d008d567d7d2d7311ab`

Forbidden files remained hash-identical at the last pre-gate check:

- `v26/w4/harness/checks.py` `69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074`
- `v26/w4/harness/matrix.py` `4c2026c13a42cf3d721c422db02465e0ea60538d2d4a895128b70cc1c57316de`
- `v26/w4/run_checks.py` `ca2136683ae97615c081387f761030850f43310417ab3f87992ded7ef3a3d8ca`

## 3. RW0 backup and frozen evidence integrity

RW0 backup directory：`prompt-exports/v26-w4-repair-backup-20261205T160754Z/`

Important RW0 artifacts:

- `MANIFEST.json`
- `SHA256SUMS`
- `rw0-preflight.json`
- `evidence-run-hashes.json`

Permanent pre-repair singleton handoff copy：`v26/w4/repair/pre-repair-handoff-w4-to-w5.json`

- copy SHA-256：`e6a04be1967997c114553e748983c44f3881e5a631b520303b3e9a2f2d6d0289`
- current singleton handoff SHA-256 at pre-gate stop：`e6a04be1967997c114553e748983c44f3881e5a631b520303b3e9a2f2d6d0289`
- therefore the handoff was not overwritten; no green handoff exists.

Frozen evidence trees were re-hashed before this closeout and remained unchanged from RW0:

- `w4-20261205T140531Z-72855x495000` tree SHA-256 `9e4d99f4a936f98b565d89ba7a9383754251b0256caf44c56056469ea5b4c12a`（234 files，270904677 bytes）
- `w4-20261205T141521Z-82917x493000` tree SHA-256 `e4d3f764047c30a9e8536f9ee74f4ef86ce88360dc3f8bbf4454281fd8e45320`（237 files，270677497 bytes）

Latest evidence run at stop remains `w4-20261205T141521Z-82917x493000`。`141521` remains diagnostic / infrastructure confirmation and was not rewritten as authoritative or as a repair rerun.

## 4. Narrow-test outcomes actually observed

Scratch output directory：`prompt-exports/v26-w4-repair-test-output-20261205T161955Z/`

| test | pre/post | result | evidence artifact | artifact SHA-256 |
|---|---|---|---|---|
| T1 Lane C negative pin | pre-edit offline | PASS | `offline-scan-matrix-pin-pre-edit.json` | `fa45c7fe8392cd63a0e1edc7fa4046bf86611c55be6f0fd84cfe4787de5ccc50` |
| T2 same-envelope positive control | pre-edit offline | PASS | same pre-edit offline artifact | same |
| T5-offline append/roles regression | pre-edit offline | PASS | same pre-edit offline artifact | same |
| T6 infrastructure accounting pin | pre-edit offline | PASS | `infrastructure-accounting-pin-pre-edit.json` | `b3242ba2bc1a0163220ee645049064d0a7cfddb0c9ba6e74b280ed7142d87a86` |
| T3 serialization red baseline | pre-edit live | PASS（含义：预期红色基线被证实） | `red-baseline.json` | `ee54965b324cfc6be0e3f5f2bb7191b29ba77faa58c44c5f587ebf53c53d6894` |
| T4 intent narrow E2E red baseline | pre-edit live | PASS（含义同上） | same red artifact | same |
| T5-live append/roles regression | pre-edit live | PASS | same red artifact | same |
| T1/T2/T5-offline | post-edit offline | PASS | `offline-scan-matrix-pin-post-edit.json` | `fa45c7fe8392cd63a0e1edc7fa4046bf86611c55be6f0fd84cfe4787de5ccc50` |
| T6 | post-edit offline | PASS | `infrastructure-accounting-pin-post-edit.json` | `b3242ba2bc1a0163220ee645049064d0a7cfddb0c9ba6e74b280ed7142d87a86` |
| T3 serialization green | post-edit live | PASS | `green.json` | `402e14b50b9a695ff21025302dd4593c3ed9599f5732ef32f64d4daccd45e6e6` |
| T4 intent narrow E2E green | post-edit live | PASS | same green artifact | same |
| T5-live append/roles regression | post-edit live | PASS | same green artifact | same |
| T7 green-path preflight | pre-gate read-only | FAIL / artifact outcome `confirmed_failure` | `green-path-preflight.json` | `6112bb943fa9ea593f8115facc250788c1ec2564caacc446d08f4e600571d0cb` |

Observed live green facts, limited to the narrow test only:

- intent COMMIT/ROLLBACK Lane C `_schedule_semantics` state `pass`，false flags empty；
- active-status matrix JSON round-trip keyset exactly `{defer_exact, scan_counts_complete, episode_remains_unsealed, evidence_origin, fixture_injected}` for all four active statuses；
- `evidence_origin` / `fixture_injected` values matched the same raw scan item;
- append COMMIT/ROLLBACK semantics and drain-chain nested facts remained pass;
- runtime roles exact: intent `w4_owner×2 + w4_fixture×1`，append `w4_owner×3 + w4_fixture×1`。

These narrow passes do **not** prove authoritative gate green.

## 5. T7 details and residual risk

T7 confirmed-failure artifact details:

- `runtime_shaped_roster_reconstruction.ok=true`；COMMIT roster len 3，ROLLBACK roster len 2；未使用 compact `schedules.json`；
- `matrix_green_rule_static.ok=true`；
- `build_w5_handoff_green_branch_simulation.ok=true`，`gate_result=pass_green_spike_only`，`sealed_roster_count=2`，`sealed_roster_lengths=[3,2]`，17/17 lock-tier rows observed；
- `handoff_write_path_static.ok=false` only because `summary_written_before_handoff=false` in the flawed static string probe;
- inconclusive items recorded：live green path cannot be fully proven offline, synthetic summary input, handoff write not executed.

Because the script emitted a confirmed failure and the plan forbids a test rewrite loop, the execution stopped before gate. No claim is made that the green path is defective; equally, no claim is made that it would pass.

## 6. Missing / limitations still open

All plan M-items remain open or unresolved as applicable. In particular:

- M1: run-internal machine-readable `authorized_repair` label remains missing; no binding sidecar exists because no gate ran;
- M2/M6: timeout policy/root cause untouched;
- M3: external binding sufficiency undecided because no binding was written;
- M4: green-path `build_w5_handoff` remains untested end-to-end in a real authoritative gate;
- M5: singleton handoff design unchanged; current handoff remains the pre-repair red handoff;
- M7: `repair_rerun_count` remains semantically fixed zero and is not evidence of this repair cycle;
- M8/M12: because stop occurred before green, no W4 commit/staging audit was performed;
- M9/M10/M11 and all preauthorized missing IDs remain open; no missing was closed or narrowed.

Additional limitation created by this execution: the T7 static-order oracle false positive means this repair cycle cannot distinguish “actual green-path risk” from “preflight implementation defect” without a new owner decision.

## 7. Non-actions explicitly preserved

- No authoritative gate was run; no gate额度被消耗。
- No SQL, fixtures, contracts, designs, Lane C, matrix, run_checks, evidence schema, timeout behavior, handoff design, or post-commit independence logic was modified.
- No old evidence run was modified or deleted.
- No README/conformance/deviation green update was made.
- No W5 work was started.
- No commit, staging, or push was performed.
- The exact `concurrency.py` edit was deliberately **not** reverted; the scene is preserved for owner audit.

## 8. Oracle addendum and authorized resumption（2026-12-06）

Oracle 2/2 lanes 已确认 T7 的 `confirmed_failure` 是 preflight 静态顺序探针的 false-positive，不是真实 green-path 缺陷。owner 已书面采纳 `docs/reviews/v26-w4-t7-preflight-oracle-adjudication-2026-12-05.md`，允许在同一冻结工作树上从 RW5 只读复核恢复，并执行剩余且仅一次 RW6。本段不改写上述 PRE-GATE-STOP 历史；T7 artifact 保持原值，M13 记录其 false-positive 状态。gate 结果将在下方追加。

## 9. RW5 resumption freeze-check stop（2026-12-06）

本节只记录 2026-12-06 按 Oracle addendum 从 RW5 恢复后进行的只读冻结复核结果；不改写前文 PRE-GATE-STOP 历史，不把本结果解释为 authoritative gate outcome。

### 9.1 Stop position and gate accounting

本次按 `docs/reviews/v26-w4-t7-preflight-oracle-adjudication-2026-12-05.md` 从 RW5 恢复，但 RW5 冻结复核不是 `ALL_PASS`，因此停止于 RW6 前。`uv run --frozen python v26/w4/run_checks.py` 未执行；authoritative gate 仍未消耗。由此不存在 new run id、gate exit code、cell counts、Deep Plan §7 gate classification、new summary 或 new handoff。

因停止发生在 RW6 前，按计划不写 `v26/w4/repair/authorized-repair-binding.json`。本次复核后确认该文件仍不存在。

### 9.2 Freeze-check items 1–11 passed

前 11 项复核均为 PASS，关键证据如下：

- post-repair `v26/w4/harness/concurrency.py` SHA-256 `6c03a9af...`，与冻结值一致；
- `v26/w4/repair/authorized-repair.diff` SHA-256 `c1446bbc...`，与冻结值一致；diff 结构复核为 exactly 2 added lines / 0 deleted lines / 0 modified existing lines；
- `v26/w4/repair/authorized-repair-diff-manifest.json` SHA-256 `8f6fb18e...`，与冻结值一致；
- `checks.py` / `matrix.py` / `run_checks.py` 的 frozen SHA-256 均与 addendum 记录一致；
- 两份 write-surface manifest（`v26/w4/fixtures/write_surface_manifest.json` 与 `v26/w4/manifest/authorized_write_surfaces.json`）SHA-256 均为 `af81699e...`；
- T7 artifact `green-path-preflight.json` SHA-256 `6112bb94...`，与冻结值一致，artifact 原值未改写；
- 当前 singleton handoff 与 `v26/w4/repair/pre-repair-handoff-w4-to-w5.json` SHA-256 均为 `e6a04be1...`；
- 旧 evidence 树按 RW0 `evidence-run-hashes.json` 原记录口径重算不变：`140531` tree SHA-256 `9e4d99f4...`（234 files，270904677 bytes），`141521` tree SHA-256 `e4d3f764...`（237 files，270677497 bytes）；
- 当前 `git status --short` 与 RW0 `rw0-preflight.json` 中记录的 stdout 逐字节一致，均 14 行；`v26/w4/` 仍为整体 untracked；未见额外 W4 源码/修复脚本漂移；
- 未发现明显正在写 `v26/w4` 或仓库源码的并行 writer。`v26/w4` 下打开文件描述符计数为 0；两个引用 W4 evidence summary 的存活 bash/RepoPrompt 监视循环只执行等待与 `ls` 读取，不是 writer。

### 9.3 Item 12 failed under the literal freeze wording

第 12 项按 addendum 字面口径为 FAIL：发现一个仍在运行的 scratch PostgreSQL：

- PID：`82752`；
- command：`/private/tmp/w2-laneb-smoke/pginstall/bin/postgres -D /tmp/w2-laneb-smoke/data -k /tmp/w2-laneb-smoke/socket -p 55443 -c listen_addresses=`；
- started：`Sat Dec 5 10:46:00 2026`；
- parent PID：`1`；
- `/tmp/w2-laneb-smoke/data/postmaster.pid` 内容为 ready；
- socket `/tmp/w2-laneb-smoke/socket/.s.PGSQL.55443` 存在，且由该 postmaster 打开。

该进程在路径与 artifact 上明确属于 W2 smoke，不是 W4；本次复核未发现 `/tmp/v26-w4-pg-*`、`$TMPDIR/v26-w4-pg-*` 或 W4 scratch postgres 进程。但是 addendum 冻结项字面写的是“无遗留 scratch PostgreSQL 进程”，未限定 W4；因此按严格口径判 FAIL。该进程未被终止。

### 9.4 Root `pyproject.toml` / `uv.lock` interpretation

根 `pyproject.toml` / `uv.lock` 项不是失败。比对基准是 RW0/pre-repair freeze 状态，而不是 git HEAD clean：RW0 的 git status 当时已经记录 ` M uv.lock`，说明该 unrelated dirty modification 在 RW0 前已存在；当前 `uv.lock` 的 mtime/ctime 为 `2026-12-05T20:31:11+0800`（即 `2026-12-05T12:31:11Z`），早于 RW0 `2026-12-05T16:07:55Z`。因此未见 RW0 后写入或元数据更新，第 9 项按该记录口径为 PASS。`pyproject.toml` 同样未见 RW0 后变化。

### 9.5 Non-actions preserved in this resumption attempt

本次 RW5 复核及本收尾追加中：

- 未重跑 RW0–RW4 或 T1–T7；
- 未执行 `uv run --frozen python v26/w4/run_checks.py`；
- 未修改源码、测试、SQL、fixtures、contracts、designs、其他 W 目录、README、conformance matrix 或 deviation ledger；
- 未修改、删除或重写旧 evidence；
- 未写 `v26/w4/repair/authorized-repair-binding.json`；
- 未暂存、未提交、未推送；
- 未启动 W5；
- 未进行二次修复、retry 或重跑。

### 9.6 Owner-only next decision

后续只能由 owner 裁定，不由本轮执行自行扩张授权：

1. 是否将 W2 smoke postmaster 排除在该 freeze item 之外；
2. 是否在显式授权后清理该进程；
3. 或是否报废本轮 authorized repair cycle。

在上述裁定前，当前状态保持为 RW5 freeze-check stop，gate 未消耗，现场保留。

## 10. RW6 authoritative gate result — RED-INFRA（2026-12-06）

本节追加记录唯一一次 RW6 authoritative gate 的原始结果，以及协调者/Coordinator 按 Deep Plan §7 独立核验后判定的主分类；不改写前文 PRE-GATE-STOP、RW5 freeze-check stop 或 T7 历史。

### 10.1 Resumption and exactly-one gate execution

owner 书面确认前文记录的 W2 scratch PostgreSQL 阻塞已清除，并指示重新执行 RW5/执行唯一 RW6 后，RW5/addendum 冻结清单被重新从头只读复核，结果为 `ALL_PASS`。该次复核中，当前 git dirty 集合相对 RW0 记录的唯一差异是上一轮 owner-required freeze-stop closeout 追加所造成的 `docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md` modified；未发现 W4 源码/修复脚本漂移、binding sidecar 或新 evidence run。

随后进入 RW6，并在仓库根恰好执行一次：

```bash
uv run --frozen python v26/w4/run_checks.py
```

stdout/stderr 完整捕获目录：`prompt-exports/v26-w4-repair-test-output-rw6-20261205T165848Z/`（mode 700，位于 gitignored `prompt-exports/`）。

- gate start：`2026-12-05T16:58:48Z`
- gate end：`2026-12-05T17:03:09Z`
- gate exit code：`1`
- stdout 末尾：`RESULT FAIL`
- 本次唯一 gate 额度已消耗（M2 记录见 §10.4）

### 10.2 Run, evidence, summary, handoff, and index hashes

- run id：`w4-20261205T165849Z-78643x235000`
- evidence dir：`v26/w4/evidence/w4-20261205T165849Z-78643x235000`
- summary path：`v26/w4/evidence/w4-20261205T165849Z-78643x235000/summary.json`
- summary SHA-256：`76067dfc667294961406c7a970fd0cc511dabc59dcda943f2c6ecfb439b64e6d`
- handoff path：`v26/w4/handoff/w4-to-w5.json`
- handoff SHA-256：`689627dc73e5748623f76905bc32d2273dc525ed345d2f10841542579d8c1208`
- index path：`v26/w4/evidence/w4-20261205T165849Z-78643x235000/index.json`
- index SHA-256：`c5b8dc214d3c125634c3c6bd3c0200e83ece581b0f68bdeec6852a3ba1c329d1`

对 gate 后新 run evidence tree 的只读重算记录如下，method 与 RW0 相同：

- new run evidence tree hash method：`sha256 of repeated relative-path NUL sha256 LF records over sorted files`
- new run evidence tree file_count：`231`
- new run evidence tree total_bytes：`269988059`
- new run evidence tree SHA-256：`4b71a82676f795b323de3b818385743a9d51023af88ba1096c9b61ccaa57c555`

### 10.3 Machine counts and hard-assertion states

Observed cell counts：

- `pass=1060`
- `fail=0`
- `missing=12`
- `not_applicable=0`

Other machine facts：

- unexpected missing cells：`3`
- schema errors：`0`
- evidence write errors：`0`
- emitted preauthorized missing set exactly：`W4-MISS-04/06/08/09/10/15/16/17/18`

三个 unexpected missing rows 的 `cell_id` 与 reason 为：

- `authority_lock_retained_through_failure_commit`：`inverse-error lock-retention assertion not completely proven`
- `writes_without_required_lock`：`one or more required lock schedules lacks 10 valid COMMIT/ROLLBACK iterations or remains structured missing (including append/intent)`
- `post_commit_observer_exact`：`one or more implemented lock schedules lacks 10 valid COMMIT/ROLLBACK iterations`

Hard assertion states relevant to the failure：

- `writes_without_required_lock`：`missing`
- `post_commit_observer_exact`：`missing`
- `authority_lock_retained_through_failure_commit`：`missing`
- `unexpected_missing`：`fail`

There were zero explicit semantic fail cells in the cell counts; the `fail` state above is the hard assertion over unexpected missing cells, not an explicit semantic cell failure.

### 10.4 RED-INFRA determination

协调者/Coordinator 按 Deep Plan §7 独立核验 summary/concurrency facts 后判定主分类为 **RED-INFRA**：

- `summary.result=fail`；
- `summary.concurrency_lane.infrastructure_error_count=1`；
- iteration 计数为 zero-based：`inverse-error-lock-retention:COMMIT` observed valid rows 为 iteration `0,1,2,3`；infrastructure failure row 为 zero-based iteration `4`，reason 为 `timed out waiting for B.B-consume`；summary 中没有 iteration 4 之后的 valid rows，且该 series `complete=false`。因此 COMMIT `4/10` 不存在 off-by-one 含糊；
- 该 series valid iterations 为 COMMIT `4/10`、ROLLBACK `10/10`；
- `concurrency_lane.structured_missing={}`；
- 除 `inverse-error-lock-retention:COMMIT` 为 `4/10` 外，其余相关 lock schedule COMMIT/ROLLBACK series 均为 `10/10` valid，append/intent series 也均为 `10/10` valid；
- explicit fail cells 为 `0`；
- schema errors 为 `0`，evidence write errors 为 `0`；
- emitted preauthorized missing set exactly 为 `W4-MISS-04/06/08/09/10/15/16/17/18`；
- 三个 unexpected/hard missing 均由该 timeout 造成的 incomplete series 直接解释；在本 run 的机器证据中未见独立 semantic fail evidence。

因此本结果不是 `RED-MIXED`、`RED-SEMANTIC`、`RED-SHAPE` 或 `RED-ANOMALY`；上述归因链正是 `RED-INFRA` 而非 `RED-MIXED` 的依据。按授权边界，不调查 timeout、不修复、不 retry。按 M2，`RED-INFRA` 也消耗本次唯一 gate 额度，不争取、不执行第二次；按 M6，timeout 根因仍未知，本节仅记录本次 machine fact，不声称已定位环境根因，也不证明本次 timeout 与既往 timeout 同因。

### 10.5 Handoff and diagnostic-run status

本次 gate 写入的 singleton handoff 为：

- `gate_result=fail`
- `sealed_rosters=[]`
- `summary_sha256=76067dfc667294961406c7a970fd0cc511dabc59dcda943f2c6ecfb439b64e6d`

这不是 green handoff，不产生 W5 继续依据。`w4-20261205T141521Z-82917x493000` 仍保持 diagnostic / infrastructure confirmation，未被改写为 authoritative 或 repair rerun。

### 10.6 Binding sidecar

按 red-path RW7 写入外部 binding sidecar：

- path：`v26/w4/repair/authorized-repair-binding.json`
- post-write SHA-256：`a782dec03af1efcc742ddd382db4d888b5c04dd436ed1b996021f967cfeb6982`
- `gate_outcome_class=RED-INFRA`
- `run_internal_machine_label=missing_not_implemented_under_authorization`

M1 仍开放：run-internal machine-readable `authorized_repair` 字段/enum 未实现，本 sidecar 是授权边界下的外部 binding。M3 仍开放：sidecar binding 是否足以满足 owner 对明确标签的期望仍未裁决。M13 仍开放：T7 顺序探针 false-positive 未重写，T7 记录上仍为 un-passed。所有 preauthorized missing 均未关闭或收窄。

### 10.7 Non-actions and owner-only next decision

red-path 收尾中未执行以下动作：

- 未二次修复、未 retry、未重跑 gate 或任何 RW0–RW4/T1–T7；
- 未修改源码、测试、SQL、fixtures、contracts、designs、README、conformance matrix、deviation ledger 或其他 W 目录；
- 未修改、删除或重写旧 evidence；
- 未启动 W5；
- 未暂存、未提交、未推送。

按 red path 停止。后续是否清理现场、报废本轮、或给予新的授权，只能由 owner 裁决；本轮执行不自行扩张授权。
