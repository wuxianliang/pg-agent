# v25 M1 B1 联合修复计划

2026-11-13。**规划交付；B1 UNVERIFIED / M1 INCOMPLETE。** 本轮只写本计划和 Oracle 对账，不实施、不测试、不启动 PG/provider、不归档、不暂存/提交/推送；未来步骤不构成当前执行授权。恢复总计划 `v25-m1-completion-recovery-2026-11-12.md` 的冻结合同、B2–G 依赖继续有效。

## 1. 事实底座与修复边界

唯一物理根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。本轮只读核对工作树身份、空 index，以及 index 内744个源码文件的实际 size/SHA与 aggregate `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`；未重跑 CHECK284 或大语料哈希。

Oracle 导出已读完整两 lane 至 End marker：`prompt-exports/oracle-plan-2026-11-13-084256-v25-m1-284-372073-57a6.md`，48502 bytes / SHA256 `4f7a3a692f7d85afb3c13a23760ef2cc49e7aebad0492fec133fd9aa3535d687`。仅 GPT-6.1 lane 完成；Opus provider stream 失败，无实质意见。逐项裁决见 [Oracle 对账](../reviews/v25-m1-all284-oracle-reconciliation-2026-11-13.md)，不把 builder Final Prompt 的猜测当作 Oracle 结论。

证据等级：H＝既有执行观察；S＝本轮静态核准；U＝未测/未解决；假设＝尚无对象或 OS 机制测量的推断。

| 域 | 事实与等级 | 本计划结论 |
|---|---|---|
| 284命令 | H：历史266＋新18均 actual=expected；IDs274–276预期/实际1；23编译前置另计 | 跨批诊断，不是同批验收 |
| 比较 | H：A2 224813/A3 762零 mismatch、H42=42；原 controls/locks/四 integer environments 已诊断执行 | 不能代替准备资源、A4或 seal/consume |
| runtime02 RSS | H：266/284后首轮 prior 准备 owned2215182336B，worker2179678208B；超2GiB 67698688B | 已证资源失败；无中断栈/heap/census，具体分配归因U |
| 独立诊断准备 | H：owned2346778624B；成功命令窗口2006712320B、比较窗口1757347840B | 隔离准备也超限，B1驻留削减是否足够仍U |
| cleanup | H：worker reap=true，group_observation=GONE但group_gone=false；历史PermissionError错误使终态失败 | GONE是最终组探针观察，不是leader-only；历史错误不被后验空组取消 |
| 事后组观察 | H：诊断25组后来不存在；runtime02 owner另有268组后验记录 | 两集合/时点分开，不修复原终态 |
| 私有封装 | H：namespace import在命令前失败；JSON wrapper在A2/A3 exit0后拒绝bytes，随后独立比较 | 诊断 plumbing故障，非产品差分失败；不重放命令 |
| A4旧接缝 | H：743 entry-first在278/284遇到旧A4 exact-set；当前copy adapter处理该入口 | 不能称当前A4完整合格，另有下列静态冻结阻断 |
| 新发现冻结阻断 | S：689原字节检查中688一致，唯一漂移m1_a4_contracts.py | current744若到达rebase_facts，必触发b1_rebase_inherited_source_drift；不是该阶段已发生的runtime失败 |
| 未测 | U：当前候选真实PGNUM24672/27detectors/229责任、晚检、最终consume/AFTER、双fresh | A4排除在284之外且未测；B1/M1状态不变 |

历史执行依据：`docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md:3`、`:9`、`:15`、`:17`、`:23`；`v25-m1-recovery-r5-current744-runtime02-result-2026-11-13.md:13`、`:15`、`:17`、`:19`；`v25-m1-recovery-r5-current-entry-first-full-result-2026-11-13.md:9`。恢复上下文已有 root 独立CHECK284 exit0（chunk f21fbe，284 IDs/exits、2316 pins/current744）及比较核查（chunk17dbc5）；本轮未重新运行这些检查。

## 2. 源码核准与冻结冲突

| 函数/接缝（当前行） | 已核事实与设计限制 |
|---|---|
| `m1_a2_contracts.Cases/add/differential:170/176/216`、`oracle:123` | 三容器驻留，helper生成另有独立上下文；非helper oracle仍受Python调用栈影响。禁止加wrapper、改递归限制、挪生成调用栈后宣称语义不变 |
| `prepare:591`、`compare:570`、`matches:558` | join物化请求、canonical物化expected；compare的id索引是浅引用而非深拷贝。matches未读request，但删索引仍是修改冻结比较器，当前不采用 |
| `test_m1_a3_journal.verify_a2_inputs:29` | 完整读文件并canonicalize expected；固定身份必须保留，精确峰值归因未测 |
| `m1_a4_suite.run_regressions:1220` | 首轮Cases跨A3和controls驻留；第二轮reconstruction在`m1_b1_regression.run_prior:27`之后，顺序执行，不能解释首轮prepare失败 |
| `m1_b1_suite._run_case_phase:329/run_formal_candidate:352` | cases/by_case词法返回已释放；matrix/proofs/receipts跨prior/A4驻留。晚期catalog在prior/A4之后，非初始准备失败原因 |
| `m1_b1_resolutions._regression_facts_uncached:86` | 仍会全量加载expected/requests、比较两份请求、运行原compare。仅优化prepare不能证明这段内存合格；原evaluator保持原字节/调用资格 |
| `phase_facts.begin:341/_base_files:385/_capture:657` | begin早于case-phase；handoff是后生输入，不在初始base。bind_input→extra_inputs→后续capture才纳入readset，不得声称begin已捕获 |
| `phase_facts._require_original:898/execute_prior:1010` | 校验函数code与当前候选源码编译结果，不是允许monkeypatch；B1 run_prior改动要进入新候选，仍由原execute_prior直接调用，无closure/default/callback |
| `m1_b1_suite.candidate_key:21`、`m1_a3_build.bind_input:65` | candidate不含extra_inputs；pins自身不能授资格。bind_input及assert_stable会read_bytes，落盘不等于零内存，写入/绑定/重载峰值都须测 |
| `m1_b1_process.group_state:111/finish_group:196` | EPERM现有分类已正确为None/UNKNOWN，最终False也不清历史errors；pre-signal bounded wait已存在，不当作新修复 |
| `Guardian.cleanup:810/process_identity:459` | ps现有raw有界；process_identity当前不区分不存在/权限/短读，未保存errno。birth只在身份可得时可证，leader缺失不等于组空 |

### 冻结689的确定性阻断

`m1_b1_resolutions.rebase_facts:30`读取 `prompt-exports/v25-m1-b1-formal-integration-preparation-20261111-01/CURRENT-A4-SOURCE-691.json`，排除canonical.rs/lib.rs后，对689文件逐一检查原size/SHA（`:52`–`:62`）。本轮纯完整性读取（chunk012c14，exit0）和root独立读取（native921aa8，exit0）一致：

| 文件 | baseline | current744 |
|---|---|---|
| `v25/harness/m1_a4_contracts.py` | 106670 / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58` | 107084 / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86` |

manifest本体432640 bytes / `35a3df838ccb5f68b854aa2bcdecd75c19c020d93383e5a5f96730d909b3a398`。当前adapter在 `m1_a4_contracts.source_controls:40/71` 与 `copy_order_controls:325/336/341` 新增copy_source路径；因此“入口已修”与“仍违反原字节保全”同时成立。

Oracle W1建议直接修改的 `common.py`、`m1_a2_contracts.py`、`test_m1_a3_journal.py`、`m1_a4_suite.py` 全在上述689内，当前四者与baseline完全一致。**四项修改建议逐项 rejected**，不能借性能优化修改这些文件，也不放宽rebase_facts、baseline、normalizer或allowlist。原uncached evaluator同样不改。

## 3. 联合设计（最多三个工作项）

依赖：W1、W2均完成局部核准后才进入W3。本计划选定B1最小路径，不承诺它足以解决全部内存/OS问题。

### W1：先闭合冻结源，再削减B1跨阶段驻留

**W1a 必需前置：A4 adapter归位。** 未来从已批准不可变来源取回上述106670字节原件，按pin验证后恢复 `m1_a4_contracts.py`；不能猜写“等价旧代码”。在新B1专用模块 `v25/harness/m1_b1_a4_source_controls.py` 安置显式copy-source适配：保留现有`B1Build.a4_copy_source/_B1A4CopySource`，由B1 `run_a4`直接调用B1版本的source/copy-order接缝。该窄适配只复制必须分流的控制调度与copy控制，复用旧控制函数/常量；不得替换旧模块全局、改旧validator或绕过任何原控制。逐字段对照原source-controls报告、全部正负控、SQL扫描/AST/秘密扫描、extra/missing/bytes/duplicate拒绝reason与28-case资格；source绑定必须等于本候选。新的生产输出路径/时点保持原phase-facts读取合同。

静态接入依据：B1 `run_a4:37`本来显式拥有source_controls调用；原evaluator只消费结果，不要求此调用必须修改旧A4函数。**适配完整等价性尚未证明**；若无法在B1层保留全部控制，则停在具名决策 `B1-FROZEN689-A4-ADAPTER`：列明上述文件/两hash及必要契约修订，保持阻断；本稿不批准变更689基线。

**W1b 当批handoff。** 在原 `_run_case_phase`内部、原生成/运行语句之后，把matrix、case proofs、native proofs、receipts分别经原EvidenceStore写入固定 `b1-case-phase/` 文件，返回小pins；不得用包裹整个case-phase的新函数增加进入prior的活跃调用帧。另写小manifest绑定candidate_key、source、batch绝对根、四个path/size/SHA，全部O_EXCL、0700/0600、扫描/poison规则沿用。顺序为：begin→case产生→写完→bind_input五份文件→词法返回释放大对象→prior→A4→原late-catalog时点重载→原typed_equal与assessment。producer/consumer须同候选落地。

pins不授qualification；只接受本批固定路径。创建后立即bind_input并核稳定，在后续`_capture`经extra_inputs纳入readset；不能修改 `_base_files` 或谎称初始base已包含。重载前后核pin及candidate，保留原`typed_equal(saved_matrix,reloaded_matrix)`，JSON往返的精确类型/值须先实证。原evaluator/seal/consume、catalog顺序不变。

**W1c reconstruction窄优化。** 仅在B1 `run_prior`原位置把两份request.read_bytes等值替换为固定块逐字节比较，完整消费两文件/EOF；保留第二次独立prepare与原compare。在原compare完成后释放reconstructed.requests/coverage，再原写expectations。不在compare前清空requests，不删除第二轮生成、不只比SHA、不更改prepare或run_regressions调用层次。初始准备峰值仍可能失败，且原evaluator仍有全量读成本。

Done when：689精确原字节全通过；B1 A4接缝全部原控制/输出契约等价；handoff类型/值/候选绑定及漂移负控通过；原A2固定请求116453488/SHA c9509a4f…、case-set57355177/SHA c052c969…、224813 expected canonical SHA c5678cef…及原response身份不变（完整值以`test_m1_a3_journal.py:21`为准）；完整载荷有界检查在原owned2GiB内通过。没有最后一项，只能记局部完成，不能进入FULL。

负控：handoff跨批/类型改变/替换/写失败/秘密/源漂移；A4错误source、extra/missing/bytes/duplicate；reconstruction漏字节/尾部差异/EOF不同；原unknown/duplicate/missing/negative比较及递归边界结果不变。

**内存未决点 `B1-FROZEN689-A2-MEMORY`。** 独立诊断也越2GiB，743历史prior成功只表明上下文可能影响，不证明W1b足够。若W1后仍失败，停止W3 FULL；列实测窗口、原栈层数、对象生命周期和仍存在的join/verify/evaluator成本。若确需B1专用prepare/回归调度，须另行证明同层调用栈、原逐字节身份、原比较器及扫描等价；当前没有这条可证路径，不自动引入。若只能改四个冻结文件，则形成具名修订案，不能通过放宽rebase_facts/替换evaluator/monkeypatch获得PASS。

### W2：cleanup保守补证与有界时序修复

不采用通用CleanupProbe或ps-only成功fallback。继续以真实`killpg(0)`的ProcessLookupError作组不存在的原生权威；EPERM/权限失败仍UNKNOWN，errors在一次cleanup中只增不减。已有wait/reap机会保留。正常/TERM/KILL/drain/reap的原deadline及终态字段不变。

在B1 process/outer局部增加小旁证：每次probe/signal记录操作、序号、PGID、monotonic、登记birth、原生异常类别/errno（无值记null）、原ps快照pin/解析状态及leader身份。errno须立即从原操作捕获；`proc_pidinfo`先清errno，再区分实际返回长度/errno，只有明确原生不存在可记absent；权限、短读、zombie或不明返回不当作absent。ps必须完整退出0、原有2s/1MiB边界、每行四整数且无重复PID/畸形；失败保留UNKNOWN，不新增无界监控。

ps按PGID枚举＋birth只作加强证据/信号安全检查；空ps、两次空ps、leader已reap都不能独自签发GONE。信号前核leader可得身份，复用命中原`b1_guardian_group_reused`并停止错误信号；leader不在但仍有组成员必须继续原有限清理。多组观察用显式收集而非all短路隐藏后续组；最终仍以原生探针和原errors形成结论。实际EPERM后即便后来原生ESRCH/ps空，也不得恢复clean。

旁证在固定owner前缀文件，不向严格terminal-v1或两字段error字典加字段。inner旁证在`B1Build.command`返回前经原输入绑定，outer旁证由独立终态审计核对；旁证失败须走原evidence failure/poison路径、不能继续写成功记录。观察开销计入原资源口径。不缓存长期“空组”结论、不扩大到任意逃逸后代exhaustion。

Done when：有限真实组正常退出、TERM/KILL、后代留组均核实际reap/组终态；所有负控得到原准确失败分类；新errno/探针证据完整且原terminal/ledger/resource consumer仍能验证。真实EPERM若持续，W2只能交付定位，仍FAIL，不承诺仅补证即可消除它。

负控：EPERM＋空ps/活成员、截断/畸形/失败ps、身份短读/权限/errno空值、leader消失但后代留组、birth复用、矛盾快照、signal失败、旁证写失败；resource abort叠cleanup失败仍exit1。`clean_inner/clean_nested/classify/ledger`与RESOURCE004消费者不改。

### W3：联合验证与同候选双fresh

未来新增 `v25/tests/test_b1_joint_repair_controls.py`，目标模式为`seams`与`a2-memory`（尚未实现/未运行）。复用原admission、finite owner、OS guard、EvidenceStore、Guardian；无旁路进程、伪builder/session或替代qualification API。

1. 静态核准W1a恢复的689精确集合、A4 producer→consumer、handoff写入/绑定/读取时点、原函数identity、调用帧深度；旧baseline和失败证据不变。
2. 小接缝：最多64条代表输入只测handoff/块比较/原比较器负控；真实cleanup与故障注入；入口、dependency transition、原八controls及A4 copy控制。不能把小样本称完整verify_a2_inputs，不能把完整载荷塞进15s/128MiB窄控制。
3. **完整载荷有界内存门**：原full资源域下，先新生成完整A2→原verify→原compare→释放→独立reconstruction及固定身份检查，保留真实调用帧深度；再在实际生产接缝覆盖原uncached evaluator与capture/readset的内存窗口。不能从wrapper/浅栈的成功外推正式栈；不能直接伪调evaluate/造seal。若后半只能在真实状态机内核，先标U，具名调度该有界前缀，不虚称纯内存测试已覆盖。历史完整响应仅可作明确绑定的diagnostic输入，结果永不提供本批命令/phase接受证明；正式FULL重生成、真执行。`observe_boundary`仅用于真实active session，诊断只引用自身Guardian样本。
4. 上述全部核准后冻结唯一新共同输入；首套fresh home/target/build/full内23compile-prefix早核→原业务→prior/A4原evaluate/seal→late-catalog/resolution/consume→284完整晚核→worker AFTER→outer/PG终态与协调独立验收。
5. FULL①完整通过独立验收才分别调度FULL②；同一共同source/规范/外部输入，真实路径、binary、birth及candidate_key分别绑定，不归一化。源修即新aggregate，旧partial/seal不得复用；任一失败停止，无自动FULL重试。

Done when：每套284命令、6634请求、607义务、6679断言、30golden、3mutants、6overlays；A2 224813、A3 762＋3locks及原controls/H42/四integer environments；**另行完整A4 PGNUM24672＋27detectors＋229责任**；原facts/evaluator/seal/consume全闭环，source/build/external稳定，真实streams/AFTER/outer齐全、资源合格、唯一PG责任RETURNED、协调分别独立核准。B1 release不等于M1完成，B2–G仍走原依赖。

负控：命令漏/重复/换序/预期退出错误、compile intent/terminal/raw漂移、合法/非法dependency transition、旧handoff/seal冒用、错Guardian freshness、A3 ctime例外扩大、A4 token/hash域/责任缺失、消费前输入漂移、RSS漏parent/超限仍写PASS。

## 4. 固定合同、文件范围与停止点

预算全部保留：owned/inner各2GiB（owned含live parent）、command240s、output32MiB、start13GiB/run8GiB、scratch6GiB/5.5GiB中止、Guardian14400s/outer14430s、offline125包/7997文件/jobs1，唯一`B1_COORDINATOR_SOLE_PG_OWNER`。RESOURCE004仍是原诊断角色，Rust成功不替代Python资源结果。v24/SQL/权限/loader/M4 CHECKS、v5的31文件、原M0 manifests/probe lock、P0/pre-A1 anchors、六delta/oracle和旧validators零放宽；旧739/743/744失败证据与metadata永不回填。

未来精确影响：W1只改B1 suite/regression、新B1 A4接缝，并**恢复**旧A4 contracts原字节；W2局限B1 process/outer/build的旁证与有限观察；W3新增联合控制。phase_facts、resolutions/evaluator、terminal/ledger/resources、原common/A2/A3test/A4suite只读复用。本轮实际只新增两份文档，不修改恢复总计划、协调log或其他docs。

若原EvidenceStore的扫描/写入峰值、handoff bind_input.read_bytes、原evaluator全量重建仍不能在2GiB内完成，则保持`B1-FROZEN689-A2-MEMORY`未决并停止FULL。`common.scan_secrets:121/private_file_excl:187`在创建前扫完整raw，regex含无界空白/DSN及递归JSON/v24扫描；简单逐块扫描/固定overlap没有等价性证明，不采用Oracle通用chunks writer。canonical摘要可分段的数学方向不授权改冻结文件。

本计划只给可审阅的最小路径和失败分支；A4 rehome等价、内存有效性及EPERM实际原因均待未来实证。没有完成任何实施里程碑，不触发AGENTS的提交推送条件。SQL_LOAD_ORDER=N/A。
