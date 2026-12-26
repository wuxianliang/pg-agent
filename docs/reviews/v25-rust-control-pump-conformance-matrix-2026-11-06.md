# v25 Rust control pump — conformance matrix

**2026-11-29 当前状态：C1 PASS（contract gate）；M1 INCOMPLETE。** C1 唯一 acceptance receipt SHA-256 `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`；GAP-SCENARIO-TARGET、synthetic reference-only、live-only-compile、无真实 provider/网络/PostgreSQL 边界保持。下文 B1/B2/B3 的“当前状态”按各自历史日期解释。

**2026-11-28 当前状态：新合同 B3 PASS（`B3_PASS_NEW_CONTRACT`）；M1 INCOMPLETE；B1/B2 历史 PASS 保持，FULL1 FAILED 历史保持。** B3 registry/launcher 按签署计划 SHA-256 `92bcacbf7b0aed6eea42012252ad087c831ff2c91f29dd53e55d2db3dd11dff9` 与 owner append-only 授权链完成同 tree 双 seed 冻结 L2；唯一 acceptance receipt 为 `prompt-exports/v25-m1-b3-closeout-20261128-03/receipt.json`，SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`，`b3_acceptance=true`。本节只追加新合同实际运行，不改写 B1/B2/旧合同历史行。


**2026-11-25 当前状态：新合同 B1 PASS（`B1_PASS_NEW_CONTRACT`）；M1 INCOMPLETE；FULL1 FAILED 历史保持。** 2026-11-24 owner 签署 B1 验收合同 supersede（S，签署提交 `dc73fdf`）后，验收改由[资源高效收尾实施计划](../plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md)（冻结字节 `0393cb606d6f24ff83894c8bff87cc796dbc85d5b5286c97bf1b48039334eed0`）与[资源高效测试设计](../plans/v25-m1-resource-efficient-test-design-2026-11-24.md)定义：单文件 gate `v25/tests/test_b1_contract.py`（SHA-256 `7b22320353de41bed8b45e6a70d31b42ea3be726725edc5ce3877b37aed55f2c`）驱动真实 `b1_contract_driver` libtest 与冻结 Python reference，身份=`v25/gate/b1_identity_manifest.json`（SHA-256 `472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002`）逐路径 `(path,size,sha256)` + 私有输入 + 工具链，同 tree 双 seed 四次身份快照相等为验收身份。本节只登记新合同实际运行；按 S §6.2，此前全部旧合同 B1 条目（含 2026-11-18/14/12 状态块与 R16–R21 系列行）一律 `closed_by_supersede:S(§2)`，历史行保留不删除、不回写、不改判。Exit/Seconds 为 receipt/build-record 记录值；命令在 W 根、清洗离线环境（`sandbox-exec` 拒网、共享 A2 `CARGO_HOME`、pinned 1.96.0）执行。

| Gate | Command | Exit | Seconds | Evidence / scope |
|---|---|---:|---:|---|
| E2 L1 replay（seed 0，最终） | `uv run python v25/tests/test_b1_contract.py --phase replay --seed 0 --build-record prompt-exports/v25-b1-e1-build-20261125-09/build-record.json --evidence-dir prompt-exports/v25-b1-e2-full-seed0-20261125-02` | 0 | 115.71 | receipt `e153b4d1c16047c251ce1cc8a04026f22b5e3b9ca2deaa42104627183725049a`；6,634 corpus + 30 golden 全回放（typed_compared 6,633 公共 + diagnostic 1），concrete 903／leaf 5,731，driver 6,706 执行，H42=42／双H9=9，6 overlay 行校验、5 corpus-bound overlay 实执行；`b1_acceptance=false` |
| E3 最终 prepare（cargo no-run） | `cargo test --manifest-path v25/rust/Cargo.toml -p pg-agent-pump --test b1_contract_driver --no-run --no-default-features --features gate-fake --locked --offline` | 0 | 35.78 | build-record `prompt-exports/v25-b1-e3-final-build-20261125-20/build-record.json`（SHA-256 `ef73e9ff…`）；离线构建唯一 `b1_contract_driver` libtest executable，125 包/7,997 文件 cache 前后相等 |
| E3 replay 复核（seed 0） | `uv run python v25/tests/test_b1_contract.py --phase replay --seed 0 --build-record prompt-exports/v25-b1-e3-final-build-20261125-20/build-record.json --evidence-dir prompt-exports/v25-b1-e3-final-replay-seed0-20261125-21` | 0 | 115.39 | receipt `d8a66a9067cb14f3ba4e245b32db6365f55891a8e4f1ed37ba21936cc6c69171`；同 L1 全量口径；该 receipt+replay-results 已入 manifest 回归 pin |
| E3 controls（五控+native+mutants+自测+OQ2 观察） | `uv run python v25/tests/test_b1_contract.py --phase controls --build-record prompt-exports/v25-b1-e3-final-build-20261125-20/build-record.json --evidence-dir prompt-exports/v25-b1-e3-final-controls-20261125-22` | 0 | 110.07 | receipt `402a7b077bd75a333ff573f7c212a034eeda9369390a9dd94b3b336f35167e1a`；5 负控+5 正控（S §3.4 五类各带正控）、native 19 具名+3 normalization（5 targets）、3 mutants 语义检出（`pgnum_as_helper` 两角色+legacy 交叉 3、4 baselines、1 equivalence 正控）、23 fake-child harness 自测、OQ2 helper 观察实跑 59/59（非 B1 gate）；CODEC native witness 闭合、corpus binding 保持空；`b1_acceptance=false` |
| E4 退役（47 路径，先于 L2） | `/bin/rm -- <47 个 owner 签字精确路径>`（逐文件非递归；不用 git rm、不用通配） | 0 | 每文件≈0.003 | 批准 `prompt-exports/v25-b1-e4-owner-revised-approval-20261125-01/owner-revised-approval.json`（`52afeaa77a6c10bbd3221039ba9bd11b5b0ba160c980dfc6fa4603ddcff241ca`）+ closure-prep `7d4d7444…`；deletion-record（`618f885e…`）47 命令全 exit 0；22 旧 `test_b1_*`+23 `m1_b1_*`+2 gate JSON 退役，删除未暂存至 closeout；保留 3 份 M1-P0 必需输入 `v25/gate/{commands_m1,contract_inventory_m1,scenarios_m1}.json`（闭包证明仍被 M1-P0 消费）与比较器三件套/`common.py`/`m1_a1_identity.py`/`m1_build.py` |
| E5 L2 第 1 次（fail） | `uv run python v25/tests/test_b1_contract.py --phase l2 --seeds 0,25 --build-record prompt-exports/v25-b1-e5-pre-retirement-prepare-20261125-01/build-record.json --evidence-dir prompt-exports/v25-b1-e5-l2-20261125-01` | 1 | 8.70 | receipt `6755e229b605e738c0fb85cd71402c9f40025822434f5ec9e42337f3ef9eb0d0`；根因 `CACHE_INVENTORY_ENRICHED_ROW_DUPLICATE_SIZE`：`cache_inventory()` 对含 `size` 的 enriched 行重复传 `size` 关键字（TypeError）；0 seeds 完成；有界修复+原失败路径正控（recovery-record `005e1c82…`，cache-fix candidate build-record `457ccdb9…`）后不自动重试 |
| E5 L2 第 2 次（fail） | `uv run python v25/tests/test_b1_contract.py --phase l2 --seeds 0,25 --build-record prompt-exports/v25-b1-cache-fix-candidate-prepare-20261125-01/build-record.json --evidence-dir prompt-exports/v25-b1-cache-fix-l2-20261125-01` | 1 | 6.21 | receipt `3089a54e8029f9a0effc967fa9fae22065ecda3ba1675a533d9483c49370b292`；根因 orchestrator 在 candidate prepare 后编辑冻结计划（pinned 私有输入）触发 `b1_actual_pin_closure_drift`；0 seeds；其后计划冻结 `0393cb60…` 并重 prepare（`frozen-plan-candidate-prepare`） |
| E5 L2 第 3 次（fail） | `uv run python v25/tests/test_b1_contract.py --phase l2 --seeds 0,25 --build-record prompt-exports/v25-b1-frozen-plan-candidate-prepare-20261125-01/build-record.json --evidence-dir prompt-exports/v25-b1-frozen-plan-l2-20261125-01` | 1 | 274.40 | receipt `e18e3540dfaf14cf9f70b53d0133a8d92f6b0862084fd8b0adb4187f9b286fa2`；根因 overlay schema 不匹配：gate `complete_l2_overlays` 假设 `required_proof_ids` 键、与冻结 real-producer overlay 行 schema 不符（KeyError）；0 seeds；schema review `prompt-exports/v25-b1-schema-review-20261125-01/review-packet.json` 定位后按实际冻结行 schema 修复 |
| WI4 回归复验（cache/schema/自测） | fake-child harness 自测 + `l2_schema_regression` 负控 + 双 seed schema 回归 | 0 | 自测 2.44 | 恢复链证据 `prompt-exports/v25-b1-cache-fix-recovery-20261125-01/`、`v25-b1-wi4-recovery-*`、`v25-b1-wi4-closure-selftests/-schema-regression`；**41/41** fake-child 自测全绿（每行 actual==expected，含 cache_enriched_size_mismatch、overlay_*、schema_artifact_pin_drift 族）；schema 回归 4 负控（seed_counts:0、command_count、overlay:B1.RESOURCE.004、seed_summary:25）全部按约拒绝、双 seed 6/6 overlay 闭合复验 |
| E5 最终 L2（同 tree 双 seed，PASS） | `uv run python v25/tests/test_b1_contract.py --phase l2 --seeds 0,25 --build-record prompt-exports/v25-b1-wi4-closure-candidate-prepare-20261125-01/build-record.json --evidence-dir prompt-exports/v25-b1-wi4-closure-l2-20261125-01` | **0** | 359.96 | **receipt `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`，`outcome=pass`、`b1_acceptance=true`**，candidate build-record `956ac010…`；seed 0/25 各完整 6,634+30+42H+6 overlays+3 mutants（每 seed 检出 3，构建一次双 seed 各实跑）+native 19+3+五控，双 seed 语义相等（digest `f82e3dc4abfef38673035b9a796238fdd05985035cae13bc6758e64e0fb948b6`，448 响应文件互异）；四份身份快照相等（HEAD `6f01f0c…`）；6 overlays 全 `CLOSED_NEW_CONTRACT`（CODEC 由 native witness 关闭）；预算：359.96s≤1800s、最终证据 8,563,542B≤512MiB、scratch 全回收、child RSS 峰 414,580,736B；41/41 自测、`first_error=null`；`l2_schema_regression` 回归工件 pin（controls `4cdab5ed…`／failed_l2 `e18e3540…`／replay `d7212ef8…`） |

未跑与边界：PG、L3、真实 provider 均 `not_run`（有意的阶段边界，非“已测通过”）；SQL_LOAD_ORDER=N/A；A2/A3/A4 冻结引用不重跑（`frozen_references_not_rerun`）；旧合同 FULL1 FAILED 与旧 `b1_execution_plan.json` `b1_acceptance=false` 保持历史语义；M1 INCOMPLETE；S 的 §7 B1 PASS 注记为 Oracle 裁决的 report-only 例外（签署字节 `6054ec3d…`／注记后 `26bd560d…`）；push 未授权。

**2026-11-18 当前状态。** 用户批准 `M1-ADJ-E11-LIFETIME-RSS-4GIB-20261118`；A4 E11 声明与执行常量两处已同步为 4294967296 B whole-worker lifetime peak。原 E11 其余检查、B1 sampled guard 和冻结 regression 不变。新候选 qualification/独立 review/fresh FULL 验收仍待，**B1 UNVERIFIED / M1 INCOMPLETE**。后续历史条目不代表当前资源上限。[修约与接续清单](v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md)。

| 条目 | 合同 | 状态 |
|---|---|---|
| E11-LIFETIME-RSS-4GIB | 整个 worker 生命周期 ru_maxrss ≤ 4294967296 B；原 `>` 拒绝、扫描/恢复/输出边界保持 | IMPLEMENTED_TWO_CONSTANTS；QUALIFICATION_PENDING；NO_B1_ACCEPTANCE |

**2026-11-14 B1 预算修约（`M1-ADJ-B1-RSS-3GIB-20261114`）。** 当前 B1 owned（含 live foreground parent）与 inner group RSS 上限统一为 **3221225472 B（3 GiB）**；旧 2147483648 B 仅保留于历史失败、冻结计划、旧原证与私有包，原 bytes 与 pins 不变，不追溯改判。实现与 test/profile/reader 同步仍 OPEN；R02 的 P STOP / Q NOT_TRIGGERED / FULL1/FULL2 LOCKED / B1 UNVERIFIED 不变，新批次/机会待下一份 Oracle 具名计划界定。权威修约：[B1 RSS 3 GiB 修约与 supersession 索引](v25-m1-b1-rss-3gib-amendment-2026-11-14.md)。

| 条目 | 合同 | 状态 |
|---|---|---|
| B1-RSS-3GIB | owned（含 live foreground parent）与 inner group RSS ≤ 3221225472 B；其他预算不变 | AMENDED_DOC_ONLY；IMPLEMENTATION_OPEN；NO_NEW_OPPORTUNITY |

**2026-11-12 用户暂停。** 本轮739/`8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`四harness修改交付Completed；C/source-independent-03及delivery-independent-01只核源码结构/39files3dirs封存。controller ModuleNotFoundError/exit1，8计划控制全部NOT_EXECUTED，qualified seal/RSS/full均未通过；无新build/PG，不缩任何原284/6634/607/6679及回归要求。A1–A4 PASS，B1 UNVERIFIED，M1 INCOMPLETE；已派pair全终态，等待用户恢复。详[暂停分析](v25-m1-b1-pause-and-failure-analysis-2026-11-12.md)，下文继续派工均历史。

最新M1：B1 phase-memory提案独立audit0核58files/两owned0/7结构及原284集合/source738保持，仅提案域；原RSS超限及cleanup UNKNOWN不变。已续派同864A四harness窄实施，释放catalog对象、完整当次事实seal及ORDER matrix-only，全部原义务保留；未执行新full、未证明内存改善或B1通过。A1–A4 PASS，B1 UNVERIFIED/M1 INCOMPLETE，详resume顶部。

最新：738/27a首full资源FAIL（RSS2747531264>2GiB；原cleanup PermissionError/UNKNOWN使最终1），PG未启已交还。failure-core02/artifacts01独立0核266命令266nested及主25019/launcher46files；另18未启、原close缺席/空cwd保持，不能拼全差分/native/三个mutant proof作B1 PASS。原pair只读内存生命周期窄方案，所有原义务/比较器/normalizer/资源门槛保持，未授ROOT修或新full。两更早失败full及launcher已manager核完归档回收且当前inputs前后同。A1–A4 PASS、B1 UNVERIFIED/M1 INCOMPLETE，详progress顶部。

最新：R21真实定向组件独立core03/artifacts01均actual0：738/27a、30准确命令/30nested/真实verifier/float1等价及负零同single-site mutant检出成立，旧recipe NOT_PASSED。主14749files3160dirs/launcher44files1dir和125包7997源125markers全档已核，所有静态失败与协调审计误设保留。另派同864A唯一pgnum-control-full-20261112-01/-launcher及本批唯一PG owner，预期284命令，原6634/607/6679与全部native/allocator/回归/PG/overlay不变，最终同候选两套fresh完整仍OPEN。A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE；无ROOT修/retry/pack/Git写，详progress顶部。

最新：R21新738/27a47760源码、736原metadata保护及delivery02独立0，七owned Python命令0/70检查和全部raw核合（01协调索引字段误读失败保留）。已派原pair唯一fresh定向Rust组件，准确30命令/float1等价正控与新增负零检出，原实际run_mutants/verify_mutant须完成；不授完整B1。随后同候选双fresh full仍须全部6634/607/6679及原回归PG/native/overlay。A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE，无PG owner/无Git写，详progress顶部。

最新：R21提案独立0核合127files15dirs/五owned控制0/16私有结构检查，三准备失败保留；接受具名控制材料纠正路线、两路径窄实施已派。保原6634/607/6679及全部expected，float1保等价正控、旧recipe expected1仍NOT_PASSED；负零新增仅负控见证，未实际Rust检出。新候选/定向真实验证及同候选双fresh完整仍OPEN，A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE。精确manifest/锚与scope见progress最新段；无PG owner/无Git写。

最新：R20首full737/4671实际UNVERIFIED/b1_mutant_semantics_not_detected，worker/outer/command-result2，PG未启/RETURNED。261命令/nested/全档核合，104chunks6634差分（6633公共相等+004诊断）与19native+三ignored真实allocator分别独立0；schema_sort/A2A3A4/PG/overlay/receipt未到。独立诊断证原float_1目标在H/正常Rust/PGNUM mutant三端完整相等，比较器正确未检出，不能记负控通过。R21仅定向方案已派，旧6634语料/expected/607/6679/matrix/recipe原bytes保留，具名控制修正及真正差异见证尚待审阅/实施/重验。A1–A4 PASS，B1 UNVERIFIED，M1 INCOMPLETE。

最新：R20源码737/46716729、独立控制及交付核合；C/b1-case-ref-assertion-delivery-independent-01实际0/stderr0/groupgone，1078files175dirs/57命令0/14负控/6634映射/6639synthetic结构。0644 seal1及生成SyntaxError保留，synthetic不证明产品执行。已另授唯一新case-ref-assertion-full-20261112-01首fresh完整批次/PG owner，原6634/607/6679/native/allocator/mutants/overlay/A2A3A4与资源期限不变；双fresh完整成功仍OPEN。A1–A4 PASS，B1未验收，M1 INCOMPLETE。

2026-11-12最新：B1 R19首fresh full737/8d3自然FAIL于assertion_case_id:44 KeyError，B1仍未验收。C下当次failure-core/artifacts/differential/native02独立审计均actual0：257准确命令/nested、主21476files3006dirs/launcher45files、104chunks6634请求、6633公共相等+RESOURCE004诊断、19native+三ignored及真实allocator/HJ/duplicates全核。PG未启动/RETURNED，specialized/mutants/A2A3A4/overlay/receipt未到。R18首套实测已核，完整验收OPEN。R20后验复现70条case_ref分支缺失/内存全6634映射正确，原pair仅获suite窄修及无PG控制，新候选后须双fresh全量；不能把局部结果拼为PASS。A1–A4 PASS，M1 INCOMPLETE。

2026-11-12最新：B1 R19局部适配737/8d3cdf88…已独立核源/11控制及交付（C/b1-a4-detector-reason-delivery-independent-02 actual0/stderr0/groupgone）。六原控制0/16checks，与生成SyntaxError和seal child1分别保留；并未执行全27detectors或新full。原864A12AD已获唯一首fresh `v25-m1-b1-a4-detector-reason-full-20261112-01`及-launcher/唯一PG owner，完整6634/607/6679/native/实际allocator及A2A3A4义务和全部原限制保持；首批独立核及同候选第二fresh仍待。A1–A4 PASS，B1/R18未验收，M1 INCOMPLETE，无新增完整覆盖PASS。

2026-11-12最新：B1 public-reason full01已有限取消并独立核合，非完整PASS。协调独立实际复现B1Inputs.check的b1_source_drift与旧A4 SOURCE_DRIFT负控期待a4_source_drift不接合（B1-R19 accepted待修）；原full未运行到detector。163命令/163nested、68片4342原expectedtyped与4341完整公共相等+RESOURCE004诊断、完整主/launcher工件及737/1447external-Python-tools-cache前后核合。原outer PermissionError及all_registered_gone=false保留；当前组gone、PG未启/owner RETURNED。新B1单文件facade窄修及纯Python控制正在执行，原A4/default B1完整闭包与其余错误保持，待独立核新candidate后新fresh full。native/allocator/A2A3A4/overlay仍未完成，本轮不授B1/R18或M1通过。详见progress最新段。

更新2026-11-12（后续）：B1首套正式public-reason-full-20261112-01已派，737/c628冻结、原6GiB full门槛/全6634原侧和Rust及全部适用义务不变；尚无本套通过结论。辅助256MiB资源FAIL经独立全核保留（2294已比、64仅响应、4340未比），独立容量测得原requests633943540bytes；不以辅助partial计入正式覆盖、不改其预算追认PASS。原PG owner唯一由864A持有，首full须独立核后另排第二fresh，B1/R18未验收、M1 INCOMPLETE。

更新2026-11-12：**A1–A4 PASS，B1未验收、M1 INCOMPLETE**。B1新737源c628304fa2a06312c45efb9c89dc402718e0acad5e0d159d354a059825db9fbc仅公共reason参考投影窄修，协调source-independent-01/controls-independent-02实际0核736保持/1447external-Python及真surrogate+12异常边界。pair准备15s超时、原侧0/6634；失败全档和精确pending由failure-independent-01/delivery-independent-04实际0核合，不计任何Rust/业务覆盖。新分段预检仍原822/5812、104chunks≤64/full-envelope/原expectedtyped/RESOURCE004角色与全部资源界限；完整6634/607/6679/30golden、native/normalization/allocator、overlay及A2A3A4回归、同候选双fresh仍待正式验收。B2/B3及C/G私有准备不算Done when，详见[progress](v25-m1-orchestration-progress-2026-11-09.md)。

更新2026-11-11：**A4 PASS，M1 INCOMPLETE**。691/47425f4b候选full03/full04各43命令、A2224813/A3762/三锁/24672PGNUM/27正式detector/229责任/seeds0,1,25/8来源16reader/SQL/IDLE/clock，协调者各五项独立核验exit0；R01–R11全VERIFIED_TWO_FRESH_FULLS。正式receipt16502bytes/SHA `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`，精确源码/产物/manifest绑定见[A4 Result](v25-m1-a4-result-2026-11-10.md)。full03审计ctime映射保留，04全部原lstat相同；历史FAIL不回填。B1正式准备中，B2/B3/C1–C5/G尚待，六delta及完整M1不因A4局部通过而关闭。

更新：2026-11-08。**M0 COMPLETE**。完整runner exit0、27/27主检查verified、19/19继承命令及当次M4 34/34通过，errors/unverified均为空。M1–M3未实施。

最终receipt：`prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json`；SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`。585文件source before=after=current：`d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`。

| 合同 | 实现与当次证据 | 结果 |
|---|---|---|
| B-M4与历史34条源码相等链 | W0 historical/anchors，两份历史receipt哈希；B-M4 c1456908 | PASS |
| v24整树冻结、无Rust生产目录 | source identity及相对B-M4的零diff；v25/rust不存在 | PASS |
| 三态、环境清洗、0700/0600/O_EXCL、原bytes秘密与poison | W0十一组；W3编码前poison负控；最终私有证据权限零违规 | PASS |
| 私有PG18/四LOGIN/单owner/失败清理/取消 | W0 fixture/faults/process_cleanup | PASS |
| 完整调用面与合同目录 | W1 143定义/964使用/15裸RPC；W2 3527场景/10合同 | PASS |
| DB物理RPC/worker fair内部边界/registry/UI裸RPC | W3子类与方法包装、实际operation完整性 | PASS |
| journal原行、request摘要、初末bytes相等链 | W3编码前验证；删除重编号/合法hex篡改负例 | PASS |
| 五场景×三seed×双次逐字节比较 | W3；内容/路径后缀/时间因果与11破坏负例 | PASS |
| 三套canonical/journal/wire/provider/history/pricing | W4 v5共31文件；s13子集及DEV-M0-5双侧字节；验收后开发检查再次生成 | PASS |
| clean-room 104/3168枚举与链摘要 | W5-oracle与冻结fair向量 | PASS |
| 六delta观测与精确Rust目标约束 | W6闭集无ignore；仅捕获基线，未修改Python生产语义 | PASS |
| 六个OS SIGKILL py→py窗口 | W5-crash READY/-9/新PID/外呼总数/request SHA | PASS |
| 九reader、R15授权、时钟、COMMIT/ROLLBACK→IDLE、拒绝准入 | W7真实LOGIN/foreign/malformed矩阵 | PASS |
| 125包冻结lock与全离线fetch/build | W8-cache/preflight；lock字节相同与125包checksum | PASS |
| Decimal精确上下文/量化/格式/异常 | W8 36个Python↔Rust候选差分；W4 pricing向量 | PASS |
| 六语言四operation、制品/解释器身份、TS合同 | W8-backends；TS type_check:not_performed获用户批准 | PASS |
| 六语言OS拒网/后代/Unix echo/真实PG正控 | W8 capability；实际capture/measure执行绑定profile SHA | PASS |
| 四真实入口缺key零provider/DB/目录创建 | W9审计 | PASS |
| 13×3×35容量样本/独立RSS/同区间RPC/不变量 | W10：1365总样本=195 warmup+1170 measured；无性能阈值 | PASS |
| 19继承命令与当次M4完整34条 | serial runner，私有PGDATA；M4 before=after=current32文件 | PASS |
| 完整必需27项/子集拒绝/日志哈希引用/源码稳定 | W11；精确command集合与逐命令SHA；完整receipt | PASS |
| SQL_LOAD_ORDER | 未新增SQL | N/A |

M4当次receipt SHA-256：`a8eca711e89535945be15c34cf1c7b2d43404075f220667ec927d585801a7b31`。验收后完整`test_baseline.py` exit0，证据SHA-256 `08b076a9635f042aa489154d6b4cf27478ffe0dc1f78d3dac642a28c1b8288f5`。

实际容量、全部Done when结果、失败轮次及OS墙钟回拨诊断见[baseline review](v25-rust-control-pump-baseline-2026-11-07.md)。旧失败receipt均保留，未拼接为通过。六个M1目标、负零codec修订及M2完整2×2崩溃互操作仍属于后续工作。只作本地milestone提交，不push。

## M1 当次前置结果（2026-11-08）

以下不改写上表 M0 历史结果。M1 为 **INCOMPLETE**；完整 14 主命令、19 继承及当次 M4 未运行。

| M1 合同 | 当次证据 | 结果 |
|---|---|---|
| P0 / DEV-M1-1 的适用域与旧批准可达性 | 12 数值×2 形状的 PG18.4 配对；8 组指数格式差异超出现有负零范围，legacy 构造及 helper 摘要自洽合成 pin 匹配接受；5个差异 descriptor 以 PG 摘要加原输入构造被拒绝，未证生产项 | FAIL / BLOCKED；依计划 §3.6 停步 |
| P0 检测器正负控 | `test_m1_preflight.py`：漏/重复 case、数值类别输入绑定、reachability 伪造、误归负零、摘要篡改 | exit0，开发检查，不代表 M1 验收 |
| Rust workspace / readiness / six-delta / IPC / 六语言 | P0 尚未冻结，依赖链未启动 | UNVERIFIED |

详见 [M1 P0 停步记录](v25-m1-rust-contract-kernel-2026-11-08.md)。未修改 v24、旧 manifests、v5 或 delta rules；SQL_LOAD_ORDER=N/A；M1 不提交或推送。

2026-11-09追加：19词法输入/6条public install真实链调查已收集，证明slot SHA=pin SHA=PG text SHA，并区分原批准/读回批准；是调查证据，不是完整PG codec验收。[M1-ADJ-PGNUM-20261109规范裁决](v25-m1-pgnum-adjudication-2026-11-09.md)已登记（L2完成、L1失败），总设计§8/M1计划§9追加。raw JSONB来源能力、完整v6/31文件适用性、registry兼容门禁及全域差分仍UNVERIFIED，P0 BLOCKED保持；旧8个FAIL及M0历史结果不改写。

同日静态复核修订：P0采用隔离临时raw-driver探针和Python/reference校验，后续A2/A4/B3才执行正式Rust同corpus差分；完整裁决§7.1绑定原14命令。最低24格/16旧接受正控明确，不缩减case。`test_m1_preflight.py`本轮exit0；`test_baseline.py`本轮exit1（W0.historical缺两个冻结`/private/tmp/v24-m4-*` receipt，详见裁决§11）。这是当次复查失败，不回写上表M0历史PASS。

2026-11-09后续：用户授权按[M1锚点恢复裁决](v25-m1-anchor-recovery-adjudication-2026-11-09.md)推进后，两冻结receipt均在主项目归档精确SHA命中，原validator/32 source/各34日志通过，原路径排他恢复且在当前worktree私有保全。原baseline完整exit0；新增M1 pre-a1当前保全最终15检查/47负控exit0、candidate before=after。仅historical_exact/pre-a1启用，无新M4、无milestone acceptance；[独立Result与review对账](v25-m1-anchor-recovery-result-2026-11-09.md)。历史缺证已解决，raw-driver/PGNUM其余前置仍UNVERIFIED，P0 BLOCKED不变。

## M1 P0 修复后附录（2026-11-09，P0放行时执行结果）

本附录更新当前P0技术结果，不修改上文M0和早期P0历史。**P0参考验收完成，协调者最终文档一致性核验通过，P0-only已放行；M1 INCOMPLETE。** 632文件aggregate `cfcf2f02c3cc0662dce0b38576265f69e4f27454a459bde65450a8a1c57c25a2`，最终15命令exit0、完整identity before=after=current。协调者已独立核实精确命令/退出码、30份日志size/SHA及全对象identity一致。

| P0合同 | 当次实际证据／范围 | 结果 |
|---|---|---|
| PGNUM完整reference及旧批准双向兼容 | 24,672数值真实PG全量replay；主24格各match方法16/8，另8scale/精度格；原阶段/reason及1e-5拒绝保持 | PASS_REFERENCE |
| bootstrap/snapshot信任与秘密边界 | 完整重验/重算hash伪造、revision历史、Python canonical专属字段、escaped/hex秘密与单次pipe；15正控/62负控 | PASS_REFERENCE |
| 三codec及四类schema | Python默认/640/运行时关闭位数限制全corpus子进程；case status/reason/stage/not_returned/span条件；90检测负控/13来源负控 | PASS_REFERENCE |
| SQL/进程/网络ZERO | 完整服务器记录、事务序列、实际维护PID、不同login真实第三连接、真实除零去重；精确镜像/hash/继承OS白名单/native exec与UDP控制、raw kqueue独立窗口；24能力负控 | PASS_REFERENCE；仅固定可信执行集，不冒称任意native封闭 |
| 32 operations及V1–V4 | 12生产模板/15sites/20stats机械绑定；原journal27case；6条明确target的V4轨迹 | 合同冻结及reference通过；C4产品轨迹未执行 |
| v5完整适用性 | 原30payload＋index=31物理文件，3,606业务映射；21负控、原生成器逐bytes | PASS_REFERENCE；v5未改 |
| M1独立目标清单及runner禁用 | 14原ID、十PGNUMfamily、四schema、28,729唯一scenario及责任覆盖；56负控；真实M1 runner精确INCOMPLETE/exit2，missing/argparse不能假绿 | PASS_P0_CONTRACT；不是14产品命令执行 |
| 原基线与锚点 | 当次baseline、旧preflight检测器及historical_exact/pre-a1保全15检查/47负控实际exit0 | PASS_REFERENCE；未新跑完整M4 |
| 后续产品Rust/HostDb/六语言launcher/owner/G | 本次无正式workspace/A1；同corpus产品差分与完整M1仍待 | NOT STARTED / M1 INCOMPLETE |

完整O1–O8/V1–V5、每命令argv/exit/证据SHA和ZERO限制见 [独立Result](v25-m1-p0-result-2026-11-09.md)；32条review逐项见 [reconciliation](v25-m1-p0-new-modules-review-reconciliation-2026-11-09.md)，后续见 [handoff](v25-m1-p0-handoff-2026-11-09.md)。有效Oracle不重复收费review；失败与ENOTSUP保留，动态文档在aggregate外。SQL_LOAD_ORDER=N/A，无Git集成操作。

## M1 A1 附录（2026-11-09，当前）

**A1 PASS；M1 INCOMPLETE，A2及后续未启动。** 本轮不重审P0；旧P0表中的NOT STARTED及632文件identity为其放行时状态。当前独立A1候选648文件，aggregate `8a98230dee3c56088683391fa54068d6889082722e105f36044f10afc17084d6`，实施方及协调侧完整before/after对象一致，原P0的632个源文件逐size/SHA保全。

| A1合同 | 当次实际证据 | 结果 |
|---|---|---|
| 两crate、stable、正式lock | pump lib+binary/独立launcher binary；stable1.96.0；lock独立离线生成并在验收重新生成核原bytes；125外包identity完全匹配批准集合 | PASS_A1 |
| 两feature图及互斥 | live125节点=probe；gate97节点=独立六根批准recipe；默认Fake构建正控、both/neither实际exit101+diagnostic | PASS_A1 |
| source/config/build闭包 | 新A1manifest，复制前后size/SHA绑定、125包7,997解包文件对archive核验、每命令漂移检查、配置隔离、工具/binary冻结 | PASS_A1；不是完整M1 runner identity |
| 构建命令及控制 | 协调侧独立build exit0（25条内部命令）、基础控制39项exit0、review控制39项exit0；实际timeout/取消/后代退出见证、故意错误清理反例 | PASS_A1 |
| 当前runner边界 | 原M0 guard `m0_production_rust_forbidden`/exit1、零产品/继承命令；未修改旧锚点或凑exit2 | FAIL_CLOSED_BOUNDARY；非M1验收 |
| 产品codec/DB/launcher/owner/IPC及G | 两binary仅骨架refusal/exit2；A2+与14主命令/19继承/当次M4未运行 | NOT STARTED / M1 INCOMPLETE |

完整命令/退出码/工件SHA见 [A1 Result](v25-m1-a1-result-2026-11-09.md)，一次双lane审查19项及修复见 [reconciliation](v25-m1-a1-review-reconciliation-2026-11-09.md)，下一阶段见 [handoff](v25-m1-a1-handoff-2026-11-09.md)。协调侧独立证据为 `prompt-exports/v25-m1-a1-coordinator-20261109/independent-final-01`。无新SQL/SQL_LOAD_ORDER=N/A；无真实provider或下载，无暂存/commit/push/main切换。

## M1 连续推进附录（2026-11-09，最新）

用户已授权A2至G连续推进，前节“A2未启动”保留为A1放行历史。**M1 INCOMPLETE**，没有新milestone receipt。

| 合同范围 | 当前实际证据 | 状态 |
|---|---|---|
| A2 types／三codec | 新pair实施中；完整PGNUM产品回放、20 stats、Unicode/depth及安全构建闭包待最终候选和独立验收 | IMPLEMENTING／未验收 |
| A4固定driver早期能力 | 协调者独立批次15精确事件exit0；11,778原文件集合/size/SHA/mode与日志独立核对；fixture关闭移除 | PASS_EARLY_CAPABILITY_ONLY |
| 正式A4 HostDb／clock | 必须另验九reader、R15、实际RFQ消费与IDLE、clock及产品PGNUM；早期探针不替代 | PENDING |
| 完整M1／资源 | 磁盘约2.4GiB；历史失败保留，仅准许一个受限A2实施批次，独立构建与全M1资源待保障 | INCOMPLETE |

见[A4独立Result](v25-m1-a4-driver-probe-result-2026-11-09.md)和[连续推进记录](v25-m1-orchestration-progress-2026-11-09.md)。当前source已演进，A1 aggregate不作为A2身份；保护边界与六delta不放宽，未暂存/提交/推送。

A2候选首批差分实际FAIL／6项，136,103精确case／24,672 PGNUM完整消费，29命令与58日志由协调者逐项核验。异常映射源码修复仅小型控制通过；唯一一次双lane review已完成，最短binary64等确定缺陷经协调者实际反例确认，修复交原pair，见[完整对账](v25-m1-a2-review-reconciliation-2026-11-09.md)。修复后Rust完整回放／协调者独立干净构建尚未执行，磁盘约1.7GiB；本行保持FAIL_CHECKPOINT／A2未验收，不拼接不同候选PASS。

R11原helper上下文问题已完成单项责任澄清（不是二次A2 review），见[具名规则/全主张对账](v25-m1-helper-resource-clarification-2026-11-09.md)。协调者独立1436行/24组同值异栈观察与pair2178行分别保全。真实canonical模块的std-only formatter24,872项零差异；编码258项修正期望后仍有2项未闭合深度边界待核。状态为LOCAL_PROBE_ONLY／A2 INCOMPLETE；完整Rust构建、同corpus及协调者独立干净构建尚缺，当前磁盘约1.8GiB低于开工floor。

最新662文件修复候选 `2ee0b6ef…3412b073` 已冻结，source/Python完整对象独立核验稳定，同258项模块重跑零差异。协调者完整A2入口实际exit2／UNVERIFIED:a2_disk_floor：224,813请求准备后free1,963,917,312bytes，未达到缓存复制前2GiB；产品/Cargo执行0，无新产品build。详见[当前Result](v25-m1-a2-repair-result-2026-11-09.md)。A2全产品验收仍未完成，所有后续依赖项保持PENDING，M1 INCOMPLETE；pair均Completed，无Git写操作。

## M1 A2 独立验收（2026-11-10，当前覆盖）

**A2 PASS；M1 INCOMPLETE。** 上文为历史失败与局部probe；新662文件aggregate `113d1092b486e4cc78caba3368b25a81bbbd659281e6671d04b14b63bde94b91` 经pair及协调者两个独立fresh全量构建，source/Python before=after=current。证据根 `prompt-exports/v25-m1-a2-resume-coordinator-20261110-01`，放行 `closeout-02/coordinator-a2-release.json`。

| 责任 | 当次实际覆盖 | 状态 |
|---|---|---|
| A2全部适用byte vectors／三codec | 两批各224,813真实Rust cases，精确ID/request/response/expectation相同，零差异；原v5 30payload＋index未改 | PASS_A2 |
| PGNUM／来源链 | 24,672 PGNUM、seeds0/1/25，49,416 codec隔离，24,647原wire/slice/token/span及24,647 reader-view | PASS_A2_CODEC；DB生命周期/批准执行仍归A4/B3 |
| 数值／Unicode／depth负控 | 88,074 powers、12,288 repr、504 scanner-budget、Python bytes/strictUTF8分域、精确reason/class/phase/SQLSTATE、J独立深域 | PASS_A2 |
| 20stats／token | 20字段与Python同序，66常规stats＋8深层bytes，token原值/严格相等 | PASS_A2；非C3调度验收 |
| helper责任profile | 25,210必需真实Python观测，零resource，成功bytes参加Rust比较；9诊断＋22负控 | PASS_A2_ORACLE_AND_DIFFERENTIAL；无B3资格 |
| 构建／检测闭包 | 每批29内命令（25×0、2×101、2×2），4helper＋外层均0；136日志独立hash；125包/7,997文件、gate97/live125图 | PASS_A2；live仅编译 |
| review修复／policy | 原accepted修复逐项关闭；当前真实模块checked正控及私有字段E0451负控，漂移/精确集/错误域检测通过 | PASS_A2；原rejected保持 |
| 保护／Git | v24/M0保护零diff，644个A1文件不变，仅4获授权演进＋14新增；空index/HEAD/branch稳定，无阶段commit | PASS_A2 |
| A3／正式A4／B/C/G | 尚未产品验收；generic guard六语言attestation仍属B3/G；两binary仍骨架 | PENDING／M1 INCOMPLETE |

见[独立Result及原review修复闭环](v25-m1-a2-result-2026-11-10.md)、[后续交接](v25-m1-a2-handoff-2026-11-10.md)。完整14主命令／19继承／当次M4 34项未运行，不以A2代替完整M1。

## M1 A3 journal 独立验收（2026-11-10，最新覆盖）

**A3 PASS，M1 INCOMPLETE。** 676文件aggregate `2d1b2eef9279c776e52f67a6a4fcb4d231a9474a5b714850f35e937400fdc77c`，pair candidate-10与协调者independent-01两次fresh完整入口均exit0。源码／Python输入before=after=current，源码／build及各artifact分别冻结；[Result](v25-m1-a3-result-2026-11-10.md)／[handoff](v25-m1-a3-handoff-2026-11-10.md)，协调根`prompt-exports/v25-m1-a3-coordinator-20261110-01`。

| 合同责任 | 当前实际证据 | 状态 |
|---|---|---|
| JOURNAL-READ／互读 | 各762唯一case，reader321；六event、optional/open历史域、原bytes/错误次序、py→rs→py；原367输入保全 | PASS_A3 |
| JOURNAL-OPEN／DURABLE | 同fd真实flock及进程存活时重取、三锁ID、size0双fsync、tail裁剪、多块read／mkdir竞争、16 open故障／8 append故障／2 cleanup／8非法fault | PASS_A3 |
| RECOVERY-INDEX／PAYLOAD | 三索引排除与首现顺序、六event has/last；403写拒绝、真实8个原settlement调用点和两terminal修复；原Python bytes | PASS_A3 |
| 故障／poison／检测 | 19指定reason检测、8闭包、2实际response漂移、2独立seed再生成、3锁篡改、真实required-check mutant检出；原file/seq/index后置条件 | PASS_A3；C2仍须正确停止owner |
| 构建／模式／证据 | 每批39内命令（32×0/2×101/2×2/3×1）均符合预期；两批180外部＋8内嵌日志核hash；五artifact0700，每批183边界观测 | PASS_A3；live仅编译 |
| A2完整回归／保全 | 各224813真实Rust／24672 PGNUM／三seed／25210必需H，固定A2bytes；原668归档全匹配，659旧源不变＋3授权演进＋14新增 | PASS_A3_REGRESSION；非A4/B3资格 |
| 后续 | 正式A4源码实施／build及PG待空间；B1准备完成、仅私有源码草稿尚未整合；B/C/G、14主/19继承/当次M4仍未验收，两binary仍骨架，原floor不降 | PENDING／M1 INCOMPLETE |

唯一A3 review全部accepted按新Result闭合，原审查记录及06/09未放行历史保留，无unresolved或新运行时豁免。保护面／秘密／Git检查通过，未暂存／提交／推送；SQL_LOAD_ORDER=N/A。

A4 final-02补充（仍非阶段验收）：691源aggregate `1f3936a8fe5a6aa04a06b5e7d6389561bf1de4d1a9d8bdb39d11436763bcb958`，static05/rustfmt实际exit0；最小lint在复制scanner预检exit1，Cargo/Rust/PG均0。协调者实际核两份691源重建映射/9805失败现场文件及原命令日志。唯一scope审查1 lane完成/1失败，R01–R11见[完整对账](v25-m1-a4-review-reconciliation-2026-11-10.md)，全部accepted但修复/完整实测OPEN；固定driver隐式prepare多RFQ已由依赖源码核实。DB/RFQ/clock/SQL/audit/秘密/runner格仍UNVERIFIED，不能以静态、旧probe或A2/A3替代。修复由原A4 pair接手；完整双批空间至少13GiB而当前约4.37GiB，保留floor和旧现场。

续行覆盖（非阶段验收）：协调者独立四项duplex控制通过；五项原HostDB发送oracle通过；B1私有02的92文件、26输入×三入口×三seed原Python观察，以及B2只读准备11交付文件，均已核原始记录／size／SHA／权限。Rust／正式PG执行0，B1/B2未放行。A4增加的canonical首插入序只读hook及真实suite仍属新候选，完整类型／lint／PG／回归／scope review和独立验收待；不以A2/A3旧aggregate覆盖当前源码。参见[实时进度](v25-m1-orchestration-progress-2026-11-09.md)，M1 INCOMPLETE。

| 后续检查点 | 实际已核证范围 | 验收边界 |
|---|---|---|
| A4 R01–R11修复 | 691源86484…dc05f完整重建/18owned；协调者fresh静态入口exit0，两批每批27repair/6runner/8audit/12claim，26nested commands/52日志/16poison子例核hash | IMPLEMENTED / FULL_VALIDATION_OPEN；无Rust/PG通过 |
| A4复制闭包 | 历史复制顺序FAIL保全；A4自有relative字符串排序override及7个真实复制正负控通过，未改旧validator | 已修复并静态核证；完整Rust/PG未验收 |
| B1私有03 | 228精确文件/177旧文件保全、607义务/6679断言/6634唯一ID、72原Python观察及13gate组件child核证 | 尚未整合/编译，5731全叶原expected及全部Rust未执行；6项边界/资源阻塞不豁免 |
| B1 caller资料 | 68条真实原Python观察、728项身份/profile before=after、42份完整H bytes/9组双H已核；RESOURCE.004依既有§2.5作新增调查角色对账、保留原失败；RESOURCE.009资料已具备 | B1 UNVERIFIED；B3 NOT_GRANTED；正式角色接线/产品验证待办 |

完整A4双批/PG、B/C/G及14主/19继承/当次34仍未完成；source身份按新候选演进，A2/A3历史receipt保持。

最新A4为691源、aggregate `cdf576ab7e39592baf6a4315d87e99f000a3a024205e87de36564a460d937287`。当前pair/协调者fresh static两批每批27repair/6runner/8audit/12claim/7copy、26nested命令/52日志和16poison均已核，仅SOURCE_AND_STATIC。历史9c38 graph/lock/fmt0、Clippy101/len_zero保留；当前cdf576单表达式等价修复后新lint实际exit1/`a4_lint_start_floor`，Cargo未启动。10334失败工件及19nested命令/38日志、9894来源cache保全核过，没有当前成功build/binary identity，不沿用旧候选成绩。见[A4 Result](v25-m1-a4-result-2026-11-10.md)/[handoff](v25-m1-a4-handoff-2026-11-10.md)和[B1检查点](v25-m1-b1-source-checkpoint-2026-11-10.md)。R01–R11保持IMPLEMENTED / FULL_VALIDATION_OPEN；无PG owner/fixture，完整双批至少13GiB而恢复实测约2.71GiB。全部pair已Completed，M1 INCOMPLETE，无阶段Git写动作。

历史覆盖（14b8首full启动时）：cdf576追加新lint实际Clippy101的四条driver诊断已最小修复，新691源 `14b8e7185097fc2785bd055dfddc7e7b5327d70b55b726af30bf3aca9580faf0`，仅driver变化。新entry及graph/lock/fmt/Clippy全0，协调者 `driver-lint-independent-audit-01/result.json`实核11054工件、15命令30日志、6nested12日志、691原源重建及9894只读home/工具before=after；仅CLIPPY_ONLY。旧失败批10995工件独立保全核查见 `lint-resume-independent-audit-02`，原101不改写。free实际恢复至约16.18GB并满足13GiB规划后，协调者已明确解除full hold；原A4 pair现独占PGfixture执行首完整batch，第二独立batch仍待其交还后串行执行。A4格仍UNVERIFIED、R01–R11 FULL_VALIDATION_OPEN，M1 INCOMPLETE，不提前计Rust测试/真实PG/229责任/27detector通过。

最新覆盖：14b8首full实际exit1于helper bootstrap；此前39命令及五产物/A2-A3回归已独立核，真实A4 PG未开始。E01失败保全/E02 uv上下文/E03临时计量已具名登记。当前691源 `4b5d14cbfb8a6b3b4bddaeebde1b3528c989f74f426efb058c2719a3d73c8320`仅两条A4 harness修复；协调者 `bootstrap-retention-independent-audit-01/result.json`重hash691归档源/18owned，fresh static exit0、18新增保全控制通过。当前结果仅静态/无PG，不替代229责任、27detector、24672真实PGNUM或R01–R11完整后置条件。A4仍UNVERIFIED，M1 INCOMPLETE；B1已恢复冻结同源5731原始观测，Rust整合未验。

续行覆盖：full02于真实PG seed_context以42703/exit1停止，产品driver未启动；39命令/78日志/五binary及20,065工件记录已独立核实，失败runtime实际保留且PG停止。新691源 `6942199bf6fba3f14750b95b5893a737c207b8de92c4463c878ac976d5e63344`仅修owner_fiber_id join，协调者fresh static exit0、另690源/Python不变。PG-only诊断提案不记正式build/PASS，两fresh full及229/27/24672完整验收仍OPEN，A4 UNVERIFIED/M1 INCOMPLETE。B1的5731原Python叶观察及B3的29件准备资料现已核，均不替代正式Rust或资格。

用户停止检查点：PG-only01实际exit1/E05 str.hex，42原logs和1211精确工件核验通过，actual失败runtime保留/PG停止/所有权交还；229/27/24672未完成，A4格仍UNVERIFIED。E05未实施，source仍6942/691，全部pair已结束；无删除/阶段Git动作。恢复入口见[明日提示词](v25-m1-resume-prompt-2026-11-10.md)，M1 INCOMPLETE。


## M1 B2 wire/process 合同验收（2026-11-26，当前覆盖）

计划：[v25 M1-B2 wire/process 合同实施与验收计划](../../plans/v25-m1-b2-wire-process-plan-2026-11-25.md)（含 §3.7.2 E5 阻断裁决与 untitled-69DFC4 修订）。分支 `v25/m1-b2-2026-11-25` 自 BASE=`e2dd713c`；链 `e2dd713c→217088a→b7641a4→637ed15→2a345259→closeout`；`Cargo.lock` digest `4fb7b146…` 全链不变；A2 共享离线 cache 前后相等（唯一非语义漂移 `.global-cache`）。

| Gate | Command | Exit | Seconds | Evidence / scope |
|---|---|---:|---:|---|
| 创建边探针（E0 前置，GO） | `/private/tmp` 一次性 cargo 注入探针（三真实场景） | 0 | — | probe-receipt `prompt-exports/v25-b2-e1-spawn-creation-0a9f5f54-bc9e-4c32-a2a7-be6df0b43c0d/probe-receipt.json` SHA `2d121dcf…`；pre_exec 停滞 D≈602/603ms 整组 KILL/返回、零迟到 exec；cache inventory 前后相等 |
| E1 dev prepare + 最小回放 | gate `--phase prepare`；`--phase replay --case-id ×3` | 0 / 0 | 26.42 / 0.84 | dev build-record `36ed2453…`；最小回放 receipt `3558b825…`（3 case 双路 typed 全等）；生产 run_once smoke exit 0（非 L3） |
| E2 全量 L1 | `--phase replay --seed 0 --build-record <E2 dev prepare 56d31841…>` | 0 | 6.43 | receipt `150daf6a…`；107/107 执行成员双路 typed 全等（99 wire + 8 process 真实 OS 见证含 nested 四 outcomes） |
| E3 preflight（最终） | `--phase controls --scope preflight`（E3 dev prepare 锚） | 0 | 116.98 | receipt `b73f60a6…`；counts 24 fake/5 族/3 mutant×6 检出/12 native；五项 Oracle 补强后 26→33 自测（见 WIP 链行） |
| E4 候选 1 正式 prepare + controls 复核 | `--phase prepare` + `--phase controls --scope preflight` | 0 / 0 | 29.0 / 119.4 | build-record `dd213e46…`、manifest `db260a83…`；controls receipt `3a851970…`；候选 1 因 E5 入口缺口 SUPERSEDED_BY_E4B，字节副本保全于 `v25-b2-e5b-supersede-record-20261126-01/`（SHA 见 supersede-record） |
| WIP2 dev 全量验证（修复①后） | prepare/最小回放/preflight(26)/lifecycle 烟测/L2 dry-run | 0 | 合计≈399 | prepare `6289020b…`、preflight `f31fce4a…`、lifecycle `afae9065…`（RSS 主法生效双 PID、无回退）、L2 dry-run `e5420015…`（development 恒 false、四快照全等、双 seed 语义相等） |
| E5 阻断红证据 | WIP2 字节上 harness ×2 + formal 失败 receipt | — | — | `v25-b2-e5c-red-evidence-20261126-01/red-evidence.json` `0c3f564e…`（live 往返+合成形块+`b2_candidate_state_drift`）；green `39fa9e80…`（修复后整段五相位） |
| WIP3 修复链 dev 验证 | 同上五相位 on WIP3 字节 | 0 | 合计≈407 | prepare `121d7020…`、preflight(33) `3d631551…`、lifecycle `c2cb4e0b…`、L2 dry-run `65f27121…`；候选 2 prepare `d40ed97b…`/manifest `d3bae8d9…`（controls 于 C7 状态依赖失败 `47d52af4` 前置版，receipt 保全） |
| WIP4+扫描 dev 验证 | 同上五相位 on WIP4 字节 `81e93652…` | 0 | 合计≈407 | scan-record `e4ee1ec6…`（2 处同类转换+3 处登记不改+绊线 6==6/4==4）；prepare `e4310dc1…`、preflight(33) `62180983…`、lifecycle `7d5bcf00…`、L2 dry-run `1dce0356…` |
| 候选 3 正式 prepare + controls 复核 | `--phase prepare` + `--phase controls --scope preflight` | 0 / 0 | 28.1 / 131.4 | build-record `126af0b5…`、manifest `ed35636a…`、kind=candidate（四段链 R1–R9 全过、pin 漂移=0）；controls receipt `47d52af4…`（33 自测全绿含 C7 候选态判别与入口可达） |
| E5 候选绑定 lifecycle | `--phase controls --scope lifecycle --build-record <126af0b5…>` | 0 | 2.3 | lifecycle-receipt `903ad27d…`；witness：interrupted/timeout/signal 9/returncode None、双 EOF、直属 reap、group_gone、独立 absence；RSS proc_pid_rusage 双 PID 峰 16.3MiB、`sampled_ps_rss=false`、`rusage_children_used=false` |
| E5 最终 L2（同 tree 双 seed） | `--phase l2 --seeds 0,25 --build-record <126af0b5…> --lifecycle-receipt <903ad27d…>` | 0 | 243.2 | **唯一 receipt `f31ca3be…`，`b2_acceptance=true`**；每 seed 107 回放+5 族+12 native+3 mutant×6 检出+lifecycle_bound；四快照全等（HEAD `2a345259`）、双 seed 语义摘要相等（digest `d9a08064f020`）；243.2s≤1,800s；45.2MiB logical／47.5MiB allocated≤512MiB 双口径；mutant target 用后全回收 |


## M1 B3 registry/launcher 合同验收（2026-11-28，当前覆盖）

计划：[v25 M1-B3 registry/launcher 实施与验收计划](../../plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md)（冻结 SHA-256 `92bcacbf…dff9`；该 B3 计划文件按批准保持未跟踪）。分支 `v25/m1-b3-2026-11-26` 自 BASE=`77fe5541`；链 `77fe5541→0ba00d5→23d6240→closeout`；候选 gate `v25/tests/test_b3_contract.py` SHA-256 `578a2eb0cc6e7326a7b3206893bfebd6f37033888bf8c427ef812d02d5224e06`；candidate manifest SHA-256 `7af88ba3a951d6ddfb0567fa9b201a5966e98615c47c42909a2e9a76a62b7b02`；`Cargo.lock` digest `4fb7b146…` 全链不变。

| Gate | Command | Exit | Seconds | Evidence / scope |
|---|---|---:|---:|---|
| candidate source-control audit | external R1–R9 audit on committed candidate tree | 0 | — | pre/post audit pass：branch/linear chain/two authorized WIP segments/index/v25 cleanliness/signature blobs exact；untracked under `v25` exactly `v25/gate/b3_identity_manifest.json` |
| formal prepare | `python3.12 v25/tests/test_b3_contract.py --phase prepare` | 0 | — | build-record SHA `8fc4be9f9d7ae18355cd993fef80581e549ddb9a51604e5a81d1a487fe72ef11`；六语言 artifact、launcher、approval snapshot、bootstrap source、attestation/schema 验证全绿 |
| recorded replay seed 0 | `--phase replay --seed 0` | 0 | — | receipt SHA `1a79d86eb47c8d003f0f960b3f4a9cd50bc411ec994d32d9263d4334a16d2326`；24,672 canonical cases mismatch 0；32/32 approval rows exact，R=16（accepted 10/rejected 6），13 negative controls exact |
| recorded replay seed 25 | `--phase replay --seed 25` | 0 | — | receipt SHA `678eceb1c8e3e9b0e317213e73789043b6cdfe1fa1284a5a985e43c54038e4bc`；同等计数；seed-stable digest 与 seed 0 相等 |
| controls/lifecycle | `--phase controls --scope lifecycle` | 0 | — | lifecycle receipt SHA `bad40e21d8e2243b4d5bb013d3eabbcb925482d433324bd08e856006bb2e77eb`；6 languages × 4 operations exact；per-operation `proc_pid_rusage/RUSAGE_INFO_V4`；max lifetime RSS 13371096 bytes |
| controls/preflight | `--phase controls --scope preflight` | 0 | — | receipt SHA `c933c2bf82dd92133bb08e19fff0bd075a19fea9c04b3d0e4497f4dda797f07f`；self-tests 28/28、mutants 4/4 killed；ENV-FD、OS-GUARD-L123、compile-fail E0277/E0451、attestation harness 全绿 |
| exec witness validation | same preflight/L2 native harness evidence | 0 | — | Go/Rust/Swift each W1+W2a+W2b+W3 pass；artifact SHA mechanically equals lifecycle SHA；direct negative=`pre_image_mismatch`，fork/not-exec mutant=`fork_not_exec_detected` |
| L2 seed 0 | `--phase l2 --seed 0` | 0 | — | component L2 receipt SHA `e10dd6549b2f79a118c9359c1b948a37ba7ab2048c140594f71d5e7e5467356d`（component remains `b3_acceptance=false`）；identity before/after equal |
| L2 seed 25 | `--phase l2 --seed 25` | 0 | — | component L2 receipt SHA `e41ce4183ced2ccdf6719eb6be7f5b07b788664a97580f54abcb369150a2198a`；stable digest `b7b6243610405e0c3837ecbe5eece4b69c40e1c97507d48d9b7a367dcd6f9e97` equals seed 0，approval/canonical order hashes and temp names differ as designed |
| owner-ruled pump regression | `cargo test --workspace --no-default-features --features gate-fake --locked --offline` | 0 | — | regression SHA `8640f5f3603b3206ea80425d6fdbae775e26488c10e2f95468a3b6c553412295`；37 passed / 0 failed / 24 ignored across 18 sections；frozen B1 A2 input + A4 skip shim + deny-read `/Users/wxl/.cargo`；Cargo.lock unchanged |
| final L2 acceptance receipt | closeout orchestrator synthesis from fresh formal evidence | 0 | 502.541 | **unique receipt `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`，`b3_acceptance=true`**；four identity snapshots exact；evidence logical bytes 862333 ≤512MiB；scope exclusions exact；M1 remains INCOMPLETE |


## 2026-11-29 C1 provider/history/pricing 合同收尾矩阵（只追加）

| Gate | Command | Exit | Seconds | Evidence / scope |
|---|---|---:|---:|---|
| C1 candidate L2（同进程双 seed，PASS） | `uv run python v25/tests/test_c1_contract.py --phase l2 --evidence-dir prompt-exports/c1-candidate-l2-20261129-formal01 --seeds 0,25`（外层 deny-network guard，`PG_AGENT_C1_EVIDENCE_DIR`/`PG_AGENT_C1_SEEDS=0,25` 严格耦合） | 0 | 191.93 | **唯一 receipt `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`，`acceptance=true`**；seed 0/25 各 282/282 rows，family 全非零且计数相同（49/57/8/126/10/2/22/8）；frozen 55/55、controls 225/225、B0 anchors 4/4、chains 2/2；双 seed output hash map 相等；四份身份快照同 `9a64b446…`；R1–R9 全 true；8 个真实 FakeTransport lifecycle rows typed-equal；9 个 harness mutations 全拒绝； evidence final 10,314,995 logical bytes / 10,891,776 allocated bytes、peak bound 445,418,862 bytes <512MiB；边界=live-only-compile、无真实 provider/network/PostgreSQL，GAP=`GAP-SCENARIO-TARGET` |
| C1 closeout full-workspace regression | `cargo test --manifest-path v25/rust/Cargo.toml --workspace --no-default-features --features gate-fake --locked --offline`（cwd=`/` 隔离仓库外祖先 cargo config、deny-network/protect-rust guard、frozen A2 input、runner shim） | 0 | 160.33 | regression `ad3502e5eebcc46086efc8dc6980a97e6303faf48a43af3443c5b3b02e6f4a73`；135 passed / 0 failed / 24 ignored across 18 sections；A2 response 159,603,235B SHA `9dc30a85…` hashed-then-deleted；A4 replay excluded by shim；`c1_contract_driver` bare-cargo skip shim，authoritative execution 为 candidate L2 282×2；Cargo.lock unchanged |
| B2/B3 protected bytes + identity blob review | read-only archive/Git blob/current-file hash review（无历史 L2 重跑） | 0 | — | review `bf4dc8281792831edea2b200b377fb190fdfe1c757e4e3503ea5adc6e6030916`；B2 archived L2 receipt `f31ca3be…` acceptance true、B2 lifecycle `903ad27d7896…`、B3 receipt `97e0168a…` acceptance true；B1/B2/B3 manifests、B2/B3 gates/profiles、Cargo.lock current bytes 与 HEAD blob 全等 |

Harness setup history（非产品失败）：第一次手工 regression 从仓库 cwd 直接调用 cargo，继承仓库外祖先 `.cargo/config.toml` 的 rsproxy source replacement，离线 crates.io cache 不匹配，未进入编译；随后正确 cwd 的 lib-only smoke 通过但不含 integration drivers；一次 broad multi-target 尝试因 A2 driver 无 owned request env 而失败；第一次 full-workspace 尝试缺 `--manifest-path` 立即退出；第二次 full-workspace 在 archived S4 fixture 未恢复时达到 132 passed/24 ignored 后仅 3 个 S4 evidence-existence 测试失败。最终 fresh run 恢复 archive 中 `evidence/` 子树后全绿；以上 setup attempts 不替代、也不削弱最终 regression。
