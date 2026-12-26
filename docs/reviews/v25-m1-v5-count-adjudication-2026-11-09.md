# M1-ADJ-V5-COUNT-20261109：v5 计数口径澄清

日期：2026-11-09。规范澄清已登记；不构成 P0 PASS，M1 INCOMPLETE。本文件修正 PGNUM §7/7.1/8 中“31项来自index”的计数单位；其他业务合同及解除条件不变，作为未来 M1 source/inventory 规范输入。

**Oracle reconciliation**：L1 `claude-opus-5-5`、L2 `gpt-6.1-sol-xhigh` 两条 lane 均完成。group `0306ECAC-4654-4BBF-85BD-C53B4BA5A222`。完整导出 `prompt-exports/oracle-plan-2026-11-09-132030-new-chat-7acac2-d270.md`，SHA256 `ae6abcc17129ea5417ddabe849726c07ad017d4e4df9c202244a5050b93e559e`。下表核对所有实质主张；不以答复替代实跑。

## 1. 核实事实与执行合同

协调者实测原 `v25/vectors/v5/index.json`：`files` 为30个唯一 payload，物理文件为该集合并 `{index.json}`，共31。30个 payload 的 size/SHA 均匹配；v5无修改。index 原件与 HEAD blob 全字节相同，size **3718**，SHA256 **`ec8c1588797a7e998ee3ff3eaf0bf9eb27cd772764262b6fd71b32bcacd8942f`**。原 `test_baseline.vector_contracts()` 的31计数含index；不得改原v5、generator、baseline、六delta或normalizer。

v6 `v5-applicability.json` 覆盖30个 `entry_kind=payload` 的完整原业务适用性审计，加一个 `entry_kind=index` 的完整性条目。entry_kind闭集；路径/SHA/size均冻结，无重复、遗漏、额外项。文件标识可确定性使用 `v5:<path>`；index另以完整性责任标识 `V5-INDEX-INTEGRITY`，不得冒充原业务case。

index路径固定 `index.json`，`listed_in_index=false`，业务适用性显式为 `not_applicable_integrity_source`；此标记仅声明不适用，不是业务分类。schema分支禁止index携带业务case映射、PG替换/codec目标字段或 `as_is` 业务分类。payload继续完整保存原case ID、逐域适用性、精确替换字段及来源，V1/V2/PGNUM要求不变。不得向原index添加自引用，不补造第31payload。

校验精确集合后再校验计数：实际物理路径集合等于payload集合并index；冻结index.files精确等于30payload路径；每payload的SHA/size同时匹配原index和实文件；index匹配上述独立冻结SHA/size及HEAD来源。复用原generate_documents全字节相等校验，不另建宽松生成器；未来M1 source登记不得由v6替代。计数派生为30/1/31，不能仅靠计数通过，运行时不得重建期望值自证。

负控必须覆盖：payload删除/重复/额外（包括假第31payload）；index缺失/重复/自引用/错误kind/未知kind；路径/SHA/size篡改；index与映射协同篡改仍违反原SHA；index伪装业务或PG替换；额外物理文件；数量正确但集合错误；以index通过替代任一payload审计。schema、集合校验和负控同批启用。

## 2. 逐项对账

| 实质主张 | 来源 | 核对及处置 | disposition |
|---|---|---|---|
| 30 payload+index=31物理文件；无遗漏payload证据 | L1/L2 | index与baseline源码、原件及HEAD实测；§1 | accepted |
| index仅完整性，不承担业务覆盖；不改原v5及业务适用性 | L1/L2 | 原index结构及PGNUM保护面；§1分支 | accepted |
| kind闭集、精确集合/SHA/size，index无自引用，不能只计数 | L1/L2 | 原件SHA/3718字节独立冻结；§1校验及负控 | accepted |
| 确定性v5:path标识、显式不适用、safe整数size、listed_in_index | L1 | 文件元数据不承载numeric词法身份；§1采用 | accepted |
| index使用V5-INDEX-INTEGRITY且不冒充业务case | L2 | 与文件entry_id角色不同，可并存；§1采用 | accepted |
| index无需任何适用性字段，与L1显式N/A形状的表面差异 | L1/L2 | 统一为显式完整性N/A，禁止业务字段；不扩大业务覆盖 | accepted |
| 原generator/baseline保持，复用全bytes校验、M1 source仍独立登记 | L1/L2 | 原baseline合同；不实现第二套宽松oracle | accepted |
| 新裁决独立文件并登记source，或追加PGNUM§12避免新增manifest条目 | L1/L2 | 选择L2独立具名文件，原文加指针便于冻结；L1“不增加条目”不是硬门禁 | accepted |
| 仅为避免新增manifest条目而必须内嵌、不得独立文件 | L1建议 | source可显式登记新规范，用户授权具名澄清；不作为约束 | rejected |
| 同步有效PGNUM/计划/设计及M1收尾引用，历史§10/11不改写 | L1/L2 | 只修当前计数语义并加指针，历史验证记录保留 | accepted |
| source/commands/scenarios/inventory交叉绑定，仍14命令 | L2 | 原§7.1原子启用规则；不创建空runner | accepted |
| 负控及schema/集合同批启用、P0 pair继续施工 | L1/L2 | §1列全，实施仍须真实证据 | accepted |
| 澄清不改变P0实质条件，不构成PASS或M1完成 | L1/L2 | 完整P0其余要求未解除 | accepted |
| raw探针/v6/reference validator均尚未实现的当前状态描述 | L1 | 当前pair已有这些局部实现/中间实跑报告，尚未完整验收；Oracle未获这些源码，不能据此声称不存在 | rejected |

## 3. 实施与证据边界

先登记本规范和有效引用，再冻结schema/30+1映射/新身份，最后由当前P0 pair实跑集合校验及负控。修改规范后需重新冻结候选，不能复用修订前aggregate证明当前。P0其余24格、seed、PG18.4域、32 IPC schema、V1/V2、保全与review要求全部继续；A1尚未放行。历史验证记录不回写，新Result单独记录本次真实状态。
