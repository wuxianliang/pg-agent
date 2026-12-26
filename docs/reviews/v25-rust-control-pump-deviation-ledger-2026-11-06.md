# v25 Rust control pump — deviation ledger

**2026-11-28 当前状态：新合同 B3 PASS；本节追加 B3 registry/launcher 收尾偏差/裁决/保留登记；M1 INCOMPLETE。** B3 唯一 acceptance receipt `prompt-exports/v25-m1-b3-closeout-20261128-03/receipt.json` SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`。此前 B1/B2/旧合同条目保留不删除、不回写。


**2026-11-25 当前状态：新合同 B1 PASS；本节为 B1 资源高效收尾（S `dc73fdf` 签署，实施计划冻结字节 `0393cb606d6f24ff83894c8bff87cc796dbc85d5b5286c97bf1b48039334eed0`）的偏差/裁决/保留登记；M1 INCOMPLETE。** 此前全部旧合同 B1 偏差条目（含 2026-11-18/14/12 各节）一律 `closed_by_supersede:S(§2)`，历史行保留不删除。

| Date | Item | Baseline / spec | Treatment | Rationale and evidence |
|---|---|---|---|---|
| 2026-11-25 | 比较器命名误称（normalize.py） | S:28/D:45 草案写 “`normalize.py` typed comparators” | 签署前修订：S §3 比较器改为 `v25/harness/m1_b1_contracts.py` 的 `strict_json`/`typed_equal`/`compare_one` + `common.py` canonical 字节合同 | 代码实证 `normalize.py` 只收 `v25-normalized-capture`、无公开泛型 `same()`，不能承担 B1 语料比较；OQ4 裁决 A+三处文本修正；`normalize.py` M0 原样零修改 |
| 2026-11-25 | native 非 ignore 计数纠正 | 旧口径 “16 个非 ignore”；探针又记 “全仓 24 非 ignore” | 正式集合以 `b1_build_profile.json` 为准：5 targets、19 具名 + 3 normalization = 22，按 `--include-ignored/--ignored` 原语义执行（E3 实跑、L2 每 seed 实跑 22/44） | 不从源码 `#[test]` 计数推断覆盖；stream 运行次数不并入 native 计数 |
| 2026-11-25 | 26 对“约 25”与 B1 区域体量 | 探针记 26 个 `m1_b1_*`、旧文案“约 25”；“~31MB” gate/ B1 区域 | 逐文件退役清单取代通配/约数：实退 23 个 `m1_b1_*`（保留比较器三件套）+22 个 `test_b1_*`+2 个 gate JSON=47；“~31MB”作废；`b1_input_catalog.json`/`b1_resolution_overlay.json`/`b1_build_profile.json`/`b1_mutant_control_overlay_20261112.json` 均为新 gate 消费件，剔除出退役面 | OQ4 裁决：退役清单逐文件列名不用 `m1_b1_*` 通配；新 gate 自身消费件不退役 |
| 2026-11-25 | 共享 cache 切换与只读窗口 | 旧验收 per-batch fresh cargo home；A1 指定 cache 已失踪 | 绑定 A2 存活副本 `prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home` 及归档 manifest/receipt（`prompt-exports-archives/*.g0001`）；L2 窗口逐 seed 核 cache 身份 | archive_manifest `007246714b5f3624c31c7c1115688844a64fa1cb8ba5c933dbfd2af1075d59a9`，125 包/7,997 文件，`Cargo.lock` digest `4fb7b146…` 全链不变，`before_equals_after=true`；无逐 seed 复制 |
| 2026-11-25 | rustup 探测一次性自动安装 nightly | 合同要求外部 IO/联网为受控例外，探测应离线 | 登记为离线边界偏差（一次性，E1 工具链准备窗口；保留不抹除）；其后全部构建/回放用 pinned stable 1.96.0 | 最终 receipt/build-record 工具链行绑定 `/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin` 的 cargo/rustc/rustdoc SHA（`fec239e6…` 等）且命令全 `--locked --offline`+`sandbox-exec deny network*`；nightly 未参与任何被验收执行 |
| 2026-11-25 | L2 第 1 次失败（cache duplicate size） | `--phase l2 --seeds 0,25` 应一次通过 | fail/exit 1/8.70s/0 seeds；根因 `CACHE_INVENTORY_ENRICHED_ROW_DUPLICATE_SIZE`：`cache_inventory()` 对含 `size` 的 enriched 行重复传 `size` 关键字 | receipt `6755e229b605e738c0fb85cd71402c9f40025822434f5ec9e42337f3ef9eb0d0`；有界修复（保留全部输入字段、`size`/`index_sha256` 精确 typed 相等、拒绝不匹配、不 mutate 输入）+原失败路径正控 PASS（recovery-record `005e1c82…`）；不自动重试，按授权新候选重跑 |
| 2026-11-25 | L2 第 2 次失败（orchestrator plan-pin 漂移） | pinned 私有输入在 candidate prepare 后不可变更 | fail/exit 1/6.21s/0 seeds；根因 `b1_actual_pin_closure_drift`：orchestrator 在 prepare 后编辑本实施计划，非 Rust/语料语义失败 | receipt `3089a54e8029f9a0effc967fa9fae22065ecda3ba1675a533d9483c49370b292`；具名登记协调偏差；计划冻结 `0393cb60…` 并重 prepare 后进入第 3 次；不重复删除、不子集、不自动重试 |
| 2026-11-25 | L2 第 3 次失败（overlay schema 不匹配） | gate 应消费冻结 overlay 行 schema | fail/exit 1/274.40s/0 seeds；根因 `complete_l2_overlays` 假设 `required_proof_ids` 键，冻结 real-producer overlay 行实际为 `business_acceptance`/`executed_corpus_bindings`/`H42_replay`/`double_H9`/`corpus_bindings`/`native.codec.*` | receipt `e18e3540dfaf14cf9f70b53d0133a8d92f6b0862084fd8b0adb4187f9b286fa2`；schema review `prompt-exports/v25-b1-schema-review-20261125-01/review-packet.json` 定位；按实际冻结 schema 修复并新增 schema 回归（4 负控全拒）与 6 个 overlay/schema 自测行；恢复候选（manifest `44ba183b…`）随后被闭包候选（`472b98f1…`，+5 回归 pin）取代，均逐个退役 |
| 2026-11-25 | 最终 41/41 回归 | §3.5 要求 harness 自身失败路径覆盖 | fake-child 表驱动自测 23 行（E3）→35 行（cache 修复）→**41 行全绿**（每行 actual==expected，PG/provider=false）；新增 cache_enriched_size/index_sha256、overlay_missing_required_proofs/preclosed_proof_rejected/binding_loss/codec_not_executed、schema_artifact_unbound_path/pin_drift 族 | 最终 L2 receipt `harness_self_tests.count=41`，`l2_schema_regression` 4 负控（seed_counts:0/command_count/overlay:B1.RESOURCE.004/seed_summary:25）全按约拒绝、`ephemeral_receipt_removed=true` |
| 2026-11-25 | CODEC overlay 无 corpus 绑定 | 六 overlay 需各自实际执行见证 | `B1.ORDER.CODEC_INVARIANCE` 冻结 `bindings=[]`；按 manifest 注释必须以 native `B1.NATIVE.ORDER` 证明、无 corpus 绑定；E3 先闭 native witness，L2 双 seed 后闭完整 overlay | 最终 receipt `overlay_witness_complete=true`、`no_complete_overlay_closed=false`、六 overlay 全 `CLOSED_NEW_CONTRACT`；不以案名猜比较字段 |
| 2026-11-25 | 新合同预算单位（二进制） | D 开放项：MB 十进制/GiB 二进制未定 | owner 记录 `prompt-exports/v25-b1-e0-20261124-33121b607070/owner-approval-budget-units-20261125.json`（SHA-256 `d5374c99…`）定案：全部新合同 MB/MiB=`2^20`、GiB=`2^30`，不改已签署 D 字节 | receipt `budget_high_water.limits.unit_policy=binary_for_all_new_contract_MB_MiB_GiB`；实测 359.96s≤1800s（两 seed 合计）、证据 8,563,542B≤512MiB、child RSS 峰 414,580,736B（B1 不设 RSS 门）、scratch 全回收 |
| 2026-11-25 | retained PG 双拼写对账（OQ1） | 两代文档拼写不一致：`/private/tmp/v25-m0-pg-9vt2fhf` 与 `…9vt2qfhf` | 双行拆分：运行时责任行按 `observed absent / cleanup provenance unknown` 关闭；证据责任行 `referenced directory absent, not reproducible` 保留不关闭；不写 cleanup PASS | E0 同时点对两个精确拼写实测目录/postmaster/socket/lease；`oq1-test-e.txt` `35de1df6…`、`oq1-ps-correlated.txt` `dec6de85…`、`oq1-lsof.txt` `c1944aea…`；PID369/PID926 与 qid1907/r18f 历史未知不受影响保留 |
| 2026-11-25 | helper-identity A 窗修改保史（OQ2） | S:47 “fresh exit0、59/59” vs 11/23 记录 0 runs/exit null | 按 A 无条件保史：两时点观察均保留（不视为字节矛盾）；先行 `v25:` WIP 提交 `6f01f0c`；E3 独立观察实跑 59/59，不 gate 保史、不构成 B1 义务 | 批准链 `owner-four-local-commit-path-approval-request.json`（`0b04330e…`）；E3 receipt `oq2_helper_observation.cases=59`、PG=false、网络审计钩子拒网 |
| 2026-11-25 | 四提交分区与未跟踪工件（OQ3） | 非里程碑内容不得入 closeout | 四本地提交获 owner 逐路径批准：签署 `dc73fdf`（S+D）、历史 `c2363f2`（4 份 11/23 记录）、WIP `6f01f0c`（helper 单路径）、closeout 55 路径（47 删+8 新/更新）；R17 两份 11/16 candidate JSON、根目录 `declared=…` 脚本、`prompt-exports-archives/**` 一律不提交保持未跟踪；本实施计划按批准保持未提交 | `e0-first-three-local-commits-20261125.json`（`1809cee5…`）逐提交验父验路径；`owner-four-local-commit-path-approval-request.json` excluded_from_all_four 明细 |
| 2026-11-25 | pin 行为迁移（`m1_b1_identity.py` → 新 gate） | keep-set 依赖：catalog 从 `m1_b1_identity` import ROOT/CATALOG/pinned | 迁入 `v25/tests/test_b1_contract.py`，`m1_b1_catalog.py` 单行 import 改指新模块（闭包证明后 `m1_b1_identity.py` 随 47 路径退役）；等价性由负控（路径/symlink/size-SHA/stat 漂移拒绝）+manifest 完备性执法 | 批准条件明文：迁移必须落在 `test_b1_contract.py`+单行 catalog import，任何其他模块路径需 owner 重批；E0 批准链与最终 receipt `source_control.approved_modified=[v25/harness/m1_b1_catalog.py]` |
| 2026-11-25 | PGNUM 两角色 overlay 保护 | `b1_mutant_control_overlay_20261112.json` 为 pgnum 两角色冻结权威 | 列为受保护输入不入退役面；`pgnum_as_helper` 按 `EQUIVALENCE_POSITIVE_NOT_DETECTION` 正控+zero-case 负控（`pgnum_semantic_mismatch`）双角色执行；mutant 构建一次、双 seed 各实跑、隔离 scratch 不动真实工作树 | 最终 receipt `mutant_equivalence_positive=1`、每 seed `mutant_semantic_detections=3`；`mutant_builds.legacy_validation={count:0, module:…, status:LEGACY_NOT_PRESENT}`（旧模块已退役，交叉核验仍入 receipt） |
| 2026-11-25 | 退役保留例外与 history 未知 | 47 退役为闭包证明后的精确清单 | 三份 M1-P0 保留：`v25/gate/commands_m1.json`（`4a193064…`）、`contract_inventory_m1.json`（`08b86d8c…`）、`scenarios_m1.json`（`cb902ab3…`）；E4 闭包证明其为 M1-P0 仍消费输入；qid1907/r18f 历史未知保留 | `owner-revised-approval.json` `retained_M1_P0_exceptions`+`closeout_plan={47,8,55}`；删除记录 `deletion-record.json` `618f885e…` 47 命令全 exit 0、未暂存至 closeout |
| 2026-11-25 | 旧 `b1_acceptance=false` 与新 receipt 两域 | 旧合同域与断合同域不同权威 | `v25/gate/b1_execution_plan.json` 保持 `b1_acceptance=false`（历史语义，不新增新合同字段）；新合同唯一机读权威=`v25-b1-l2-receipt`（`format=v25-b1-l2-receipt`、`contract=new`、`identity_variant=manifest`、`b1_acceptance=true`）；无旧证书迁绑、无历史 PASS 回写 | 旧域 SHA `d6b32ebc…` 未动；新 receipt `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`；S §7 注记明确两域分离 |
| 2026-11-25 | S 标注后 report-only 例外（Oracle 两路裁决 A） | 计划 §3.1/§6.1 步7：include 身份三段等于 receipt；S 的 PASS 注记允许在 receipt 后；回退文本要求 report-only 文件非 gate 输入 | 标注后 S 全文 SHA-256 `26bd560df02d3a0305a54e857c84bd19c163124d9bec3556790b92ca8df6348c` 为 report-only 增量：前 8,593 字节与签署字节（`6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8`，blob at `dc73fdf:S`）逐字节相等、S:3 不动、仅追加 §7；`S_SHA256`/manifest/gate/冻结计划/receipt 全部保持测试字节不刷新；S 是私有输入故“非 gate 输入”条件字面不成立，由 git 签署 blob 锚替代；post-PASS 树上不重跑 gate（S pin、HEAD `6f01f0c`、worktree 形状均不满足 `verify_source_control`）；验证以 receipt 回读、三段 blob 核验、签署前缀核验替代；未来任何 gate 运行=新候选+新 L2 | 收到 receipt `9b935e45…` 绑 manifest `472b98f1…`；刷新 gate/manifest 会令 PASS 描述未执行字节，需重 prepare+新 L2，Oracle 双路一致拒绝；export `prompt-exports/oracle-review-2026-11-25-165245-new-chat-218382-c448.md`（2 lane 完成、Gemini lane 失败） |

**2026-11-18 当前状态。** 用户批准 E11 2→4 GiB 资源修约；与整个 worker 生命周期峰值度量一致，非新 runtime delta。原证/失败和回归字节冻结保留；新候选 qualification 与独立接受待完成，**B1 UNVERIFIED / M1 INCOMPLETE**。

| ID | 合同 / 偏差 | 状态 / 处理 |
|---|---|---|
| DEV-M1-E11-LIFETIME-RSS-4GIB | E11 whole-worker ru_maxrss 上限 2147483648→4294967296 B；仅声明/常量两行与具名规范追加，其他 guard 和产品语义不变 | USER_APPROVED；IMPLEMENTED；QUALIFICATION_PENDING；历史失败不改判；详[修约](v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md) |

**2026-11-14 B1 预算修约（`DEV-M1-B1-RSS-3GIB` / `M1-ADJ-B1-RSS-3GIB-20261114`）。** 当前 B1 owned（含 live foreground parent）与 inner group RSS 上限统一为 **3221225472 B（3 GiB）**。这是具名资源预算修约，不是第七 runtime delta；六 delta、产品语义、比较器/expected、Q 条件、P 机会与历史失败均不变。旧 2147483648 B 原 bytes/pins 保留，不追溯改判。实现与 test/profile/reader 同步仍 OPEN；新批次/机会待下一份 Oracle 具名计划界定。权威修约：[B1 RSS 3 GiB 修约与 supersession 索引](v25-m1-b1-rss-3gib-amendment-2026-11-14.md)。

| ID | 合同 / 偏差 | 状态 / 处理 |
|---|---|---|
| DEV-M1-B1-RSS-3GIB | B1 owned（含 live parent）/inner RSS 预算 2 GiB → 3 GiB（3221225472 B）；仅资源边界，非产品语义 delta | AMENDED_DOC_ONLY；IMPLEMENTATION_OPEN；NO_NEW_OPPORTUNITY；历史 2 GiB 原证保留 |

**2026-11-12 PAUSED_BY_USER。** 最终739/`8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`，本轮四harness交付已核原body/顺序/735metadata及39files3dirs封存；不是实现控制PASS。controller缺仓库导入路径ModuleNotFoundError/exit1、8计划child全未启、未修未重试。新增2MiB facts误限已移除，全部原events/比较器/资源及验收集合保持，无产品语义或第七差异；qualified seal和实际RSS仍未证。原R21 RSS/cleanup UNKNOWN和所有失败保留。A1–A4 PASS，B1 UNVERIFIED/M1 INCOMPLETE；所有已派pair终态，不启动full/PG或后续阶段。详[暂停及失败原因](v25-m1-b1-pause-and-failure-analysis-2026-11-12.md)。

最新M1：B1内存生命周期提案已独立核合（58files/两owned0/7结构/284保持），静态收尾AttributeError及原RSS失败、cleanup UNKNOWN保持，不授整轮全绿。接受四B1 harness窄实施：原比较器实际计算body保持、完整readset/会话/候选/命令绑定的同次事实复用与catalog lexical释放、ORDER matrix-only；A3原fchmod ctime显式before/post，晚消费者完整post身份。原全部覆盖及资源门槛不变，无产品语义/六delta变更，不构成第七差异。新实现与实际内存仍待验证，当前无full/PG权限；B1 UNVERIFIED/M1 INCOMPLETE，详resume顶部。

最新B1：R21首full真实资源FAIL保留，738/27a未变；RSS2747531264超原2GiB、worker-15，原cleanup PermissionError/UNKNOWN不追认clean/2，最终1。failure-core02/artifacts01独立0核266命令与双根工件；core01协调全局数字替换误改日期路径失败保留。PG未启已交还、当前组gone/原close缺席空cwd保留；全差分/native及三个mutant proof不拼完整PASS。原pair仅只读内存生命周期方案，正式门槛/范围/旧比较器/normalizer不变，无ROOT实施或新一般review。两更早失败full及launcher已完整核验归档回收、当前inputs前后同，历史失败未删除。B1 UNVERIFIED/M1 INCOMPLETE，详progress顶部。

最新B1-R21：REAL_TARGETED_COMPONENT_VERIFIED_FULL_OPEN。738/27a真实30命令/两role与真正verifier已独立core03 actual0，artifact01 actual0全核主14749files3160dirs/launcher44files1dir及125包7997源；不新增产品差异，不改原6634业务expected/607义务/6679断言，旧float1 recipe仍NOT_PASSED。协调core01错误import、02排序重建错误及两producer静态收尾失败原样保留。首套同候选pgnum-control-full-20261112-01已续派，全部原完整义务/资源/清理保持、预期284命令，唯一PG owner仅本批；最终双fresh完整未验收。B1 UNVERIFIED/M1 INCOMPLETE，无ROOT修/retry/pack/Git写，详progress顶部。

最新B1-R21：具名控制材料纠正已实现并局部独立核合，新738/27a47760；七owned Python0/70检查、736原metadata/全部Rust与外部工具不变。旧float1 recipe仍NOT_PASSED，新负零仅专属负控、全部业务expected不改。delivery02全档独立0，01协调误读index.result失败保留。源码/证据mode分界及未运行worker清理/退出分层已修正，旧草稿保留；唯一fresh定向组件现已派出，真实检出尚待，双fresh完整仍OPEN，不新增产品有效差异。B1 UNVERIFIED/M1 INCOMPLETE，无PG owner/Git写，详progress顶部。

最新B1-R21：协调接受测试材料纠正（实施OPEN），非新增有效产品差异。原float1三端相等、旧recipe expected1保持NOT_PASSED/原bytes，新增负零见证仅负控专属、不改原6634业务/607义务/6679断言/旧expected/六delta。C/b1-pgnum-mutant-proposal-independent-01实际0核主manifest c700b68e9677805fc43a3b582714720e6bcd56ae030375f9582d0e190b647647/五owned命令0/16结构检查；三准备失败含>32MiB显示缺完整stdout保留，非整轮全绿。两ROOT路径窄实施已派，真实正常Rust与原Python相等及同一mutant检出仍待；其后同候选双fresh完整不减。B1 UNVERIFIED/M1 INCOMPLETE，无PG owner/无Git写；详细scope见progress顶部。

最新B1-R21 OPEN：原float_1 PGNUM mutant负控目标在当前合法H与PGNUM显示scale两端完整输出相等，首fresh full737/4671正确以b1_mutant_semantics_not_detected/UNVERIFIED退出2，原失败不得回填PASS。C下261命令/nested/全档/当前保护面和后验诊断独立0，PG未启/RETURNED；原runtime无caseID，目标定位只属协调重建。R21仅定向方案已授，不ROOT/不改旧recipe-matrix-expected/不暗换target/不降低检出；须保6634业务集合及float_1正控，给具名受控新overlay/manifest代次与真实H!=PGNUM负控。方案尚未验收或实施，不新增批准差异。B1 UNVERIFIED/M1 INCOMPLETE。

最新：R20窄修新737/46716729源码、独立控制、pair交付均核合，57控制0/14负控/6634映射/6639synthetic结构；主manifest bf20b25db4fca4d46b03fbf26b754a175bbadfa4377228a8c83d55390d788dc4。父侧0644 seal exit1和生成SyntaxError明确保留；原no_new_unexpected_failure仅57控制域限定，不追认为封存全绿。唯一首套新case-ref-assertion-full-20261112-01已续派、PG owner仅该批，原门槛/全部义务不变，无批准差异或历史结果覆盖。R20双fresh完整验证仍OPEN，B1未验收，M1 INCOMPLETE。

2026-11-12最新：B1-R20 accepted/open：首fresh full737/8d3在assertion_case_id:44自然KeyError，原记录无key/caseID；独立诊断发现70条冻结case_ref规格，内存最小严格绑定分支后全PURE6634映射正确，三负控拒绝。该70及firstkey是后验重建，不回填原记录。仅授权原pair的suite窄修和无PG本地控制，冻结矩阵/期望/原request_ref/case_id/其余源保持；新candidate仍需双fresh全量，未批准差异。

R18已有首套实际测量独立核合（19native+三ignored、depth64/512/1200、duplicates1/64/256及H/J），完整验收OPEN。257命令/nested、全部工件和6634差分已核；PG未启动/RETURNED，mutants/回归/overlay/receipt未到，B1未验收/M1 INCOMPLETE。native01协调误假设输出同行失败保留，02仅修审计；原观察路径typo与numeric_exit UNVERIFIED限定保留，历史失败未改。

2026-11-12最新：B1-R19已IMPLEMENTED_LOCAL_VALIDATED_FULL_OPEN，737/8d3cdf88…；局部facade保持完整B1闭包，仅精确source-drift转换并隔离旧detector bookkeeping。C/b1-a4-detector-reason-delivery-independent-02实际0核主158files27dirs/候选8files4dirs/失败seal16files1dir及原raw；六控制0/16checks不掩盖生成SyntaxError及seal child /bin/ps EPERM退出1，旧失败和取消证据均原样。协调delivery01因Python无os.listxattr失败保留，02仅改用现有archive_xattrs。首套新fresh full已授864A12AD及唯一PG owner，同737/8d3冻结，无ROOT改/自动retry/第二批/pack/restore/Git写；原完整义务和资源期限不减。R18与B1双fresh验收仍OPEN，A1–A4 PASS，M1 INCOMPLETE，不构成批准差异或部分PASS拼接。

2026-11-12最新具名B1-R19 accepted待修：真实B1Inputs.check对source漂移报b1_source_drift，未改A4 detector原nested reject期待a4_source_drift，协调实际复现a4_detector_wrong_reason:SOURCE_DRIFT（C/b1-public-reason-detector-reason-diagnosis-independent-01 actual0）。因此有限取消原public-reason full01，不将独立控制诊断伪装为full自然失败或已经执行detector。主/launcher完整工件、163命令/163nested与68片4342部分两端覆盖已独立核合；原cleanup.group_exists PermissionError/all_registered_gone=false保留，当前组gone不回填原成功。PG未启/owner RETURNED。原864A仅B1 m1_b1_pg.py具名detector facade窄修，完整B1闭包/default checker与其他错误不变、原A4/Rust/旧期望不改；实际边界和新737身份待独立核后新fresh full。R18未测量，B1/M1仍未通过，无新豁免、无删除失败或降低资源/验收。详见progress最新段。

更新2026-11-12（后续）：辅助segmented01的两处重复path私有索引错误已定位修复，原FAIL保持；segmented02实际因256MiB证据容量中止，2294原侧已比、64仅response、4340未比，独立核2004files333dir/121命令/84采样/124组gone。完整原requests633943540bytes已独立重建计量，超辅助预算；不改旧上限、不追认PASS。辅助预检不作为冻结计划额外门槛，后续直接按既有6GiB正式full重做全部原侧/Rust、负控及回归，不缩范围或拼partial。原864A获public-reason-full-20261112-01及唯一PG owner，无ROOT修/retry/第二full/新review；B1/R18未验收、M1 INCOMPLETE，详见progress最新段。

更新2026-11-12：B1参考适配器误把内置UnicodeEncodeError.reason诊断作为公共reason的问题accepted并窄修；737/c628304fa2a06312c45efb9c89dc402718e0acad5e0d159d354a059825db9fbc，独立source/真surrogate与12异常边界实际0，其余736metadata/1447external-Python保持。pair原侧准备触15s期限actual-15，清理成功但0/6634；准确内部停点未知，不改预算、不把超时当业务拒绝。旧result空unexecuted是无plan回退，原bytes保留，另精确补充全部6634未执行；新私有分片预检保持原15s/1800s/256MiB等边界。协调controls01/import及delivery01–03/schema误设失败、producer私有seal生成SyntaxError原样保留，后续仅修协调审计并独立核全档，不改生产PASS/FAIL。历史full失败及R18实际未测仍OPEN；A1–A4 PASS，B1未验收/M1 INCOMPLETE。详见[B1对账](v25-m1-b1-review-reconciliation-2026-11-11.md)与[progress](v25-m1-orchestration-progress-2026-11-09.md)。

更新2026-11-11：A4已同691/47425f4b候选两套fresh完整验收，R01–R11全部accepted / VERIFIED_TWO_FRESH_FULLS / unresolved=false；**A4 PASS，M1 INCOMPLETE**。正式receipt SHA `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`，见[A4 Result](v25-m1-a4-result-2026-11-10.md)。旧归档依赖遗漏失败、所有E系列失败及原review一lane失败继续保留；不改原PASS/FAIL。full03独立比较器fchmod导致224成功journal ctime变化，逐字段映射SHA `28bd409338e6fb91189ff07688f041b1790134612a14af27d0d0bccf1f38037f`，内容/其他字段不变；full04使用私有副本比较，原lstat全同。RSS硬限不生效、launcher未独立监视xattrs等限制不改写为成功能力。归档迁移由原包/manifest/恢复映射及当次身份绑定，非假装历史inode相等。六delta最终产品路径、B1–G和B3真实资格仍待，不以A4局部通过关闭整个M1。

更新：2026-11-08。状态：**M0 COMPLETE**。最终receipt SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`；27项主检查、1365样本、19继承命令及当次M4 34项全部通过。六个生产目标差异仍归M1。

| ID | 合同 / 偏差 | 状态 / 处理 |
|---|---|---|
| D-LEASE | 宿主墙钟、三算子/取整差异 | CAPTURED；v5/deltas/D-LEASE与W6记录三算子/±24h；目标修复归M1，不修改Python |
| D-RECOVER | legacy命令计推进 / fair envelope | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-TOKEN | legacy/fair conflict记录差异 | CAPTURED；legacy当前token与fair原token的真实冲突轨迹，目标修复归M1 |
| D-NOIO | legacy未补finished | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-ERROR | 异常分类/owner停止 | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-TOOLLEASE | 工具紧前lease准入 | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| DEV-M0-1 | baseline日期与matrix/ledger日期不同 | 依原计划命名 |
| DEV-M0-2 | common/probes/generator/fixture等新增文件 | 全部M0专职模块已实施；未修改v24 |
| DEV-M0-3 | M0仅六窗口py→py可达性，完整2×2归M2 | 已实施READY/SIGKILL/新PID/外呼计数检查；最终结果见完整receipt |
| DEV-M0-4 | TS不类型检查、esbuild单mjs | 用户已批准；六语言制品/四operation/guard均已实施，TS不声称类型检查 |
| DEV-M0-5 | `pg_jsonb_text(-0.0)` 输出 `-0.0`，真实 PG18.4 `jsonb::text` 输出 `0.0` | CONFIRMED；`v25/vectors/v5/canonical/pg_jsonb_pairs.json` 保留双侧字节并以真实PG为准；不修改v24，M1前须具名修订 |
| DEV-M0-6 | W0拆出anchors.py和fixture.py | owner/历史校验独立封装，不改v24；开发检查通过 |
| BLOCK-M0-CACHE | 原rsproxy索引不可解析；既有crates.io索引可解析但归档不全 | RESOLVED_BY_R13；25个旧缺口及Decimal新增6个归档均按lock checksum受控预取，125包新闭包离线lock/fetch/build通过 |
| BLOCK-M0-DECIMAL | pricing有quantize/ROUND_HALF_UP/Python Decimal上下文 | RESOLVED_BY_PROBE；bigdecimal 0.4.11 + 显式兼容层36个Python↔Rust差分case通过，完整pricing向量仍归W4 |
| DEV-M0-7 | R13 将一次性依赖准备与正式离线验收分离 | 用户于2026-11-07批准；新lock SHA-256为fa331244…0825b8，准备与验收证据分离，不视为完整W8通过 |
| DEV-M0-8 | R14 将失败即停窄化为依赖链停步 | 用户于2026-11-07批准；W1/W2可先行，W7须先完成W2相关合同核查；共享PG串行，严重完整性失败仍全停 |
| DEV-M0-9 | W7称service reader应拒绝，但50_permissions.sql:58-75向v24_service授予九个reader EXECUTE | RESOLVED_BY_R15；用户于2026-11-08批准分层合同。九reader EXECUTE、内部授权、A/B foreign、malformed、advance和COMMIT/ROLLBACK→IDLE均实测通过 |
| DEV-M0-10 | fair-three独立fixture初始化SQL的比较顺序 | r4明确scope-local setup_lanes保留全部call/return和lane内顺序；raw保持全局原顺序；pump visit/claim/journal/dispatch不重排；不是新增运行时delta |
| DEV-M0-11 | macOS不允许sandbox进程再次sandbox_init | capture后端独立guard；测量backend继承owner同profile（仅私有PG Unix例外），不带DB/provider凭据并记录profile SHA；不以环境标志代替父进程实际sandbox-exec |
| ENV-M0-1 | 完整验收-04在M4 scope teardown出现跨事务时间反转 | macOS `timed`在同秒成功`settimeofday`回拨85.897088ms；SQL约束拒绝25.914ms逆序，原receipt保留INCOMPLETE。相同源码独立19/19及M4 34/34重跑通过；不改v24/OS配置/约束，完整验收-05新目录27/27、19/19及M4 34/34通过。私有诊断`v25-m0-clock-diagnostic-20261108-02`，不是新增pump行为delta |

新候选lock含bigdecimal 0.4.11，125个外部包的离线fetch/build和36个Decimal差分case已在 `prompt-exports/v25-m0-w8-preflight-20261107-06/` 通过；它不是M1 Cargo.lock。六语言制品与跨语言guard已在 `prompt-exports/v25-m0-w8-backends-20261108-11/` 通过，W7已在 `prompt-exports/v25-m0-w7-clock-20261108-07/` 通过。W0–W11已在最终`prompt-exports/v25-m0-acceptance-20261108-05/`完整通过，exit0、milestone_acceptance=true、errors/unverified为空，源码before=after=current为`d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`。旧局部证据不替代本轮receipt；历史失败完整保留。DEV-M0-5已如实记录双侧字节，M1前须具名修订；六delta仍是待修生产目标，不把M0捕获验收写成修复完成。SQL_LOAD_ORDER=N/A；v24零修改，无Rust生产目录。收尾仅更新manifest外结果工件，按用户授权创建单个本地milestone commit，不push。详情见 [baseline review](v25-rust-control-pump-baseline-2026-11-07.md)。

## M1 P0 停步（2026-11-08）

| ID | 观察 | 状态 / 处理 |
|---|---|---|
| BLOCK-M1-PG-TEXT | PG18.4 对 `±1e-5`、`±1e16` 输出展开的 numeric 文本，旧 helper 保留科学计数；12 数值×2 形状中8组额外差异。legacy 批准构造/helper 摘要自洽合成 pin 匹配入口可达；5个差异 descriptor 以 PG 摘要加原输入构造被拒绝，未证生产项。v2 拒绝不覆盖 legacy | CONFIRMED / BLOCKED。依 M1 计划 §3.6 停步，需先扩充具名 PG-text/批准身份迁移修订；不是新增运行时 delta 或比较豁免。v5、六规则及历史结果保全 |

[M1 P0 实际记录](v25-m1-rust-contract-kernel-2026-11-08.md) 包含私有证据路径、重跑命令和修订建议。仅合成批准对象，未发现或迁移真实生产批准项；Rust/IPC/readiness 与完整 M1 验收未运行。M1 INCOMPLETE，未暂存、未提交、未推送。

2026-11-09追加：**M1-ADJ-PGNUM-20261109 / DEV-M1-1范围扩展：SPEC ADJUDICATED，BLOCK-M1-PG-TEXT仍OPEN。** [完整裁决及对账](v25-m1-pgnum-adjudication-2026-11-09.md)采用独立PG精确来源/scale、Python/J隔离和旧批准兼容门禁；不新增D-PGNUM/ignore，不以新codec放行旧拒绝，不迁移旧DB/slot/pin/journal。新增19词法/6真实生命周期调查记录位于[调查报告](../analysis/v25-m1-p0-pg-identity-investigation-2026-11-09.md)。Oracle L2完成、L1断流失败；计划/总设计日期化修订，原M0/v5/六规则保全。raw driver/v6/schema/完整差分/负控未实跑，不能将规范修订记为P0解除或M1完成。

同日有界复核已补清P0临时探针/reference与正式Rust产品差分的分期、最低24格和原14命令映射，见完整裁决§7.1/8/10。另记当次环境证据缺口：baseline复查exit1，W0.historical所需两个冻结历史receipt在`/private/tmp/v24-m4-*`下缺失；不变更anchors、不补造凭据、不称当前M0全绿（详见裁决§11）。此缺口不是新增运行时delta，也不改写历史验收。

2026-11-09后续登记 `M1-ADJ-ANCHOR-RECOVERY-20261109` 及有界review收紧 `M1-ADJ-ANCHOR-HISTORICAL-ONLY-20261109`：两个原件已在主项目保全归档按精确SHA找到并原bytes恢复，原34项/source/日志链均核验；缺证问题RESOLVED_BY_EXACT_RECOVERY，旧exit1保留。原baseline完整exit0，新增显式M1 pre-a1保全15检查/47负控exit0。仅historical_exact启用，替代来源和正式m1 phase未启用；无新M4、无DB迁移/第七delta。[完整Result及逐项对账](v25-m1-anchor-recovery-result-2026-11-09.md)。BLOCK-M1-PG-TEXT仍OPEN，完整P0/正式M1尚未通过，未暂存/提交/推送。

## M1 P0 修复后附录（2026-11-09，P0放行时记录）

**P0技术修复/参考验收完成；协调者最终文档一致性核验通过，P0-only已放行。M1 INCOMPLETE。** 不回填已哈希规范或早期FAIL。当前候选632文件aggregate `cfcf2f02c3cc0662dce0b38576265f69e4f27454a459bde65450a8a1c57c25a2`；final-03精确15命令全部exit0、identity before=after=current。协调侧已独立核验命令/退出码、30份stdout/stderr size/SHA和完整当前identity。

| ID／事项 | 当前状态／处置 |
|---|---|
| BLOCK-M1-PG-TEXT / DEV-M1-1 | P0_REFERENCE_VERIFIED / P0_RELEASED。PGNUM具名合同由24,672数值、完整批准矩阵、旧reason/阶段及1e-5仍拒绝实证；并非改变旧helper或生产批准。正式A2/A4/B3同corpus产品差分仍待，不据P0宣称整个产品阻塞已解除 |
| M1-P0-REVIEW-REPAIR | 有效Oracle的32条主张逐项accepted/rejected，原unresolved清零；完整snapshot重验、revision历史、secret/pipe、manifest规则/责任、实际runner拒绝、实际profile、SQL见证和源码闭包修复。无新工程规范裁决、无第七delta |
| M1-P0-ZERO-EVIDENCE | 用真实镜像/argv/hash、继承deny-exec白名单/拒网、native fork-child exec/UDP控制、raw kernel sensor及PG日志推导本次ZERO。fixture fork允许且另计；不把declared_*或closed布尔当测量，不声称任意hostile native安全 |
| ENV-M1-NOTE-TRACK | 当前Darwin NOTE_TRACK返回ENOTSUP/45，证据保留；采用原审查允许的OS约束/可验证封闭执行集替代，不提前C4 |
| ENV-M1-P0-VALIDATION-LOOPS | 精确profile最初缺pg_config/bash、已删除scratch镜像、二进制公开URL误报、metadata git误入strict窗口及killpg/EPERM等实际失败均保留；修复后重冻并完整final-03回放，没有吞错或拼接旧PASS |
| M1-P0-V5-COUNT | 按既有具名裁决30payload业务审计＋index完整性=31物理文件，3,606业务映射/21负控通过；原v5和六delta不变 |
| A1以后／完整M1 | NOT STARTED。正式workspace、HostDb、六语言launcher、owner/IPC及G完整14主命令/19继承/当次M4待新session；M1保持INCOMPLETE，不触发milestone提交 |

[独立P0 Result](v25-m1-p0-result-2026-11-09.md)列O1–O8/V1–V5、实际exit和证据SHA；[逐项对账](v25-m1-p0-new-modules-review-reconciliation-2026-11-09.md)保留有效审查生命周期与原表副本；[handoff](v25-m1-p0-handoff-2026-11-09.md)供新session直接使用。保护面零diff、无新SQL/SQL_LOAD_ORDER=N/A、无暂存/commit/push/main切换；本附录在aggregate外。

## M1 A1 附录（2026-11-09，当前）

**A1 PASS；M1 INCOMPLETE。** 上文P0放行时A1 NOT STARTED及632文件身份保留为历史；当前A1候选648文件，aggregate `8a98230dee3c56088683391fa54068d6889082722e105f36044f10afc17084d6`。下列为实现/证据修复，不新增运行时豁免，不改变六delta。

| ID／事项 | 当前处置 |
|---|---|
| M1-A1-O3-LOCK | 正式lock独立离线生成且验收重生逐bytes相等；125外包version/source/checksum与批准probe完全相等；live全图125节点=probe，gate97节点=独立六根批准recipe。无新包/feature或下载 |
| M1-A1-INPUT-CLOSURE | 一次新增源码review两lane完成；解包源码未绑定、复制时替换恢复、环境工具配置与精确gate核对缺口均修复。每batch新home，125包7,997文件对批准archive校验并逐命令复核；新A1 source/build身份独立于P0 |
| M1-A1-BUILD-LIFECYCLE | 构建owned group timeout/cancellation/关pipe后代清理实跑；独立kernel退出见证及错误清理反例通过。稳定异常、部分发布repair_required及不覆盖现场通过；不冒称B2/C4产品进程验收 |
| M1-A1-REVIEW | 19条主张逐项accepted/rejected，无未解决项；初版虽构建通过但未放行，修复后同候选全量重验，再由协调侧独立复跑。两套控制各39项exit0，build exit0 |
| M1-A1-RUNNER-BOUNDARY | 正式workspace触发旧M0 guard，当前原runner exit1/零产品命令；P0历史exit2不作当前证据。旧M0合同/anchors保持，独立M1 runner接线留G，不临时挪走Rust目录或放宽门禁 |
| M1-A1-FAILURE-HISTORY | 原临时缓存消失后从既有归档恢复离线输入；祖先Cargo配置拒绝、kqueue测试观察器接口误用及开发失败证据保留。最终批不拼接旧PASS |
| M1-A1-REMAINING | A2及后续未启动；PGNUM产品差分、正式HostDb、真实六语言launcher、provider/owner/IPC/compat和14主命令/19继承/当次M4仍待。两binary为refusal骨架，M1整体不放行 |

[A1 Result与精确证据](v25-m1-a1-result-2026-11-09.md)、[19项审查对账](v25-m1-a1-review-reconciliation-2026-11-09.md)、[下一阶段交接](v25-m1-a1-handoff-2026-11-09.md)。原632个P0源文件、v24/M0/v5/六delta/normalizer/旧probe/锚点保全；无新SQL/SQL_LOAD_ORDER=N/A，无真实provider。本轮是M1内部A1，无暂存/commit/push/amend/main切换。

## M1 连续推进附录（2026-11-09，最新）

用户已授权从A2连续推进至G。**A2 IMPLEMENTING／未验收，M1 INCOMPLETE**；历史A1停步声明不限制当前授权。

| ID／事项 | 当前处置 |
|---|---|
| M1-A2-CANDIDATE | 新pair实施独立A2 source/build闭包，A1身份只用于开工核对；尚无A2放行，不以P0 reference或骨架PASS替代 |
| M1-A2-CODEC-COVERAGE | 协调者实施中发现并要求修正merge语义、J混合错误优先级、ignored／空输入PASS歧义、reader默认深度profile与PG拒绝后的Python/J分域覆盖；修复与全量实跑仍待验收 |
| M1-A4-EARLY-CAPABILITY | 15边界独立重跑exit0及完整原始身份核验；仅早期能力通过，SQL错误可能先于RFQ，取消保持Poisoned；正式HostDb不得以本地布尔代替协议证明 |
| ENV-M1-DISK | 独立探针先后磁盘floor／PATH失败已保留，成功批次单列。约2.4GiB仅支持受限A2批次；未降低fixture标准、未删除历史证据，完整M1资源尚未解决 |
| M1-CONTINUATION-REMAINING | 正式A4、A3/B/C/G及14主命令、19继承、当次34项M4待；无新运行时豁免，不改变六delta或旧M0门禁，无阶段commit |

见[A4独立Result](v25-m1-a4-driver-probe-result-2026-11-09.md)、[协调进展](v25-m1-orchestration-progress-2026-11-09.md)。未暂存/提交/推送或修改main；SQL_LOAD_ORDER=N/A。

A2首批candidate-01差分FAIL／6项保留，修复源码freeze为`aad242f9…`但Rust未重建；小型检查不代替PASS。新增scope唯一一次双lane review已完成，[全主张对账](v25-m1-a2-review-reconciliation-2026-11-09.md)明确accepted／rejected／unresolved，协调者已实跑8项反例确认包括2^-24最短表示缺陷。原pair正修accepted项；PG指数阈值的记忆性异议已被固定18.4源码和原corpus反证，未修改规范。未增加运行时豁免；资源不足时继续纯源码工作，完整Rust验收仍待。

M1-CLARIFY-HELPER-RESOURCE-20261109 已[具名登记并逐条核证](v25-m1-helper-resource-clarification-2026-11-09.md)：H完整UTF8成功域作字节对照，RecursionError为资源失败，实际必需case仍阻断。不同profile不合并；不按资源结果缩集合、不设cap、不新增产品错误或第七delta。未回写冻结计划/PGNUM/v6，新增文档由pair登记新manifest身份。R01真实模块小探针24,872项零差异；另258编码项修正协调者期望后2项仍待实际profile核验，不能把小探针执行exit0当产品PASS。当前约1.8GiB，完整修复构建仍被资源门槛阻断。

最新 [A2修复/阻塞Result](v25-m1-a2-repair-result-2026-11-09.md)：662文件新source `2ee0b6ef…3412b073` 独立核验稳定，R02实际scanner/错误构造预算修复后同258模块case零差异。协调者完整入口已真实尝试，exit2／a2_disk_floor，224,813请求准备后cache复制前free仅约1.83GiB；Cargo/产品命令0。未降低floor、删除现场、改写旧规范或把25,210 H oracle观察计为产品差分。A2 UNVERIFIED/M1 INCOMPLETE，资源解除后须fresh完整构建和独立验收；pair均已收尾，无暂存/提交/推送。

## M1 A2 放行闭环（2026-11-10，当前）

**A2 PASS，M1 INCOMPLETE。** 662文件aggregate `113d1092b486e4cc78caba3368b25a81bbbd659281e6671d04b14b63bde94b91`；pair与协调者独立fresh完整构建各224,813真实Rustcases零差异，精确集合/请求/响应/期望相同、source/Python before=after=current。旧FAIL/UNVERIFIED保留为历史，不撤销、不拼接。

| 条目 | 当次处置／剩余边界 |
|---|---|
| ENV-M1-DISK | 用户释放空间后实核约20.1GiB，保持原2GiB/1GiB floors；两次fresh完整入口均0。原a2_disk_floor现场保留，不删除历史证据 |
| M1-A2-REVIEW-REPAIR | 原唯一review全部accepted的A2修复已依实际build/corpus/负控关闭，无A2 unresolved；原R05b/R12/R19/R20 rejected保持，冻结对账不回写，新Result记验收闭环 |
| M1-A2-FRESH-LINT | 本轮candidate-02真实clippy101；仅canonical.rs两处等价is_multiple_of修复，新source113d…后全新home/target重跑，保持-D warnings |
| M1-A2-WRAPPER-HISTORY | candidate-01外层拒网误阻本地正控，Cargo前exit1；更正私有wrapper，不改产品/guard。协调者policy探针漏PATH也保留失败，以全新目录修正；pair私有audit误用记录保全 |
| M1-A2-HELPER-BOUNDARY | 25,210必需H观测无资源失败，全部成功bytes作Rust差分；诊断profile不合并，22负控通过。B3真实调用上下文及HR-N4/N5未借A2授资格；无第七delta |
| M1-A2-IDENTITY | 644个A1文件逐size/SHA保全，仅4个批准shared hooks/lib/M1 manifest演进＋14新增。125外包/7,997源文件与archive核对，批准Cargo marker单列；136日志独立hash |
| M1-A2-RELEASE | 放行工件 `prompt-exports/v25-m1-a2-resume-coordinator-20261110-01/closeout-02/coordinator-a2-release.json`；[独立Result](v25-m1-a2-result-2026-11-10.md)/[handoff](v25-m1-a2-handoff-2026-11-10.md)绑定当次身份、命令与全部Done when |
| M1-REMAINING | A3、正式A4、B/C/G及14主命令/19继承/当次34项M4待。binary仍骨架；旧M0 guard未变；无阶段commit，无Git写入，完整M1未放行 |

## M1 A3 journal 放行闭环（2026-11-10，最新）

**A3 PASS；M1 INCOMPLETE。** 新676文件aggregate `2d1b2eef9279c776e52f67a6a4fcb4d231a9474a5b714850f35e937400fdc77c`，candidate-10及独立fresh完整批次各762 journal＋224813 A2全部实际零差异；旧367输入、A2原bytes与668归档保全。完整事实及全部review项见[A3 Result](v25-m1-a3-result-2026-11-10.md)，不回填旧规范／旧审查时点。

| 条目 | 当次处置／剩余边界 |
|---|---|
| M1-A3-REVIEW | 唯一双lane review accepted在最终新候选逐条闭合，原rejected保持；真实原worker发现两种terminal无outcome缺失，专属闭集修复且实际bytes差分，不放宽所有payload |
| M1-A3-READER-WRITER | 历史read保持原开放域；产品host全扫描及observed四event专属闭集，generic六event旧append为gate-only；不发明command schema，不增加第七delta |
| M1-A3-FAILURE-HISTORY | 01–05/07–08失败全保留；06程序PASS但review未放行，09程序PASS但五exec0755另记权限FAIL；10全新修复批次，不改旧receipt/退出码或拼接 |
| M1-A3-EVIDENCE | 39内命令／批、180外部＋8内嵌日志、183artifact边界观测／批独立核对；五exec0700，四弱权限测试目录显式保留；两个response从执行后立即绑定 |
| M1-A3-FAULT-LIMIT | close为RAII实际释放后的模拟报告错误；zero没有实际write，flags明确。poison前后metadata/bytes结合IO wrapper/trace核证，不以metadata单独证明无read；C2必须停止writer/owner |
| M1-A3-AUDIT-HISTORY | 协调私有审计先后误用A2四helper数及外层logs字段，失败分别保留；按实际A3一helper／两outer格式纠正后audit-final-03 PASS，产品／期望未改 |
| ENV-M1-DISK-CURRENT | 两批A3和终验后当前约3.1GiB，已请求再释放20GiB或scratch；继续源码工作，保留原floor、历史证据和全部corpus，不以资源缺失计PASS |
| M1-A3-RELEASE | 协调根`prompt-exports/v25-m1-a3-coordinator-20261110-01/closeout-01/coordinator-a3-release.json`，source／6份收尾文档按bytes封存；后续新阶段新identity |
| M1-REMAINING-CURRENT | 正式A4、B1–B3、C1–C5、G及14/19/当次34仍待；A4新pair在root源码实施但尚未构建／PG，B1准备完成、仅私有源码草稿未整合，均未放行。产品仍Python、两binary骨架、旧M0 guard保持、无阶段Git写动作 |

SQL_LOAD_ORDER=N/A；v24／M0／v5／六delta／normalizer／pricing保护面不改，live仅编译，无provider或PG启动。

A4审查登记：final-02为691源aggregate `1f3936a8fe5a6aa04a06b5e7d6389561bf1de4d1a9d8bdb39d11436763bcb958`；static05 exit0不构成Rust/PG验收。唯一最小lint实际复制预检secret_bytes/exit1，Cargo0；失败691源可重建、9805现场文件/日志均独立核hash保留，原scanner未改。一次scope审查1lane完成/1lane失败，R01–R11全部accepted/OPEN，见[A4对账](v25-m1-a4-review-reconciliation-2026-11-10.md)；隐式prepare多RFQ产品阻断及其他harness/cleanup/秘密缺口须在新候选修复实测，不登记行为豁免。协调审计01误用fmt日志schema的KeyError保留，新02按真实schema通过，仅保全审计。完整双batch空间规划至少13GiB，目前约4.37GiB，禁止删历史/降floor；A4及M1仍INCOMPLETE，未暂存/提交/推送。

续行登记：A4 DB ASCII发送需保原dict首插入序／lastwins，以免混合非法值首SQLSTATE被排序改变。协调者授权仅在canonical原parser消费点补只读metadata/view，旧三encoder／接受域／结构equality不变，完整回归与PG首错尚待；此为合同保真修复，不新增行为差异豁免。四项duplex控制及五项原Python发送oracle已独立核验，仅局部观察。B1私有02与B2只读准备交接完成并核工件，234次求和观察仅PYTHON_ORACLE_ONLY，Rust0，仍UNVERIFIED；54条B1记录仍带必需工作。当前源码不冒用A2/A3历史aggregate；完整A4及后项受资源预算／实际执行约束，M1 INCOMPLETE，详见[实时进度](v25-m1-orchestration-progress-2026-11-09.md)。

| 续行条目 | 实际处置／剩余边界 |
|---|---|
| M1-A4-REPAIR-STATIC | 修复源86484…dc05f/691；独立fresh static exit0、精确小控制及原日志核证。R01–R11 IMPLEMENTED / FULL_VALIDATION_OPEN；没有Rust/PG放行 |
| M1-A4-COPY-ORDER | 后续明确追加单次有界lint在复制身份exit1，18路径/size/SHA全同、仅索引7/8/9排序错位。旧失败9930工件保全，Cargo0；仅A4自有override修复，不动旧m1_build/validator、不降低集合/字节标准 |
| M1-B1-DRAFT03 | 228私有文件、607义务/6679断言/6634ID、72原Python观察及13组件child独立核；未整合/编译，5731原expected及全部Rust仍必需 |
| M1-B1-RESOURCE | 深enum原compile RecursionError保留；按既有helper-resource§2.5对账该新增调查无冻结business绑定，仍须保留607义务/输入/expected/诊断检测，不设统一cap或覆盖原失败。RESOURCE.009实际caller资料现已核，正式接线与Rust仍待，B3 NOT_GRANTED |
| M1-COORDINATOR-AUDIT03 | 首版B1审计漏4个authority增量casefile，误断言903；失败01保留，02从全部六文件重算6634唯一ID后通过，未改产品/期望 |

完整A4空间预算/PG hold保持；静态或文件保全核对不是milestone PASS。A2/A3历史release不变，M1 INCOMPLETE，无阶段Git写动作。

| 最新续行条目（2026-11-10） | 实际处置／剩余边界 |
|---|---|
| M1-A4-CURRENT | 当前691源aggregate `cdf576ab7e39592baf6a4315d87e99f000a3a024205e87de36564a460d937287`，全原bytes重建及pair/独立static两批已核；R01–R11 IMPLEMENTED / FULL_VALIDATION_OPEN，非阶段PASS |
| M1-A4-LINT-HISTORY | 历史9c38排序修复后真实graph/lock/fmt0、Clippy101/len_zero；当前cdf576只作等价!is_empty修复，edition2024 fmt0，但新lint在复制隔离home后floor exit1，Cargo未启动。保留原FAIL与10334工件/19nested命令/38日志，不拼接旧候选PASS，无当前成功build/binary身份 |
| ENV-M1-DISK-LATEST | 恢复实测free约2.71GiB，完整双批预算至少13GiB；不复制新cache/降floor/删证据。无PG owner或fixture；小型lint授权不解除full hold |
| M1-B1-CALLER-EVIDENCE | 68原Python观察、728项监视身份/profile、42份H原bytes/9组双H独立核过；405旧私有文件不变。仅资料对账，B1未整合/编译，5731原expected和全部Rust仍未执行 |
| M1-CHECKPOINT-DOCS | [A4 Result](v25-m1-a4-result-2026-11-10.md)、[handoff](v25-m1-a4-handoff-2026-11-10.md)、[B1检查点](v25-m1-b1-source-checkpoint-2026-11-10.md)与进度/README/matrix同步；全部pair Completed，无阶段暂存/commit/push或main操作 |

14主/19继承/当次34 M4未执行，无完整M1 receipt，不新增行为差异豁免。上述资源与资料核查不会回写冻结规范/历史结果。

| 同日后续进展 | 实际处置／剩余边界 |
|---|---|
| M1-A4-DRIVER-LINT | cdf576新lint101发现driver两处弃用AsyncFd::new及single_match/while_let_loop；固定Tokio安全合同已核，仅driver最小修复并注明owned File fd lifetime，未allow lint/改feature/dep。新691源14b8e7185097fc2785bd055dfddc7e7b5327d70b55b726af30bf3aca9580faf0；新entry/15内部命令均0，协调者完整工件/命令/源链审计exit0，仅CLIPPY_ONLY，无行为豁免 |
| ENV-M1-RESOURCE-RESUMED | 实际free随后增至约16.18GB，满足原13GiB双批规划；协调者明确解除full hold并派原A4 pair首个完整batch。原fixture2GiB/command1GiB/guard/deadline及全corpus不变；唯一PGfixture所有权串行，独立第二批未启动 |
| M1-A4-HISTORY-PRESERVATION | cdf576新101批10995工件及14b8新lint0批11054工件分别独立核；不拼接不同候选PASS。早期checkpoint的8份公共文档原bytes另存-documents-archive，原receipt不改写。协调audit初版receipt locator schema误判保留，修正新02完成，产品/期望不变 |

历史启动记录的RUNNING现已结束：14b8首full实际exit1于helper bootstrap，39此前命令达预期及五产物/A2-A3回归独立核过；真实A4 PG未开始。R01–R11 FULL_VALIDATION_OPEN；B/C/G、14/19/当次34仍未完成，M1 INCOMPLETE，无阶段Git写动作。

| 新发现 | 当前处理与剩余验证 |
|---|---|
| A4-E01 进入失败保全 | 旧retained=true但实际runtime不存在的失败事实保留。仅A4子类在继承异常清理前置保留，receipt核实际存在；另写O_EXCL终态记录区分正常删除。新691源4b5d14cbfb8a6b3b4bddaeebde1b3528c989f74f426efb058c2719a3d73c8320，两条harness变化；pair与协调者fresh static均0，18新增控制通过，真实full仍OPEN。 |
| A4-E02 uv上下文 | 五纯import对照已证worktree独立venv缺pgembed；未来outer显式固定批准UV_PROJECT_ENVIRONMENT并记录允许路径/hash。不改旧fixture或安装包；新实际PG启动仍待。 |
| A4-E03 临时计量 | helper启动前发布私有ownership记录，outer按可信root/owner/inode计实际runtime，路径消失只观察、终态核实际清理/保留。旧批未计临时路径的限制不追认；新full实际计量仍待。 |

协调独立证据：`prompt-exports/v25-m1-a4-coordinator-20261110-02/bootstrap-retention-independent-audit-01/result.json`，691源/18owned及原日志已核，结果仅STATIC_AND_RETENTION，不是A4/M1放行。

A4-E04：full02真实PG日志明确42703，fixture误将runs.owner_fiber_id写为fiber_id；经原schema/start调用独立核证，accepted唯一suite.py join修复，无产品SQL/schema变化。新691源6942199bf6fba3f14750b95b5893a737c207b8de92c4463c878ac976d5e63344，协调者fresh static exit0。E01/E02本轮已实证进入失败保全/批准uv上下文可启动PG，E03实际runtime纳入监视；不把局部实证冲销full02 FAIL或R01–R11 FULL_VALIDATION_OPEN。后续PG-only只诊断，不拼接旧构建授A4 PASS；两fresh full仍强制，M1 INCOMPLETE。原失败、缺失现场限制、index metadata漂移及准备目录/tmp偏差均保留。

A4-E05：6942的PG-only01实际exit1，原canonical_json返回str，suite.py:286缺UTF8转换即.hex()。accepted最小修复已由原源码和4项实际无PG复现核证；诊断42logs/1211工件/实际失败runtime与PG停止已核，但229/27/24672未完成。用户要求暂停，原pair以STOPPED_INCOMPLETE结束，E05尚未实施/新修复目录未创建、source仍6942/691。全部child已结束，未删除测试/证据、未stage/commit/push；M1 INCOMPLETE，[明日恢复提示词](v25-m1-resume-prompt-2026-11-10.md)已保存。


## 2026-11-26 B2 wire/process 合同收尾偏差台账（只追加）

| 条目 | 记录 |
|---|---|
| E4 验收漏项 | 候选 1 验收时未核 E5 所需 phase 入口（lifecycle/l2 为 E1 期故意 stub `b2_lifecycle_not_enabled_in_preflight`/`b2_l2_not_enabled_e1`），E5 首跑即阻断；已由 §3.7.2 防再漏机制（义务对照表+stub 审计+入口可达自测）闭合，漏项如实入账 |
| gate 缺陷①（WIP2 前修，owner 批准） | lifecycle RSS 采样：符号 `proc_pidrusage` 不存在（macOS 实导出 `proc_pid_rusage`）→采样线程死亡令 `ps -o rss=` 回退不可达→UNVERIFIED fail-closed（receipt `b2_lifecycle_rss_unverified`）；修复=符号纠正+per-call 容错+偏移校准 32→64（`ri_resident_size`，200MiB 受控子进程对 `ps -o rss=` 钉死）；裁定为恢复 §3.7.2 既有裁决语义，非新 OQ |
| gate 缺陷②（裁决 untitled-69DFC4） | candidate 比较 reference_closure 不对称恒拒（`b2_candidate_state_drift`，候选 2 正式 prepare 首触发）；修复=`require_candidate_block`（extra 恰={reference_closure}/子集/逐键等/无 KeyError）+C4 顺带修（closure 空列表/行数未核）+C1–C8 合成自测+C6 scratch 演练；红绿证据红 `0c3f564e…`（WIP2 字节 live+合成+formal receipt 三重）/绿 `39fa9e80…` |
| gate 缺陷③（WIP4+owner 扫描令） | C7 kind 翻转负控状态依赖（候选态 `dict(record, candidate_kind='candidate')` 退化无操作）；扫描结论：2 处同类（套件 C7+演练两翻转）转 opposite idiom、3 处登记不改（C2 合成对/演练正链 require/run_l2 验收=构造或生产判定）、零残留；C8 绊线扩展比较站点 6==6/翻转站点 4==4；扫描记录 `prompt-exports/v25-b2-e5d-scan-record-20261126-01/scan-record.json` `e4ee1ec6…` |
| OQ⑥ 两次日期化修订 | 恰一 WIP→恰两 WIP（§3.7.2）→四 WIP 链（untitled-69DFC4 步骤 4）；每次扩链逐次 owner/Oracle 授权（WIP2/WIP3/WIP4 各自批准）；R2 count 2→3→4、序=[WIP1..HEAD]、每提交恰一 parent；R5 逐段 `diff-tree --no-renames -r --raw` 比 status+path+mode（blob 排除为裁决明文） |
| 候选保全 | 候选 1（manifest `db260a83…`/build-record `dd213e46…`）、候选 2（`d3bae8d9…`/`d40ed97b…`）字节副本标 `SUPERSEDED_BY_E4B` 保全于 `v25-b2-e5b-supersede-record-20261126-01/`，保留不删、不转候选 3 证据 |
| owner 亲执行清理 | `/private/tmp` 九路径 B2 残留（~460MB，最大 `v25-b2-e1-compile-check` 310M）owner 亲自删除；space-record 增补 `763c4ce5…` 记「owner 亲执行，无剩余可删」；4GiB floor 全程未触 |
| 预算修约 | fake-child L0 内部上限 10s→30s（裁决 C 套件使实测 16.2s，×2 余量、fail-closed 保持） |
| 词表残留（登记不改） | manifest `identity_variant='development'`、`b2_authorization` E2 阶段文本、replay 内部 receipt `-dev` 词表、profile `development_only`——均在 WIP 授权集外或裁决明令保留；receipt 本体为权威 |
| 显示瑕疵 | gate main() stdout 摘要行硬编码 `b2_acceptance=False`；E5 receipt 本体 `true` 已封印为唯一机读权威，摘要行不涉证据、不涉 gate 字节（候选 3 冻结后不改） |
| 2026-11-25 Oracle 后端不可用史 | B2 计划正文由协调者亲笔成文（溯源见计划 §1）；半途 Oracle 草稿 `prompt-exports/oracle-plan-2026-11-25-211244-…` 仅作参照（Failed-partial lane） |
| 红阶段废弃尝试 | C1–C3 首插 preflight 于 NameError 处中止（结构性：preflight 必然 dev 态、candidate 分支不可达）；已字节级回退至 WIP2 全等（git diff 空），mandated red 以 harness（live+合成）+已封 formal 失败 receipt 形态产出 |


## 2026-11-28 B3 registry/launcher 合同收尾偏差台账（只追加）

| 条目 | Baseline / spec | Treatment | Rationale and evidence |
|---|---|---|---|
| DEV-B3-SCOPE-RUST-PG | kernel/D 广义无歧义 lifecycle 覆盖 | B3 只证六语言孤立目录与 registry/launcher；Rust+PG lifecycle 不在 B3 scope | scope exclusion exact：`LANG-LIFECYCLE/rust_pg` handoff `C2`/`M1-LANGUAGES`；不据此闭合整体语言族 |
| DEV-B3-COMPILE-FAIL-SPLIT | compile-fail 义务需固定负控且不污染 Cargo discovery | fixtures 放置 `v25/tests/fixtures/b3_compile_fail/`，由 gate 显式 rustc metadata 编译 | exactly E0277/E0451；无新增 crate/manifest/Cargo.lock 变化 |
| DEV-B3-ATTESTATION-SCHEMA | M0 schema frozen | B3 使用新增 `artifact_attestation_m1.schema.json`；M0 `artifact_attestation.schema.json` bytes 不动且非 B3 validator 输入 | schema SHA `e02329d1…`；受控分离已入账 |
| DEV-B3-RUN-ONCE-VISIBILITY | kernel/D 文件不在 B3 内增补 | B3 只在 gate/ledger 记录实际 bounded `run_command`、process/launcher visibility 证据，不改 kernel/D bytes | G 收口阶段负责文档增补；无隐式语义扩大 |
| DEV-B3-GIT-WIP-CLOSEOUT | 首条 authorized Git-write chain | 本地 branch + WIP1 + owner-authorized defect WIP + closeout；receipt 绑 WIP head 而非 closeout head | 无 amend/reset/force/push；closeout 五路径精确 |
| DEV-B3-PUSH-DEFER | AGENTS 默认 push | owner G11 另行裁决；本切片明确不 push | push decoupled，未配置 upstream |
| DEV-B3-VECTOR-INDEX-STALE | `v25/vectors/v6/index.json` canonical pg_numeric metadata stale | pinned bytes不改；登记 metadata inconsistency | actual canonical pg_numeric size/SHA 与 index recorded size/SHA 不一致；B3 消费真实 pinned bytes |
| DEV-B3-APPROVAL-SOURCE-NAME-HYPHEN | registry metadata 使用 hyphen 名称，tracked 文件为 underscore | 不改冻结 bytes；登记命名不一致 | `approval-source.json`/`bootstrap-approval-source.json` metadata names map to tracked underscore files |
| DEV-B3-R-CELL-RECORDED-REPLAY | R-cell live-reader provenance 结构要求 | owner G1(f)/G6 批准 Option 1：`recorded_registry_replay` + precise handoff | rows 32/R16/accepted10/rejected6 exact；live reader readback handoff `C2`/`M1-SQL` |
| DEV-B3-ESBUILD-TRUST-ROOT | TypeScript trust root 应可复现 | owner-attested esbuild 0.28.2 pin；非 canonical-tarball trust root；`type_check=not_performed` | binary SHA `10b6243d…`，version exactly 0.28.2；不声称 TS typecheck |
| DEV-B3-PUMP-REGRESSION-HARNESS | owner ruling needed for harness meaning | 回归=`cargo test --workspace --no-default-features --features gate-fake --locked --offline`，冻结 B1 A2 input，A4 replay 由 runner shim 排除 | guard deny network + deny-read `/Users/wxl/.cargo`；37/0/24 across 18 sections，Cargo.lock unchanged |
| DEV-B3-PROCESS-IO-PATH | WIP1 frozen list initially excluded production `process_io.rs` remediation | owner message 5 per-path retro-approval | close host descriptor/RSS remediation required by real S7 evidence；已入 WIP1 |
| DEV-B3-S4-ATTESTATION-PATH | WIP1 frozen list initially omitted required `b3_s4_attestation.rs` | owner message 6 per-path retro-approval | path SHA `faccbeaf…3ab5`；已入 WIP1 |
| DEV-B3-EXEC-WITNESS-WIP | first WIP1 exec witness lacked per-native lifecycle binding | owner message 7 authorized named defect repair WIP within six-path ceiling | commit `23d6240…` exactly six paths；Go/Rust/Swift witness now lifecycle-SHA bound |
| DEV-B3-BUDGET | conditional budget revision | NOT ACTIVATED | 实测总时长/evidence/scratch/RSS 均在冻结预算内；无预算修订 |
| DEV-B3-NUMERIC-CONSUMPTION | conditional numeric-consumer downgrade | NOT ACTIVATED | 所有 in-scope registry/replay consumers named and implemented；无降级 replay claim |
| B3-LIM-REGISTRYREVISION-MATCH-RECEIVER | planned API spelling `Registry::match_*` | implemented as immutable captured revision `RegistryRevision::match_*` | profile `api_name_deviations` + S2 reuse ledger registered；no other API rename claimed |
| B3-LIM-TS-TYPECHECK-NOT-PERFORMED | TypeScript type checking not part of owner-attested esbuild path | explicit `type_check=not_performed` | 不声称 type safety/typecheck acceptance |
| B3-LIM-TS-ARTIFACT-PATH-COMMENT | S4 artifact byte hash depth-sensitive | command shape unchanged；esbuild relative source-comment path depends on outfile depth | artifact byte hash differs for declared path-comment reason；不是语义放宽 |
| B3-LIM-RUN-COMMAND-BOUNDED | full B2 incremental-drain/process-group copy not reused verbatim | bounded timeout/byte-cap simplification | registered simplification；process lifecycle evidence still exact within B3 scope |
| B3-LIM-MISSING-TOOLCHAIN-PARTIAL | all missing-toolchain stop paths ideally positively exercised | compile-fail/static negatives pass；not every missing-toolchain path positively exercised | declared partial coverage, not hidden |
| B3-LIM-L0-CONSERVATIVE-BOUNDS | exact per-family L0 telemetry unavailable in assembled gate | use conservative upper-bound timing/scratch measurements | budget table discloses basis；不冒称 exact split telemetry |
| B3-LIM-FIXTURE-META-ENVELOPE-PID-ARGV | fixture backends originally minimal invoke-only surface | repair retains ordinary invoke result and adds ordinary meta envelope pid/argv plus bounded 1800ms hold | fixture-only disclosure required for W2b OS witness；not production backend semantics or secret channel |
| B3-LIM-ATTESTATION-TRUST-SCOPE | attestation is complete trusted-build fact record only within declared schema | does not claim compiler/runtime sandboxed as business child, xattr/security verification, or runtime-byte coverage | S4 validators enforce these limitations explicitly |
| B3-LIM-UNIX-POSITIVE-CONTROL-GUARD | narrow Unix literal allowance unavailable/unsupported | Unix positive uses control-only broad remote Unix-socket allowance | production inet deny-network profile unchanged；control guard not used as production proof |
| B3-HARNESS-FORMAL-RUN-01-SETUP | first closeout-03 nested formal runner attempt | failed before any gate phase because orchestrator subdirectory layout absent | preserved as harness setup evidence; `formal-run-02` is sole candidate execution evidence; not a product failure |


## 2026-11-29 C1 provider/history/pricing 合同收尾偏差台账（只追加）

| 条目 | Baseline / spec | Treatment | Rationale and evidence |
|---|---|---|---|
| DEV-C1-TZIF-CARRIER | 原计划要求固定 PyPI `tzdata` wheel carrier | owner 2026-11-28 具名批准 host-derived archived 2026f Asia/Shanghai TZif bytes | carrier SHA `64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6`；meta/manifest/receipt/closeout 均声明不是 PyPI wheel |
| DEV-C1-SCENARIO-TARGET | M1 scenario target rows 指向 `v25/tests/test_contracts.py` | 不创建 shim；receipt 机械标 `unbound:test_contracts.py` / `GAP-SCENARIO-TARGET` | gap handoff 给后续 G/C2 系列；C1 不用虚假目标冒充 scenario 验收 |
| DEV-C1-SYNTHETIC-ORACLE | synthetic controls 无独立第三方法 oracle | receipt 标 `synthetic_oracle=reference_only`；只作 reference/Rust 二方差分 | frozen v5/B0 仍按冻结 oracle bytes；不以 synthetic 二方一致冒称三方验收 |
| DEV-C1-LIVE-HTTP-COMPILE-ONLY | live-http target 需证明 feature 隔离 | compile/configuration/target-selection evidence only | `live-http` probe 编译选择正确；无真实 provider、网络、PostgreSQL runtime claim；guard canary denial errno=1 |
| DEV-C1-CARGO-CACHE-MUTABLE-METADATA | 计划明确直接绑定 approved `CARGO_HOME` 并离线 locked 构建 | 125/125 locked `.crate` members 与全部普通 cache 文件纳入 semantic identity；仅 `.global-cache`、`.package-cache`、`.package-cache-mutate` 作为 Cargo mutable metadata 显式豁免并记录 | direct `CARGO_HOME` 是计划固定形状；`.global-cache` 内容索引漂移不等于 crate semantic drift。before/after semantic identity 同 `e49d9e72…`，mutable drift=true 已入账 |
| DEV-C1-FULL-REGRESSION-RUNNER | B3 owner-ruled regression 形状需适配 C1 harness=false driver | 沿用 frozen A2 input 与 A4 skip shim；新增仅 bare-cargo-context 的 `c1_contract_driver` skip | C1 driver authoritative execution 已在 candidate L2 以 owned input/output 跑 282×2；skip 只避免无参数 cargo harness 误调用，不减少合同覆盖 |
| DEV-C1-S4-FIXTURE-PACKED | B3 S4 tests 需要私有 evidence，当前工作区已 pack | closeout regression 前从 approved archive（archive 本身只读消费）解出 `evidence/` 子树到 prompt-exports | 恢复后 full regression 135/0/24；早前 evidence-absent 失败作为 harness setup history 保留，不判产品失败 |
| DEV-C1-GENERATED-TARGET-LOCAL | `v25/rust/target` 是本地误触发生成的 cache，不属于 C1 source | 不提交；identity manifest 按 generated/cache 显式排除，R8 只允许此类 generated cache | 该目录不进入 WIP/candidate payload；candidate 构建使用 evidence-local target |
| DEV-C1-PUSH-DEFER | AGENTS 默认里程碑后 push | owner 对 C1 bounded authorization 明确本地 branch + WIP1/WIP2/closeout、不 push | 未配置 upstream、未 push；任何 push 需新 owner 授权 |
| DEV-C1-CONTROLS-NESTED-ACCEPTANCE | candidate receipt 内嵌 controls object 保留 phase-local `acceptance=false` | 唯一 acceptance 信号是 top-level receipt `acceptance=true`；nested controls object 不是独立 acceptance artifact | controls candidate prerequisites 显示 `validated_for_candidate`，candidate blocking gaps 空；无隐藏失败 |
| DEV-C1-M1-INCOMPLETE | C1 PASS 可能被误读为 M1 acceptance | 明确 C1 PASS 不关闭 M1，不授权 C2–C5/G 省略 | live provider/network/PG、Rust+PG lifecycle、live reader、scenario target 等均不覆盖 |
