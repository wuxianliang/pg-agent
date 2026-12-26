# v25 M0 baseline

> **ARCHIVED / WIP — 历史参考（2026-12-26）**：本目录保留旧 V25 M0 基线及 M1 至 C2 WIP 的历史源码、测试向量和文档，不是新 V25 开发入口。新入口仍为 [V25 外部执行核心设计](../docs/designs/v25-external-execution-core-design-2026-12-06.md)。旧 Rust 实现已精选合并回 `main` 的 `v25/rust/`，仅供归档参考；C2 为未验收 WIP，M1 仍 INCOMPLETE。两个超出 GitHub 单文件限制的 fixture 不进入 main，完整历史保留在本地 bundle。


**2026-11-26：B2 已按新验收合同通过（`B2_PASS_NEW_CONTRACT`），M1 仍 INCOMPLETE。** 唯一 L2 receipt `prompt-exports/v25-b2-e5-l2-20261126-01/receipt.json` SHA-256 `f31ca3be959dd47562e0150a0c7b729079f9978804215b761ae50c9a1765635a`（`b2_acceptance=true`／exit 0／243.2s，双 seed 合计 ≤1,800s）；候选 build-record `126af0b5…`、候选 manifest `ed35636a…`、候选绑定 lifecycle receipt `prompt-exports/v25-b2-e5-lifecycle-20261126-02/lifecycle-receipt.json` SHA-256 `903ad27d…`（RSS 主法 `proc_pid_rusage` 双 PID 采样峰 16.3MiB、无回退）。WIP 链 BASE(`e2dd713c`)→WIP1(`217088a`)→WIP2(`b7641a4`)→WIP3(`637ed15`)→WIP4(`2a345259`)→closeout；OQ⑥ 两次日期化修订（计划 §3.7.2 + untitled-69DFC4 裁决）与三处 gate 缺陷修复史（RSS 符号/候选比较不对称/C7 状态依赖翻转）均已如实入台账；红绿证据与候选 1/2 SUPERSEDED 保全在案。**M1 仍 INCOMPLETE（B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待）**；SQL_LOAD_ORDER=N/A（无新增 SQL）；无 PG、无真实 provider；push 未授权。下列日期化状态均为历史，不覆盖本条当前进度。

**2026-11-25：B1 已按新验收合同通过（`B1_PASS_NEW_CONTRACT`），M1 仍 INCOMPLETE。** 2026-11-24 owner 签署 B1 验收合同 supersede（S=`docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md`，签署提交 `dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f`，S:3 为唯一签署编辑，签署字节 SHA-256 `6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8`）。新合同由[资源高效测试设计](../docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md)与[资源高效收尾实施计划](../docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md)（冻结字节 `0393cb606d6f24ff83894c8bff87cc796dbc85d5b5286c97bf1b48039334eed0`）定义：唯一新入口为单文件 gate `v25/tests/test_b1_contract.py`（SHA-256 `7b22320353de41bed8b45e6a70d31b42ea3be726725edc5ce3877b37aed55f2c`），身份载体为新增 `v25/gate/b1_identity_manifest.json`（SHA-256 `472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002`，278 个 `v25/` include + 50 私有输入 + 13 工具链身份，含 5 个回归工件 pin），`v25/harness/m1_b1_catalog.py` 的 pin 行为（ROOT/CATALOG/pinned）已单行 import 迁入新 gate。实际执行序列（W 根，exit/秒数为 receipt 记录值）：

- **L1（E2 最终，seed 0）**：`--phase replay --seed 0 --build-record prompt-exports/v25-b1-e1-build-20261125-09/build-record.json --evidence-dir prompt-exports/v25-b1-e2-full-seed0-20261125-02` → exit 0／115.71s；receipt SHA-256 `e153b4d1c16047c251ce1cc8a04026f22b5e3b9ca2deaa42104627183725049a`。6,634 语料 + 30 golden 全部回放（typed 6,633 公共比较 + RESOURCE004 诊断 1），concrete 903／leaf 5,731，driver 6,706 次执行，RESOURCE009 H 42 + 双 H 9；六 overlay 行校验、五个 corpus-bound overlay 实执行；`b1_acceptance=false`。
- **E3 最终 controls**：`--phase controls --build-record prompt-exports/v25-b1-e3-final-build-20261125-20/build-record.json --evidence-dir prompt-exports/v25-b1-e3-final-controls-20261125-22` → exit 0／110.07s；receipt SHA-256 `402a7b077bd75a333ff573f7c212a034eeda9369390a9dd94b3b336f35167e1a`。五类历史负控（pretty→canonical+LF、pin dict→path、bytes→JSON `same()`、`accepted=false` 自锁、loader 前置顺序）各带正控按 S §3.4 原样拒绝；native 19 具名 + 3 normalization（5 targets）；3 mutants 语义检出（含 `pgnum_as_helper` 两角色：`EQUIVALENCE_POSITIVE_NOT_DETECTION` 正控 + zero-case 负控、legacy 交叉核验 3）；23 个 fake-child harness 自测；OQ2 helper 观察实跑 59/59（非 B1 gate）；CODEC native witness 已闭合、corpus binding 保持空，完整 overlay 留待 L2；`b1_acceptance=false`。同批 prepare/replay 复核 exit 0／35.78s（build-record `ef73e9ff…`）与 115.39s（receipt `d8a66a90…`）。
- **E4 退役**：owner 修订批准 `prompt-exports/v25-b1-e4-owner-revised-approval-20261125-01/owner-revised-approval.json`（SHA-256 `52afeaa77a6c10bbd3221039ba9bd11b5b0ba160c980dfc6fa4603ddcff241ca`，前置 closure-prep 证据 `prompt-exports/v25-b1-e4-closure-prep-20261125-02/owner-reapproval.json` SHA-256 `7d4d7444a17bbb1ce38dbf7cfff314689fcff168f8cf35125a5b4fdbf75a2fff`）。非递归 `/bin/rm --` 逐文件退役 47 个精确路径（22 个旧 `test_b1_*`、23 个 `m1_b1_*`、2 个 gate JSON；deletion-record 全部 exit 0），保留三份 M1-P0 必需输入 `v25/gate/{commands_m1,contract_inventory_m1,scenarios_m1}.json`（闭包证明其为 M1-P0 仍消费的输入）与比较器三件套 + `common.py` + `m1_a1_identity.py` + `m1_build.py`；删除保持未暂存直至 closeout 提交。
- **L2 三次失败（具名根因，均 fail/exit 1/0 seeds 完成，不自动重试）**：① `prompt-exports/v25-b1-e5-l2-20261125-01/receipt.json`（SHA-256 `6755e229…`，8.70s）`cache_inventory()` 对已含 `size` 的 enriched 行重复传 `size` 关键字（TypeError，`CACHE_INVENTORY_ENRICHED_ROW_DUPLICATE_SIZE`）；② `prompt-exports/v25-b1-cache-fix-l2-20261125-01/receipt.json`（`3089a54e…`，6.21s）orchestrator 在 candidate prepare 后编辑本计划这一 pinned 私有输入，触发 `b1_actual_pin_closure_drift`（非 Rust/语料语义失败）；③ `prompt-exports/v25-b1-frozen-plan-l2-20261125-01/receipt.json`（`e18e3540…`，274.40s）gate 的 overlay 完成代码假设 `required_proof_ids` 键，与冻结 real-producer overlay 行 schema 不匹配（KeyError）。修复均为有界 harness 修复并以回归复验：cache 原失败路径正控 PASS、schema review（`prompt-exports/v25-b1-schema-review-20261125-01/review-packet.json`）后按实际冻结行 schema 消费、`l2_schema_regression` 四个负控全部按约拒绝、fake-child harness 自测增至 **41/41** 全绿（含 overlay/schema/cache/pin 漂移族）。工具链准备期另有一次 rustup 探测自动安装 nightly 的离线边界偏差，未参与其后任何 pinned 1.96.0 离线构建/回放，已登记台账。
- **最终 L2（E5，同 tree 双 seed）**：`--phase l2 --seeds 0,25 --build-record prompt-exports/v25-b1-wi4-closure-candidate-prepare-20261125-01/build-record.json --evidence-dir prompt-exports/v25-b1-wi4-closure-l2-20261125-01` → **exit 0／359.96s，`outcome=pass`、`b1_acceptance=true`**；唯一单行 receipt SHA-256 `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`，绑定的 candidate build record SHA-256 `956ac010…`。seed 0/25 同 HEAD（`6f01f0c…`）四份身份快照数值相等；各 seed 完整执行 6,634 + 30 + 42 H + 六 overlays + 3 mutants（每 seed 语义检出 3，构建一次双 seed 各实跑）+ native 19+3 + 五控；双 seed 语义结果与判定摘要相等（stable digest `f82e3dc4abfef38673035b9a796238fdd05985035cae13bc6758e64e0fb948b6`），448 个响应文件互异且无原始响应保留；六 overlay 全部 `CLOSED_NEW_CONTRACT`（`B1.ORDER.CODEC_INVARIANCE` 无 corpus 绑定，由 native `B1.NATIVE.ORDER` witness 关闭）。二进制预算全达标（MB/MiB=`2^20`、GiB=`2^30`，owner 记录 `d5374c99…`）：两 seed 合计 359.96s ≤1,800s；最终证据 8,563,542B ≤512MiB；build scratch 全部回收；child 峰值 RSS 414,580,736B（B1 不设 RSS 门）；`first_error=null`。A2/A3/A4 冻结引用不重跑；无 PG、无 L3、无真实 provider。
- **状态边界与提交**：旧合同 FULL1 FAILED 保持；`v25/gate/b1_execution_plan.json` 的 `b1_acceptance=false` 保持历史语义，与新 receipt 分属两个合同域，无旧证书迁绑；M1 仍 **INCOMPLETE**（B1 通过 ≠ M1 完成，B2/B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待）。S 的 B1 PASS 注记为 §7 独立结果条目：S:3 签署字节不动，注记后全文 SHA-256 `26bd560df02d3a0305a54e857c84bd19c163124d9bec3556790b92ca8df6348c`（前 8,593 字节与签署字节逐字节相等），经两路 Oracle 裁决为 report-only 例外：gate/manifest 不刷新、closeout 树上不重跑 gate，验证以 receipt 回读、三段 blob 核验与签署 blob 前缀核验替代。唯一 closeout 本地提交=55 路径（47 删除 + 8 新增/更新）；push 未授权；SQL_LOAD_ORDER=N/A。下列日期化状态均为历史，不覆盖本条当前进度。

**2026-11-18 E11 4 GiB lifetime RSS 修约已批准并实施两行常量更新。** E11 检查整个 worker 的生命周期峰值，现上限 4294967296 B；B1 owned/inner 的 4 GiB sampled-current guard 不变。正式 bootstrap 旧源码诊断已证实峰值超过 2 GiB 后即使当前 RSS 回落仍拒绝；新候选的 qualification、独立 review、空间准入及 fresh FULL1/FULL2 尚待完成。r18f consumed FAIL 保留，`m1_b1_regression.py` 字节冻结；**B1 UNVERIFIED / M1 INCOMPLETE**。详[具名修约与接续清单](../docs/reviews/v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md)。下列日期化状态均为历史，不覆盖本条当前进度。

**2026-11-14 B1 预算修约（文档阶段，`M1-ADJ-B1-RSS-3GIB-20261114`）。** 当前 B1 owned（含 live foreground parent）与 inner group RSS 上限统一为 **3221225472 B（3 GiB）**；原 2147483648 B 仅保留于历史失败、冻结计划、旧原证与私有包，不替换数字、不改 pins、不追溯改判。R02 的 P STOP / Q NOT_TRIGGERED / FULL1/FULL2 LOCKED / B1 UNVERIFIED 不变；实现与 guard/profile/reader/test 同步仍 OPEN，新批次/机会由下一份 Oracle 具名计划界定，不自动重试、不删除旧 Q 条件。权威修约：[B1 RSS 3 GiB 修约与 supersession 索引](../docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md)。公开报告：[B1 3GiB 文档修约报告](../docs/reviews/v25-m1-b1-3gib-document-revision-report-2026-11-14.md)。

**2026-11-12：已按用户要求暂停。** 当前739源/`8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`；B1本轮四harness内存修改及封存完成，独立源码/交付核合，但私有controller导入失败exit1，8计划控制全未执行，无新build/full/PG，不能宣称内存改善。所有已派pair终态，等待用户明确恢复，不自动执行下文历史派工。A1–A4 PASS，B1 UNVERIFIED，M1 INCOMPLETE；未暂存/提交/推送。详[暂停与失败分析](../docs/reviews/v25-m1-b1-pause-and-failure-analysis-2026-11-12.md)。

最新M1：B1内存提案交付已独立核合（C/b1-phase-memory-proposal-independent-01 actual0，58files/两owned0/7结构），只证明提案/输入，不是内存或B1通过。原pair正在四B1 harness路径窄实施：释放catalog生命周期、完整同次真实事实seal及matrix-only ORDER；原284命令/全部覆盖/原比较器保留，尚无新full/PG权限。A1–A4 PASS，B1 UNVERIFIED/M1 INCOMPLETE，双fresh完整验收仍待；准确约束见resume顶部。

最新：B1 738/27a首full因RSS峰2747531264超原2GiB中止，原cleanup UNKNOWN导致最终exit1，PG未启已交还。失败及266命令/双根工件已独立核合；全差分/native与mutant proof不替代完整验收。原pair仅做内存生命周期窄方案，源码冻结，正式门槛与全覆盖保持。两更早失败批次已完整核验归档回收，当前现场与输入保留。A1–A4 PASS，B1 UNVERIFIED、M1 INCOMPLETE；无Git写，详协调progress顶部。

最新：B1 R21真实定向组件30命令及真正verifier已由协调者独立核合（core03/artifacts01均actual0）；738/27a保持，两role检出及完整私有工件有效，旧recipe与所有失败保留。首套同候选pgnum-control-full-20261112-01已续派，全部6634/607/6679及原回归/native/PG/overlay强制，完整双fresh仍待。唯一PG owner授该pair仅本批。A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE；无暂存/提交/推送，详协调progress顶部。

最新：B1 R21新738/27a47760候选及七owned Python命令/70检查已独立核合；已派唯一fresh定向Rust/mutant批次，完整B1双fresh仍待。旧recipe失败及所有草稿/失败保留，业务cases/expected与Rust源码不变。A1–A4 PASS，B1 UNVERIFIED，M1 INCOMPLETE；PG无owner，未暂存/提交/推送。详细证据见协调progress顶部。

最新：B1 R21控制修正提案已独立核合（五owned命令0；准备三失败保留），已派原pair两路径窄实施。保留float1等价正控及旧expected1失败，新增负零专属负控见证；全部业务cases/expected和产品行为不变。新候选、真实mutant检出及同候选双fresh完整仍待；A1–A4 PASS，B1 UNVERIFIED，M1 INCOMPLETE。无PG owner，未暂存/提交/推送，详见协调progress顶部。

最新：B1 R20首fresh full737/4671实际UNVERIFIED，冻结pgnum mutant目标float_1在三端输出相同，比较器正确拒绝认定检出；PG未启/RETURNED。261命令、全档、6634差分及native真实测量已分别独立核合，完整B1仍待。原pair已续派R21仅定向控制修正方案，保旧语料/期望/recipe及失败，不改ROOT或重试。A1–A4 PASS，M1 INCOMPLETE；无暂存/提交/推送。

最新：B1 R20源码737/46716729与57本地控制及最终交付已独立核合；synthetic仅结构证明，父侧seal1/生成SyntaxError保留。已续派新case-ref-assertion-full-20261112-01首套fresh完整验收及唯一PG owner，完整双fresh成功仍待。A1–A4 PASS，B1未验收，M1 INCOMPLETE；未暂存/提交/推送。

2026-11-12最新：B1首套737/8d3 fresh full在断言接线处自然FAIL/KeyError。完整6634回放（6633公共相等+004诊断）、19native+三ignored及实际allocator测量已独立核合，257命令/nested及封存工件核合；PG未启动/RETURNED，后续mutant/回归/overlay未到。已续派同pair仅修70条case_ref规格的ID绑定分支，独立核新候选后再全量验证。A1–A4 PASS，B1未验收，M1 INCOMPLETE；历史失败保留，未暂存/提交/推送。

2026-11-12接续：R19局部detector适配已独立核合，源码737/`8d3cdf88…`。六控制通过，另有生成SyntaxError和封存child退出1完整保留；交付独立审计02实际0。首套同候选fresh full已续派原B1 pair并仅授该批PG所有权；全6634/607/6679/native/实际allocator及A2A3A4回归仍须实跑，成功后另排同候选第二fresh。A1–A4 PASS，B1/R18未验收，M1 INCOMPLETE；无暂存/提交/推送，详见最新progress。

2026-11-12最新：A1–A4 PASS，B1未验收/M1 INCOMPLETE。public-reason full01因协调者已独立复现B1→旧A4 detector的source drift reason不接合而有限取消，已封存并独立核合；163条命令及68片4342原expectedtyped（4341完整公共相等+RESOURCE004诊断）不能替代全6634/607/6679。原outer清理PermissionError/all_registered_gone=false保留，当前组已gone、PG未启且owner RETURNED。现同pair只修B1具名detector facade并做有限无PG边界控制，默认B1闭包/错误与原A4不改；新候选待独立核后新fresh full。没有新完整Rust/native/allocator/PG或阶段PASS，没有暂存/提交/推送；详见[progress](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。

更新2026-11-12（后续）：737/c628候选首套正式`public-reason-full-20261112-01`已派，B1及M1仍未验收。辅助预检256MiB真实资源FAIL保留，独立容量核算完整原请求约605MiB；正式full按原6GiB资源界限重新执行全部6634原侧/Rust及全部native、负控、回归与PG义务，不以辅助2294条比较代替。唯一PG owner由B1 pair持有，结束交还；独立核首套后另排同候选第二fresh。详见[progress](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。

更新2026-11-12：A1–A4 PASS；**B1 未验收，M1 INCOMPLETE**。B1公共reason参考适配器窄修已独立核合，新737源`c628304fa2a06312c45efb9c89dc402718e0acad5e0d159d354a059825db9fbc`；真实surrogate及12公共/内置边界通过。pair原侧准备子命令触15s超时，0/6634原侧请求，失败及精确pending完整保留，未转成PASS；现同pair仅分段原侧预检，资源及全量集合不变，无PG/full授权。B1完整Rust双fresh、R18实际测量及B2–G仍待；详见[协调进度](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。历史包及恢复映射保持，未暂存、提交或推送。

最新进展（2026-11-11）：**A4 DB/clock PASS，M1 INCOMPLETE**。同691/47425f4b候选两套fresh完整验收及协调者独立核验完成，各43命令、224813 A2、762 A3、三锁、24672 PGNUM、27 detector、229责任均通过；R01–R11全关闭。正式receipt SHA `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`，精确路径、源码/五产物身份、历史ctime映射及保留限制见[A4 Result](../docs/reviews/v25-m1-a4-result-2026-11-10.md)。B1正式集成准备中，B2/B3/C1–C5/G待完成；B3资格NOT_GRANTED。历史归档按需restore、使用结束后pack，全部失败证据保留，无阶段提交或main操作。下文旧阶段状态按其历史日期解释。

当前状态：**M0 COMPLETE（2026-11-08）；M1 INCOMPLETE，A2 types／codec与A3 journal已独立验收放行（2026-11-10）**，最新结果见本文末尾。M0当时完整runner exit0，27项主检查、1365容量样本、19条继承命令及当次M4 34项全部通过，`milestone_acceptance=true`；M0验收时尚无 `v25/rust/`，现已有A1 workspace、A2库与A3 journal，两个binary仍为refusal骨架。`v24/**` 保持冻结，产品缺省Python。

最终证据：`prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json`，SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`；源码aggregate `d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`（585文件，before=after=current）。1365样本含195 warmup与1170测量样本；容量只报告、不设性能阈值。历史失败及已确认的OS墙钟回拨见baseline review，均未覆盖或拼接为通过。

规格：[M0计划](../docs/plans/v25-m0-baseline-2026-11-07.md)。实际结果、容量与receipt：[baseline review](../docs/reviews/v25-rust-control-pump-baseline-2026-11-07.md)。逐项审查：[Oracle处置](../docs/reviews/v25-m0-final-review-2026-11-08.md)。

实现覆盖：

- W0：三态退出、原始bytes秘密扫描/poison、0700/0600/O_EXCL、源码身份、B-M4及历史receipt核对、私有PG18单owner与失败清理。
- W1/W2：143定义/964使用/15裸RPC的调用面，3527场景目录与合同清单。
- W3：DB/worker内部调用、registry批准、UI裸RPC、原始journal及provider/process采集；五场景×三seed×双次归一化。11个破坏负控及编码前poison验证。seed控制合成标识，调度全量性由枚举证明。
- W4/W5：当前冻结`vectors/v5`的31文件，三套canonical、journal/wire/provider/history/pricing、104/3168独立模型与六个OS SIGKILL py→py窗口。
- W6/W7：六个具名Python/Rust目标差异、九reader的LOGIN/clock/R15授权矩阵；M0记录差异，不修改Python生产语义。
- W8/W9：125包冻结候选离线闭包、36个Decimal差分、Python/JS/TS/Go/Rust/Swift六语言attestation与OS网络拒绝/Unix正控、四个真实入口缺key零创建审计。
- W10/W11：13 workload×3seed×(5warmup+30sample)，逐RPC/逻辑字节/独立RSS/进程及provider计数；27项检查、19条继承命令及当次M4完整34条的串行runner。无性能阈值。

完整验收（必须使用全新目录）：

```bash
export UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
export UV_NO_SYNC=1 UV_OFFLINE=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1
uv run python v25/tests/test_baseline.py
uv run python v25/run_checks.py --milestone M0 \
  --esbuild /Users/wxl/Projects/pg-agent/v13/pi_ports/node_modules/.bin/esbuild \
  --log-dir prompt-exports/v25-m0-acceptance-<fresh-id>
```

共享Python环境只为避免工作树相对本地依赖失效，不安装或同步依赖。exit0=通过、exit1=失败、exit2=未验证；开发脚本exit0不代表M0完成；runner的`--only Wn`永远exit2，不能生成complete。

`commands.json`的离线缓存准备源是本机私有准备目录，esbuild须显式可用；它们的精确身份和冻结lock由W8复核。用户批准的一次性crate预取与正式验收分离；正式验收全离线、OS拒网，不更改全局Cargo配置。测量child只放行私有PG Unix socket，backend继承该策略且ProcessSpec环境不含PG/provider凭据；独立capture backend单独拒网。

计划/设计/源码/命令/v5向量在最终runner前冻结。收尾只更新manifest外的README、review、matrix、ledger，保证receipt中的source aggregate仍等于提交源码。`vectors/v1..v4`和旧call_surface版本保留为冻结演进记录，只有v5及call_surface_v4参与当前门。原始tape、receipt、journal、缓存、二进制和测量样本留在被Git忽略的私有证据目录。

SQL_LOAD_ORDER：N/A（没有新增SQL）。本里程碑通过后只创建单个本地`v25:`提交；按用户授权**不push**。M0验收时M1–M3未实施；当前M1进展见本文末尾，M2完整go/no-go仍待。

## M1 开工前置（2026-11-08）

**M1 INCOMPLETE / P0 BLOCKED**。真实 PG18.4 配对发现负零之外的指数数值格式差异：`1e-5` 的旧 helper 为 `1e-05`、PG 为 `0.00001`；`1e16` 同样不同。legacy 批准构造与 helper 摘要自洽的合成 pin 匹配入口可达；实际 PG 摘要加原输入在5个差异 descriptor 上被拒绝，未验证生产安装项。按 M1 计划 §3.6 停步扩充具名修订，Rust 实现与完整验收尚未开始；M0 的历史验收结论保持。

[P0 停步记录、证据与重跑命令](../docs/reviews/v25-m1-rust-contract-kernel-2026-11-08.md)。`uv run python v25/tests/test_m1_preflight.py` 检验检测器；`uv run python v25/harness/m1_preflight.py --evidence-dir <fresh-private-directory>` 当前应 exit1 且错误含 `P0_PG_TEXT_REVISION_REQUIRED:*`，不能计为 M1 PASS。运行环境沿用上面的离线共享 Python 配置。未暂存、未提交、未推送。

2026-11-09：[新增19词法/6条真实SQL生命周期调查](../docs/analysis/v25-m1-p0-pg-identity-investigation-2026-11-09.md)与[Oracle具名裁决 M1-ADJ-PGNUM-20261109](../docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md)已登记。采用PG精确来源/scale、独立Python视图与旧批准兼容门禁；新codec不放宽旧拒绝集合，M1不迁移旧身份。M1计划§9、总设计§8已追加规范，raw driver/v6/validator/全域gate仍待实施，**P0继续BLOCKED**。Oracle一lane完成、另一lane断流失败，不称一致通过；旧8项FAIL不改写。

同日有界静态复核后，明确P0的隔离临时driver探针与Python/reference validator例外，正式Rust全corpus差分仍属后续A2/A4/B3；原14命令按完整裁决§7.1接入新增要求。检测器测试exit0；M0 baseline最初复查exit1，原因是两个`/private/tmp/v24-m4-*`冻结历史receipt缺失（详见裁决§11），该失败记录保留。

用户授权继续后，按[M1锚点恢复续裁](../docs/reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md)在主项目归档找到两份精确原件，验证原SHA/34项/32 source及各34日志，安全恢复原路径并保全当前worktree私有副本。原baseline完整复跑exit0。新增显式profile及M1保全入口最终15检查/47负控exit0，source before=after；[独立Result](../docs/reviews/v25-m1-anchor-recovery-result-2026-11-09.md)记录完整证据和review对账。当前仅启用historical_exact/pre-a1，fresh_current拒绝、m1 phase未验证，未新跑M4。**历史缺证阻塞已解除，整体P0仍BLOCKED**，正式M1未启动、未暂存/提交/推送。重跑新入口必须显式传profile/evidence-root/phase及全新evidence-dir，见Result命令；不能当milestone acceptance。

## M1 P0 修复与参考验收收口（2026-11-09，最新）

**P0 技术修复/参考验收完成；协调者最终文档一致性核验通过，P0-only 已放行。M1 INCOMPLETE。** 上述历史停步及失败不改写。本次按既有有效 Oracle 审查修复，不重复 review；全部32项主张逐项裁决，原 unresolved 清零。

当次 `final-03` 精确15命令全部实际 exit0：包括真实PG重放24,672数值、24主格16接受/8拒绝＋8额外批准格、bootstrap15正控62负控、capability24负控、汇总90检测负控/13来源负控、32项schema、30payload＋index、baseline和anchor15检查/47负控。P0当时632文件aggregate为 `cfcf2f02c3cc0662dce0b38576265f69e4f27454a459bde65450a8a1c57c25a2`，before=after=P0放行时current；当前A1身份另列下节。

协调者已独立实际核对精确15退出码与command.json、重读30份stdout/stderr的size/SHA，并确认当前完整identity对象==before==after。原始私有证据在 `prompt-exports/v25-m1-p0-repair-20261109-final`，失败/ENOTSUP轮次保留；ZERO依据真实OS约束、镜像/argv/源码闭包、native控制、raw kernel sensor及完整SQL日志推导，非静态常量零。详见 [独立P0 Result](../docs/reviews/v25-m1-p0-result-2026-11-09.md)、[32项审查对账](../docs/reviews/v25-m1-p0-new-modules-review-reconciliation-2026-11-09.md)和[新session handoff](../docs/reviews/v25-m1-p0-handoff-2026-11-09.md)。

数值/矩阵新非改写入口分别为 `v25/vectors/generate_m1.py --replay-pgnum --evidence-dir <fresh>`、`v25/harness/m1_pgnum_gate.py --replay --evidence-dir <fresh>`。汇总 `test_m1_pgnum_gate.py` 须传当轮实际 `--capability-report`、`--raw-report`；其余精确argv见Result的command.json表。环境沿用上文，fixtures串行，不加freeze、不覆盖证据。

P0放行时正式workspace/A1及后续产品Rust、HostDb、六语言launcher、owner/IPC/G均未启动；当时14产品command ID只是冻结目标，runner精确拒绝M1/exit2。A1之后的实际runner边界见下节。本次无新产品SQL/RPC/第三连接、无真实provider/依赖下载；保护面保持，未暂存/提交/推送或切main。SQL_LOAD_ORDER=N/A。

## M1 A1 workspace/lock（2026-11-09，当前）

**A1 PASS，M1 INCOMPLETE；本轮到此停止，A2及后续未启动。** 新pair实施两个crate、stable1.96.0与正式离线lock；一次新增源码review两lane完成并修复输入绑定/进程清理问题，协调者独立重新构建及两套控制各39项实际exit0。A1构建内25条命令包含预期exit101的非法feature组合和exit2的骨架refusal；live-http只编译，不运行。没有把cargo test的0业务case当A2+验收。

最终独立A1 source为648文件，aggregate `8a98230dee3c56088683391fa54068d6889082722e105f36044f10afc17084d6`，实施方及协调侧before=after相同。正式lock含125外部包+2本地包，外包version/source/checksum与批准probe完全相等；live图125节点精确相等，gate图97节点与独立批准六根recipe精确相等。原P0的632个源文件逐size/SHA保全；P0aggregate仅保留为历史前置。

验收入口为 `v25/harness/m1_build.py --phase verify --prepared-cargo-home <absolute-existing-cache> --evidence-dir <fresh>`；该入口使用每batch干净home/target，并离线重生lock核对原bytes。两控制入口/OS拒网启动方式、完整argv/exit/日志和重跑条件见 [A1 Result](../docs/reviews/v25-m1-a1-result-2026-11-09.md)、[19项review对账](../docs/reviews/v25-m1-a1-review-reconciliation-2026-11-09.md)、[下一阶段交接](../docs/reviews/v25-m1-a1-handoff-2026-11-09.md)。协调侧证据：`prompt-exports/v25-m1-a1-coordinator-20261109/independent-final-01`。

当前原完整runner在M0锚点因正式workspace存在以 `m0_production_rust_forbidden`/exit1停止，产品/继承命令均0；不把P0历史exit2冒充当前行为，不放宽旧合同。独立M1 runner/G与14主命令、19继承、当次M4尚未实施验收。两个binary仅为明确refusal的骨架；三codec、HostDb、真实六语言launcher、provider/owner/IPC/compat均待。无新SQL/SQL_LOAD_ORDER=N/A，无真实provider或下载；未暂存/commit/push/amend/切main，完整M1完成后再按AGENTS收口。

## M1 A2 起连续推进（2026-11-09，历史过程）

用户已授权协调者从已验收A1持续推进整个M1；上节“本轮到此停止”是A1历史交接状态。**A2 IMPLEMENTING／未验收，M1 INCOMPLETE**。新的RepoPrompt pair正在实现types/三codec、完整PGNUM产品回放及独立A2身份闭包。A1 aggregate仅用于开工核对，不能代表已修改的当前候选；尚无A2 PASS或完整M1 receipt。

另一个新pair完成A4固定driver早期能力探针。协调者独立重跑成功批次为15个精确边界事件exit0，并核验原11,778文件集合、size/SHA/mode及原始日志；仅 **PASS_EARLY_CAPABILITY_ONLY**，不是正式HostDb、九reader/R15/clock或A4放行。SQL错误future可能早于ReadyForQuery，正式实现必须证明实际协议状态与消费边界；cancel后保持Poisoned。见[A4探针独立Result](../docs/reviews/v25-m1-a4-driver-probe-result-2026-11-09.md)及[持续协调进展](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。

私有fixture独立复跑曾在磁盘floor前失败，另有PATH缺uv失败，现场均保留。当前约2.4GiB可用，A2仅恢复一个受限实施构建批次；独立第二构建及完整M1资源仍待保障，不降低磁盘标准或删除历史证据。后续依赖项未启动、无阶段commit；未暂存/提交/推送，SQL_LOAD_ORDER=N/A。

A2首批candidate-01实际重放136,103 case（含全部24,672 PGNUM），差分总入口FAIL／6项；协调者独立核29命令、58输出日志及精确ID集合。随后异常映射修复的小型控制通过，Rust未重建。一次双lane有界审查已完成，协调者实际复现2^-24最短表示等缺陷，原pair正按[A2逐项对账](../docs/reviews/v25-m1-a2-review-reconciliation-2026-11-09.md)修复；不重复review。磁盘现约1.7GiB，完整修复回放和独立新build待空间保障。**A2未放行，M1仍INCOMPLETE**，不能沿用任一旧aggregate宣称当前PASS。

R11另经原Python有界实测及[具名责任澄清](../docs/reviews/v25-m1-helper-resource-clarification-2026-11-09.md)：H成功bytes与批准资格分离；资源失败保留实际阶段/context，不计PASS/skip，不设统一cap，必需case仍阻断。协调者真实模块std-only formatter复测24,872唯一有限bits零差异；258项编码小探针修正期望后仍有2项未闭合深度边界待实际profile核对。以上均不替代完整Cargo产品回放或独立构建，原失败保留。磁盘约1.8GiB仍低于2GiB开工floor；A2 pair正在完成修复及新身份交接，后续依赖链尚未放行。

最新[A2修复与阻塞Result](../docs/reviews/v25-m1-a2-repair-result-2026-11-09.md)：pair已Completed，662文件候选aggregate `2ee0b6efc62e67beca3b6cec76417ba59e34c16fa1b4b1d2da8be5173412b073`，协调者独立核全对象稳定；同258项模块回放已零差异。完整A2入口实际exit2／UNVERIFIED:a2_disk_floor，准备224,813请求后可用约1.83GiB，低于2GiB缓存复制前floor；Cargo/产品执行0，无新产品build identity。失败现场和旧候选均保留。**A2 UNVERIFIED，M1 INCOMPLETE**；需要更多空间后完成新目录fresh全量构建/回放与独立验收，未放行依赖链。所有pair已收尾，未暂存/提交/推送。

## M1 A2 独立验收（2026-11-10，当前）

**A2 PASS，M1 INCOMPLETE。** 空间恢复后，pair与协调者分别在全新Cargo home／target实际完整构建并回放，同一662文件source aggregate `113d1092b486e4cc78caba3368b25a81bbbd659281e6671d04b14b63bde94b91` before=after=current；两批各224,813真实Rust cases、24,672 PGNUM、seeds0/1/25，零差异。精确case集合、请求、响应、期望一致；各29内命令含4预期非零负控、4helper及外层命令，136日志size/SHA独立核验。20stats字段与Python逐项同序，三codec、Unicode/depth/整数/首错/资源分类/原始source链和全部适用byte vectors通过。

唯一A2 review的accepted修复已按实际结果关闭，历史冻结对账和失败不回写。H固定profile25,210必需观测无resource失败，但不授B3批准资格。最终[Result](../docs/reviews/v25-m1-a2-result-2026-11-10.md)与[handoff](../docs/reviews/v25-m1-a2-handoff-2026-11-10.md)给出源码/build/driver身份、复现、逐项处置及剩余依赖。放行工件：`prompt-exports/v25-m1-a2-resume-coordinator-20261110-01/closeout-02/coordinator-a2-release.json`。

A3、正式A4、B/C/G和完整14主命令／19继承／当次34项M4仍待；两个binary仍为exit2骨架。旧M0 guard保持，未调用真实provider/PG，SQL_LOAD_ORDER=N/A。HEAD/branch不变、空暂存区；A2不是独立milestone，无阶段commit或push。

## M1 A3 journal 独立验收（2026-11-10，最新）

**A3 PASS，M1 INCOMPLETE。** 新pair最终candidate-10和协调者独立新home/target两次完整入口均exit0，676文件source aggregate `2d1b2eef9279c776e52f67a6a4fcb4d231a9474a5b714850f35e937400fdc77c` before=after=current。每批762个journal唯一case、原367输入完整保留、完整224813个A2回归零差异；39条内命令精确达到预期，两批180份外部日志及8份mkdir内嵌日志size/SHA独立核对。真实py/rs同文件互读／flock、创建及尾修剪fsync、故障命中／原bytes／poison、三恢复索引与六event查询、原生产8个settlement调用点、真实required mutant及全部review修复负控通过。五个运行时artifact实际0700，只有四个明确的弱权限负控目录例外。

详见[A3 Result及逐条审查闭环](../docs/reviews/v25-m1-a3-result-2026-11-10.md)、[handoff](../docs/reviews/v25-m1-a3-handoff-2026-11-10.md)；协调根 `prompt-exports/v25-m1-a3-coordinator-20261110-01` 的 `audit-final-03`／`supplemental-audit-01`和`closeout-01/coordinator-a3-release.json`。旧06 review阻断及09权限审核FAIL与原exit0均保留，不拼接PASS；旧A2归档668份bytes/mode仍匹配。

重跑入口 `uv run python v25/tests/test_m1_a3_journal.py --seeds 0,1,25 --prepared-cargo-home <absolute-approved-cache> --evidence-dir <fresh-private-absolute-directory>`，沿用离线环境，gate自行执行网络canary正控，内部命令实际guard。正式A4新pair已从只读准备转入源码实施，build/PG待空间预算；B1新pair已完成只读准备，仅在私有目录编写五合同源码草稿、尚未整合，B/C/G仍未验收。当前卷约3.1GiB，已请求补空间，继续源码工作且保留原floor。产品缺省Python，两binary仍骨架，旧M0 guard未改；无PG/provider、SQL_LOAD_ORDER=N/A、无阶段commit／Git写动作。

续行更新：A2/A3放行是各自封存候选的历史结论；当前A4源码继续演进，另受控增加canonical只读首插入序metadata供DB发送，不冒用旧aggregate。A4完整构建／PG／review／独立验收尚未完成。恢复续行开工实测free约5.9GB，完整双批与fixture预算尚不足以解除资源停步，不降低floor或删旧证据。

B1私有02草稿、B2只读准备已交接，均未正式验收。协调者核对B1全部92工件、B2的11交付工件，以及26输入×三入口×三seed的234次原Python求和观察；Rust执行0，B1/B2仍UNVERIFIED。正式接续须遵守依赖和新闭包，详见[实时进度](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。M1 INCOMPLETE，无阶段提交。

A4最新源码检查点：`final-02`为691文件、aggregate `1f3936a8fe5a6aa04a06b5e7d6389561bf1de4d1a9d8bdb39d11436763bcb958`；静态入口exit0，但唯一最小lint批次在复制预检被旧scanner拒绝，Cargo/rustc/clippy均未启动。协调者已独立重hash最终及失败候选各691份可重建源、失败现场9805文件与原命令输出；这是保全核查，不是A4 PASS。一次新增scope审查有1 lane完整返回、1 lane失败；[R01–R11对账](../docs/reviews/v25-m1-a4-review-reconciliation-2026-11-10.md)均accepted、尚待修复实测，原pair已续派。完整A4两套fresh批次保留预算至少13GiB，当前约4.37GiB；不重试编译/PG或删历史来凑资源。B1同pair仅在新私有03草稿补剩余义务，无ROOT整合；M1仍INCOMPLETE。

续行检查点：R01–R11已实现修复，691源aggregate `86484d0ea1f8fe3fbd721bc9f48be60f8a96a3d121a358fee651ad83231dc05f`。协调者全新静态入口实际exit0，独立核两批精确27修复/6runner/8audit/12claim小控制、26nested commands/52日志及16秘密poison子例。它们不替代Rust/PG；完整验证仍OPEN。随后明确追加的有界lint-only实际在复制顺序身份核对exit1、Cargo0：18文件映射全同，但db.rs与db/目录触发Path/字符串排序不同；原失败保留，原pair仅在A4自有构建器修复，不改旧阶段检查。新候选结果待交接，完整双批/PG仍受13GiB预算约束，详见[持续进度](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。

B1私有03已独立核228文件/177旧文件保全、607义务和6634必需ID；72次原Python观察、13个gate组件child实证，仅Python/私有草稿。5731全叶原expected、全部Rust及正式整合仍待，RESOURCE.004深enum原compile RecursionError与RESOURCE.009实际caller边界不计PASS。原pair另做私有caller调查，B3资格NOT_GRANTED；B2只读准备状态不变。A2/A3历史release不变，无阶段暂存/提交/推送，**M1 INCOMPLETE**。

## M1 A4 与 B1 检查点（2026-11-10，后续状态见文末）

**A2/A3 PASS；A4 UNVERIFIED；M1 INCOMPLETE。** 当前A4为691源、aggregate `cdf576ab7e39592baf6a4315d87e99f000a3a024205e87de36564a460d937287`。R01–R11修复与复制排序控制已交付，当前pair/独立静态两批均exit0；完整Rust/PG后置条件全部OPEN。历史9c38曾实际Clippy101；当前cdf576修复后新lint在隔离home复制后的 `a4_lint_start_floor` 实际exit1，Cargo未启动，无当前成功build/binary身份。恢复实测仅约2.71GiB可用，完整双批预算至少13GiB，继续保留历史及原floor。详见[A4 Result](../docs/reviews/v25-m1-a4-result-2026-11-10.md)、[handoff](../docs/reviews/v25-m1-a4-handoff-2026-11-10.md)。

B1真实caller调查现已完成并独立核证68观察、42份H原bytes及9组双H比较。按既有裁决澄清RESOURCE.004新增调查角色，保留全部义务/原失败，不设统一cap；RESOURCE.009实际caller资料已齐，不再等待调查授权。正式Rust/5731原expected、hook rebase与整合仍未执行，B1 UNVERIFIED、B3 NOT_GRANTED，见[B1检查点](../docs/reviews/v25-m1-b1-source-checkpoint-2026-11-10.md)。A4/B1/B2 pair均Completed，无PG fixture或运行中agent；HEAD/branch保持、空index、无阶段提交。14主/19继承/当次34 M4及完整M1 receipt仍待，产品缺省Python。

历史续行（14b8首full启动时）：实际free恢复至约16.18GB后，资源停步已由协调者明确解除。A4当前691源aggregate `14b8e7185097fc2785bd055dfddc7e7b5327d70b55b726af30bf3aca9580faf0`，仅driver四诊断修复；新graph/lock/fmt/Clippy及entry实际0，11054工件和全部原命令/日志/源链已独立核证，仅CLIPPY_ONLY。首个完整--full批次现由原A4 pair独占PG fixture运行；协调者第二批必须随后串行，**A4仍UNVERIFIED，M1 INCOMPLETE**。此前cdf576结果/检查点与8份原公共文档已保全，不覆盖历史、不冒用旧aggregate或提前写PASS。实时结果见[A4 Result](../docs/reviews/v25-m1-a4-result-2026-11-10.md)与[进度](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)。

历史核验（后续见下）：14b8首full实际exit1于helper bootstrap；39条此前正式命令达预期、五产物和A2/A3回归已独立核，真实A4 PG case未开始。uv选错独立venv、失败runtime实际丢失和临时路径未计量均保留为失败事实。当前691源另冻为 `4b5d14cbfb8a6b3b4bddaeebde1b3528c989f74f426efb058c2719a3d73c8320`，仅两条A4 harness变化；原fixture未改。协调者 `bootstrap-retention-independent-audit-01/result.json`已重hash691源/18owned并fresh static exit0，18新增控制覆盖真实继承进入失败保留、正常清理与truthful receipt，仅无PG静态验证。新候选尚无full成绩；A4 UNVERIFIED、R01–R11/E01–E03真实完整验证OPEN。B1在同源冻结下恢复5731原始观测，正式Rust仍未整合。M1 INCOMPLETE，无阶段Git写动作。

续行状态：4b5d新full02实际exit1，真实PG已启动，但fixture seed_context误用不存在的runs.fiber_id（42703），产品PGdriver尚未启动；原日志与私有runtime确实保留、PG停止，协调者精确39命令/78日志/五binary及20,065条工件记录已核。仅suite.py join改为owner_fiber_id后新691源为 `6942199bf6fba3f14750b95b5893a737c207b8de92c4463c878ac976d5e63344`，协调者独立fresh static exit0、其余690源及Python不变。PG-only复用旧binary的诊断提案不构成新候选构建或验收；两次全新完整批次仍待。A4 UNVERIFIED，M1 INCOMPLETE。B1原5731全叶观察已齐并独立核证，Rust仍未整合；B3仅29件准备资料核验，不授资格。当前实际状态以[进度](../docs/reviews/v25-m1-orchestration-progress-2026-11-09.md)为准，无阶段Git写动作。

用户现要求暂停并明日恢复。6942的PG-only01实际exit1：参考路径对原canonical_json的str直接.hex()，E05尚未实施；原诊断证据/1211精确工件已独立核证，PG停止/所有权交还，全部pair已结束。当前源码仍6942/691，A2/A3 PASS、A4 UNVERIFIED、M1 INCOMPLETE。未删除任何测试/证据文件，未暂存/提交/推送。[明日完整恢复提示词](../docs/reviews/v25-m1-resume-prompt-2026-11-10.md)已保存。


## M1 B3 registry/launcher（2026-11-28，当前）

**B3 PASS（new contract）；M1 INCOMPLETE。** 唯一 acceptance receipt：`prompt-exports/v25-m1-b3-closeout-20261128-03/receipt.json`，SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`，`b3_acceptance=true`、`identity_variant=manifest`。候选链 `77fe5541→0ba00d5→23d6240→closeout`；receipt `source_control.commit` 绑 WIP head `23d624013bb3d628768836c384abbd22d035a3bd`，不是 closeout commit。candidate manifest SHA-256 `7af88ba3a951d6ddfb0567fa9b201a5966e98615c47c42909a2e9a76a62b7b02`，gate SHA-256 `578a2eb0cc6e7326a7b3206893bfebd6f37033888bf8c427ef812d02d5224e06`，Cargo.lock digest `4fb7b146…` 不变。

实际验收覆盖：24,672 canonical PGNUM cases mismatch 0；32/32 approval rows exact（R=16，accepted 10/rejected 6）+13 negative controls；六语言 prepare/invoke/inspect/release 4/4 exact；Go/Rust/Swift exec witness W1+W2a+W2b+W3全绿且 artifact SHA=lifecycle SHA；direct/fork mutant negatives exact；self-tests 28/28、mutants 4/4；owner-ruled regression 37/0/24；双 seed stable digest `b7b6243610405e0c3837ecbe5eece4b69c40e1c97507d48d9b7a367dcd6f9e97` 相等，执行顺序与临时名不同；四次身份快照全等。

边界：B3 不声称 M1 acceptance、Rust+PG lifecycle、live reader readback、TypeScript type checking、真实 provider/网络/数据库/PG18，或 esbuild canonical trust root。scope exclusions handoff 精确为 `LANG-LIFECYCLE/rust_pg→C2/M1-LANGUAGES` 与 `PGNUM/i_live_reader_readback→C2/M1-SQL`。push 未授权；SQL_LOAD_ORDER=N/A（无新增 SQL）。


## M1 C1 provider/history/pricing（2026-11-29 closeout，当前）

本节为最新当前状态；上文 B1/B2/B3 标题中的“当前”按各自历史日期解释。

**C1 PASS（contract gate）；M1 INCOMPLETE。** 唯一 acceptance receipt：`prompt-exports/c1-candidate-l2-20261129-formal01/c1_receipt.json`，SHA-256 `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`，`outcome=pass`、`acceptance=true`、191.93s。候选链 BASE(`6efa7e83`)→WIP1(`5616f358`)→WIP2/candidate head(`8779c67b`)→closeout；receipt source-control 绑定 WIP2 candidate head `8779c67b655c925a7943b939451bcaeb953cbf37`，不是 closeout commit。candidate build profile SHA-256 `1f754846ff6245ecad84eb31475e3ee8b607b619cf1d276709c340a21633447e`，identity manifest SHA-256 `72378f5a7082bcfa9b7c090c9d1a3bf7fc799f61d21fcf03016dec9f61e7857b`，gate SHA-256 `0447c92c5ad8542b1bbade438a2b4dcfc1f3bd629f0a381752a32d08c71ccaa1`，Cargo.lock digest `4fb7b146…` 不变。

实际验收覆盖：55/55 frozen v5 provider cases、225/225 controls、B0 4/4 anchor case IDs、2/2 full chains、3 个唯一 golden digest；seed 0 与 seed 25 各 282/282 typed rows，family 计数均为 PROVIDER-BUILD 49、PROVIDER-INTERPRET 57、HISTORY-NEXT 8、PRICING 126、SECRET-BOUNDARIES 10、FAKE-FULL-CHAIN 2、FAKE-FULL-CHAIN-DEADLINE 22、FAKE-FULL-CHAIN-LIFECYCLE 8。seed 0 input/output SHA-256 `c248a04a…`/`e455ab1a…`，seed 25 `18e3bef4…`/`914a146f…`；双 seed per-case output hash map 相等。四份身份快照同为 `9a64b4465495d6e41d44eb12425bba8201e836e1784f1b35ac84a4b37b3dc3ba`；R1–R9 source-control rules 全 true。8 个 `fake_lifecycle` case 是真实 FakeTransport 子进程证据，9 个 harness mutation negative controls 全部按约拒绝；cargo lib tests 仅作 supporting evidence（99 passed / 0 failed / 3 ignored）。证据最终 10,314,995 logical bytes / 10,891,776 allocated bytes，峰值上界 445,418,862 bytes，均低于 512MiB。

边界：C1 PASS 不关闭 M1，不授权 C2–C5/G 省略；不覆盖真实 provider、真实网络、PostgreSQL/PG18 或 live reader runtime。live-http 仅 compile/configuration/target-selection evidence；scenario target 保持 `unbound:test_contracts.py` / `GAP-SCENARIO-TARGET`；synthetic controls oracle 是 `reference_only` 二方比对，不冒充 frozen oracle 三方验收。TZif carrier 是 owner-approved host-derived archived 2026f Asia/Shanghai bytes，不是 PyPI `tzdata` wheel。`CARGO_HOME` 按计划直接绑定 approved cache；125/125 locked crate members 逐字节核验，Cargo mutable metadata（仅 `.global-cache`、`.package-cache`、`.package-cache-mutate`）显式排除于 semantic cache identity 并如实记录。

Closeout regression：fresh full-workspace regression `prompt-exports/c1-closeout-regression-20261129-02/full-scratch3/regression.json` SHA-256 `ad3502e5eebcc46086efc8dc6980a97e6303faf48a43af3443c5b3b02e6f4a73`，135 passed / 0 failed / 24 ignored across 18 sections，160.33s；A4 replay 仍由 runner shim 排除，`c1_contract_driver` 在 bare cargo context 中由 runner 跳过（其 authoritative execution 是上述 candidate L2 282×2）。B2/B3 byte/blob review `prompt-exports/c1-closeout-regression-20261129-02/b2-b3-byte-review.json` SHA-256 `bf4dc8281792831edea2b200b377fb190fdfe1c757e4e3503ea5adc6e6030916`，B2 archived L2 receipt、B2 lifecycle receipt、B3 acceptance receipt与 B1/B2/B3 identity/protected files 全部核对通过。push 未授权；SQL_LOAD_ORDER=N/A（无新增 SQL）。
