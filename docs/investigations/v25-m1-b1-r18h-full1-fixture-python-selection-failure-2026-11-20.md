# v25 M1/B1 r18h — FULL1 fixture bootstrap failure and bounded diagnosis

2026-11-20。**FULL1 FAILED；B1 UNVERIFIED；M1 INCOMPLETE。** 已完成 PREFIX qualification，但 FULL1 实际失败，FULL2 未启动。本报告取代旧 FULL1-running 快照；不修改旧 RUN、签署包、源码或历史失败，不把诊断/工具控制算成 B1 PASS。未暂存、commit、push。

工作树为 `rp-worktree-v25-m0-baseline-68610da6-7baf963d`，分支 `v25/m1-b1-closeout-2026-11-15`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。

下文 B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`；REV=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`；L=`REV/r18h-json128-full1-release-01/lanes/full1`；RUN=`L/run-01`。所有路径相对于该工作树。

## 已完成且保持范围的前置工作

- 用户明确授权提高 JSON 读取上限、压缩闲置测试产物、推进 PREFIX/FULL；JSON128 新版本已形成并实际用于 fresh PREFIX/FULL1，旧 reader 和失败均保留。
- 六组退休 RUN 经依赖检查和完整归档验证后压缩，前阶段记录净释放约 21.48 GB；源码、fixture、仍消费的展开输入、r18g 失败 RUN 和历史 archive 保留。未清理外部 Chrome cache。本次 FULL1 失败 capture 时 free=19,723,530,240 B，仅当时观察。
- PREFIX 完整原 recipe 独立审计和 root predecessor 已完成：`B/ROOT-PREFIX-ACCEPTANCE-R18H-JSON128-01.json`、`B/PREFIX-PREDECESSOR-ACCEPTANCE-R18H-JSON128-01.json`。仅 completed PREFIX qualification；不是 FULL/B1/M1 完成。
- FULL1 经实际 final-package review、DAG 签署、one-shot PREPARE exit0 后 setsid/DEVNULL 启动；本 lane 已消耗，不能重新 render/sign/PREPARE/launch。manifest SHA `4cc8c7480c94684e26e4aa7faedd7b114ede4c74617d27091e009f636035df91`，release SHA `2e19cb0bf4d64e0476aae28a347c14441ab33eb07c2202b3af7fa942679ba7a9`。

## FULL1 的实际失败

1. 278 条命令已启动；`a4-begin.json` 存在。未完成预期 284 条完整 FULL 命令。
2. `guardian/batch/result.json`：`status=FAIL`、typed `exit=1`、`reason=RuntimeError`、`compiled=true`、`fixture_launch_attempted=true`、`pg_completed=false`，B1/M1/business flags 均 false。
3. 原 `failure-context.json` 指向：`m1_b1_suite.py:430` → frozen `m1_b1_regression.py:578/560` → `m1_b1_phase_facts.py:1037` → `m1_b1_pg.py:108` → `m1_b1_fixture.py:66` → `v24/s1/setup_db.py:215`。最后一处原错误是 helper 在报告 endpoint 前退出。不能用推测的 ModuleNotFoundError 取代实际 RuntimeError。
4. `guardian/worker.stderr` 精确 36 B：`v25_private_pgdata_bootstrap_failed\n`。该 marker 来自 fixture 写出的 sitecustomize：import server 或设置 PGDATA 出错后直接 `_exit(97)`，不保存原异常类型/内容。
5. guardian outer exit/classified_exit=1；`guardian/launcher-failure.json` reason=`b1_guardian_batch_failed`。owner command-result exit=1，`L/launch.log` 最后是原 `owner_terminal` exit=1/log_failed=false。无独立 owner wait receipt，不虚构。
6. **没有 `owner/completion.json`。** `owner/launcher-failure.json` actual_exit=1、AssertionError，operation=`postflight.original_outer_terminal`，PG_owner=`NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`。不把 failure sidecar 当成功 completion。
7. 原 outer cleanup 的 errors=[]、all_registered_gone=true，但 unresolved_discovery **并非空**：PGID 41536/41562 各有一条 `terminal_leader_unproved_members`，settled=true/absence=null。原 owner 要求 unresolved 为空，因此仍失败；不能因 settled 或稍后 GONE 删除这些记录。
8. 原 `pg-fixture-terminal.json` disposition=`FAILED_RUNTIME_RETAINED`、state=FAILED、cleanup_failed=true、exists=true。`/private/tmp/v25-m0-pg-9vt2qfhf` 0700，device/inode 与原 runtime admission 对应，仅观察到 bootstrap 目录及 sitecustomize 文件。**保留该目录，不清理、不归档，不将 PG_owner 改成 RETURNED。**

## 失败 capture 与 quiescence 的边界

`B/CAPTURE-FULL1-FAILURE-R18H-02.py` 实际 detached exit0；`B/FULL1-FAILURE-CAPTURE-EXECUTION-02.json` 与 `B/FULL1-FAILURE-CAPTURE-R18H-02/RESULT.json` 保存原终态/包/失败/diagnostic pins、source753逐项校验、RUN 两遍完整 lstat metadata 和只读 native 观察。原 source aggregate 仍为 `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`；frozen regression SHA 仍为 `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`。

289 个 admitted native identity 的晚期观察未发现同 birth 存活，所查组均 EMPTY。它们只说明诊断观察时状态，**不能补历史 cleanup、PG return、resource 连续性或成功终态**。

capture01 实际 exit1，保留：成功工具的 REG/DIR-only snapshot 拒绝一个 symlink。capture02 是另版**失败观察器**，只记录节点不跟随链接，并显式 `success_quiescence_assignment=false`；没有放宽成功工具或颁发 immutable/success assignment。唯一该类节点是 `guardian/batch/copy-order-controls/symlink/workspace/extra.rs`。它位于负控 fixture，但其原始 source 声明、目标和完整 capture 字段仍需独立裁定；不得直接豁免或删除。

## 解释器选择：已复现的诊断与修复候选

原 fixture 在 `m1_b1_fixture.py:40–53` 生成 clean environment 和 `uv run python v24/s1/setup_db.py --server-helper`，未设置 UV_PROJECT_ENVIRONMENT。cwd 为工作树；其 `.venv` 与 approved 主 checkout `.venv` 是两个目录。工作树 `.venv` 只有 `_virtualenv.pth`，无 pgembed；approved `.venv` 有 `__editable__.pgembed-0.3.0rc2.pth`。

`B/DIAGNOSE-FULL1-FIXTURE-PYTHON-SELECTION-R18H-01.py` 实际 detached exit0。使用**新诊断 HOME/cache、禁网络 sandbox、仅导入脚本**，不调用 helper/get_server、不启动 PG/provider，不写失败 RUN/retained runtime：

| 对照 | 实际观察 |
|---|---|
| uv 默认 project environment | executable/prefix 位于工作树 `.venv`；pgembed spec=null；import server 为 ModuleNotFoundError，missing_module=pgembed |
| 显式 UV_PROJECT_ENVIRONMENT=approved `.venv` | executable/prefix 位于主 checkout approved `.venv`；pgembed spec 指向已安装 editable tree；import server 成功 |

这确认了解释器选择/导入差异，并与原 marker/调用链一致。原 helper 的具体异常被隐藏，**没有声称原 ModuleNotFoundError 已被直接记录**。诊断含 `-I -B` 且非完整原 helper invocation；不是 A4 gate 或 fixture lifecycle 验收。

新候选 `B/FIXTURE-UV-ENV-REPAIR-CANDIDATE-R18H-01/m1_b1_fixture.py` 仅增加 `import sys` 和 fixture environment 中 `UV_PROJECT_ENVIRONMENT=sys.prefix`。`BUILD-FIXTURE-UV-ENV-REPAIR-CANDIDATE-R18H-01.py` 实际 exit0，逆 AST 差分证明其余代码不变；抽取的实际 environment 两个语句在隔离 namespace 中通过。候选 **未应用/未导入**，不改变固定源。它只能覆盖当前 import-selection 缺口，不证明 PG180004/helper/完整 A4/284命令/cleanup 都会通过。

如采用，需要新的 source aggregate 与 source/identity/impact qualification、独立审查、fresh PREFIX predecessor、fresh FULL1 reserve/package/dispatch；不能转借旧 PREFIX/source PASS，不能复用消耗 lane 或自动重试。frozen regression 不得修改。另两条 unresolved discovery 和 symlink 的原始义务不得因该候选绕过。

## 终态审计工具的有限修复

在 FULL1 仍运行时，PGREQUEST reader03 已恢复原 128 MiB bounded read 和必需 capture guard；31 项实际有限控制通过。统一 authority helper V2 的 27 项、binderV4 dispatch/static 的 18 项控制实际通过，保留 exact package/source753/release/reader03/companion 校验与 synthetic assignment 边界。未运行成功 binder/resource main。

Oracle 部分完成：1 路完成，1 路无 response；另有首次 selection 失败，均不是通过。已核并接受两项发现：共享 helper 未重比当前 RUN 全量 metadata；quiescence `os.walk` 未处理遍历错误。新 helperV3 添加全量 snapshot 逐项比较和 onerror 抛错，quiescence05 同样 fail closed；新30项控制实际 exit0，新增同bytes新inode、extra member、walk PermissionError 拒绝。

新版本链：helperV3、quiescence05、delivery04、commandV4、cleanup05、binderV5、resourceV5。全部为未采用候选。成功工具仍拒绝上述负控 symlink，且当前 RUN 本身是 FAIL/无 completion，**最终工具资格和成功审计保持 HOLD**。不得用有限 controls、schema exit3、supplemental/resource 单项 PASS 或新的 wrapper 替代原 recipe/独立验收。

## Exact durable pins

| B 下文件 | SHA256 |
|---|---|
| FULL1-FAILURE-CAPTURE-R18H-02/RESULT.json | d3dd70d6ab7ffe9efdf880e9e434f5cc96b3a76f354e14130276ff9c94d596ff |
| FULL1-FAILURE-CAPTURE-EXECUTION-02.json | d44c7f32fca73713f815d6667a7575f422b4ee473892bcbf026897659144b4ee |
| FULL1-FIXTURE-PYTHON-SELECTION-DIAGNOSTIC-01/RESULT.json | 224cd6bc63ad2d4812309b2c6e8d80c4b1d778a02b022a3af0ac6f14404ee7f0 |
| FULL1-FIXTURE-PYTHON-SELECTION-EXECUTION-01.json | 689fd45bc55bac221a4bf4027b7cb0956d6c82112e8a7fdf62b317f15bd76e93 |
| FIXTURE-UV-ENV-REPAIR-CANDIDATE-R18H-01/m1_b1_fixture.py | ddf69f96be175d826fcc5327f522479405ad79e5978e1b05f0efe665813ecddf |
| FIXTURE-UV-ENV-REPAIR-CANDIDATE-R18H-01/RESULT.json | baae50f5b25939ba70aea07626f3ccf7322d5ec36c6056258d007be6de0d2bf0 |
| FULL1-FIXTURE-UV-ENV-CANDIDATE-EXECUTION-01.json | 93159046c3d5ee3647497db9a2929d1f042db3328ab9274288309b97f61d64d1 |
| FULL1-AUTHORITY-JOIN-CONTROLS-R18H-02/RESULT.json | 59a3ef66d76e23229bc964a4d21f770abc76e00a3dc50f6b2676ab13508ab8be |
| FULL1-POSTTERMINAL-AUTHORITY-R18H-V3.py | 75b0f3fb9d7d1b1fc5014c21151c89ded72c628b14a780c5e63a7a3ae3335855 |

最终独立限定 review 已完成并保持 HOLD：`B/FULL1-SNAPSHOT-AND-FIXTURE-UV-CANDIDATES-INDEPENDENT-FINITE-REVIEW-01.md`，SHA `7878cc15ead572c71f478221180e6df172d1db1e70d0821dab24047a47b0eec8`。报告核查 exact 新工具、actual30项控制、uv诊断、unsigned候选和失败capture02的执行/pins闭包；未重跑现场、未颁发新工具/业务采用。原独立 session `7F698CD6-0926-4239-9380-5E29ED607960` 已 Completed，另一旧command探针也已 Completed。

最新 restart 为 `docs/reviews/v25-m1-b1-r18h-full1-failure-next-session-prompt-2026-11-20.md`，private checkpoint 为 `B/R18H-FULL1-FAILURE-CHECKPOINT-01.json`。当前未应用候选、未启动新 lane/FULL2、未提交未完成里程碑。
