# Current744 FIRST_FULL_ONLY：preflight 停步交付

2026-11-13。**STOPPED / preflight exit1；FULL attempts=0；B1 UNVERIFIED / M1 INCOMPLETE。** 无重试、源码修复、第二套 FULL、B2、provider、archive 或 Git 写操作。没有完成可提交里程碑。

## 授权、身份及实际范围

读取恢复计划、协调记录最终 `Current744 package independently accepted; FIRST_FULL_ONLY release`、current744 package-ready、HANDOFF、PROPOSED-LAUNCH、原 PREPARE-v2/foreground-owner/contract。RepoPrompt durable binding、native physical cwd、branch、HEAD 均等于授权：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` / `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f`。

私有根为 `prompt-exports/v25-m1-recovery-r5-current744-preparation-20261113-01/`。启动前核对 PACKAGE-MANIFEST 11658/SHA `f97947d5ecf5a8e7c57604947291940ab7b09877b4766eb53e22f52364003e5f`、全部28原members size/SHA/mode与精确文件集、744源码行，以及 upstream/preflight/full/release/execution 路径原先不存在。源码744 aggregate `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`。原 PREPARE-v2 9634/dcc27a31…、owner9924/84b2f3e2… 未修改。

按原contract O_EXCL生成 ROOT-UPSTREAM-INPUTS.json，绑定实际当前协调log、最终package SHA、entry4892/8b77c673…、R4raw6123/35c437ce…，first-full release/entry23/R4接受布尔为true、second-full=false。R4原 false B1/M1/fullmemory/seal范围字段原样保留。仅新增私有 EXECUTE-ONCE.py，计划使用原有限owner完成一次preflight，通过后同PID execve原ROOT-OWNER-LAUNCH并分别重定向完整流；未修改原owner循环。

## 原始失败与调用方错误

实际native tool session37384/chunkfaa275启动，后续chunkf19da1实际exit1。启动器原PID/PGID56122、PPID51513、birth[1794520077,999832]来自execution-process.json；tool未提供其独立reap/birth字段，不另造。原有限owner实际preflight child56183/PGID56183/owner56122，elapsed1126189333ns、exit1。

**本执行者给proposed preflight argv外加了 `/usr/bin/sandbox-exec -p '(version 1)\n(allow default)\n(deny network*)'`。这是新增私有调用方guard placement，精确原向量与实际增加prefix均保存在PREFLIGHT-COMMAND.json及原owner intent。** 原helper自身在捕获业务输入前执行 `/bin/ps`；该调用在当前sandbox中抛 `PermissionError: [Errno 1] Operation not permitted: '/bin/ps'`，实际trace位于composed `<string>:256`。该额外包装是本执行者的错误；不是正式源码缺陷，不证明FULL产品失败。不能由本报告推断一般OS规则或仅凭deny-network策略文本断言其机制。

原PREFLIGHT.stdout=81148/SHA `fa7b6a3636e14247d0aac25dee3ca5f970f7ab6fee646304d99516d63ecb5cc9`，包含实际两stage bootstrap/validation。PREFLIGHT.stderr=747/SHA `7c1531af6f245ec4254f40c0af2003b4ae658231d141820d7788587e45f3e9cf`。两路与原owner partial流相同。完整preflight-wrapper stdout/stderr分别保留，stderr0；不能替代child stderr。未生成foreground-whole流，因为未handoff、未启动foreground owner/Guardian/worker。

第一unexpected实际失败后立即STOP，无privatecaller修正后重跑。原有限owner cleanup：leader_reaped=true、group_gone=true、group_observation=GONE、cleanup_errors=[]、signal_events=[]；timeout/cancelled=false，resource_reason/monitor_failure=null，terminal_evidence_errors=[]。这些是原owner事实，不外推非直属逃逸后代。

## 未到达与资源、PG范围

preflight仅产生 UPSTREAM-ACCEPTANCES、GIT-BEFORE及PREFLIGHT-PROCESS-IDENTITY；`PROCESSES-BEFORE.raw`未生成，因为ps未成功返回。B1Inputs.capture、INPUTS-BEFORE、FROZEN、technical release、first-full-01均未到达。不能称fresh admission PASS，不能伪造source/external before-after或PG NONE-before观察。

原3个有限owner样本：max groupRSS67584000B、max scratch2113536B、min free18430066688B；覆盖约1.13s失败preflight，完全不证明FULL ownedRSS/后续A2/A3/A4资源条件。原240s/8GiBfree/5.5GiB scratch abort/2GiBRSS/32MiBoutput限额未改。启动前free18649595904B。

真实PG角色从未取得，责任 `NEVER_ACQUIRED_RETURNED_UNUSED`；preflight的PG-none观察未完成，不回填成NONE-before。停步后另一次有界只读ps（POSTSTOP-PROCESSES.raw）未见受禁止PG/build进程；这是事后观察。无fixture/runtime、PGNUM、normal/intentional-retained cleanup或RETURNED_AFTER_TERMINAL产品证明；未广扫/清理tmp。

原284commands/6634requests/607obligations/6679assertions/30golden/3mutants/6overlays、A2 224813/A3 762+3locks/A4 24672+27/229/RESOURCE004、23prefix及284late/samebatch producer/evaluate/seal/consume全部本轮UNRUN。没有借用旧266/278partial。

## 封存与独立检查交接

POSTSTOP.json调用原b1_source_identity确认744/9803e7bf…，逐字核全部28原静态members；与启动前744源码字节一致。没有执行external/cache实时after capture，原缺失记录保持缺失。正式源码/共享log/旧工件未写，未暂存/提交/推送。

新增 `terminal-seal/DELIVERY-MANIFEST.json` 绑定本报告、actual typed inventory与精确membership；`inventory.jsonl`包含根及全部成员的type/bytes/stat/xattrs（仅manifest和inventory两个自身文件声明self-exclusion，父目录元数据不豁免）。具体SHA在最终交付消息给出，避免自包含hash。原raw、terminal、资源样本、stop、上游输入、caller脚本均保留。

`terminal-seal/ROOT-INSPECTION.json` / `ROOT-INSPECTION.py`是**UNRUN**的本次失败交付有界只读检查配方；使用既有archive_xattrs、b1_source_identity、clean_inner，对本次具体schema、exactset、原partial/raw/terminal及源码进行核验，不重建builder、不重放evaluator/seal、不跑controls。它只可核失败交付完整性，不能授B1/M1通过。根协调者仍须独立检查。所有写入在最终seal发布后停止；未请求或启动后续preflight/FULL。
