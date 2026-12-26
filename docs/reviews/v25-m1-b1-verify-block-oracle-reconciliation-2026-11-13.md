# B1 verify 窗口新阻断：Oracle reconciliation

**Oracle reconciliation**：两路均 completed，无缺失 lane。L1 `claude-opus-5-5` / `new-chat-921CAF`；L2 `gpt-6.1-sol-xhigh` / `new-chat-oracle-2-E01A46`；group `DA1384E3-DD76-48CF-9BBA-A0337E849594`。已读完整两路输出至 End of Oracle group。两路同意当前停止，推荐修订路线存在实质分歧，以下逐项处理，不以多数或模型身份代替证据。

完整 export：`prompt-exports/oracle-plan-2026-11-13-224731-new-chat-921caf-9f39.md`，26929 B / SHA256 `dad309b1be705caaa5bbef1a07cd2b42f23db19d891c83c507c6e623efb3516d`。首次调用在 provider 前因自动加入 ignored 私有文件的 selection 解析失败而 abort；重置为8个可读源码/权威文档后仅重试一次成功。失败 export 保留，不算技术裁决。

## 已核新事实与权限

用户要求遇到新实际阻断由 Oracle 裁决。此授权允许技术调查、路线选择和具体修订提案；不替代 frozen/生命周期/预算/Q/验收及单次机会合同的新用户决定。

worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` / `v25/m0-baseline` / HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。根 tracked 四项既有改动保留；本轮未修改实现、未启动producer/控制/PG/provider或Git写。

E1 = `prompt-exports/v25-m1-b1-finite-resource-diagnostic-20261113-01/` 的 `DIAGNOSTIC-SUMMARY.md`、`DIAGNOSTIC-EXECUTION-RECEIPT.json`、`full-spill-diagnostic-attempt-01/terminal.json`。root本轮读取这些真实工件；上轮313原始文件核验结论继承，不声称Oracle或本轮再次全量核验。

- invocations1 / retries0 / started_full_children1 / sole_attempt_consumed=true；producer -9/raw9，recorder1。
- resource FAIL / finite_owned_rss_limit：sampled owned2183168000 >2147483648 B；native maxrss2384232448 B，分开口径。
- monitor PASS/290samples/errors[]；cleanup GONE/0.043782084s<5s，direct child reap、两known identities ABSENT、fresh non-NULL group EMPTY及killpg0 ESRCH、errors[]。
- 事件0..3，末03-verify-enter，无verify-return；缺完整spill/restore/result/count/size/SHA/types/captures成功证据。
- source750/aggregate `2b06941289baf37a8c1ccda1054e28b2516639967cc237f959556d8dc7597557`，754execution pins末核匹配；这些不是完整有限控制PASS。

E2 = 当前 `full_spill`501–554、`_b1_prior_glue`425+、冻结 `verify_a2_inputs`29–34、A2 prepare591+与common canonical86+；root已直接读相关原语句。E3 = 原closeout §3–§9、R/F对账与RESOURCE-DECISION。E4 = 原691清单实际包含 common.py / m1_a2_contracts.py / test_m1_a3_journal.py，排除两Rust后均属689；root使用精确路径核命中。E5 = 下游只读别名/消费者及事件采样报告，详见提案附件；不是动态heap证明。

## 完整实质主张 inventory

每项仅一个 disposition。accepted指事实或技术规格可接受，不代表获得实施/执行权限；rejected可表示不选为本轮推荐路线，不声称理论不可能。

| ID | 来源 | 主张 | 核证/决定 | disposition |
|---|---|---|---|---|
| V01 | L1 O01；L2 A01 | 本次有限控制真实资源FAIL、非生产门 | E1 actual -9/1、owned越限；未取得功能结果，不写成已证比较器功能FAIL | accepted |
| V02 | L1 O02；L2 A02 | 原FAIL/缺失不补写；本次monitor/cleanup不洗历史 | E1和E3；缺事件保持缺失，不伪造return | accepted |
| V03 | L1 O01/O07；L2 A03 | prepare已返回，进入verify未返回，未到P type/spill | E1最后事件及E2直序；只对本次链成立 | accepted |
| V04 | L1 O07；L2 A04 | 精确分配/原因UNKNOWN，不归因canonical或断言P/Q不可行 | E1无内部事件/heap；阶段不等于因果 | accepted |
| V05 | L1 O03 | verify仅访问cases.expected与两个文件 | E2原五语句；不能据此断言无所有运行时别名 | accepted |
| V06 | L1 O04；L2分析 | W1无live requests/coverage消费者，W4从pin恢复 | E2原函数签名/实参和restores；E5另核helper | accepted |
| V07 | L1 O05；L2 A06 | 当前合同内没有已证合法P/test修复，停止完整执行 | E3验证后释放及exact inverse约束；修改未到的helper无依据 | accepted |
| V08 | L1 O06；L2 A06/B04 | 机会耗尽，没有新full/prefix/Q入口 | E1及E3，新增权必须单列申请 | accepted |
| V09 | L1 O08 | 早释放RSS效果/allocator/隐藏alias仍未知 | E2静态数据流不证明RSS或OS归还；E5不得越界 | accepted |
| V10 | L1 O09 | 推荐A-W1R，仅移动两赋值、expected保持、同步test | E2无live读取者；保持689与冻结声明，比VFI少一个冻结例外及其传递风险；作为待批准提案 | accepted |
| V11 | L2路线表/B01 | 推荐VFI优先于窗口修订 | 不选：需改689文件，扩散file_identity调用点及冻结/声明消费链；A-W1R可先以窄窗口例外审议，无资源成功保证 | rejected |
| V12 | L1 O10 | 不选冻结verifier流式改造为最小方案，替代verifier不合法 | E3/E4；流式改造可另作新scope，不默许替身/monkeypatch | accepted |
| V13 | L2 B01 | VFI若实施需明确冻结例外；保留producer/oracle/comparator/固定值/顺序/reason/receipt/重复读/W1预算 | E3/E4；合法申请应遵守，但本轮不实施VFI | accepted |
| V14 | L2 B02 file | file_identity建议同fd≤1MiB循环处理短读至EOF，不用stat/缓存/删重复读取 | 技术替代规格保留为未选路线；同签名不等于全部异常/IO语义已证等价，须另控 | accepted |
| V15 | L2 B02 callers | file_identity影响verify、python_holder_pair、main response/output身份 | 当前test_m1_a3_journal.py调用点，增加VFI范围风险，不能只核verify | accepted |
| V16 | L2 B02 digest | 新流式digest需同encoder/UTF8、无整份拼接、无B1反依赖；exact类型快路/旧式回退、取消资源异常不重试 | 作为另案设计候选保留；不能声称已验证全域等价；本轮不实施 | accepted |
| V17 | L2 B02 risk | streaming仍有排序/递归/大scalar成本，不保证2GiB | 与canonical/encoder语义一致，非资源资格 | accepted |
| V18 | L2 B03 | 原691保留，VFI须688不变+封闭inverse+真实新pin；不能伪称689不变 | E4；任何新scope必须如实记录，不改原清单 | accepted |
| V19 | L2 B03 | 先核source_controls及old_validators_changed=False定义；若冲突需扩大准确申请，不能用补充receipt抵销 | E2 run_prior字节固定及E3；此为未选VFI待解成本，不自行改三函数/R4 | accepted |
| V20 | L1 O11；L2路线 | 不重复同条件/更细full诊断 | E3次数已耗尽，新增信息不等于执行权 | accepted |
| V21 | L1 O12；L2 B01 | 不涨预算/提前Q/跳完整控制 | E3及用户范围，未提出此类申请 | accepted |
| V22 | L1 O13/O18；L2 B01/次序 | 修订窗口或冻结均需用户新决定，先具体提案再动源码 | E3 R41/F23及writer失败根保留义务；本轮只文档 | accepted |
| V23 | L1 O14 W1R1–4 | pin+读取分析、双W1序列、小协作者、故障保留expected/poison等控制 | E2/E3；将pin-captures/finite专有操作差异具名，不能宽泛AST忽略 | accepted |
| V24 | L1 O14 重跑 | 重跑受影响lifetime/A3/glue/T06/phase controls，保留原义务 | 新源码/新inverse，旧结果不可rebase；不执行昂贵原R4 | accepted |
| V25 | L1 O14 不重跑 | 不变recorder可按原pins与控制域复用 | 仍须新recipe及admission绑定实际设施；不声称当前重跑 | accepted |
| V26 | L2 B04 controls | VFI另案需digest差分/短读EOF/错误/顺序reason/schema/inverse控制、私有namespace不改globals | 合理但本轮不实施；不能用其替代W1R控制 | accepted |
| V27 | L1 O15；L2 B04 | 新source/closure/frozen核验/三函数/B1Inputs/R4/recipe/admission，旧证据不rebase | E3；external沿用批准binding，全部新资格实际运行后才有结论 | accepted |
| V28 | L1 O16；L2 B04 | 建议最多一次新full，启动即耗尽、任何失败停止，PASS仅finite | 明列待用户批准；不暗授次数，不解锁prefix | accepted |
| V29 | L1 O17时序 | 4events和290samples只读对齐，先核同monotonic域，不作瞬时RSS/因果 | E5报告及root sample0285 spot-check；附件仅列区间数字 | accepted |
| V30 | L1 O17别名 | 检查bind_required/prepare是否留模块缓存或alias；发现则不能承诺释放 | E5静态检查，不声称动态堆完全无根 | accepted |
| V31 | L1 O17/O18；L2次序1–2 | 可写具体条文/控制/资格申请及静态reader/schema/reserve草稿，不启动producer | 当前只做裁决与提案；未额外扩散静态包工作 | accepted |
| V32 | L1 O19 | 再次资源FAIL后只剩冻结或预算scope | 未有穷尽替代路线证明；可写失败停止并另作具名决策，不能预断仅两种方案 | rejected |
| V33 | L1 O20；L2停止表 | finite=false / DP2 BLOCKED / I3 LOCKED / Q=false / reserve UNKNOWN | E1/E3，维持原门 | accepted |
| V34 | L1 §2.1 | verify区间内所有活对象均为producer输出 | 过强：模块/测试/解释器亦有活对象；只能说未发现可在现有合同合法移除的业务根 | rejected |
| V35 | L1 §4.2 | 两赋值移动后计数/manifest schema不变，19event不变 | 计数不变但事件11/12语义变成expected释放；提案要求新source/version说明及读者精确映射，不能隐去早释放 | accepted |
| V36 | L1 §4.1/inverse | 同时逆移两赋值与phase去插入，恢复1986 B原函数 | root实算基准SHA b5ea3210fc1b40660752d4aafac9db7b7f287bea3f0d43a1bddb2096e26e9e7d；新inverse尚待实现/验证 | accepted |
| V37 | L2迁移/风险 | VFI无业务schema迁移，受冻结检查/资源不确定性阻止冒进；保留旧记录 | 有关原则保留；不采纳指定VFI文件作为本轮唯一申请路径 | accepted |

## Root 选择与交付

选择 **A-W1R 作为申请方案**，不是批准实施。原因是原verify及其消费者不用live requests/coverage，窗口移动可限制在原允许三源码/test路径，保持全部冻结验证器和声明；相反VFI需要冻结例外与运行时消费链改造，其全域流式等价尚待证明。两者RSS效果均UNKNOWN，不因对冻结面的保守性而声称A-W1R一定成功。

具体条文、三路径原pins、控制规格、资格重建、一次新full申请与失败停止边界已写 `docs/reviews/v25-m1-b1-w1-release-amendment-proposal-2026-11-13.md`，状态READY_FOR_USER_DECISION / NOT AUTHORIZED。两项只读调查已完成并补入附件，现提交用户决定。若不批准，保持当前源码和全部锁；不以Oracle推荐充当用户批准。

只读子agent报告另有三项不采纳：其“三函数”推断错误，实际固定为run_prior/run_a4/_request_bytes_equal，原计划与CANDIDATE-BOUNDARIES已明列；移动赋值不要求重排19事件；不得重铸before-image。root已读phase-controls完整114行及bind_required185–196，明确改为新私有控制精确逆移赋值后仍恢复原bytes。另将“唯一强引用”和“verify主分配”改为静态未见其他持久根及具体原因UNKNOWN；不采纳没有堆证据的推断。

时序调查两端sample只能界定前后观测，不保证事件瞬间RSS在两读数之间；root spot-check sample0285并与terminal峰核对，不写入代理报告中未经支持的瞬时界/因果结论。

原计划及已封存收据不改；本轮文档不是新Git milestone，B1未release/M1未完成，不提交或推送。
