# v26 风险登记 — Z0 / Z5 / Z1a / Z1b 四会话整理

日期：2026-12-04 · 状态：**Oracle 处置后更新版** · 范围：只覆盖指定四个 session 暴露的问题与其直接下游义务；不是 v26 全量风险模型。

## 使用纪律

1. 本文件是后续 agent 的**必读风险提示**，不是设计语义权威。设计/合同语义仍以 `docs/designs/**`、`v26/designs/**`、`v26/contracts/**` 与 roadmap 为准。
2. Z5 的 8 个设计空白以 `v26/contracts/transaction-boundary-v1-q-new.md` 为唯一 canonical 台账；本文件只索引其存在与 blocking 时点，不复制一份会漂移的问题正文。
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
| R26-Z1B-06 | OPEN_FUTURE | `output_hash` 对 canonical outcome/typed error 字节的精确编码依赖 Z2。 | Z1b 只固定非空 digest 形状，不固定编码字节。 | 留 Z2 后合同升版。 |
| R26-Z1B-07 | OPEN_FUTURE | digest/hash/fingerprint 采用 lowercase hex SHA-256 text/64；execution/approval/attestation id 采用 `uuid`。 | 这些是 v0-draft 物理表示裁决，不是上游明确要求。 | 后续合同评审确认。 |
| R26-Z1B-08 | OPEN_FUTURE | `status`/`build_status` 只做非空白约束，未定义状态机。 | 后续实施合同必须关闭状态枚举/迁移。 | 留 C 线。 |
| R26-Z1B-09 | OPEN_FUTURE | receipt writer 与 loader/execute_step 管理角色已裁决为不同角色，但权限未实施。 | C1 必须落实 GRANT/RLS/角色边界；当前只是逻辑合同。 | 留 C1。 |

## E. Z5 事务边界风险

| ID | 状态 | 问题 | 后续义务 | 初步处置方向 |
|---|---|---|---|---|
| R26-Z5-01 | OPEN_OWNER | Z5 有 8 个 Q-new 设计空白，canonical 台账在 `v26/contracts/transaction-boundary-v1-q-new.md`。 | 不阻塞 Z1a/Z1b；但 Q-new-Z5-3 建议尽早，Q-new-Z5-2/1 阻塞 A2b/A4a 深入，Q-new-Z5-7 阻塞 A6，Q-new-Z5-8 阻塞外部逆实施。 | owner 分批裁决；不要在本文件复制问题正文。 |
| R26-Z5-02 | OPEN_FUTURE | 合同含 19 条 N-Z5 新增裁决；它们不是三份设计稿原文事实。 | 下游引用 v0-draft 自动继承草案地位；owner 归并 Q-new/设计升版时必须重审影响面。 | 保持索引；A 线实施前逐条确认。 |
| R26-Z5-03 | DONE | “v0-draft 内容快照已冻结”容易被误读为语义终审冻结。 | 下游必须理解为：冻结的是 digest 快照，不是 owner 终审语义。 | 已完成：roadmap §0 与 `v26/README.md` 明示 digest 快照不是 owner 语义终审。 |
| R26-Z5-04 | RECORDED | `check_transaction_boundary_v1.py` 自述是 document-structure checker，不是 semantic proof。 | 结构机检 exit 0 不能证明事务语义正确，只证明 reviewable structure 完备。 | 不修复；后续评审不要过度宣称。 |
| R26-Z5-05 | RECORDED | Z5 Oracle lane 1 后半输出不完整；缺失章节未被当作证据。 | 不能把该 lane 当作完整双 lane 一致证明。 | 记录证据边界。 |
| R26-Z5-06 | DONE | Z5 session 开始时 Z0 前置 artifact 尚不存在，靠协调者人工发现并先补 Z0。 | 依赖纪律目前依赖人工谨慎，不是机器门禁。 | 已通过 roadmap §0 执行状态表处理；长期机器门禁仍非本里程碑范围。 |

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
