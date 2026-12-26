# v25 M1/B1 r18h — restart after actual FULL1 fixture failure

2026-11-20。**FULL1 FAILED；B1 UNVERIFIED；M1 INCOMPLETE。** 取代旧“FULL1 running”与r18g/早期r18h“未启动”状态。当前没有 runtime/diagnostic 长任务或待处理 child；保留所有失败与消耗 lane，不重试原 lane、不启动 FULL2、不清理 retained PG。

工作树 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；分支 `v25/m1-b1-closeout-2026-11-15`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。未暂存、commit、push。

B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`；REV=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`；L=`REV/r18h-json128-full1-release-01/lanes/full1`；RUN=`L/run-01`。

先读：

1. `docs/investigations/v25-m1-b1-r18h-full1-fixture-python-selection-failure-2026-11-20.md`。
2. `B/FULL1-SNAPSHOT-AND-FIXTURE-UV-CANDIDATES-INDEPENDENT-FINITE-REVIEW-01.md`（SHA7878cc15ead572c71f478221180e6df172d1db1e70d0821dab24047a47b0eec8；限定审查完成，最终HOLD）。
3. `B/R18H-FULL1-FAILURE-CHECKPOINT-01.json`、`B/FULL1-FAILURE-CAPTURE-R18H-02/RESULT.json` 与 `B/FULL1-FAILURE-CAPTURE-EXECUTION-02.json`。
4. `B/FULL1-FIXTURE-PYTHON-SELECTION-DIAGNOSTIC-01/RESULT.json`、`B/FULL1-FIXTURE-PYTHON-SELECTION-EXECUTION-01.json`。
5. `B/FIXTURE-UV-ENV-REPAIR-CANDIDATE-R18H-01/RESULT.json`、同目录 `repair.diff`/`m1_b1_fixture.py`；`B/FULL1-FIXTURE-UV-ENV-CANDIDATE-EXECUTION-01.json`。
6. `B/FULL1-POSTTERMINAL-ORACLE-RECONCILIATION-01.md`（1路完成/1路失败，无额外Oracle轮需要；仅两项snapshot发现已处理）。
7. 旧 `docs/reviews/v25-m1-b1-r18h-full1-next-session-prompt-2026-11-20.md` 只作此前PREFIX/FULL1发布和固定包背景，不能继续其运行状态或重启动作。

## 已完成的范围

- 用户已授权提高读取上限、压缩不用测试工件并推进PREFIX/FULL。JSON128版本及六组退休RUN归档已实际完成，前阶段记录净回收约21.48GB；不重复索要该授权、不重复归档、不得删source/fixture/历史archive/未授权外部cache。
- 新PREFIX完整原recipe独立/root验收及predecessor已完成；仅qualification，旧诊断exit2和限制保留。`B/ROOT-PREFIX-ACCEPTANCE-R18H-JSON128-01.json`、`B/PREFIX-PREDECESSOR-ACCEPTANCE-R18H-JSON128-01.json`。
- FULL1正式包review/sign/PREPARE/setsid启动已完成且消耗。packageSHA4cc8c7480c94684e26e4aa7faedd7b114ede4c74617d27091e009f636035df91，releaseSHA2e19cb0bf4d64e0476aae28a347c14441ab33eb07c2202b3af7fa942679ba7a9；不得重新render/sign/PREPARE/launch该lane。
- 原source753/aggregate9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15仍逐项size/hash匹配；regression SHA7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8不得修改。approved Python仍为 `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`。

## FULL1实际失败与不可更改事实

278commands，A4 begin存在；worker FAIL/exit1/RuntimeError/fixture_launch_attemptedtrue/pg_completedfalse。原failurecontext到fixture.__enter__:66/setup_db._read_helper_endpoint:215（helper报告endpoint前退出），worker.stderr原marker `v25_private_pgdata_bootstrap_failed`。原helper具体异常已被bootstrap隐藏；**未直接观察原ModuleNotFoundError**。

outer/owner command-result exit1；原launchlog最后owner_terminal exit1/log_failedfalse。无owner/completion.json；owner/launcher-failure.json为AssertionError/operationpostflight.original_outer_terminal/actualexit1/PG_ownerNOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE。

outer cleanup errors[]/all_registered_gonetrue，但unresolved_discovery有2条settled terminal_leader_unproved_members（PGID41536/41562，absence=null），原空列表guard仍失败。PG原FAILED_RUNTIME_RETAINED/cleanup_failedtrue；保留 `/private/tmp/v25-m0-pg-9vt2qfhf`0700及bootstrap，不能删或改PG RETURNED。

失败capture02实际exit0（RESULT SHAd3dd70d6ab7ffe9efdf880e9e434f5cc96b3a76f354e14130276ff9c94d596ff；EXECUTION SHAd44c7f32fca73713f815d6667a7575f422b4ee473892bcbf026897659144b4ee）。34166metadata entries两遍一致、source753匹配；289晚期native无同birthlive、所查组EMPTY，仅当时观察，不补历史cleanup/PGreturn。capture01实际exit1/无RESULT，保留。

## 已复现的诊断与unsigned候选

原fixture以uv run python/cwd工作树启动helper，未设UV_PROJECT_ENVIRONMENT；工作树.venv缺pgembed，approved主checkout.venv有editable pgembed。

actual禁网import-only对照（新HOME/cache，不写失败RUN/retainedruntime、不helper/get_server/PG/provider）：默认uv选worktree.venv，importserver为ModuleNotFoundError/missing_modulepgembed；UV_PROJECT_ENVIRONMENT=approved.venv时importserver成功。诊断不是原helper调用的精确重跑或A4gate，不能据此称PG已能正常启动。

unsigned候选仅`import sys`及fixture environment的`UV_PROJECT_ENVIRONMENT=sys.prefix`；原fixture源SHA4aefe1bebec1e991989df1cacd6a276d54ef0427a11e61afd4aeea3e6eb8f7ee保持。候选SHA ddf69f96be175d826fcc5327f522479405ad79e5978e1b05f0efe665813ecddf。actual候选生成/逆AST及隔离提取environment语句检查exit0；独立review确认完整逆bytes exact。**未应用、未sourcequalify、未验证完整fixture/PG/cleanup。**

## 新工具仍HOLD

PGREQUEST reader03恢复128MiB+必需capture，31有限controls；helperV2的27、binderV4dispatch/static18控制各自实际exit0，不相加冒充业务覆盖。Oracle两项snapshot缺口另版修：helperV3（SHA75b0f3fb9d7d1b1fc5014c21151c89ded72c628b14a780c5e63a7a3ae3335855）全量current snapshot比较；quiescence05显式onerror抛错。actual30控制含相同bytes换inode/新member/PermissionError拒绝，通过但仅synthetic。

最新链helperV3/quiescence05/delivery04/commandV4/cleanup05/binderV5/resourceV5均未采用、未执行success main。唯一实际nonregular是`guardian/batch/copy-order-controls/symlink/workspace/extra.rs`；成功snapshot仍blanket REG/DIR拒绝它。不能删除/跟随/不经原source裁定就豁免该负控fixture；这是独立工具兼容待办，不能冒称30controls=FULL兼容。当前失败RUN无成功completion，也不得生成成功immutable assignment/binder/resource/PASS。

## 后续顺序

1. 先只读核最新checkpoint/pins/free与quiescence，不重复任何旧consumed lane或candidate控制。空间快照约19.7GB会变化；不能降低F/R/其他资源guard。
2. 保持已完成PREFIX及失败FULL1的历史状态。对unsigned UV修复的采用属于更换固定source输入：在明确的新source修复/qualification路径下推进，先保留原source，再资格与独立review，不借旧source/PREFIX接受直接发布。用户原提高上限/压缩授权持续有效，不重问已授权事项；本候选和report本身不授权source替换/自动重试。
3. 同时调查原2条unresolved discovery的source/native时序，保留原空guard；对负控symlink建立原source声明和完整capture/metadata协议的精确资格，另版修success工具，不降低标准或改原RUN。
4. 只有新source完整资格、环境/PG责任与工具资格、freshPREFIX predecessor、独立/root reserve/finalpackage/release均到位后才考虑新lane。原fixedregression不变；新source可能使旧candidate接受失效；不得自动retry/FULL2或复用当前机会。
5. FULL1原完整284/607/6679/6634/30/3/6、A2/A3/A4/PG/consume/resource/delivery/cleanup/原proofvalidator及独立/root验收实际通过，才能另派FULL2。所有postexit evaluator/Builder/session/seal重造禁止；只读schema3/单项工具PASS绝不是B1PASS。
6. 全部B1/FULL2/收尾工件全绿后才按AGENTS逐路径commit/push；当前禁止提交未完成里程碑。结束如仍未完成需新restart，准确保留FAIL/UNKNOWN/未采用/实际执行边界。

独立RepoPrompt session `7F698CD6-0926-4239-9380-5E29ED607960` 已完成最后限定review并停止；`8EAA3B6F-0321-4788-97F2-891550A9300E` 旧command探针也Completed。无待处理subagent，不依据旧报告创建新PASS。所有长任务仍用setsid/DEVNULL、O_EXCL、保留失败；严禁重建清理后的目录或晚期GONE修原cleanup。
