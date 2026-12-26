# B1 FULL reader C01/C02 — Oracle reconciliation

**Oracle reconciliation**：2/2 completed，无缺失lane。group `EC8EBE7E-BD29-44CC-A70D-190F4EF62275`；L1 `new-chat-FF6E02` / claude-opus-5-5；L2 `new-chat-oracle-2-79698C` / gpt-6.1-sol-xhigh。已读完整双路至end-of-group。export `prompt-exports/oracle-plan-2026-11-14-124140-new-chat-ff6e02-3355.md`，42880 B / SHA256 `ccfb811a0050568e11efb4ad66c20700ca908049b018d35f6c5e03904352ebb8`。本文件为新增裁决，不改旧DP2、case、计划、源码、reader/schema或lane包。

## 结论与实核输入

C01/C02准予作为**有界私有FULL映射纠错**推进；完整生产源码/原配方/接受义务不变。该结论改变旧私有reader实际接受集合，必须具名版本化，不能称reader行为未变。新FULL静态交付和独立接受完成前，旧FULL模板不作为启动依据。prefix继续用原v5包，仍待实际终态及完整独立审计；本裁决不授权任何生产机会、FULL启动、Q或B1 release。

root直接读原FULL配方全文、suite:410–455、consume:1035–1080、resolutions:180–219及reader:500–551/750–795，确认原配方要求A4 proper timing/consume[:278]/late284，reader却硬编码A4=284及rows[-1]=a4-after。suite在A4 seal后才integer-env、late/H42和A2/A3/A4 consume。root本轮实读hash：原配方7400 B/a8e53dd875a008e0136762f3e4489c3d59d83c192399ff1a8962f2de828a09c6；旧reader68576 B/3c6572131a2c5433029cb9e76d6f588c8ef6e4aa120b470dc771cc04721841bf；旧schema82976 B/408ae25611bed8295ce0fce05c4e0cc44b9d601b618d5d9899ffdcacaca8e4a9，三者mode0600。完整callee/追加点与依赖闭包由实施和独立读者静态核验后才能接受，不把Oracle推导当实跑证据。

证据记号：E1=上述原配方全文与hash；E2=suite/consume/resolutions实读；E3=旧reader/schema原件与hash；E4=DP2公开接受与原closeout§6.3/§7/§8；E5=独立FULL准备的READ-PLAN/MAPPING-CONFLICTS（actual UNRUN、静态xattr NOT_CAPTURED）。

## 双路实质主张清单与处置

每项仅一个disposition；条件性接受不等于其静态前提已证明。L1/L2节号对应完整export。

| ID | 来源 | 主张、核对依据与决定 | disposition |
|---|---|---|---|
| M01 | L1§1/3.1；L2§1/3.3 | C01/C02是可有界纠正的私有FULL映射错误；E1/E2/E3。改新私有版本，不改原配方/生产。 | accepted |
| M02 | L1§2/3.2；L2§2/3.1 | A4阶段应seal278、late最终284。时序由E2支持；4+2精确追加、A4真实builder零追加仍须完整callee静态证明后固定。该待证精确计数不预称闭合。 | unresolved |
| M03 | L1§2/3.4；L2§3.2 | 最后consume应为实际完整K_A4+:consume-after，保留a4-after及六条consume；E2。完整追加点可达集须launch前闭合，未知不得按actual末行选期望。 | accepted |
| M04 | L1§3.2 U-S5/3.4示例；L2§3.2 | 短标签A2/A3/A4可直接作实际boundary字符串的示例若照用会错；E2真实常量为B1.REGRESSION.*，采用L2 full keys，禁止alias。 | rejected |
| M05 | L1§3.1；L2§3.3 | §6.3允许有源码依据、actual前冻结且保留原权威的映射勘误；reader接受集合实际改变须公开，不静默改谓词。E1–E4。 | accepted |
| M06 | L1§1/3.1；L2§3.3 | 若原配方含反向明文、原阶段/接受义务需改、源码可达性无法闭合或需根据未来输出放宽，则STOP-FULL/PREDICATE-CONFLICT，显式处理。E1–E4。 | accepted |
| M07 | L1§3.2 U-R1；L2§3.3/3.7 | 31断言/20计数全文抽取、原配方与DP2副本字节相同的证据要进新交付；E1/E5。 | accepted |
| M08 | L1§3.2 U-S1/S2/S3；L2§3.1 | 不能只凭copy推断所有A4路径；静态核integer4、H42两命令、其他resolutions调用零追加、A4全部真实/clone写入目标。E2仅部分展开；实施必须补足。 | accepted |
| M09 | L1§3.2 U-S4；L2§3.2 | 完整observe_boundary追加点/可达性要闭合；有未知就停，不用运行后观察填补推导。E2/E5。 | accepted |
| M10 | L1§3.2 U-P1；L2§3.4 | 证明prefix不进入FULL C01/C02分支，所有prefix原共享输入pins不变；root已见_seals names排除A4，完整分派仍须核。E3。 | accepted |
| M11 | L1§3.3；L2§3.1 | 新A2/A3/A4 seal逐digest严格对应最终[:278]，保留类型/canonical/身份与late284全join，非仅长度/无序集/至少278。A4=A2是该条件推论，无需另造独立产品义务。E1–E3。 | accepted |
| M12 | L1§3.3；L2§3.1/3.5 | 原四integer-env与两H42 suffix exact标签/顺序必须保留；已有强制则复用，遗漏才在私有完整审计按原义补足，不重复造产品门。E1/E2。 | accepted |
| M13 | L1§3.4；L2§3.2 | C02精确tail/唯一a4-after/六consume各一次严格顺序/原时刻commands不放宽；缺失、重复、重排、提前、额外尾行拒绝。E1–E3。 | accepted |
| M14 | L1§3.2 U-L1/3.5；L2§3.4/3.6 | 必须实读FULL反向依赖，叶子引用者逐项新版本；所有未受影响共享原件复用。新包仅在实际依赖要求时构造，路径/pins用逐字段清单，不全局替换。E3/E4；分支由静态实核决定。 | accepted |
| M15 | L1§3.5 A/B；L2§3.4/4 | 无论依赖如何都无条件复制所有lane节点的解读不采纳；按实核需要形成闭合FULL-only包，若旧包不引用变更叶子可保留并显式审计新pin。不得遗漏任何引用者。E4。 | rejected |
| M16 | L1§3.5；L2§3.4/4/5 | 新absent私有目录、O_EXCL，FULL-only reader在读取证据前拒绝prefix；旧v3/v5/lanes-v05/DP2所有原件不写；旧FULL被取代事实写独立索引，不回写旧目录标记。E3/E4。 | accepted |
| M17 | L1§3.5；L2§3.4/3.6 | 源→派生→reader/schema→controls→依赖包/费用→seal→delivery→独立接受无环，caller不入自pin包，接受不倒灌封存；runtime上游槽只在原时界真绑定。E4。 | accepted |
| M18 | L1§3.5/3.7；L2§3.4 | source750/689/三函数/生产closure/R4复用域保留；旧资格不自动验证新私有工具，整体包身份变化的receipt不能静默迁移。E4。 | accepted |
| M19 | L1§3.6；L2§3.5 | 有限synthetic full1/full2正控、277/279/284/异digest/总命令不足或多余/late错序、consume缺重排提前尾行、lane隔离/真实full keys负控；fixture同步测试用pins命中具名检查。schema3/driver0不是运行PASS。E1/E3/E4。 | accepted |
| M20 | L1§3.6 D1；L2§3.3 | 可记录旧reader拒绝源码合法形状的差异控制，但只作错误证明，不作生产接受或修复历史失败。E3。 | accepted |
| M21 | L1§3.6 E1/3.7第4项；L2§3.5 | 不无条件重开全部25控或要求作者/审计者重复整套；按实际改动影响选择FULL适用控制，完整差异/typed_equal证明其余分支保留，独立读者定向复核关键正负控。E4既有受影响域原则。 | rejected |
| M22 | L1§3.6隔离；L2§5 | prefix运行时只做轻量静态读/小文本构造；本次保守将控制执行和较大包物化延至prefix终态，避免并行资源干扰。不新增nice/host隔离为产品门。E4原监控/预算不变。 | accepted |
| M23 | L1§3.5费用；L2§3.6 | 已物化由F_launch反映、同inode一次、baseline6GiB/PG/A2/A3/W8不重复扣、所有P新增postrun逐项列账，沿C=max(B_accounting,A,D)经验方法。E4。 | accepted |
| M24 | L1§3.5分支A费用 | “只要旧lane不引用新reader/schema就R必不变”过强；仍须核未来P新增输出/schema/路径的增量域，实核完全相同才可复用R。采L2逐项对账。E4。 | rejected |
| M25 | L1§3.5分支B费用 | “仅package/caller/spec字节增量”和无条件旧总R下限不能替代原账定义；物化不双扣、被替代不再生成项按证据移出。保留同适用allocation观察只向前单调更新，不造总额floor。E4；采L2方法。 | rejected |
| M26 | L2§3.6/3.7 | 新FULL1/FULL2 R在同方法逐项对账前为具名UNKNOWN；旧值只是旧账对照；F_launch−R>=13958643712及原guards不变，经验值不变未来充分界。E4。 | accepted |
| M27 | L1§3.7第8项；L2§3.7 | 静态refs NOT_CAPTURED不自动否定源码推导，也不能豁免actual stat/xattr/ancestor。新seal实际捕获按原适用契约；不将UNKNOWN/不可用API写为空；不凭Oracle无端新增所有静态来源的生产capture义务。E4/E5。 | accepted |
| M28 | L1§3.7；L2§3.7 | 非作者独立静态接受：实核原件/派生/差异/控/依赖/DAG/费用/pins/前后prefix不变；root receipt launch=false/FULL实际false，不得升级为生产PASS。E4。 | accepted |
| M29 | L1§3.8/6；L2§3.6/6 | 可并行静态准备；FULL1须prefix独立接受且新映射接受后再fresh preflight/freeze/upstream/root release/tail/空间门；FULL2须FULL1完整独立接受。E4。 | accepted |
| M30 | L1§3.8；L2§3.3/6 | prefix失败仍按原Q/停止规则；修映射不恢复机会、不重跑finite/prefix；若合法Q，新源码须重核适用域，不迁移P资格。E4。 | accepted |
| M31 | L1§3.7/4/6；L2§3.7/4/6 | 完整FULL exact sets/proof/late/A4/PG/资源/metadata/source/supplemental/两批fresh义务保持，业务false不改；无Git写/无提前release。E1/E4。 | accepted |
| M32 | L1§5；L2§3.3/5 | 旧DP2历史不回写；其FULL映射结论由本追加发现限定取代，prefix结论不据此失效，但仍需其原独立actual审计。E3/E4。 | accepted |

## 有界下一工作包

委派新pair只做FULL映射修订，引用完整双路export和本表，优先闭合M02/M08/M09/M10/M14；若无法从原源码/配方闭合则停并具名报告。只写全新私有目录，新文档用独立追加。C01/C02/Full-only guard/准确schema同步一次交付；所有其他接受条件不减。运行中的prefix保持不动；控制和大物化等待root通知已终态。实施交付后由另一独立读者核验，再由root签launch=false的窄范围接受。FULL实际链仍由前批接受顺序解锁。

当前：DP2历史已接受；prefix运行中、未接受；FULL1/FULL2 LOCKED；B1 UNVERIFIED / M1 INCOMPLETE / Q=false。本文件不是修订完成收据。
