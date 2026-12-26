# R5 current-entry first-full：静态启动包

2026-11-13。**SOURCE_READY / HOLD；B1 UNVERIFIED，M1 INCOMPLETE。** 本轮仅写新私有 `prompt-exports/v25-m1-recovery-r5-current-entry-preparation-20261113-01/**` 与本报告。未运行 runtime preflight、payload/control/test、B1Inputs.capture、freeze/release、Cargo、PG、provider、archive 或 Git；没有当前 R4 acceptance 或 full admission。

绑定物理根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。branch/HEAD 是接受的输入及当前 RepoPrompt binding，不冒称本轮 Git 观测。严格 source manifest 静态展开与已接受资格的 source 完全相同：743 / `004f946b0fd882e64482050f6e6d030e6718dc99554cbc2f65aabb6ec1e5996f`，完整743行保存在 `CURRENT-SOURCE.json`。

当前 single-frame FULL source/review/23entry qualification 已接受；实际 root receipt 为 `prompt-exports/v25-m1-recovery-full-entry-context-qualification-20261113-01/root-audit-01/RESULT.json` / SHA `7be40869752c455e725c377c114d89e9030996b6c8def6e4d9ffd857007eb972`，本轮仅静态核字节。当前 R4 exact8/68 尚未接受，不读取并行626B6A62的私有根或报告。两位静态 writer 均须停止后，root 才能另行放行 runtime freeze。

原13member包 `PACKAGE-MANIFEST-v2.json` / SHA `26e66d91cf429311c57eee64759399d9a7e73d96806694254da9708d6b9d3198` 的全部 size/SHA/mode 已核对，静态构造结束复核仍一致。旧包、caller correction、probe/full/receipt 均未改。原 first-full-01 实际在 `a2_python_depth_observation`、266/284 后失败；精确 failed depth **NOT_CAPTURED**。新包使用自身绝对路径下全新 absent `first-full-01/guardian`，不复用旧 failed runroot，不拼接旧partial。

## 精确差异与启动绑定

| 工件 | before → after / 保留义务 |
|---|---|
| `EXACT-COVERAGE-SETS.json`、`EXPECTED-COMMAND-IDENTITIES.json`、`REUSED-SUPERVISOR-LOOP.txt` | 原字节完全相同；6679/6634/607精确集合、284顺序/退出与23prefix、原foreground监督循环 |
| `FIRST-FULL-LITERAL-SPEC.json` | 新root/current source/current outer payload pin；完整outer/worker composed code与完整argv，不只替换suffix |
| `ROOT-OWNED-FIRST-FULL.py` | 新root/source/spec pin，entry21→当前23 acceptance字段；conditional ROOT insertion；原Popen/select/drain/14430s/finish_group循环逐字保留 |
| `PREPARE-v2.py`（active） | 从已接受 private03 helper `28dd791b…` 精确rebase；保留conditional ROOT与`release_basis`完整原值；移除旧R4v6/旧entry receipt硬绑定，改为必须提供另行SHA绑定的root current upstream输入，未构造实际输入 |
| `ROOT-OWNER-LAUNCH.json`、`PROPOSED-PREFLIGHT-COMMAND-v2.json` | 新helper size/SHA和current完整composed vector；只保留未来真实upstream/release SHA tail slot，必须在实际执行前再绑定完整argv并扫描 |
| `CURRENT-INPUT-BINDINGS.json`、`STATIC-READ-PINS.json` | 当前source/closure/tools/cache/external declaration字节绑定；后续真实metadata/external capture与资源准入仍必需 |
| `INDEPENDENT-ACCEPTANCE-INPUTS.json` | 原validator/required evidence/counts保留，新root/current source pins；明确success delivery UNBOUND |

全部逐行差异在 `EXACT-BEFORE-AFTER-v2.patch`，每个before/after SHA在 `BEFORE-AFTER-PINS-v2.json`。新私有文件的精确成员、size/SHA/mode以最终 `PACKAGE-MANIFEST.json` 为准（self excluded）。`BUILD-PACKAGE.py` 与 `FINISH-STATIC-v2.py` 各运行一次，仅静态AST构造/hash/scanner，不是payload或preflight；所有写入为新建0700/0600、O_EXCL。一次有界双路review发现v1 helper的相对ROOT BASE/OUT重绑定遗漏，已确认并追加v2修正；v1/helper/vector/diff与 `PREPARATION-FINDING-01.json` 原样保留、UNRUN/superseded。v2静态AST解析证明BASE为新包、OUT为新absent且在授权preflight才新建0700的 `preflight-01`，加入旧R4v6 receipt SHA明确拒绝；没有运行失败、旧root写入、source改变或runtime重试。active交接为 `SOURCE-READY-v2.json` / `HANDOFF-v2.md`。

关键静态工件：

| 工件 | size / SHA256 |
|---|---|
| literal spec | 97935 / `f3d8a083b036fc211a7a980709aab97521d249cef05bd3853d0e720b2deb8f36` |
| PREPARE-v2.py | 9392 / `fbcf9d74b2baf71a0a3812f51960af968117ff3c520205423b34d1d7d1462218` |
| foreground owner | 9933 / `e83a5166559c985e0b69cf17f62aaa332ddf8424588420801ae3b12978843388` |
| 完整vector绑定v2 | 118397 / `03ad4360a5798e9e9b307b2a1ab14df978dfa4293b1f9c2ff0f677cb7bd1f2bd` |
| exact diff v2 | 154367 / `c0fbef8522e866bfae370879d7780a26b149a5238002690fb767f45f27d3a0ab` |

Reviewer前提显式绑定：接受当前**完整确定性composed program及interpreter/flags/全部positional/tail vector**；suffix谓词不能认证任意替换、前缀或重复程序。当前源只移除持久额外FULL evalframe；original oracle/profile/vector/evaluator/identity语义均保持。approvedvenv、135fileclosure、两次同PIDstage及原root/payload/import/env资格保持；没有重新研究process API或历史。

## 静态检查与运行时合同

批准的现有3.12 venv执行静态构造：source743逐行/aggregate匹配；closure135文件逐size/SHA匹配；九个现有tool字节/mode匹配；125个离线`.crate` checksum及原1643个index记录字节匹配。7997是保留的批准source-file义务，未在本轮构造/运行DependencySources或解包；index检查不冒称新增项exact-set或完整外部树资格。external declaration仍4670303 / `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`，仅核字节，不重capture1443+2898/eight-chain。

两份helper与四份完整code construction仅compile；outer、worker、preflight、owner intent及显式synthetic release经过原`common.scan_secrets`的structured与canonical bytes检查（含原journal scanner），全部通过。原scanner未改。synthetic schema使用零时间/缺失freeze/R4占位且明确UNBOUND，不是实际admission。完整检查hash在 `STATIC-CHECKS.json` + active `STATIC-CHECKS-v2.json`（另含原admit wrapper形状的synthetic token检查；实际token/PID/birth与最终intent仍须运行时原scanner核验）；不记录匹配材料，不声称所有未来动态intent已扫描。

执行链必须仍为foreground live parent → Guardian → 原admit → worker；parent贯穿14430s/wait/reap且计入owned RSS，禁止detach/nohup。保留284commands/6634requests/607obligations/6679assertions/30golden/3mutants/6overlays；A2 224813，A3 762+3locks，A4 PGNUM24672+27detectors/229responsibilities及RESOURCE004原角色。每批实际23compileprefix早核、完整284晚核，原same-batch producer/live-return/evaluate/seal/consume时点不变。

原offline125packages7997files、freshhome/workspace/target/build/jobs1；start13GiB/run8GiB、scratch6GiB/abort5.5GiB、ownedRSS2GiB含parent/inner2GiB、output32MiB、command240s、Guardian14400s/foreground14430s均不降低。PG先观察NONE，仅原AdmittedFixture及`B1_COORDINATOR_SOLE_PG_OWNER`；RETURNED须原normal/retained runtime所有权与完整cleanup证据，UNKNOWN仍失败。本轮没有PG观察或资源实际admission。

## HOLD与后续成功交付绑定

`ROOT-UPSTREAM-INPUT-CONTRACT.json`列出后续root须提供的精确输入：当前R4 receipt及独立接受、当前source、具体first-full release、最终包manifest SHA、更新后的协调log pin。`ROOT-UPSTREAM-INPUTS.json`、实际 `preflight-01/FROZEN.json`、`FIRST-FULL-ROOT-RELEASE.json`、`preflight-01`与新fullrunroot均不存在。原R4v6 receipt不能替代当前candidate；本包无权自发产生current acceptance。

active `PROPOSED-LAUNCH-v2.md`、`PROPOSED-PREFLIGHT-COMMAND-v2.json`与 `ROOT-OWNER-LAUNCH.json`给出review用精确command/vector/cwd/env。待root另外明确授权后，原有限owner/guard下执行一次freshpreflight；实际fresh capture/admission/freeze与技术envelope完成后，root按真实release SHA启动前台owner。任何首个unexpected实际identity/runtime/resource/cleanup失败即停且保留，不修源重跑。第一套独立接受后才单独调度第二套freshfull；源变更使两套共同输入失效。

现有root checker能力只覆盖failed-delivery integrity，其success分支exit2，**successschema UNBOUND**。`SUCCESS-DELIVERY-BINDING.json`绑定现有checker/gaps/contract字节及必要后续输入；实际成功后的sealed manifest/row/directory/exact-set schema、raw/terminal/full284/phase seal与A4正常删除/retained ownership来源必须另行绑定并被独立核准。沿用原phase_facts/suite/contracts/ledger/terminal validators；不另建通用审计框架，不重新执行evaluator、重建builder或replay seal。

双路review的全部material claims逐项accepted/rejected记录于 `ORACLE-RECONCILIATION.json`：旧BASE/OUT与R4布尔门限制accepted并修正/明确；preflight vector不存在的意见rejected（原向量已存在但未附该lane，现已为v2重生成）；17588byte pin确认仅历史原supervisor provenance；admit动态字段限制、ROOT/release_basis/foreground/full-vector/successUNBOUND均明确。没有第二轮review或控制执行。

最终私有 `PACKAGE-MANIFEST.json`：15626 bytes / SHA256 `c188678cde8a255a85b74c15329a58be5b641aa7fc2e555bc75308b41369231f`，self excluded，精确39个member行；含manifest共40文件、5目录，全部0600/0700。`FINAL-STATIC-VERIFICATION.json`复核source start=end、原13member pins、active完整vector/owner pin/scanner、284/23/6634/607/6679及所有absent路径。现已完成静态写入并停止；无后台任务、runtime reader或writer遗留。仅SOURCE_READY/HOLD，未交付B1/M1行为PASS或Git动作。
