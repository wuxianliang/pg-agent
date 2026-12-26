# B1 C01 执行载体恢复计划 — 2026-11-14

**Oracle reconciliation**：group `A859754A-703C-4BEB-8BB3-C98CE655DE37`，1/2 completed。L1=`new-chat-B2C666` / claude-opus-5-5 因provider `content_filter`失败，无可用实质回答；L2=`new-chat-oracle-2-48CAF9` / gpt-6-astra-fast-xhigh完整，已读至End of Oracle group。不是双路一致结论，不自动重试失败路。export实际在当前worktree `prompt-exports/oracle-plan-2026-11-14-231326-new-chat-b2c666-fc04.md`，15875B / SHA256 `228cacce06857db718bbdf95d2ce4631683b87fcc81deb2c5eadb08694d4fded`。

## 已核事实及授权

原计划为`docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md`；原FULL1失败审计`docs/reviews/v25-m1-b1-3gib-c01-full1-independent-failure-audit-2026-11-14.md`与载体事实`docs/reviews/v25-m1-b1-c01-full1-execution-carrier-facts-2026-11-14.md`是本修约事实输入。root实核独立receipt15557B / `93fa6533cd8efe05c24ec550ece8dcdf14d4096737e76e9f3c4f9a09186a1d5e`及17直接pins：REJECTED / FAILED_INCOMPLETE_FULL1，73项17 PROVEN/9 FAIL/47 UNKNOWN。19,229成员已独立核验，不再全量重跑。

root依据用户仍有效的“我授权按照 Oracle 的进行修订”、3GiB授权及本轮“工作成果，然后继续推进”落实这个具名前向修约。授权来自用户，技术建议来自Oracle；子代理及Oracle都不自授生产许可。原C01 FULL1机会不退款、不重启、不改称静态工具拒绝；旧失败、缺失owner terminal、PG-return UNKNOWN及所有原证保留。root签独占ROOT-RECOVERY-AUTHORITY记录新增机会，实际生产还须载体qualification、独立delta/root静态接受和逐lane实际dispatch。

适用身份仅source750/closure46 aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，相同worktree/branch/HEAD。复用原完整独立/root接受fresh278、源资格七域、有界R4、未变r5/r6/r9域；失败FULL1片段不得拼接成新FULL1证据。本范围不改source750/closure46、业务/proof/PG/cleanup/parent监视或3GiB及其他预算，不新增finite/prefix/Q。M1 INCOMPLETE；B1未release；不Git/main。

## 全部实质建议处置

E1=原计划§1/§3；E2=独立失败审计及root pins核验；E3=载体事实及所选m1_b1_outer原代码；E4=本轮及仍有效用户授权。以下实质建议均来自L2；L1失败不提供佐证。accepted表示采用方案或待实测要求，不表示已验证成功。

| ID | 来源 | 主张、核证依据及处置理由 | disposition |
|---|---|---|---|
| R01 | L2§1/2 | 原进程不能续跑、不能从第89条恢复；92目标后来ESRCH且无原checkpoint协议，88行/89bindings非完整284。E2/E3 | accepted |
| R02 | L2§2 | worker -15来自已记Guardian清理；foreground/Guardian actual、owner cleanup及PG-return UNKNOWN；不能因后期缺席补证。E2 | accepted |
| R03 | L2§2 | 未证RSS触发或取消导致owner死亡；monitor loss本身违反完整覆盖。E2/E3 | accepted |
| R04 | L2§3 WI1 | 显式新增一次C01-FULL1-REPLACEMENT-01，不退款旧机会；仅复用已接受prefix，完整替代FULL1接受后开放原未用FULL2。E1/E4；本计划具名覆盖原FULL1失败后禁止新机会的限制，未覆盖其他停止规则 | accepted |
| R05 | L2§3 WI1 | 新机会由root依据用户授权签，不由实施者/Oracle授予；交棒/UNKNOWN消耗，失败不再追加机会，不新增Q/prefix/finite。E1/E4 | accepted |
| R06 | L2复用表 | 源/closure/七域/R4/静态未变域精确复用，不全域重跑；失败业务片段仅历史，新两批各自fresh完整。E1/E2 | accepted |
| R07 | L2 WI2 | 选当前用户gui/<uid> launchd单次job；先核domain可用，不能静默换domain/nohup/setsid。E3没有已验证隔离载体，故仅采用待证方案 | accepted |
| R08 | L2 WI2 | 独占label/plist，RunAtLoad、KeepAlive=false、无其他触发，stdin/dev/null、预建0600本地stdout/stderr、0700目录；runtime不bootout/kickstart/rebootstrap。新私有有限控制范围，非既成能力事实 | accepted |
| R09 | L2 WI2 | 短命适配器核manifest pin、独占exec claim、记录身份，准确cwd/env后同PID exec固定caller；无额外驻留monitor，不替代原I12全lane锁。E3支持此拓扑目标，需实测 | accepted |
| R10 | L2 WI2 | 父关系必须在Guardian捕获owner前稳定，不能先冻结后重父化；不假定PPID=1。E3原完整身份含PPID | accepted |
| R11 | L2 qualification | 唯一180s有限toy qualification，30s READY，实际取消专用子会话，非PTY/同exec后端；禁止用手工signal替代取消边界。E3待证项 | accepted |
| R12 | L2 qualification | 取消前后原生完整身份/祖先/SID/argv/cwd/env/流；取消后三次0.5s间隔身份exact，提交者非toy owner祖先。待实际原证 | accepted |
| R13 | L2 qualification | toy child exit7、owner wait记录、owner exit17；取得label/唯一运行/已知PID关联的launchd真实终态，缺值/job缺席或launchctl命令0不当进程0。待实际控制原证 | accepted |
| R14 | L2 qualification | 原接受接口必须能表达真实foreground exit来源且不改reader谓词；失败不能以新驻留supervisor或弱化parent补洞。E1/E3 | accepted |
| R15 | L2 qualification | 控制仅证明当前载体/当前宿主取消路径，不证明旧cause；失格停止，不自选其他机制无界重试。E2/E3 | accepted |
| R16 | L2 WI3 | 新private lane/authority/carrier及必要spec/owner/helper/preflight/FROZEN/package/caller/delivery反向引用定向生成；不能执行旧FULL1入口绕锁。E1/E3 | accepted |
| R17 | L2 WI3 | reader/schema/recipe业务内容与原接受谓词保持；只允许必要路径/前驱/身份pins，不将示意当实际接口。发现硬绑定冲突精确报告。原私有完整接口未附Oracle，故可行性仍待核 | accepted |
| R18 | L2 WI3 | 原经验payload/metadata max(B,A,D)/xattr计费；新对象列账，已物化不双扣，F-R>=13958643712及8/6/5.5GiB等守卫不变。E1 | accepted |
| R19 | L2 WI3 | 非实施者定向delta接受、root静态接受launch=false、逐lane另发dispatch；替代FULL1完整73+schema/supp/I12后root接受才prepare FULL2。E1 | accepted |
| R20 | L2 WI3 | 成功组合只允许原完整prefix+完整替代FULL1+完整FULL2，三层actual0及284/61/18/业务/proof/PG/AFTER全留；运行中不归档，替代FULL1保留展开至FULL2独立审计结束。E1 | accepted |
| R21 | L2§4/5 | 新根/文件名仅拟议路径，不能说已存在/已可用；所有失败前向保留，停止新链不恢复已耗机会。E1/E4 | accepted |
| R22 | L2§6 | 三工作项顺序，qualification/接口若不可满足则具名阻断；B1/M1/Git边界保持，不再泛化整份规划。E1/E4 | accepted |
| R23 | L1 | 缺失lane不能视为验证了L2，无法逐项交叉佐证 | unresolved：provider content_filter失败，无实质文本；明确此证据限制，不自动重试 |

## PID1 EPERM 后的具名后续（2026-11-15）

当前qualification-01已失败、未合格，独立receipt12809B / `96afbc137b43b6fd47d95d42a1bca87317e4464122b759572941c52214e40b20`已由root核24直接pins；root失败处置1265B / `352eb7b7b16e21f2c94d0e33d9c5a260f7d5c0b5177abd8aa241599520cbdc6f`。新的Oracle group `82C3542A-B372-4B09-9041-86850F2A5258` 两路完成及全部实质主张/分歧对账见 [祖先准入计划](v25-m1-b1-c01-ancestry-admission-plan-2026-11-15.md)。本计划旧qualification失败不退款；后续仅先做私有静态delta、生产目标PID只读排查、双上下文有限只读准入。`ROOT-ANCESTRY-ADMISSION-SCOPE.json`1777B / `628e16abaab21e8ba9a145ad170eefe464f98c8220e690f5140829be0b4e83d1` 明确新资格尚未发权、生产launch=false。不得按本计划旧qualification授权再次submit。

## 三项实施及完成条件

1. **机会修约与复用边界（root）**：新私有根`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/`，0700/0600/O_EXCL。私有PLAN-AMENDMENT与ROOT-RECOVERY-AUTHORITY固定本计划、原失败、candidate/prefix收据，增加且仅增加一次替代FULL1，原FULL2仍一次。未授实际launch。
2. **载体实现和唯一qualification（pair + root）**：实施者仅新private carrier/适配器/toy/有限检查器，先交reviewable静态manifest与取消步骤，不自行运行唯一qualification或生产。root核后启动专用取消标靶子会话，按R11–R14完成真正取消/独立观察/终态/清理，实施者交qualification收据。失败保留并停止，不把有限控制当业务或旧cause证明。
3. **私有包delta及逐批生产（pair/独立审计/root）**：qualification通过才定向生成两lane、必要pins和reserve；独立delta接受后root另发替代FULL1 dispatch。完整替代FULL1接受后才prepare FULL2；三批完整接受后更新B1 release工件。无法维持原接口则先具体报告。

## 执行清单（root维护）

- [x] 收取89FD失败审计并核receipt/17直接pins，旧C01失败保留。
- [x] 定向Oracle回答完整读取；1路完成/1路失败及全部实质主张已对账。
- [x] 私有修约及root conditional authority发布。PLAN-AMENDMENT.md2116B / 4f17daf5cd6460a9a79a00835ddb036910aa0ae15fe4b87655673e14c947ef67；ROOT-RECOVERY-AUTHORITY.json3597B / 8fecbfe28b1048b4a4a0dee9f4d524929dbbdc7975a9281a65bedfefcd3a5973。原C01 root失败处置870B / 33772bc2e16bf6b83cdb90441da62c0b7f16feac27a7fe997e9463bba8a17f9d。新增替代机会条件登记，实际launch=false。
- [ ] carrier静态实现及唯一真实取消qualification。静态实现已由FFD029D8完成并交接：`carrier/sealed-setup-01/SETUP-SEAL.json`6928B / `f9f8d67cacb6e0e7894713c76b173b77fed252c5d50dd7de278a82c32d6e53f9`，root已核18静态文件及2 authority直接pins/0600。语法、11终态解析负例、原生元数据静态自检通过；实际bootstrap=0、qualification未运行。89FD定向静态复核`independent-carrier-static-89fd-01/STATIC-REVIEW-RECEIPT.json`16185B / `1a6ff701e48bb5d4340f81cec2830c2a9374c12c300c2abe0c86d8bd17df8108`为REJECTED_FOR_ONE_QUALIFICATION：CS01运行态`(never exited)`误拒、CS02失败后无冻结的stopped-only移除路径。root已派FFD前向修订私有静态setup02，仅修CS01/CS02及必要反向pins；旧setup01/独立拒绝保留。FFD已交setup02：seal6591B / `0e18200c2c0799fe9e2c2764602f3325800cd2ca285aa550ea9961ed11246bcb`，root已核直接pins/modes；CS01静态正例及原终态负例保留，CS02新增只保留FAIL且返回2的`remove-failed`，原成功函数AST不变。该静态交接阶段qualification尚未运行；后续实际失败状态见下。89FD setup02静态接受收据10618B / `806f52fa38668aac914222feace0557804ca3dc88f6ee9be7ee1effdfb2c457d`已实核；root静态接受1573B / `0dafb554cb3f2255498ac2ffe6ab43040ef5077c380402552492e92745abff9e`。**实际qualification失败，停止且不自授重试**：root release实际0，专用会话`4B81F6F9-CFB9-41C4-9D68-2A1D7B9E3413`唯一submit返回失败（会话报告actual1）；原`FAILURE-submit.json`为`FAILED_STOP_NO_RETRY`，`COMMON.identity`错误元组`(pid,n,errno,status)=(1,0,1,0)`，即PID1原生查询EPERM。错误发生在构造START的祖先取证中；START/bootstrap/adapter/READY未生成，未实际宿主cancel，child7/owner17均未运行，未启动生产。不能将零bootstrap等同PASS或自行退款。89FD正在定向核失败/原生工具退出/当前精确job缺席并写事实报告，随后交Oracle裁决当前系统祖先可见性与qualification授权边界；不得直接重提job。WI3需保留原I12 `base.parents[6]` cwd路径深度契约，扁平lane不可直接用；未放宽reader。
- [ ] 新包/reserve/独立delta及root静态接受。
- [ ] 完整替代FULL1独立/root接受。
- [ ] 完整FULL2独立/root接受。
- [ ] B1 release及收尾工件；M1仍INCOMPLETE。
