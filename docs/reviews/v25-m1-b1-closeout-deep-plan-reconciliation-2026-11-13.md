**Oracle reconciliation** — 两路均 completed：L1 `claude-opus-5-5` / `new-chat-D5D64E`；L2 `gpt-6.1-sol-xhigh` / `new-chat-oracle-2-D40CCC`。无失败、缺失或截断 lane；已读两路全文至 end-of-group marker。本稿按源码裁决全部实质主张，包括单lane建议与分歧，不按模型或篇幅排序。

# v25 M1 B1 收尾 DEEP PLAN：评审对账

2026-11-13。**计划交付完成；P_UNIMPLEMENTED / B1 UNVERIFIED / M1 INCOMPLETE。** 本轮只读核验、编写计划和本对账；未改产品源码/测试，未运行controls/build/prefix/FULL/PG/provider、未归档、未暂存/提交/推送。下文“accepted”表示计划规格采纳，不表示运行验收。

## 1. 本次评审输入与结论

- 新计划：`docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md`。
- 原技术路线：`docs/plans/v25-m1-b1-joint-repair-r3-2026-11-13.md` §9；此前两Blocker/五Major已采纳，本轮不重跑旧review。
- 本次Oracle group：`23DA38BA-7438-452F-8B5D-C76C1ECEB107`，一次有界review调用，用户选择Oracle裁决模式。
- 原始导出（忽略于Git）：`prompt-exports/oracle-review-2026-11-13-180127-new-chat-d5d64e-f2b1.md`，16190 B / SHA256 `d79ba37ad83306b4ed3034214fa25f210d1c9658b0a4e853f3a86c600cbe0685`。工具显示canonical主checkout前缀，但本轮已核该文件实际位于绑定worktree，未改main。
- Oracle评审的是初稿311行；最终319行 / 40667 B / SHA256 `5f9646b79ec368fa1ed93b0021a799f212d0c1164c1aef5df914bdbcd526d401`。最终修订由协调者按本表落地，未声称Oracle再次review最终字节。

L1为“Approve with fixes”，提出四个P1和三个P2；L2为“No findings”，六个接缝均接受。协调者结论：**保留r3的P/Q路线，采纳可操作性细化，否定未核源码的R4死锁假设和放宽Q触发的白名单推断。修订后的计划可用于后续P实施，无需追加一般设计/Oracle轮。** 运行资源、controls和完整资格仍未执行，全部保持未知。

## 2. 独立源码核对

| 证据 | 本轮核验与用途 |
|---|---|
| `CURRENT-A4-SOURCE-691.json` | 原691清单中不含旧prior-glue test；排除canonical/lib两项的689当前逐项size/SHA全等。纠正checkpoint把旧test称为冻结项的错误 |
| `finalized/prefix-03/CURRENT-SOURCE.json` | 749项当前size/SHA逐个匹配，含旧test；记录aggregate `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631`。不冒称已重新展开manifest检测新增/删除 |
| `test_b1_prior_glue_controls.py` | `static_controls`固定approved inverse；`isolated`只克隆所给function的globals；`ObservedStore`原只暴露path/write；原8dynamic、block/EOF和原A2比较器义务均可见 |
| `finalized/prefix-03/R4-REBIND.py` | 4413 B / SHA `0b8ed7fa9f1f8cb2bc8f714e07521d7754f3526298c6d66039de3ab55b8b2f81`；仅提取run_prior/run_a4，inverse只对run_a4的source_controls批准语句。无glue inverse；未执行脚本 |
| `m1_b1_suite.py::candidate_key` | 显式hash source/python/external/tools/monitor/drivers/A2/A3/A4/profile；没有独立batch-root字段，但driver记录路径可造成lane key不同 |
| `m1_b1_phase_facts.py::capture_file/validate_file` | ctime属于文件identity；ancestor不含其size/mtime/ctime/成员列表；先link/unlink再capture必要；新siblings不天然破坏ancestor pin |
| `m1_b1_phase_facts.py::execute_prior` | `except BaseException: fail_phase(builder); raise`；原分类与单次producer/evaluate/capture路径须保留 |
| `common.py::EvidenceStore/scan_secrets` | poison为实例属性；write捕获BaseException；原regex有无界上下文，完整mmap策略不可降成滑窗；原值scan含v24调用 |
| `test_b1_contracts.py` 与outer清理 | worker入口本身未包cancellation_scope；outer有TERM/KILL清理阶段。不得假设每个signal termination均能展开Python异常或从磁盘恢复poison属性 |
| `SOURCE-FINALIZATION.json` 与独立audit recipes | 旧module/source pins需新实例化；audit recipe尚非实际reader/PASS；spec→owner→helper→manifest→caller→delivery顺序可保持无环 |

只读shell核验使用stdlib JSON/AST/hashlib/statvfs与git只读命令；过程未import或运行产品producer/test。原始工具输出chunks为 `86e540`（清单成员/函数pins/free）、`e3626b`（749/689/external bytes）、`7d691f`（最终文档/导出/R4 pins及Git身份）。后者确认HEAD/branch不变、index为空；upstream查询exit128是“no upstream configured”的事实，不是测试失败也不是运行资格。

## 3. 全部实质主张 inventory

每项只有一个disposition；合并仅用于相同主张，并保留来源。运行未知单列，不吞并为accepted。

| ID | 来源 | 实质主张 | checked evidence / 裁决理由 | disposition |
|---|---|---|---|---|
| O01 | L1、L2 | 计划保留r3范围、冻结面、计数/护栏和唯一资格链，本轮仅planning | 原r3 §9、初稿§1/§3/§7/§12；未发现需新建技术路线的Blocker | accepted |
| O02 | L1、L2 | 旧test不在689，可窄迁移其retention/inverse并保留原义务 | 原691与749清单及test源码；最终§2.2/§5.2保留原8 modes、block/EOF、原8控和第二prepare | accepted |
| O03 | L1 | glue clone不会自动改变helper自己的globals，小载荷参数接线须明确 | test `isolated()`使用FunctionType(namespace)，函数对象的globals不传递；最终§4.2/§5.2采用显式helper校验参数、private常量与生产参数固定控制，不动run_prior签名 | accepted |
| O04 | L1 | ObservedStore需转发真实poison属性，不能只毒化包装器 | 原wrapper只有path/write；最终§5.2要求property双向转发并保持生产模块字典不变 | accepted |
| O05 | L1 | R4可能对glue做inverse，P与原谓词死锁；必要时扩展批准集 | 实读R4只提取run_prior/run_a4，inverse作用run_a4批准source_controls语句；假设不成立，不新增glue R4变换或放宽predicate | rejected |
| O06 | L1 | DP0应先核并写明R4对象范围，避免与旧test inverse混淆 | 最终§6.3/DP0明确两个对象及module/source旧pins；_request_bytes_equal是独立byte pin，不错误写成R4第三对象 | accepted |
| O07 | L2 | 原R4保留谓词，按新candidate实际重绑receipt，不能复用旧module/source身份 | R4硬编码749/7023/旧delivery，原新package配方；最终§6.3要求精确实例化和O_EXCL新receipt | accepted |
| O08 | L1、L2 | writer所有BaseException poison并bare re-raise，禁写poisoned-store失败receipt | common.write与execute_prior失败路径；最终§4.2保留cancel/resource/cleanup分类及独立owner/Guardian证据，写入失败保持UNKNOWN/FAIL | accepted |
| O09 | L1 | poison实例状态不能在进程死后直接从文件恢复，应改为可观察的writer失败事实 | EvidenceStore属性与worker result写出条件；最终§4.4区分控制assertion/实际terminal/缺失事实，不把缺reason推断为poison=false | accepted |
| O10 | L1 | signal终止可能不展开BaseException handler，不能要求每次都留下失败回执 | worker无全局cancellation_scope；outer TERM/KILL；原-15仅为历史事实。最终§4.4阐明可发生的中断，不泛化所有TERM或估计概率 | accepted |
| O11 | L1 | “大概率不执行handler”可作当前P未来资源中断结论 | 没有P实跑/落点/安装handler的完整当时状态；概率归因无证据，不作为Q准入或实施依据 | unresolved |
| O12 | L1 | Guardian资源分类+连续marker+几种partial/final状态+无writer reason足以允许Q | 这些否定/形状条件不能排除scan/hash/identity失败；会把无法证明evidence干净降成白名单通过，违背r3 §9。最终§4.4/§8明确拒绝此充分性 | rejected |
| O13 | L2 | partial不补写；仅资源失败且source/monitor/evidence/nativecleanup全部干净才允许一次Q；poison或未知不触发 | r3 §9、原failure semantics；最终§4.4/§8区分合法中断partial与证据错误，但坚持正面独立证明，Q非每次resource失败必用 | accepted |
| O14 | L1、L2 | link/unlink后再capture；pin/marker由外层manifest持有identity，避免自引用 | capture_file _STAT含ctime；最终§4.2/§4.4与无环delivery结构成立 | accepted |
| O15 | L1 | 新sibling marker不天然使ancestor pin失效 | `_ancestors`仅device/inode/mode/uid/gid/xattrs，不记directory ctime/member list；final§4.4保留原逻辑 | accepted |
| O16 | L1 | R清单混入baseline home/target/evidence会形成不可知上界或过度扣账，应精确分栏 | 初稿虽写不重复但清单过宽；最终§6.2将新增P reserve与原baseline运行护栏分开，不再额外扣整份scratch预算 | accepted |
| O17 | L1 | 原13GiB门槛“设计上已含6GiB scratch增长”可作数学保证 | 已核配方给独立阈值，未提供门槛容量来源证明；最终仅保留原守卫、明确reserve不保证完成，不采用该未经证实的保证 | unresolved |
| O18 | L1 | 初稿会把已保留FULL1占用再扣FULL2 reserve | 初稿已要求existing不重复扣，但清单措辞有歧义；最终明确FULL1 mandatory保留集和F_launch吸收占用。把“双扣是已存在公式事实”的断言不成立 | rejected |
| O19 | L2 | 每lane当次F、仅未落地R、hardlink单份payload、原13/8/6/5.5守卫并存可执行 | 数值、原recipes、最终§6.2。R增量必须实测/保守界；未知项不置0；原scratch仍统计新增文件 | accepted |
| O20 | L1、L2 | 同版本不必强行跨lane candidate_key相等，batch内要绑定各自身份 | candidate_key实际参数包含driver路径记录；原phase会话批内绑定。最终§1/§7.2按共同输入与lane特有身份分别核 | accepted |
| O21 | L1 | key无显式batch-root/guardian-root字段 | 实读candidate_key确实无该字段，但不能据此称其与路径无关；driver/tools可间接含路径，最终不作路径无关推断 | accepted |
| O22 | L1 | DP6需要同值/差异对照表 | 最终§7.2明确共同source/规范/Python/external/三函数pins；各lane spec/package whole SHA不因路径不同而要求相等；candidate/build/process分别记录 | accepted |
| O23 | L1 | 审计谓词应launch前固定，交付后reader只能绑定schema/身份 | 最终§6.3预冻结recipe SHA；字段适配记映射，改接受谓词则停止，不按输出定制PASS | accepted |
| O24 | L1 | W2 pin校验不应重新parse整份document制造第二图 | 原prepare返回live document且已写fresh artifact；最终W2使用live对象与流式artifact身份，恢复只在消费者前 | accepted |
| O25 | L1、L2 | spec→owner→helper→manifest→caller→launch→delivery无环；278/audit/FULL1/audit/FULL2/audit解锁完整 | 已读SOURCE-FINALIZATION与audit recipes，最终§6.3/§7；caller不进其所pin package manifest，runtime release不反向制造静态hash环 | accepted |
| O26 | L1 | 13GiB、5.5GiB、payload+64KiB、当前19.83GiB数值自洽 | 13958643712、5905580032、158761493加法成立，statvfs观测21296390144；metadata64KiB仍只是旧估计，未升级为实测reserve | accepted |
| O27 | L1、L2 | RSS/scan耗时/kill落点/残余峰值只能后续实跑，不能由本次静态review推出 | P未实施、无新runtime；最终§10与checklist保持全部未验证，不要求新增合成压力测试 | unresolved |
| O28 | L2 | 初稿无需任何细化即可直接执行 | 未发现整体路线Blocker不等于无实现接线歧义；helper globals/poison可观察性/R分栏/reader谓词等细化有源码依据，已据此修订 | rejected |
| O29 | L1、L2 | 修订后不需追加新一般Oracle/design轮，未来实施仍有一次code review | 最终§5.3/§12区分本次plan review与后续可review源码的code review；不运行旧昂贵suite替代 | accepted |

## 4. A–F 最终裁决索引

| 接缝 | 最终决定 | 已落地段落 |
|---|---|---|
| A 旧test | 允许合法窄迁移；先固定义务映射，helper显式校验参数/隔离namespace，不globals monkeypatch，转发poison | §2.2、§4.2、§5.1–§5.3 |
| B 同版本 | 比共同输入身份，逐批保留key/build/process差异，不能用lane整个package SHA强求相同 | §1、§6.3、§7.2 |
| C poison | 捕获BaseException必poison/bare raise，进程死亡不假造内存状态，不写同store失败receipt | §4.2、§4.4 |
| D supplemental/Q | 新域独立audit；原seal不覆盖；partial中断需正面证据，白名单/缺reason不够，UNKNOWN停 | §4.4、T09、§8 |
| E 空间 | 新增未落盘增量R；原baseline守卫独立；已保留FULL1计进F，不再扣一次，逐lane重核 | §6.1–§6.2 |
| F R4/chain | 实核两个命名函数的原谓词；新module/source receipt；无环包、完整argv、launch前audit谓词、唯一链 | §6.3、§7、DP0–DP6 |

## 5. 本轮交付检查与尚未完成

已完成：计划与本对账写入；原691/749成员事实核对；689和749逐文件size/SHA复核；regression及三函数pins；R4脚本静态范围核对；external声明文件hash；一次两路Oracle与全部具名对账；Git只读身份/index核验。原r3/critique/checkpoint与既有四个tracked文档不改。

未完成且本轮未声称：P实现、旧test迁移、新test、actual controls、完整spill生产测量、当前manifest新增/删除展开、fresh external metadata/closure、new R4执行、reserve准入、278、FULL1/FULL2及其独立审计、B1 release、M1后续、commit/push。SQL_LOAD_ORDER=N/A。

后续从计划DP0/DP1进入P实施；这份交付本身不把任何里程碑标成测试全绿或触发AGENTS的完成提交规则。
