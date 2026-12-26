# Current744 R5 first-full：静态启动包

2026-11-13。**SOURCE_READY / HOLD；B1 UNVERIFIED，M1 INCOMPLETE。** 只写新私有 `prompt-exports/v25-m1-recovery-r5-current744-preparation-20261113-01/**` 与本新报告。未运行 preflight、B1Inputs.capture、freeze/release、payload/control/test、Cargo、PG、full、provider、archive 或 Git；未改正式源码、共享协调log或其他私有目录。

## 身份与已接受上游

开始即通过 RepoPrompt `manage_worktree show @current` 核对：worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，物理根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。本轮没有另跑 Git。

重读恢复计划及协调log最终 **Current744 R4 independently accepted; new R5 static package**。严格 source manifest 静态展开与 current744 已接受入口 FROZEN 中完整744 rows相同，aggregate `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`。完整记录为 `CURRENT-SOURCE.json`。

| 已接受输入 | 本轮核对的 size / SHA256 |
|---|---|
| current744 entry root receipt `prompt-exports/v25-m1-recovery-current-744-entry-qualification-20261113-01/root-audit-01/RESULT.json` | 4892 / `8b77c673c7409f69300b9f2007b1cbcca20f839babed3acedf111d6accd8cee4` |
| current744 R4v8 raw receipt `prompt-exports/v25-m1-recovery-r4-20261112-01/runtime-v8/independent-audit-coordinator/stdout` | 6123 / `35c437cef3ac401d0bea806899864929502aabda961a102888a6714df842302c` |
| R4v8 DELIVERY-MANIFEST.json | `d0edcd32882d43bbc8b2821f7904cc6a240493e8a6db166541c2a3a4101c728d` |
| 接受的旧 activev2 package manifest | `c188678cde8a255a85b74c15329a58be5b641aa7fc2e555bc75308b41369231f`，全部39member size/SHA/mode复核一致 |
| 旧包随后 FAILED278 的 terminal-seal manifest | `5bd16b673eacd5f9b7c73fca22bad65835779ae6840a0805b186780457cbcfc3` |

Root 已明确接受原 R4 rawschema；`B1_release=false / M1_complete=false / full_memory_pass=false / qualified_seal=false` 是有效范围限制，不是 R4失败，不要求改成true或另造schema。新helper要求精确当前R4路径/6123/SHA triple，entry SHA亦固定当前值。上述上游接受不授 fullrelease。`ACCEPTED-UPSTREAM-IDENTITIES.json` 绑定完整triples、R4manifest及当前root决策log快照；后续实际release需绑定新的具体dispatch log。

旧包/runtime整份保持immutable，未读旧fullrunroot内容；只读已接受原39个静态members和具名terminal-seal manifest。旧full在A4 root seam `a4_workspace_file_set` 后停止于278/284；六个后续命令、A4及最终late284/consume不能由旧partial补齐，禁止partialjoining。新包自身 `preflight-01`、`first-full-01/guardian` 全新且不存在。

## Identity-only rebase 与精确差异

相对旧743，静态source差异**恰好三改一增**，与接受的四文件copy adapter一致：

| 文件 | 当前 SHA256 |
|---|---|
| `v25/harness/m1_a4_contracts.py` | `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86` |
| `v25/harness/m1_b1_build.py` | `15c1beaab567029be7785143df110aa516c4ba41c5b043973a673d5614855aef` |
| `v25/harness/m1_b1_regression.py` | `ef9b6b883f277ac14ab668ff0582d51c6c2dbddd0e0a58ab6c731a97629528a2` |
| 新 `v25/tests/test_b1_a4_copy_adapter.py` | `f458f445d2e9766857658f582d12008cb48e54599e045cda9334a380844b4905` |

`SOURCE-DELTA-AND-COPY-REVISION.json` 记录全部before/after rows、implementation manifest `47800ab3…`、已接受copy资格seal-v3 `0a6fc703…`。B1显式owner/source/recipe/full29 copyadapter，A4默认exact18及原七checks/validator保留；run_a4只有批准的 `source_controls(store, copy_source=builder.a4_copy_source(before))` 接线。此为已接受的具名R3修订，不沿用历史泛化no-control-body-change claim。完整source_controls仍须在原FULL生命周期执行；本轮未重跑辅助资格，原辅助15s timeout不成为新产品gate。

FULL outer/入口算法、bootstrap字节均未改变。本包从已接受activev2复用；`EXACT-BEFORE-AFTER.patch` 给出全部逐行差异，`BEFORE-AFTER-PINS.json` 给每个before/after及原39members pins：

- `PREPARE-v2.py`：仅新BASE/新absent OUT、744count/currententry/currentR4pins和对应schema说明；保留conditional ROOT insertion、`release_basis`完整原值。静态AST独立解析ROOT/BASE/OUT，证明没有旧相对ROOT路径遗漏。
- `ROOT-OWNED-FIRST-FULL.py`：仅新root/source/spec pin；原foreground监督循环逐字相同，directPopen/14430s/select/drain/finish_group和等待清理不变。
- literal spec/launch/preflight：新路径/currentpins，并从未变的正式构造函数重新生成**完整composedcode与完整argv**。
- source/validator/input/static pins：绑定当前四文件、744rows、entry/R4、copy实现/资格及当前log快照；保留全部原validators/evidence集合。
- `EXACT-COVERAGE-SETS.json`、`EXPECTED-COMMAND-IDENTITIES.json`、`REUSED-SUPERVISOR-LOOP.txt`、`FULL-ENTRY-BOOTSTRAP.txt`：与原包逐字相同。

| 新关键工件 | size / SHA256 |
|---|---|
| `FIRST-FULL-LITERAL-SPEC.json` | 97915 / `8e47783db8b3dcd11a59191b6357eeddb22091537d11bf2a6e7bf5e7de9d963d` |
| `PREPARE-v2.py` | 9634 / `dcc27a31108a27f6a8381b1bd4b4f97a171931cbc598910392b7fa5d4b4a2684` |
| `ROOT-OWNED-FIRST-FULL.py` | 9924 / `84b2f3e2de8776b4a5e4f091a9787e2d8e9b8c00a1170681925849cb941415e4` |
| `COMPLETE-VECTOR-BINDINGS-v2.json` | 118665 / `5e7122257b80be9f368302cbd60e689e4fc4c4e7b4664d08b2ee9959f2932ca2` |
| `EXACT-BEFORE-AFTER.patch` | 198684 / `6fb6ca08281dd50ad1fe94bdda4c7f859eb49042050652a61e891c86494be981` |

完整vector的canonical argv SHA：outer `cf031c0e2bcfd475707fd0c62e39e463c045046e43bc77aed7d9dd3cb7e7fcb2`；worker `bd112e9be8a740b6f480a35e630527af60bb964fa294ce9a123f744219b8a208`；preflight `bc6a5e8c20f43c861f6d80b98a97165484eb434cccbc5bc1ca1daf55922d6f1b`。源算法不变，不启动新一般review/framework。完整确定性program/interpreter/flags/positionals/tail vector被接受是明确前提；suffix校验本身不能认证任意替换/前缀/重复程序。

## 静态验证与原运行合同

批准的既有3.12 venv仅运行静态builder：一次成功，无准备失败或重试。仅AST提取构造常量/函数，未evaluate FULL_SUPPORT或任何业务payload；两份helper及四份完整code construction仅compile。source start/end相同，原39members结束时再次复核。135closure文件、九tool字节/mode、125离线crate及1643index记录字节匹配。7997是保留的批准sourcefile义务，不冒称本轮解包/DependencySources或额外index成员exact-set核验。external declaration仍4670303 / `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`，仅核字节，不做external_identity/capture/metadata重验。

outer、worker、preflight、owner intent/prefix、显式synthetic admit wrapper token及synthetic release均经过原 `common.scan_secrets` structured/canonical bytes（含原journal scanner），通过；原scanner未改。未来实际tail/token/PID/birth/freeze/intent仍须原runtime扫描，不以静态synthetic代替。`STATIC-CHECKS.json` 保存检查摘要及hash；全部新私有dirs0700/files0600/O_EXCL。

原合同不变：foreground liveparent→Guardian→原admit→worker；parent贯穿wait/reap且计入ownedRSS，禁止detach/nohup。284commands/6634requests/607obligations/6679assertions/30golden/3mutants/6overlays；A2 224813/A3 762+3locks/A4 PGNUM24672+27detectors/229responsibilities/RESOURCE004原角色；真实23prefix早核、完整284晚核、原samebatch producer/live-return/evaluate/seal/consume时点均保留。

offline125/7997、freshhome/workspace/build/target/jobs1；start13GiB/run8GiB、scratch6GiB abort5.5GiB、ownedRSS2GiB含parent/inner2GiB、output32MiB、command240s、Guardian14400s/foreground14430s严格不变。实际PGNONE须执行前观察，仅原AdmittedFixture/`B1_COORDINATOR_SOLE_PG_OWNER`，RETURNED须原normal/retainedruntime所有权与cleanup证据；UNKNOWN仍失败。本轮没有PG/resource observation或admission。

## HOLD与后续交接

`PROPOSED-LAUNCH.md`、`PROPOSED-PREFLIGHT-COMMAND-v2.json`、`ROOT-OWNER-LAUNCH.json` 给出完整review用命令、cwd、干净environment和实际SHA tail slot。`ROOT-UPSTREAM-INPUT-CONTRACT.json` 固定当前已接受entry/R4原triples，另要求最终包manifest SHA、root具体first-full dispatch及未来更新log pin。**ROOT-UPSTREAM-INPUTS.json、preflight-01、first-full-01、FROZEN.json、release均不存在**；本包不自发授予执行或生成技术envelope。

Root另行检查/明确放行后才能执行一次freshpreflight；只有真实freshcapture/admission/freeze合格才生成技术release并启动一次FIRST_FULL_ONLY前台owner。整个foreground-owner stdout/stderr应独立保留在全新0700/0600/O_EXCL evidence，保持直接parentchain及预算；缺失字段保持NOT_CAPTURED。首个unexpected实际identity/runtime/resource/cleanup失败停步保留，不修源/重试。第二套completefreshFULL须第一套独立接受后单独调度，source变动使两套共同输入失效。

`SUCCESS-DELIVERY-BINDING.json` 明确保留现有checker的failure-integrity能力及**successschema UNBOUND**；实际成功后的sealedmanifest/typedrows/directory/exactset/raw/terminal/A4ownership/resource来源必须具体绑定并由root独立核验。沿用 `INDEPENDENT-ACCEPTANCE-INPUTS.json` 内原phase_facts/suite/contracts/ledger/terminal validators，不rebuildbuilder/replayevaluator/seals，不新建一般审计framework。当前entry/R4接受不授B1/M1/fullmemory/qualifiedseal。

最终 `PACKAGE-MANIFEST.json`：11658 bytes / SHA256 `f97947d5ecf5a8e7c57604947291940ab7b09877b4766eb53e22f52364003e5f`，self excluded，精确28 member rows；含manifest共29文件、5目录。`FINAL-STATIC-VERIFICATION.json` 已反向还原helper/owner并逐字等于接受的activev2（只逆授权identity替换），复核source start=end、旧39members、完整vectors、R4raw→manifest join、false scope字段、原集合与全部absent路径。全部私有文件0600/目录0700。

静态写入已停止；无后台任务、runtime reader/writer遗留。等待root独立检查和另行执行授权。
