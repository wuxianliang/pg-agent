# v25 M1 B1 收尾 DEEP PLAN

日期：2026-11-13。状态：**REVIEWED / 两路 Oracle 已完成，协调者已按源码对账并修订，可作后续 P 实施合同**。产品状态：**P_UNIMPLEMENTED / B1 UNVERIFIED / M1 INCOMPLETE**。

本轮交付范围是 B1 收尾计划及评审对账；不实施源码、不运行 controls/prefix/FULL、不开 PG/provider、不归档或 Git 写。本稿中的实施、派工和执行均为后续动作，不代表已经发生。交接提示词是取证输入；其“直接实施、推进全部 M1”不扩大用户本次“给 B1 收尾写 DEEP PLAN”的交付范围。

## 1. 目标、权威与完成定义

目标：把已接受的 r3 P 修复变成可分工、可逐步验真、失败即停止的执行合同，取得**同一最终修复版本的 fresh prefix、FULL1、FULL2 及各自独立审计**，再发布 B1 技术 release。这里的“同一版本”指共同源码/规范/Python/external 身份；各批 path-bound candidate_key、home/target/build/binary/PGID/birth 必须分别真实记录，不强行相等。

权威顺序：用户本轮范围 → AGENTS.md → 原 M1 规格与总收尾合同 → r3 §9 及其保留约束 → 本稿的执行细化。历史 r2、prefix-03、静态模板只提供来源与已有控制，不覆盖 r3。若后续发现真正的冻结面冲突，保留失败并具名处理；不得以本稿放宽旧合同。

主要输入：

- 交接：`docs/reviews/v25-m1-resume-prompt-2026-11-13-r3.md`。
- 总合同：`docs/plans/v25-m1-completion-recovery-2026-11-12.md`，B1 release 后仍有 B2→B3→C1→C2→C3→C4→C5→G。
- 修复合同：`docs/plans/v25-m1-b1-joint-repair-r3-2026-11-13.md`，**§9 优先于前文简写**。
- 已采纳 critique：`docs/reviews/v25-m1-b1-joint-repair-r3-design-critique-2026-11-13.md`；不重新裁决其两 Blocker/五 Major。
- checkpoint：`prompt-exports/v25-m1-b1-r3-p-implementation-20261113-01/{CHECKPOINT.json,CLEANUP-CHECKPOINT.json,ROOT-NATIVE-CLEANUP.json}`。
- 执行配方：`prompt-exports/v25-m1-b1-validation-preparation-20261113-01/recipes/{SOURCE-FINALIZATION.json,PREFIX-INDEPENDENT-AUDIT.json,FULL-INDEPENDENT-AUDIT.json}`。它们不是已执行结果；其中旧暂停措辞、W2C pending、7023 源 pins 必须按当前事实逐项实例化，不直接执行历史 package。

B1 release 的合取条件：P（或合法触发的 Q）源码合同成立；全部适用有限控制通过；frozen689 与 insert-only 规则成立；新 source/closure/R4 完成；唯一 fresh278 prefix 独立通过其诊断合同；fresh FULL1 完整独立验收；同版本 fresh FULL2 完整独立验收；每批 supplemental audit、所有资源/清理/PG 责任闭合；公开 Result 与 receipt 精确引用这些证据。任一项缺失保持 B1 UNVERIFIED。B1 release 不等于 M1 完成，也不修改产品 evidence 中原本为 false 的 acceptance/business/m1 字段。

## 2. 本轮只读取证与历史事实

### 2.1 当前读取结果

以下是本轮实际只读核验，不是 gate 结果：

| 项目 | 结果 |
|---|---|
| 根 / binding | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` / `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` |
| 分支 / HEAD | `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f` |
| Git status | 既有 4 tracked modified / 1517 untracked；本轮写计划前观察。既有并行改动保留 |
| 交接 size/SHA | 12217 / `b97c584403f9a683ff10aa08a3b8c8f8730788bc18ca06c2dd205802ba8b25ea` |
| r3 size/SHA | 32226 / `8bffc6d48e7b8b053060ad811a7f2e423702adc62d483bb509a8fe6e994053d2` |
| regression size/SHA | 7023 / `9b1adfcc3654343f8e93efe9bb32a0612cab7e53e06b856a1996d280668ad856` |
| 749 原源记录 | `finalized/prefix-03/CURRENT-SOURCE.json` 的749项逐文件 size/SHA 均匹配；记录 aggregate `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631`。这不是重新展开当前 manifest 的新增/删除检查 |
| frozen689 | 从 `CURRENT-A4-SOURCE-691.json` 排除 canonical.rs/lib.rs 两项，剩余689逐项 size/SHA 匹配；两 insert-only 规则在实施后另核 |
| 新 test | `v25/tests/test_b1_prior_lifetime_controls.py` 不存在 |
| external declaration | 4670303 B / `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`；本轮核文件 bytes，不声称重验其1443成员 metadata |
| 空闲观测 | `statvfs.f_bavail*f_frsize = 21296390144 B`（约19.83 GiB）；不是运行资格，不能沿用为 launch 读数 |

函数源码含末行换行的精确 pins：

| 函数 | bytes | SHA256 |
|---|---:|---|
| `run_prior` | 1550 | `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568` |
| `run_a4` | 1569 | `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2` |
| `_request_bytes_equal` | 713 | `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b` |

### 2.2 纠正 checkpoint 的一项范围判断

`CHECKPOINT.json.blocking_risk.scope_note` 声称旧 `test_b1_prior_glue_controls.py` 在 frozen689，且将其称为预计不适用。**本轮核原691清单，实际不含该文件；当前749清单包含它。** 文件为18596 B / `4b5f4b6da47cc8c5480edf80242a926851a035c6519d10eba1c86358eb74edf7`。

因此可在 P 的合法测试范围中迁移该 test：更新原 expected-retention 假设与 exact-approved-edit inverse；不能跳过整文件、删除负控或修改 frozen689 来迁就它。此判断来自清单，不依赖 checkpoint 的措辞；checkpoint 保持原件，本稿与对账文档记录纠正。

### 2.3 不能改写的历史

prefix-03 的266命令（含23compile）、第267尚无 intent、A3 journals0..28、owned2306867200 B/worker2265481216 B 超限，均为失败历史。worker -15 / Guardian2 / foreground1，不以 outer classified2 混同三者。native GONE/reaped/errors[] 与 owner postflight AssertionError 并存，PG_owner 未 accepted/returned；“未取得 PG”不是成功交还。

无 heap/census/中断栈，不归因 allocator、cycle 或唯一对象。266+18 诊断覆盖284 ID 不等于同候选同批 FULL。交接前269已知组 ESRCH 只说明当时的已知组观察；不自动证明未来批清理，也不补齐三个搜索 job 缺失的 individual PID/PGID/wait/reap。P 尚无新运行。

## 3. 修改范围与执行责任

本稿为一个 B1 收尾依赖图，不新建可拆提交的 M1 milestone。后续执行时可由协调者分配实施与独立审计；同一运行的生产者不得仅凭自己的“完成”声明验收。当前计划轮不启动子 agent。

| 路径/域 | P 允许动作 | 绝不借机改动 |
|---|---|---|
| `v25/harness/m1_b1_regression.py` | 私有 imports/helpers 与 `_b1_prior_glue` 生命周期改造 | `run_prior`/`run_a4`/`_request_bytes_equal` 函数字节 |
| `v25/tests/test_b1_prior_lifetime_controls.py`（新） | P writer/scan/restore/identity/lifetime 正负控 | 用实现镜像代替原比较器行为验证 |
| `v25/tests/test_b1_prior_glue_controls.py` | 有界迁移旧 inverse、生命周期小载荷、必要 test namespace/shape；保留原控制义务 | 标为 inapplicable、禁用整文件、改原 frozen oracle |
| 新 `prompt-exports/` 批目录 | spill/pin/marker 审计、控制回执、新 lane package/readers/delivery | 覆盖旧 receipt、旧失败、旧 R4 或旧 package |
| `m1_b1_suite.py`、Q test | **仅 Q 合法触发后**有界四根 checkpoint | P 阶段预先实施 Q |
| 原 common/A2/A3/A4、builder、evaluator、phase-facts、baseline/allowlist/normalizer | 只读 | 改 producer/comparator、`_FIXED/_TREES`、scan policy、预算、ledger/terminal schema、冻结 oracle |

执行包责任分为：协调者核范围与源冻结；实施者交付可 review 源码/controls/实际 argv 与退出；独立读者核实际闭合交付及验收谓词；唯一 PG owner 按原 B1 生命周期负责 FULL 的 PG。独立读者可以是同一协调 session 的独立只读步骤，不要求新增服务或跨进程 observer。

## 4. P 的详细设计

### 4.1 对象寿命与原调用序列

| 窗口 | 必须直接执行的原操作及 P 插入点 | 窗口结束状态 |
|---|---|---|
| W1 | `prepare_a2` → `verify_a2_inputs`；审计 exact JSON types；流式写 expected、全扫描、exclusive publish、capture/pin 全成功 | 才可把 expected/requests/coverage 置空；`01-a2-released` |
| W2 | 原 `prepare(store)`；pin **本批 producer** `journal-case-set.json`、`journal-requests.jsonl`，基于尚存live对象及流式artifact身份核762/IDs/locks/path域，不再parse整份document制造第二图；释放 document/requests | `02-a3-released`；不留闭包、alias、调试 snapshot 根 |
| W3 | 原 request binding、replay_files/a3_files；两条原 command 与原 finally；原 responses binding | `03-commands-done`；无 retained A2/A3 graph |
| W4 | 从 pin 恢复 expected 与原 request2；核原 ID 序列/集合；直接原 `compare_a2`；保存 mismatch2；清空 A2 三字段 | `04-a2-compared`，再开始恢复 A3 |
| W5 | 从**本批 fresh artifact**恢复 document/request3；原 `compare`；原 a2/a3 mismatch 两次写 → 原唯一联合 require → 原 response identity → 原762 check → 原 comparator_controls | 释放 document/requests；`05-a3-controls-done` |
| W6 | 原 `python_holder_pair` → `regeneration_controls` → `response_drift_controls` → `lock_pairs` | 次序与实参不变 |
| W7 | 从同一 producer pin 再恢复 document，原 `host_required_mutation` 后释放；原 prior-regressions 写与 return | 原 glue truthful adapter/result |
| W8 | 不变的 `run_prior`：原 prior_a2_controls/source checks/第二次独立 A2 prepare/完整 request 字节比较/原 compare/expectations 写/释放 | 不复用 spill 代替第二次 producer |

“无 retained graph”不是零 RSS。新增 helpers 不包装原 producer/comparator/control，不加 builder.command、不改变 label/argv/env/返回形状/原 finally、mismatch reason 或 write/single-require 顺序。恢复验证本身的失败可更早终止，但不能把已到达的原 mismatch 合并义务改成另一个短路逻辑。

### 4.2 Writer：唯一释放前的事务边界

建议私有 helper 职责分离为 exact-type audit、canonical chunks、private publish+scan、capture/pin、restore、marker；名字由实施者选择，不能形成新通用框架。仅为便于小载荷测试，helper可显式接收expected count/SHA、required_count/lock_cases等校验参数；生产glue必须以冻结常量直接传入，新增AST/动态控制确认实参不可被caller、env或runtime flag放宽。不得改 `run_prior` 签名或生产固定count。

1. 拒绝 poisoned store。整个操作在同一 `try/except BaseException` 边界内；审计 exact built-in JSON 域/string keys、finite numbers、深度/循环/unsupported，不能让 tuple、custom key、bool/int 混淆被 JSON 转换隐藏。深度拒绝要有确定 reason，不能设低于实际合法输入的门槛来减 case。
2. `scan_secrets(expected)` 对原值完整执行一次，包含 nested JSON string 与原 v24 scanner。`JSONEncoder(ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).iterencode` 分块UTF-8输出，必须与 `canonical()` 相同；不承诺每块固定大小，大 scalar/sort scratch 仍有内存成本。
3. 新 partial 使用私有父目录0700、文件0600、`O_EXCL|O_NOFOLLOW`；实际短写处理到完整、累计 bytes/SHA、flush/fsync/close；不把整份 payload 交给 `EvidenceStore.write`/`private_file_excl`，二者会重新 JSON decode 巨型 payload。
4. 对完成且身份稳定的普通 partial 用只读 mmap，逐一执行原 `_SECRET_PATTERNS` 和 `_RAW_SECRET_KEY` 完整 bytes regex，flags 不变。禁止64KiB滑窗、`scan_secrets(mmap)` 类型漏洞、`bytes(mmap)`整份复制。默认 sentinels 是空 tuple；若 helper 支持非空 sentinels，也必须完整覆盖，不能假称原策略不含它。说明 exact canonical dict 经 raw JSON decode 恢复同一 JSON 值，因此原值递归扫描覆盖 raw-JSON 分支；完整 raw regex 另覆盖编码后文本，v24由原值 scan保留。
5. count224813、SHA=`A2_EXPECTED`、完整长度与实际类型通过后，hardlink exclusive publish → unlink partial；按平台已有安全原语同步所需目录。**先完成 link/unlink 等会改变 ctime 的操作，再 capture final**；不能 pin发布前身份。
6. `capture_file(final,private=True)`，小 pin 使用原 store.write，写 source/version/batch/candidate、count/size/SHA、capture(stat/xattr/ancestor)。pin不能含自身 capture/hash；pin 的 capture 由外层 supplemental manifest 持有，避免自引用。marker同理。
7. 所有步骤含 pre-scan/encode/write/fsync/close/mmap/link/unlink/capture/pin 的任何 `BaseException`：poison store，释放前的原根不清空；保留 partial/final，禁止 receipt。异常传播保留原 cancellation/resource/cleanup 分类；只给新增验证使用无敏感文本的 `b1_a2_expected_spill_*` reason，不把未知异常全部改写成同一种 ContractError。

失败后**不能通过同一个 poisoned store 再写“失败回执”**；原 owner/Guardian 的独立终态路径按既有合同留证。若其也写失败，报告 evidence UNKNOWN/FAIL，不伪造成功。原函数失败退出时由解释器释放 frame，不等于允许在失败处理中继续进入下一业务窗口。

### 4.3 Restore：解析的 bytes 就是核验的 bytes

统一顺序：`validate_file(pin.capture)` → no-follow/nonblock open → exact owner/mode/regular fstat 与 pin对齐 → 读取并计算**实际送入 parser 的 bytes**长度/SHA → exact JSON/JSONL形状验证 → fd结束身份 → path/capture再次validate → 才返回业务对象。解析失败、身份漂移、哈希不符立即停止；不得重开另一个路径再解析而把前一次 hash当证明。

- expected：224813/string key/exact recursive types/SHA；生产原 count/key域被保留，A2 requests IDs与expected keys一致。canonical排序不影响原比较器按response顺序产生 mismatch。
- request2：原 capture与bytes SHA绑定其顺序；逐行binary解析，canonical(row)+newline与原行相等，完整读取到EOF、count/唯一IDs，并保存/核对 release前从原 request artifact 取得的 sequence digest。不能只用 set，也不保留224813个额外对象做“轻量pin”。
- document：只从本批原 prepare写出的 `journal-case-set.json` 恢复，验证762、required_ids精确等于case ID序列、唯一性和原 LOCK_CASES。fixture只作原evaluator的等值输入，不能替代producer来源。
- request3：本批原bytes/capture，ID顺序等于required_ids；按原 index/new_parent推导 `store/journals/<i>[/new]/journal.jsonl`，核原 query/appends/faults 等实参域与producer规则。跨批绝对路径必须拒绝。
- 读取整份JSON时 raw bytes与解析对象会暂时并存；返回前删除raw refs；逐行JSONL只canonicalize一行。**不得对整份restored expected再次canonicalize**来冒充身份验证。
- 原A3请求与document的某些nested对象曾共享引用；原check的 `fault_spec is spec['faults'][-1]` 只在同一spec内。用原compare/check/controls证明分开解析仍保留行为，不能由“值相等”推断所有alias义务已满足。

### 4.4 Supplemental audit 与 markers

新 artifacts 位于本批专用私有域，独立于原 phase seals/readsets，不加入 `_FIXED/_TREES`，spill不 bind为extra_input。小 marker按固定事件文件 O_EXCL 发布，只含monotonic时间、事件序号、浅count、source/batch/candidate/pin引用；不采集对象repr、prompt、RSS或新IPC。

完成交付至少包含：writer version及scan策略pins、spill final capture、小pin capture、各marker capture/精确集合、W1–W8事件规则、actual release/restore次数、source/batch/candidate绑定，以及可由原终态/磁盘状态/已完成事件核出的writer失败事实与缺失事件。`store.poisoned`是进程内状态，事后不能凭无文件或缺reason倒推出false；控制中的poison断言与真实运行的失败证据须分别标注。pin/marker自身份只由外层manifest记录，manifest自身由delivery记录。

独立审计在原运行终态后：核每个actual capture与全bytes/SHA，确认producer pin来源和无跨批复用，核事件次序、原业务文件/命令时间域与source/control绑定，核扫描路径对应被执行源码及真实结果。marker只能证明运行经过指定点，不能证明所有alias已消失、RSS归零或原seal覆盖spill。补充审计不重跑producer/evaluator、不重建 `_SESSIONS`、不造seal；可完整raw scan重验payload，但不把它当成运行时扫描的替代。

若resource中断缺marker，保留部分前缀并按失败边界解释；不得补写正常完成marker。进程可能在Python异常处理前被信号终止，不能假定所有资源终止都会执行poison handler；捕获到的BaseException仍必须poison，不能为触发Q留后门。失败审计区分合法中断partial与scan/hash/identity等证据失败；缺pin本身既不是PASS也不是自动证据损坏。只能由原资源分类、完整监控/源码/清理证据与writer已知阶段、实际文件身份共同证明中断一致性；仅凭reason缺席、marker前缀连续或partial/final状态白名单不足以证明evidence干净。新证据漂移、已知poison或审计无法排除其他失败即阻止Q和后续资格。

## 5. 控制与 review 合同

### 5.1 必须覆盖的控制矩阵

| ID | 正/负控 | 通过所需独立锚点 |
|---|---|---|
| T01 encoding/type | 实际target类型、Unicode/转义、bool/int/大int、large scalar、nested；tuple/custom/nonstring key、NaN/Inf、depth/cycle拒绝 | `canonical()`字节比较；完整actual expected SHA；失败时无release |
| T02 scan | 所有原regex、secret keys、nested JSON/string、v24 DSN/bearer、跨64KiB及更长token/上下文、sentinel适用域 | 原 `scan_secrets` 的小载荷差分，完整mmap原regex；无secret内容输出 |
| T03 writer | short/zero/exception write、flush/fsync/close失败、existing/symlink final、link/unlink/capture/pin失败、scan/encode/cancel/BaseException | poison为true、原根仍在、partial/final保留、后续store.write拒绝；原异常分类 |
| T04 identity | tamper/truncate/append、same-byte replacement、chmod/chown可测域、mtime/ctime/xattr、ancestor/symlink、read中替换 | 原capture/validate与实际fd检查；不是只核SHA |
| T05 shape/provenance | wrongcount/duplicate/missing IDs、请求重排/noncanonical row、wrong journal path/new_parent/locks、错误batch/source、fixture代替fresh artifact | 原producer规则及绑定bytes；原消费者不能在拒绝前执行 |
| T06 lifetime/order | W1–W8所有边界；direct frame/call次数、无expected与A3跨窗口重叠、原finally/两mismatch写/单require | 真实生产code object的private small-collaborator namespace；无生产globals monkeypatch |
| T07 comparator | A2 unknown/duplicate/missing/negative及原8控；A3原check/comparator_controls与host mutant、内spec identity | 原函数实际调用和原reason/mismatch顺序；不复制一份新比较器 |
| T08 second prepare | 两次不同Cases、第二次原prepare/direct caller、完整request比较、重建失败和释放 | `run_prior`原函数bytes、`_request_bytes_equal`原short-read/EOF负控 |
| T09 supplemental | 缺失/重排/篡改pin/marker、跨batch、错误扫描版本、自引用pins、poison后伪成功 | 独立reader拒绝；不把原seal当覆盖新域 |
| T10 unchanged surfaces | frozen689、canonical/lib insert-only、三函数bytes、command count/schema、full-entry及cleanup | 原清单/原R4谓词/适用W1/W2/W3控制 |

### 5.2 旧 test 迁移不是豁免

先保存原test bytes和其义务列表，再逐项对账：

- `static_controls()` 的六旧edit inverse改成**封闭、精确、次数确定**的 P lifecycle transform。对完整原语句建立一对一保留/必要重定位/新增P语句清单，不能简单忽略所有helper调用/assignment，不能把正被测源码自动接受为expected。
- `prepare_a3`旧断言 `expected == expected_oracle` 改为三字段已释放；为producer fresh case-set、762/path/locks/capture提供合法小协作者；必要的测试规模参数仅限private test namespace或显式helper校验参数，生产count/SHA固定不变。`isolated(glue)`不会改变被调用helper自己的 `__globals__`；直接helper控制传入小校验参数，glue小载荷probe则仅在其克隆namespace覆盖参数常量，生产glue继续直接传冻结值。若helper之间有调用，逐个保留相同code object并只在private namespace接线，不修改生产模块globals。迁移 `ObservedStore` 时通过property双向转发真实store的 `poisoned`，避免只毒化包装器；验证前后模块字典相等。
- 保留原8 dynamic modes及reason，原block/short-read/EOF、原8 A2 comparator controls、模块globals不变、第二prepare独立/释放及truthful adapter。新增P事件插在精确位置，不能缩减旧事件义务来“通过”。
- 新lifetime test验证writer/restore故障和原A3实际行为；旧test保留端到端glue合同，两者交叉但不互相替代。

### 5.3 有限执行方式与最终 review

只在后续实施轮实际执行。标准脚本示例（`<fresh-evidence>`在执行包中替换为全新绝对路径，不能作为实际argv原样运行）：

```text
uv run --no-sync python v25/tests/test_b1_prior_lifetime_controls.py --evidence-dir <fresh-evidence>
uv run --no-sync python v25/tests/test_b1_prior_glue_controls.py --evidence-dir <fresh-evidence>
```

`--no-sync`沿用已核现成venv，避免本worktree相对DuckDB wheel解析失败；显式offline/no-env/no-bytecode与原clean-env合同保持，真实解释器/版本/closure另pin。不得修改依赖配置来凑运行。

同候选复核W1 copy/source equivalence、W2 cleanup适用控制、W3 diagnostic/full-entry及冻结面。根据原控制脚本parser与旧精确command记录生成**完整实际argv/cwd/清洗env表**，额外closure flags必须齐；不凭上述简写启动需要更多输入的脚本。新测试独立脚本exit0才算通过，所有attempt含失败均保留。历史W2C可按其原exact captured source域证明来源，但不得把其whole aggregate改写成新aggregate；需要当前回归的控制按当前源实跑。

完整actual expected的流式控制由原 `prepare_a2` 产生，验证158695957 B/SHA/count，并在有界离线控制环境记录实际资源/耗时；不用旧artifact充当这次producer结果，不新增第三次**生产**prepare。历史artifact只供事先容量推算。该控制不授予prefix/FULL资源资格。

实施者交付源码diff、test义务对账、actual argv/exits/results、私有证据pins、source闭包和空间测量。协调者做一次有界Oracle **code review** 并逐项处理具体建议；这是未来实施review，不重跑旧两路plan Oracle。修改后只重跑受影响控制，再冻结，不能在生产运行中修源码。

## 6. 新候选、空间、R4 与执行包

### 6.1 冻结前清单

1. 所有源码/测试writer停止，核物理根/branch/HEAD/index，保留既有dirty；重新展开 `source_manifest_b1.json` 精确集合（包含新test，不重复添加manifest entry），核增加/删除/大小/SHA及import closure。749只是旧数，不预设新数750。
2. 重新核689及canonical/lib原insert-only；原 common/A2/A3/A4/evaluator/builder/normalizer pins保持。核三函数bytes；生成新aggregate、closure、当前controls关联。任何源修都使旧候选runtime资格失效。
3. 必需source/private baseline/Python/tools/dependency inputs在冻结前全部materialize并核；external declaration使用上述精确路径，重验原1443成员及archived target refs=0，不从search=0推断ignored文件不存在。
4. 全spill控制提供实际deterministic payload和metadata成本；生成reserve配方。读档史值158695957 B只作预估，不把64KiB假定写成metadata实际证明。
5. 以新显式pins实例化 `SOURCE-FINALIZATION.json`，旧 regression7023/W2C pending/execute_now false等逐项对照当前状态；不能全局替换SHA或删所有hard-stop来绕过资格。

### 6.2 空间公式与归档边界

以同一filesystem的实际 `F_launch` 为基准，mandatory inputs与本轮controls先落地。分两栏列账：(a)基线fresh home/target/build/evidence的增长继续由原start13GiB/run8GiB/scratch6GiB与5.5GiB abort守卫约束，不再作为一份6GiB额外扣项；(b)P新增尚未落地的spill/pin/markers/supplemental metadata，以及确实尚未物化且不在基线预算内的必需输入，形成 `R_unmaterialized`。reserve是新增容量的保守账，不保证原运行一定能完成。

spill成功时partial/final是同inode hardlink，不能按两个名字算两份payload；失败partial不超过同payload上界，与成功final占用取生命周期最大值，不求和。metadata需实测或由固定字段/数量和原metadata限制推导保守上界；这些增量项无可靠量/上界则UNKNOWN并阻launch，不能置0。已落盘文件已扣进F，不重复reserve。原scratch统计仍必须包含P新增文件，不能移到未合计的文件系统。

要求 `F_launch - R_unmaterialized >= 13958643712`，同时原preflight实际start gate仍必须通过。运行scratch和run-free独立生效，不能被reserve账替代。每lane独立核空间；FULL1交付列出精确mandatory保留集，其已落盘占用由FULL2当次F反映，不再列入FULL2的R。FULL2不能删除或消费FULL1证据。

若不足，只阻运行、不阻静态实现；按既有可恢复归档策略处理已关闭非mandatory中间物，先核精确成员→pack→逐文件流式验证→receipt/index→再删展开体。保护raw/commands/receipts/controls/cargo-home与当前mandatory证据；禁止运行中pack/restore。旧8目录无需恢复；如未来确需恢复，按index验证，按新inode/ctime重新身份绑定，不延续历史资格。

### 6.3 R4、无环包与实际argv

本轮已读 `finalized/prefix-03/R4-REBIND.py`：谓词只核 `run_prior` whole-function exact与 `run_a4` 的单一批准 `source_controls(...copy_source...)` statement inverse，**不核glue inverse，也不核 `_request_bytes_equal`**；后者由独立三函数pins/原控制保证。不要把旧test的glue inverse和R4混为一谈。旧脚本还硬编码749、7023与旧delivery/module pins，必须以新显式候选pins实例化，不能直接执行，也不能静默接受当前函数作expected。DP0先核此谓词范围，DP2才执行新候选R4。

R4在新候选上实际执行原命名函数谓词，保留ID `original_prior_A4_exact_function_bytes`、check_count1、unique approved statement inverse、duplicate/already-normalized拒绝。P保留run_prior/run_a4函数bytes，但module与candidate pins变了，故新receipt必须O_EXCL，不改旧predicate/历史receipt。禁止重跑整个昂贵R4/original8/68/9parts来代替这个有界检查。

新P lane使用全新 absent目录，示例逻辑名 `P/{prefix,full1,full2}`，最终物理路径由显式manifest给定。`finalized/prefix-03`是失败旧批，`full1-03/full2-03`是旧源静态模板，均不可直接运行。

静态构造顺序：**spec→owner→helper/preflight→coverage/source/control manifests→package manifest→caller→caller launch→delivery**。caller不进入它自己pin住的package manifest；runtime upstream/release不能反向制造static hash环。spec内outer/worker vector从已有definition-only extraction生成，不执行payload；保持isolated-globals bootstrap、samePID阶段、原topology及完整flags/positional顺序。新的supplemental审计tool/read pins在各自依赖中闭合。

审计接受谓词（§7.1/§7.2与supplemental规则）在launch前按recipe SHA固定；交付后生成reader只绑定实际schema/路径/身份，不按输出内容重选或放宽谓词。schema需新增适配时记录明确字段映射及差异；涉及接受谓词变更视为审计缺陷，停止本链，不静默改读者以获得PASS。

执行前核完整 `R4-REBIND-LAUNCH.json`、`PROPOSED-PREFLIGHT-COMMAND.json`、`RUNTIME-CALLER-LAUNCH.json` 内实际argv/cwd/env/code/SHA/closure，不从短SHA手拼。每lane独立fresh preflight/freeze/upstream/root release，完整tail SHA扫描后才Popen；runtime槽必须绑定实际值，不能残留PENDING/zero或把UNBOUND reader当审计PASS。

## 7. 唯一生产资格链

```text
P源码/controls/review
  → 新aggregate/closure/frozen689/R4/space/closed package
  → P fresh278诊断prefix → 独立prefix+supplemental审计
  → P freshFULL1 → 独立FULL1+supplemental审计
  → P freshFULL2 → 独立FULL2+supplemental审计 → B1 release

仅 P prefix 的干净资源失败 → 封存P → Q新源码/全套资格链
任何 P FULL失败、Q失败、证据/清理未知 → 停止
```

每一步由上一步的实际闭合交付解锁；后续执行包可先静态准备，不能提前调度。不存在把prefix seal、FULL1局部或266+18拼进另一批的路径。

### 7.1 Prefix 的成功是诊断合同成立

- 原生产outer→admit→worker路径，278命令包含原23compile；真实A2两轮producer/完整字节比较、A3 producer/controls、原uncached evaluators/captures/readsets/seals，explicit AFTER。
- A2/A3各自278 digests与实际command rows exact顺序、compile-prefix[:23]、intent/final/raw/admission/ACK/nested owner/dependency monotonic transitions一致；不是数到278就通过。
- 实际worker/outer/foreground均exit2，独立核 `b1_a2_memory_prefix_stop`、UNVERIFIED、outer.error null、无resource/cleanup/evidence/source drift。不能仅核classified2。
- 无A4/PG acquisition/formal evidence；pg_completed false/fixture_runtime null等按原producer字段核，缺字段不能默认false。主PG责任依原真实receipt核RETURNED_UNUSED；不将旧prefix-03未交还状态升级。
- 独立审计按 `PREFIX-INDEPENDENT-AUDIT.json` 在actual sealed delivery/schema上绑定reader，核三处AFTER、监控时序及所有terminal、supplemental域。诊断prefix不调用consume；原consume保持FULL义务。

### 7.2 FULL1 与 FULL2 的完整验收

每批必须分别满足：

| 域 | 精确要求 |
|---|---|
| terminal | worker/outer/foreground实际exit0；compiled/pg_completed为true；status为原FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE；无超时/cancel/resource/cleanup/evidence/source问题 |
| 主集合 | 284 commands；6634 requests、607 obligations、6679 assertions、30golden、3mutants、6overlays；核exact sets及proof_validator，不只标量 |
| prior | A2=224813；A3=762与3locks；两轮A2/原comparators；两278seal及actual consume；23compile早核，late284完整命令join |
| late | H42=42、4 integer environments；原late catalog typed_equal；三个gap类别为空；六overlay resolutions及原false字段 |
| A4/PG | PGNUM24672、27detectors、229responsibilities；原producer/evaluator/readsets/SQL来源；唯一B1_COORDINATOR_SOLE_PG_OWNER；actual runtime admission/tokens/fixture terminal/cleanup责任RETURNED |
| 独立审计 | actual success delivery/schema/exact members/bytes/metadata、全部原资源样本与清理、source/Python/external before/after、supplemental完整闭合 |

`FULL-INDEPENDENT-AUDIT.json` 为配方；不能用历史failure-only checker对成功输出做不完整读取就宣称验收。独立审计不补写seal/consume/evidence。两连接实际IDLE、外部IO不在事务、无真实provider及原网络guard保持。

DP6 receipt附跨批对照表：必须相等的是新source aggregate、规范/策略及SOURCE-FINALIZATION共同输入pins、Python provenance、批准external declaration SHA、三函数bytes；每lane另记spec/owner/caller/package实际pins，因lane路径不同不能要求其整个文件SHA相等。必须分别记录的是candidate_key、home/workspace/target/build/binary/PGID/birth及其真实metadata。

FULL1审计接受后才能调度FULL2。FULL2 fresh home/workspace/target/build/binary/PG lifecycle，各批实际差异保留；同一规范/源/Python/external受控输入域一致，lane特有绝对路径/metadata不归一化。若FULL1后需要改任何候选源码，即不能沿用FULL1资格执行“同候选FULL2”。

### 7.3 原护栏数值

owned（包括live foreground parent）/inner各2147483648 B；command240s；output33554432 B；start13958643712 B/run8589934592 B；scratch6442450944 B/abort5905580032 B；Guardian14400s/owner14430s；offline125packages/7997files/jobs1。采样序列/新鲜度/覆盖与终态分类一起核，不只看peak。worker RSS只是owned子集。

原EPERM/UNKNOWN语义不变：最终GONE也不能清除早期error；missing/reused identity抑制信号且失败；sidecar写失败亦失败。新marker不是监控器，不取代采样。

## 8. Q 的严格触发和独立合同

Q不提前实施。只在**P唯一fresh278 prefix**的独立失败审计证实“仅资源限制失败，source/monitor/evidence/nativecleanup均干净，尚未A4/PG/formal”时触发一次。不是所有exit2/MemoryError都自动满足；证据不够即不触发。适用§4.4的中断一致性审计，不能把没有writer reason或只有partial直接当作evidence干净；资源终止后的poison状态无法恢复时如无正面独立证据排除验证/身份失败则UNKNOWN，Q不触发。Q不是每一次resource失败都必然可用。任何P FULL1/FULL2失败禁止Q。Q保留P而无第三候选/allocator purge/子进程搬运/加预算退路。

合法触发后：

1. 核四根实际graph的exact built-in scalar/container/key/depth/cycle/alias域，拒绝custom/global/callback/frame/exception/handle/persistent IDs；审计实际类型决定闭集，不能凭猜测。
2. 在 `run_formal_candidate` 的case-phase返回后、run_prior_sealed前，单tuple `(matrix,case_proofs,native_proofs,receipts)` 以pickle5+gzip1流式private publish/capture；单graph保持跨根alias。扫描原值并按r3私有poison/identity合同留证；gzip binary扫描不能冒称JSON raw分支等价。
3. **实际caller四locals全部解除**，包括tuple/临时alias；helper-local del不够。无GC/purge/外部进程。
4. A4/integer/inputchecks后，原late load_catalog/typed_equal前受限Unpickler恢复，`find_class`/`persistent_load`拒绝；实际bytes/pin/version/types/alias重验；matrix/receipts/case_proofs/native_proofs的原后续消费者不改。
5. 新 `test_b1_prior_root_checkpoint_controls.py` 覆盖builtin/type/depth/cycle/alias、corruption/global/persistent拒绝、caller释放与晚恢复位置；Q补充审计包含checkpoint域。
6. 新aggregate/closure/controls/R4/space/full-spill+checkpoint reserve；Q自己fresh278→audit→FULL1→audit→FULL2→audit。不迁移P资格。

Q风险：pickle memo与原graph并存；unpickle memo+四恢复根、late reloaded matrix/resolutions可能再次重叠。gzip不证明内存有界；Q任何失败停止，不自动第四阶段试验。

## 9. 工作包、交付与停止表

以下DP编号为依赖工作包，**不是新增独立Git milestone**。

| 包 | 前置/动作 | 交付与Done when | 失败去向 |
|---|---|---|---|
| DP0 基线 | 核根/HEAD/index、原pins/清单、R4两命名函数谓词范围、无并行writer；保留历史失败 | base receipt，旧test不属689的证据，实施差异清单 | 身份未知停止写；空间不足可继续静态 |
| DP1 P原子实现 | §4三源码/test路径与private补充reader | 可review diff；旧义务迁移表；T01–T10实际结果/argv/exits，完整spill测量 | 任一红保持P未qualified；有限修复后重跑受影响控 |
| DP2 code review/冻结 | review建议处理、全部适用控制全绿 | source exact set/aggregate/closure、689/insert-only、三函数pins、R4新receipt、reserve、闭合新包 | frozen/谓词冲突停止；不自动放宽 |
| DP3 prefix | 当前lane preflight/freeze与资源准入 | 一次actual278；独立诊断+supplemental审计接受 | 干净resource失败仅可转Q；其余停止 |
| DP4 FULL1 | DP3接受；独立fresh lane准入 | 完整284+A4+actual success delivery，独立审计接受 | 停止；不调FULL2/Q |
| DP5 FULL2 | DP4完整接受；版本未变；fresh准入 | 本批完整验收与跨批身份域对照 | 停止；不得与FULL1拼PASS |
| DP6 release | 同版本两批完整接受 | B1 Result/reconciliation/receipt及总计划进度，B2入口真实解锁 | 缺工件保持未release |
| DPQ（条件） | §8的唯一触发 | Q source/controls/review/冻结后重走DP3–DP6 | 任一步失败停止，禁止第三候选 |

故障分类必须同时记录：原actual exit、classified exit、业务reason、resource reason、source/monitor/evidence/cleanup状态、PG责任、最后有效事件及缺失工件。不以audit程序exit0代替被审计批PASS。任何UNKNOWN保持UNKNOWN，重新观察GONE不能回填旧终态。

## 10. 风险与未执行项

| 风险/未知 | 计划内处置 | 不作的承诺 |
|---|---|---|
| 原prepare/verify canonical、mmap驻留、bind_input/assert_stable整份读 | 原guard与window事件定位；必要时合法Q | P必然低于2GiB、RSS一定回收 |
| restore raw+对象、A3 splitlines/control、file_identity159MB、第二prepare、uncached evaluator | 保留原实现，实际prefix/FULL检验 | A3compare必然是最大峰、prefix覆盖FULL晚段 |
| scan递归/大scalar/depth/type差异 | 原policy差分+完整hash+fail-closed | 固定块内存、固定耗时、可以略过拒绝 |
| 旧template/读者含旧pins/缺success schema | 新版本无环实例化，读actual闭合交付 | 模板UNBOUND等于实跑 |
| FULL1保留占用影响FULL2 | 每lane重新空间账；保护证据 | 交接时/本轮空闲值可作后续准入 |
| Q真实graph类型/alias和晚恢复峰值 | 触发后实际审计；unsupported即阻止 | 可随意pickle/unpickle、Q必成功 |
| Git分支无upstream、M1尚未完成 | 进入原总合同Git点时仅确认一次仍不明的路由 | 自动切main、提前为B1拆“完成提交” |

## 11. 收尾文档、后续 M1 与 Git 边界

B1 release时更新或新建 `docs/reviews/v25-m1-b1-closeout-result-<date>.md` 与对应receipt/review-reconciliation，列当前版本、两批actual路径/结果/独立audit SHA、controls、counts、PG责任、resource maxima及覆盖限制、保留旧失败。同步原总计划B1状态、`v25/README.md`、conformance matrix与deviation ledger；只更新相关段，不覆盖既有并行文档。SQL_LOAD_ORDER=N/A，无SQL变更。

产品formal evidence保持其原not-acceptance字段，由协调者release receipt作技术判断。B1解锁B2等后续stage，M1继续INCOMPLETE；最终14主命令/19当次继承/M4当次34项等义务仍按总合同执行，不在本B1计划伪造完成。

本轮计划文档不暂存、不提交、不推送。后续Git必须遵守AGENTS及总合同O5：所需milestone全部实际测试/文档/receipt完成后逐路径add、核index、正常hooks、commit再push；不add-A/点、不含凭据、不force。当前branch无upstream，不能把AGENTS的`git push origin main`解释为允许切main或把worktree分支静默推到main；仅在首次Git写前仍路由不唯一时由协调者一次性澄清。技术工作不能为这个未来路由点提前阻塞。

## 12. 计划评审与状态账

本稿新的Oracle范围只核执行细化与本轮新发现：旧test迁移、候选/各批身份、poison后证据、空间reserve、补充审计与终态/资格链是否有漏洞；**不重跑旧两路Oracle或旧design critique**。原r3被接受的P/Q路线保留。评审导出与逐项裁决在 `docs/reviews/v25-m1-b1-closeout-deep-plan-reconciliation-2026-11-13.md`；若需修改，在本稿落地后终止此有界评审，不递归加审查轮。

- [x] 交接/r3/critique/源码/关键私有配方读取；749与689逐文件size/SHA复核；旧test范围核准。
- [x] 写B1执行草案，明确本轮planning-only边界。
- [x] 本稿有界Oracle评审完成，两路均completed；具名对账记录分歧、源码核验与本稿修订。
- [ ] P实现/controls/code review/新冻结/R4/reserve。
- [ ] fresh278与独立审计。
- [ ] FULL1与独立审计。
- [ ] freshFULL2与独立验收。
- [ ] B1 release工件；M1后续仍未完成。

## 13. 执行账（协调者维护）

2026-11-13：用户已明确要求按本计划开发，并授权 orchestrator 委派实施与深度取证。前文“本轮planning-only”是计划编写轮的历史范围，不再作为当前执行暂停令；技术/冻结/资源/清理/验收门保持。本次目标为B1收尾，后续M1阶段不自动实施；Git按§11到实际完成点再处理。

执行分三项，顺序解锁；各项均非新增Git milestone：

1. **I1 / DP0–DP1：P实现与有限控制（large）**。范围为regression、旧glue test、新lifetime test及私有补充审计；Done when为可review源码、T01–T10、实际argv/exits、完整spill测量和义务迁移表。状态：REVIEW_CORRECTIONS_ACCEPTED_FOR_I2（原I1与三项Major修复交付已核，未授生产资格）；首实施子session `92315E75-9060-48F7-B6D4-0C7F745E7249` 因反复provider重连停滞，协调者已cancel，未当作完成。已落盘P源码与控制证据保留于 `prompt-exports/v25-m1-b1-i1-p-20261113-01/`；完整spill已报exit0/count224813/bytes158695957/SHA匹配/约68s，仍需核最终源码关联、补齐最新控制与I1正式交付。由fresh engineer子session `E15B3A73-4B23-4FD1-89F4-762F34EE8A4F` 接续验证，显式绑定同worktree；不重置或覆盖原attempt。
原I1 fresh engineer已completed；协调者核最终三源码、750项source记录、十项实际exit0控制及delivery。一次code review修复context admission后重试：group `17356613-A6A8-49E9-AF9C-60FF297EC182` 为1/2 lane completed，另一lane provider无response。完成lane的三项Major均按源码接受：T04假阳性、fd初始化关闭空档、supplemental缺原时间边界；完整意见inventory见 `docs/reviews/v25-m1-b1-p-code-review-reconciliation-2026-11-13.md`。fresh pair `B4995351-1401-4425-986D-8576A3AEAB41` 已completed定向修复及有限复验；协调者核修正四文件SHA、八记录/result实际exit0与bytes/SHA、三个函数pins、T04正控及明确拒绝、fd所有权与时间包络绑定。回执 `docs/reviews/v25-m1-b1-i1-major-corrections-receipt-2026-11-13.md`；current750 aggregate `b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`。原spill/W2/W3不rebased，生产timing缺证据仍UNKNOWN。I2静态finalization已解锁；不重开Oracle轮，不解锁生产运行。

2. **I2 / DP2：review、候选冻结、R4与新执行包（large，依赖I1）**。Done when为一次有界code review对账、适用控制全绿、新source/closure/689/三函数pins/R4/reserve、闭合的fresh lane包。状态：UNLOCKED_FOR_FINALIZATION；I3仍LOCKED。协调者在DP2保护输入冻结后不再改本计划，后续进度写独立receipt，避免源漂移。
3. **I3 / DP3–DP6：逐批运行、独立审计与B1 release（large，依赖I2）**。每lane单独调度、审计后才解锁下一lane；合法Q仅由计划触发。Done when为prefix、FULL1、FULL2各自完整接受及收尾工件。状态：LOCKED。

下游只读取证helper `DFBC5968-2661-4CA3-883D-74A246475302` 已completed、无写入。I2复用入口线索：`prompt-exports/v25-m1-b1-validation-preparation-20261113-01/authority-correction-03/FINALIZE-AUTHORITY-03.py`（旧749/7023/control delivery硬pins，须新版本实例化），配合 `static-api-03/templates/`、`static-api-03/SEAL-FINALIZATION.py`。现存runtime audit为failure-only；成功delivery/schema与reader仍须按§6.3预冻接受谓词，再绑定actual闭合交付，不可将旧reader改名当成功审计。helper报告的旧配方null/pending是历史准备状态，须逐项核准当前值，不自动当当前阻断或额外批准门。
