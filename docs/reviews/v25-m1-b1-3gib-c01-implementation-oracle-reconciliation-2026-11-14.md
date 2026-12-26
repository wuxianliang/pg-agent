# C01 WP1 实现 review Oracle 对账 — 2026-11-14

**Oracle reconciliation**：2/2 completed，无缺失lane；工具响应已逐路读至 `End of Oracle group: 2 lanes above.`。group `8C9E1F89-9B40-4515-8593-9FB991360441`；L1 `new-chat-6CE0ED` / claude-opus-5-5，L2 `new-chat-oracle-2-0AB3EA` / gpt-6.1-sol-xhigh。唯一完整export工具路径 `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-review-2026-11-14-160035-new-chat-6ce0ed-bc73.md`，绑定worktree实核 **21583B / SHA256 4ae70bf86aef9f8afab76f4ad51aeea1191fb1efc22ee5b4b795637c209e0f78**。

本次是一次聚焦实现review，不重新制定整条计划。r3保持REJECTED，静态和生产均未接受；不是3GiB失败。独立r3审计报告 `v25-m1-b1-3gib-c01-wp1-independent-audit-517b914b-r3-2026-11-14.md` / 26737B / `4ec680f922fd114e744dda9c40c4199625745d18223cf553b0226e18aaef0b0a`；收据185093B / `ab589b7fca9b93ad84ce56fdb88bd2358e2c077969265d3b8f55663d81d60ec9`。审计确认F01–F05；Oracle补F06/F07，root按其真实形状核对建议发现F08。原报告未覆盖到这些新增问题，不追写成原审计已发现。

## 全部实质主张与处置

E1=冻结r3两个reader、binder、三lane PREPARE；E2=独立r3审计19项/521pins及其精确源码引用；E3=root实读 `m1_b1_outer.py:846–853`、`m1_b1_resolutions.py:28–64`、真实B1Inputs capture keys；E4=当前执行计划/原七域、用户3GiB及Oracle修订后执行授权；E5=两路全文。accepted指具名修法/证据边界，不表示实现或生产已通过。

| ID | 来源 | 主张、核对证据与处置理由 | disposition |
|---|---|---|---|
| I01 | L1摘要；L2引言 | 3GiB常量/原比较方向及采样不变，WP1a v2当前有效；E2及源码核验，无需重开未变RSS域 | accepted |
| I02 F01 | L1/L2 F01 | 全spec PENDING误伤只读旧PG历史；仅排除具名history，显式核explanatory_only=true/receipt=false/changes_PG_owner_state=false，upstream和active仍拒；核后续FROZEN消费者无同类扫描。E1/E2/root实核PREPARE:46 | accepted |
| I03 F02 | L1/L2 F02 | 6679业务registry assertions与6692物理receipts分列；registry和13个PROOF_IDS精确并集/不相交，每个proof executor核原值，不能只改长度。E2/原suite438–446及resolutions182–208 | accepted |
| I04 F03 | L1/L2 F03 | 按RESOURCE004/009及ORDER具名核精确字段和值；resolution id/proof_ids/release SHA与原overlay完整关联，不通用豁免extra键。E1/E2/原resolutions214–217 | accepted |
| I05 F04 | L1/L2 F04 | 正常PG runtime已删，不得要求lstat成功；从原ownership/admission/terminal核历史身份和实际路径缺席，cleanup失败仍拒。E2/原fixture生命周期 | accepted |
| I06 | L1 F04补充 | 审计者gettempdir不能代表运行侧TMPDIR，固定原运行侧/tmp.resolve并与outer.fixture_runtime逐项对齐；实际实施前核原Guardian运行约束，不新增目录保留要求。E1/E5 | accepted |
| I07 F05 | L1/L2 F05 | 专用prefix Unverified分支实际不写worker.source_aggregate，source用before/AFTER/receipt/completion/contract核；FULL正常返回要求保留，不默认缺字段成功。E2/原test_b1_contracts94–102 | accepted |
| I08 | L1 F05负控 | 把prefix出现source_aggregate一律当失败并非原合同已有要求；控制应覆盖真正生产形状和冲突字段值，不能无依据新增extra-field业务拒绝。精确合法键集仍按原producer合同核 | rejected |
| I09 F06 | L1 N1；L2 F06 | 两reader outer.samples应正int、键为admission_source_*；outer/admit各自文件SHA及after核对，不与candidate aggregate混用。root直接核producer846–853及两reader350ff，真实不匹配成立。E3 | accepted |
| I10 F07 | L2 F07 | rebase_facts硬编码旧691并对design全bytes严格判定，688+文档追加会在FULL必拒。root实读确认。不能只靠私有inverse收据声称生产通路修通。E3/E4 | accepted |
| I11 | L2 F07最小修法 | 按用户授权文档例外作具名生产rebase前向修订：旧691不覆盖，688项/原Rust/三函数仍exact，唯一文档须完整当前bytes及1792B exact inverse恢复旧51257B/SHA；不以receipt代实际读取。不回滚修约文档，不扩为任意append豁免。这增加一个必要生产源码修订，按七域实际输入补定向资格和新candidate；prefix未启动，不重跑full finite。E3/E4 | accepted |
| I12 | L1 P1-1 | PREPARE固定preflight-01使拒绝后无法新attempt；按原不消耗机会政策支持独占新preflight-NN，保留失败attempt。root核py引用仅PREPARE:5；实施者还须核JSON/下游fresh_freeze反向绑定，不得覆盖旧输出。若现有接口支持fresh目录则复用，不新造门。E1/E4 | accepted |
| I13 | L1 P1-2 | binder先保存SCHEMA-AUDIT再因failures拒绝，保留实际失败明细；不把判拒改接受。E1:原require位于put前 | accepted |
| I14 | L1 P2重复reader | 共有函数做差异核对有助避免漏改；不趁机重构或引入共享新业务模块。E1两份原件 | accepted |
| I15 F08 | L1 P2及验证1 | root核真实external为binding_scope/dynamic_documents/external_binding/files/restore_mappings，无顶层sha/size；两个reader却直接比该字段，合法输出必拒。按原external_binding、声明pin及实际文件集绑定，不改生产形状。E1/E3 | accepted |
| I16 | L1 P2 python | python为full_entry/provenance/runtime_verified，无顶层sha；当前比较fallback自身恒真。须按实际Python身份/closure不同身份域精确绑定，不把解释器文件SHA冒充closure文件SHA。E1/E3；保留before==after和candidate绑定 | accepted |
| I17 | L1 P2文档 | WP1a公开v1报告的environment pending已被v2解除，应由当前入口/前向指针澄清，旧封存报告不覆盖。当前plan/checkpoint/progress已给v2。新增修订交付继续精确引用新版本 | accepted |
| I18 | L1定向验证1；L2定向验证 | 真实producer字段形状/原历史只读证据可作映射对照，不能把旧2GiB失败当新生产通过；owner JSON canonical规则、外部/Python形状、源码哈希按实际写出方核。不运行producer/PG/finite | accepted |
| I19 | L1定向验证2–5；L2定向验证 | 对F01–F08补真实形状及非synthetic seam正负控，保留reason和外层pins；F07生产code-object严格inverse及变异控制；新reader共有差异/反向pins核。不是新增强制测试数量或再次全域重跑 | accepted |
| I20 | L1/L2进入prefix条件 | 独立delta ACCEPTED+root唯一静态接受launch_authorized=false；每lane原root release/upstream/controls/R4/reserve/coordination/fresh准入及原caller链，逐批接受解锁。3GiB无生产保证。E4 | accepted |
| I21 | L1未审范围；L2静态限制 | Oracle未实跑/未核全部私有pins，附外源码缺席不是新缺陷；其建议须由实施和独立审计取证，不冒称Oracle已接受全WP1或未来生产 | accepted |

无未解决的双路分歧。F07为单路但root已实证，不因仅单路而忽略。F08是root根据L1定向检查建议发现的具体冲突，单独列明归因。

## 执行修订边界

原最小源码范围增加 **`m1_b1_resolutions.py` 的具名design inverse**，不允许覆盖旧691或改其他业务比较器。source/closure及七域依实际变化重取新身份；旧f27/v2保留历史且不得再封为最终新包。原WP1a实施者在新的资格子目录完成F07；WP1b实施者只改私有F01–F06/F08及必要反向pins，最终seal等待新的源码资格交接。未启动prefix，故没有生产机会消费或需要重跑生产。控制失败可有限修复、保留attempt；不新增full finite/PG调用。

新delta封存后由原非实施者独立核对变化、控制、反向pins及reserve影响；不重开已证未变域，也不再做泛化Oracle review。root核精确输入后才签静态接受。新源码若出现超出本条的必要业务修改，实施者须报告具体冲突。
