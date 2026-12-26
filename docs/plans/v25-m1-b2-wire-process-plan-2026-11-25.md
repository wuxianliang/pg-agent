# v25 M1 B2 wire/process 合同实施与验收计划

日期：2026-11-25。状态：**深规划；OQ①–⑦ 已于当日完成第一轮批量裁决（单路按 owner 当前 Oracle 配置：7/7 采纳推荐+补强，OQ⑥ 修正自指缺陷；无分歧项，按 B1 协议不开第二轮）；待 owner 签署授权后按 §6.1 E-index 实施。未实施、未运行任何 gate、未删除/恢复文件、无任何 Git 写入。**
交付路径：`docs/plans/v25-m1-b2-wire-process-plan-2026-11-25.md`。
正文证据标记：**【探针实测】**=2026-11-25 只读探针（8 个并行探针 + 协调者亲核）实测；**【推论】**=据此提出的设计/裁决建议；**【未知／执行时核对】**=实施前必须取证，不得以推荐路线代替取证。所有未来命令均为**拟实现接口／未运行**。

## §1 摘要

在 B1 新合同收尾（B1_PASS_NEW_CONTRACT，2026-11-25，receipt=`prompt-exports/v25-b1-wi4-closure-l2-20261125-01/receipt.json`）之后的同一 W 工作树上，为 M1 剩余 stage **B2 wire/process** 落地两个全新生产模块——`v25/rust/crates/pump/src/line_json.rs`（legacy wire v1 与 line-json.v2 分离的 frame/parser/classifier）与 `src/process_io.rs`（有限进程：绝对 deadline、超限 +1 byte 判定、整组 kill、仅直接 child reap）——并新建单文件 gate `v25/tests/test_b2_contract.py` 与独立身份载体 `v25/gate/b2_identity_manifest.json`，按资源高效测试设计（D）的 L0–L3 金字塔完成 **同 tree 双 seed L2 冻结验收**（L2 门=WIRE-V1/V2 全负控 + 超限/stdin 不读/后代持 pipe/signal/异常退出全分类）。

**本次仅计划**：不实施、不运行 gate、不删除/恢复文件、不改 S/README/matrix/ledger、无任何 Git 写入。**默认阶段边界**（若 OQ⑤ 裁决不同以裁决为准）：B2 不启动 PG、不建 PG18 fixture、不调用真实 provider；D §8 为 B2 指定的 L3 触点＝**一次本地受控真子进程生命周期**（非 PG、非 provider）；不实现 registry/launcher/六语言真实执行链（B3）、不接 C2 owner；六语言同 run batch 留 M2；B2 Done-when 不延期给 C2。B2 通过 ≠ M1 完成（B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待）。

范围唯一权威：M1 kernel 计划 `:1048` B2 行 + D §8 B2 行 + 设计稿 §3.5.1/§3.5.3。〔探针实测〕

**成文溯源（如实登记）**：本轮计划正文由协调者亲笔成文，依据＝六份必读权威全文亲读 + 8 个只读探针实测。计划正文生成期间（2026-11-25 21:12 起）Oracle 后端连续失败：context_builder 三路分组（opus 无响应/gpt-6.2-sol 半途截断/gemini 超时）与单路重试、ask_oracle 单聊均失败（`emptyProcessedContent`/断连）；唯一可用 Oracle 材料＝`prompt-exports/oracle-plan-2026-11-25-211244-v25-m1-b2-docs-plans-c1a2.md` 中 gpt-6.2-sol 一路的半途草稿（仅覆盖 §1–§3.6 部分，标记 Failed-partial），已逐条对照实测后采信或剔除。勘误（critique 复核后修正）：该草稿给出的完整 `Cargo.lock` 摘要并非虚构——全值 `4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f` 经协调者与 critique 双核与实际文件一致；其同段缩写 `…7b46f…` 系笔误，正文不采用缩写（见 §2.4）。OQ①–⑦ 的第一轮批量裁决已在 Oracle 恢复后于当日完成：7/7 采纳推荐路线并附实施补强，OQ⑥ 另修正一处自指缺陷；无分歧项，按 B1 协议不开第二轮（裁决记录见 §3.7.1；本段前述失败史保留为当轮事实）。

## §2 当前状态分析

### 2.1 授权链、证据口径与工作树边界

- **授权链**〔探针实测〕：2026-11-24 owner 签署 B1 验收合同 supersede（S），S:3 唯一签署编辑，签署提交 `dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f`（签署字节 SHA-256 `6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8`）。D 随签署生效。B1 已按新合同收尾：本地四提交 `dc73fdf`（签署 S+D）→ `c2363f2`（11/23 历史）→ `6f01f0c`（helper WIP 保史）→ `e2dd713`（B1 closeout，55 路径=47 删除+8 新增/更新），均未 push。唯一机读权威 receipt SHA-256 `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`（协调者亲核相等），`outcome=pass`、`b1_acceptance=true`、359.96s。B1_PASS_NEW_CONTRACT 成立；**M1 仍 INCOMPLETE**。B2 验收权威＝D 的 L0–L3 金字塔与 receipt schema（同 tree 双 seed L2 冻结门）；旧 284 命令/607 义务/6,679 断言逐批合取机器已按 owner 批准退役 47 文件，旧资格链已在 S §2 终止面内，B2 MUST NOT 复活或引用其作为执行依据。
- **W 边界**〔探针实测〕：W=`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，分支 `v25/m1-b1-closeout-2026-11-15`，HEAD=`e2dd713c973428e849f698a4bd7197f96995d1bb`（探针时点）。三个机读工件亲核：`v25/tests/test_b1_contract.py`=`7b22320353de41bed8b45e6a70d31b42ea3be726725edc5ce3877b37aed55f2c`、`v25/gate/b1_identity_manifest.json`=`472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002`（278 `v25/` include + 50 私有输入 + 13 工具链 = 341 项有序输入身份，含 5 个回归工件 pin）、上述 receipt。B1 gate 常量 `EXPECTED_HEAD='6f01f0c…'`（`test_b1_contract.py:46`）锚定 B1 candidate 的 helper-WIP HEAD（非签署 commit，`:47` 另立 `SIGNATURE_COMMIT='dc73fdf…'`）——**post-PASS 树上不重跑 B1 gate**（S §7 注记为经两路 Oracle 裁决的 report-only 例外；现 HEAD 已前进到 e2dd713，重跑必 fail source control，属有意设计）。B2 gate 的对应常量是本计划的新设计点（见 §3.1）。
- **未跟踪工件（一律不触碰、不提交、不清理）**〔探针实测〕：根目录 `declared=_declared_negative_link(p,RUN,metadata);need(...)`（11,091B 误建脚本，B1 计划已裁定记录 SHA 后移私有证据目录、删除另行授权）；`docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md`（B1 实施计划本身未跟踪）；两份 11/16 R17 候选 JSON（`docs/reviews/R17-DURABLE-ADDENDUM-ACCEPTANCE.CANDIDATE.json`、`ROOT-RELEASE-ACCEPTANCE.R17D.CANDIDATE.json`）；`prompt-exports-archives/` 全树（含 .DS_Store 归档与审计脚本）。B2 计划自身成文后亦为未跟踪文档，其提交归属由 OQ⑥ 裁决。
- **【未知／执行时核对】**E0 实施开始时复核 W 物理路径、完整 HEAD/tree、分支、空暂存区、tracked/untracked 实际清单与各使用卷 free；读取本计划与 S/D 原件。若现场已前进（新提交、文件改动、Oracle 后端恢复后的裁决记录等），先区分已合法消费的步骤与不再适用的差分，不切回旧 SHA、不覆盖现有内容。

### 2.2 合同谱系表

| 权威 | 对 B2 的效力〔探针实测〕 |
|---|---|
| 总计划 `docs/plans/v25-rust-control-pump-2026-11-06.md` 尾部「2026-11-25 B1 新合同收尾补充」 | 现状权威块：B1 收尾事实、receipt/manifest/gate 字节保持、M1 INCOMPLETE、B2/B3/C1–C5/G 各自 L2 冻结门待。B2 收尾时以日期化追加方式更新其 Result，不改历史行。 |
| S `docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md` | §2 终止面（旧资格链、18GiB/13GiB 资源门等）；§3 保留面（M0/A1–A4 冻结引用、比较器三件套、负控知识、§3.13 case family 表）；§7 B1 PASS 注记。B2 验收沿 D §8，无需 S/D 文本修订（若裁决发现 D §8 B2 行歧义，按 B1 先例做日期化增补，不改原文）。 |
| D `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md` | §2 四层金字塔与预算；§3 三个结构性替换（逐路径 manifest 身份、共享 build+已批准 cache、同身份双 seed）；§4 receipt 与 evidence 政策；§8 B2 行（L2 门+WIRE/PROCESS 负控；L3 触点=一次真子进程生命周期）；§9 必须保留清单；§12 已裁决事项（字节单位已由 owner 裁定为二进制，记录 `d5374c99…`）。 |
| M1 kernel 计划 `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md` | `:1048` B2 行（Goal/Done-when/Key files/Deps）；`§3.7 :399-412` wire 与进程生产合同（B2 入口先做固定缓存最小编译/本地运行探针）；`§3.13` WIRE-V1/WIRE-V2 与 PROCESS-DEADLINE/PROCESS-GROUP/PROCESS-LIMITS case family 断言；`§4.1 :878-879` line_json.rs（B；canonical/results）与 process_io.rs（B；types）职责依赖行；`§6.1 :1024-1027` 依赖图 B1→B2→C1。注：`:1048` Key files 的 `languages` 指 `test_languages.py` 的 PROCESS-* 断言中 wire/process 相关部分由 B2 拥有；六语言真实执行链/launcher 归 B3（`:1049`）。 |
| 设计稿 `docs/designs/v25-rust-control-pump-2026-11-06.md` §3.5.1/§3.5.3 | wire v1/v2 帧合同、stdin≤1MiB、stdout≤65,536B、stderr≤16,384B、超时默认 5,000ms/范围 `(0,300000]`、v2 invoke 受 descriptor/registry cap≤25,000ms、deadline 覆盖创建/管道/退出/后代持 pipe、超时杀整组并 reap、未知=unknown。 |
| 11-11 历史证据（先例，非现状） | `probe-02`：Tokio 1.54.1 `Command::process_group(0)` + rustix 1.1.5 整组 TERM/KILL 真实 macOS 验证（PASS_API_FEASIBILITY_ONLY，非正式验收）；私有草稿 `source-draft-20261111-01`：draft/line_json.rs+process_io.rs+两 driver+28 native 条目+163 新 case+`UNBOUND.json` 10 项（B2 Done-when 不得延期给 C2）。正式接线须逐方法 rebase，不得整取。 |

### 2.3 代码、语料与执行面（冻结事实表）

| 冻结事实〔探针实测〕 | 设计后果 |
|---|---|
| `v25/rust/` workspace：members=pump+backend-launcher，resolver=3，edition=2024，rust-version=1.96；`rust-toolchain.toml` pin 1.96.0（minimal+clippy+rustfmt）。pump src 十模块：canonical 1766/schema 1040/descriptor 282/renderers 1517/tool_results 329/tool_pages 357/db 1507/clock 374/journal 1024/types 401 + db/{params,protocol}；**`line_json.rs`/`process_io.rs` 不存在，pump 无任何 Command/exec/backend spawn 代码**；main.rs 与 backend-launcher 均 exit-2 骨架（launcher 属 B3）。tests/ 9 个 integration driver（31 test/8 ignore）。 | 两个 B2 生产模块全新落地；不改十模块语义；不调用 skeleton 充数；backend-launcher 不进 B2 触点。 |
| pump `Cargo.toml` 依赖全部 `=` 精确锁：tokio `=1.54.1`（features 含 **process**）、rustix `=1.1.5`（含 **process**）、serde_json `=1.0.154`（arbitrary_precision/unbounded_depth）、sha2 `=0.11.0`、bigdecimal `=0.4.11`；`Cargo.lock` 全链 digest `4fb7b146…`（截断值；全值执行时核对）。无 vendor 目录、无 `.cargo/config.toml`——离线由 gate 侧强制。 | **B2 无需新增依赖**；B2 入口探针只证能力（kernel `:401`），不在线加依赖；构建须防祖先 Cargo 配置（rsproxy 坑，见 §3.6）。 |
| B1 gate `v25/tests/test_b1_contract.py`（4,151 行）：4 phase（prepare/replay/controls/l2，`:4065`）；`--seeds` 仅接受精确串 `0,25`；退出码 2=unverified、1=incomplete/fail；`EXPECTED_HEAD/SIGNATURE_COMMIT/BRANCH` 常量 `:46-48`；manifest 生成/校验 `:820/:997`、`verify_source_control :949`；PIN_LOG 私有 pin（`b1_actual_pin_closure_drift :1015`）；L2 四次身份快照 `:3148/:3155/:3167`（`:3171` 全等判据）；`BUDGETS` 二进制单位 `:166-175`；fake-child 自测 `:3314`；`finalize` 单行 canonical JSON+LF 严格读回+`os.link` `:4008`。 | B2 gate 复制机械形态（B1 字节不动）；B2 的 EXPECTED_HEAD/批准集合/预算常量为 B2 专属新值；比较与验收语义按 B2 合同重写。 |
| 比较器/身份闭包保留面：`v25/harness/{common,m1_a1_identity,m1_build,m1_b1_contracts,m1_b1_catalog,m1_b1_reference}.py` 在位；`m1_b1_catalog.py:6` 反向 import B1 gate（ROOT/CATALOG/pinned）；`m1_b1_reference.py` import v24/host 七文件闭包 `:15-16`；`b1_identity_manifest.json` 22 顶层键（critique 复核修正；E2 探针清单自计 22 项而误报 21），include 278（gate 36/harness 57/rust 29/tests 30/vectors 125/run_checks 1）、private_inputs 50（含 binding_authority；已 pin 两份 2026-11-24 计划与 S——**计划文档入 pin 即 pinned 输入**）、toolchain 13、retired 47、exclude 2。 | B2 复用 `common.py`（canonical `:86`/sha256 `:92`/ContractError/Unverified/private_dir `:172`）与 `m1_a1_identity.require/package_rows`；**不 import** B1 gate/catalog/reference（B1 响应 schema 与 B2 无关）；B2 manifest 复制完备性规则（v25/ 下每文件 include/exclude/retired 归类，未归类即 FAIL）。 |
| B1 语料（B2 不重用主体，复用绑定机制）：6,634=903 concrete+5,731 leaf，全部住 gitignored `prompt-exports/`；`b1_input_catalog.json` 纯指针；3 mutants（SITES `:132-139`）；6 overlays。**B2 wire 语料=v5 三文件且在 `v6/v5-applicability.json` 标 `disposition=as_is`**：`v25/vectors/v5/wire/v1.json`（23 cases：frame.{prepare,invoke,release,inspect} 4 请求帧 + stdout.python/node.* 10 回放 + parser.* 9 分类——`missing_lf`/`crlf`=**accepted**、`u2028`/`u2029`=**extra_frame**、`eof`/`bad_json`/`non_object_result`/`non_utf8`）；`v2.json`（19 cases：frame.request.{invoke,prepare,release,inspect,utf8_sort_trap} 5 + frame.response.{success,known_error,whitespace_corpus,invalid_corpus(reasons)} 4 + **frame.process.unknown_outcomes** 1（其下 4 outcomes+5 preflight nested）+ wire.v2.{valid,bom,missing_lf,extra_frame,bad_utf8,exit_mismatch,cr_whitespace,known_error,unknown_with_content} 9；**顶层 19 之下共 64 个 nested 执行子项**：whitespace 9+invalid 46+outcomes 4+preflight 5）；`process.json`（4 cases：process.stdout.65536/65537 边界、process.stdin.not_read、process.timeout_descendant_pipe；`limits={stdin:1048576,stdout:65536,stderr:16384}`，`runtime_evidence` 指向 v24/s13 既有测试）。 | 23+19+4=46 顶层 case 是 B2 的 L1 语料执行口径（as_is 消费，不改 v5 字节）；v1 宽松语义（splitlines 分帧、missing_lf/crlf accepted）与 v2 严格语义（恰一帧+末尾 LF）构成 WIRE-V1/WIRE-V2 负控判别器；process 四行绑定真实 OS 进程见证（PROCESS-LIMITS/PROCESS-DEADLINE）。合成负控由 gate 在运行中构造（B1 先例：控件合成而非存量文件）。 |
| Python oracle：`v24/host/line_json.py`（357 行）、`v24/host/process_io.py`（182 行）在位冻结面；registry.py 478/plugins.py 418 作语境。M0 谱系：`test_baseline.py` 逐字节再生成并核验整个 v5；`run_checks.py`（377 行）硬编码 M0，`--milestone M1`→`milestone_not_implemented :269-270`，无任何 b1/b2 入口。 | wire 路径可全量双路对照（Rust vs v24 原方法，纯函数）；process 路径 v24 用临时 stdin 文件+`wait(timeout=5)`+无界清理等待——只作共同可观察行为的 oracle，**不复制其等待实现**；Rust 目标语义按设计/kernel 合同判定（有界清理优于 Python）。 |
| 三份 M1-P0 保护例外 `v25/gate/{commands_m1,contract_inventory_m1,scenarios_m1}.json` 仍被 `m1_p0_contracts.py:30` FILES（四元组含 `source_manifest_m1.json`）与 `test_m1_p0_contracts.py:20-21` 消费；`test_b1_contract.py:105-108/:958-963` 校验其保留。注：`commands_m1.json` 14 行引用的 `test_contracts/test_pump/test_sql_boundary/test_languages` 均不存在于树（M1-P0 冻结目标，属 G 收口议题，非 B2 义务）。 | B2 不退役、不改动三份例外与 `source_manifest_m1.json`；G 收口时另行处理 commands_m1 的目标落差，B2 不预支。 |
| 11-11 私有草稿实测：`COMPLETED.json`=B2 INCOMPLETE/Rust_execution_count=0/product_status=UNCOMPILED_UNVERIFIED；`UNBOUND.json` 10 项=B1-REBASE/FD-SECURITY/OWNER-C2/BLOCKED-SPAWN/LEGACY-PROFILE/CLEANUP-PROFILE/OS-GUARD-GUARDIAN/RECEIPTS/RESOURCE-FAULTS/EARLY-INVARIANTS；prep-20261110 已归档 tar.zst；probe-02 `cargo-home` 89M 部分解包、其 `target/` 已不在盘。 | 私稿逐方法 rebase（E1），UNBOUND 各项落到 §3.3/§3.4/§3.6 的具名设计点；probe-02 缓存不作首选。 |

### 2.4 缓存、证据形态与未跟踪现场

- **【探针实测】**首选离线 cache：`prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home`（298M；registry/cache 24M + index 89M + src 185M，125 包全解包，src 与 cache 名称一一对应）在位可离线复用；`m1_build.py:56-82 cache_inventory` 为核验权威。B1 receipt 记 A2 共享 cache 125 包/7,997 文件前后相等；`Cargo.lock` 变化才重核。备选：probe-02 cargo-home（89M 部分解包）不作默认。**【探针实测（critique 复核后升级）】**`Cargo.lock` 全量 digest＝`4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f`（协调者 `shasum` 亲核＝`b1_identity_manifest.json` 的 `cargo_lock` 记录＝critique 复核，三方一致）；公开文档的截写与任何缩写形态不作为引用形态。E0 仍按原件复核一次后写入 B2 manifest/receipt。
- **【探针实测】**B1 唯一 receipt 形态：单行 canonical JSON 1,734,297B（511 条 commands+341 条 ordered_input_identities 内嵌）+ 每 seed 一个 seed-results.json（~4.3MB）；目录 9.8M，`home/xdg/tmp/scratch` 空。receipt schema 实测为「公共信封+层累加」：e1 build-record 13 键、e2 L1 29 键、e5 L2 32 键、wi4 L2 37 键（`frozen_references_not_rerun/l2_schema_regression/no_complete_overlay_closed/overlay_witness_complete/receipt_policy` 为 B1 收尾专属）；`signature` 恒 7 键、`first_error` 恒 8 键。B2 receipt 以 wi4 形态为基线，按 B2 义务调整（§3.6），不把 B1 37 键形状当作 B2 schema 的硬约束。
- **【探针实测】**`prompt-exports/` 顶层 624 条；`prompt-exports/v25-b1-sole-pg-owner-common.lease` 为 0 字节 0600 空文件（无源码引用，不处置）；`prompt-exports-archives/r18h-retired-runs-*` 每归档 6 件（tar.zst ~517MB）。retained PG 责任行按 S §5 处置维持（运行时责任已闭、证据责任保留损失记录）；PID369/PID926/qid1907/r18f 历史未知各自保留，不由 B2 批量销账。

## §3 设计

### 3.1 状态机、身份载体与获准边界

**【推论】**状态机沿 B1 形态（`UNSIGNED→SIGNED/PREPARING→CANDIDATE→L2_RUNNING→B2_PASS_NEW_CONTRACT→CLOSEOUT`，任一步不满足即 `FAIL/INCOMPLETE/UNVERIFIED`）。B2 的授权链独立于 B1 签署：owner 对本计划的签署授权＝按裁决修订并冻结本计划字节 + OQ⑥ 批准清单；gate 的每个 phase 均不能签发 B2 PASS，只有 `l2` 双 seed 全绿 + 唯一 receipt 封印后才成立。

**身份载体（OQ① 推荐路线：新建独立 `v25/gate/b2_identity_manifest.json`）**：

- 结构沿 B1 manifest 形态〔探针实测；第一轮裁决补强〕：有序 `(path,size,sha256)` 列表；`include` 覆盖 `v25/` 下除 exclude 外的**全部**文件——不问 B2 是否直接消费：B1 gate、B1 manifest、未消费的 v1–v4/v6 向量均逐字节 pin，B2 期间任何人改动 B1 冻结面即让 B2 gate fail-closed；`exclude` 仅 manifest 自身与 `v25/README.md`；**完备性规则**：`v25/` 下每个文件必须 include/exclude 归类，未归类即 FAIL。**不设 `retired` 组**——退役清单来源＝已 pin 的 `b1_identity_manifest.json` 的 `retired` 47 项，gate 显式核该 47 路径在工作树不存在、且静态 import 图与子进程运行时 `sys.modules`/读取审计均不指向它们。
- `private_inputs`＝实际 `load_ref()/pinned()` 的树外件：本计划文档（**入 pin 后 candidate prepare 一字不可改**，坑①）、11-11 私有草稿与 prep 归档中作为 rebase 依据的具名文件、A2 cache 身份、b2 mutant 锚点描述等；`toolchain` 13 项沿 B1 实测名单（cargo/rustc/cc/ld/python_provenance…，绝对路径+SHA）。
- `source_control`（OQ⑥ 第一轮裁决修正，消除自指缺陷）：gate 常量只写 `BASE_COMMIT=e2dd713c…`（早于 gate 存在，可写死）；WIP HEAD 哈希只记录在 manifest 的 `source_control.commit`——manifest 不入 WIP commit，是 L2 窗口内唯一 approved_new 未跟踪文件；gate 校验 `HEAD^==BASE_COMMIT`、`HEAD` 等于 manifest 记录值、`git diff --name-status BASE..HEAD` 恰等于批准路径/状态集、index 为空、`v25/` 下除 manifest 外无未跟踪/已修改文件；receipt 记 manifest SHA 与 HEAD。**不读取 B1 的 `6f01f0c` 作为 B2 预期值**（B1 gate 常量属已封存证据字节）。本计划正文与本轮裁决记录保持未跟踪直到 closeout（B1 先例），仅以冻结 SHA 作为 private input 被 pin；Result 的追加只在 receipt 封印之后。
- `tracked_external`：`v24` Python oracle 闭包按批准 commit/tree/blob + SHA-256 绑定（沿 `reference_binding()` 先例 `test_b1_contract.py:738-739`）——B2 的 v24 闭包＝`{line_json.py,process_io.py}` 及其**实际 import/read 闭包**，由 E1 以「静态 import 图＋独立子进程运行时 `sys.modules`/`__file__` 白名单审计」双法定员（stdlib 与 v24/v25 分域记录；所有实际读取的非 stdlib 文件入 tracked_external/private pin，防 ambient import 扩闭包）。初始预期＝纯 builder/classifier/ProcessSpec 路径仅需 `v24/host/{__init__,canonical,tool_results,line_json,process_io}.py` 五件（亲核：`line_json.py:32-33` 依赖 canonical/tool_results/process_io；`tool_results.py:16` 仅再依赖 canonical；canonical 为 stdlib-only 叶）——**不预设 registry/plugins 入闭包**；若选完整 `run()` 路径再按实测扩员，不预支 B3 registry 组装面。哈希绑定核当前消费字节。
- 反自引用：manifest 不写自身摘要；receipt 记 manifest SHA-256。四次身份快照（每 seed 前后各一）全等＝「同 tree 双 seed」，同时核 HEAD、index 与实际消费字节。

**签署前修订与冻结清单（成文→授权前）**：①按 OQ①–⑦ 第一轮裁决结果修订正文（已融入，见 §3.7.1）并冻结字节；② D/S 无需文本修订，若裁决发现 D §8 B2 行歧义则日期化增补；③ owner 对 OQ⑥ 各 Git 动作（分支创建、WIP 提交、closeout 提交、push）逐项批准；④ E0 复核 2.1/2.4 的【未知／执行时核对】项。

### 3.2 `line_json.rs`：v1/v2 分离合同（【推论】，依据实测权威）

拟新增纯接口（无进程/env/IO）：`build_v1/build_v2`（组帧）、`classify_v1/classify_v2`（帧解析分类）、`interpret_attempt`（把 process_io 事实映射为 wire 事实）。依赖 canonical.rs（Python 对应编码/compact J）与 tool_results.rs（`assert_error` 错误闭集校验复用）。**builder 预检形状**（稳定零-spawn 合同，入 profile 负例）：operation 闭集 `prepare/invoke/release/inspect`；reservation 非空且无 NUL、不重写；args 必为 object；v2 invoke 必带合法 tool、非 invoke 的 tool **缺席**（`tool=None` 不序列化为 `tool:null`）；两版均在可能产生 spawn 前按**含 LF 的完整请求 bytes** 验 ≤1MiB。**v1 比较表示**：`strict_json/typed_equal` 只用于控制信封与响应 schema，**不用于 v1 业务 payload**（B1 `strict_json` 拒重复键/NaN 会破坏 v1 Python 域，`m1_b1_contracts.py:33-56`）；v1 业务帧用带标签无损投影比较——字符串按码点、整数按精确十进制、浮点按 binary64 位模式（NaN 用固定类别不比 payload）、bool/null 独立标签、object 按键身份、数组保序；`0.0/-0.0`、NaN/±Infinity、大整数、重复键、转义代理项为配对必测用例；重复键最后值语义只在业务 parser 内发生；v1 首行空判定按 Python 空白语义 strip 后为空则优先 `eof`。请求 bytes（含 LF）、长度、SHA 另行精确比较。

- **v1（宽松语义，语义等同 Python `str.splitlines()`）**：先严格 UTF-8 解码再分帧——LF、CR、CRLF、VT、FF、U+001C–001E、NEL、U+2028/U+2029 是行边界，**U+001F 不是**；末尾单一分隔符不产生额外空行。零行/首行空→`eof`；多行→`extra_frame`；再 parse。外层 Python JSON 域（重复键最后值、历史浮点/大整数/常量、转义代理项行为保留），不剥 BOM、不用 bytes loader 自动侦测。exit 0 只认精确 `{ok:true,result:<str>}`（inner string 再按 Python JSON 域 parse 且根为 object）；exit 3 只认精确 `{ok:false,error,message}`（error 非空字符串），**不把 v2 错误规则套给 v1**；其余合规退出的形状错误→`bad_frame`。v1 请求帧按 Python canonical（ensure_ascii=False/sort_keys/compact/allow_nan=False）。判别依据：v5 实测 `parser.missing_lf`/`parser.crlf`=accepted、`parser.u2028`/`parser.u2029`=extra_frame〔探针实测〕。
- **v2（严格语义）**：判定序：零 bytes→`eof`；坏 UTF-8→`stdout_not_utf8`；多于一个 raw LF→`extra_frame`；非恰一终端 LF 或 BOM→`bad_frame`；剥尾 LF 后允许两端 SP/HT/CR（whitespace_corpus）；严格 J（拒重复键/float/`-0`/unsafe integer/非法常量/孤立代理项）；`v` 整数 2；`ok` 真布尔；exit/envelope 匹配。invoke 必带 tool（匹配 `^[a-z][a-z0-9_.-]{0,127}$` 且非 `agent.spawn`——descriptor.rs:172 冻结拒绝保持），非 invoke 禁带 tool；invoke result 恰 `{value,meta?}`；prepare/release 只认各自 `true` 字段；inspect 只认 `known/absent`。exit 3 恰 `{ok:false,v:2,error}`，error 校验复用 `tool_results::assert_error`。
- **结果映射**：`WireAnswer`=`Success(payload)/KnownError(code,message)/Unknown(reason)`；运行层用 `types.rs` 既有 `DispatchOutcome`（Responded/KnownNotSent/SendUncertain，`:387` 实测在位）——有效成功与合法 exit 3 均 `Responded`（后者在 invocation 投影为 failure）；**确证零业务执行的预检/创建前失败才 `KnownNotSent`；创建调用已发起而目标映像是否执行未证（SpawnUncertain）→ `SendUncertain`**，不得塞进 NotStarted 或普通 IoFailure；非 0/3 退出与真 signal → `Unknown(abnormal_exit)`（保留真实 Code/Signal 事实）。执行层触发原因（timeout/超限/取消/signal/异常退出）优先于帧内容；不以帧内容覆盖执行事实；unknown 不重试。
- **【未知／执行时核对】**逐方法 rebase 11-11 私稿（`draft/line_json.rs`、`wire_driver.rs`），登记「旧方法→当前方法→差异 case→判定权威」；legacy 数值/递归策略用批准的原 caller profile（沿用 B1 `integer_profile 0/4300` 语义的 B2 对应物由 E1 冻结），不默认无限；两端语义不一致停在 `B2-LEGACY-PROFILE`，不以 J 转码/截断消除差异。

### 3.3 `process_io.rs`：有限进程所有权合同（【推论】，依据实测权威）

拟新增接口：纯预检 `validate(OwnedProcessSpec)`、异步 `run_once(ValidatedSpec, CancelSignal) → ProcessCompletion`。依赖 types.rs；**不接收 effect/claim/DB/journal/registry 句柄**（kernel `:178`）。

- **输入与上限**：拥有型 `ProcessSpec`＝绝对 executable、逐项 argv、绝对 cwd、显式 env、stdin bytes、毫秒 timeout、stdout/stderr 限额；无 shell/PATH 解析/继承 env。stdout ≤65,536B、stderr ≤16,384B（读至 `limit+1` 判超限——**+1 byte 判定**）；stdin ≤1,048,576B；timeout 默认 5,000ms、范围 `(0,300000]`；v2 invoke 另受已解析 descriptor timeout 且 cap ≤25,000ms（B2 只验证调用边参数，不查 registry/lease——批准资格属 B3）。
- **绝对 deadline**：预检后读单调时钟设唯一业务截止 `D=start+timeout`；创建、stdin、双输出、退出、后代持 pipe 全消费同一 D；无按阶段重置、无墙钟。`now≥D` 且完整终态未观察到→timeout 优先。完整终态＝直属 exit+真实双 EOF（非主动 close）+进程组无残留证明。
- **创建与清理**：先按 kernel `:401` 做固定缓存最小编译/本地运行探针（Tokio `Command::process_group(0)`+rustix 整组 kill+直接 child reap+后代持 pipe 真实 OS 事实——11-11 probe-02 已证 API 可行性，本窗口重做以绑定当次候选）。停止写入并关 stdin；以已登记 PGID 为信号目标整组 KILL；清理用独立绝对截止 `C`（建议 5s，E0 批准入 profile，不回拨 D）；保持直属 leader 等待所有权直到完成需要稳定身份的最后一次信号；`ESRCH` 只支持对应时点无组，`EPERM`/未知不算成功；**不宣称 wait 非直属后代**。任何未证清理事实→`CleanupUnverified`（阻断后续进程准入，不压成普通 unknown）。
- **`ProcessCompletion` 闭集**：`NotStarted`（预检拒绝/创建前取消/确证未执行；稳定 reason+零发送证明）/`Exited`（真实 Code/Signal+两路有界 bytes+reap 事实）/`Interrupted`（Timeout/Cancelled/StdoutLimit/StderrLimit/IoFailure 首触发+已读有界诊断+清理证明）/`CleanupUnverified`。
- **stdin 竞态**：写尽即关 stdin（零长度也关）；child 先关读端→`EPIPE` 作为 stdin 提前关闭事实记录，继续收集退出与输出（v24 临时 stdin 文件不提供「已读」保证——具名差异，不复制）。
- **FD/秘密**：子进程不继承 PG/bootstrap/host IPC fd；env allowlist 后无条件剥离 provider key、`PG*`、DSN **及已登记的已知秘密值**（kernel `:392-395` 原文含「已知秘密值」——变量名不命中前缀规则亦剥；innocuous-name+secret-value 真 child 负控入 §3.5 PROCESS 族）；FD 负控须真 child 不继承额外哨兵句柄（FD-SECURITY UNBOUND 项落地）。fixture 签发的是测试配置，不是批准资格。
- **创建边取证（E1，承重）**：固定 API 探针之外，须在生产创建边注入阻塞（卡在创建/映像装载），证明 D 内停止推进、清理有界、无迟到 exec；无法证明即停 `BLOCKED_B2_SPAWN_BOUND`。owner 可在 E0 前单独授权不改仓库的创建边探针先行（早证不可行可避免无效裁决投入）；替代创建握手（如 Unix 创建原语）只能作为 owner 具名批准的修约，不是实施者自选项。**PGID 归属**：仅当 PGID 仍可证明属本次尝试才可作为信号目标；leader 已 reap 后不得凭旧 PGID 补杀；supervisor 与调用等待句柄分离，future 被 drop/runtime 关停时清理责任不丢，正常退出先停 admission 再有界收尾。**【未知／执行时核对】**若固定 API 在某场景无法持有可取消、可回收的创建中 child（blocked spawn），停在 `BLOCKED_B2_SPAWN_BOUND` 提具名修约，不在线加依赖、不把超时交给 C2。

### 3.4 单文件 gate：`v25/tests/test_b2_contract.py`（【推论】）

同步独立 exit-code 脚本，机械沿 B1（4 phase、唯一父进程、串行子进程组、fake-child 自测先于验收）。以下 CLI 为**拟实现接口／未运行**：

| phase | 参数与行为 | exit 0 语义 |
|---|---|---|
| `prepare` | fresh `--evidence-dir`；核 E0 授权、闭包、cache/lock/toolchain；生成并写 `b2_identity_manifest.json`；`cargo test --no-run --locked --offline` 构建 driver；写 `build-record.json` | 可消费 build record；非验收，`b2_acceptance=false` |
| `replay` | `--build-record` 必填；`--seed {0,25}`（默认 0）；可重复 `--case-id` 做 minimal（先最小真实输入再全量，坑④） | 所选真实回放完成；全量才记 L1 完整；`b2_acceptance=false` |
| `controls` | `--build-record`；`--scope preflight`（默认：五族负控+正控、native 具名测试、mutant 预检、fake-child harness 自测）或 `--scope lifecycle`（一次真实子进程生命周期 L3 触点并封 `lifecycle-receipt.json`） | 控件/lifecycle witness 完整；`b2_acceptance=false` |
| `l2` | `--build-record`、精确 `--seeds 0,25`、`--lifecycle-receipt`、fresh evidence；不接受子集 | 双 seed 全绿+四次身份快照全等+唯一 receipt 封印后才可能 `b2_acceptance=true` |

**回放数据流**：冻结向量/casefile 原字节与角色核对 → 父 gate 生成 canonical JSON+LF 请求（≤16MiB/帧、≤512MiB 总量）→ 同一请求文件双消费者：Rust `b2_contract_stream`（`tests/b2_contract_driver.rs`，env `V25_B2_REQUEST_FILE/RESPONSE_FILE`，仿 B1 driver 形态）与 Python `v25/harness/m1_b2_reference.py`（新增，仿 `m1_b1_reference.py`：独立子进程 import v24 真实闭包，wire 原方法产出）→ 各写独占响应文件 → 父 gate 验帧/schema/关联/精确成员 → typed 比较（`m1_b1_contracts.strict_json/typed_equal` 语义复用，B2 专属响应 schema）→ per-case 结果 → 双 seed receipt。**process 族**：Rust driver 对 gate 生成的受控 child（不读 stdin/持 pipe/忽略 TERM/超限输出等行为由 fixture 脚本模拟，gate 写入 scratch、内容 SHA 入 build record）真实执行并断言 OS 事实（reap/group_gone/双 EOF）；Python oracle 仅用于共同可观察子行为。

**lifecycle 时序（承重，critique B-01 修正）**：`controls --scope lifecycle` 消费**最终候选**的 build-record（E4 正式 prepare 之后）执行一次并封 `lifecycle-receipt.json`；L2 校验该 receipt 的 manifest_sha256、build-record 路径+SHA、HEAD/source 身份、driver executable SHA、fixture/generator SHA 与本次候选全等，receipt 路径+SHA 纳入四次身份快照——禁止仅凭路径或既存文件采纳，禁止旧代码或另一构建的 L3 证据进入 L2。开发期 lifecycle 烟测（E1/E3 开发 build-record）的 receipt 因 manifest/build/driver 身份不等被 L2 自动拒绝，无需另设标记；**不采用开发期 witness 重封**（重封只能重签旧输出，不能证明执行字节同源）；L2 失败换新候选后须重跑一次 lifecycle（单列预算 ≤3,600s，代价小）（第一轮裁决 (b)）。lifecycle 的 fixture 为 tracked 生成器产出的 script 类 child，经生产 `process_io::run_once` 执行；其增量是单次候选绑定端到端运行与单列耗时/RSS 实测，**不替代 L2 的 PROCESS 族成员**（各 seed 本就跑真实 child）（第一轮裁决⑤）。**父控有界性（承重，critique H-04 修正）**：继承 B1 机械**但不继承其无界清理**（B1 `run_command` 在 TERM/KILL 后调用无 timeout 的 `communicate()`，`test_b1_contract.py:1128-1157` 亲核属实）；B2 父控每条命令设不可扩展绝对期限、有限增量 drain、独立有界清理窗口与 TERM→KILL→reap；输出 flooding、清理卡死、后代持 pipe、父中断、reference 无响应均有自测（§3.6）；父控超时与业务预期 timeout 分字段取证。

**【推论】离线构建纪律**：pinned 1.96.0 binaries（禁 rustup 自动安装，坑③）；构建命令以**真正空 0700 `/private/tmp` cwd+绝对 manifest** 执行（防祖先 Cargo 配置 rsproxy 替换与 `$HOME/.cargo/config.toml`，坑②）；显式固定 `HOME/XDG/CARGO_HOME/CARGO_TARGET_DIR/CARGO_BUILD_JOBS` 环境闭包并核实际 Cargo 配置来源（沿 B1 `:1083-1094` env 先例）；`sandbox-exec` deny network 包住构建/driver/reference/fixture，并按 D `:19` 保留离线 canary 正控（无 guard 正控可达/guard 下拒连/后代继承）；`CARGO_NET_OFFLINE=true`+`--locked --offline`；`--no-default-features --features gate-fake`（live-http 只编译不运行）；不把 `--offline` 单独当拒网证明。

### 3.5 语料闭包、负控类别与 mutant 设计

**语料闭包（OQ③ 推荐路线）**：B2 语料＝v5 wire 三文件 as_is——**46 顶层 case 只是文件层完整性**（v2 的 19 顶层下实际含 **64 个 nested 执行子项**：whitespace 9、invalid 46、`frame.process.unknown_outcomes` 的 4 outcomes+5 preflight，全部由 `b2_build_profile.json` 按 source pointer 逐子 ID 展开为执行成员，顶层计数与执行成员分开记账；4 outcomes 绑真实 process witness、5 preflight 绑零 spawn/bad_request；九个 `wire.v2.*` synthetic case 的 `operation/exit_code` 逐项登记入 profile（第一轮裁决初值：全部 `invoke`；`known_error`/`exit_mismatch`/`unknown_with_content`=exit 3、其余=exit 0），并对照 v24 `_classify_v2` 与各 case `expected.classification` 逐项核验；E1 对每项实跑 v24 oracle，分类不符即停；v1 四个 request case 的 fixed reservation 从原始来源指针绑定（E1 定位 b0 golden 帧原件），**禁止从 expected bytes 反推输入**）+ gate 运行中合成的负控/正控 + process 四行的真实 OS 见证。**不重用 B1 6,634+30**（那是 descriptor/schema/result/page/render 五模块的语料）。11-11 草稿的 163 新 case 逐 pointer rebase 进 profile 或显式记 `historical_only`，不以计数跳过。v6 的 12 条归属行只作 provenance 对账，不作 B2 执行成员。

| family（kernel §3.13） | 必跑可证伪路径（配对正控） |
|---|---|
| `WIRE-V1` | v1 全 23 case：4 请求帧+10 stdout 回放+9 parser 分类；负控判别器＝对 v1 合法输入（missing_lf/crlf）施加 v2 严格性即 FAIL（正控=canonical 输入通过） |
| `WIRE-V2` | v2 全 19 case：BOM/缺 LF/多 LF/坏 UTF-8/J/exit-envelope 不符被接受即 FAIL；正控=wire.v2.valid、whitespace_corpus（SP/HT/CR）、四 operation 合法结果、响应键乱序 |
| `PROCESS-LIMITS` | 真实 child：stdout 65,536（正控＝**可验证合法帧填充**的 65,536B，非任意 bytes——任意输出只会得 bad_frame 证明不了边界）/65,537（超限）、**stderr 16,384/16,385**、stdin 1,048,576/1,048,577（超限项零 spawn）、合法 stdout+超限 stderr 组合不得 success；合法帧前缀不掩盖超限 |
| `PROCESS-DEADLINE` | 不读 stdin 快速退出与不读 stdin 持续存活分别验证；双输出背压；已关输出但 leader 不退；leader 先退后代持 pipe（`process.timeout_descendant_pipe` 行）；夹具用 readiness 见证不用 sleep |
| `PROCESS-GROUP` | TERM 不退的 leader 后整组 KILL、直接 child reap、真实双 EOF、group_gone；残留进程/pipe 或未 reap 即 FAIL；**非 0/3 退出携伪 success 帧必判 `abnormal_exit`/unknown 不进成功分类**（对齐 `frame.process.unknown_outcomes` 的 abnormal_exit 行）；另验 env/FD 负控（含 innocuous-name+secret-value）、创建失败零业务执行 |

**process fixture 合同（critique H-03 补入）**：fixture 由**入树（tracked）生成器**产出到 scratch（生成器入 manifest include；实际脚本/executable SHA 入 build record）；每类行为冻结行为 ID、输入/输出字节模板、readiness/启动门控协议（readiness 见证不用 sleep）与直属 child/PGID 出生登记；启动门控保证登记与确认前不允许业务 fixture 运行；外部救援介入只做安全收尾、永不补记生产 cleanup PASS。

**mutant 设计（OQ⑦ 推荐路线：三枚具名语义 mutant）**：`b2_v1_require_terminal_lf`（对合法 v1 缺 LF 帧错拒——判别器：`parser.missing_lf` 语义检出）、`b2_v2_allow_missing_lf`（对缺 LF 的 v2 帧错收——判别器：`wire.v2.missing_lf` 语义检出）、`b2_stdout_limit_off_by_one`（**冻结唯一错误方向＝错拒恰 65,536B 合法输出**；判别样本=`process.stdout.65536`；mutant 上仍过的正控＝小体积合法输出通过＋65,537 超限仍正确拒绝；替换文本与次数=1 冻结入 profile，不对偶方向留实施期选择）。机械沿 B1：隔离最小 scratch 工作区单点替换、独立 `CARGO_TARGET_DIR`、共享已核 `CARGO_HOME`、基准 case 先过、配对正控在 mutant 上仍过、指定样本产生**有效响应且仅约定语义差异**（comparator 抛语义 ContractError 才算检出）；构建一次双 seed 各实跑；不在 W 原地打补丁；锚点不唯一即停 controls 重绑。锚点前后文本在 E1 源码落定后、E3 冻结入 profile（替换次数=1），E4 prepare 前必须完成；`b2_stdout_limit_off_by_one` 的检出来自 Rust 与 v24 process oracle 在同一 fixture 上的比较；**不加第四枚进程 mutant**——PROCESS-GROUP 族由真实 OS 残留检查（残留进程/pipe/未 reap 即 FAIL）证伪（第一轮裁决⑦）。

### 3.6 预算、证据、receipt 与停止纪律

- **预算（二进制单位，owner 记录 `d5374c99…`）**〔探针实测 + 推论〕：L0 `<10s/族`、scratch `<100MiB`；L1 `<600s`、scratch `<2GiB`；L2 双 seed 合计 `≤1,800s`、evidence `≤512MiB`；L3 `≤3,600s`、fixture RSS `≤1GiB`；全局 pre-start free `<4GiB` 拒绝。L2 时钟从父 gate 准入到最终封印（含 mutant 构建、比较、清理、receipt）；lifecycle（L3 触点）单列预算与 witness。
- **证据**〔推论，沿 B1 实测机械〕：`prompt-exports/v25-b2-<fresh-id>/`，目录 0700/文件 0600；文件层 `O_EXCL`（`'xb'`+fchmod+fsync）；**目录竞争不宣称由文件层闭合（critique M-09 修正）**——从可信已打开父目录以相对 dirfd/no-follow 操作、原子建新目录、逐级拒 symlink/越界；该能力不可用即记 UNVERIFIED（坑⑦修正口径）；`first_error` ≤1MiB 保留原异常链；不保留全量 stdout/stderr；写前扫描秘密 sentinel。
- **receipt**〔推论，critique H-06 强化〕：B2 自有字段闭集+独立 validator（不把 B1 37 键形状当硬 schema，B1-only 字段如 `frozen_references_not_rerun` 剔除）。**签署字节分域（承重）**：`signature` 沿 7 键但 S/D 字节一律从签署 commit `dc73fdf` 的 blob 取（S 签署字节=`6054ec3d…7476c8`；**当前 S 文件因 §7 注记已为 `26bd560d…6348c`，不得用现文件字节冒称签署字节**）；另设 `b2_authorization` 记录本计划冻结 SHA、OQ 裁决与当次 owner 批准链（与 B1 签署分域）。L2 必需字段：`build_record/lifecycle_receipt/commands/result_files/seed_memberships_and_digests/identity_checks_before_after/dual_seed_comparison/cleanup_summary`、精确 counts、budget high-water、first_error、not_run；非 L2 恒 `b2_acceptance=false`。**lifecycle-receipt 字段闭集**：fixture 身份、精确请求/响应 SHA、真实 exit/signal、真实双 EOF、直属 reap、group_gone、清理动作与期限、duration、fixture 峰值 RSS 的测量方法与单位（单进程原生峰值，不用累计 `RUSAGE_CHILDREN` 冒充）。单行 canonical JSON+LF 严格读回+`os.link` 不覆盖；失败允许明确未生成字段，不捏造成功字段。
- **失败分类**：未批准环境/缺工具/缺 cache/guard/free 不足/能力未证→`2/UNVERIFIED`；语义差异/成员不符/负控未拒/双 seed 发散→`1/FAIL`（首差异保留）；超时/预算超/身份漂移/父中断/清理未证→`1/INCOMPLETE`（停新子任务，有界收尾）。
- **fake-child harness 自测先于任何验收**：B1 基础族（漏/重成员、错误 selector、缓存 enriched 行 schema、pin/manifest 漂移、预算与写失败、receipt 读回、父 SIGINT/SIGTERM、忽略 TERM 的 child 升级 KILL/reap，沿 `:3314`）**＋B2 专属族（critique M-07 补入）**：reference crash/malformed/missing response、raw v1 重复键/NaN/坏 UTF-8 不被控制层吞掉、输出 flooding 与父控清理卡死、fixture readiness 失败、spawn 不确定终态、清理 C 到期、外部救援介入、stale/跨候选/错 hash 的 lifecycle receipt 拒绝、stderr 边界与异常 exit/signal 分类。每项配对正控，不把任意失败当检出。

### 3.7 OQ①–⑦ 裁决表（第一轮已裁：7/7 采纳+补强；裁决记录见 §3.7.1）

> 注记〔探针实测〕：计划正文生成期间 Oracle 后端曾连续失败（详见 §1 溯源）；恢复后于 2026-11-25 完成 OQ①–⑦ **第一轮批量裁决**（按 owner 当前单路 Oracle 配置）：**7/7 采纳推荐路线**并附实施补强；OQ⑥ 另修正一处自指缺陷（WIP commit 哈希不可写入该 commit 自包含的 gate 常量——见 §3.1 source_control 与 §3.7.1）。**无分歧项，按 B1 协议不开第二轮**；双路确认轮若 owner 要求另行触发。裁决表与补强见 §3.7.1，已全部融入正文。

| OQ | 推荐路线（置信度/假设） | 推翻条件 | 具名回退 |
|---|---|---|---|
| **① 身份载体** | 新建独立 `b2_identity_manifest.json`。B1 manifest 是已签发 receipt 绑定字节（SHA 472b98f1…），扩展即改动已封存证据；B1 gate 亦不重跑（EXPECTED_HEAD 已过期是有意设计） | owner/审阅方要求单 manifest 承载全部 M1 stage 身份 | 修订为「扩展 b1 manifest+版本号升级」，旧版本字节入 retired 记录；receipt 域分离 |
| **② gate 入口** | 新建 `v25/tests/test_b2_contract.py` 单文件。改 test_b1_contract.py 即改其 pin SHA（7b223203…），使 B1 receipt 的 gate 引用失效 | owner 要求单 gate 多 stage 分发 | 在 b2 gate 内以 stage 参数分发并保留 B1 字节不动；B1 receipt 域与 B2 域在 receipt 层分离 |
| **③ 语料来源** | B2 专属：v5 wire 三文件 as_is（46 case）+ gate 合成负控 + process 四行真实 OS 见证；不重用 B1 6,634+30。闭包绑定：tracked 向量走 git blob 绑定（沿 reference_binding 先例）、私有 rebase 依据走 PIN_LOG；v24 oracle 闭包以 E1 import 实测定员 | E1 实测发现 v5 wire 三文件不足以覆盖 D §8 B2 门（如缺 signal 分类成员） | 具名新增 B2 合成 case 文件入树并 pin（逐条记录来源与批准），不扩 v5/v6 原文件 |
| **④ 退役 47 文件依赖** | 实测无 B2 机械依赖（retired 列表无 wire/process 件；B2 草稿从未入树）。gate 内置 fail-closed 检查：import/read 闭包出现任何 retired 路径即 FAIL；**退役清单来源＝已 pin 的 B1 manifest `retired` 47 项**（B2 manifest 不设 retired 组） | 实施中发现某 retired 文件为 B2 必需机械 | 按精确 SHA 具名恢复（`git cat-file` 取原 blob）+ owner 批准清单 + 偏差台账登记；不得静默恢复 |
| **⑤ L 层落点与 L3 边界** | B2＝L0（WIRE/PROCESS 族单测）+L1（46 case 回放）+L2（双 seed 冻结）+L3 触点＝一次本地受控真子进程生命周期，**绑定最终候选**（D §8 B2 行明文；≤3,600s、fixture RSS ≤1GiB）。不启动 PG、不调用真实 provider、无 PG18 fixture；backend-launcher 不进任何 B2 触点（B3 对象） | owner 裁决改纯 L0–L2（与 D §8 B2 行冲突） | 先日期化增补 D §8，再显式转移/豁免该 L3 义务入台账；不得静默转 B3；默认维持一次候选绑定 lifecycle |
| **⑥ 分支与提交策略** | 自 `e2dd713c` 新开 `v25/m1-b2-2026-11-25` 分支（B1 分支名即收尾语义，B1 证据树保持独立）；实施期先做 owner 批准的 WIP-preservation commit（仿 `9f39dcd` 先例，非里程碑 PASS）——**第一轮裁决修正自指缺陷**：gate 常量只写 `BASE_COMMIT=e2dd713c…`，WIP HEAD 只记于未跟踪 manifest 的 `source_control.commit`（manifest 为 L2 窗口内唯一 approved_new 未跟踪文件），L2 期间空 index；PASS 后唯一 closeout commit；push 届时单独授权且**必须点名分支并明确包含 B1 四个未 push 提交**（新分支使其双可达） | owner 要求续用现分支或要求单一 closeout 提交承载全部实施 | 续用 `v25/m1-b1-closeout-2026-11-15`（receipt 记 HEAD 链）或全部实施并入 closeout 单提交（approved_modified 集合扩大，L2 窗口禁编辑约束更强） |

### 3.7.1 第一轮裁决记录（2026-11-25；单路按 owner 当前 Oracle 配置）

| OQ | 裁决 | 置信度 | 推翻条件 | 具名回退 |
|---|---|---|---|---|
| ① | 采纳：独立 b2 manifest；include 覆盖 v25/ 全部非 exclude 文件 | 高 | owner 要求单 manifest 承载全部 M1 stage | 扩展 b1 manifest 并升版本，旧字节入 retired 记录，receipt 分域 |
| ② | 采纳：新建 test_b2_contract.py；只取 B1 机械子集（manifest 生成/完备性、PIN_LOG、私有目录/O_EXCL、单行读回、四快照、fake-child 框架），自写有界 run_command；不 import B1 gate/catalog/reference；不新建共享模块 | 高 | owner 要求单 gate 多 stage 分发 | b2 gate 内以 stage 参数分发，B1 字节不动 |
| ③ | 采纳：v5 as_is+64 nested 展开+合成负控+process 真实 OS 见证；wire.v2.* 角色映射入 profile 并经 v24 oracle 对照 | 中高 | E1 发现覆盖不足或 oracle 分类与 expected 不符 | 具名新增合成 case 入树并 pin，不扩 v5/v6 原文件 |
| ④ | 采纳：无依赖；退役清单取自已 pin 的 B1 manifest retired（47），gate 对工作树缺席+静态/运行时双审计 fail-closed | 高 | 实施中发现某 retired 文件为 B2 必需 | 按精确 SHA 具名恢复+owner 批准+台账，不静默恢复 |
| ⑤ | 采纳：L0/L1/L2+一次候选绑定 lifecycle（E4 后）；不启 PG/无 provider/launcher 不进 B2；创建边探针可由 owner 在 E0 前单独授权先行 | 中高 | owner 改裁纯 L0–L2 或创建边探针 no-go | 先日期化增补 D §8 再显式转移/豁免 L3 义务；no-go 停 `BLOCKED_B2_SPAWN_BOUND` |
| ⑥ | 采纳并修正自指缺陷：新分支自 e2dd713c；单个 WIP commit（父=BASE）；gate 常量只写 BASE_COMMIT；HEAD 只记于未跟踪 manifest；PASS 后唯一 closeout；push 点名分支并含 B1 四提交 | 中 | owner 要求续用现分支或单 closeout 承载全部 | 续用现分支；或全并入 closeout 单提交（L2 窗口约束更强） |
| ⑦ | 采纳：三枚；stdout 方向冻结错拒恰 65,536B；锚点 E3 冻结（E4 prepare 前）；不加进程 mutant（PROCESS-GROUP 由真实 OS 残留检查证伪） | 中高 | 裁决认为 WIRE 负控已充分证伪 | 缩为两枚 wire mutant 或 owner 具名豁免入台账 |

顺序问题裁决：(a) 创建边探针**建议在 E0 前由 owner 单独授权先行**——不改仓库、`/private/tmp` 一次性 cargo 项目、依赖离线取自 A2 cache（用私有副本或前后 `m1_build.cache_inventory` 相等核验，授权文写明择一）、须先确认注入测的是将来 `process_io` 实际创建路径（`pre_exec` 可能令 std 离开 posix_spawn 快路径，否则探的不是生产路径）；结果＝go/no-go 信号与 E1 输入，非 B2 PASS 证据。(b) lifecycle 只在 E4 正式 prepare 后对最终候选执行一次；开发期烟测 receipt 因身份不等被 L2 自动拒绝；不重封、不顶替 L2 PROCESS 族成员；lifecycle 不计入 L2 ≤1,800s。

已按裁决修改的正文位置：§3.1（include 范围/source_control/签署前清单①）、§3.4（lifecycle 时序）、§3.5（wire.v2.* 角色映射与 mutant 锚点）、§3.7 OQ④/OQ⑥ 行、§6.1 E0/E5、§6.3。
| **⑦ B2 mutant 集** | 三枚具名语义 mutant（§3.5），沿 B1 mutant 纪律保留证伪判别力 | 裁决认为 B2 语义已被负控族充分证伪（如 PROCESS 族真实 OS 见证不可 mutant 化） | 缩减为两枚 wire mutant（保留 v1/v2 判别器）或以 owner 具名豁免入台账（不静默免检） |

### 3.7.2 E5 阻断裁决与 OQ⑥ 第二次日期化修订（2026-11-26；追加不改历史行）

E5 首次执行按失败纪律停止：冻结候选（HEAD=WIP1 `217088ad`、manifest `db260a83…`）的 gate 只实现 prepare/replay/controls-preflight，lifecycle 生产者与 L2 编排从未实现（具名根因与行号见执行进度）。Oracle 裁决（2026-11-26，chat untitled-59F6F6）：**采纳 (a) 计划语义内修复，拒绝 (b) 顺延**（lifecycle/L2 是 §3.4 CLI 表一等 phase，B2 Done-when 不允许延期）。修订案：

1. **OQ⑥ 第二次修订**：WIP-preservation commit 由「恰一个」改为「**恰两个、线性有序、路径集封闭**」：BASE(e2dd713c)→WIP1(217088ad)→WIP2(HEAD)。不 amend、不 reset、不重做 WIP1。
2. **WIP2 批准路径集＝恰 `M v25/tests/test_b2_contract.py`**（封闭；若实现证明须改其他文件，立即停止提新 OQ，不自行扩集）。
3. **source_control 校验条文（candidate 种类，任一不成立 fail-closed）**：R1 分支==BRANCH；R2 `git rev-list --count BASE..HEAD`==2、无 merge、`--reverse` 序恰为 [WIP1_COMMIT, HEAD]；R3 HEAD==manifest source_control.commit 且 ∉{BASE, WIP1}；R4 `git diff --name-status --no-renames BASE WIP1`==WIP1_PATHS 常量表；R5 `…WIP1..HEAD`==WIP2_PATHS（仅 M test_b2_contract.py）；R6 WIP2 路径∈WIP1_PATHS 且并集==WIP1 表；R7 index 空；R8 `v25/` 修改零、未跟踪恰=[manifest]；R9 S/D 签署 blob 不变。manifest source_control 记 base_commit/wip_commits=[WIP1,HEAD]/两路径表/commit=HEAD；receipt 原样复制。development 种类不执行 R2–R8（只记 HEAD 与脏路径），receipt 恒 `b2_acceptance=false`。
4. **gate 修改（全在 test_b2_contract.py）**：统一 (phase,scope)→handler 表覆盖五入口；词表修正（build-record format→`v25-b2-build-record`/layer=prepare；`candidate_kind`∈{development,candidate}，仅 R1–R9 全过才 candidate；manifest l2 策略 seeds=[0,25]/ordered/无子集/identity_check_count=4/lifecycle_receipt_required/final_receipt；删 no_lifecycle 与 enabled_in_E1；旧词表 build-record 以 `b2_build_record_format_superseded` 拒绝并配负控）；lifecycle 生产者（固定场景=process.timeout_descendant_pipe 行为经生产 run_once，≤3,600s；receipt 字段闭集+candidate_kind；fixture 峰值 RSS 主法 `proc_pid_rusage` 记 PID/方法/单位、至少一 PID 采样成功否则 UNVERIFIED；回退 `ps -o rss=` 标 `sampled_ps_rss` 入台账 DEV-B2-L3-RSS-SAMPLED，禁 RUSAGE_CHILDREN）；L2 orchestrator（沿 B1 l2_gate 形态：seed 0/25 各完整跑 107+五族+12 native+3 mutant 实跑；构建一次+依赖前后核对；四次快照含 HEAD/index/manifest SHA/lifecycle 路径+SHA 全等；双 seed 稳定摘要相等排除 PID/时间/日志路径；合计 ≤1,800s、evidence ≤512MiB 逻辑与分配双口径；单行 receipt 严格读回+os.link；失败/中断 finally 回收+失败 receipt+not_run；不自动重试）；L2 receipt 字段闭集＝format=v25-b2-l2-receipt/layer/stage/contract/identity_variant/candidate_kind/manifest_sha256/ordered_input_identities/cargo_lock_digest/signature(7键)/b2_authorization/source_control(两提交链)/command/commands/exit_code/outcome/b2_acceptance/counts/duration_s/budget_high_water/first_error/evidence_dir/build_record/lifecycle_receipt/result_files/seed_memberships_and_digests/identity_checks_before_after/dual_seed_comparison/cleanup_summary/self_tests/not_run；`b2_acceptance=true` 仅当 candidate_kind=candidate+两 seed 完整+预算达标+validator 通过。
5. **候选 1 处置**：manifest/db260a83 与 build-record/dd213e46 先复制入私有证据并记 SHA，标 SUPERSEDED_BY_E4B 保留不删；其产物不得转为候选 2 证据。
6. **空间**：dev dry-run 启动线 free ≥8GiB（4 floor+2 L1 scratch+0.5 evidence+~1.5 构建/mutant；实测大于余量则用实测替换）；E5 准入线=4GiB+dry-run 实测峰值+1GiB；释放仅限 owner 批准逐路径清单（范围=/private/tmp E1 探针残留+SUPERSEDED 产物 target/；核前缀、排 symlink、不用通配、记前后 free；receipt/manifest/build-record/probe-receipt 不删）；达不到即停向 owner 要空间；4GiB floor 不降。
7. **防再漏项验收（并入 E4 Done-when）**：义务对照表（§3.4/§3.6/§6.1 逐条映射 gate 函数/自测，私有记录）+stub 审计（grep E1/dev/stub/not_enabled/NotImplemented/TODO 于 gate/profile/driver/reference/generator）；入口可达自测（每 (phase,scope) 传坏形参断言得本 handler 准入 reason 非 stub）；生产者→消费者正路径（dev lifecycle 真实输出被 validate_lifecycle_receipt_binding 接受并记入）；dev 全量预演（lifecycle 烟测+完整 L2 dry-run 全绿，gate SHA 须等于 WIP2 blob，此后 gate 改一字节两项重做）；不回退基线（自测计数≥E3 preflight-26：24 自测/5 族/3 mutant/12 native）；候选 controls 复核含入口可达自测；真实 lifecycle/L2 在候选上只各执行一次（E5），不在候选另跑 dry-run。
8. **执行顺序**：保全记录→空间→本修订入计划并冻结（本节即完成）→义务对照表→gate 实现（每块后自测全绿）→dev 验证（最小回放+controls-preflight+lifecycle 烟测+完整 L2 dry-run）→WIP2（owner 逐路径批准；暂存 blob==dev 验证记录的 gate SHA；随后手工核 R1–R6）→正式 prepare+候选 controls（与 WIP2 之间原子段，无任何 pinned 编辑）→E5（按第 6 条重算空间线；lifecycle 一次+双 seed L2 一次）。
9. **风险与边界**：不预授权第三 WIP（须新裁决沿本模板）；WIP2 后发现 gate 缺陷→停改回裁决；dry-run 非多次验收（development 种类恒 false）；mutant 构建拆分不得使 E3 回退；须改 driver/profile 才能做 lifecycle→停提新 OQ 不扩集；空间无法释放→停、owner 弃权则按 (b) 记 INCOMPLETE 入台账。

### 3.8 已知坑对设计的落点（签署前核对清单）

①本计划入 manifest pin 后 candidate prepare 一字不可改；②构建从空 `/private/tmp` cwd+sandbox-exec deny network；③pinned 1.96.0 binaries，禁 rustup 自动安装；④gate 先最小真实输入再全量（`--case-id`）；⑤L2 窗口内不编辑任何 pinned 输入（进度写计划外私有记录）；⑥消费 `b2_build_profile.json` 前先核实际冻结行 schema（`required_proof_ids` KeyError 教训）；⑦目录层 TOCTOU，文件层 O_EXCL 为准；⑧旧资格链不复活。〔探针实测〕

## §4 逐文件影响

以下均为**未来 W 落点**，本次不写任何文件。

| 文件（新增*/修改Δ/只读） | 变化与角色 | 依赖 |
|---|---|---|
| *`v25/rust/crates/pump/src/line_json.rs` | v1/v2 分离 frame/parser/classifier + interpret_attempt（§3.2） | canonical.rs、tool_results.rs、types.rs |
| *`v25/rust/crates/pump/src/process_io.rs` | 有限进程：预检/run_once/ProcessCompletion/整组 kill/reap（§3.3） | types.rs、tokio(process)、rustix(process)——零新增依赖 |
| Δ`v25/rust/crates/pump/src/lib.rs` | 增两行模块声明，窄导出 | 上两者 |
| *`v25/rust/crates/pump/tests/b2_contract_driver.rs` | integration driver：ignored `b2_contract_stream`，env `V25_B2_REQUEST_FILE/RESPONSE_FILE`，按 op 进两模块（仿 `b1_contract_driver.rs`） | 两模块、gate-fake |
| *`v25/rust/crates/pump/tests/b2_native.rs` | native 具名测试（选择器入 profile；覆盖 WIRE/PROCESS 族中可 libtest 化的单元面） | 两模块 |
| *`v25/tests/test_b2_contract.py` | B2 单文件 gate（§3.4 四 phase、manifest 生成/校验、PIN_LOG、fake-child 自测、L2 四次身份快照、receipt 封印） | common.py、m1_a1_identity.py、m1_b1_contracts.py（strict_json/typed_equal 语义）、m1_b2_reference.py |
| *`v25/harness/m1_b2_reference.py` | B2 Python 参照子进程：import v24/host 真实闭包（line_json.py/process_io.py 及 E1 实测 import 闭包），wire 原方法产出（仿 m1_b1_reference.py） | v24/host 闭包、common.py |
| *`v25/gate/b2_identity_manifest.json` | B2 身份载体（§3.1；include/exclude 完备性、private_inputs、toolchain、source_control、roles/budgets/l2 策略） | 由 gate prepare 生成 |
| *`v25/gate/b2_build_profile.json` | B2 精确成员表：46 case 的 source pointer/角色/族归属/负控子 ID、native 选择器、mutant 锚点、fixture 身份、legacy profile | 冻结自 v5 三文件+11-11 rebase 对账 |
| Δ`v25/README.md`；Δconformance matrix；Δdeviation ledger；Δ总计划 §6 Result | B2 收尾日期化追加（真实结论/预算/receipt/退役树关系=无退役面/SQL=N/A） | E5 receipt 后 |
| 只读：`v25/tests/test_b1_contract.py`、`v25/gate/b1_identity_manifest.json`、B1 四提交与 receipt、`m1_b1_catalog/reference/contracts.py`、`common.py`、`m1_a1_identity.py`、`m1_build.py`、v5/v6 全部向量、v24/**、三份 M1-P0 保护例外与 `source_manifest_m1.json`、47 已退役路径（不恢复）、全部未跟踪工件 | 一律不动 | — |

## §5 风险与回退

| 风险 | 预防与退出条件 |
|---|---|
| 祖先 Cargo 配置把 crates.io 换 rsproxy（B1 实测坑） | 构建/驱动一律从空 `/private/tmp` cwd 启动+sandbox-exec deny network；probe-01 即因此失败，保留其教训 |
| rustup shim 自动安装非 pin 工具链 | 一律绝对路径 pinned 1.96.0 binaries；B1 曾发生一次 nightly 偏差已入台账，B2 复验 |
| L2 窗口内编辑 pinned 输入（B1 第②次 L2 失败根因） | 实施代码先以 WIP-preservation commit 落树再候选冻结；L2 窗口内任何 pinned 输入零编辑，进度写私有记录 |
| gate JSON 行 schema 不匹配（B1 第③次 L2 失败根因） | 消费 `b2_build_profile.json` 前先核实际冻结行 schema；fake-child 自测含 schema/cache/pin 漂移族 |
| blocked spawn（创建阶段不受限） | E1 固定 API 探针（kernel `:401`）先行；无法证明停在 `BLOCKED_B2_SPAWN_BOUND`，不在线加依赖、不延期给 C2 |
| 后代持 pipe 检测的 OS 边界 | 只断言直接 child reap+组级 kill+双 EOF 事实，不宣称 wait 非直属后代；`CleanupUnverified` fail-closed |
| Rust/Python oracle 语义分歧 | wire 路径全量双路字节对照；分歧停在 `B2-LEGACY-PROFILE` 具名修约，不放宽任一端 |
| scope creep 进 B3（languages 六语言真实链） | B2 只拥有 wire/process 与 PROCESS-* 断言的可 libtest 面；六语言生命周期/launcher/attestation 归 B3；G 收口时 commands_m1 目标落差另议 |
| Oracle 后端不可用（当轮实测，已恢复） | 第一轮裁决已在恢复后完成（§3.7.1）；后续轮次若再不可用，如实挂起不冒称完成；owner 亦可直接具名裁决替代，入台账 |
| 退役面误依赖 | gate fail-closed：闭包出现 retired 路径即 FAIL；若确需恢复按 OQ④ 具名回退 |

无生产 DB/SQL/journal/产品配置迁移。若 B2 无法形成可审计 PASS，停在 B2 UNVERIFIED／M1 INCOMPLETE，不回旧合同、不删证据、不 force。

## §6 实施顺序、验证命令与 Result

### 6.1 实施顺序（E-index；每步完成即向 owner 报实际耗时/磁盘/evidence，与 §3.6 预算核对）

| 项 | Goal | Done when（可证伪） | Key files | Deps | Size |
|---|---|---|---|---|---|
| **E0 授权、裁决与分支** | 以具名授权启动 B2 | OQ①–⑦ 裁决落地并修订冻结本计划（第一轮已裁，7/7 采纳+补强）；OQ⑥ 各 Git 动作 owner 批准清单；新分支创建（推荐 `v25/m1-b2-2026-11-25` 自 `e2dd713c`）；2.1/2.4【未知】项复核完毕；（可选前置，owner 单独授权、不改仓库）创建边 go/no-go 探针先行——`/private/tmp` 一次性 cargo 项目、A2 cache 私有副本或前后 `m1_build.cache_inventory` 相等核验（授权文写明择一）、须先确认注入测的是将来 `process_io` 实际创建路径（`pre_exec` 可能令 std 离开 posix_spawn 快路径）；结果＝go/no-go 信号与 E1 输入，非 B2 PASS 证据，no-go 停 `BLOCKED_B2_SPAWN_BOUND` | 本计划、裁决记录、S/D | 无 | 小 |
| **E1 生产模块、探针与最小真实输入** | line_json.rs/process_io.rs 落地并端到端可跑 | 固定 API 最小编译/本地运行探针（process_group/rustix/reap/后代持 pipe）+**生产创建边阻塞注入**（D 内停止/清理有界/无迟到 exec）通过；**开发用 `--phase prepare` 产出 build-record 供 E2/E3 迭代**（与 E4 正式候选记录分账）；两模块+driver+reference 编译通过；11-11 私稿逐方法 rebase 对账表完成；`--case-id` 最小真实输入回放通过 | line_json.rs、process_io.rs、b2_contract_driver.rs、m1_b2_reference.py、test_b2_contract.py(骨架) | E0 | 中 |
| **E2 全量 L1 回放** | 46 case 双路对照全绿 | v1 23+v2 19 回放 typed 全等；process 4 行真实 OS 见证按合同断言；L1 `<600s`、scratch `<2GiB` 实测达标 | gate、v5 wire 三向量、profile | E1 | 中 |
| **E3 负控、native、mutant（开发候选上）** | 证伪判别力 | 五族负控+正控全按约拒绝/通过（含 stderr 边界与 abnormal_exit 分类）；native 具名全绿；三 mutant 语义检出（基准先过+mutant 上仍过的正控）；fake-child harness 自测全绿（含 B2 专属族） | gate、b2_native.rs、profile、scratch fixtures | E2 | 中 |
| **E4 正式候选冻结** | 最终候选身份闭合 | 实施代码 WIP-preservation commit 落树；**正式 `prepare`**（候选 manifest+build record，与 E1 开发记录分账）；完备性/闭包/cache/lock/toolchain 校验通过；`b2_actual_pin_closure_drift` 为零；最终候选必要 controls 复核 | manifest、build-record、`m1_build.py`(cache 核验语义) | E3 | 小 |
| **E5 候选绑定 lifecycle 与双 seed L2** | 签发唯一 receipt | **最终候选上** `controls --scope lifecycle` 一次封 `lifecycle-receipt.json`（manifest/build/driver/fixture 身份与候选全等）；`--phase l2 --seeds 0,25` 全绿（lifecycle receipt 路径+SHA 入四次身份快照）；L2 合计 `≤1,800s`、evidence `≤512MiB`；单行 receipt 读回一致、`b2_acceptance=true` | gate、manifest、driver、lifecycle-receipt | E4 | 一次有界 L2 |
| **E6 收尾与 closeout** | 交付唯一本地完成提交 | README/matrix/ledger/Result 日期化追加（SQL=N/A）；**提交前**逐 include 路径核工作区字节↔暂存 blob；**提交后**核 index/工作区↔新 HEAD blob（新增文件仅提交后可核 HEAD，M-04 修正）；逐路径 add+commit；push 届时单独授权；M1 仍 INCOMPLETE | 四份收尾工件、AGENTS | E5 | 小 |

顺序失败即停该步；L2 失败不自动重试，具名根因+有界修订+新候选+原授权才开下一次冻结活动。

### 6.2 验证命令（拟实现接口／未运行；W 根执行；`<fresh-id>` 占位不复用现有目录）

```bash
# 现场核对（只读）
git status --porcelain=v1 --untracked-files=all
git rev-parse HEAD^{tree}
git diff --cached --exit-code

# 构建基准 driver：真正空 0700 /private/tmp cwd + 绝对 manifest + 显式 env 闭包 + sandbox-exec deny network
# （沿 B1 :1083-1094 env 先例；完整 argv 由 E0/E1 冻结，此处示意结构）
(cd /private/tmp/<fresh-empty-0700-cwd> && env -i \
  HOME=<fresh-private-home> XDG_CONFIG_HOME=<fresh-private> XDG_CACHE_HOME=<fresh-private> \
  CARGO_HOME=<approved-a2-cargo-home> CARGO_TARGET_DIR=<fresh-private-target> \
  CARGO_BUILD_JOBS=1 CARGO_NET_OFFLINE=true PATH=<pinned-1.96.0-toolchain-bin> \
  <sandbox-exec> deny network <cargo> test --manifest-path <abs>/v25/rust/Cargo.toml -p pg-agent-pump \
  --test b2_contract_driver --no-run --no-default-features --features gate-fake \
  --locked --offline)

# gate 四 phase
uv run python v25/tests/test_b2_contract.py --phase prepare \
  --evidence-dir prompt-exports/v25-b2-<fresh-prepare-id>
uv run python v25/tests/test_b2_contract.py --phase replay --seed 0 \
  --build-record prompt-exports/v25-b2-<fresh-prepare-id>/build-record.json \
  --evidence-dir prompt-exports/v25-b2-<fresh-replay-id>
uv run python v25/tests/test_b2_contract.py --phase controls --scope preflight \
  --build-record <verified-build-record> \
  --evidence-dir prompt-exports/v25-b2-<fresh-controls-id>
uv run python v25/tests/test_b2_contract.py --phase controls --scope lifecycle \
  --build-record <verified-build-record> \
  --evidence-dir prompt-exports/v25-b2-<fresh-lifecycle-id>
uv run python v25/tests/test_b2_contract.py --phase l2 --seeds 0,25 \
  --build-record <verified-build-record> \
  --lifecycle-receipt prompt-exports/v25-b2-<fresh-lifecycle-id>/lifecycle-receipt.json \
  --evidence-dir prompt-exports/v25-b2-<fresh-l2-id>

# closeout 前后身份核验（新增文件提交前不在 HEAD，不能预核 HEAD blob）
# 提交前：工作区字节 ↔ 暂存 blob（逐 include 路径）
git cat-file blob :<identity-path> | shasum -a 256
# 提交后：index/工作区 ↔ 新 HEAD blob（含新增文件）
git cat-file blob HEAD:<identity-path> | shasum -a 256
git diff --exit-code <B1 冻结基线 e2dd713c> -- v25/tests/test_b1_contract.py v25/gate/b1_identity_manifest.json
```

**最终人工核证**：本计划冻结字节先于 candidate prepare；退役零恢复且 gate 无 import 指向 retired 路径；**两 seed 各有完整 L2 成员见证，且共同引用同一候选的一次 lifecycle receipt（身份全等，B-01 修正）**；四次身份快照相等（含 lifecycle receipt 绑定）；预算实测达标；receipt 无秘密、单行读回；保护件（三份 M1-P0 例外、比较器、v5/v6、v24 冻结面）全数不动；无 PG/真实 provider 是有意阶段边界。

### 6.3 Result（当前）

| 项 | 状态 |
|---|---|
| 本次交付 | **仅计划文档**（协调者亲笔成文；Oracle 生成面失败溯源见 §1）。未运行任何 gate、无 Git 写入。 |
| OQ①–⑦ | **第一轮已裁**（2026-11-25，单路按 owner 当前 Oracle 配置）：7/7 采纳+补强，OQ⑥ 修正自指缺陷；无分歧项故按 B1 协议不开第二轮；双路确认轮 owner 如要求另行触发。裁决已融入正文（§3.7/§3.7.1）。 |
| B2 | NOT_RUN；line_json.rs/process_io.rs/gate/manifest 均 `not_run`。 |
| 历史/上游 | B1_PASS_NEW_CONTRACT 保持；FULL1 FAILED 与 11/23 INCOMPLETE 保留；M0 COMPLETE、A1–A4 PASS 冻结引用；**M1 INCOMPLETE**。 |
| SQL | 无新增 SQL；收尾记 **N/A**（v25 无 SQL 机制，实测确认）。 |
| PG/provider | 不启动 PG、不调用真实 provider（有意阶段边界）；L3 仅 D §8 指定的一次本地真子进程生命周期。 |

参考索引：S、D、B1 收尾计划（`docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md`）、总计划+11-25 补充、设计稿、M1 kernel 计划、11-11 三份检查点 review 与私有草稿/prep 归档、B1 唯一 receipt。历史合同谱系文档用于追溯，不代替 B2 实际运行证据。Oracle 半途草稿 provenance：`prompt-exports/oracle-plan-2026-11-25-211244-v25-m1-b2-docs-plans-c1a2.md`（Failed-partial lane，仅作参照）。

## 执行进度（orchestrator，2026-11-26）

- [x] **E0**：owner 授权按计划执行（2026-11-26）。W 复核通过（HEAD=e2dd713c、旧分支 v25/m1-b1-closeout-2026-11-15）；新分支 `v25/m1-b2-2026-11-25` 自 e2dd713c 创建并切换（工作树零变化）；pre-E0 冻结快照：计划=839b94b3…、critique=53719a28…、Cargo.lock=4fb7b146…；卷 free 8.0GiB。
- [x] **E1**：创建边探针 **GO**（三真实场景：pre_exec 停滞 D≈602ms 整组 KILL/603ms 返回/零迟到 exec；constructor 停滞按 D 收尾；后代持 pipe 整组/reap/双 EOF/group_gone；OwnedFd 哨兵 EBADF；std 无 pre_exec=posix_spawn flags=6 未启 CLOEXEC_DEFAULT→生产路径 OwnedFd+pre_exec+setpgid+raw-pipe PID 登记+spawn_blocking 监督；A2 cache 前后 inventory 相等核验）——证据 `prompt-exports/v25-b2-e1-spawn-creation-0a9f5f54-bc9e-4c32-a2a7-be6df0b43c0d/probe-receipt.json` SHA 2d121dcf…；新文件七件（line_json.rs 22.7KB/process_io.rs 39.5KB/b2_contract_driver.rs 17.5KB/m1_b2_reference.py 9.0KB/test_b2_contract.py 63.1KB/b2_build_profile.json 179KB/dev b2_identity_manifest.json 62KB）+lib.rs +2 行模块声明；rebase 对账 13 条+UNBOUND 10 项逐项处置+163 历史合成 case 标 historical_only+46 顶层/64 nested/107 执行成员分账+九个 wire.v2.* 角色经 v24 oracle 实跑匹配+v1 reservation 绑 v24/b0/golden_cases.py:FIXED_RESERVATION+v24 闭包五件实测（rebase-reconciliation.json @ v25-b2-e1-dev-prepare-20261126-11）；dev build-record 36ed2453…（exit 0/26.42s/证据 5.1MB）；最小回放 3558b825…（exit 0/0.84s/3 case 双路 typed 全等）；生产 run_once smoke exit 0（非 L3）；Cargo.lock 未变 4fb7b146…；无 Git 写入；free 6.8GiB。
- [x] **E2**：全量 L1 107/107 双路 typed 全等（99 wire 双路 + 8 process 真实 OS 见证含 nested 四 outcomes：timeout/stdout_limit/stderr_limit 16,385B/abnormal_exit（exit 17 合法帧双路 classify 均 abnormal_exit）；五 zero-spawn preflight 符合原 expected；65536 正控经 v24 _frames/_success_frame 验证合法帧；65537 超限 fixture 阻塞至整组 SIGKILL；stdin.not_read EPIPE；timeout_descendant_pipe 1,000ms deadline+双侧独立 ESRCH 残留检查）——获协调者授权后以新 E2 dev prepare 为锚（build-record 56d31841…，exit 0/27.02s，替代 E1 build-record 11 作执行锚点，后者保留为 E1 历史）；新增 tracked 生成器 v25/tests/fixtures/b2_process_fixture_generator.py（7,893B，入 manifest include）；全量 receipt 150daf6a…（exit 0/回放 6.43s<600s/scratch 峰值 3.2MB<2GiB）；Oracle review 补强已落实（process 绑定原 expected、双侧残留检查、O_EXCL readiness+实测 descendant_pgid、limit fixture 阻塞至组 kill）；无 Git 写入；Cargo.lock 未变 4fb7b146…；free 6.5GiB。
- [x] **E3**：开发候选上全绿（Opus 会话在 preflight-23 全绿后落实自身 review 补强时因 provider 配额耗尽中断；engineer 续完——静态评估发现 #24 已自修、#25 只差一个多余括号，另拦截潜伏回归 signal 帧键序非 canonical）：最终 preflight-26（receipt b73f60a6…，exit 0/119.28s）counts 全中＝24 fake-child 自测/5 族负控/3 mutant×6 检出/12 native；五项补强全部落地零回退（reference 负控钉因复用生产 run_reference、signal=15 帧逐字节==v24 canonical、fake 名称集合恰 24、residual_killed 检测+拒绝、五族按实际执行 ID 对账）；mutant 锚点前后文本与次数=1 已冻结入 profile；mutant target 三枚全部回收；B1 冻结件对 e2dd713c 零差异；Cargo.lock 未变 4fb7b146…；无 Git 写入；free 5.5GiB。E1–E3 全部在 Opus 配额中断后由 Sonnet 续完，无双重并发写。
- [x] **E4**：WIP-preservation commit `217088ad6ed78c623fbc99440537295fad7e6b37`（恰一个、父=BASE、9 文件/+10,433 行，逐路径批准集，排除 manifest/计划/证据）；正式 prepare（build-record dd213e46…，exit 0/29.0s；候选 manifest db260a83…；source_control 四校验全过：HEAD^==BASE、HEAD==manifest 记录、diff BASE..HEAD 恰等于批准集、index 空；完备性 287 行、闭包双审计净、pin_closure_drift=0、identity before==after、S/D 签署 blob 取签）；候选 controls 复核全绿（3a851970…，exit 0/119.4s，counts 全中）。登记一处词表瑕疵：build-record format/layer 为冻结 gate 词汇（-dev/E2_DEVELOPMENT），以 source_control.head=217088a 区分正式候选——E6 入台账。
- [x] **E5 首次执行（停止）**：`controls --scope lifecycle` 被冻结字节拒绝（b2_lifecycle_not_enabled_in_preflight，gate :2305）；`--phase l2` 为 E1 期 stub（b2_l2_not_enabled_e1，:2403）；manifest 冻结含 no_lifecycle=True/l2.enabled_in_E1=False。具名根因：**lifecycle 生产者与 L2 编排从未实现**（消费端 validate_lifecycle_receipt_binding 在、生产端缺位）；E4 验收未核对 E5 入口属漏项（如实登记，E6 入台账）。按裁决入 §3.7.2。
- [ ] **E4b/E5（按 §3.7.2 裁决重执行）**：gate 补齐（WIP2）→ dev 验证 → 新候选 → E5；WIP2 与空间清理待 owner 逐项批准。
