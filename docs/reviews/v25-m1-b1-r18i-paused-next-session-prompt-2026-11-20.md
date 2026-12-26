# v25 M1/B1 r18i — 用户暂停后的当前 session 重启提示

2026-11-20。用户最后指令：**「暂停工作，留下重启需要的提示词，我以后就在当前 session 重启工作。」** 当前已暂停；不要仅因读到本文自动恢复执行。用户随后明确要求继续时，按本文接续，不从 r18h 重新开始。

**FULL1 FAILED；B1 UNVERIFIED；M1 INCOMPLETE。新 source / 工具尚未采用，formal capture NOT_STARTED，helper/PG 生命周期未启动，fresh PREFIX/FULL 未启动，FULL2 未启动。无暂存、commit、push。** 本轮所有活动 child 已 Completed；root 查询 direct child running=0，不等于全工作区全局进程盘点。暂停时未重新探测全局进程。

## 固定位置与暂停现场

- ROOT=`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。
- RepoPrompt worktree ID=`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch=`v25/m1-b1-closeout-2026-11-15`。
- HEAD=`324ca7396b7f72ce5de8555766162bed618a630f`，source pair 暂停确认 index 空；未改/切换 main。
- 批准解释器=`/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`；资格脚本不可默认交给 worktree uv 选解释器。
- B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`。
- Q=`prompt-exports/v25-b1-r18i-source-qualification-20261120-01`；H=`Q/helper-r1-r4-revision-01`。
- O=`prompt-exports/v25-b1-r18i-outer-resolution-20261120-01`；O2=`O/revision-02`。
- T=`prompt-exports/v25-b1-r18i-success-tools-20261120-01`。
- C=`prompt-exports/v25-b1-r18i-item1-source-coordination-20261120-01`。

先读 `Q/PAUSE-CHECKPOINT-01.json`、本文，再按下列精确报告恢复。暂停 checkpoint 记录命令 actual exit0；**Q/final-source-capture-01 不存在，formal capture 没有 actual exit 或输出 pin，绝不能称 capture 已通过。** source 最后由 root 独立核验为下述459793/757，此后该 source owner 未改生产文件；暂停时未重算全量。

## 保留的 r18h 历史，不能追补

必须同时保留并参照 `docs/reviews/v25-m1-b1-r18h-full1-failure-next-session-prompt-2026-11-20.md` 与其调查报告；其中是旧source/失败lane的历史，不是当前source仍未修改的声明。

- 旧 FULL1 lane 已消费，278commands/A4 begin后 fixture bootstrap 失败；worker RuntimeError/exit1/pg_completed=false，原 helper 具体异常被隐藏，未直接观察原 ModuleNotFoundError。
- 无 owner/completion.json，原 outer unresolved_discovery 两条 PGID41536/41562 虽 settled，absence=null，严格空列表 guard 仍失败。
- 原 PG=`FAILED_RUNTIME_RETAINED`、cleanup_failed=true，owner=`NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`。保留 `/private/tmp/v25-m0-pg-9vt2qfhf`，不删、不归档、不改RETURNED；晚期 GONE/EMPTY 不补旧cleanup。
- 不复用、重render/sign/PREPARE/launch旧lane；不自动retry/FULL2，不postexit重造evaluator/Builder/session/seal。
- 旧 source753/aggregate9b068…已留原件；本轮有明确新source修复路径，不能再要求它等于当前文件。frozen `v25/harness/m1_b1_regression.py` SHA仍 `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`，禁止修改。

## 本轮完成的证据与当前版本

### 1. 只读恢复核验已完成

`C/RESULT.json`、`C/COORDINATION-PLAN.md`：1824 pin引用/950文件匹配，旧RUN34166 metadata匹配failurecapture02；289 native身份无same-birth live、组EMPTY，retained PG metadata稳定。仅该次观察，不补历史cleanup。free当时19710443520B/device16777229，**重启后须重新观察**。旧R=2478739456B不等于新reserve。当前RESUME external使用device16777229，不直接复用旧16777231 capture。

### 2. outer原次discovery resolution修复及Oracle处置已完成有限资格

读 `O2/RECONCILIATION.md`、`O2/RESULT.json`、`O2/FINAL-SOURCE-LIST.json`、`O2/REVISION-02.patch`，以及O原handoff/patch。

root统一Oracle **2/2完成**，两lane全部实质主张在O2表中逐项accepted/rejected/unresolved，root已读全文。完整原review保存在 `O2/ROOT-REVIEW-EXPORT.md`。旧833b消费者实际接受两条正确重pin反例，新版拒绝；已修raw leader双向完整配对、强制query_arg存在且typed int1。补stub兼容但缺context不授成功；独立member缺逐PID absence仍拒；固定错误码白名单、身份/顺序/128-129组/4096-4097行预算等控制已补。

最终actual exit0：70 resolution controls、21完整discovery、完整joint（40 seams + 5 real-group + zombie observer）、before/after反例对照。native算法与frozen未改。旧51/21/28只对应各自旧pins，不能累加或转签。

生产 `Guardian.launch()` 在classify/outer-result前实际消费；外部纯文件接口：`validate_discovery_resolutions(guardian_root, outer_result['cleanup'], outer_result['registered_groups'])`。保持unresolved==[]，每项当次完整证明持久化/回验后才入resolved，旧debt保留。正式采用仍HOLD。

### 3. helper UV及输入/启动/终态协议已修，补正核验未完成

读 `H/HANDOFF-R1-R4-01.md`、`H/REVISED-HELPER-PINS-01.json`、`H/controls-03-EXECUTION.json`及实际55项结果、`H/GUARDED-FIXTURE-QUALIFICATION-DESIGN-02.md`、双payload候选及ROOT/OWNER/RESERVE schemas。

原31项controls05启动导入版本经过独立审查：`prompt-exports/v25-b1-r18i-helper-independent-review-20261120-01/REVIEW-01.md`，提出R1真实uv路径、R2post-main origins、R3admission/终态join、R4固定执行输入。owner据此在原四文件补正，最终55项controls03 actual exit0（39/55/55各绑定各自版本，不累加）。pre-main receipt记录argv/flags/sys.path/bootstrap，post-main受限atexit producer记录后续实际origins；父fixture消费live关联和正常cleanup后final receipt，不对死helper做live验生。v24.load也走固定source loader。原setup/server、worker FULL_SUPPORT、PG工具语义/native算法保持。

**独立补正核验被用户暂停，INCOMPLETE，无新版PASS。** reviewer只读新handoff/helper_identity/fixture/双payload并列目录；尚未核REVISED pins、controls03实际55项触达/exit、DESIGN-02及ROOT/OWNER/RESERVE schemas；无完成交叉核验的必须修发现。本次补正核验没写新报告/pins。原REVIEW-01/PINS-01仅适用旧31项版本，不能转签新55项。双payload仅候选/compile，未执行preflight或生命周期。

### 4. snapshot成功工具原协议修复已有限资格，未采用

原调查：`prompt-exports/v25-b1-r18i-tool-qualification-20261120-01/{INVESTIGATION-AND-LOAD-BEARING-CONCLUSION-01.md,MINIMAL-REPAIR-AND-QUALIFICATION-DESIGN-02.md}`。原负控link有明确negative_link协议，不能泛豁免。独立工具审查：`prompt-exports/v25-b1-r18i-tools-independent-review-20261120-01/REVIEW-REPORT-01.md`。

最新 `T/REVIEW-REPORT-04-PROTOCOL-REPAIRS.md` SHA `b8633f6d00e45387b96ffee15d441c7d34cf8b8664a2ac83ae4f61639b606c06`；`T/PROTOCOL-REPAIR-QUALIFICATION-CLOSURE-01.json` SHA `81743df88b23d94f71e27d98b51969633dc956bbf5a6e8de4a81a7859f3a2001`。root已读最新报告，尚未完成其全部pins/修后证据的独立核验/采用。

已修F1无LF canonical与原producer依赖（旧控制注入掩盖兼容错误）、F2精确target非absent REG/SHA闭包、F3准确reason负控，并将pin改1MiB流式保留身份/预算。最新protocol=`snapshot_protocol_v3_05.py`，gate06/adapter02/binding02/七consumer09。19项协议、35项固定新outer真实adapter兼容 actual exit0，非旧68/64/27转签。128MiB pin成本/256文件64MiB样本actual exit0；仅受控file-only，不证明真实完整A4的3s/4GiB性能。

consumer09仍有旧业务常量及无条件final-binding HOLD；新source aggregate/count/package/release/lane/recipe/toolmanifest未完整绑定；无真实success main余下body执行，不能生成当前旧失败RUN成功assignment。

## 当前完整source候选与root已准但未做的capture

候选：`H/FINAL-SOURCE-INPUTS-CANDIDATE-03.json`，3046B / SHA `5768a8e8b9d8557ee43e42a2e273053a0d2ef3901a0bf367ff9d8cc4176a3ba7`。

aggregate=`4597939f9d6acf18b45a56ed9e72b4eab84fda279791619e00f7dc06786a2edb`，实际757行；相对baseline753：3 changed、4 added、750 unchanged、0 removed。root实际stream hash全部757文件、重算aggregate/delta并核全部handoffs/HEAD/index，exit0，记录 `Q/ROOT-SOURCE-CAPTURE-INPUTS-CHECK-01.json`。**仅批准FORMAL_B1INPUTS_CAPTURE_CHECK_ONLY，不是source采用/PG/helper/lane授权。用户暂停到达前尚未执行。**

| 当前变更文件 | bytes | SHA256 |
|---|---:|---|
| v25/harness/m1_b1_fixture.py | 7538 | e2a58cef389465e50d032a43e7bbd872c0c975c99b7280c28972f3bca99f6e09 |
| v25/harness/m1_b1_outer.py | 97938 | 5c6bc223207b34ad99f8f3b254cc9b53f0ec16e783466d3c33d71b7b906b3de2 |
| v25/tests/test_b1_discovery_controls.py | 22933 | da1c5e4c98ac147de710aa8e42d045e5931ec1a363ef1676fa4166b87d6350a7 |
| v25/gate/b1_helper_profile.json（新增） | 2512 | b0fc94fa2c580871df0ed621acd694dc493ac10cb682f3afcca24be3897b9490 |
| v25/harness/m1_b1_helper_identity.py（新增） | 35450 | 585406f9f0078f152f431771e088e59829bdc62002fe853ef33af381adca4abb |
| v25/tests/test_b1_discovery_resolution_controls.py（新增） | 33811 | 87944636d6b215723ee1365f007902e0d4899754da36d8bbe3140e612a7c886c |
| v25/tests/test_b1_helper_identity.py（新增） | 21834 | baf40794150301c1f1bc82d46dd06c62588c7b20ff1d487b49a4ed47d5fe79db |

capture driver=`Q/FINAL-SOURCE-CAPTURE-R18I.py` 9956B / SHA `da712f723c49ba4283c84528af3b810d3ac7ba0b346603a564106de9abf07ba5`。重启核pins/HEAD/现场与暂停输出不存在后，可接续原已授权的一次capture，不能声称本轮已执行：批准Python -I -B driver，`capture --expected-inputs <H候选绝对路径> --expected-sha256 5768a8e8b9d8557ee43e42a2e273053a0d2ef3901a0bf367ff9d8cc4176a3ba7 --output-dir <Q/final-source-capture-01绝对路径>`。若目录已存在，先查真实状态，不覆盖/盲重试。

source七域还未定稿；draft与未实测生命周期边界在H和Q。不得把capture/check或7域静态复用草案当成完整资格/采用。当前external应选RESUME device16777229声明、批准112worker closure+独立helper profile；不把旧112或PG四executable声称覆盖全部helper。

## 重启后的顺序

1. 用户明确恢复后，先只读核本worktree/HEAD/完整porcelain、暂停checkpoint/最新pins/free/quiescence；不要重跑已通过controls，无新证据漂移不再开同一Oracle。保留全部旧FAIL/UNKNOWN/失败目录。
2. 接续上述已批准但NOT_STARTED的formal B1Inputs capture/check，独立完成helper R1–R4补正核验和双payload具体入口审查；核最新工具F1–F3修后证据。输入改动须另版，不转签旧pins。
3. source七域逐项裁定真实新增执行/精确复用/未实测义务，独立/root资格结论；必要guardian fixture资格要固定最终source、owner共同lease/存量PG责任、fresh reserve与输出根、payload/launcher pins，先无runtime准入负控。只有具体入口接受后才具名一次真实lifecycle，不能裸helper/with绕守卫。
4. 再按原计划fresh PREFIX predecessor、新F/R reserve/finalpackage/release/独立root闸口、新lane完整FULL1；原284/607/6679/6634/30/3/6、A2/A3/A4/PG/consume/resource/delivery/cleanup/原proofvalidator全部实过后才FULL2及B1合取收尾。原13GiB start/8GiB floor/5.5GiB abort/6GiB max/4GiB sampledRSS/0.5s/command240s32MiB/full14400s/outer14430s等不降。
5. 全部B1/FULL2/硬性收尾工件全绿后才按AGENTS逐路径commit/push；当前禁止把未完成里程碑提交。不force、git add -A/.、跳hook或动main。无真实provider测试。

## 已保留child sessions（当前均Completed）

- source/helper实施：`5AC1753C-79E9-415A-A1F8-F8084787E870`（暂停checkpoint完成；可steer恢复）。
- outer修复：`9FA743C6-687F-46FC-9E0C-2CFE2FDE022A`（revision02完成）。
- success-tools：`3CB8B940-2B12-49C9-9E8B-20092182F7A3`（报告04完成）。
- helper独立补正核验：`3B32BDCC-D0BD-4CA6-87E4-BCBEB6FE87D7`（用户暂停，INCOMPLETE；按上述已读/未核范围继续）。
- 工具独立review：`76BD9992-63F2-432B-9D77-7737E3832003`（F1–F3报告完成，未审修订版）。
- 初始只读协调：`141027F8-5B6D-4761-845A-6BA47B47FBCE`（完成）。

用户要求协调/分派实施的工作方式继续适用；先验证绑定再steer，避免在隐式main执行。重启不必清理这些session或prompt-exports。ignored prompt-exports可用read_file读取，但在manage_selection可能失效；上一轮两次pre-provider Oracle失败不能当review，root后续清selection+选择生产文件+附件actual patch成功完成2/2，已对账，不需重复该review。
