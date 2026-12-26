# v25 M1/B1 r18h — FULL1 actually running, next-session prompt

继续推进 B1 收尾。以下为2026-11-20当前事实，取代旧r18g及早期r18h“PREFIX未收口/FULL1未启动”状态。用户已明确授权提高读取上限、压缩闲置测试产物并推进PREFIX/FULL，不重复索要授权。

工作树 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，分支`v25/m1-b1-closeout-2026-11-15`，HEAD324ca7396b7f72ce5de8555766162bed618a630f。

B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`；REV=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`；T=`REV/r18h-json128-full1-release-01`；L=`T/lanes/full1`；RUN=`L/run-01`。所有路径相对于当前工作树。

先读：

1. `docs/reviews/v25-m1-b1-r18h-prefix-full-progress-2026-11-20.md`。
2. `B/PREFIX-ORIGINAL-RECIPE-INDEPENDENT-ADJUDICATION-R18H-01.md`、`B/ROOT-PREFIX-ACCEPTANCE-R18H-JSON128-01.json`、`B/PREFIX-PREDECESSOR-ACCEPTANCE-R18H-JSON128-01.json`。
3. `docs/reviews/v25-m1-b1-r18h-full-request-oracle-reconciliation-2026-11-20.md`。
4. `B/FULL1-R18H-REQUEST-V12-SCOPED-STATIC-CANDIDATE-AND-RESERVE-METHOD-REVIEW-01.md`、`B/FULL1-R18H-REQUEST-V12-FINAL-PACKAGE-INDEPENDENT-REVIEW-01.md`。
5. `B/FULL1-ROOT-PACKAGE-APPROVAL-R18H-REQUEST-V12-01.json`、`B/FULL1-REQUEST-V12-ACTUAL-PREPARE-01.json`、`B/FULL1-REQUEST-V12-ACTUAL-LAUNCH-01.json`、`B/FULL1-REQUEST-V12-PREPARE-LAUNCH-EXECUTION-01.json`。

## 目前已完成

- JSON单份读取上限已版本化提升到128MiB；6组退休RUN完整验证后归档，净释放约21.48GB。仍被消费的r17g展开输入、r18g失败RUN及所有旧source/fixture/工具/失败证据保留。没有清理外部Chrome cache。
- 固定source753，aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`。**不得修改** `v25/harness/m1_b1_regression.py`，SHA `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`。本轮独立final review重hash753成员匹配。
- PREFIX完整原recipe独立审计PASS，仅completed PREFIX qualification；independent audit SHA `6cb71e1059b045dc4f3b96c6d164d65c9fa04ff03f134051ca24b821ce26f9eb`，blocking/unchecked空。Root实际采用及predecessor已创建，执行exit0。保留晚期base不可重采、owner缺独立wait、parent-only RSS未序列化/非连续sampling限制；不重建base，不把旧失败改PASS。
- 原register_spawn request是canonical无LF；qualified profileV3只纠正该domain，其他JSON仍LF，resource/association predicates exact。实际PREFIX resourceV11 exit0，readset3949517B+report1326633B，保持单份8MB/总12MB；独立严格v3解码6622captures全部原字段/稳定性通过。V11整数ancestor索引仅表示压缩。
- 当前FULL候选rendererV12/P4经过独立资格和**真实正式包**单独review；新层final review已完成。旧V11/P3建议因预验证和负控问题暂停，保留不执行。Oracle2/2的全部claims处理已记录，不再额外Oracle轮。

## FULL1已经消耗启动机会，不可重跑

Actual one-shot PREPARE exit0后已setsid/DEVNULL启动FULL1；不要再次render/sign/PREPARE/launch同一lane，不要因看到旧prompt而重启PREFIX。

- owner PID `88568`，guardian PID `88570`（仅当时身份，不能只按PID信任后续进程）。launcher返后不等待owner。
- `L/ROOT-RELEASE.json`3019B/SHA `2e19cb0bf4d64e0476aae28a347c14441ab33eb07c2202b3af7fa942679ba7a9`。
- `L/preflight-01/FROZEN.json`22239B/SHA `573baf636db8435d49d63c80871485b7607980a1ce4ba8a9655c8c0e2d5cbebb`。
- signed manifest10678B/SHA `4cc8c7480c94684e26e4aa7faedd7b114ede4c74617d27091e009f636035df91`。
- signed upstream4207B/SHA `2291239abc7c9610df8bc45c4ad617589babf6c4f229e26df7788691334b2d19`。
- detached receipt243B/SHA `87abc2636ca17f3f48719a523e980ca2c3d922d4e2acb4429aa1fa07709b6b9c`。
- root technical approval13465B/SHA `b20319a923a5f38ba876ae6e468c2f3ee945f5ae580c925f1d9af76c19dbe5dd`。
- unsigned snapshot122259B/SHA `f1b96abb261c308b9940470f7f05c731eee31408084a3d1dcfefee75ab5d0fcd`；final review SHA `384090815ea2e7f05eefdb16af4ef932615c0e603ff7b486cc5fdf6e43c612a2`。
- dry-run五envelopes与独立预期全等，sign和postsign verify实际exit0。`B/FULL1-REQUEST-V12-SIGN-DRYRUN-EXECUTION-01.json`、`...SIGN-EXECUTION-01.json`、`...POSTSIGN-VERIFY-EXECUTION-01.json`均保留。
- PREPARE实测free24476987392B；R2478739456、F16437383168，free−R>=13958643712。owner仍执行自己的原F检查；不是历史容量转移。
- 最后只读快照 `B/FULL1-REQUEST-V12-READONLY-STATUS-01.json`：128heartbeats，000127，8commands started，ownedRSS1230569472B、scratch316862464B、free24155316224B；无owner completion/outer-result/launcher-failure，owner log full_running。它只是当时进度，恢复后须重读，不是terminal/immutable/PASS。

## 当前实际工具/方法

- approved Python `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B`。
- renderer `B/FULL1-RENDERER-R18H-V12-JSON128-REQUEST.py`98768B/SHA `6f77bcd20488bbea514c510848a2fb5c948d99727a4f9e2618ec9efcb2be05b8`。
- P4=`B/FULL-DEVICE-READER-R18H-JSON128-REQUEST-04`；handoff02 SHA `c11cf504642e32a07185d088f726ca6089086ed119d914350391fb767d26cc1b`。
- actual reader `P4/full/full-reader-r18h-json128-compile.py`80234B/SHA `9fddd7d1e3f645dbfbbf26a28a0dca7295ddba6445307643d76bf4b982644470`。完整字节等legacy compile-qualified reader；JSON128/23commands完整345refs修约保留，47其他functions exact。
- actual relative companion `P4/readers/resource-profile-v2.py`5600B/SHA `db083317834d3feb143d38c62c70794616f3895e3f45441b647564df0c8352f8`，即qualified V3内容。旧P2 module资格不覆盖新companion，module02另做actual全模块/sourcepins资格，adapter04精确负控47项实际exit0。
- helperV4 SHA0104fc4d9a48d587c7ece7a8369dfbf15b1628d4e1f24a56bc015d8a3aff9ebd，signerV6 SHAc54c52d43a57211fbb90dc8fb8f733cf5c4875624ca79b57683f07f3d5bd745a。
- root actual reserve `B/FULL1-ROOT-RESERVE-FORWARD-ADOPTION-R18H-REQUEST-V12-01.json`6073B/SHA `20a1477dd2cab842f4f2921bb2c32bf1d2bc9276c3538d623a2e66c062f9f0b1`；accounting4097B/SHA `ff978c7cae14bc384ca6f82ef8e3d215d4086c92bae5d3f9799e835fb5086679`。R/F/allowance548864不降低，APFS采用政策不是新实测D_fwd。

## 下一步

1. 只读核当前实际owner/guardian终态或heartbeat、bounded log、completion/outer-result/launcher-failure与free。运行中不写RUN、不rerun、不宣称immutable；不在前台等待owner。
2. 终态后按原合同确认完整terminal/cleanup及quiescence；任何缺失/失败/UNKNOWN保留，不用晚期GONE/人工cleanup补历史。失败即调查并保留，用新版本/新lane，绝不重用消耗的机会。
3. 正常终态后完整原FULL recipe：`T/recipes/FULL-INDEPENDENT-AUDIT-R18G.json`、`T/full/DELIVERY-SCHEMA-CURRENT-DEVICE.json`、`T/AUDIT-TOOLS-MANIFEST-R18G.json`。必须包括实际FULL284/prior/A4/consume/PG/business/proof/资源/cleanup、完整delivery和所有原captured字段/原validators/supplemental/独立审计。PREFIX postterminal binder/auditor只限定PREFIX，不能不作适配就宣称审计FULL。
4. reader CLI `--bundle PATH --bundle-sha256 SHA --output NEWPATH`，schema exit3仍只是schema-only，绝不是完整FULL/B1 PASS；实际bundle/delivery/index、root授权及版本化工具需先按原合同建立，不能制造数据或改旧RUN。
5. FULL1原validators及完整独立/root验收实际通过后，才为FULL2创建独立新candidate/forward-reserve/前驱链及单独review/sign/PREPARE。当前FULL1-only adopted method、renderer/helper/signer不得直接扩成FULL2许可。
6. FULL2/全部validators/完整独立验收及closure docs全绿后，才按AGENTS逐路径commit/push。当前B1 UNVERIFIED、M1 INCOMPLETE，未暂存/提交/push。

原独立review session `7F698CD6-0926-4239-9380-5E29ED607960` 已完成本轮最终报告，当前无待处理子agent。需后续原recipe审查可继续同session，消息自包含；不新建children，不依据旧结果提前mint PASS。signer Package要求fresh lane，运行后不要再执行fresh-package verify来制造预期拒绝；签前/签后验证receipt已保存。

所有长任务setsid/DEVNULL；无真实provider调用，不启动正式FULL合同以外的PG。保留已pin文件和失败；不得改regression，不得git add -A/force-push。若结束时仍未完成，更新实际状态和接续文档，明确当前长任务是否仍在运行。
