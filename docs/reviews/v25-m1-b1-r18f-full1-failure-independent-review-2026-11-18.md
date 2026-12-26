# r18f FULL1 失败独立复核（2026-11-18）

## 结论与范围

**B1 FAIL；M1 INCOMPLETE；B3 qualification NOT_GRANTED。** r18f FULL1 已结束，不能作成功验收。直接失败发生在 A4 synthetic SQL witness control；owner validator 已执行并在 `postflight.original_outer_terminal` 拒绝。托管终态未显示中断、超时杀停或 cleanup abort；已注册进程的终态与清理证据齐全，但底层 A4 异常仍被 mask，根因未揭示。

本次仅独立读取既有文件、核验 JSON/字节身份和相关源码，新增本报告。没有运行 validator、测试、lane、PREPARE、provider 或 PG，没有修改 source/已有证据，没有 git 写操作。validator 的结论来自本次原始 owner 记录，不冒充本次重跑结果。

复核工作树分支为 `v25/m1-b1-closeout-2026-11-15`，HEAD 为 `324ca7396b7f72ce5de8555766162bed618a630f`。以下以 `L` 指代：

```text
prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18f-full1-release-01/lanes/full1
```

## 直接核验的结果链

| 证据（相对 L） | 核验事实与含义 |
| --- | --- |
| `run-01/owner/command-result.json` | elapsed_seconds=4314.041268958999，exit=1，first_failure=null，signals=[]；leader 已 reap、group GONE，未请求 TERM、未 kill。first_failure=null 只表示该托管字段未记录失败，不能否定 worker FAIL。 |
| `run-01/guardian/outer-result.json` | exit=classified_exit=1，business_pass=false，error=null；cleanup.abort=false、all_registered_gone=true、errors=[]、signals=[]、unresolved_discovery=[]。error=null 不代表业务成功。 |
| `run-01/guardian/launcher-failure.json` | ContractError / `b1_guardian_batch_failed`，与 batch FAIL 一致。 |
| `run-01/guardian/batch/result.json` | status=FAIL，exit=1，reason=`a4_witness_control_reason:parameters-lf-True`；compiled=true，fixture_launch_attempted=false，pg_completed=false，b1_acceptance=false，m1_complete=false，B3_qualification=NOT_GRANTED。 |
| `run-01/owner/launcher-failure.json` | attempted=true，actual_exit=1；AssertionError，operation=`postflight.original_outer_terminal`，`ROOT-OWNED-VALIDATION.py:195`。这是成功条件被拒，不是独立的托管中断根因。 |
| `launch.log`、`run-01/guardian/heartbeats/` | 最后 launch 记录 elapsed=4293.1、commands_started=278；heartbeat 实际有 4752 个 JSON 文件，与 outer.samples=4752 一致。278 个命令已启动不等于 278 项业务检查全部通过。 |

owner command-result 文件的修改时间为 2026-11-18 22:06:45.758584 +08:00，可支持“约 22:06:45 收尾”的进展描述；它是文件时间，不作为额外的精确运行时事件时间证明。

## 托管与清理证据

`run-01/owner/registered-process-terminal.json` 的 guardian_reaped=true；281 个 groups 全部 state=false、errors=[]。outer 的 direct_worker 也为 leader_reaped=true、group_gone=true、cleanup_errors=[]、term_requested=false、leader_killed=false。

`run-01/owner/nested-terminal-independent-recheck.json` 与 outer.nested_terminal 均记录 expected_count=278、results 数量=278、failed=false、errors=[]。逐项核验 owner recheck 的 278 个结果，均无 terminal_evidence_errors/cleanup_errors，group_gone=true；按每项 prefix 定位到 `run-01/guardian/batch/<prefix>-result.json`，实际文件大小与 SHA-256 全部匹配其记录。

因此，**在本 lane 已注册/已绑定进程范围内，终态及清理证据完整，无未解决的清理缺口，也无托管中断证据**。这不延伸成机器全局进程扫描结论，更不把 nested terminal 的 failed=false 解读为所有子命令 exit=0；其中可含预期负向控制退出。

owner launcher-failure 仍原样保留 `PG_owner=NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`。这是失败路径的保守状态；后续精确终态证据支持进程已消失，但本复核不改写该字段、不颁发 owner-return 或业务验收工件。`batch/cleanup.json` 另记录 temporary_cwd removed=true、evidence_and_build_inputs_retained=true；未据此宣称所有 scratch 均删除。

## A4 失败定位与 PG 边界

`batch/failure-context.json` 的调用链为：

```text
run_formal_candidate → run_a4_sealed → execute_a4 → run_a4
→ m1_b1_a4_source_controls.py:56 source_controls
→ m1_a4_contracts.py:983 sql_witness_controls
→ m1_a4_contracts.py:966 finish → require
```

直接读取源码可见，`parameters-lf-True` 是第一个预期成功的 sample（reason=None）。`finish` 捕获 `w.finish()` 的 ContractError 后，通过 `require(reason is not None and str(error)==reason, ...)` 把它覆盖成当前标签。因此已知事实是“有效样例遇到了底层 ContractError”，不是已经知道其错误码或根因。

`batch/sql-witness-controls/1/` 实际仅有 `input-log` 与 `a4-server-log.txt`，没有 SQL observation 或 witness JSON。两文件均为 5945 B，SHA-256 同为：

```text
8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f
```

`m1_a4_suite.py:480–496` 显示先写 server-log，再解析/组装 record，随后第一次调用 `write_sql_evidence` 写 observation。现存文件只能把故障收窄到 **server-log 已写、observation 尚未落盘**；不能单凭缺文件断言一定是哪条 E11 guard，也不能排除其前面的解析/组装检查。

`sql_witness_controls` 明确使用 synthetic records 和手工构造的 A4Witness，不启动 PG。日志中的 `fixture`、connection authorized、SQL 文本是合成样例，不是 PG 已启动的证据。结合 fixture_launch_attempted=false、pg_completed=false、outer.fixture_runtime=null，本次 FULL1 **未进入 PG fixture 启动阶段**，没有 PG 运行成功/失败可供验收。compiled=true 仅说明此前编译完成。

## r18d 修复后的新证据与根因边界

`batch/a4-e11-entry-before-source-controls.json` 实测 clean=true、dirty=[]、native_matches=true，且 writer_active=false、writer_fatal=false、writer_lock=false。当前冻结匹配源码中，`e11_entry_preflight(store)` 后立即调用 `sql_witness_controls`，接着才是 namespace、claim-boundaries、copy-order。失败点在第一次 SQL witness，因此本次尚未执行这个 `source_controls` 调用中的 `copy_order_controls`。

这与 r18c 的调用顺序不同。历史调查 `docs/investigations/v25-m1-b1-r18c-full1-a4-source-controls-failure-2026-11-18.md` 可解释旧猜测的来源，但同一个 mask 标签不能证明同一根因；**不能声称本次仅由 copy_order 污染造成，也不能声称 r18d 顺序修复已解决故障**。入口 clean 只覆盖 preflight 当时及其检查范围，不能证明从入口到第一次 writer 全程没有状态变化，亦不能证明全部 writer 前置条件已满足。

冻结身份抽查：`batch/source-before.json` 含 752 个文件，aggregate 为 `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`。本次仅抽查 regression、source-controls、e11-preflight、A4 contracts、A4 suite 五文件的实际大小/SHA-256，均匹配该快照。regression 实际 SHA-256 也匹配 STATIC-READ-PINS：`7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`。未重算全部 752 文件 aggregate，不声称全面 source 验收。

## 下一步建议（未执行）

1. 先只读梳理 `A4Witness.finish` 从 server-log 写入到首次 observation 落盘之间的所有 ContractError 出口，以及 preflight 与 writer 实际检查集的差异，建立最小候选列表。
2. 如后续另行授权离线诊断，在 lane 外新建隔离副本，使用已保存 input-log 与相同 calls/record 构造路径，分别观察 parser/record 构造、writer 前检查和首次 writer；在 mask 覆盖前捕获原始异常码及最小状态差异。只记录到新诊断目录，不修改原证据或正式 source，不启动 PG/provider。
3. 若孤立样例不复现，再最小化重建必要的进程前置状态；不要把重跑完整 278 commands/FULL1 当作首个诊断步骤。获得未遮蔽异常后再讨论修复与新 lane 的授权。

## 核心证据 SHA-256

以下路径均相对 L，便于后续只读比对。

| 路径 | SHA-256 |
| --- | --- |
| `run-01/guardian/outer-result.json` | `bbe3550f64315dd3cea5cc3c6bf1d8117f4547570c2f4d080315d21a9612487c` |
| `run-01/guardian/launcher-failure.json` | `f4c3f8c6a1bd75f711188c308bda93ef76b99cb4399e72518f7f2d43dc7733f3` |
| `run-01/guardian/batch/result.json` | `5acfde259ff118025a89cc584080335667367ed5331753215a6569b1f6b570e3` |
| `run-01/owner/command-result.json` | `fe5c4deaf1fe75f93f54fd0b170b076f922397bb2f3f6817e6648cf52200fdb8` |
| `run-01/owner/launcher-failure.json` | `9056ecb1563436fbf9d053cef7b24b1b472494e75d6367e15a6297b3fd30bdfa` |
| `run-01/owner/registered-process-terminal.json` | `c399fe83a73b2c3bfe7af9c4248ae393ff743b6b1facfd9a7b9a87ef43895359` |
| `run-01/owner/nested-terminal-independent-recheck.json` | `c094851b569035d9b12b1f363470f5ad7e242b8d7e0bfcbe6090a55e527bf14d` |
| `run-01/guardian/batch/a4-e11-entry-before-source-controls.json` | `329da2d943c51345a8a486bd57b29173e9038ac72fb154820702826f8bded569` |
