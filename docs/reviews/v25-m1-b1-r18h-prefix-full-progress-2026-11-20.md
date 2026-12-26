# v25 M1/B1 r18h — authorized JSON128 / archive / PREFIX–FULL progress

2026-11-20，恢复后的推进记录。用户已明确授权提高读取上限、压缩闲置测试产物，并推进 PREFIX 和 FULL。旧 `v25-m1-b1-r18h-next-session-prompt-2026-11-20.md` 的“尚未获授权、未启动”状态已被本轮实际工件取代，不能据旧状态重复启动。

B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`；REV=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`。分支 `v25/m1-b1-closeout-2026-11-15`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。

## 已落实的授权

- 新版本 PREFIX/FULL reader 的单份 JSON 读取上限为 134217728 B；旧 reader、失败、旧 RUN 均保留。producer canonical 输出修复也采用新版本，不修改固定 source/fixture/regression。
- 6 组退休 RUN 已按 eligibility、独立依赖审查、完整归档验证后压缩保留。原分配量减去归档字节共约 21.48 GB。前三组结果见 `B/R18H-ARCHIVE-RESULT-01.json`、`B/R18H-ARCHIVE-EXTRA-RESULT-01.json`、`B/RETIRED-ARCHIVE-R5-COMPLETION-01.json`。仍被 PREPARE 读取的 r17g 历史输入保留展开，r18g 失败 RUN 保留，未清理外部 Chrome cache。
- 归档后 accepted QD capture 原字节一致。恢复后另逐项读取 753 个固定输入，全部 size/hash 匹配；aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`，设备 `16777229`。regression SHA `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`。

## PREFIX 实际运行

目标 `REV/r18h-json128-prefix-release-01`，owner PID 28845，guardian PID 28847。一次 PREPARE 成功后已通过 detached/DEVNULL launcher 启动，不得重复消耗机会。ROOT-RELEASE SHA `67b1b58640742cb8120584ddcf4424d84fe26d99c4c02f47c765e6abb04bd955`；signed package SHA `6a986aa7f29b6fdb104fed5618129dac04325cac9d5d1f69835b1decba30387c`。

本轮 PREFIX 已实际终态，278 commands /23 compile；worker/guardian diagnostic exit2，owner exit2由 bounded terminal log和固定source推导，缺独立owner waitreceipt这一限制保留。原cleanup全部完成，PG_owner RETURNED_UNUSED。`B/PREFIX-R18H-POSTTERMINAL-QUIESCENCE-01.json` 已明确 immutable；没有晚到GONE回填。

完整原recipe独立审计已实际 PASS（仅completed PREFIX qualification）：`B/PREFIX-ORIGINAL-RECIPE-INDEPENDENT-ADJUDICATION-R18H-01.md` 和 `B/PREFIX-ORIGINAL-RECIPE-INDEPENDENT-AUDIT-R18H-JSON128-01.json`，后者SHA `6cb71e1059b045dc4f3b96c6d164d65c9fa04ff03f134051ca24b821ce26f9eb`，10domains全部SATISFIED、blocking/unchecked空。Root已独立读取报告并核全部evidence pins及actual exits，`ROOT-PREFIX-ADOPTION-EXECUTION-01.json`实际exit0，创建 `B/ROOT-PREFIX-ACCEPTANCE-R18H-JSON128-01.json` 和 `B/PREFIX-PREDECESSOR-ACCEPTANCE-R18H-JSON128-01.json`。这是FULL1 predecessor资格，不是B1/M1/FULL结果。

完成的关键实际证据：command V5 actual exit0、278/278 C01–C13；binder V7/schema21checks仅schema-only exit3，sole timing deferral由独立original supplemental audit解除；resource V11 actual exit0、17associations/4632outer/1215inner samples；cleanup02原aggregate0.212s在原3s期限内、4550checks。delivery32518条目/约4.587GB/279hardlinkgroups逐项完整字段独立匹配。v3 readset6622captures/22anchors严格解码并两遍原validate_file/全字段recapture通过，readset3949517B+report1326633B=5276150B，保持单份8MB/总12MB。

固定register_spawn request原为canonical无LF，独立qualified profileV3仅纠正该domain，其他JSON仍LF，resource/association predicates exact。保留原LF拒绝和V10 packed输出预算拒绝；V11整数ancestor索引只是lossless表示。修正采用 `ROOT-RESOURCE-REQUEST-GRAMMAR-CORRECTION-R18H-02.json` SHA4c6ac87a…04b50，实际dispatch REQUEST-02 SHA18da4aea…a680d。所有旧工具/失败/RUN均保留。

临时base空cwd被原Builder.close按规格rmdir，late original base validator仍FAIL_OR_UNKNOWN/不可重采；live source-bound pre/post evaluate→capture→seal义务已独立判定满足。A2/A3 late原validators通过。不能写完整late base PASS；诊断tail没有再次_validate_base。parent-only RSS未序列化及非连续/cleanup sampling边界同样保留。

## FULL1 已准备的候选

当前新候选为renderer V12 `B/FULL1-RENDERER-R18H-V12-JSON128-REQUEST.py`，98768B/SHA `6f77bcd20488bbea514c510848a2fb5c948d99727a4f9e2618ec9efcb2be05b8`；fresh package `B/FULL-DEVICE-READER-R18H-JSON128-REQUEST-04`，handoff02 SHA `c11cf504642e32a07185d088f726ca6089086ed119d914350391fb767d26cc1b`；private preview07共36files/554222B。完整reader字节保持legacy compile资格的9fddd7d1…4470；新relative companion名resource-profile-v2.py，内容为qualified V3 db083317…52f8。legacy compile资格和新module/profile资格分层，不伪称旧V2资格覆盖新profile。

module02先验证legacy handoff/reader root/path/pin，再以O_NOFOLLOW稳定字节复制，实际whole-module/sourcepins qualification exit0；adapter04实际exit0、47checks，逐mutation清MEM/READS并检查精确拒绝reason，positive用真实adaptation pin。V12补all bytes outside original精确比较、generated语义guard、finalization/coordination/retry/result指针及资源函数delta；原QG2/R4 flags保持旧域并显式标明新层需独立final-package review。signerV6/helperV4 exact不变。

Oracle完成2/2，所有claims处理见 `docs/reviews/v25-m1-b1-r18h-full-request-oracle-reconciliation-2026-11-20.md`。旧V11/P3/preview06建议因prevalidation及负控问题暂停，全部保留；更旧V8有compile345 blocker不能执行。V12/P4/preview07已获独立限定资格和当前方法审查通过：`B/FULL1-R18H-REQUEST-V12-SCOPED-STATIC-CANDIDATE-AND-RESERVE-METHOD-REVIEW-01.md`，SHA b537c5e5c582522b57ef06f0f4d9505fd07887f6ee243a30c9a55793775397a2。Root已实际采用该确切方法；采用执行exit0，新reserve SHA20a1477dd2cab842f4f2921bb2c32bf1d2bc9276c3538d623a2e66c062f9f0b1、accounting SHAff978c7cae14bc384ca6f82ef8e3d215d4086c92bae5d3f9799e835fb5086679。

恢复后新增非权威草案：`B/FULL1-DETACHED-OUTPUT-ACCOUNTING-R18H-JSON128-DRAFT-01.json` SHA `7120a2b90ed2be28405b55945c7d61836680e28f9348f0a417f2d2fa4c3e8242`，`B/FULL1-ROOT-RESERVE-FORWARD-ADOPTION-R18H-JSON128-DRAFT-01.json` SHA `faf933fcd8da187142e6dee370c46d6d9cd56689abc3b7b826010efad432c574`。派生器保留旧草案并重绑 logical target/preview pins，修正旧 accounting.policy 的路径；全部 accepted/root/independent/production/B1/M1 flags 仍 false。历史 review 不能替代当前 review。

未来真实 reserve receipt 自身须满足 load_reserve 和 forward_acceptance/load_acceptance 两组接口：顶层 markdown=当前独立 review、lanes.full1、forward_module、accepted 等；嵌套 forward_acceptance_draft 不被消费者读取。最终逻辑 pins 只用 path/size/hash/mode，不携带 preview_source。保持 R=2478739456、F=16437383168、增量 allowance=548864；真实容量仍在准入时重测。

FULL1正式目标现已通过actual finalrender exit0建立：`REV/r18h-json128-full1-release-01`，36files/563596B，device/predecessor/reserve pending全部false。`B/FULL1-REQUEST-V12-FINALRENDER-EXECUTION-01.json`保留实际receipt。signerV6仅执行snapshot，actual exit0；unsigned snapshot `B/FULL1-UNSIGNED-SNAPSHOT-R18H-REQUEST-V12-01.json`，122259B/SHA f1b96abb261c308b9940470f7f05c731eee31408084a3d1dcfefee75ab5d0fcd。该段记录的是签署前snapshot时点；后续actualsign/PREPARE/launch见下文。

真实正式包及新P4层单独final-package review已完成：`B/FULL1-R18H-REQUEST-V12-FINAL-PACKAGE-INDEPENDENT-REVIEW-01.md`，SHA384090815ea2e7f05eefdb16af4ef932615c0e603ff7b486cc5fdf6e43c612a2，PASS_FINAL_PACKAGE_TECHNICAL_REVIEW。独立9453 scoped assertions/902 stable inputs含753source逐项复核；不是business cases。独立构造的五个signed envelope预期与actual signer dry-run完全相同。实际sign和postsign verify均exit0，root technical approval SHA b20319a923a5f38ba876ae6e468c2f3ee945f5ae580c925f1d9af76c19dbe5dd；final upstream SHA2291239abc7c9610df8bc45c4ad617589babf6c4f229e26df7788691334b2d19，signed manifest SHA4cc8c7480c94684e26e4aa7faedd7b114ede4c74617d27091e009f636035df91。

**FULL1已实际启动，不可再次消耗同一lane。** `B/PREPARE-THEN-LAUNCH-FULL1-REQUEST-V12-R18H-01.py`经独立只读sequencing review后actual exit0；一次PREPARE成功，实测free24476987392B，R2478739456/F16437383168原门槛通过。`L/ROOT-RELEASE.json`3019B/SHA2e19cb0bf4d64e0476aae28a347c14441ab33eb07c2202b3af7fa942679ba7a9；FROZEN22239B/SHA573baf636db8435d49d63c80871485b7607980a1ce4ba8a9655c8c0e2d5cbebb。ownerPID88568，guardianPID88570，setsid/所有stdioDEVNULL，launcher明确returned_without_wait=true。actual PREPARE/LAUNCH receipts和外层EXECUTION均保留，driver没有等待owner。

最后只读快照 `B/FULL1-REQUEST-V12-READONLY-STATUS-01.json`：128heartbeats、8command intents、ownedRSS1230569472B、scratch316862464B、free24155316224B；无completion/outer-result/launcher-failure，bounded owner log full_running。只是当时live进度，不是terminal/immutable/PASS。FULL2及完整FULL runtime validators/独立验收/closure docs仍待后续。恢复入口改用 `docs/reviews/v25-m1-b1-r18h-full1-next-session-prompt-2026-11-20.md`；先只读当前状态，禁止重启该lane。

## FULL1 运行期间的后续审计准备（本次接续）

只读 status02 记录335 heartbeats/19 commands、ownedRSS1177829376B/scratch702287872B/free23790125056B；status03 `B/FULL1-REQUEST-V12-READONLY-STATUS-03.json` 记录1429 heartbeats/90 commands、ownedRSS1391673344B/scratch1234501632B/free23259631616B。两次均无completion/outer-result/launcher-failure，只是live快照，不是终态或PASS。之后一次只读观察1929 heartbeats/123 commands，仍未终态。未重复render/sign/PREPARE/launch。

静态查明新的FULL专属reader语法不匹配：固定 `m1_b1_outer.register_fixture_runtime:603–609` 和register_spawn一样以canonical无LF写 `guardian/requests/<token>.json`；旧P4 `_check_full_pg:918` 通过强制LF的Subject.json读取。新增 `B/FULL1-POSTTERMINAL-READER-R18H-PGREQUEST-01/full/full-reader-r18h-pgrequest.py` 仅将这一处改用已qualified的resource.original，完整其他reader字节和resource模块保持exact。24项有限正负控实际exit0，`B/FULL1-PGREQUEST-READER-CONTROLS-EXECUTION-01.json`；结果SHA `2a4ee634d3a3336de0915db91d8e19b17e6a473622944c09589a43fd85ee69dc`。这是候选资格，不修改旧P4、signed package/source/RUN，不自动授权postterminal采用，更不是FULL通过。

新FULL1-only候选 `POSTTERMINAL-FULL1-BINDER-R18H-V2.py`（SHA8a3aa4f1…02301a）、`POSTTERMINAL-FULL1-RESOURCE-AUDIT-R18H-V2.py`（SHA0dc1e9d0…d5bd3f）已derive/compile，未执行main。21项有限控制实际exit0，`FULL1-POSTTERMINAL-TOOLS-CONTROLS-EXECUTION-02.json`；结果SHA `c9c94c7bb75340d22ab7773be25a88fd190abe4e72016102000a23365db5ac4b`。控制01在末尾静态source字符串误写sample/values而失败，保留；02只修该测试字符串，新工具字节未变。工具覆盖FULL284、61observations、18consume、原PGruntime/combined资源记录，保持原8MB/12MB输出预算；schema exit3仍非验收。

另有新command/delivery/cleanup/quiescence候选，均未执行runtime main：`FULL1-ORIGINAL-COMMANDS-READONLY-AUDITOR-R18H-V1.py`、`CAPTURE-FULL1-ORIGINAL-DELIVERY-R18H-01.py`、`AUDIT-FULL1-ORIGINAL-CLEANUP-SCOPE-R18H-01.py`、`ASSIGN-FULL1-R18H-POSTTERMINAL-QUIESCENCE-01.py`。原独立review session `7F698CD6-0926-4239-9380-5E29ED607960` 已续接静态审查，尚未形成这组工具的独立采用结论。FULL1终态前不可建立immutable assignment或执行上述审计；FULL2未获放行。

当前 B1 UNVERIFIED，M1 INCOMPLETE。未暂存、未提交、未 push；仅全部里程碑验收实际完成后按 AGENTS.md 逐路径提交推送。
