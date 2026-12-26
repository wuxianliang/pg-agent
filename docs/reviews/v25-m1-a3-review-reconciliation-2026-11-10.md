# v25 M1 A3 新增实现审查对账（2026-11-10）

**Oracle reconciliation**：两条 lane 均 Completed，无缺失 lane：L1 `claude-opus-5-5`（chat `new-chat-683682`）、L2 `gpt-6.1-sol-xhigh`（chat `new-chat-oracle-2-1587BB`）。group `8C98F84F-EADC-4617-B34C-EA6728A64980`。这是 A3 唯一一次有界新增 scope review，不重复 P0/A1/A2；下述 accepted 表示采纳要求或已核事实，**不表示修复／验收已通过。A3 INCOMPLETE，M1 INCOMPLETE。**

审查候选672文件，aggregate `79f56665beca032d9690dc976d733ca19c81042b70560da1df75baecd3249a13`；协调者在 review-01 实际核 source/Python before=after，与 candidate-06 输入对象相同。完整源码／共享上下文／规范／fixture摘要已私有冻结于 `prompt-exports/v25-m1-a3-coordinator-20261110-01/review-01/frozen-inputs`；Git snapshot `2026-11-10/1008`。完整双lane原文 `review-01/oracle-export.md`，19,506 bytes，SHA256 `4db70326ea1e805e7c0b93c242f237046216b28a6da75018ed612e09418ba939`。新增 packet 的 focused 版本省略已验收A2依赖图重复正文，完整原profile仍在冻结包，未从身份或构建校验中省略。

review请求时 candidate-06 尚在执行。其后协调者实际读取 result、final-build-identity、两份 mismatch 与锁helper结果：完整入口报告 exit0／PASS_A3_JOURNAL、367 journal＋224813 A2、32内部命令达到预期，三项锁路径完成；这些尚非协调者终验。candidate-05 的 FAIL/a3_handoff_python_read 原样保留。后续修复须新身份全量重跑，不能拼接06与新候选的PASS。

## 全部实质主张

| ID | 来源 | 核证与处置 | disposition | 状态 |
|---|---|---|---|---|
| R01 host闭集负控和真实来源 | L1 P1-1 | 当前HOST负控主要只加extra，缺required／交叉变体可能假绿。补缺required、未知／缺kind、非model seed/appended、no_io=false、settlement冲突混形；以真实原worker/helper或既有实际导出产生payload，经过产品host append与Python原bytes比较；破坏required检查须被检出 | accepted | OPEN |
| R01b `_base_payload`可能丢None | L1 P1-1条件推测 | 协调者实读worker.py:1097–1100：直接payload.update(extra)，保留None。不存在已证的None丢失实现缺陷；真实来源测试仍归R01 | rejected | 已排除假设 |
| R01c 两个真实terminal变体缺失 | R01后续来源审计；协调者独立实跑 | 原worker.py:413–416的conflict/reason/database_status，以及:580–582、871–874的conflict/reason均无outcome。协调者实际06冻结driver（SHA `c144650e5ea63e037033468308dab9e7b01805f7e9d75b018bd5c033a9cfbdd1`）两项拒绝journal_host_payload，而原Python成功持久写入；OSguard／owned30s／exit0／group_gone，原bytes与binary稳定。证据review-01/host-repros-01；按既有专属闭集修复，不放宽全部conflict | accepted | OPEN，实际产品缺陷已确认 |
| R02 has复制完整记录 | L1 P1-2 | 当前has调用last后cloned确有无用深拷贝；改为索引上any，保持行为 | accepted | OPEN |
| R02b 强制Arc／借用替换所有快照API | L1 P1-2 | 原建议明确不阻断A3；当前拥有式clone保证记录／arena隔离且无可变引用。无性能硬阈值或实际资源失败证明，暂不改全部API或引入C2重构；复制成本记录为限制 | rejected | 非A3新增硬门槛 |
| R03 进程退出后的flock探测不足 | L1 P2-1 | 现有Python后验探锁在Rust进程退出后，不能单独证明close即时释放；保留已有同进程fd计数，另在driver每个成功／失败路径仍存活时用独立fd实测非阻塞锁可重取 | accepted | OPEN |
| R03b poison字节／元数据观察 | L1 P2-1 | trace计数只见包装路径；补poison探测前后原文件size／mtime／bytes身份，结合源码所有业务IO包装和trace，不能把元数据不变单独冒称零read系统调用证明 | accepted | OPEN |
| R04 fixture再生成不确定／顺序不一致 | L1 P2-2；L2 P2-5 | 协调者在固定当前源码下以hash seeds0/1实际生成367项，ID相同而source集合SHA不同；生成器COMPAT排序也未和现有fixture一致。冻结显式事件顺序、完整case顺序，保持既有case输入，两个独立hash seed生成物须逐项等于批准fixture；不改P0/V5原bytes | accepted | OPEN |
| R05 父目录创建竞争 | L1 P2-3；L2 P1-1 | Python mkdir(exist_ok=True)，Rust create遇AlreadyExists直接journal_io。接收AlreadyExists后继续现有is_dir／权限校验及flock；真实受控交错覆盖私有目录竞争及弱权限目录仍拒绝 | accepted | OPEN |
| R06 EINTR必须自动重试 | L1 P2-4 | Python部分OS接口确有PEP475重试；计划明确新写任一步发生错误／不确定即poison，现实现保守fail-closed，未产生数据接受集差异。此项不作为A3必须修复或新增无限retry；不得用该处置豁免任何实际必需case失败，不增第七delta | rejected | 保守基础设施失败策略保留 |
| R07 预IO数据拒绝也poison | L1 P2-5 | 计划“任一步发生错误”支持且当前负控明确；这是有意的新writer停止规则。C2不能捕获坏payload后继续该writer；不修改历史reader或旧Python | accepted | 已确认策略；后续交接 |
| R08 detector依赖意外ValueError | L1 P2-6 | ops.index缺项抛ValueError，detector将其视通过；应明确检查必需操作／顺序，使用稳定ContractError reason；detector只接受指定reason，不靠宽泛异常充数 | accepted | OPEN |
| R09 response持续身份 | L1 P2-7 | response仅末点hash，比较后可漂移；verify_stage后立即绑定两份response，最终seal／结果前再核，增加私有漂移负控，包含真实A2响应 | accepted | OPEN |
| R10 unsupported fault组合 | L1 P2-8 | Probe目前接受无效op/action但可标injected；新增明确合法操作／action／occurrence验证及反例，拒绝没有实际作用的注入配置 | accepted | OPEN |
| R11 多块load读和第二read故障 | L1 P2-9a | 当前冻结source未覆盖>64KiB，添加真实多块合法记录和第二次read故障；核原文件／打开失败／同进程fd锁释放，不能返回可用writer | accepted | OPEN |
| R12 全event has／last | L1 P2-9b | 当前主要查询dispatch_finished；补全部六event实际索引／last／has差分，保持每项原记录顺序 | accepted | OPEN |
| R13 追加故障尾部精确bytes | L1 P2-9c | 当前若干故障仅检长度和LF；以原Python成功append产生的预期line核完整行或前7字节，不接受任意同长内容 | accepted | OPEN |
| R14 inherited verify_a2入口 | L1 P2-10a | CLI无该绕过，但A3Build仍可误调继承verify_a2；显式拒绝并加closure control，不改A2原API | accepted | OPEN |
| R15 为消除复制重构A1/A2共享build | L1 P2-10b | 当前重复不等于合同缺陷；A2已冻结，不为DRY扩大共享hook修改／重审范围。保留A3新closure和明确入口 | rejected | 不扩scope |
| R16 seeds参数未消费即漏seed | L1 P2-10c | 该CLI只允许0,1,25这一固定取值；实际prepare_a2总执行被冻结完整集合，224813的request/case/expected/response均精确SHA绑定，无seed选择分支可漏项。可明确固定profile说明，不以此主张当前少执行seed | rejected | 固定三seed语义保留 |
| R17 锁helper稳定错误 | L1 P2-11a | 子脚本异常最终只有a1_command_failed标签；补稳定非敏感reason和失败结果、保留真实argv／stderr／exit及有限清理，不能掩盖异常 | accepted | OPEN |
| R18 clean_env签名待确认 | L1 P2-11b | 协调者已读common.py:156，base默认None，clean_env()合法；原实现会剥离PG/provider前缀。不改common | accepted | 已核，无代码修复 |
| R19 append注入到达性 | L2 P1-2 | 协调者实际把06的FAULT:append-write目标trace删掉，以及partial-error第二write trace删掉，原check两者仍接受。要求精确operation／occurrence／action对应的injected/performed/return_observed/success、第二write确已失败及失败后无后续业务操作；删／改目标观测负控须拒绝 | accepted | OPEN |
| R20 Rust-holder字节未变断言 | L2 P1-3 | contender收集bytes_unchanged但PASS谓词未要求true。将其作为必需断言；真实输出false或已知有效digest／空白改动也必须被负控检测 | accepted | OPEN |
| R21 已知nested sandbox | L1 Known；L2 P1-4 | 保留单次实际guard及Rust子进程继承／profile-command关联、owned期限／清理。06原始结果实际exit0，并非已观测的嵌套拒绝，不能伪造该失败；修复去除已知平台风险，旧network_guard不变 | accepted | OPEN |

## 已核正向观察与审查边界

| ID | 来源 | 核证／含义 | disposition | 状态 |
|---|---|---|---|---|
| P01 reader次序和历史域 | L1 checked；L2 summary | 对照原journal.py与新validate/load，strict UTF8、首错次序、optional claim、重复key、非finite、代理项、v/seq数值相等、CR/LF及尾修剪结构相符；仍须完整最终候选实际差分 | accepted | 静态观察，不替代终验 |
| P02 恢复顺序与索引 | L1 checked；L2 summary | 三查询排除集合／首出现去重一致，effect/run索引未重排原记录；原Record不可变，PythonView借用只读 | accepted | 仍须R12及全case |
| P03 锁和创建分支 | L1 checked；L2 summary | fchmod→同fd flock→fstat/read，只有WOULDBLOCK映射Locked；created在裁尾前取值，锁拒绝零业务执行 | accepted | R03/R05另补 |
| P04 durable和poison | L1 checked；L2 summary | 写循环→fsync→原bytes读回→insert，零写拒绝，错误poison，有界幂等close；模拟close报告不冒称OS返回，Zero不冒称实际write | accepted | R03/R09/R19另补 |
| P05 Unicode秘密扫描 | L1 checked | 相关Unicode lower／长s／空白分支与旧scanner对应；历史域不扫描，gate-only旧payload域和产品全扫描明确区分 | accepted | 固定假值负控仍须终验 |
| P06 harness已有保护 | L1 checked；L2 summary | prepare实际重读原Python、A2全语料SHA、Rust写后Python读取、fd计数、exact workspace尾闭包／旧validator保持，均有实际代码路径 | accepted | 不冲销新增缺口 |
| P07 静态review限制 | 两lane limits | 两lane未运行命令，未展开61MB fixture正文；附件涵盖其摘要、生成器、原输入合同和完整新实现，A2 codec仅上下文。不能据approve/request-changes标题投票得PASS | accepted | 独立fresh执行待 |
| P08 review时点与当前候选 | 两lane limits；协调者后验 | 05失败必须保留，06后来实际PASS但存在本表待修项；最终结论必须来自修复后同一新候选的完整执行，不拼接旧结果 | accepted | A3/M1仍INCOMPLETE |

全部实质主张已有accepted或rejected，无unresolved。协调者独立反例证据 `review-01/repros-01/result.json`：两项缺故障trace仍被接受、两个hash seed实际source集合不同；这是确认审查缺口，非产品PASS。原两个seed命令exit0、OSdeny-network、owned30s、group_gone，source/Python稳定。

后续由同一A3 pair合并accepted项、已知guard修复，在新候选中保留原输入并全量运行；协调者再独立fresh构建／差分／日志和身份审计。无第二次一般Oracle review，无阶段commit。P0/A1/A2历史证据／旧规范／v24/v5/六delta不改，live仅编译、无PGfixture／真实provider。SQL_LOAD_ORDER=N/A。
