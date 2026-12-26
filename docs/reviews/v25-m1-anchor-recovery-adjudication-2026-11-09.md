# M1-ADJ-ANCHOR-RECOVERY-20261109：当前保全锚点恢复

日期：2026-11-09。状态：规范裁决已登记；当次执行结果另记独立Result，不能据本文登记状态推定技术通过。P0 BLOCKED、M1 INCOMPLETE。不暂存、提交、推送或启动正式M1。

**Oracle reconciliation**：本次续裁2 lane中L2 `gpt-6.1-sol-xhigh`完成，L1 `claude-opus-5-5`因provider stream提前结束失败，不宣称共识。延续group `3D6F34A7-C193-4E8B-953B-5A9CD7C2E576`，完成chat `new-chat-oracle-2-A041D5`。导出为私有 `prompt-exports/oracle-plan-2026-11-09-093609-new-chat-88316c-6173.md`，原始内容保留，导出SHA另记执行结果。以下是规范选择，非测试通过声明。

## 1. 观察与范围

当前HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，B-M4 `c1456908e3617a2e5382fbcb1bd681800269a9c3`，分支 `v25/m0-baseline`。`test_baseline.py`实跑在W0.historical因两个冻结绝对路径receipt缺失而exit1；前五检查通过，后续检查未运行。历史M0 PASS不回写，当前不能宣称全绿。

源码核对：`anchors.verify_anchors`既依赖两个receipt，又禁止`v25/rust`，不能直接用于正式M1。原`verify_m4_receipt`核对精确摘要、34项完整集合、argv/exit/source，继续复用。v24、anchors.py、test_baseline.py、M0 manifests/v5/六delta/normalizer和旧P0探针/证据均保留。

用户已授权依Oracle裁决推进。本次执行批次限锚点恢复及完整当前保全，之后隔离raw-driver/reference工作已有授权；正式A1仍须完整P0实跑及review放行。

## 2. 恢复与替代合同

优先一次有界只读搜索当前/主项目/同仓库现存worktree的prompt-exports、两个已知tmp目录和它们明确引用的本地归档。用rg枚举候选，原bytes算SHA；记录根/不可访问项/数量，不声称全盘无副本。

精确命中须通过原`verify_m4_receipt`及当前冻结v24 source map；安全目录、普通文件、逐组件拒绝symlink，排他创建恢复原路径，不覆盖；重新读取复核SHA。精确命中却结构/source不合为完整性冲突，停步，不能悄悄改走替代。

每个仍缺失槽位分别执行一次全新私有PGDATA/fixture/证据目录中的完整M4；两次串行，内层仍是未改的`v24/ui/run_m4_checks.py --log-dir <fresh>`，无--only/无拼接，34项全部通过。复用批准的私有执行封装和环境，不裸跑共享DB、不真实provider、不联网补依赖。封装能力不具备即未验证停步。新receipt只能证明当前冻结源码，不证明原历史运行。

最低证据：未改写receipt、全部原日志及已有路径/大小/SHA引用、每项与整体source before/after、完整argv及工具/guard/fixture身份、原槽位到新receipt的映射、新规范/profile/校验器候选身份。原始证据私有且Git忽略，不只放临时目录。

## 3. 显式M1锚点与保全入口

新增 `v25/harness/m1_anchors.py`：`verify_m1_anchors(profile,evidence_root,phase,root)`，复用原receipt验证，不自动fallback。phase仅`pre-a1`/`m1`；前者禁止正式v25/rust，后者检查计划的两个正式member及登记身份。缺必需证据为未验证；digest/结构/来源/阶段冲突为FAIL。

取得真实证据后冻结 `v25/gate/m1_anchor_profile_20261109.json`：版本/裁决ID/B-M4、两原槽位路径+SHA、每槽唯一来源`historical_exact`或`fresh_current`、receipt相对路径+SHA、源码清单身份。路径只在显式evidence_root内，拒绝逃逸/symlink，不按环境变量/最新文件选择锚点。

新增 `v25/tests/test_m1_anchor_recovery.py`：导入执行旧GROUPS全部非historical检查，仅明确替换W0.historical为日期化M1锚点+负控，不复制/放宽/跳过其他检查，不生成milestone acceptance。后续M1-PRESERVATION改用该入口；原M0入口和commands保持。完整命令：

```text
uv run python v25/tests/test_m1_anchor_recovery.py
  --profile v25/gate/m1_anchor_profile_20261109.json
  --evidence-root <private-root> --phase pre-a1
  --evidence-dir <fresh-result-directory>
```

必须检出缺槽位、错SHA、删命令、错argv/exit、source漂移、路径逃逸/symlink和阶段错误。规范/profile/校验器原子启用，重新冻结candidate before=after；缺证不造占位profile。新入口PASS不清除旧baseline缺原件事实。

### 3.1 有界执行review的具名收紧（M1-ADJ-ANCHOR-HISTORICAL-ONLY-20261109）

本次review两lane均完成，均Approve with fixes；与最初续裁L1断流是不同事件。本节采纳L1最小范围建议，优先于§3尚未实证的概念分支：当前profile/校验器**只启用historical_exact及pre-a1**。`fresh_current`明确FAIL（anchor_source）；`m1`明确UNVERIFIED（m1_phase_not_enabled），不得通过填m1_registration自行启用。当前profile该字段必须null。后续确需新M4替代或正式M1时，以具名修订配套真实正控和实际M1 manifest身份验证原子启用，不在锚点profile里维护第二份产品manifest。本批不声称这两条路线已实现/验收。

显式CANDIDATE_FILES含profile/校验器/测试，与NORMATIVE共同参与当前candidate身份。原M0的v25/**/*.py和v25/gate/*.json glob本已覆盖它们；新增显式清单是加强可读性和抗未来清单变更，不是修复已证漏哈希。原M0 aggregate自然随新增文件改变，历史aggregate不回写。独立Result落盘后必须复算当前candidate一致。

公开verify_m1_anchors只接收显式profile路径；内部验证与负控共用同一raw bytes快照。只对缺证据返回UNVERIFIED，缺冻结源码返回FAIL；读后fstat核普通文件/0600，并核evidence root及槽位父目录0700。运行前后身份读取均受控，身份不可读时仍记录FAIL及null不可用字段，不将null==null当通过。全部原检查与新增negative不裁减。

review还发现未启用的产品闭包代码会误排除任意深度target目录；本批删除该未验证分支，将正式闭包责任留给未来M1 manifest。receipt结构负控直接复用原verify_m4_receipt并重绑校验和；不借fresh_current负控引入未实测放行。完整逐项处置/实际证据另记独立Result。

## 4. PGNUM三项最小澄清

1. 六token×四格16接受/8拒绝为**完整链终态**，构造/匹配阶段分别保留，不能提前拒绝凑数量。v1 ApprovedTool独立构造不是registry全链，也不装入只接受v2 tools的ApprovedPlugin。
2. reader-approved正控先在独立参考生命周期取得R，由测试批准方冻结A/D/来源/revision，结束参考fixture；再在新目标fixture用相同完整manifest bytes及安装摘要输入安装，实际读回五字段I比对后匹配目标pin。两fixture串行，目标P不得回流A，不加manifest descriptor包含检查。这不是生产重新批准/迁移。
3. PG exact直接token域与Python来源限制分别验收。PG可接受而旧Python reader因整数位数限制失败是明确的来源域/失败阶段，不算任意skip，也不获runtime资格。经过Python的输入先遵从冻结整数限制/binary64转换；默认和override分别记录，不为通过临时关限制。全范围/极端指数/深度/raw-driver仍技术未证。

核心H=N=P、原构造/匹配、原摘要/五字段以及旧接受/拒绝reason保全保持，旧8 FAIL不改写。

## 5. 逐项对账

| 主张 | 来源 | 核对/处置 | disposition |
|---|---|---|---|
| receipt缺失只阻塞依赖链而非全部只读/P0本地工作 | L2 | anchors调用链已读；采用分阶段边界，整体P0/A1仍阻断 | accepted |
| baseline后续检查不能由前五通过推定 | L2 | main遇exception立即return1 | accepted |
| 历史M0不等于当前保全 | L2 | 原receipt不可读；历史结论保留 | accepted |
| 原M0禁止Rust会使M1入口必失败 | L2 | anchors.py:60断言已核；新增独立入口 | accepted |
| 有界精确SHA搜索、验证再安全恢复 | L2 | 采用§2；实际结果待记录 | accepted |
| 精确命中但结构/source失败须停止 | L2 | 复用原validator，不以缺失替代 | accepted |
| 找不到每槽独立新完整34项M4，两次串行 | L2 | 新运行只证当前；不混合结果 | accepted |
| 必须具备私有fixture/guard封装，不能裸跑 | L2 | 先核现有runner封装及能力；未具备则阻断 | accepted |
| 原始日志/source/argv/环境/映射及candidate必须保全 | L2 | §2/3要求，证据私有忽略 | accepted |
| explicit profile两来源，禁止自动fallback/最新选择 | L2 | §3规范，待实现及负控 | accepted |
| 两phase及缺证未验证/冲突失败分类 | L2 | §3规范，m1成员登记尚属后续 | accepted |
| 复用全部非historical GROUPS，M1-PRESERVATION改入口 | L2 | GROUPS源码已核，原入口不改 | accepted |
| 24格是终态，不提前改constructor行为 | L2 | registry源码分阶段，§4澄清 | accepted |
| v1 ApprovedTool不能冒充v2 plugin全链 | L2 | 按现有类型边界分适用域，不虚构路径 | accepted |
| 独立R参考fixture先冻结再目标fixture | L2 | §4，实际实施待后续PGNUM | accepted |
| PG exact与Python限制分域，可明确解码失败 | L2 | §4，保留旧Python/J不扩域 | accepted |
| 数值全域/raw能力当前仍技术未证 | L2 | 无对应Rust/full corpus执行 | unresolved |
| 所列负控/完整保全为本批通过条件 | L2 | §3，待实际执行 | accepted |
| 工具缺失不下载、M4失败不建profile、严重完整性全停 | L2 | §2及§6，保持原硬门禁 | accepted |
| 改v24/34checks/依赖/连接/旧接受reason须再具名裁决 | L2 | 已限定范围，不自动豁免 | accepted |
| A1须当前锚点+完整P0及review | L2 | 不把本批或单PGNUM当P0全通过 | accepted |
| 原anchors/test_baseline/M0冻结面不改，新增规范纳入未来M1 | L2 | 新模块单独启用，无空runner | accepted |
| 新证据不迁移DB/journal/产品身份；持续缺证继续阻断 | L2 | 仅保全证据来源修订 | accepted |
| L1任何完成/赞成结论 | L1失败 | 无完整输出，不计共识 | unresolved |

## 6. 执行结果与停步

先登记规范并核对保护路径；搜索、验证、review处置和实际状态写入独立 `v25-m1-anchor-recovery-result-2026-11-09.md`，不回写本规范文件，避免改变已验证candidate。普通实现错误可修复重跑；source漂移/秘密泄漏/guard禁止IO放行立即停止；M4失败留原失败证据，不创建有效替代profile。

SQL_LOAD_ORDER=N/A。M1未完成，不产生里程碑commit；不改main、不push。
