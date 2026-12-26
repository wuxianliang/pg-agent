**Oracle reconciliation**

2条lane中 **1/2 completed**：`Oracle 2 / gpt-6.1-sol-xhigh`（下称G，chat `v25-m1-全284命令诊断与整体修复-ora-219C82`）完整返回；`Oracle / claude-opus-5-5`（O，chat `v25-m1-全284命令诊断与整体修复-372073`）因“The provider stream ended before reporting completion”失败，**没有实质答案**，不作为支持/反对票。不重试、不追加Oracle或一般review。

核对完整导出 `prompt-exports/oracle-plan-2026-11-13-084256-v25-m1-284-372073-57a6.md`（48502 bytes，SHA256 `4f7a3a692f7d85afb3c13a23760ef2cc49e7aebad0492fec133fd9aa3535d687`），从两lane开头读至 `End of Oracle group: 2 lanes above.`。下表只清点成功G答复§1–§6的material claims/proposals；Final Prompt是builder上下文，里面的错误猜测不算Oracle事实。完全重复的约束/步骤只登记一次；不同建议分别裁决。accepted对设计表示选定方向或约束，**不表示实现、等价性或运行成功**；unresolved是必须先实证/决策的门。

交付为 [B1联合计划](../plans/v25-m1-b1-joint-repair-2026-11-13.md)。状态仍 **B1 UNVERIFIED / M1 INCOMPLETE**，A4排除在284之外且未测，跨批诊断不是验收。

## 核准证据索引

所有源码行号按本轮当前文件；范围以具名函数为准。私有工件只读、不可变，本轮不重跑测试/大语料检查。

| 简称 | 精确证据/核准范围 |
|---|---|
| D | `docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md:3`、`:5`、`:9`、`:15`、`:17`、`:19`、`:21`、`:23`；284/比较/资源/plumbing边界 |
| R | `docs/reviews/v25-m1-recovery-r5-current744-runtime02-result-2026-11-13.md:13`、`:15`、`:17`、`:19`、`:21`；首轮准备、cleanup、PG未到达 |
| E | `docs/reviews/v25-m1-recovery-r5-current-entry-first-full-result-2026-11-13.md:9`、`:11`、`:13`、`:15`、`:17`；743旧A4接缝、局部facts/seal |
| P | `docs/plans/v25-m1-completion-recovery-2026-11-12.md` §3.1、§3.3.3–§3.3.5、§3.12–§3.16；冻结、调用顺序、资源、双fresh |
| C | `v25/harness/common.py:90` canonical；`:121` scan_secrets（raw regex/JSON递归/v24 scanner）；`:187` private_file_excl（扫描先于O_EXCL）；`:199` EvidenceStore（poison） |
| A | `v25/harness/m1_a2_contracts.py:123` oracle；`:170` Cases；`:176` add；`:216` differential；`:558` matches；`:570` compare；`:591` prepare |
| J | `v25/tests/test_m1_a3_journal.py:21`固定count/size/SHA；`:27` file_identity；`:29` verify_a2_inputs；`:104` python_holder_pair |
| Q | `v25/harness/m1_a4_suite.py:1220` run_regressions；`:1246` responsibility_receipts |
| B | `v25/harness/m1_b1_regression.py:9` run_prior；`:27` reconstruction；`:37` run_a4；`:63` sealed wrappers |
| S | `v25/harness/m1_b1_suite.py:21` candidate_key；`:329` _run_case_phase；`:352` run_formal_candidate；`:371` late-catalog及typed_equal |
| F | `v25/harness/m1_b1_phase_facts.py:314` observe_boundary；`:341` begin；`:385` _base_files；`:506` prefix；`:557` complete；`:657` _capture；`:722` _same_readset；`:820` stream readset；`:898` _require_original；`:908` evaluate_phase；`:1010` execute_prior；`:1030` execute_a4；`:1053` consume |
| V | `v25/harness/m1_b1_resolutions.py:30` rebase_facts；`:52` 689原字节循环；`:86` _regression_facts_uncached（A2全量expected/requests、原compare；A4真实责任来源） |
| I | `v25/harness/m1_b1_build.py:30` _B1A4CopySource；`:70` a4_copy_source；`:97` assert_stable；`:104` command；继承 `m1_a3_build.py:55/65` extra_inputs稳定核验/bind_input |
| T | `v25/harness/m1_b1_process.py:34` ps_snapshot；`:111` group_state；`:122` stop_bounded；`:196` finish_group；`:214` CommandCleanup；`:220` owned_b1_command |
| Gd | `v25/harness/m1_b1_outer.py:459` process_identity；`:581` tick（RSS实际在`:680`）；`:805` signal_group；`:810` cleanup |
| L | `v25/harness/m1_b1_terminal.py:5/11/24` same_birth/clean_inner/classify；`m1_b1_ledger.py:105` strict terminal及`:118`两字段errors；`m1_b1_resources.py:223/249`原资源consumer |
| H689 | `prompt-exports/v25-m1-b1-formal-integration-preparation-20261111-01/CURRENT-A4-SOURCE-691.json`，432640 bytes / SHA `35a3df838ccb5f68b854aa2bcdecd75c19c020d93383e5a5f96730d909b3a398`；本轮纯完整性读取chunk012c14/exit0，root独立native921aa8/exit0，均689中688相等/唯一A4 contracts漂移 |

## G的material claim逐项清单

每项来源均显式标G及答复章节；右列只使用 accepted / rejected / unresolved 三种裁决。

| ID | 来源 | 独立claim / proposal | 核准证据、修正或处理 | disposition |
|---|---|---|---|---|
| 01 | G§1 | 保留Guardian、原owner、evaluator、比较规则和phase状态机，局部联合修复 | P§3.3；F execute_*；计划W1/W2/W3保持 | accepted |
| 02 | G§1 | 跨批284退出/比较闭合不能证明准备、A4、seal/consume/B1 | D:3/9/15/17；R:13/21；状态不变 | accepted |
| 03 | G§1 | 唯一worktree/HEAD/current744 aggregate如所引用 | D:5；本轮manage_worktree及744源码逐文件size/SHA只读核对一致 | accepted |
| 04 | G§1 | 对象/OS归因须区分H/S/U与假设 | R:17/19未捕获栈/heap/errno；计划不写成已证根因 | accepted |
| 05 | G§2.1 | 266＋18与23编译前置分开，IDs274–276保留预期非零1 | D:9；上下文已有root CHECK284独立exit0，本轮不重跑 | accepted |
| 06 | G§2.1 | A2 224813、A3 762、controls/locks/regeneration/mutant/H42已诊断执行 | D:15/19；root比较核查chunk17dbc5保留范围 | accepted |
| 07 | G§2.1 | runtime02首轮准备越owned2GiB，worker为主要贡献 | R:15；2215182336/2179678208，不用group_rss替换owned | accepted |
| 08 | G§2.1 | 独立诊断准备2346778624B，命令窗2006712320B不补救准备FAIL | D:17/21 | accepted |
| 09 | G§2.1 | cleanup原错误不能用后来不存在回填；25组/268组不能混用 | D:17；R:19；两个批次/时点分列 | accepted |
| 10 | G§2.1 | 两个私有plumbing故障不是Rust差分FAIL，已exit0命令不重放 | D:23 | accepted |
| 11 | G§2.1 | 旧A4copy入口按“已修待完整验证”处理，不再修旧validator | E:11/13，I:30/70支持入口适配；但H689＋V:52证当前必然晚拒，不能据此认为修复闭合 | rejected |
| 12 | G§2.1 | 当前A4真实24672/27/229及最终消费、双fresh未完成 | D:3；Q:1246；R:13/21 | accepted |
| 13 | G§2.2 | Cases有requests/expected/coverage三容器，helper绑定前不能清空 | A:170/176/216/591 | accepted |
| 14 | G§2.2 | prepare有join与完整canonical expected缓冲，但峰值贡献未量化 | A:591；R:17，没有对象census | accepted |
| 15 | G§2.2 | verify完整读取请求/cases并再次canonicalize expected | J:27/29 | accepted |
| 16 | G§2.2 | compare只新增浅引用索引；matches未用request，非深拷贝224813请求 | A:558/570，纠正Final Prompt | accepted |
| 17 | G§2.2 | run_regressions的首轮Cases跨A3/compare/controls存活 | Q:1225/1235/1241；可优化方向不授权改冻结源码 | accepted |
| 18 | G§2.2 | 第二轮A2顺序生成，未到达，不能解释首轮准备失败 | B:17/27；R:17 | accepted |
| 19 | G§2.2 | case词法返回已释放cases/by_case，但四份结果跨prior/A4驻留 | S:329/349/364 | accepted |
| 20 | G§2.2 | late-catalog在prior/A4之后，非初始准备失败原因 | S:366/368/371 | accepted |
| 21 | G§2.2 | 显式栈_same_readset/会话已存在，不重复“删除deepcopy”或外移evaluator | F:722/908/1010 | accepted |
| 22 | G§2.2 | Guardian owned域含live parent、Guardian/worker/owned后代，保持2GiB | Gd:581/680/692；R:15 | accepted |
| 23 | G§2.2 | group_state EPERM现已UNKNOWN；最终GONE为组观察，历史errors仍阻止clean | T:111/196；L:11；纠正Final Prompt的leader-only说法 | accepted |
| 24 | G§2.2 | 存活leader有birth防复用，cleanup失败优先；PermissionError机制未知 | Gd:810；L:5/24；R:19未捕获native errno | accepted |
| 25 | G§2.2/§5 | 所列生命周期/缓冲削减足够使FULL低于2GiB | Oracle本身标假设；D:17隔离准备也越限，原evaluator V:86仍重建大对象；必须先完整载荷实证 | unresolved |
| 26 | G§3总约束 | 保留284/6634/607/6679/30/3/6及A2/A3/A4全集、RESOURCE004角色 | P§3.3.5；D:3；Q:1246；L资源consumer | accepted |
| 27 | G§3总约束 | 保留RSS/时间/输出/磁盘/offline125/7997/jobs1与sole PG owner | P§3.13/3.14；T LIMITS；Gd tick；B:38 | accepted |
| 28 | G§3总约束 | 冻结oracle/旧validator/v24/SQL/v5/M0/旧证据；源修新候选 | P§3.1/3.12；V:30；不增加第七豁免 | accepted |
| 29 | G W1 | 不改Cases生成/oracle/helper调用路径，只在生成后优化 | A:123/216/591；非helper仍调用栈敏感，B:17/28＋Q:1225不可套额外wrapper | accepted |
| 30 | G W1/§4 | 修改common.py新增private_file_excl_chunks并保留旧bytes接口 | C:187扫描先于创建；H689列common且当前exact，V:52原hash冻结，接口新增也改变hash | rejected |
| 31 | G W1 | 通用分块writer可保持秘密扫描与独占写入完整合同 | C:121 regex含无界匹配、JSON/v24递归，C:187全raw先扫；逐块/固定overlap无等价证明，当前不引入 | unresolved |
| 32 | G W1 | canonical_digest分段编码与原canonical字节摘要等价 | C:90可固定ensure_ascii=False/sort_keys/separators/allow_nan；仍须键排序、嵌套、Unicode/非法值测试，不能推定iterencode所有语义/调用栈一致 | unresolved |
| 33 | G W1/§4 | 在m1_a2_contracts.py替换prepare join/expected摘要并删compare索引 | A:558/570/591；H689该文件当前exact，V:52将拒；保持原比较器 | rejected |
| 34 | G W1 | case-set/expectation-identity字段、格式和reconstruction文本保持 | A:603/605；J:21/29；计划固定字节身份 | accepted |
| 35 | G W1/§4 | 修改test_m1_a3_journal.py的file_identity/verify为流式摘要 | J:27/29虽有成本，H689该文件冻结且当前exact | rejected |
| 36 | G W1 | file_identity保留size、sha256构造顺序以兼容.values() | J:27/31/32；Q:1238仍消费顺序；作为后续任何具名修订的约束 | accepted |
| 37 | G W1 | compare删索引但保留matches签名、unknown/duplicate/missing顺序与negative语义 | A:558/570；保持语义的约束成立，具体源码修改已在33拒绝 | accepted |
| 38 | G W1 | missing用成员已验证且唯一＋count替代set(expected) | A:579/580/587有不变量，但属冻结比较器优化且异常/形状等价未证，当前保持原实现 | rejected |
| 39 | G W1/§4 | 改m1_a4_suite.run_regressions，在verify后清requests/coverage并早释放expected | Q:1225/1235；旧compare仍依赖requests索引；H689该文件冻结且当前exact，即使联合改也违反V:52 | rejected |
| 40 | G W1 | B1 run_prior第二轮request用固定块精确比较而非只比SHA | B:29；在原位置可局部替代，保留完整EOF/差异检测；计划W1c | accepted |
| 41 | G W1 | 第二轮compare后、写expectations前释放requests/coverage | B:30/31；必须在原compare之后；计划W1c | accepted |
| 42 | G W1 | 两次独立prepare/compare保留，不借第一次或历史expected代替生成 | B:17/28/30；D:19仅诊断输入复用不是FULL资格 | accepted |
| 43 | G W1/§4 | case-phase四份结果落当批文件，只返回pins，到原late-catalog时点重载 | S:329/349/364/371；F:657可捕获新增extra_inputs；作为W1b方向 | accepted |
| 44 | G W1 | handoff的path/size/SHA pins只是中间数据、不授qualification，原typed_equal保留 | S:21、F:657、I bind_input支持此边界；计划另绑candidate/source/batch并明确严格类型/路径/时点门，保真效果单列46 | accepted |
| 45 | G W1 | bind_input纳入_base_files/_capture/readset，不改原phase-facts | F:341先begin，后S:364生成，I:65入extra_inputs，F:657后捕获；是动态输入不是初始base，计划明确时点 | accepted |
| 46 | G W1 | handoff原类型/值/候选完整保真且能减少实际RSS | JSON往返类型、原EvidenceStore序列化/扫描、I:65/read_bytes及assert_stable仍有峰值；只选方向，保真/收益门尚未实测 | unresolved |
| 47 | G W1 done | 小控制验证字节/摘要/短写/中断，完整A2按固定三身份核准 | J:21–33；小样本不能证明224813，chunk writer当前不启用但该测试约束保留 | accepted |
| 48 | G W1负控 | unknown/duplicate/missing/negative、文件差异、secret、handoff跨批/类型/写失败要检出 | A compare；C EvidenceStore；F readset；计划W1负控 | accepted |
| 49 | G W2/§4 | 新增通用CleanupProbe，inner/outer共享新GONE/PRESENT/UNKNOWN/REUSED观察权威 | T/Gd已有职责，缺本机完整absence证明；当前只加局部旁证，不新建统一成功fallback或改终态消费者 | rejected |
| 50 | G W2 | 给直接child有限wait/reap机会再probe | T:122已有0.05/0.15等待；Gd tick已有poll。保留，不记作尚待新增的修复 | accepted |
| 51 | G W2 | 完整有界ps按PGID严格解析、记录成员 | T:34已有2s/1MiB raw界限；严格四整数/唯一PID与失败传播须未来控制；计划只用加强证据 | accepted |
| 52 | G W2/§4 | 身份接口区分真正不存在、有效身份和未知失败 | Gd:459当前只require长度/pid/status，未取errno；方向可用，但Darwin不存在/权限/短读具体返回需先实证，不把size0一律absent | unresolved |
| 53 | G W2 | 无历史UNKNOWN时，两次空ps＋leader不存在可独立签发GONE、跳过killpg0 | T:111原生ESRCH才原权威；ps可见性/并发出生/复用并未证明，两快照不足；计划不采用替代成功判据 | rejected |
| 54 | G W2 | EPERM保留UNKNOWN/errors；后来空ps不取消失败 | T:111/196；L:11/24；计划UNKNOWN/error sticky | accepted |
| 55 | G W2 | 信号前核same_birth，复用拒绝；leader缺失但仍有成员继续有限清理 | Gd:810；L:5；计划保持并补失败证据，不凭leader缺失判空 | accepted |
| 56 | G W2 | TERM/KILL/drain/reap与原deadline不重置 | T:122/196；P资源合同；观察不能扩预算 | accepted |
| 57 | G W2 | 外层逐组收集而非all短路隐藏后续状态 | Gd:850/852的all会短路；计划用显式收集保留原失败谓词 | accepted |
| 58 | G W2 | finish_group/stop_bounded增加可选probe参数并默认统一判据 | 依赖已拒绝的49/53；保留CommandCleanup原seam、当前不采用该API扩张 | rejected |
| 59 | G W2 | 旁证记operation/sequence/time/PGID/birth/raw snapshot/exception/native errno，缺值null | T failure当前仅两字段；Gd proc_pidinfo用errno但未读取；新事实须即时捕获，不推导历史errno | accepted |
| 60 | G W2 | 旁证不扩strict terminal-v1/两字段errors；inner固定路径bind，outer独立审计 | L ledger:105/118；I command＋F _base_files；失败写入须原poison/cleanup失败路径 | accepted |
| 61 | G W2 | 正常组/TERM/KILL完成、EPERM/ps失败/复用/写失败/resource叠加负控必须实测 | T CommandCleanup；Gd signal_group；L classify；计划W2负控 | accepted |
| 62 | G W2 | reap/空组前置可消除真实PermissionError，令cleanup正常通过 | R:19未定位机制；T已存在wait；不能承诺。真实EPERM持续则保留FAIL并定位 | unresolved |
| 63 | G W2 | 两次ps不证明任意逃逸后代exhaustion | T模块说明；Gd capability unknown_escape_exhaustion=False；不扩大能力声明 | accepted |
| 64 | G W3/§4 | 新联合控制入口seams/a2-memory复用原guard/owner/Guardian，无旁路qualification | P§3.13/3.14；计划W3目标接口，当前未创建/执行测试 | accepted |
| 65 | G W3 | 完整a2-memory用full资源域，不能塞进窄15s/128MiB控制 | P§3.13/3.14；T LIMITS | accepted |
| 66 | G W3 | 同受监worker覆盖生成/verify/compare/释放/第二reconstruction | B/Q/J实际顺序；还须生产栈等深与原evaluator/capture窗口，不能只浅栈重复prepare | accepted |
| 67 | G W3 | 历史完整响应可作明确绑定diagnostic输入，但绝不发命令/phase接受证明 | D:19；F资格只能真实状态机；FULL新生成真驱动 | accepted |
| 68 | G W3 | prefix早核、原execute_prior/a4直调、evaluator/seal/consume时点不前移 | S:361/362/366/368；F:506/908/1010/1030/1053 | accepted |
| 69 | G W3 | A4 copy adapter只需接缝控制和FULL，不需新源码修复 | H689/V:52已证当前源漂移；必须先恢复原文件并B1 rehome或具名契约决策 | rejected |
| 70 | G W3 | 229责任须实际replay/SQL/permission/detector，不填充count-only PASS | Q:1246；V A4分支；真实PG未测 | accepted |
| 71 | G W3 | 两套fresh精确全集、完整facts/AFTER/outer/PG/资源与协调核验才release | P§3.13/3.16；计划W3 done，不以诊断或局部seal替代 | accepted |
| 72 | G W3 | FULL①独立核准后才调度②；共同输入相同，本批candidate不归一化 | P§3.12；S:21 candidate含tools/drivers等本批事实 | accepted |
| 73 | G W3负控 | 命令/expected/prefix漂移、dependency、旧seal、freshness、A3 ctime、A4域、parent漏计/超限须拒绝 | F _command_files/_same_readset；Gd tick；计划W3负控 | accepted |
| 74 | G§4 | 在B1 suite/regression实施局部handoff与重建生命周期 | S/B现有边界；只限计划W1b/c，不改变原生成/比较/调用帧 | accepted |
| 75 | G§4 | process/outer/build添加cleanup旁证接合 | T/Gd/I；限计划W2，不含已拒绝新成功判据 | accepted |
| 76 | G§4 | 本次修改恢复总计划，登记新入口/候选关系 | 本次落盘子任务限定两份目标文档；恢复总计划的入口更新留待协调者后续处理，不在本子任务执行 | rejected |
| 77 | G§4 | phase-facts/terminal/ledger/resources/prior controls/旧validator只读；接口不足先记阻断 | P§3.3.5；F/L/V；本轮还读到689冻结约束，不能悄改 | accepted |
| 78 | G§5 | 新aggregate后旧failed FULL/partial/seal不迁移为接受，新证据只在新私有批次 | P§3.12；D/R原失败不可变 | accepted |
| 79 | G§5 | 不迁移DB/journal/产品协议；不改历史metadata | P冻结面；计划不实施产品重设计 | accepted |
| 80 | G§5 | 内存仍超限则保留测量、停止FULL，不自动换优化候选；无census仍是假设 | D:17/R:17；计划B1-FROZEN689-A2-MEMORY门 | accepted |
| 81 | G§5 | 真实PermissionError仍出现就保留FAIL，依据新errno/probe定位 | R:19；L classify | accepted |
| 82 | G§5 | 不改递归限制/oracle/helper/expected/_regression_facts_uncached来降成本 | A oracle/differential；V:86；F:898/908 | accepted |
| 83 | G§5 | common和uncached evaluator此前未提供，实施前须核扫描及readset | 本轮已读C与V/F：扫描全raw＋JSON递归；evaluator仍全量加载，且689阻断推翻四个修改建议 | accepted |
| 84 | G§6.1 | 静态核common/cleanup subclass/读集、既有prefix/readset/A4接缝，避免重复修 | C/T/F/I已核；静态新增H689实际阻断，不开新review | accepted |
| 85 | G§6.2 | 请求释放须与compare去索引一起落地，handoff生产消费也须原子落地 | 前半因冻结33/39不采用；后半在43/45 accepted；此“联合修改冻结比较器”的具体落地顺序不采用 | rejected |
| 86 | G§6.3 | W2 probe和inner/outer原子接入后跑真实清理控制 | 通用probe方案在49/58 rejected；局部两侧旁证与原失败传播同候选完整接合，作为替代W2不冒充原提议 | rejected |
| 87 | G§6.4 | 一次完整载荷诊断过后才FULL；observe_boundary不能伪造会话 | F:314要求_session；计划W3另列原evaluator/capture窗口未测门 | accepted |
| 88 | G§6.5 | 廉价联合核准后冻结，真实compile prefix留在每套FULL内早核 | F:506/557；P§3.3.3；不另加昂贵第三套编译作替代 | accepted |
| 89 | G§6.6/6.7 | FULL失败即停，源修使先前候选资格失效，不自动②或跨候选拼接 | P§3.12/3.13；计划W3 | accepted |
| 90 | G§6.8 | 双fresh及独立审计后按原规则决定B1，B2–G不重设计，不能直接M1完成 | P§1/§6；当前规划不授权运行/提交 | accepted |

## 本轮新增静态发现与未决门

以下是核对者新增的证据结论，不伪装成Oracle原答案：

| ID | 来源 | 已核证据 / 结论 | disposition |
|---|---|---|---|
| N1 | 本轮＋root独立完整性核查 | H689唯一漂移 `m1_a4_contracts.py`：baseline106670 / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58`，current107084 / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86`。V:52若被执行必拒绝，不是该阶段已发生runtime FAIL | accepted |
| N2 | 本轮 | Oracle拟改common/A2contracts/A3test/A4suite均在H689且当前exact；任何文本改动均违反V:52，不仅仅是oracle行为变化才冲突 | accepted |
| N3 | 联合计划W1a | 恢复baseline A4文件，在B1 run_a4/import seam安置显式适配，原validator/evaluator保持；接缝完整等价性尚未实测，若不能保留全部原控制，停在`B1-FROZEN689-A4-ADAPTER`具名契约决策，不授权normalizer/allowlist/baseline修订 | unresolved |
| N4 | 联合计划W1b/c | B1驻留削减足够通过完整准备/evaluator/capture窗口尚无证明；独立诊断也超限，743历史成功不是744或新候选资源证明。失败停在`B1-FROZEN689-A2-MEMORY`，列必要具名修订，不绕原hash/evaluator/oracle | unresolved |
| N5 | 本轮 | `_require_original`校当前候选code而非历史源码hash；因此不能把“允许B1 run_prior受控改动”外推成允许修改689。调用栈敏感生成仍需同深验证，禁止额外wrapper/回调/临时全局替换 | accepted |
| N6 | 联合计划W2 | ps/birth/errno为加强旁证，当前没有可核准的ps替代组不存在权威；真实killpg EPERM永不升级clean，原GONE组观察与历史错误同时保留 | accepted |

当前可执行的规划顺序：先W1a恢复冻结闭包/核B1接缝，再W1b/c最小生命周期与W2局部cleanup补证；经W3小接缝和完整载荷内存门后，才考虑同候选双fresh。N3/N4及真实EPERM原因未解决时，不宣称完整修复可行、不启动FULL。本轮实际只创建这两份文档；无实现、测试、PG/provider、archive、Git写入，也未更新恢复计划或协调文档。
