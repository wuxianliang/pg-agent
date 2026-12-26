# B1 收尾计划：以真实执行收敛 — 2026-11-23

状态：**执行中；B1 UNVERIFIED / M1 INCOMPLETE**。历史 FULL1 FAILED 原样保留。原规划回合只调查/写文档；用户随后明确授权按本计划执行及压缩不再使用的中间文件。首先执行§9的起始实施包，后续正式启动保持各具名关口；未完成验收不写git、不自动进入FULL。

## 执行进度（协调者维护）

- [x] E1 / P0：已完成现场与具体交接，证据根 `prompt-exports/v25-m1-b1-e1-20261123T100424Z/`。manifest SHA256 `8d462ec16af788021e3f16980c0d7d31c2ce49cfed0a44f70a0044539e41a905`，协调者复核hash通过；原20项NOT_REACHED清单已固定。ROOT旧入口已定位但新CODE successor尚缺绑定；旧PG责任合同允许保留另立尝试，但当前lease/进程正证未获。F01新增阻塞：4份获准退役numeric及4父目录元数据变化，device-only不可表达；交E2原validator实证，不以P0结论替代执行。
- [x] E2 / P1：实测已完成，见 `prompt-exports/v25-m1-b1-e2-20261123T101331Z/P1-ledger-final.md`。F01原validator一次正向拒绝exact_set；两负向命中但无正控资格；capture/check未达。F03真实main正控/path负控/consumer负控等通过，原两处测试构造真失败；F06实际worker/uv为同一解释器。初次ps采样失败子进程终态UNKNOWN，有记录命令均已回收，未知不翻成功；6个新uv cache副本已归档解包6/6复验，df净-4096B。
- [x] E3 / P2：完整静态交接/字段级阻塞包已交 `prompt-exports/v25-m1-b1-e3-p2-20261123T102327Z/`，不是可运行候选。4稿纳入、2替代稿排除；旧c259无COLLECTOR角色/真实双child wait拓扑/新authority字段，AUTH-01..06明确待变更，未旁路。精确空间核查无新获准合规来源，逐批新R/失败保留均UNPROVEN，实际启动BLOCKED。新metadata过程副本已归档解包核验、精确移除，收益0；未动保护集。
- [ ] A窗测试修复：已合并两处实证测试构造修正及单路Oracle review两条覆盖补正；唯一tracked改动test_b1_helper_identity.py，新SHA `636235072b0abe8e8c8215aec73fd135785ba7ae1e441f1f1d09052ffd93e66d`。静态compile/diff-check通过，完整测试启动0/用例0/exit=null（BLOCKED_FREE_FLOOR），一次fresh复验机会未消费。

中间文件政策：仅本次新产生、没有活跃pin/后继consumer且已不再使用的过程副本可压缩；先清单、压缩、实物解包逐项复验，再核源身份/hash、精确移除副本并记录df。原sealed/失败保留/受保护原始证据/活动输入不压缩不改动；不知道是否仍需则保留。不得重复归档已归档文件或扩大到历史全树。各子任务只写自己的证据子目录，归档消费关系交接协调者核对。

单一路线：**低空间验证与完整资格候选准备 → 资源准入及实际资格 → fresh PREFIX → FULL1 → FULL2 → 独立验收与收尾。** 各失败先定位设计/代码/测试/环境，不再以不断追加静态签收替代执行。上次广泛诊断用于定位与排程，正式验收仍用同一最终候选的完整新批次。

执行交接：[本轮实际结果、压缩更正与后续条件](../reviews/v25-m1-b1-closeout-execution-2026-11-23.md)。E3原自引用索引及临时归档陈述已保留并纠正；采用新external-final-index，协调者15/15哈希读回。原始计划下述数字是规划时点，不覆盖本轮更低free及已发生的测试源码变化。

## 1. 已核实基线与证据

- 分支 `v25/m1-b1-closeout-2026-11-15`；worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；HEAD=`9f39dcda53e7a8944279ced86a1204f74e8954c6`。
- 2026-11-23T08:06:33Z，旧冻结清单的2155 tracked及103 active drafts全部重新算hash及核所记metadata，一致；tracked无暂存/未暂存改动，另有1319 untracked。本文等新增文档不是产品修改，但下一候选须实际重枚举source，不把新增文件默认为旧闭包成员或旧封印。
- 同次free=11299332096 B，距18GiB=19327352832 B差8028020736 B。空间测量会变，不作为启动凭据。233 index.lock已释放、当前absent，禁止按旧暂停原文重建锁。
- 原诊断：6633公开差分完整相等+1 RESOURCE.004诊断；A2 224813/A3 762零差异；native19+normalization3；独立PG18原SQL、自检、8组安装链。未覆盖正式Guardian20场景、A3独立锁对、A4完整435/24672wire、正式资格和fresh FULL。
- 276命令不是276合同通过；exit0/零测试/条件早返/reader smoke/not_executed不提升覆盖。
- 外部诊断证据根：`/Users/wxl/Projects/pg-agent-v25-backup-20261122/B1-DIAGNOSTIC-20261123T071012Z/`。报告、原始回执和旧冻结不覆盖。
- 原停止文档仍是历史证据；ROOT286/287没有完整采用。现有286目录含6个src草稿及审计输入，不证明可运行闭包。

本轮核查详见[现状调查](../reviews/v25-m1-b1-closeout-investigation-2026-11-23.md)；Oracle建议及逐项采纳/拒绝/未决详见[裁决核对](../reviews/v25-m1-b1-closeout-plan-oracle-reconciliation-2026-11-23.md)。首轮规划工具标两路Completed，但仅L1全文完整、L2截断；随后最终设计评审两路均全文完整至结束标记，均为Approve with fixes。已逐项落实并在裁决文档追加核对；未重新跑评审或将其当运行通过。

## 2. 推进规则：独立继续，依赖链按原合同停止

以下P0–P6是任务包/证据关口，不各自宣称B1里程碑完成。

1. 协调者为每个包一次固定范围、读集、写集、命令清单、预算与终态；包内可自治执行已授权的独立项，不逐文件请求确认。本文是计划，执行授权与实际lane release另计；已有授权不重复索取。
2. 原runner内保持fail-fast：身份漂移、语义失败、证据poison、资源或清理错误按原语义停当前批。外部排程记录后继续**不共享失效前置**的fresh批次，不改脚本吞异常，不在坏批次中续跑。
3. 每次源码修复必须引用原始失败、有效前置、最小复现和受影响集。设两个明确且不可循环的修复窗口：**A前置修复**（P1及ROOT工具链资格，全部可达项收集后合并一次、fresh受影响集复验一次）；**B实测修复**（A通过后P3新暴露的helper/运行/业务问题，全部可达独立项收集后合并一次、fresh受影响集复验一次）。每窗至多1工作日；无实际缺陷不必使用。ROOT首次集成包在1工作日末固定hash，之后任何改变都计A，不以“尚未封存”无限静态迭代。不得换attempt或根因名称绕过额度。
4. 同窗复验仍失败、需追加修复或须改变合同：提交具体阻塞/设计变更提案和已测证据；独立项继续，依赖项停止。不能把A未解决的问题挪进B重试；A耗尽后ROOT资格仍失败，则其下游未到达，不能假称完成全面PG诊断。B之后新发现的问题也只登记阻塞，不开放第三窗。不要把它包装成“再做一次只读计划”。正式失败不自动重试、不自动FULL2。
5. 同次只允许一个PG owner和一个大scratch批次。共用输入漂移、设备变化、owner/lease不确定、证据无法可靠写入属于相关分支全局阻塞，不能以“独立继续”旁路。
6. 不改旧seal、历史stage validator、expected、typed比较器、RESOURCE角色、原计数/预算/错误语义；不扩大递归栈，不重构身份系统/Guardian，不运行真实provider，不进入B2/B3开发。

统一记录字段：candidate、attempt、test_id、prerequisites、expected合同、actual/退出码、first_failed_boundary、raw pins、cleanup、到达状态、归因和下一动作。到达状态为PASS/FAIL/NOT_REACHED/BLOCKED；归因为设计/代码/测试/环境/未定。**五栏独立：输入身份、运行资格、业务比较、资源清理、独立验收**。一栏通过不自动提升其他栏。

## 3. P0 — 固定本次执行清单与一次设计核查

**目标：** 把上次诊断转换为可执行依赖表，避免重新发明审查链。首次准备约30分钟；设计核查最多4小时，可与P1交错，不能成为小实验的额外全局门。

- 建新私有证据根（0700/0600、O_EXCL、秘密扫描），固定HEAD、source/import/Python closure、103draft及直接外部读集。复用既有归档作为恢复基线；执行前fresh验证必要输入，不再次全量备份28GB。
- 从原 `CONTROLS-SUMMARY.json` 的具体label和对应failure.json产生20项NOT_REACHED清单，写成精确路径/argv/前置/目标reason表，不用“20个测试”笼统计数。
- 前置只读go/no-go各限2小时：①ROOT287引用的原wrapper/authority入口与真实闭包能否定位并表达新collector；否则不继续整包开发，标 `BLOCKED_ROOT_AUTHORITY_CLOSURE`。②既有PG责任/共同lease是否允许保留旧失败实例并建立新owner；未证则只阻塞新PG链，不阻塞P1和无PG控制。不要等到运行前才首次发现这些问题。
- 设计核查表覆盖：输入身份/构建→资格wrapper→helper→prior→A4→reader/release。每条标权威合同、owner、实际到达点、失效传播和原始回执。
- 必查四题：身份前置拒绝是否被误判业务失败；旧stage集合检查是否套错当前候选；producer/consumer错误reason及测试setup是否一致；资源、真实wait、失败保留及清理责任是否被状态文字取代。
- 本轮不解决通用身份跨设备设计、全部历史validator统一、通用日志框架等架构议题。确有权威合同矛盾才列设计阻塞；改善诊断体验的建议进backlog，不强行塞入收尾。

**交付：** 一个执行manifest、一张依赖/适用性/归因表、一个真实覆盖缺口清单；未决每项必须对应具体实验，不新增抽象资格层。

## 4. P1 — 低空间先做三项有限实验

首轮定位总时间盒2小时；仅小体积写入、原有沙箱/授权允许的进程与文件操作，不启动PG、cargo或正式outer。各自原门槛照旧；具名探针所需的入口/授权不成立就标BLOCKED，不以直接调用绕过被拒的资格入口。身份绑定文件是其中较大的元数据对象，不能承诺三项全为KB级；执行manifest先计实际上限及最小free，空间不足只停该项。

| 项目 | 具体动作/接口 | 完成证据与归因 |
|---|---|---|
| F01完整绑定 | 基于历史catalog/transition/epoch/restore推导新六键待审文档，置当前ROOT/prompt-exports顶层；由执行包具名批准path/size/SHA后才消费，CLI三元组格式校验不是授权。先按读集算最大整读对象/总读取/重复次数，再调用原验证器；current只换device，现场只验证 | `external_identity`通过与完整`B1Inputs.capture/check`通过分别给回执。scope必须含transition、8个archive/transitive restore packages、exact tree/readset、uid/gid/xattrs和非device字段；1443旧诊断不足。私有非device/缺包负控不动原件。缺批准、超预算、多epoch或真实漂移只阻塞F01，不扩schema |
| F03 helper测试 | 经批准的实际scratch脚本入口在真正 `sys.modules['__main__'].__dict__` 执行，再触发真实SourceFinder/SourceLoader/capture；不使用ENTRY_BOOTSTRAP的独立namespace冒充main。正向调用真实`observe_main`；scratch不是原helper资格 | 正控后另起同构会话，仅在capture后把仍存在的`__main__.__file__`改成一个不同路径，原`observe_main`应精确拒绝 `b1_helper_final_main_path`。consumer另对`final['main']['main']`变异拒绝 `b1_helper_final_main_source`。另留错loader负控。不得手填main_provenance/伪造loader/注入main_observer后称生产main通过；observe_main通过也不单独证明finish_protocol通过 |
| F06 uv环境 | 固定批准closure，用现有`full_entry_argv(layer='worker')`及具名批准的临时无PG payload观察真实bootstrap后的sys.executable/prefix/orig_argv，再按fixture同样clean_env投影与uv pin做允许的解释器探针；argv差异按各自入口合同判断 | 不以裸Python prefix代替worker。原入口无法合法执行探针则NOT_REACHED，不改bootstrap去放行。`UV_PROJECT_ENVIRONMENT=sys.prefix`已存在；P1只诊断差异，完整AdmittedFixture仍待P3。没有真实分歧不换解释器、不补变量、不改全局配置 |

P1三项均不创建Guardian、不赋予运行资格；只改变输入身份或测试/环境诊断台账。使用的文件/进程探针须在执行包具名许可，任何入口限制仍保留。F01声明层287行合计252387088 B，当前最大整读archive124167145 B（2026-11-23只读枚举）；这不是完整restore readset总量。执行前计算完整读集及每次`read_bytes`峰值，不把少写盘误当低内存。单子进程RSS预算2GiB、墙钟300s、原始输出32MiB、全P1新写入128MiB上限、free不得低于8GiB；首次定位总盒2小时。实际文档/读集超预算即该项BLOCKED，先报告再改范围，不改原验证器为流式以赶过门。只做必要的1次capture+1次check，不反复全包验证；负控优先在正确前置下首个拒绝边界停。

F03真实原helper的main路径若无法在无PG范围合法到达，只证明可达的生产API/scratch控制，将真实helper正向延到P3；不无限尝试模拟。如果证明是测试setup错，只修测试构造，不改生产验证器/错误字符串。现脚本F03之后的failure hook/import-only/RESULT确未执行，不能把49个json算49通过。P1先在隔离进程中用具名原控制函数或可审的私有诊断副本执行可独立尾段，保留源映射/哈希及合成标签；不改仓库脚本吞错，不把拆段结果当原脚本通过。需F03有效前置的段标NOT_REACHED；A修复后还须原脚本整体fresh复验，避免故意把可达尾段问题拖到B。

**输出：** 每项实际通过/失败/未到达边界、原始证据与分类；可行时完整identity capture/check回执；最多一份合并修复清单。原 `SOURCE-FREEZE.json` 的cache9890、catalog extra_files262（其中cache125）、直接外部434为不同集合，不混用。

## 5. P2 — ROOT286/287一次完整集成；空间来源另轨落实

### P2-Q：真实资格候选

首个完整可审包最多1工作日，综合审查一次。此前6个src草稿保持原位；在新forward目录内明确最终bootstrap/runtime版本及每稿采用/替代/排除理由，不把6稿全塞入闭包。

必须一并交付：

- 原资格wrapper/authority的精确入口、读集、argv、writer、所有输出及调用图；接至representation/runtime/CODE collector、H、G、cat、Native。若原合同无法表达，交 `BLOCKED_ROOT_AUTHORITY_CLOSURE` 的具体缺口，不临时发明新authority。
- 真正CODE C取代原zsh C；真实H.stdout→真实cat pipe；C持有两个真实子进程handle并执行两次actual wait；H保留G的Popen/wait4/zombiepermit/ACKGO顺序。unknown不能翻成功，flag不能代替wait。
- Native旧source实际迁入CODE member并在真实调用中替代旧path；不是还读旧文件而免账。七actor、完整真实argv/native身份、原source32、物理source/state64、wholeSTATE8MiB、raw32MiB、局部/全局时限、reader/P3独立域及原预算均保留。差分batch64不能证明物理64闭包。
- collector拓扑/代码/STATE writer交还、实际冷解码读、wholeframe发布/fsync/readback进入source和资源收费；新C不是旧S的自动复用理由。容量拓扑改变按原规则重新证明，不能沿用旧R常量。
- 一套整包正负控制及原始证据计划，包含真正pipe、两次wait、Native迁移、缺成员/超界/错误argv/并发writer等原合同目标。隔离模拟可审结构，但实际资格必须走原wrapper，不以AST/virtualIO或leaf直调替代。

**接受边界：** source可审→实际资格通过→独立集成复核→协调者明确采用，四个状态分别记录。缺完整集成时不继续逐片签收。ROOT工具链首次资格失败之后，至多用§2修复窗A做一次fresh整包复验；仍不通过就交设计/实现阻塞，不开ROOT288式无界续项。

### P2-D：资源来源

一次最多90分钟，只复核现有精确退役清单及明确给定的空间来源/真正异盘。不重扫全树/53待核，不再次“发现”6个已删除对象。原失败/retained/HOLD/执行交付凭据、当前284/285/286输入、源代码、cache、已有保全归档不列默认删除候选。无具体合规来源就交 `EXTERNAL_BLOCKED_DISK`：fresh字节、差额、已有可行收益和外部所需动作，不继续盲扫。

若后续获准迁移/退役：必须逐路径清单→worktree外归档→新目录实物解包hash/数量复验→源身份/hash复核→精确删除→实际df。保全同盘归档不是腾空间；不能保证APFS分配量等于释放量。本计划不新增清理授权，不把protected历史凭据改标普通材料。

P2-D还须按每批Guardian20场景、compile-only、ROOT工具链资格、fixture资格、PREFIX、FULL1、FULL2列出分配峰值、原容量reserve R、失败保留上界与下一批free需求；未知写成未证并禁止相应启动，不能默认0。18GiB仅是单时点门，不能预算成足够连续所有批次；每批后保留实际失败数据再重算。

P1和P2-Q准备可在空间不足时前进；资格实际启动及P3受各自资源门约束。外部磁盘阻塞只阻塞依赖磁盘的链。

## 6. P3 — 资源准入、守卫补测与一次真实资格生命周期

先分清两种执行：**Q-tool是P2新collector/representation工具链的实际资格**（入口为原ROOT287 wrapper/authority，产物为本工具链整包资格及采用结论）；**Q-fixture是P3原helper→PG的fixture资格**（入口为已采用工具链接通的原fixture qualification driver，消费其采用结论和新qid/owner/reserve，产物为该次真实生命周期与最终消费回执）。两者入口/argv/产物pins必须在P0精确清单列明；不能用后者成功倒签前者。Q-tool未采用则Q-fixture及其依赖的PREFIX/FULL阻塞，P1和已有合法无PG控制仍可继续。

Q-tool可在A修复后复验；Q-fixture首次运行使用已冻结的**试验候选**，不是尚未生成的最终候选。全部可达P3独立项收集后才用B修复；按原依赖合同重绑并对受影响工具链/fixture重新取资格，再封最终候选。B复验若失败或揭示新缺陷，只交阻塞，不追加修复轮。依赖：相应输入身份成立、工具链资格包已实际通过并采用、fresh资源符合、合法owner/authority；PG只能由唯一具名owner启动。旧retained目录存在不等于仍有活写者，也不能据此推断责任已交还：只读核既有失败责任和共同lease/owner合同，若不能证明允许新实例共存则新PG BLOCKED；不触碰 `/private/tmp/v25-m0-pg-9vt2qfhf`，不改旧RETURNED状态。

| 范围 | 现有入口/执行要求 | 证据 |
|---|---|---|
| Guardian/owner | 按P0固定的20个原场景，串行fresh目录，单项真实失败后继续无共享失效前置的项 | 每目标case确实到达，期望/actual、first boundary、资源/cleanup。启动门拒绝仍为NOT_REACHED |
| 正式构建链 | 通过原准入wrapper调用 `m1_b1_outer --mode compile-only`，传完整外部binding三元组与批准prepared cache。实际argv先固化，不从规划占位符启动 | 原构建/输入前后、命令数量、approved offline cache、无source漂移及outer终态；只是COMPILED_ONLY |
| helper/fixture资格 | 使用P2已实际通过并采用的工具链接通原fixture资格wrapper、已冻结试验candidate/closure/owner/reserve，真实uv→original server-helper→PG18，核pre-main/live endpoint/post-main及真实helper wait；不直调leaf模拟资格 | 真实生命周期、所有身份join、终态、原始诊断原因与清理债务；reader smoke不是A4 full。有限成功资格只给该作用域，不给FULL PASS |
| F03尾部及剩余轻控制 | 修后原helper identity脚本及此前未执行独立段、按依赖补正负控 | 精确测试ID到达集，零测试/合成/实际imports分开 |

**入口现实限制：** `test_b1_contracts.py` 有pure/prior/a4等worker模式，但outer目前只支持compile-only/full，worker仍require_outer。不得按Oracle列表裸跑其他模式或假造Guardian token。sealed prior/A3锁对、native/mutant由P4真实PREFIX覆盖；完整A4由P5真实FULL覆盖。若需提前独立组件诊断，只用已存在且合同允许的具名控制入口，找不到则留覆盖缺口，不为排程重写outer。独立诊断不消费正式lane；原定义的fixture qualification会消费自己新qid，必须如实计数。

**资源数字按域判断：** 用户阶段目标18GiB=19327352832 B；原外围15358841088 B、Guardian start13GiB=13958643712 B及lane同设备/fresh F−R均须在原测点成立。运行中free>=8GiB；原outer/process已有scratch **<5.5GiB** 提前拒绝，合同maximum6GiB；不得把6GiB解释为可越过5.5GiB guard。owned/inner sampled RSS各4GiB，E11 worker lifetime ru_maxrss也4GiB但度量/采样域不同。原0.5s采样、输出32MiB、tree_entries与原timeout保持。当前outer compile_only墙钟7200s、full14400s、单命令通常240s；wrapper更窄时取其原限制。18GiB不是未来每批充分保证，完成一批后重算下一批F−R及失败保留。

诊断资产5.5GiB“末测低于预算”不证明诊断runner已自动监控；优先复用实际formal守卫，不为正式链另造通用runner。外层排程只收集真实退出和独立项，不能补造poisoned/缺失结果。

## 7. P4/P5 — 锁定最终候选后逐批正式执行

P1/P2问题归入修复窗A；A实际通过后P3新暴露的问题归入窗B，各自最多一次合并修复和一次fresh受影响集复验（每窗最多1工作日，不保证缺陷能在盒内解决）。若源码/测试/launcher改变，精确重算source/import/Python/external以及受影响七域/reader/schema/资源/发行pins；旧pin和失败目录只读保留。正式封存后不热补。

“同一最终候选”是按原release合同核对source aggregate、Python/外部输入、tool/cache/build profile等跨批不变量；不是要求三个fresh batch的`candidate_key(builder)`字符串相同。该key还含driver path/记录，各批分别真实编译并使用本批key完成assertion/seal/resolution等join。P0先定位最终reader的跨批比较规则、批内运行键和允许变化字段；不能自造去路径归一化或复用二进制来凑同键，原合同无法表达则正式释放BLOCKED。只有完整资格、容量、package和实际reader/release合同能消费同一最终候选时，签发该候选；不照搬r17的750/46等历史计数。以下为原正式合同检查清单；新lane实际reader应逐项复核，禁止用计划中的数字替代原回执：

| 关口 | 实际内容与完成判据 | 后继 |
|---|---|---|
| **P4 fresh PREFIX** | 原approved prefix lane；23 compile prefix/278命令；B1 cases/native/mutant及sealed prior、A2 224813/A3 762与原锁对/regen/drift/host控制；source/closure/输入前后、完整Guardian、清理与RETURNED_UNUSED。原diagnostic-stop exit2及 `b1_a2_memory_prefix_stop`仅为此prefix合同预期，不是FULL通过；不得启动A4/PG | 本批独立+root接受，fresh资源复核、具名FULL1 release |
| **P5a FULL1** | 新正式lane，完整284命令（278+6 late joins）、6634请求（6633公开+1指定诊断角色）、607义务/6679断言/6692物理receipts、六resolution、原30/3/6等native/控制义务；sealed prior/A4、435 DB/clock、24672 numeric wire、27detector、真实fixture消费与资源/清理全部合取 | `FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE`或exit0仍不是独立验收；本批独立+root接受后才考虑FULL2 |
| **P5b FULL2** | 同一最终候选、不同fresh完整lane，重做原全部义务及独立资源/清理；不重用失败run、编译产物或partial回执填通过 | 两批完整独立+root结论及原release合同全部满足才进入B1收尾 |

PREFIX、FULL1、FULL2各须具名单独启动决定，FULL2须在FULL1独立加root接受之后；包内已授权例行检查不重复索取许可，也不新增逐文件审批。当前规划不推导任何启动权。FULL1失败不自动消耗FULL2；源改动后旧成功是否可复用必须按原candidate合同判定，不把不同候选两批拼成双fresh成功。

## 8. P6 — 独立验收、工件与提交边界

- 一个closeout汇总索引引用原始证据，不替代原receipt：冻结/差异、完整binding、F03/F06归因、ROOT整包及实际采用、资源/owner/cleanup、PREFIX/FULL1/FULL2各自verdict、尚未解决的设计backlog和所有历史失败入口。
- 独立复核人与实施方职责分离，按原合同审真正的原始读集/actual exit/同候选joins；协调者root决定仍单独保留。没有独立证据或未获对应角色授权时不能自签。
- 更新v25 README当前顶部状态、对应conformance matrix、deviation ledger、原计划进度及具名收尾工件。只因实证修复新增SQL时才按适用loader更新顺序；不机械改无关v8文件。
- **B1完成**必须原合同全部真通过；**M1 COMPLETE**还要核整个M1矩阵及其余stage，不从B1单项直接推出；B3资格仍不由此授予。
- 本次规划只新增文档，不暂存、commit/push。未来里程碑测试全绿且收尾完成后，按AGENTS及届时明确分支策略逐路径提交；当前分支与仓库默认main推送规则冲突须在那一执行包明确，不切换main、不把旧WIP当完成提交、不自动push当前未验收内容。

## 9. 首个实施包及退出条件

建议下一轮只授权一个可审阅的起始实施包：**P0 + P1 + P2完整资格候选准备 + 一次90分钟精确空间核查**。同时预先固定P3后续清单，减少下一次等待；本包不启动PG/PREFIX/FULL，不删除/迁移protected材料，不写git。

必须交付：完整binding成功或具体字段阻塞；F03 producer/consumer目标分离及实际到达证据；F06真实解释器差异；可审的ROOT整包或精确缺口；fresh空间与可行来源；一份合并修复及后续运行清单。每个时间盒到即交实际结果、待测项及已能固定的下一条精确命令；若authority/argv尚不能确定，交字段级缺口，不伪造可执行命令。不得只交新一轮抽象设计草案。

**整条收尾成功终态：** 同一最终候选、资格/空间/owner真实满足、fresh PREFIX及双fresh FULL原门全绿、独立与root验收完整、收尾矩阵更新。否则保留B1 UNVERIFIED/M1 INCOMPLETE并标明具体阻塞；能继续的独立实验仍完成，不能靠降低验收门或增加静态签字宣告收尾。

## 清理续行：扩大停用构建产物与对话导出盘点

用户已进一步授权定向探测并压缩B1停用构建/测试中间文件，随后提出扩大到旧无用对话历史。原限制中仅查旧小清单的范围已扩展；原始失败/执行证据、当前exact-tree/source/cache及retained PG仍保护。应用持久session删除受工具human/admin-only约束，先只读给容量/用户可操作候选。

- [x] 首轮实际盘点29入口/338普通叶，13批清单：`prompt-exports/v25-m1-b1-retirement-inventory-20261123T110114Z/`。
- [x] 首批338/338实物解包复验后已精确退役，13包34519496 B持久保留；终态索引83/83由协调者再算hash一致。最终读回free7400325120 B，卷级观测净增1153191936 B；不足8GiB及18GiB，不启动测试。回执：`prompt-exports/v25-m1-b1-retirement-execution-20261123T111023Z-9ok29c5w/FINAL-INDEX.json`。
- [x] 第二轮已处理大型派生输入及同卷外部诊断复制目标/cache：12,952路径归档、实物复验后精确删除，17包持久保留；卷级观测净增2,073,251,840 B。`prompt-exports/v25-m1-b1-retirement-round2-20261123T112713Z-hoj1tkc7/FINAL-INDEX.json` 的133项由协调者再次核合；旧EVIDENCE-INDEX的104个原位requests校验已退休，恢复见RESTORE-MAP.tsv。
- [x] 第三轮具名淘汰31个已流式核成员且无当前消费者的纯编译旧包，共1,032,126,464分配字节；其余混合/源/原始凭据包保留。`prompt-exports/v25-m1-b1-build-archive-retirement-20261123T114253748118Z/FINAL-INDEX.json` 的16项协调者核合。旧编译包及member恢复能力明确退休，不伪称仍可还原。
- [ ] 扩查主checkout `/Users/wxl/Projects/pg-agent/prompt-exports` 约20.4GiB的停用build/成功测试副本；核当前绝对读集，不碰main源码、解释器、数据库、原始失败证据。
- [x] 27份已确认无消费者的普通旧Oracle导出纳入第二轮归档并移除。应用存储仅只读计量，真实session/SQLite仍保留；工具human/admin-only删除限制不能经shell绕过。
- [x] 达到A窗8GiB+128MiB预留后，原完整脚本唯一一次fresh复验已实际退出0；59/59用例由RESULT、stdout及具名收据核合，main pin/path/no-__file__及独立尾段均到达。运行证据 `prompt-exports/v25-m1-b1-a-fresh-ZsTrfzjV/`；仅 `PASS_R1_R3_PROTOCOL_CONTROLS_NOT_LIFECYCLE`，不赋予真实helper/B1资格。
