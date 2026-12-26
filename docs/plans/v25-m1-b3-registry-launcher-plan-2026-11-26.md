# v25 M1 B3 `registry/launcher` 实施与验收计划（2026-11-26）

**状态：TECHNICAL_DECISIONS_FINAL（2026-11-26 Oracle 单路静态裁决）/ NOT_AUTHORIZED / NOT_IMPLEMENTED。** 本文件是 B3 的开发执行计划定稿；它不是开工授权、不是 B3 PASS、不是任何 gate/编译/测试已运行的证据。技术路线已由 Oracle 单路静态裁决收敛；实施前仍必须由 owner 明确签署本计划及第 10 章列出的非技术性授权前置条件。

## 0. 边界、来源与保真规则

- 工作区：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；分支 `v25/m1-b2-2026-11-25`；HEAD `77fe5541a92bd527653f33e54797782c0da184b3`（B2 closeout）；无 upstream。当前 tracked 工作树干净；未跟踪文件计数为 1324（以规划时只读 `git status --porcelain --untracked-files=all | wc -l` 为准），主要在 `prompt-exports-archives`。
- B2 的机读状态以 `prompt-exports/v25-b2-e5-l2-20261126-01/receipt.json` 为准：SHA-256 `f31ca3be959dd47562e0150a0c7b729079f9978804215b761ae50c9a1765635a`，`b2_acceptance=true`、exit 0、243.2s、seeds `[0,25]`。B2 计划正文进度节已过时，不作为状态源。M1 仍 INCOMPLETE。
- B3 当前产品基线：`v25/rust/crates/backend-launcher/src/main.rs` 仍是 exit-2 skeleton；`pump` 无批准 registry/approval/declaration/preflight/attestation 产品模块；六语言 fixture/recipes 在树但尚无 argv/launcher/attestation 配方。
- 11-11 私有草稿和 candidate-v2 只能作未验证设计输入与 rebase provenance。它们的状态仍是 `NOT_GRANTED / UNCOMPILED_UNVERIFIED`，三 native driver 是 exit-2 骨架，24 项 native tests 与 2 项 compile-fail 均未运行。候选运行期不得读取 `prompt-exports/v25-m1-b3-source-draft-*`。
- 本计划禁止：改 B1/B2 gate、manifest、receipt 与退役路径；改 v5/v6 原向量、v24/**、PGNUM 字节；把 B2 PASS 当 B3 授权；把私稿当已编译产品；实施 launcher 成功路径 stderr 标记；偏离本计划冻结的 hash-pinned private toolchain input 引入 esbuild；未经 owner 批准进行预算修订、WIP 路径、closeout commit 或 push；任何 PG18 触点均不在 B3 范围内。
- Oracle provenance：初稿 `untitled-chat-526B42`，临时 export `prompt-exports/oracle-plan-2026-11-26-162803-untitled-chat-526b42-ec5a.md`；第二轮静态 review `untitled-chat-7E8D60`（2026-11-26）已并入正文；最终技术裁决同 chat 2026-11-26 单路 plan 轮次已并入正文，export `prompt-exports/oracle-plan-2026-11-26-200304-untitled-chat-7e8d60-1bd5.md`。本轮为单路静态裁决，不声称双路确认；最终执行一致性复核 export `prompt-exports/oracle-review-2026-11-26-201717-untitled-chat-7e8d60-0b9d.md`；该复核对象 SHA-256 为 `2158a5f529f2396c14eb7dd8b5b350b77e5389bb500a698276e8342f40767f97`，结论为 `EXECUTABLE_PLAN`，其 6 条 Medium/Low 建议已并入本文件。所有临时 export 均为私有证据，不作为永久证据；删除只能列入 G9 的逐路径批准，默认保留。

## 1. 已核实关键事实（实施期冻结入口）

1. B2 gate 机制可借鉴但不可依赖 import：五个入口为 `prepare`、`replay`、`controls --scope preflight`、`controls --scope lifecycle`、`l2`；L2 固定双 seed `0,25`，必须提供 lifecycle receipt，四次身份快照完全相等。B2 实际源控链是 BASE `e2dd713c` 后四 WIP 加 closeout，不是旧计划文本的两 WIP。
2. 六语言事实：Python/JS/TS 为 script，Go/Rust/Swift 为 executable；TS 当前 builder 记录为 `esbuild-0.28.2` 且 `type_check=not_performed`；Go `cgo=false/proxy=off/sumdb=off/toolchain_download=local`；Rust pinned `1.96.0`；Swift `sdk_identity_required=true`。当前 worktree 内没有 esbuild 副本，`tsc`/`ts-node` 不在 PATH。
3. Rust 工具链：pinned Rust 1.96.0 可用且 cargo/rustc SHA 与 A2 build identity 相符；A2 cargo cache 298MiB 级、125 个 crate archive SHA 全匹配，但尚未做网络拒绝实测。`--offline` 本身不是拒网证明。
4. `pg_numeric.json`：size `111715893`、SHA-256 `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3`，B1/B2 manifest 双 pin。它超过 GitHub 100MB；push/LFS/镜像/缓推处置与 B3 解耦，必须由 owner 另行裁示。
5. 预算单位已由 owner 记录 `d5374c99` 定为二进制：L0 `<10s/族、<100MiB`；L1 `<600s、<2GiB`；L2 双 seed 合计 `≤1800s、evidence≤512MiB`；L3 `≤3600s、fixture RSS≤1GiB`；启动前 free `<4GiB` 直接拒绝。不得复活 D §12 的旧待决字面。
6. 当前 pump 可复用积木只包括 canonical exact PG/J、`RawJsonbSnapshot`、`process_io::run_once`、`clock::LeaseObservation`、`db::HostDb/DbResponse` 与 line-json v2；通用 SHA helper 不公开，J codec 存在 `canonical::CompactValue` 与 `schema::Value` 两套，`LeaseObservation` 生产构造封闭，`run_once` 不做批准/preflight。这些是实施接缝，不是既有批准能力。

---

## 1A. 有界反方审查与第二轮 Oracle 审查后的修正记录

审查记录：`docs/reviews/v25-m1-b3-registry-launcher-plan-critique-2026-11-26.md`；第二轮 Oracle 静态 review：`untitled-chat-7E8D60`（2026-11-26）。以下修正已经并入正文，本节只作变更说明，不再充当“优先于正文”的补丁。若正文仍有冲突，视为计划缺陷，停止受影响切片并修正，不由实施者自由裁量。

1. **PG/Rust+PG 范围不得“partial 却 PASS”。** 终裁为 B3 不启 PG；`LANG-LIFECYCLE` 的 Rust+PG 部分记 `not_in_b3_scope`。该范围切片并入 G1(b) 签署包；签署缺失，或 S0 发现 kernel 原文要求 B3 含 PG，则停在 `BLOCKED_B3_SCOPE`，不得签发 `b3_acceptance=true`。
2. **same-PID exec 主见证必须是 OS 级 pre-exec/post-exec image/executable identity 合取。** stderr 标记终裁禁止，不算 W 见证；backend 可伪造该行，且它会污染 stderr 包络。若 S1 证明非特权 pre/post witness 不可用，EXEC-LAUNCHER 停止为 `BLOCKED_B3_EXEC_WITNESS`，不接受替代 witness，也不能退化为“仅 pid+argv+stderr”。
3. **esbuild 载体终裁为 hash-pinned private toolchain input。** 不采用 tracked vendored binary，也不采用外部 toolchain scan。必须记录路径、权限、provenance、独立信任根、拷贝后 SHA、guard 下执行方式、清理/保留策略和重建步骤；拷贝后 SHA 自身不是信任根。
4. **B2 机械子集复制必须先在 S0 产出复制/重写对照表。** manifest、PIN_LOG、私有写、run_command、四快照、fake-child、receipt 读回、source-control R1–R9 逐项标“复制/修改/不复制”及理由；表进入 `private_inputs`，钉死复制来源 blob，所有修改进 deviation ledger。
5. **compile-fail 固定 pinned rustc 1.96.0、crate type/edition/imports/feature 与结构化诊断类别。** 用 `rustc --error-format=json` 的 `code` 字段比对，不依赖完整 stderr 文本；fixture 精确集合冻结进 profile。
6. **S1 的 PGNUM 成本实测是 hard go/no-go。** 未完成测量不得进入候选冻结，且测量本身不是 PASS 证据；S1 必须输出单遍耗时、L1 总耗时、L2 外推值、scratch 与 RSS。
7. **`MAX_WIP=2` 是停止策略，不是合同事实。** WIP2 不够即停在 INCOMPLETE、保留证据并重规划，不得为遵守上限合并多语义改动；rebase 对照必须细到逐方法/逐类型假设。
8. **Oracle 最终裁决已经并入正文。** 2026-11-26 单路静态裁决的 20 项终裁见 §O0A；Q3/Q6/Q7/Q8 不再等待第二轮双路确认，而是绑定 S0/S1 可证伪探针与停止码。

# Oracle 裁决与实施主体

## O0. 结论

1. B3 独立成阶段，新建 `v25/tests/test_b3_contract.py`、`v25/gate/b3_identity_manifest.json`、`v25/gate/b3_build_profile.json`。B1/B2 的 gate、manifest、receipt 字节一律不动。
2. B2 PASS（receipt `f31ca3be…`，HEAD `77fe554`）只说明依赖满足，不构成 B3 授权，授权须 owner 签署本计划。11-11 candidate-v2 保持 NOT_GRANTED/UNCOMPILED_UNVERIFIED，只作逐方法 rebase 的对账来源，候选运行期零读取。
3. PGNUM 全量属 B3 必跑，D §8 B3 行未列出不构成免除。回放成本未测，放不进预算时只能走 owner 具名预算修订，不得缩集。
4. B3 不启动 PG18。live reader 读回（I）与 LANG-LIFECYCLE 中 Rust+PG 部分均记 `not_in_b3_scope`，并在 receipt 的 `scope_exclusions` 闭集字段中登记移交 C2/G。该范围切片终裁确定，并入 G1(b) 签署包；签署缺失或 S0 发现 kernel 原文冲突则停在 `BLOCKED_B3_SCOPE`，不得签发 `b3_acceptance=true`。
5. B3 的 compile-fail 只覆盖 B3 新增类型，PERMIT/BUSY/FEATURE 归 C5。
6. WIP 链上限 2，WIP1 之前五个 gate 入口必须全部在 development 种类下跑通。
7. launcher same-PID exec 见证以 OS 级 pre-exec/post-exec image/executable identity 为主，必须能区分“经 launcher exec”与“直接 spawn artifact”；stderr 标记终裁禁止，不存在 W4，也不接受替代 OS witness。
8. push 与 `pg_numeric.json` 的处置同 B3 解耦。B3 不含 push，不改该文件字节。

置信度：Q1、Q2、Q4、Q5、Q9 高；Q3、Q6、Q7 中高；Q8 中。Q3/Q6/Q7/Q8 已按 2026-11-26 Oracle 单路静态裁决收敛为确定技术路线，并绑定 S0/S1 可证伪探针与停止码；本计划不声称第二轮双路确认已完成。

## O0A. Oracle 最终技术裁决总表（2026-11-26）

本节是实施者执行的权威技术路由。停止码均为 gate/实施期 exit 2 语义；授权类停止发生在 gate 运行之前，不产生 receipt。本节不代替 owner 的非技术性授权，只消除技术路线歧义。

| # | 项 | 终裁 | 实施者执行 | 停止码 |
|---|---|---|---|---|
| 1 | G1 签署与 MAX_WIP | 签署包是唯一授权入口，含五条显式条款：(a) 计划 SHA 与 `MAX_WIP=2`；(b) Rust+PG 与 live reader 读回（I）不在 B3；(c) compile-fail 读法与两项 fixture；(d) attestation 新 schema 偏差；(e) Q3/Q6/Q7/Q8 为单路静态裁决，由 S1 探针证伪 | 无签署记录不做任何实施动作，包括 S0；签署记录写入 `b3_authorization` | `NOT_AUTHORIZED` |
| 2 | Rust+PG 范围 | `not_in_b3_scope`，不新增 PG18 触点；B3 只证明六语言孤立目录子范围 | receipt `scope_exclusions` 恰含两项（LANG-LIFECYCLE/rust_pg，PGNUM/i_live_reader_readback），移交 C2/G；G 阶段不得据 B3 把 `M1-LANGUAGES` 映射为整体通过 | `BLOCKED_B3_SCOPE` |
| 3 | compile-fail 与 attestation schema | 采用两项 fixture；新建 `artifact_attestation_m1.schema.json`，M0 schema 字节不动；真值路径不含 `planned_M1` 分支，M0 schema 不被任何 B3 验证器加载 | gate 增静态加运行期审计；偏差只登记 ledger，不改 kernel 与 D 文件 | `BLOCKED_B3_SCOPE` |
| 4 | Q3/Q6/Q7/Q8 | 不声称双路确认；中档裁决均已转成可证伪探针 | S1 探针推翻某项裁决即停在该项停止码，不自行改路线 | 各项自带 |
| 5 | 分支 | 分支名 `v25/m1-b3-2026-11-26`，自 `77fe5541…`；仅在 S6 dev 全量预演通过之后、WIP1 之前创建 | S0–S5 与预演只在当前 worktree 做未暂存改动，不做任何 Git 写 | `BLOCKED_B3_GIT_AUTH` |
| 6 | WIP 路径 | WIP1 清单由本计划冻结；WIP2 预设恰为 `M v25/tests/test_b3_contract.py`，需具名缺陷记录；无 WIP3 | 缺陷若需 WIP2 路径集以外文件，停在 INCOMPLETE，保留证据和未暂存改动，不 amend/reset | `BLOCKED_B3_GIT_AUTH`、`BLOCKED_B3_WIP_BUDGET` |
| 7 | closeout | closeout commit 只含 conformance matrix 与 deviation ledger；`v25/README.md` 在 WIP1 内定稿，prepare 之后一字不改 | 逐路径 `git add`，不用 `-A`，不加 `--no-verify`；提交前 `git status` 复查并排除疑似密钥文件 | `BLOCKED_B3_GIT_AUTH` |
| 8 | push 与 `pg_numeric.json` | B3 不 push，不碰该文件字节；LFS、拆分、压缩均不进入 B3 | B3 新增 tracked 文件逐件小于 50 MiB；S0 只读记录该文件首次入库 commit 与待推送集合 | 无（默认不执行） |
| 9 | 空间与删除 | 默认不删除任何文件；dev 预演 free ≥8 GiB；候选正式执行 free ≥`4 GiB + 预演实测峰值 + 1 GiB`；任何情况 free <4 GiB 拒绝 | S0 记录当前 free；达不到即停，不降 floor | `BLOCKED_B3_SPACE` |
| 10 | esbuild 载体 | hash-pinned private toolchain input | S0 在主检出只读定位匹配 `uname -m` 的 esbuild 0.28.2，拷入私有 0700 工具目录；`trust_root_kind∈{tarball_integrity_recomputed,owner_attested}`，仅后者需 owner 签 SHA | `BLOCKED_B3_TOOLCHAIN_typescript` |
| 11 | stderr 标记 | 成功路径 stderr 标记终裁禁止，不再有 W4 | launcher 仅保留失败路径固定单行分类，只作诊断，不进入任何通过条件 | 无 |
| 12 | W2 exec witness | 取消替代 witness；W2=W2a+W2b，详见 Q8 | S1 探针先证机制可用；不可用则 EXEC-LAUNCHER UNVERIFIED，exit 2，不退化为 W1+W3 | `BLOCKED_B3_EXEC_WITNESS` |
| 13 | 零 spawn 计数 | 计数来源取两路最大值：`process_io` PID 登记（若对 gate 可见）与 gate 对子进程的 `proc_listchildpids` 普查，再合取 fixture 启动标记缺席 | backend 自报不计；需要改 `process_io.rs` 才能取得登记则停止并走清单外路径请求 | `BLOCKED_B3_PATH_REQUEST` |
| 14 | PGNUM 预算 | 不缩集；超限先允许一次不改语义的回放优化，仍超则按 `ceil(1.25×实测/60s)×60s` 仅对超限层提预算修订 | RSS 与 scratch 超限只能改流式回放，不走修订；双 seed 摘要必须相等 | `BLOCKED_B3_BUDGET` |
| 15 | R 格来源 | R 格绑定 tracked `pg_numeric.json` 内已录制的 raw PG token（`recorded_raw_snapshot`）；不新增 PG18 触点 | S0 机械核对 pointer；静态与运行期审计 P→A 路径为零；摘录 kernel §9 原句及行号 | `BLOCKED_B3_READER_PROVENANCE` |
| 16 | TOCTOU 与 env | 文件取内容 SHA 加 `(dev,ino)`；目录只重做 containment；不比祖先 mtime；xattr 与安全标志写入 attestation 限制清单 | env 为 allowlist 加无条件秘密剥离；`V24_WORKSPACE_ROOT` 仅在 S0 找到带行号合同依据时注入，否则 `historical_only` | 无 |
| 17 | compile-fail | `rustc 1.96.0 --crate-type lib --emit=metadata`，edition 取 pump `Cargo.toml`，`--error-format=json`；no_clone 预期 `E0277`，private_construct 预期 `E0451` | 实测不同则以实测值冻结并记 ledger，不放宽为任意错误且不得出现其他 error code；静态审计 `PreparedExecution {` 只在 `preflight.rs` | `BLOCKED_B3_PATH_REQUEST` |
| 18 | Python 与动态库 | Python 取项目 3.12.11 realpath；uv shim 则解析并 pin 真实解释器 SHA 与 `sys.version`；native 动态库用 `otool -L` | `@rpath` 按该 binary 的 `LC_RPATH` 解析；解析后只允许 `/usr/lib/` 与 `/System/Library/` 前缀；`otool` 不存在则三 native 停止 | `BLOCKED_B3_TOOLCHAIN_<lang>` |
| 19 | pump 防回归 | 新增 `PUMP-REGRESSION`：候选树上 pump 既有 Rust 测试在 guard 下以 `cargo test --locked --offline` 全绿，Cargo.lock 不变 | B1/B2 gate 脚本不在 B3 树重跑；身份按各自 commit blob 核对 | `BLOCKED_B3_TOOLCHAIN_rust` |
| 20 | kernel/D 日期化增补 | B3 不修改 kernel 与 D 文件；偏差只登记 ledger：`DEV-B3-SCOPE-RUST-PG`、`DEV-B3-COMPILE-FAIL-SPLIT`、`DEV-B3-ATTESTATION-SCHEMA`、`DEV-B3-RUN-ONCE-VISIBILITY`、`DEV-B3-GIT-WIP-CLOSEOUT`、`DEV-B3-PUSH-DEFER`，条件项 `DEV-B3-ESBUILD-TRUST-ROOT`、`DEV-B3-BUDGET` | 文件增补留给 G 收口阶段 | 无 |

## O1. 九项裁决

### Q1 gate 入口

**裁定（高）**：新建单文件 `test_b3_contract.py`。沿用 B2 的四个 `--phase` 与 5 个 `(phase,scope)` 入口形态，六语言生命周期放在 `controls --scope lifecycle`，由 profile 逐语言驱动。从 B2 gate 复制机械子集：manifest 生成与完备性检查、PIN_LOG、私有目录与 `O_EXCL`、有界 `run_command`、四次身份快照、fake-child 自测框架、单行 receipt 读回。不 import B2 gate，不新建共享模块。S0 必须先产出复制/重写对照表，钉死 `77fe5541…:v25/tests/test_b2_contract.py` 的 blob SHA，逐项标“复制/修改/不复制”及理由，并列入 `private_inputs`。kernel 的 `test_languages.py` 只是族集合名，由本 gate 承担；G 阶段不得仅据 B3 receipt 把 `M1-LANGUAGES` 或 LANG-LIFECYCLE 映射为整体通过，只有在 C2 已提供 Rust+PG 证据时才可闭合该族。B3 receipt 只能证明六语言孤立目录子范围，B3 不另造该文件。

**理由**：B2 gate 是 b2 manifest 中已 pin 的输入，改动会使 B2 receipt 的 gate 引用失效。import 则 B2 缺陷无法在 B3 内修复。复制会连缺陷一起复制，抵消办法是 Q5 的全入口预演。

**证据锚点**：B2 计划 §3.7.1 OQ②；`test_b2_contract.py:3274-3358` handler 表；B2 计划 §2.3（`commands_m1.json` 引用不存在的 `test_languages.py`，属 G 议题）；kernel `:728-741`。

**残余 owner gate**：无。owner 若要求单 gate 多 stage 分发，按 B2 OQ② 回退条款处理，B2 字节仍不动。

### Q2 身份载体

**裁定（高）**：新建 `b3_identity_manifest.json`，结构沿 B2。`v25/` 下全部非 exclude 文件按有序 `(path,size,sha256)` 入 include，未归类即 FAIL。退役清单取自已 pin 的 B1 manifest `retired` 47 项，gate 核其缺席，并做静态加运行期 import/read 双审计。`private_inputs` 至少含：本计划冻结字节、协调者 critique、11-11 source checkpoint、S0 的 B2 复制/重写对照表、B1 receipt（`9b935e45…`）、B2 receipt（`f31ca3be…`）、A2 cache 身份、Q7 的工具链 pin、rebase 对账用的私稿具名文件。v24 oracle 闭包以 `registry.py` 为起点，成员由静态 import 图和独立子进程 `sys.modules` 审计定员，按 commit/tree/blob 加 SHA 绑定。attestation 用新文件 `artifact_attestation_m1.schema.json`，M0 的 `artifact_attestation.schema.json`（含 `planned_M1`）保持原字节。终裁读法为：真值路径不含 `planned_M1` 分支，M0 schema 保留但不被任何 B3 验证器加载；gate 增静态加运行期审计证明 B3 验证器不读 M0 schema。该偏差并入 G1(c)(d) 签署包，只登记 deviation ledger，不改 kernel 与 D 文件。含 WIP 哈希的 `source_control` 只存未跟踪 manifest；`b3_identity_manifest.json` 是否 tracked，按 `git ls-tree 77fe554 -- v25/gate/` 的 B2 先例，由 S0 对照表记录。

**理由**：b1/b2 manifest 是已封存 receipt 的绑定字节，扩展它们等于改动证据。B3 manifest include 覆盖全树，是为了把当前产品字节重新绑定到 B3 候选；同时 PRESERVATION 对 B1/B2 证据冻结面逐项核不变。产品源码如需变化，只能走第 3 章允许改动清单并在新 B3 manifest 中重新 pin，清单外误改即 FAIL。

**证据锚点**：B2 计划 §3.1；kernel `:1066`（attestation schema 与实际 launcher 验证同次切真值，不接受 `planned_M1` 兼容分支）；`b1_identity_manifest.json` 的 `retired` 组。

**残余 owner gate**：v24 闭包的实际成员待 S0 实测，不预设；attestation 新 schema 与 kernel `:1066` 的偏差已并入 G1(c)(d)，不再单列 G13 技术裁决。

### Q3 语料与批准输入来源

**裁定（中高）**：

- 成员表重新冻结在 `b3_build_profile.json`，每个成员带指向树内 v5/v6 向量或新增 tracked fixture 的 source pointer。11-11 的 221 payload 不整取，只作 rebase 对账的 provenance，运行期读取审计必须证明候选 Rust 产品与 driver 子进程对 `prompt-exports/v25-m1-b3-source-draft-*` 零读取；gate 对 `private_inputs` 做 SHA 校验不计入该读取审计。
- 批准输入 A 只来自 profile 冻结的 tracked 来源，实际 pin P 来自语料里录制的 raw PG 快照，不允许 P 回流成 A。
- PGNUM 在 B3 的 L1 与 L2 每个 seed 全量执行：24,672 numeric、32 approval/source、13 negatives、24 格（16 接受、8 拒绝），经产品 registry 的 constructor、`match_pin`、`match_tool` 路径。先重跑 pointer audit。`pg_numeric.json`（SHA `2eeb35b9…`）与四个 B1 Rust 模块已相对私稿漂移，私稿的 77,946 expected hash、1,500 large expected 结论作废。
- S0 增加机械核对：协调者摘录 kernel §9 PGNUM 原句及行号入复核记录；每个 R 格的 raw pin token 必须有指向 tracked `pg_numeric.json` 内 `recorded_raw_snapshot` 的 pointer，A 的 pointer 指向 profile 冻结的 tracked 来源，静态与运行期审计 P→A 路径为零。R 格终裁绑定 tracked `pg_numeric.json` 已录制的 raw PG token，不新增 PG18 触点；live reader 读回已列入 `scope_exclusions`。缺录制 token，或 kernel §9 原句要求同次 live 响应，停在 `BLOCKED_B3_READER_PROVENANCE`。全量回放成本在 S1 用 dev 实测，必须输出单遍耗时、L1 总耗时、L2 外推值、scratch 峰值与 RSS。B2 的 L2 实测 243.2s，这个余量不能外推到 PGNUM。不缩集；若放不进 L1 的 600s 或 L2 合计 1800s，先允许一次不改语义的回放优化（语料只载入一次，不按格起进程）；仍超则按第 4 章公式提 owner 预算修订。RSS 与 scratch 超限只能改流式回放，不走修订。S2 回放引擎一次载入语料，不按格起进程。
- 六语言 fixture 的 descriptor、输出 schema、renderer、page 必须是现有 B1 模块真实接受的装配（SYNTHETIC-MANIFEST），不得绕过 B1 校验过关。seed 只影响执行顺序与临时命名，不影响摘要；双 seed 稳定摘要必须相等。

**理由**：kernel `:1036` 明确 B3 与 A2、A4 分别重放产品 Rust 全 corpus。D §8 的 B3 行是摘要，S 的保留面保留 kernel 的 PGNUM 条款。工具与对账依据走私有 pin，执行读树内字节，沿 B2 先例。

**证据锚点**：kernel `:1036`、§9；UNBOUND 的 `PGNUM-REAL-REPLAY`、`B1-ORIGINAL-CONSTRUCTORS`、`SYNTHETIC-MANIFEST`；scaffold 的 118 件 authority 中 6 件漂移记录；B2 计划 §3.1、§3.5。

**残余 owner gate**：G5 仅在完成一次不改语义的回放优化后仍超预算时条件触发；G6 已转为上述机械规则，不再等待 owner 做路线选择，且本计划不自动启 PG。

### Q4 compile-fail 归属

**裁定（中高）**：B3 的 compile-fail 限定在 B3 新增类型 `PreparedExecution`。精确 fixture 集合冻结为两项：

1. `b3_prepared_execution_no_clone.rs`：尝试 Clone `PreparedExecution` 必须失败。Rust 中 `Copy` 以 `Clone` 为 supertrait，因此无 Clone 即无 Copy；正控使用同 imports、同 feature 的可 Clone 类型成功。
2. `b3_prepared_execution_private_construct.rs`：尝试绕过 `preflight` 直接构造 `PreparedExecution` 必须失败；`PreparedExecution` 字段对 `preflight` 模块外私有，正控只走真实 `preflight`（临时目录加真实 artifact），不使用测试注入构造器或 cfg/feature seam。

两项均用候选构建产物的 rlib 加独立 pinned rustc 1.96.0 检查，不引入新依赖。fixture 落点为 `v25/tests/fixtures/b3_compile_fail/`，该目录位于 cargo `tests/` 自动发现目录之外，避免破坏常规 `cargo test` 编译。编译参数冻结为 `rustc 1.96.0 --crate-type lib --emit=metadata`，edition 取 pump `Cargo.toml` 声明值，诊断比对使用 `rustc --error-format=json` 的结构化 `code` 字段，不要求完整 stderr 文本。no_clone 预期 `E0277`（trait bound 断言），private_construct 预期 `E0451`；S3 在 pinned 1.96.0 上实测后，把错误码、edition、crate type、`--extern`、imports 与 feature 集合冻结进 `b3_build_profile.json`。实测码不同则以实测值冻结并记 ledger，不放宽为“任意错误”，且不得出现其他 error code。另做静态审计：`PreparedExecution {` 结构体字面量只出现在 `preflight.rs`，补足 rlib 外部负控覆盖不到的同 crate 兄弟模块。候选冻结后任何一项变化即新候选。正控与负控必须在同一 feature 集合下运行。PERMIT-NO-CLONE/COPY、BUSY-NO-MODEL/TOOL 和 FEATURE-EXCLUSIVE 归 C5。私稿两项 compile-fail 在 rebase 时核对是否对应上述两项，对应者采用，其余标 `historical_only`。

**理由**：D §8 B3 行含 compile-fail，kernel B3 行（`:1049`）没有而 C5 行（`:1054`）有。最小解法是按被测类型何时存在划分。`ModelPermit`、`Pump<Idle>` 在 pump 树中尚无，现在做只会得到与无关编译错误混淆的假绿。

**证据锚点**：kernel `:745-754`、`:818`、`:1049`、`:1054`；D §8 B3 行；pump `src` 现无 worker/supervisor。

**残余 owner gate**：无单独 G13 技术裁决；D §8 的读法及 `PreparedExecution` compile-fail 精确集合已并入 G1(c)(d) 签署包。确认后按 B2 先例以日期化增补记录，不改 D 原文。

### Q5 WIP 链策略

**裁定（高）**：不开放式预授权。计划内固定 `MAX_WIP=2`。WIP1 路径集由第 3 章“WIP 路径清单（冻结）”预先冻结，owner 只批准或拒绝整张清单；WIP2 路径集预设为恰 `M v25/tests/test_b3_contract.py`。启用 WIP2 须有具名缺陷记录（根因、为何 dev 预演未捕获、新增哪项预演）加 owner 批准。WIP3 不预授权，WIP2 不够即停在 INCOMPLETE：保留私有证据和未暂存改动，不 amend、不 reset、不把多语义改动塞入同一 WIP，提交具名缺陷记录并重规划；该停止码为 `BLOCKED_B3_WIP_BUDGET`。缺陷若需要 WIP2 路径集以外文件，同样停在 INCOMPLETE 并重规划。gate 常量只写 `BASE_COMMIT=77fe5541…`、`MAX_WIP_COMMITS=2` 与各序号路径表，实际 WIP 哈希只记在未跟踪 manifest 的 `source_control`，R2 同时校验两者。

**强制前置**：WIP1 之前五个入口都要在 development 种类下端到端跑通。这包括 lifecycle 烟测和完整 L2 dry-run，并核实 WIP1 的 gate blob 等于 dry-run 时的 gate SHA。义务对照表、stub 审计、入口可达自测在这一步完成。

**理由**：候选冻结之后任何 WIP 都使候选失效，预授权省不掉重冻结，只省一次裁决往返。B2 的实际源控链已是 BASE 后四 WIP 加 closeout，说明“按旧经验可压入两 WIP”不是可靠估计；`MAX_WIP=2` 因此只是止损边界，而不是对复杂度的合同断言。把上限写进初始常量，并把预演前移到 WIP1 之前，收益是尽早暴露 lifecycle/L2 编排缺位，而不是保证两轮足够。

**证据锚点**：B2 计划 §3.7.2 第 1–3、7–9 条（`:164-176`）；scaffold 的 B2 缺陷链记录（四次缺陷事件、两次具名裁决、一次 owner 扫描令）。

**残余 owner gate**：G1 批准 N=2 策略；G8 只批准或拒绝第 3 章冻结的 WIP1 整张清单，WIP2 按需批准。

### Q6 L 层落点与 L3 边界

**裁定（中高）**：

- L0：声明摘要、五字段身份、snapshot 原子性、attestation 纯校验、argv/launcher 形状、preflight 各拒绝类（临时目录）、TS-CONTRACT 静态面。
- L1：PGNUM 全量与批准路径回放、approval 负控、旧 `node` 声明向量。
- L2：L0、L1 全部，加六语言 profile 成员、B3 具名 mutant、ENV-FD、OS-GUARD-L123、EXEC-LAUNCHER 见证。PROCESS-LIMITS/DEADLINE/GROUP 全矩阵属 B2 冻结面，B3 只做经 launcher 的 deadline/group 抽检，script 类与 native 类各一例。
- L3：候选绑定的 lifecycle receipt，内含六语言各一次孤立目录生命周期（prepare、invoke、inspect、release）。不启 PG，不称同 run batch，该 batch 留 M2。设计稿 §3.5.2 的“跑完整向量”在本计划中等同于：该语言 profile 冻结的全部 invoke/inspect 向量都在同一孤立目录生命周期内执行，不只是证明进程能启动。
- lifecycle 的 RSS 对每个 fixture 进程单独取峰值，主法为 `proc_pid_rusage`，回退采样须登记偏差，禁用 `RUSAGE_CHILDREN`。
- OS-GUARD 的 canary 从未受限的父进程启动，三个 native 与 script 的 backend 均在继承的 guard 内运行，记录实际 profile SHA。
- LANG-LIFECYCLE 的 Rust+PG 部分在 B3 记 `not_in_b3_scope`，在矩阵与 receipt 的 `scope_exclusions` 闭集字段登记移交 C2/G。C2 的 L3 只有一次 PG18 生命周期；G 不得在缺少该证据时把 `M1-LANGUAGES` 或 LANG-LIFECYCLE 映射为整体通过。该范围切片已由 Oracle 终裁，并入 G1(b) 签署包；签署缺失或 S0 发现 kernel 原文冲突则 B3 停在 `BLOCKED_B3_SCOPE`，不得签发 `b3_acceptance=true`。

**理由**：kernel B3 Done-when 与 O8 只要求六语言独立生命周期，没有 PG。D 规定 L2 是全语料加全负控，因此 attestation、ENV-FD、OS-GUARD、APPROVAL-BINDING、PGNUM 都在 L2，不降级。

**证据锚点**：D §2、§8；kernel `:728-743`、`:995`；B2 的 `DEV-B2-L3-RSS-SAMPLED` 台账先例。

**残余 owner gate**：无单独 G12 技术裁决；Rust+PG 范围切片与移交安排已并入 G1(b)。本计划不允许 owner 通过临时改裁把 PG18 L3 触点塞入 B3；若 kernel 原文被 S0 证明要求 B3 含 PG，则停止为 `BLOCKED_B3_SCOPE` 并重规划。

### Q7 六语言工具链

**裁定（中高）**：

- esbuild 0.28.2 的载体终裁为 hash-pinned private toolchain input；不采用 tracked vendored binary，也不采用外部 toolchain scan。S0 在主检出只读定位与 `uname -m` 匹配的 `@esbuild/darwin-<arch>`，拷入私有 0700 工具目录，文件 0600；记录来源路径、`(dev,ino)`、权限、拷贝后 SHA、`esbuild --version` 输出必须为 0.28.2、guard 下执行方式、清理/保留策略和重建步骤。信任根 `trust_root_kind∈{tarball_integrity_recomputed,owner_attested}`：优先用原检出内 lockfile integrity 或官方发布校验值重算；只有无法重算、采用 `owner_attested` 时才需要 owner 在 G3 签该 SHA。拷贝后 SHA 只证明副本未变，不是信任根。核对不到信任根时 TS 停在 `BLOCKED_B3_TOOLCHAIN_typescript`，exit 2。TS 流程为 esbuild 构建 `.mjs` 后由 Node 执行，receipt 不得声称类型检查。构建在同一 `sandbox-exec` deny-network guard 内运行；私有目录默认保留，重建步骤写入 build-record。
- Python 运行时取项目 3.12.11 的 realpath 绝对路径和 SHA，S0 先核是否为 uv shim；若是 shim，必须解析并 pin 真实解释器 SHA 与 `sys.version`，裸 `python3`（3.14.6）禁用。JS/TS 用 Node v24.13.1。Go 用 go1.24.5，Rust 用 pinned 1.96.0 `rustc` 直接编译单文件（不经 cargo 与 rustup shim），Swift 用 6.3.2。
- 六语言 artifact 在 `prepare` 构建一次，SHA 入 build-record，seed 间不重建，重建即新候选。
- 构建在 `sandbox-exec` deny network、空 0700 cwd、显式 env 闭包下进行，缓存目录一律私有。拟用的约束包括 Go 的 `GOTOOLCHAIN=local`、`GOPROXY=off` 和 Swift 的私有 module cache。
- 闭包口径：二进制 SHA、编译器与解释器版本输出、依赖清单（要求零外部依赖）、native artifact 的动态库清单。native 动态库用 `otool -L`，`@rpath` 先按该 binary 的 `LC_RPATH` 解析，解析后路径只允许 `/usr/lib/` 与 `/System/Library/` 前缀，其余 FAIL；`otool` 不存在则三个 native 语言停止，不换解析器。不声称 stdlib、libpython 的整体哈希闭包。
- 任一语言离线构建或 guard 下运行能力未证，停在 `BLOCKED_B3_TOOLCHAIN_<lang>`，exit 2。不自动安装、不联网、不以他语言代跑。
- 新增 `PUMP-REGRESSION`：候选树上 pump 既有 Rust 测试在 guard 下以 `cargo test --locked --offline` 全绿，`Cargo.lock` 不变；耗时由 S1 报告，归 L2 且不随 seed 重复，失败停在 `BLOCKED_B3_TOOLCHAIN_rust`。

**理由**：设计稿 §3.5.2 已声明 OS、系统标准库与 runtime 是信任边界，artifact_digest 不覆盖所有动态执行字节。私稿 UNBOUND `SIX-LANGUAGE-CLOSURE` 要求的 stdlib 全闭包超出这个边界，不采纳。

**证据锚点**：设计稿 `:279-283`；kernel `:397`；scaffold 的工具链探针记录；UNBOUND `SIX-LANGUAGE-CLOSURE`。

**残余 owner gate**：G3 仅在信任根无法重算而采用 `owner_attested` 时条件触发；缺签或核对不到信任根时，TS 停在 `BLOCKED_B3_TOOLCHAIN_typescript`。待核项：`otool -L` 是否可用、Swift 与 Go 能否在 guard 下离线构建。

### Q8 launcher 行为与 exec 见证

**裁定（中）**：

1. **分工**：pump 的 preflight 完成批准、路径解析、cwd containment、regular file、runtime/artifact SHA、owner-exec、setuid/setgid 拒绝，失败零 spawn 并归 KnownNotSent。零 spawn 的判据是合取：fixture 启动标记文件缺席，且独立 spawn 计数为 0。计数来源取两路最大值：`process_io` PID 登记（若对 gate 可见）与 gate 对子进程的 `proc_listchildpids` 普查；backend 自报不计入该计数。若必须修改 `process_io.rs` 才能取得登记，停止为 `BLOCKED_B3_PATH_REQUEST`，不自行修改。launcher 只检查恰一个 operand 与绝对路径形态，然后 `execve(artifact, [artifact])`，环境原样透传，无 shell、无 PATH，只用 std，零新增依赖，不依赖 pump 类型。
2. **失败码**：形态错误退出 2，`execve` 失败退出 126，stderr 各写一行固定分类，仅供诊断。pump 对 preflight 之后的任何非 0/3 退出一律按 B2 的 unknown 处理，不据 launcher 退出码改判。理由是 pump 无法区分“launcher 未 exec”与“backend 自己退 126”，且不允许为此新增 fd。成功路径 stderr 标记终裁禁止，不存在 W4。
3. **same-PID exec 见证为合取**：
   - W1：native 在 invoke 结果里自报的 pid 等于 `process_io` 登记的 leader pid。W1 是自报证据，不能单独成立。
   - W2a：gate 用 ctypes `posix_spawn` 加 `POSIX_SPAWN_START_SUSPENDED` 起 `[launcher, artifact]`，argv 取自真实 `spawn_prepared` 的 ProcessSpec 记录。pre 观察要求 `proc_pidpath` 的 realpath 加 `(dev,ino)` 等于已批准 launcher，并记录进程启动时间戳（`PROC_PIDTBSDINFO`）；SIGCONT 后 5 s 内轮询 post 映像，要求同 PID、同启动时间戳，映像等于已批准 artifact，进程组内无 launcher 映像。W2a 不套 `sandbox-exec`（否则 pre 映像是 `sandbox-exec`）；guard 覆盖由 OS-GUARD 行单独负责。
   - W2b：对真实 `spawn_prepared` 子进程做 post 观察，核对 pid 等于 `process_io` 登记的 leader pid、映像等于 artifact、组内无 launcher 映像、`KERN_PROCARGS2` 取得的 argv 等于 `[artifact]`。
   - W3：自报 argv 恰为 `[artifact]`。W3 是自报证据，不能单独成立。
   - 链式论证：preflight 保证 ProcessSpec 的 argv[0] 等于已批准 launcher，B2 冻结面保证 `process_io` 按 ProcessSpec 原样 spawn，W2a 保证该 launcher 真实 exec，W2b 把真实执行路径绑定到同一 artifact。
4. **绕过与 mutant 负控**：拆成两项独立负控。(a) `B3-NEG-EXEC-DIRECT-SPAWN`：W2a 起 `[artifact]`，pre 映像不是 launcher，EXEC-LAUNCHER 必须 FAIL。(b) `B3-MUT-LAUNCHER-FORK-NOT-EXEC`：launcher mutant 用 fork+wait 代替 exec；post 观察中 PID 映像不变或进程组内残留 launcher 映像必须检出。argv[0] 非 launcher 的 spec 在 registry/preflight 零 spawn 拒绝。
5. **见证对象**：见证使用与生命周期同一 artifact SHA（witness 工具是 fixture 的一个普通工具），Go、Rust、Swift 各一份。该见证防的是实现漏走 launcher 的路径，不防恶意 spawner。
6. **API 能力**：S1 探针验证非特权目标 macOS 下 `POSIX_SPAWN_START_SUSPENDED`、`proc_pidpath`、`PROC_PIDTBSDINFO`、`proc_listchildpids` 与 `KERN_PROCARGS2` 可用。任何机制做不到时 EXEC-LAUNCHER 记 UNVERIFIED 并停止为 `BLOCKED_B3_EXEC_WITNESS`，不设替代 witness，不退化为 W1+W3+stderr。S1 还必须记录所选机制是否需要修改允许清单外文件（尤其 `process_io.rs`）；若需要，停止为 `BLOCKED_B3_PATH_REQUEST` 并按 G8 请求逐路径批准，不自行修改。

**理由**：`execve` 之后 pid 不变，但 pid/argv 自报都可被 backend 伪造；因此必须通过 OS 级 pre/post image/executable identity、进程组与两类绕过负控的合取证明真实 exec 链。stderr 最多是有界诊断通道，不进入分类逻辑，也不是通过条件。

**证据锚点**：kernel `:386-390`；设计稿 `:275-281`；UNBOUND `NATIVE-EXEC-WITNESS`；B2 `process_io` 的 PID 登记与 unknown 分类。

**残余 owner gate**：无；G4a/G4b 已转为技术规则。

### Q9 pg_numeric 超 GitHub 限制与 push

**裁定（高）**：B3 与 push 解耦。B3 计划不含 push、LFS 配置、历史改写，也不含对 `pg_numeric.json` 的任何字节变更。B3 收口为本地 closeout commit。push 路由与该文件的处置作为 owner 独立裁示项，裁示前不执行 push。本地 closeout 加延后 push 是对 AGENTS.md“里程碑完成后必须提交并推送”的具名例外，必须由 owner 在 G11 书面批准并登记 deviation ledger。AGENTS.md 的推送命令写的是 `git push origin main`，而 B3 分支无 upstream，推送路由本身需 owner 另定。B3 新增 tracked 文件单件小于 50 MiB，这是计划约束而非合同阈值，gate 增一项完备性检查，避免继续扩大问题。

**选项对身份机制的影响（供 owner 裁示）**：

| 选项 | 对 identity 的影响 |
|---|---|
| 延后 push（现状） | 无影响，未 push 提交继续累积 |
| Git LFS | 〔推断〕要让已入库的超限 blob 可推送必须改写历史，这会改变全部 commit SHA，使 receipt 的 HEAD 链与 `HEAD:<path>` blob 核对失效；该方案同时冲突于 AGENTS.md“历史只追加”的约束 |
| 拆分或压缩 | 文件 size 与 SHA 变化，须重 pin 三份 manifest，并新开向量版本 |
| 不限大小的另一 remote | 不改任何身份，须 owner 选定 remote |

**理由**：该文件是 b1/b2 manifest 与 A 段冻结引用的共同 pin（size 111715893，即 106.54 MiB），任何改字节的方案都波及已封存证据。

**证据锚点**：b1/b2 manifest 对 `v25/vectors/v6/canonical/pg_numeric.json` 的 pin（SHA `2eeb35b9…`）；B2 计划 §6.1 E6 的 push 约束（点名分支并含全部未 push 提交）；当前分支无 upstream，`origin/main`=324ca73（本地引用，未 fetch）。

**残余 owner gate**：G11。S0 只读核实该文件首次入库的 commit 与待推送集合（预期含 B1 四个、B2 五个提交以及更早的 M1 提交，实际范围以核实为准）。

## O2. 十章计划骨架

### 第 1 章 Goal / Non-goal / Deps

- Goal：落地 kernel `:1049` 与 O8：不可变 registry、最小 launcher、runtime/artifact 变更零 spawn、真实 attestation、六语言孤立目录完整生命周期、三 native 真 launcher，以及同 tree 双 seed L2。
- Non-goal：PG18 fixture 与 live reader、D-TOOLLEASE 的真实 lease 采样（C2）、六语言同 run batch（M2）、IPC 与 bootstrap、provider、创建 `test_languages.py`、`M1-*` 14 命令映射（G）、任何 B1/B2 gate/manifest/receipt/退役路径/冻结向量改动、候选运行期读取私稿、push。既有产品文件的改动只允许第 3 章封闭清单列出的最小路径，清单外一律停止报批。
- Deps：B1 receipt `9b935e45…`、B2 receipt `f31ca3be…`、A2 canonical 与 A4 raw snapshot 的冻结接口、`BASE_COMMIT=77fe5541…`、owner 对本计划的签署。

### 第 2 章 合同裁决表

九项裁决各占一行，补充以下接缝裁决。

| 项 | 裁定 |
|---|---|
| 声明 | 旧 `node` 摘要字节保持。新七字段固定值：`adapter=v25.line-json`、`version=1`、`protocol=v24.line-json.v2`、`bundle_policy=single-file-v1`，compact J SHA（kernel `:373-390`） |
| registry | `replace_registry` 全量验证后原子替换，失败旧 revision 不变。五字段按 M0 实测为 `(identity,version,manifest_digest,artifact_digest,adapter_digest)`（kernel `:362-371`，`registry.py:53-55`） |
| PreparedExecution | preflight 唯一产出，不可 Clone，一次消费，带 `final_gate` 接缝。批准执行路径的唯一消费 API 是 `preflight::spawn_prepared(PreparedExecution)`；它可复用 `process_io::run_once` 的有限进程执行机制，但 `run_once` 本身仍是低层公开机制，不构成批准路径。`spawn_prepared` 的顺序固定为：spawn 紧前重核 artifact SHA 与 `(dev,ino)`，再求值 `final_gate`，任一拒绝均零 spawn 并归 KnownNotSent。`final_gate` 看到的 ProcessSpec 视图只读。零 spawn 计数来源取两路最大值：`process_io` PID 登记（若对 gate 可见）与 gate 对子进程的 `proc_listchildpids` 普查，再合取 fixture 启动标记文件缺席；backend 自报不计。若取 ProcessSpec 记录或登记可见性需要修改 `process_io.rs`，停止为 `BLOCKED_B3_PATH_REQUEST`，走清单外路径请求。B3 用假 gate 验证“gate 拒绝则 fixture 启动标记缺席且 spawn 计数为 0”；绕过负控直接调用低层 `run_once`，不新增生产 gate-fake seam。另做静态调用点审计：pump `src/` 内除 `preflight.rs`、`run_once` 定义本身与 `#[cfg(test)]` 代码外不得出现 `run_once` 调用；B2 既有 tests 目录调用不属于生产路径。`run_once` 可见性收紧移交 C2/C5 并登记 deviation ledger。真实 `remaining>=timeout_ms+5000` 归 C2 |
| 目录 TOCTOU 策略 | runtime、artifact 文件取内容 SHA 加 `(dev,ino)`，目录只重做 containment 解析，不比祖先 mtime。xattr 与安全标志不在范围，写入 attestation 的限制清单。不宣称原子 hash-exec |
| legacy 比较口径 | 拒绝比 reason 与阶段，静态消息才比文本。动态异常文本（重复键、`adapter_id`）不比文本，写入 profile |
| 环境 | allowlist 加无条件剥离。`V24_WORKSPACE_ROOT` 注入只在 S0 于原合同找到带行号依据时采用，否则 `historical_only` |
| attestation | 在 gate 的 prepare 步由 Python 生成，验证由 Rust 模块与 Python 参照两份独立实现，在正控与各拒绝类上比对 |

### 第 3 章 实施切片

模块布局：新增 `registry.rs`（声明、快照、身份、批准、匹配）、`preflight.rs`（唯一触碰文件系统，产出 `PreparedExecution`）、`attestation.rs`（纯校验）。kernel §4.1 只列 `registry.rs`，增加两个文件是为了让纯逻辑的 L0 测试不依赖临时目录。launcher crate 修改既有 `src/main.rs` exit-2 skeleton 为最小 exec launcher，不是新增文件。其余新文件为 `b3_contract_driver.rs`、`b3_native.rs`、`m1_b3_reference.py`、`v25/tests/fixtures/b3_compile_fail/b3_*.rs` compile-fail、`artifact_attestation_m1.schema.json`、profile 与 manifest。compile-fail fixture 不放入任何 crate 的 `tests/` 自动发现目录。lifecycle 驱动只调用各模块公开 API 并放在 `tests/`，不构成生产并行路径，C 阶段的 `plugins.rs` 落地后取代它。

**允许改动既有文件清单（封闭）**：默认只允许修改 `v25/rust/crates/pump/src/lib.rs`、`v25/rust/crates/backend-launcher/src/main.rs`、`v25/README.md`、`docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`、`docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`。`lib.rs` 的机械判据：相对 `77fe5541…` 的 diff 只含新增 `pub mod` / `pub use`，且只指向 B3 新模块，不改既有模块导出或行为。`backend-launcher/src/main.rs` 只从 exit-2 skeleton 改为 Q8 的最小 exec launcher。`v25/tests/fixtures/backends/` 下只允许新增 `b3_*` 文件且具体文件名必须列入 G8/WIP 路径清单，不得修改既有 fixture 或 `recipes.json` 字节；compile-fail fixture 新增于 `v25/tests/fixtures/b3_compile_fail/`。默认不新增 `v25/vectors/**` 文件；若确需新增 tracked vector，路径必须经 G8 单独批准。`v25/rust/Cargo.toml`、`v25/rust/Cargo.lock`、`v25/rust/crates/*/Cargo.toml` 一律不改；SHA 在新模块内使用 pump 已声明的 `sha2` workspace 依赖实现，不动 `canonical.rs`。其余既有 tracked 文件一律不得改；若实施证明必须修改（包括 `process_io.rs`、`canonical.rs`、`schema.rs`、`clock.rs`、B1/B2 模块或既有 fixture），立即停止受影响切片，登记 deviation ledger，并把具体路径提交 owner 作为 G8/WIP 路径裁决的一部分。

**B1/B2 证据冻结面定义**：`v25/tests/test_b1_contract.py`、`v25/tests/test_b2_contract.py`、现有 `v25/gate/**`（含 b1/b2 manifest/profile/schema/catalog）、现有 `v25/vectors/**`、`pg_numeric.json`、既有 `v25/tests/fixtures/backends/*`、退役路径与已封存 receipt/manifest 字节。上述路径在 B3 中只可读，不可改。B1/B2 身份以其各自 commit 的 blob 为准（例如 `git show 77fe5541…:<path>`），B3 不在 B3 树上重跑 B1/B2 manifest 完备性检查。产品 Rust 源码不属于该证据冻结面，但默认仅 `lib.rs` 与 `backend-launcher/src/main.rs` 可按上段最小修改，其余源码同样冻结除非 owner 逐路径改裁。

**WIP 路径清单（冻结）**：

- WIP1：
  - M `v25/rust/crates/pump/src/lib.rs`
  - A `v25/rust/crates/pump/src/registry.rs`、`v25/rust/crates/pump/src/preflight.rs`、`v25/rust/crates/pump/src/attestation.rs`
  - M `v25/rust/crates/backend-launcher/src/main.rs`
  - A `v25/rust/crates/pump/tests/b3_contract_driver.rs`、`v25/rust/crates/pump/tests/b3_native.rs`
  - A `v25/tests/test_b3_contract.py`、`v25/tests/m1_b3_reference.py`
  - A `v25/tests/fixtures/b3_compile_fail/b3_prepared_execution_no_clone.rs`、`v25/tests/fixtures/b3_compile_fail/b3_prepared_execution_private_construct.rs`
  - A `v25/tests/fixtures/backends/b3_*`（具体文件名在 S4 冻结后列入同一清单，不得改既有 fixture 或 `recipes.json`）
  - A `v25/gate/b3_build_profile.json`，以及与 M0 `artifact_attestation.schema.json` 同目录的 `artifact_attestation_m1.schema.json`（S0 记录实际路径）
  - M `v25/README.md`
  - manifest 按 Q2 规则：含 WIP 哈希的 `source_control` 只存未跟踪 manifest；`b3_identity_manifest.json` 是否 tracked 按 B2 先例记录
- WIP2：仅 `M v25/tests/test_b3_contract.py`。
- closeout：仅 `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md` 与 `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`。

| 切片 | 内容 | 完成判据 |
|---|---|---|
| S0 | 授权签署包核验（不创建分支）、W 现场复核、只读核实（pg_numeric 入库 commit、118 件 authority 漂移重审、fixture 实际工具面、uv shim 与解释器 realpath、esbuild 定位、`git ls-tree 77fe554 -- v25/gate/` 的 B2 manifest 先例）、B2 复制/重写对照表、kernel §9 原句摘录、R 格 pointer 机械核对、当前 free 空间记录 | 复核记录与对照表入私有证据；对照表钉死 B2 gate 源 blob SHA、列入 private_inputs、登记已知 B2 缺陷继承/修复策略（至少含 lifecycle 生产者曾缺位、词表不一致、无界清理/期限教训）；无 Git 写入 |
| S1 | 能力探针：六语言离线构建、esbuild 信任根、W2a 机制（START_SUSPENDED/proc_pidpath/启动时间戳/proc_listchildpids/KERN_PROCARGS2）、`otool` 可用性、PGNUM 回放成本、`PUMP-REGRESSION` 耗时、空间峰值 | go/no-go 信号，非 PASS 证据；输出单遍 PGNUM 耗时、L1 总耗时、L2 外推值、scratch/RSS、dry-run 空间峰值、W2a 探针结果、`PUMP-REGRESSION` 耗时与预算修订备选方案 |
| S2 | `registry.rs`、PGNUM 批准路径、reference 对照、L0 与 L1 | 24 格与 13 负控按阶段/reason 一致；每个私稿复用点完成逐方法/逐类型登记；完成真实产品路径 L1 耗时实测，超预算立即按 G5 停止或请求修订 |
| S3 | `preflight.rs`、launcher、两项 compile-fail | 变更零 spawn；W1/W3 可单测，W2a/W2b 正控、`B3-NEG-EXEC-DIRECT-SPAWN`、`B3-MUT-LAUNCHER-FORK-NOT-EXEC` 均实跑；compile-fail 错误码/feature/edition/crate type 冻结 |
| S4 | `attestation.rs`、schema、六语言 fixture 与 B3-specific recipes 新增文件、批准 snapshot 生成 | 拒绝类全检出，artifact SHA 入 build-record；既有 fixture 与 `recipes.json` 字节不变 |
| S5 | gate、driver、profile、manifest、义务对照表、stub 审计、入口可达自测、fake-child 自测 | 自测基线不低于 B2 的 24 项自测与 5 族覆盖；mutant 不沿用 B2 语义，至少冻结并实跑 B3 具名 mutant：`B3-MUT-LAUNCHER-FORK-NOT-EXEC`、`B3-MUT-PREFLIGHT-SKIP-ARTIFACT-SHA`、`B3-MUT-REGISTRY-FAILED-REPLACE-MUTATES-OLD`、`B3-MUT-APPROVAL-SKIP-PIN`；每项有基准通过件与仍通过正控；复制/重写对照表每项均有标注 |
| S6 | dev 全量预演；通过后创建 `v25/m1-b3-2026-11-26` 分支，然后 WIP1、正式 prepare、候选 controls、lifecycle、L2、closeout | 唯一 receipt `b3_acceptance=true` |

### 第 4 章 L0–L3 gate

以 Q6 为准，按层列出成员与预算：L0 每族小于 10 s、scratch 小于 100 MiB；L1 小于 600 s、scratch 小于 2 GiB；L2 双 seed 合计不超过 1800 s、evidence 不超过 512 MiB；L3 不超过 3600 s、fixture RSS 不超过 1 GiB。全部按二进制单位（owner 记录 `d5374c99`），pre-start free 小于 4 GiB 则拒绝。S0 记录当前 free；dev dry-run 初始准入线暂取 free ≥8GiB，候选正式执行准入线为 `4GiB floor + dry-run 实测峰值 + 1GiB`，若 S1 实测峰值更高则以实测值替换。达不到即停为 `BLOCKED_B3_SPACE` 并向 owner 请求 G9 逐路径空间释放，不降 floor。PGNUM 不缩集：若时间超限，先允许一次不改语义的回放优化（语料只载入一次，不按格起进程）；仍超则提 owner 预算修订，公式为仅对超限层取 `ceil(1.25×实测/60s)×60s`；RSS 与 scratch 超限只能改流式回放，不走修订，未修订停止为 `BLOCKED_B3_BUDGET`。`prepare`（含六语言构建）不属于任何 L 层，记录实测时间，总时长不设准入线，也不得与 L2 窗口重叠；但每条构建/拷贝/清理命令必须在 profile 中有绝对 deadline 与有界清理，禁止无期限 `communicate()` 或卡住的 Go/Swift 构建。seed 只影响执行顺序与临时命名，不影响摘要；双 seed 稳定摘要必须相等。

### 第 5 章 离线工具链

按 Q7 列出六语言的 runtime、构建器、pin 项（绝对路径、独立信任根、SHA、版本输出）、构建命令的 env 闭包。固定约束：pinned 1.96.0 绝对路径、空 0700 cwd、`sandbox-exec` deny network、`--locked --offline` 不单独当拒网证明、祖先 cargo 配置（rsproxy）防护、`Cargo.lock` 全值 `4fb7b146…` 不变则不重核 A2 cache，变化则重核。Python 必须 pin 项目 3.12.11 realpath；uv shim 需解析真实解释器。native 动态库用 `otool -L` 并解析 `LC_RPATH`，非 `/usr/lib/`、`/System/Library/` 前缀即 FAIL。esbuild 采用 hash-pinned private toolchain input，`trust_root_kind` 与 SHA 写入 `toolchain_identities.typescript`。每语言一个停止码；`PUMP-REGRESSION` 失败使用 `BLOCKED_B3_TOOLCHAIN_rust`。

### 第 6 章 源控、identity 与 receipt

- 分支：新分支固定为 `v25/m1-b3-2026-11-26`，自 `77fe5541…`；仅在 S6 dev 全量预演通过之后、WIP1 之前创建。S0–S5 与 dev 预演不做任何 Git 写。
- source_control：R1–R9 沿 B2，R2 参数化为 `1..MAX_WIP`，路径表分序号固定。candidate 种类全检，development 种类只记 HEAD 与脏路径，且 receipt 恒 `b3_acceptance=false`。
- manifest：Q2。本计划入 pin 后，candidate prepare 之前一字不可改。
- receipt：`v25-b3-l2-receipt`，沿 B2 字段闭集，增加 `language_sections`（六个）、`attestation_digests`、`launcher_sha`、`toolchain_identities`、`pgnum_replay_digests`、`guard_profile_sha`、`exec_witness`、`scope_exclusions`、`r_cell_provenance`。`scope_exclusions` 为闭集数组，恰含两项：`{family:"LANG-LIFECYCLE",part:"rust_pg",status:"not_in_b3_scope",handoff:"C2/G"}` 与 `{family:"PGNUM",part:"i_live_reader_readback",status:"not_in_b3_scope",handoff:"C2/G"}`；未含该两项，或 G1(b) 签署缺失时不得写 `b3_acceptance=true`。`r_cell_provenance` 固定为 `recorded_raw_snapshot`。`exec_witness` 为闭集对象：`mechanism`、`witness_kind∈{os_pre_post,unverified}`、`natives[]`；每个 native 项含 `language`、`artifact_sha256`、`w2a`、`w2b`、`direct_spawn_negative`、`fork_mutant_negative`。`w2a` 含 `pid`、`process_start_timestamp`、`pre.realpath/dev/ino`、`post.realpath/dev/ino`、`launcher_image_count_in_group`；`w2b` 含 `leader_pid_matches`、`post.realpath/dev/ino`、`post_argv`、`launcher_image_count_in_group`。两项负控分别固定为 `B3-NEG-EXEC-DIRECT-SPAWN` 与 `B3-MUT-LAUNCHER-FORK-NOT-EXEC` 并记录 `pass/fail/not_run`。`witness_kind=unverified` 或任一必备观察缺失时 exit 2 且 `b3_acceptance=false`。`toolchain_identities.typescript` 必须含 `trust_root_kind`。
- signature：S/D 字节取签署 commit `dc73fdf` 的 blob（`6054ec3d…`），`b3_authorization` 另记本计划 SHA 与 owner 批准链。
- 四次身份快照全等，含 HEAD、index、manifest SHA、lifecycle receipt 路径与 SHA。
- 失败 receipt 如实写 `not_run`，不捏造成功字段。

### 第 7 章 私稿 rebase

- 可作对账来源（逐方法 rebase，不整取）：binding_types、approval、registry、declaration、preflight、attestation 的骨架，launcher_main 的最小 exec。S2 起每个复用点必须登记“旧方法/类型、当前方法/类型、已核假设、判定权威”；至少覆盖 owner-exec uid 检查、stdout/stderr 精确上限、J codec 选择、重复键检测、`LeaseObservation` 封闭构造。该登记是 S2 完成判据。
- 禁用：`candidate/` 失败副本、顶层 draft/drivers 与 candidate-v2 混用、exit-2 driver 充当产品 driver、`source_only_driver.py` 充当 parser 或 outcome 代理、删除 `Unbound*` 造 PASS、旧 B2 sealed manifest `4f9e62e1…`。

19 项 UNBOUND 处置：

| 处置 | 项 |
|---|---|
| B3 绑定（S2） | B1-ORIGINAL-CONSTRUCTORS、B1-LEGACY-PROFILE（口径见第 2 章）、B1-REBASE（B1 已验收，对当前模块重绑）、PGNUM-REAL-REPLAY、SYNTHETIC-MANIFEST |
| B3 绑定（S3） | DIRECTORY-TOCTOU-PROFILE、NATIVE-EXEC-WITNESS、ENV-LEGACY-COMPAT |
| B3 绑定（S4、S5） | SIX-LANGUAGE-CLOSURE、ATTESTATION-INGESTION、FULL-DRIVERS |
| B3 部分绑定 | FD-SECURITY（哨兵 fd 法，真实 PG/bootstrap/IPC fd 集合归 C4） |
| 移交后续阶段 | A4-READER-SOURCE（SQL gate）、OWNER-C2、FINAL-IDLE-LEASE、BLOCKED-SPAWN-CLEANUP 的 panic/orphan guardian（C2/C4） |
| 已解决或不属 B3 | B2-RELEASE（B2 PASS）、RESTORE-DEVICE-TRANSITION（协调者保管项，B3 不读私稿字节）、FORMAL-GRANT（本计划加 owner 签署） |

### 第 8 章 风险与 fail-closed

| 触发 | 处理 |
|---|---|
| 任一语言离线构建或 guard 能力未证 | `BLOCKED_B3_TOOLCHAIN_<lang>`，exit 2 |
| R 格缺录制 token，或 kernel §9 原句要求同次 live reader 响应 | `BLOCKED_B3_READER_PROVENANCE`，exit 2 |
| W2 pre/post witness 不可用 | `BLOCKED_B3_EXEC_WITNESS`，exit 2；不得退化为 W1+W3+stderr，不接受替代 witness |
| PGNUM 回放超 L1/L2 预算 | 先做一次不改语义的回放优化；仍超则 `BLOCKED_B3_BUDGET`，不进候选，不缩集；S1 必须附按公式计算的 budget 修订备选方案 |
| authority 哈希漂移或 pointer audit 不符 | `BLOCKED_B3_AUTHORITY_DRIFT`，不沿用私稿旧结论 |
| 候选冻结后任何 pinned 输入变更 | 新候选，不得原地改 |
| 源码、manifest、cache、lock 漂移 | `1/INCOMPLETE`，保留首个差异 |
| import/read 闭包出现 retired 路径 | FAIL，恢复须按 SHA 具名并经 owner 批准 |
| free 小于 4 GiB，或达不到正式执行准入线 | `BLOCKED_B3_SPACE`，拒绝启动，不降 floor |
| 范围切片未进入 G1(b) 签署包，或 S0 发现 kernel 原文冲突 | `BLOCKED_B3_SCOPE`，不得签发 `b3_acceptance=true` |
| 需要修改允许清单外路径才能取得 spawn/ProcessSpec 见证 | `BLOCKED_B3_PATH_REQUEST`，停止受影响切片 |
| WIP2 不够或缺陷需要 WIP2 路径集以外文件 | `BLOCKED_B3_WIP_BUDGET`，保留证据并重规划 |
| 分支/WIP/closeout 授权缺失 | `BLOCKED_B3_GIT_AUTH`，不做 Git 写 |
| 单条 prepare 命令超过 profile 绝对 deadline | 有界清理后 FAIL/INCOMPLETE，不无限等待 |

退出码语义沿用 0/1/2。预期失败的负控由父测试确认后返回 0，缺前置时正常族返回 2。

### 第 9 章 验收矩阵

| 族 | 层 | 证伪判别 | 配对正控 |
|---|---|---|---|
| REGISTRY-SNAPSHOT（新增，对应 kernel §3.7 文字义务） | L0 | 失败替换改变旧 revision；同五字段绑不同配置被接受 | 合法替换递增 revision，已捕获输入不变 |
| DECLARATION-DIGEST（新增） | L0/L1 | 旧 `node` 摘要字节变化；七字段固定值错仍批准 | 原向量逐字节相等 |
| SCRIPT-ARGV | L0/L2 | argv 非两项、artifact 非 `argv[1]`、runtime digest 错 | 三种 script 合法形 |
| APPROVAL-BINDING | L0/L1 | pin、key、provides、descriptor、manifest、digest 任一不符仍执行 | 全符合通过 |
| ARTIFACT-RECHECK | L0/L2 | 变更、越界、非 regular、坏权限、setid 后 fixture 启动标记出现或 spawn 计数大于 0 | 未改动通过 |
| SPAWN-GATE | L0/L2 | `final_gate` 拒绝后 fixture 启动标记出现，或两路来源最大 spawn 计数大于 0；spawn 前未重核 SHA/`(dev,ino)`；`#[cfg(test)]` 之外的非 `preflight` 生产调用点调用 `run_once`；`final_gate` 可写 ProcessSpec | gate 通过后恰好一次 spawn；静态调用点审计通过；ProcessSpec 视图只读 |
| PGNUM | L1/L2 | 24 格任一阶段或 reason 变化，旧拒绝变接受；R 格缺 `recorded_raw_snapshot` pointer 或出现 P→A 回流 | 16 个接受格通过；R 格全部绑定录制 raw PG token |
| ATTESTATION-REAL | L0/L2 | `planned_M1`、缺字段、多制品、sidecar、未声明动态库 | 精确集合通过 |
| LANG-SIX | L2/L3 | 少、重复、他语言代跑 | 六个不同 language |
| LANG-LIFECYCLE | L3 | 任一语言缺四操作之一；G1(b) 签署缺失却签发 B3 PASS；`scope_exclusions` 缺 Rust+PG 闭集项；B3 内新增 PG18 触点 | 六语言孤立目录各一次完整；Rust+PG `not_in_b3_scope` 并移交 C2/G |
| EXEC-LAUNCHER（含 LAUNCHER-MINIMAL） | L2 | W2a/W2b 任一观察缺失或不合取；`B3-MUT-LAUNCHER-FORK-NOT-EXEC` 未检出；`B3-NEG-EXEC-DIRECT-SPAWN` 未检出；用 stderr、ps 采样或自报代替 OS witness | 三 native 全合取；stderr 不作通过条件 |
| ISOLATED-ARTIFACT | L3 | 依赖 sidecar 或用户模块才成功 | 空目录成功 |
| ENV-FD | L2 | 秘密 env 或哨兵 fd 泄入 backend（含无害变量名加秘密值） | 白名单 env 通过 |
| OS-GUARD-L123 | L2 | 缺无 guard 正控、guard 下 accept 大于 0、Unix 正控失败、后代未受限 | 四项齐备 |
| TS-CONTRACT | L0/L2 | 声称类型检查；builder 身份不符 | esbuild pin 一致 |
| PROCESS 抽检 | L2 | 经 launcher 超时后残留进程或未 reap | script 类、native 类各一例 |
| COMPILE-FAIL-B3 | L2 | 能力仍存在；出现预期外 error code；`PreparedExecution {` 字面量出现在 `preflight.rs` 外 | 同 imports 的正控成功；负控各自恰一个冻结 error code |
| PUMP-REGRESSION | L2 | 候选树 pump 既有 Rust 测试失败；`Cargo.lock` 变化；guard 下 `cargo test --locked --offline` 未执行 | 全绿且 lock 不变 |
| PRESERVATION | L2 | B1/B2 证据冻结面字节变化；允许改动清单外既有文件字节变化；既有 fixture 或 `recipes.json` 被修改；退役路径入闭包 | 全部不变 |

### 第 10 章 owner 前置、技术裁决状态与时间盒

**owner 前置与技术裁决状态**：

| 编号 | 状态 | 事项/裁决 | 未处理/默认分支 |
|---|---|---|---|
| G1 | owner 前置 | 签署包是唯一授权入口，含五条显式条款：(a) 计划 SHA 与 `MAX_WIP=2`；(b) Rust+PG 与 live reader 读回（I）不在 B3；(c) compile-fail 读法与两项 fixture；(d) attestation 新 schema 偏差；(e) Q3/Q6/Q7/Q8 为单路静态裁决，由 S1 探针证伪 | 未签署则 `NOT_AUTHORIZED`，不启动实施，包括 S0 |
| G2 | owner 前置 | 创建分支 `v25/m1-b3-2026-11-26`，自 `77fe5541…`；仅在 S6 dev 全量预演通过后、WIP1 前创建 | 未批准则 `BLOCKED_B3_GIT_AUTH`，不创建分支、不写 Git |
| G3 | 条件 owner 前置 | esbuild 载体已终裁为 hash-pinned private toolchain input；仅当信任根无法重算而采用 `owner_attested` 时，owner 需签该 SHA | 缺签或信任根核对不到则 TS `BLOCKED_B3_TOOLCHAIN_typescript`，exit 2 |
| G4a | resolved-by Q8 | launcher 成功路径 stderr 标记终裁禁止；失败路径固定单行分类只作诊断 | 无 owner 分支；实施成功路径标记即偏离计划 |
| G4b | resolved-by Q8 | 不接受替代 OS witness；W2 不可用即 UNVERIFIED | `BLOCKED_B3_EXEC_WITNESS`，exit 2 |
| G5 | 条件 owner 前置 | PGNUM 不缩集；先做一次不改语义的回放优化，仍超预算时 owner 可批准仅对超限层 `ceil(1.25×实测/60s)×60s` 的修订 | 未修订则 `BLOCKED_B3_BUDGET`，停在 dev，不进候选 |
| G6 | resolved-by Q3 | R 格绑定 tracked `pg_numeric.json` 的 `recorded_raw_snapshot`；不新增 PG18 触点 | 缺录制 token 或 kernel §9 冲突则 `BLOCKED_B3_READER_PROVENANCE` |
| G7 | resolved-by Q3/Q8 | TOCTOU 终裁为文件 SHA+`(dev,ino)`、目录只重做 containment；env 为 allowlist 加无条件秘密剥离；`V24_WORKSPACE_ROOT` 仅在 S0 找到带行号依据时注入，否则 `historical_only` | 无 owner 分支 |
| G8 | owner 前置 | 批准或拒绝第 3 章冻结的 WIP1 整张清单；必要时批准 WIP2；清单外路径请求逐路径裁决；WIP 提交同属 owner 签字的偏差登记 | 未批准则 `BLOCKED_B3_GIT_AUTH`；超 WIP 预算则 `BLOCKED_B3_WIP_BUDGET`；不自行扩集 |
| G9 | owner 前置 | 空间释放逐路径清单，包括任何 Oracle 临时 export 或 SUPERSEDED 产物删除 | 默认全部保留，不删除；达不到空间线则 `BLOCKED_B3_SPACE` |
| G10 | owner 前置 | closeout commit 只含 matrix 与 ledger；提交信息 `v25: close M1 B3 registry and launcher gate` | 未批准则 `BLOCKED_B3_GIT_AUTH`，不做 closeout commit，阶段保持 INCOMPLETE |
| G11 | owner 前置 | push 路由、`pg_numeric.json` 处置、本地 closeout+延后 push 的 AGENTS.md 例外 | 未裁决则不 push；LFS/历史改写不得默认采用 |
| G12 | resolved-by Q1/Q6 | Rust+PG `not_in_b3_scope` 已终裁，并入 G1(b)；移交 C2/G，登记 deviation ledger | 签署缺失或 kernel 原文冲突则 `BLOCKED_B3_SCOPE` |
| G13 | resolved-by Q2/Q4 | D §8 compile-fail 读法、两项 `PreparedExecution` fixture、`artifact_attestation_m1.schema.json` 偏差已终裁，并入 G1(c)(d) | 签署缺失则 `BLOCKED_B3_SCOPE`；不改 kernel/D 原文 |
| G14 | resolved-by O0A | Q3/Q6/Q7/Q8 为单路静态裁决，不声称双路确认；由 S0/S1 探针证伪 | 探针推翻即停对应停止码 |

**时间盒**：kernel `:1049` 的 3–4 人日是 O8 与各 N 裁决之前的口径，不再适用。下表来自本计划的任务拆分，属排期假设而非承诺，探针后校准。任一切片超过 1.5 倍即停下报告，不压缩验收范围。

| 切片 | 人日 |
|---|---|
| S0 | 0.5 |
| S1 | 1.5 |
| S2 | 3–4 |
| S3 | 2 |
| S4 | 2 |
| S5 | 3–4 |
| S6 | 1.5–2 |
| 合计 | 13.5–16 |

**待核未知**：uv shim 与解释器 realpath、`otool -L` 可用性、六语言在 guard 下离线构建、W2 pre/post witness 机制、PGNUM 回放成本、R 格 provenance、dry-run 空间峰值、v24 闭包实际成员、B1/B2 模块对原构造器接缝的暴露面、`pg_numeric.json` 首次入库 commit。均在 S0/S1 以只读或一次性私有探针取证，结果不作 B3 PASS 证据。

---

## 附 A. scaffold 原 9 个开放问题（保真留存）

### Open Questions（历史记录；均已由 Q1–Q9 与 O0A 裁决）

以下保留 scaffold 原文作 provenance。它们不再按“待裁决”理解；Q3/Q6/Q7/Q8 已由 2026-11-26 Oracle 单路静态裁决收敛，并由 S0/S1 探针证伪。

1. B3 gate 入口：新建 `v25/tests/test_b3_contract.py` 单文件 vs 扩展已 pin 的 B2 gate（后者必然触发新 WIP/裁决并污染 B2 封存证据）。— resolved by Q1。
2. B3 身份载体：新建 `b3_identity_manifest.json` vs 扩展 b2 manifest。— resolved by Q2。
3. B3 语料与批准合同来源：11-11 私稿 221 payload 逐 pointer rebase vs 全新合成；六语言批准输入/attestation 的闭包绑定（tracked blob vs 私有 pin）；PGNUM 24,672+32+13 是否属 B3 L1/L2 必跑及在预算内如何落层。— resolved by Q3/O0A，第二轮确认状态不再悬置。
4. compile-fail 精确集合归属：B3 私稿两项 typestate/ownership 负控，还是 kernel/C5 四类能力 compile-fail；D §8 B3 行与 kernel B3/C5 行冲突如何裁决。— resolved by Q4/O0A。
5. WIP 链授权策略：是否请求一次裁决预批“gate 同文件连续修复段”（段数上限、路径集、撤销条件），还是严格沿用 B2 每次缺陷停改+新裁决+owner 批、不预授权。— resolved by Q5。
6. L 层落点与边界：B3 L2 门除 D §8 三项外如何纳入 attestation、ENV-FD、OS-GUARD、APPROVAL-BINDING、PGNUM；L3 六语言孤立目录各一次生命周期的 RSS 对象、正控/负控和是否需要 PG18 fixture（默认否）。— resolved by Q6/O0A，第二轮确认状态不再悬置。
7. 六语言工具链缺口：TypeScript 的 esbuild 当前只在主检出可见，是否可 pin 为 tracked/私有工具输入；Go/Rust/Swift/native runtime 身份闭包如何构造；离线构建与网络 guard 能力未证时的 UNVERIFIED 停止边界。— resolved by Q7/O0A，第二轮确认状态不再悬置。
8. launcher 行为细节：exit 2/126 分类、spawn 前由 pump 还是 launcher 做哪些重验、same-PID exec witness 的可证伪测量方法、三 native “真 launcher” 的见证形式。— resolved by Q8/O0A，第二轮确认状态不再悬置。
9. push/大向量：106.54MiB pg_numeric 超 GitHub 100MB 导致 push 被拒的处置（LFS/镜像/缓推）与 B3 是否解耦；本计划不得擅自选择。— resolved by Q9/G11。

## 附 B. 永久参考锚点

- Kernel contract：`docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md`（B3 `:1049`；registry `:362-371`；declaration/argv `:373-386`；launcher/preflight `:386-390`；attestation/env `:392-397`；D-TOOLLEASE `:304,:498,:510`；language families `:724-743`；O8 `:995`；PGNUM `:1036,:1380-1404`）。
- 设计稿：`docs/designs/v25-rust-control-pump-2026-11-06.md` §3.5.2/§3.5.3。
- D：`docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md`（分层预算 `:12-19`；B3 落点 `:85`）。
- B2：`docs/plans/v25-m1-b2-wire-process-plan-2026-11-25.md`、`v25/tests/test_b2_contract.py`、`prompt-exports/v25-b2-e5-l2-20261126-01/receipt.json`。
- 私稿：`docs/reviews/v25-m1-b3-source-checkpoint-2026-11-11.md`、`prompt-exports/v25-m1-b3-source-draft-20261111-01/UNBOUND.json` 与 candidate-v2 draft。
- 当前 fixtures：`v25/tests/fixtures/backends/`；当前 Rust：`v25/rust/crates/pump/src/`、`v25/rust/crates/backend-launcher/src/main.rs`。

## 附 C. 计划使用规则

1. 实施开始前，owner 必须处理第 10 章标为 owner 前置或条件 owner 前置的事项；其余条目已按 Oracle 终裁转为技术规则。未处理项一律按表中停止码执行或停止。
2. 切片期间的状态、偏差草稿与 `DEV-B3-*` 条目先记私有证据；`v25/README.md` 随 WIP1 一次定稿，conformance matrix 与 deviation ledger 在 closeout 一次写入。不得把局部 dev run 写成 B3 PASS。B3 无新增 SQL；closeout 时在上述收尾工件中显式记 `SQL_LOAD_ORDER` 变更为 N/A，不得省略该核对。
3. 若任何实测与本文假设冲突，停止受影响切片并在 deviation ledger 登记；不得静默缩集、改写负控、删除 UNBOUND、或以 `planned_M1` 兼容分支冒充真 attestation。
4. 本计划不授权 push。push 与大向量处置是 owner 单独路由，见 Q9/G11。Oracle 临时 export、SUPERSEDED 产物和探针证据默认保留；任何删除都必须进入 G9 逐路径批准。
