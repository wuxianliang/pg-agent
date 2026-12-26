# v25 M1/B1 r18d — 关机交接与重启提示（2026-11-18 18:40）

## 1. 当前落点

- Worktree：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- 分支：`v25/m1-b1-closeout-2026-11-15`；HEAD `324ca73`（M0 baseline）。
- 未提交任何东西；M1/B1 的工作仍全部是未跟踪/未暂存状态（保持原样）。
- 无运行中的 agent、cargo、python、postgres 进程；无后台 job。

## 2. 已完成到哪一步

1. **r18d 源码与资格**：752 files，aggregate
   `6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`。
   变更 = 新增 `v25/harness/m1_b1_e11_preflight.py`；修改
   `v25/harness/m1_b1_a4_source_controls.py` 与
   `v25/tests/test_b1_a4_source_controls_equivalence.py`。
   `m1_b1_regression.py` 保持字节冻结（27,337 B，
   `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`）。
2. **资格/回绑**：`revisions/r18d-source-refresh-01/qualification` 12 文件，
   `SOURCE-RECHECK = ALL_752_ROWS_RECHECKED`，R4 rebind =
   `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`。
3. **lane 构建**：`revisions/r18d-full1-release-01`，15 包文件 + `SEAL-R18D.json`
   （`e20a485257f920077c97d0b96ca656248f8460ac0bd103bc8e554c19d16953e8`）；
   spec `be1fbfdcfe6797ca77260ab05f29eed94657d100fb730c059a0ca9d01a0066c3`；
   `execution_state` 原为 `UNRUN; RELEASE_ADMITTED; AWAITING_PREPARE`。
4. **第二次独立 review（b）PASS**：
   `docs/reviews/v25-m1-b1-r18d-full1-rebind-independent-review-b-2026-11-18.md`
   （18:22 完成；第一次 review 的 FAIL 记录保留）。
5. **PREPARE 已执行一次**（18:30）：生成
   `lanes/full1/preflight-01/` 与 `ROOT-RELEASE.json`
   （`a1808ad115a8f5884abd209c9cc25e3c7ea99e892a31303c5330785631817a14`）。
   这已消耗该 lane 的一次 PREPARE。
6. **FULL1 run-01 已启动但被终止**（18:31:54 启动，18:37:44 abort）：
   - 父链：`bash 67888` → owner python `67891` → guardian `67894`。
   - `bash` 与 owner 消失后，guardian 在 `guardian.parent_identity` 处
     `ContractError` / `b1_resource_monitor_failed`，abort 并清理。
   - `outer-result.json`：`exit=-15`、`classified_exit=2`；
     `cleanup.all_registered_gone=true`、`cleanup.errors=[]`。
   - 23 条内层命令：21 条 `exit 0`；最后两条 cargo build 被 cancel（`exit 101`）。
     没有 `batch/result.json`。
   - `launcher-failure.json`：`b1_guardian_batch_unverified`（exit 2）。
   - **没有证据表明 FULL1 的 gate 失败**；它是被父进程终止的，属于启动/托管问题，
     不是 lane 或被测代码的缺陷。
7. **run-01 已消耗**：lane spec `retry=false`、owner 记录 `retry_forbidden=true`。
   本 lane 不能原地重跑；需要新的 revision。
8. 磁盘：`18,067,279,872 B` free（约 16.8 GiB），仍高于 13 GiB start gate 与
   8 GiB run floor。

## 3. 下次要做什么

1. 先只读复核：
   - `docs/investigations/v25-m1-b1-r18d-a4-source-control-order-fix-2026-11-18.md`
   - `docs/reviews/v25-m1-b1-r18d-full1-rebind-independent-review-b-2026-11-18.md`
   - `revisions/r18d-full1-release-01/lanes/full1/run-01/guardian/` 下的
     `abort-before-cleanup.json`、`outer-result.json`、`launcher-failure.json`
   - 确认 source aggregate 仍是 `6c7f57a7…`（752 files）。
2. 用**同一 qualified source**（不改源码）建新 lane，建议
   `revisions/r18e-full1-release-01`，`campaign_retry_of` 写
   `r18d-full1-release-01/run-01`，原因写“parent owner/shell terminated during
   run; guardian aborted at guardian.parent_identity; no gate failure”。
   需要重新出 seal/delta、重新 pin `ROOT-OWNED-VALIDATION.py` / validator，
   并在 PREPARE 前做一次独立 review（沿用 r18d 的两次 review 流程）。
3. PREPARE 一次（repo root）：
   `umask 077 && /Users/wxl/Projects/pg-agent/.venv/bin/python -I -B <L>/PREPARE.py`
4. **必须脱离前台 shell 启动 FULL1**（这是本次失败的直接教训）：
   `umask 077 && setsid /Users/wxl/Projects/pg-agent/.venv/bin/python -I -B <L>/ROOT-OWNED-VALIDATION.py --root-release-sha256 <ROOT-RELEASE sha256> FULL1_ONLY </dev/null ><lane>/launch.log 2>&1 &`
   - 不要用前台 bash 工具调用等待 FULL1（会因工具超时/会话结束杀掉 owner，
     guardian 随即 abort）。
   - 启动后立刻返回；通过 `run-01/guardian/heartbeats/`、
     `outer-result.json`、`launcher-failure.json` 轮询。
5. FULL1 结束后走 B1 validator/独立 review；只有完整通过才谈提交。
   提交时按 AGENTS.md：逐路径 `git add`，不 `git add -A`，不 force push。

## 4. 重试授权

本次重试需要用户明确授权。若同意，请在重启提示词中保留：

> 授权 r18e FULL1 重试：r18d run-01 因前台 owner/shell 被终止而 abort，
> 无 gate 失败、无残留进程；用同一 752-file qualified source 重建 lane，
> PREPARE 一次并脱离会话启动 FULL1。

## 5. 不要做

- 不改 `v25/harness/m1_b1_regression.py`（字节冻结）及 W2AB/R4 引用。
- 不在前台工具调用里跑 FULL1；不重跑已消耗的 `r18d-full1-release-01/run-01`。
- 不 `git add -A`；不提交/推送未通过 B1 验收的中间状态。
- 不在 gate 中开真实 provider 网络或真实 PG（除既有受控入口）。
