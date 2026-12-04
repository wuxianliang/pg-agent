# v26 风险登记 — Z0 / Z5 / Z1a / Z1b 四会话整理；附 Z4 残余风险索引

日期：2026-12-04 · 状态：**Oracle 处置后更新版**；2026-12-05 补记 F 节 Z4 索引 · 范围：A–E 节只覆盖指定四个 session 暴露的问题与其直接下游义务；F 节是 Z4 epoch spike 残余风险的索引（Z4 不属原四 session，条目派生自 WI5 closeout review artifacts）；不是 v26 全量风险模型。

## 使用纪律

1. 本文件是后续 agent 的**必读风险提示**，不是设计语义权威。设计/合同语义仍以 `docs/designs/**`、`v26/designs/**`、`v26/contracts/**` 与 roadmap 为准。
2. Z5 的 8 个设计空白以 `v26/contracts/transaction-boundary-v1-q-new.md` 为唯一 canonical 台账；本文件只索引其存在与 blocking 时点，不复制一份会漂移的问题正文。同理，Z4 的残余风险以 `docs/reviews/v26-z4-epoch-interrupt-spike-deviation-ledger-2026-12-04.md` 为唯一 canonical 台账；本文件 F 节只索引 ID/状态/关闭责任一行式指针，不复制台账正文。
3. 状态口径：
   - `ACTIONABLE`：当前可处理，且不依赖 owner 新裁决；
   - `OPEN_FUTURE`：不到处理时机，等指定下游 plan/owner 事件；
   - `OPEN_OWNER`：需要 owner/协调者裁决；
   - `RECORDED`：事实或证据边界，不要求单独修复；
   - `DONE`：已处理并有验证/落盘位置。
4. 任何修复不得擅自修改 `v26/contracts/**` 的 v0-draft 语义；合同变更必须走 roadmap §9 升版纪律。

## 来源 session

| session | 名称 | 对应工作 | 本地 transcript |
|---|---|---|---|
| `0741498D-7514-47EC-A8B7-57C5A217BB6C` | T30 | Z0 toolchain lockfile | RepoPrompt 本地 `AgentSessions/AgentSession-0741498D-7514-47EC-A8B7-57C5A217BB6C.json` |
| `F780E0DD-DF1A-4187-BCDA-FED05FDE04F1` | T31 | Z5 transaction boundary + Z0/Z1 协调 | RepoPrompt 本地同目录 `AgentSession-F780E0DD-DF1A-4187-BCDA-FED05FDE04F1.json` |
| `7DF56BAC-F3ED-4163-A7C2-152FEAE811DF` | T35 | Z1a WIT/ABI contract | RepoPrompt 本地同目录 `AgentSession-7DF56BAC-F3ED-4163-A7C2-152FEAE811DF.json` |
| `55D3F5B2-CDBB-45B8-A948-0BAD80F7864A` | T34 | Z1b core schema contract | RepoPrompt 本地同目录 `AgentSession-55D3F5B2-CDBB-45B8-A948-0BAD80F7864A.json` |

2026-12-04 独立复跑基线：初始普通 `uv run` 四 gate 均 exit 0，同时确认普通 `uv run` 会污染 `uv.lock`（见 R26-P03）。最终收尾复跑改用 `uv run --frozen python v26/z0/verify.py`、`uv run --frozen python v26/z1a/run_checks.py`、`uv run --frozen python v26/z1b/run_checks.py` 与 `python3 v26/contracts/check_transaction_boundary_v1.py`，全部 exit 0，且 `uv.lock` 前后无变化。

---

## A. 跨线流程/状态风险

| ID | 状态 | 问题 | 后续 agent 必须知道 | 处置 / 后续方向 |
|---|---|---|---|---|
| R26-P01 | DONE | Z1a/Z1b 交付物已实跑通过但仍全部 untracked/uncommitted。原因是两个执行提示词都明确要求“不提交、不 push、不暂存”。 | 不要误把工作重复做一遍；也不要用 `git add -A` 把并行文件卷入。若收尾提交，必须逐路径复核。 | 已完成：Z1a `6c0e619`、Z1b `a26c04f`；逐路径提交，未卷入无关文档。 |
| R26-P02 | DONE | 四个 plan 首页仍写 `状态：未开工`；roadmap 没有 Z0/Z1a/Z1b/Z5 的统一执行状态视图。Z5 只有 digest 登记，容易被误读。 | 不要按 plan 首页状态重启已完成工作；也不要直接改历史 plan 正文充当状态板，Z5 plan 是合同 digest 输入。 | 已完成：roadmap §0 与 `v26/README.md` 增加执行状态/风险登记入口；plan 原文未改。 |
| R26-P03 | DONE | 普通 `uv run` 的外层 project sync 会因用户 uv 配置把 `uv.lock` 中 PyPI URL 改写成清华镜像；2026-12-04 复现为 1784 行成对替换。Z1a/Z1b session 都曾还原该副作用。 | gate exit 0 不表示工作区干净。提交前必须检查 `git diff -- uv.lock`；不要把镜像 URL 重写当作依赖变更提交。 | 已完成：Z0 README/conformance/deviation 记录 frozen 口径；2026-12-04 frozen 复跑前后 `uv.lock` 无变化。 |
| R26-P04 | OPEN_FUTURE | Z0 lockfile 是**本机事实锁**：依赖兄弟仓 `../pgembed`、Homebrew `/opt/homebrew/Cellar/wasmtime/51.0.0`、`~/.duckdb` extension cache、仓库 `.venv`。 | 不能把当前 gate 绿理解为 CI/其他机器可复现。 | 未来需要可迁移环境时单独立项；当前下游必须引用 lockfile，不得换成 PATH 猜测。 |
| R26-P05 | DONE | Z1a 生成的 `v26/z1a/probes/artifacts/host_probe` 是本机 Mach-O 构建缓存，不是 digest 输入；但它与其他证据同目录且 untracked。 | 若逐路径提交 Z1a，不能把该二进制无意卷入；也不能删除别人可能正在用的文件。 | 已完成：根 `.gitignore` 精确忽略 `v26/z1a/probes/artifacts/host_probe`；digest 证据 wasm/json/txt 已入 Z1a commit，Mach-O binary 未入。 |
| R26-P06 | RECORDED | DuckDB 2.0.1 根依赖修复后来已单独提交，但 `uv.lock` 同时刷新过若干浮动依赖（litellm/boto3/certifi 等）。 | 以后审计 `fca060a` 时不要把所有 lock 变化误归因于 DuckDB 本身。 | 只记录事实；不回写历史。 |
| R26-P07 | DONE | Z0 是唯一有 conformance/deviation 收尾文档的 v26 里程碑；Z5/Z1a/Z1b 目前没有对等 closeout 矩阵/偏差台账。 | 这会影响后续复审者判断“完成”的证据链。 | 已完成：新增 Z1a/Z1b/Z5 conformance matrix 与 deviation ledger；Z1a/Z1b 随各自 milestone 提交，Z5 closeout 为 `2e80963`。 |
| R26-P08 | DONE | 2026-12-04 的本机 gate 曾能读取 untracked 候选文件，因此“gate 绿”不等于“候选提交自包含”。 | 收尾时必须把 gate 实际读取的仓库输入纳入跟踪范围，或明确声明为 Z0 本机前置依赖。 | 已通过逐路径清单、digest 输入核对与 Z1a/Z1b 提交处理；后续 milestone 沿用该纪律。 |
| R26-P09 | RECORDED | Z1b digest 输入包含 `v26/z1b/README.md`、`run_checks.py` 与 `v26/toolchain-lock.toml`；流程说明或 harness 编辑也会改变 `CONTRACT_DIGEST`，即使 schema 语义未变。 | 不得把 digest 输入文件当普通 README 随手编辑；任何修改都必须视为合同快照身份变化，复跑并记录 digest。Z1b frozen 说明因此改放在 Z0/v26/roadmap，而非 Z1b README。 | 已用本次漂移-撤回-复验作为实证；是否调整 digest 输入设计属未来合同升版。 |

## B. Z0 工具链事实风险

| ID | 状态 | 问题 | 影响 | 初步处置方向 |
|---|---|---|---|---|
| R26-Z0-01 | OPEN_FUTURE | Swift 为 `partial`：Apple Swift 6.3.2 与 wasm SDK 在场，但匹配 OSS swiftc 缺席，Embedded wasm 编译不可用。 | Z2/D1 不得把 macOS Swift 可用性当作 wasm 可用性。 | 等 Z2/D1 使用；需要 owner 环境准备后再升版 lock。 |
| R26-Z0-02 | OPEN_FUTURE | `wit-bindgen` CLI unavailable；只有 crate cache。 | Z1a 已用 wasm-tools/手写 WAT 替代完成；未来任何需要 CLI 的路径仍不得开工。 | 保持登记；owner 安装/准备后升版 lock。 |
| R26-Z0-03 | OPEN_FUTURE | Rust 1.96.0 仅 host target，无 wasm32 target。 | Rust→wasm guest 编译不能默认开始。 | 需要时装 target 并升版 lock。 |
| R26-Z0-04 | OPEN_FUTURE | wasmtime crate 44.0.0 与 wasmtime-c-api 51.0.0 版本错配。 | Z3 必须把覆盖度/错配成本纳入 pgrx vs C 裁决。 | 留给 Z3，不现在调和。 |
| R26-Z0-05 | RECORDED | 默认 rustup 是 nightly；PostgreSQL server 不在 PATH，PATH 中 libpq 18.6 只是客户端。 | 下游若继承默认环境会错。 | 已写入 lockfile；持续遵守。 |

## C. Z1a WIT/ABI 风险

| ID | 状态 | 问题 | 后续义务 | 初步处置方向 |
|---|---|---|---|---|
| R26-Z1A-01 | OPEN_FUTURE | 探针采用 modern standard32/`cm32p2` 并用 `--reject-legacy-names`；历史 spike glue 使用 legacy export 名。 | C1 必须明确生产 glue 是否强制 standard32/reject legacy。 | 留 C1 裁决。 |
| R26-Z1A-02 | OPEN_FUTURE | `wasm-tools component targets` 对额外 export 仍判 compatible；它不是封闭 schema equality。 | C1 装载层必须自行枚举 component type 并精确拒绝未知 export/import。 | 已在 abi-lock 记录；C1 实施。 |
| R26-Z1A-03 | OPEN_FUTURE | 探针 post-return 是 no-op，依赖 fresh-instance spike 策略。 | 不能拿它证明生产 allocator/post-return 语义。 | C1/C2 再定生产合同。 |
| R26-Z1A-04 | OPEN_OWNER | 保留字扫描是严格 substring 口径，声明符号中保留字作为更长词一部分也会红。 | 这是 fail-closed 选择，可能产生误伤。 | 协调者确认接受，或在合同升版时调整机检口径。 |
| R26-Z1A-05 | RECORDED | ABI 结论只覆盖锁定工具链、guest export/lift 方向、手写 spike component；不是跨 ABI 方向/跨版本普遍承诺。 | 不得泛化到 guest import/lower 或未来工具链。 | 已在 abi-lock 分列规范/实测；持续引用。 |

## D. Z1b schema 风险

| ID | 状态 | 问题 | 后续义务 | 初步处置方向 |
|---|---|---|---|---|
| R26-Z1B-01 | RECORDED | plan 写 budget_context “十二字段”，pgwasm §5 实际展开 13 字段；实现按设计稿 13 字段。 | 目前只是计数差异，未发现字段语义冲突；后续不要误以为实现多加了字段。 | 已在 logical schema、README 与 deviation ledger 记录；只有出现规格冲突时才升级 owner。 |
| R26-Z1B-02 | OPEN_FUTURE | query-log 采用 hash-only 子表，结构帽 256 无上游实测出处；不能单独充当 pgwasm §8 快速重放虚拟数据源。 | C5 不得宣称快速重放自包含；若快速重放成为首发需求，必须合同升版裁决外存/payload/保留期。 | 留 C5/Z2 后升版。 |
| R26-Z1B-03 | OPEN_FUTURE | `artifact_approval.approved_builder_identity` 采用单 approval 单 builder 保守绑定。 | 单 approval 多 builder 见证模型暂不支持。 | 若未来需要多 builder，合同升版。 |
| R26-Z1B-04 | OPEN_FUTURE | `budget_usage` 1024 字节文本帽是草稿裁决，精确 usage schema 未定。 | C4 必须关闭精确 schema/帽语义并触发升版。 | 留 C4。 |
| R26-Z1B-05 | OPEN_OWNER | 完整信任链形成前的 load/authorization rejection 不产生 `step_receipt`。 | receipt 资格边界会影响审计完整性。 | 协调者复核确认或改合同。 |
| R26-Z1B-06 | DONE | `output_hash` 对 canonical outcome/typed error 字节的精确编码曾依赖 Z2。 | 2026-12-05 `logical-schemas-v2.md` v2-draft 已固定 closed branch/body schema 与 CBOR-array domain-separated preimage；production vectors 与独立 codec oracle 仍属 C6。 | Z2 后合同升版已完成；后续引用 v2-draft。 |
| R26-Z1B-07 | OPEN_FUTURE | digest/hash/fingerprint 采用 lowercase hex SHA-256 text/64；execution/approval/attestation id 采用 `uuid`。 | 这些是 v0-draft 物理表示裁决，不是上游明确要求。 | 后续合同评审确认。 |
| R26-Z1B-08 | OPEN_FUTURE | `status`/`build_status` 只做非空白约束，未定义状态机。 | 后续实施合同必须关闭状态枚举/迁移。 | 留 C 线。 |
| R26-Z1B-09 | OPEN_FUTURE | receipt writer 与 loader/execute_step 管理角色已裁决为不同角色，但权限未实施。 | C1 必须落实 GRANT/RLS/角色边界；当前只是逻辑合同。 | 留 C1。 |
| R26-Z1B-10 | RECORDED | v2 的 `output_commitment_contract` 是 receipt-only audit metadata，不是 cryptographic proof；receipt 不持久化 output bytes，数据库内不能重算自证。 | 审计者只能用它选择 hash-domain 解释规则；host 必须与 `output_hash` 在同一结算上下文写入。 | C1/C6：保持该边界；production vectors/codec oracle 不得把它误当诚实性证明。 |

## E. Z5 事务边界风险

| ID | 状态 | 问题 | 后续义务 | 初步处置方向 |
|---|---|---|---|---|
| R26-Z5-01 | OWNER_DECIDED | Z5 的 8 个 Q-new 设计空白已于 2026-12-05 由 owner-delegated Oracle 裁决并落入精确 overlay。 | 不阻塞 Z1a/Z1b；A2b/A4a 深入、A4b/A4c process 接缝、A6 acquisition/seal、retention/GC 与外部逆实施必须引用「v0-draft + 2026-12-05 owner-decision addendum」组合。 | owner 裁决已登记；不要在本文件复制问题正文；完整合同合并见 R26-Z5-07。 |
| R26-Z5-02 | OPEN_FUTURE | 合同含 19 条 N-Z5 新增裁决；它们不是三份设计稿原文事实。 | 下游引用 v0-draft 自动继承草案地位；owner 归并 Q-new/设计升版时必须重审影响面。 | 保持索引；A 线实施前逐条确认。 |
| R26-Z5-03 | DONE | “v0-draft 内容快照已冻结”容易被误读为语义终审冻结。 | 下游必须理解为：冻结的是 digest 快照，不是 owner 终审语义。 | 已完成：roadmap §0 与 `v26/README.md` 明示 digest 快照不是 owner 语义终审。 |
| R26-Z5-04 | RECORDED | `check_transaction_boundary_v1.py` 自述是 document-structure checker，不是 semantic proof。 | 结构机检 exit 0 不能证明事务语义正确，只证明 reviewable structure 完备。 | 不修复；后续评审不要过度宣称。 |
| R26-Z5-05 | RECORDED | Z5 Oracle lane 1 后半输出不完整；缺失章节未被当作证据。 | 不能把该 lane 当作完整双 lane 一致证明。 | 记录证据边界。 |
| R26-Z5-06 | DONE | Z5 session 开始时 Z0 前置 artifact 尚不存在，靠协调者人工发现并先补 Z0。 | 依赖纪律目前依赖人工谨慎，不是机器门禁。 | 已通过 roadmap §0 执行状态表处理；长期机器门禁仍非本里程碑范围。 |
| R26-Z5-07 | OPEN_FUTURE | owner-decision overlay 尚未逐字合并进完整 v1 合同正文、BNF、规则表、W1–W4 walkthrough 或 SQL 伪码。 | 若 A 线只读 v0-draft，会漏掉 Q-new operative semantics；但 Phase Z 收尾不要求立即完成该高风险大合并。 | A 线深入前完成完整 merged contract、重新登记 digest/版本签章并标注受影响 plan；当前只能引用 v0+overlay 组合。 |
| R26-Z5-08 | RECORDED | Q-new Oracle 证据是单详细 lane partial evidence，不是双 lane unanimous consensus。 | 不能把 owner-decision overlay 表述成双 lane 一致证明。 | 已在 Q-new canonical ledger、addendum、conformance/deviation 中登记；若发现冲突必须回 owner。 |
| R26-Z5-09 | OPEN_FUTURE | OD-Z5-3 观测域隔离、retention window、archive/tombstone 字节格式、owner 授权物理载体、外部对端证据格式尚未定义。 | 不能宣称逐逆 RetirementTx+最终 L-Unload 已被证明是论文 L-Unload 的物理精确 refinement。 | A 线实施/完整合并前补齐物理隔离与格式裁决；否则保持 conservative blocked/unknown 语义。 |

## F. Z4 epoch interrupt spike 残余风险索引（2026-12-05 补记）

本节只是**索引**：canonical 问题正文与关闭门槛以 `docs/reviews/v26-z4-epoch-interrupt-spike-deviation-ledger-2026-12-04.md` 同 ID 条目为唯一权威，此处一行式指针不得替代阅读台账。状态 token 沿用台账自身词汇（`OPEN_CRITICAL`/`OPEN_RELIABILITY`/`OPEN_OWNER`/`OPEN_ENABLEMENT`/`OPEN_SUPPLY_CHAIN`/`OPEN_TRANSFER`/`OPEN_REVIEW_RISK`/`RECORDED_*`），与本文件 A–E 节口径不完全相同，引用时不要混用。

阅读本节必须同时知道的上下文（2026-12-05 核实）：

- owner semantic/direction 已于 2026-12-05 解决（verbatim 原文在 `v26/designs/epoch-interrupt-decision-v1.md` §0.1）：普通库内执行为 coarse/nondeterministic/best-effort epoch interruption 且 fuel mandatory；backend-local epoch ticker 仅批准为 P0 设计方向；hard wall-clock 调用库内拒绝或路由到经独立验收的 external executor；nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。
- **生产实现/生产启用未批准**；下列 OPEN 条目是 P0 transfer/生产启用的前置 gate，不得把 owner direction 或 matrix `pass=38` 当作生产可信度。
- Z4 全部工件（`v26/z4/`、decision、两份 review）当前 **untracked 未提交**；证据 hash 是 working-tree/run-pinned fingerprint（台账 PROC-Z4-6）。
- 任何引用 Z4 最终矩阵的下游工作必须同时引用 PROC-Z4-1/2/3 的过程限制。

| ID | 状态 | 一行式索引（正文见台账同 ID） | 关闭责任 / 门槛 |
|---|---|---|---|
| DEV-Z4-7 | OPEN_CRITICAL | 无 overlapping concurrent backends 同时启用 epoch+fuel 的承重矩阵；design-only 预注册已在 `v26/z4/p0-supplement-design.md` §3 登记但未执行 | P0 transfer gate：单独授权后执行 matrix，或 owner 显式接受残余风险；design 不关闭 gate |
| DEV-Z4-8 | OPEN_CRITICAL | epoch/fuel 不唤醒 blocking host call；host import、compile/instantiation/serialization、outer SQL time 不在覆盖内 | P1/C4：host import 独立 interrupt-safe checkpoint/deadline 与 F2/F5 boundary；预算/审计另行实现 |
| DEV-Z4-9 | OPEN_CRITICAL | tight-loop `statement_timeout`、`pg_terminate_backend`、SIGTERM/fast-shutdown 未覆盖 | C4/P0 cancel matrix：预注册 destructive/controlled rows 补齐后再扩展语义 |
| DEV-Z4-10 | OPEN_CRITICAL | ticker spawn 后到 mask 安装前的 signal window 未关闭；design-only 预注册已在 `v26/z4/p0-supplement-design.md` §4 登记但未执行 | P0：spawning-thread pre-mask/inherited-mask 或等效设计 + 单独授权后执行专门 matrix；design 不关闭 gate |
| DEV-Z4-11 | OPEN_RELIABILITY | 无 ticker panic/heartbeat loss/pathological join/soak/高负载饥饿 matrix；destructive rows 样本量小 | P0/release gate：fault-injection/soak/load matrix；单次 clean rerun 不是长期可靠性证明 |
| DEV-Z4-12 | OPEN_OWNER | L4/L9 的 `before_shmem_exit`+JSONL 是 probe-only 观测通道，不是生产 hook/audit channel 批准 | owner/P0：批准生产 backend-exit hook、审计通道与等价真实 join 语义；join failure fail closed |
| DEV-Z4-14 | OPEN_SUPPLY_CHAIN | dev spike profile + offline candidate-local vendor patch + 精确钉死版本，不是生产 release profile/供应链批准 | release/owner：正式 vendor/lock/checksum 与 release profile 落地后重跑承重 matrix |
| DEV-Z4-20 | OPEN_TRANSFER | 任一版本/feature/trap policy/panic profile/tick interval/artifact identity 变化使证据不可直接转移 | release/owner：更新 engine fingerprint/trap-policy facts 并重跑 Z4 等价承重 matrix |
| DEV-Z4-23 | OPEN_ENABLEMENT | umbrella：owner resolution 仅批准 semantic/direction 与 P0 设计方向；生产实现/启用未批准，补证 gates 未关闭 | P0/release owner：生产启用前关闭 DEV-Z4-7/9/10/11/12/14/20 + PROC-Z4-2 independent review + ENV-Z4-4 repeatability 限制 |
| PROC-Z4-1 | RECORDED_OPEN_RISK | first failing L4/L8/L9、first L6 attempts、first manual/ticker incidents 的完整 first-attempt rows 不可重建；若干 pid/boot-specific exit JSONL 幸存但只是 partial raw evidence，且可能 commingled | independent reviewer/P0 owner：final narrow-spike pass 可维持但只视为 corrected-harness single-sample narrow evidence；exact first-failure root-cause classification 不得高保证引用 |
| PROC-Z4-2 | OPEN_REVIEW_RISK | 首次失败的 harness/probe defect 分类部分依据 transcript/checkpoint/partial artifacts；exact classifications not uniformly proven，其中 CTRL-PERSISTENT 最强、L6 non-injection 较稳，ticker/L4/L8/L9/artifact/L6 exact chain caveats 更强 | independent reviewer：采用 maintain+caveat；高保证/P0 引用必须携带 caveats，若需更高保证或有具体争议，targeted rerun 是显式下游 gate 决定 |
| PROC-Z4-3 | RECORDED_CORRECTED | clean rerun 前 runner 已修正为归档隔离；archive 只保存 clean rerun 前仍存在版本，不能恢复更早丢失版本 | 后续 runner：保持 run-id isolation/archive，不得复用或静默覆盖 evidence directories |
| PROC-Z4-9 | RECORDED_PROCESS | 2026-12-05 owner resolution provenance/scope：verbatim 在 decision §0.1；仅关闭 semantic/direction 与 hard-wall-clock routing policy，不批准生产实现/启用 | 引用 owner resolution 时必须同时引用 open enablement/contract/external-executor gates |
| PROC-Z4-10 | RECORDED_REVIEW | 2026-12-05 independent-review disposition：final narrow-spike pass may be maintained；narrow semantics 不要求 full repetition 或 mandatory targeted rerun | 下游必须同时引用 narrow validity 与 caveats；未来高保证/P0 repetition 是显式新 gate |
| PROC-Z4-11 | OPEN_PROCEDURE | corrected-runner future gate hazard：`artifact_hashes` 在 `harness-evidence.json` 写入前计算，未包含该文件 | 单独授权 runner change 修正 hash ordering/post-write artifact set 并重新验证 |
| PROC-Z4-12 | OPEN_PROCEDURE | corrected-runner future gate hazard：manual-control duration 读取 `elapsed_ms`，underlying fact 为 `duration_ms` | 单独授权 runner change 修正字段来源后再把 duration 用作 future gate |
| PROC-Z4-13 | OPEN_PROCEDURE | corrected-runner future gate hazard：ordinary `fail` rows 可能不影响 matrix process exit status；exit 0 单独不是 correctness gate | 修正 runner/gate 或同时要求 machine-count/per-state validation；既有 exit-0 只作本次 completion fact |
| ENV-Z4-1 | RECORDED_ENV | 全部证据为 macOS arm64 + copied scratch PostgreSQL 18.4/私有 socket；不得外推 Linux 或生产平台 | owner/platform gate：Linux/生产平台纳入须独立 matrix 与平台审批 |
| ENV-Z4-4 | RECORDED_ENV | 样本量小、host load 未受控、单次 clean rerun；timing 落宽窗口，不是精确 deadline/性能测量 | reliability/performance gate：精度/性能结论须受控重复 matrix 与负载模型 |

---

## Oracle 处置结论摘要（2026-12-04）

Oracle 双 lane 均完成；一致采纳的共同结论是：流程/文档风险现在处理，owner 语义裁决不处理，Z1a/Z1b 由协调者补交两个独立 milestone commit。实际执行结果：

- Z1a milestone commit：`6c0e619 v26: add z1a wit and abi contract harness`；
- Z1b milestone commit：`a26c04f v26: add z1b core schema contract harness`；
- Z5 closeout commit：`2e80963 v26: add z5 transaction boundary closeout`；
- 四 gate frozen/structural 复跑全绿，`uv.lock` 前后无变化；
- 未采纳 lane 1 的 `.gitattributes merge=union` 建议：它不能防止 uv 写入，且可能掩盖冲突；
- 未采纳修改历史 plan 首页的建议：plan 保留历史规格，实时状态集中在 roadmap 与 `v26/README.md`。

实施中新增证据：Z1b README 是 digest 输入；曾因加入 frozen 说明使 digest 从 `89f3582e…` 漂移到其他值，已撤回该编辑并复跑确认 digest 恢复。后续不得把 digest 输入文件当普通说明文档随意编辑。

---

## 当前建议的处理顺序（Oracle 后）

1. 当前可独立处理的流程项已处理：Z1a/Z1b 独立 milestone commit、Z5 closeout、uv.lock frozen 防护、状态入口、`host_probe` 精确排除。
2. `OPEN_OWNER` 项继续保留给 owner/协调者，尤其 Z5 8 个 Q-new、Z1a 保留字口径、Z1b receipt 资格边界。
3. `OPEN_FUTURE` 项不提前实现；C1/C4/C5/Z2/Z3/Z4/A 线触发时从本表对应 ID 接续。
4. 后续 agent 开工前先读 roadmap §0、本登记表、对应 milestone deviation ledger；不要按历史 plan 首页“未开工”重启工作。
