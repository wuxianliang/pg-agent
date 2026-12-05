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
