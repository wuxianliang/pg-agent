# C01 prefix schema 定向 Oracle 裁决对账 — 2026-11-14

**Oracle reconciliation**：group `8B5ED135-0912-4285-84F2-03689D1BF994`，L1=`new-chat-87FC41` / claude-opus-5-5，L2=`new-chat-oracle-2-5A47D9` / gpt-6.1-sol-xhigh，2/2 completed，无缺失。root已完整读取两路至 End of Oracle group。本记录只授权具名私有审计工具前向修正，不授prefix/FULL接受或生产机会。

## 依据

- E1：`v25-m1-b1-3gib-c01-prefix-schema-five-findings-2026-11-14.md`，13308B / SHA256 `6f587c8cbb6f08065b14a8f5ecdde4bde0f761616285ab4966e485f106a371e2`，root完整读取；其中原证、reader和writer pins及五项故障分层不变。
- E2：控制计划 `docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md`，WP2原全部接受义务与逐批门不变。
- E3：root实读 `v25/harness/m1_b1_phase_facts.py:428–536`，确认原 `_command_files` / count / sorted set / order算法；例如request partial是`request_path.with_suffix('.partial')`，不能照抄示意路径。
- E4：root实读已接受 `v25-m1-b1-reserve-method-amendment-oracle-reconciliation-2026-11-14.md` 及 `v25-m1-b1-xattr-accounting-oracle-reconciliation-2026-11-14.md`。B=logical生命周期最大合计，A=unique-inode allocated生命周期最大合计，D=最大非负free减少观察；C=max(B,A,D)，不求和。xattr按原成功域或具名经验模板；不冒充未来充分保证。
- E5：root实核原三lane writer：prefix15701B/`cb726d70725b6eb7ed585530e4623519cb46636da6d38645ce8a22b286025fdf`，FULL1 15697B/`198beaf2163dc4591b5952e4ac29cfed4316b01ee8c0ec6a0df0363bd9d5c39d`，FULL2 15697B/`6f221be094c378380f27ce7c2a453d1b5ccceab67f04afcba99c2f53f51e0967`。不能把prefix writer整文件SHA套用于FULL。
- Oracle export逻辑路径 `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-11-14-201017-new-chat-87fc41-7af5.md`；当前绑定worktree实际文件`prompt-exports/oracle-plan-2026-11-14-201017-new-chat-87fc41-7af5.md`，40481B / `4aa9d3848a2dd118b2bf6d6cbc4b2f9510f71d7277cb5e93b8d137d0a34fe424`。RepoPrompt逻辑路径按当前绑定重映射；不是主checkout存在性声明。

## 全部实质主张及处置

每行仅一个disposition。示例中与原代码/合同冲突的部分单列，不随共同结论默许。

| ID | 来源 | 主张及核对证据 | disposition |
|---|---|---|---|
| S01 | L1§1/2；L2§1/2 | 五组已定位拒绝是工具映射缺陷，非由其证明的生产失败；三层actual2诊断终态与schema2/binder1分层。E1/E2 | accepted |
| S02 | L1§3.1；L2§3.1 | 仅五个被消费owner相对路径接受原pretty，其他仍canonical；strict_json先行、精确唯一编码，不双格式放行。E1原writer及消费路径 | accepted |
| S03 | L1§3.1；L2§3.1 | 开例外前核固定writer完整身份并沿原capture/fd链，不能由actual自报赋信；各lane使用自身封存pin。E1/E5 | accepted |
| S04 | L1§3.1示例 | 两reader共用prefix writer固定整文件SHA | rejected：E5证明FULL各有不同整文件身份；保留相同serializer规则，按lane原pin |
| S05 | L1§3.1；L2§3.1 | 不新增command-intent/root-release-snapshot消费，不放行NaN/Infinity或路径变体；使用原路径规范拒绝，不用归一化扩大映射。E1 | accepted |
| S06 | L1§3.2；L2§3.2 | count严格23、原labels/order digest保留；按原15路径规则独立派生完整sorted set，345是本次结果非阈值；逐项核size/SHA/capture，hardlink两个路径保留。E3 | accepted |
| S07 | L1§3.2示例表 | request.partial、store根等可照示意字面直接实施 | rejected：依E3实际with_suffix及原batch/guardian根派生，示例不替代源码 |
| S08 | L1§3.2 binder建议 | binder直接由document.evidence枚举允许capture输入 | rejected：采用L2从已绑定23row/expectation安全派生；reader再独立核完整evidence exactset，避免actual选择可信输入 |
| S09 | L2§3.2；L1§3.2其余 | binder补322缺失capture，沿现有record/streaming身份机制不复制payload；writer capture若缺则补并记录实际增数；名单/reader/binder/pins原子前向。E1/E3 | accepted |
| S10 | L1§3.3；L2§3.3 | 仅journal入口使用冻结source row78354039B及SHA e972fcef306ab6afcf12ef8c97abaf8a4f64bb164fe21cf37bc71b3dc926ac6c；先核来源/capture，再同fd全bytes与strict/canonical、762/3locks/request3关联。其他JSON仍64MiB。E1 | accepted |
| S11 | L1§3.3；L2§3.3 | 不用512MiB通用cap，不引入流式投影及额外等价证明；不重复解码fixture或复制journal。E1固定身份和现有谓词足够 | accepted |
| S12 | L1§3.3；L2§3.3 | 文件字节界限不等于RSS，审计真实两入口串行实测RSS/单位/缓存生命周期，单次结果informational，无宿主门、不声称生产3GiB保证；失败保持未接受。E2 | accepted |
| S13 | L1§3.3 RAM估计 | 以raw若干倍估计视为已证明的RAM上界，或未经核实宣称审计进程必在生产采样域外 | rejected：无实测/域核证；实施者须核实际执行域并报告，不修改生产预算 |
| S14 | L1§3.4 P1/P2/P4/P5 | 只读核expectation编码、writer capture、当前Python原pretty字节、两reader同构；若新冲突具名报告。E1暴露遮蔽检查必要性 | accepted |
| S15 | L1§3.4 P3 | 具名322成员存在/原identity应核，不修原证、不改mode。E1/E3原capture政策 | accepted |
| S16 | L1§3.4 P3字面 | 本次新设所有成员0600/uid的额外生产接受门 | rejected：只执行原capture已有政策；不得把示意变为新增业务谓词 |
| S17 | L1§3.5；L2§3.5 | 原真实代码对象定向控制：5owner编码/错writer/strict及遮蔽语义，compile完整集合/乱序/替换/缺capture/token-prefix/hardlink，journal两真实入口及非具名cap/身份拒绝；隔离变异保外层pins，不改globals/source/raw。E1/E3 | accepted |
| S18 | L1§3.6；L2§3.4 | 沿原metadata/xattr方法，仅重计受影响输出闭包；旧launch/R原样留存，新revision fresh audit03；已物化journal/旧audit02/原内容不再收费。E4 | accepted |
| S19 | L1§3.6；L2§3.4公式解释 | 把D重新定义为st_blocks*512，或把生命周期max方法换成无证逐行max求和 | rejected：E4中st_blocks对应A，D是最大非负free减少；保留原计费器单位/生命周期/去重语义 |
| S20 | L2§3.4 | prefix fresh audit03按完整待写对象计R_post；新旧差额仅解释映射变化；实测Fpost-Rpost>=0，事后空间记录不冒称launch充分、不搬13GiB生产线。E4及新旧输出并存事实 | accepted |
| S21 | L1§3.6可能差额解读 | fresh目录只计322记录的差额即可覆盖新bundle/index/delivery | rejected：新对象全部待写且旧对象保留，采用S20 |
| S22 | L1§3.6；L2§3.4 | 写前准入/写后actual分开，记录经验适用域/实际A/D、无自身capture环，无新增用户审批。E4/E2与既有授权 | accepted |
| S23 | L2§3.4；L1§3.6未变行复用 | FULL各自实际新形状/路径/封装重计受影响未物化输出，其余行精确复用；旧总R不作floor，已展开prefix/FULL1由F体现；13GiB公式及运行guard不变。E2/E4 | accepted |
| S24 | L1§3.6 A_est/D_est | FULL charge直接使用1875619加prefix新旧差额、按同token长度推算全部capture成本 | rejected：路径/ancestor/xattr/包装未证明全等，不能替代原实际形状计费；不预写可信新R数值 |
| S25 | L1§4/6；L2§4/5 | fresh r9两个reader/binder/controls/反向pins/reserve闭合；旧reader/r8/audit02保留；原source750/fixture/owner/raw零改，无producer/evaluator/consume/PG重跑。E2 | accepted |
| S26 | L1§5；L2§3.5 | 新暴露原生产谓词违例按生产失败/原Q条件，不因工具修复改接受谓词；映射缺陷前向只读修复不授新生产机会。E2 | accepted |
| S27 | L1§6；L2§3.5 | 工具actual0/schema通过非完整接受；prefix原72义务全部、FULL各73及supp/schema/I12保留，非生产者完整ACCEPTED后root窄接受才解锁FULL。E2 | accepted |
| S28 | L1§6；L2§5 | 本次修正及FULL新静态overlay需独立delta核验；prefix独立/root接受前不prepare FULL1，FULL1接受前不prepare FULL2，FULL1展开保留至FULL2独立审计结束。E2 | accepted |
| S29 | L1§5回滚示例 | 可删除r9作为常规回滚 | rejected：本次采用前向不可变历史，不授权删除含实际失败/审计证据的revision；未使用草稿的处置另按原规则 |
| S30 | L2§4/5；L1§6 | 实施生成缺失R/actual是工作，不是未决设计；无需另做整份计划或泛化review。原M1 INCOMPLETE/B1未release/Git边界保持。E2 | accepted |

## 已查明的必要反向依赖

实施者定位到FULL私有PREPARE、ROOT-OWNED-VALIDATION及I12 helper/caller均固定旧R最低值或旧recipe pin。S23/S25的反向依赖范围据此包含这些具名检查：前向改为新封存reserve exact值/recipe，不能保留旧总R floor；必要入口/pins一并更新。prefix已经运行的原owner/launch不改。FULL新writer按各lane实际新身份绑定，验证原serializer、同PID owner尾段AST、资源/生命周期/清理原义务保持。任何source750或生命周期谓词改变不在该修正范围内。此项是已授权计费映射的必要接线，不另造生产机会。

## 执行状态

本次具名方案已交原实施会话`EBBC4808-C97B-4F33-81A4-B5D04B9C7833`，先P1–P5只读核对，再交r9及实际控制、计费、新审计命令和FULL overlay。实施者不执行生产或自授接受；实际audit03由独立会话`89FD03A0-B34C-4D51-B3D3-417A8F713D25`执行，并整合原72项。root核关键raw/pins后再签prefix接受。prefix已完整独立及root接受；FULL1/FULL2未启动；B1未release。最终独立收据11866B / `46aa6437b388424ebb8f31c7922bcc662d6af3061e8dd68be456d095c8f4f4d6`，72项最终ACCEPTED，无原FAIL/UNKNOWN。root接受5602B / `98c2ed7c9fa7684efca48dd5a106c483e6441010ed52240c4c98f1f09d187fdc`。内部schema3按原reader/binder的独立timing分工闭合，原raw状态保留；顶层actual0、21schema全PASS。原L1期待内部schema0不能替代已接受工具的真实exit语义，本结果没有为迎合示例重写状态。FULL静态delta另行接受后方可dispatch。

prefix工具delta v2已交独立核验：`r9-schema-five/PREFIX-DELTA-SEAL-v2.json`2179B / `6e6fd22ed44497721ca26b6a47be14e287a5030be2d071a1f29ce72b657d3adf`，index21736B / `e3fb21addf5cc8325b1ea8c04bf35c9f3623ea485baf0683bfc5d67fc09adc93`。root实际核54文件pins/0600全部匹配；46映射、hardlink正负、18计费及4bootstrap链控制driver actual0。原初seal包含8个0644 staging脚本，保留历史；v2使用内容不变的0600副本，实际审计命令/reader/binder/reserve pins不变。完整prefix R_post=3252224B；独立者获准按封存space tool写前准入再执行fresh audit03，尚非prefix接受。
