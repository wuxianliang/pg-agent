---
id: v29-wasm-abi-spike-v1
type: spike-plan
status: DRAFT / technical proposal only / no separate owner authorization required
target_design: >-
  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
  §6.1–§6.2、§7.1–§7.3、§13 G5/G7；仅列为可能受影响章节，不提出替换文本
oracle_ids: [W1]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - repository-design-sections-checked
    - external-reference-code-and-version-behavior-unverified
depends_on: []
blocks: [future-W1-ABI-change-package, any-InstancePre-sharing-delta]
owner_decisions: [OD-P3-1, OD-P3-2, OD-P3-3, OD-P3-4]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 Wasm resource ABI spike v1（spike-only 草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件只提出实验计划，不授权实施，不定稿 ABI。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §6.1/§6.2、§7.1–§7.3、§13 G5/G7。  
关联：`docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` INV-W2；P1 在 P3 证明前禁止共享 `InstancePre`。

## 1. Scope / Non-scope

W1 只回答六个实验问题：

1. 同步 `HostWithStore` pipeline 是否可行；
2. host 预注入 resource 的可行时机；
3. borrow 在 guest→host→guest reentry 中的实际行为；
4. Rust 与至少一种非 Rust guest 的 bindings 是否可走通；
5. drop、replay、revocation、跨 attempt 复用和伪造 index 的 abuse matrix；
6. `InstancePre` 是否能被证明不携带 attempt 可变状态。

可能受影响的主设计章节仅作只读引用：§6.1 WIT/ABI、§7.1 capability handle、§7.2 query handle、§7.3 reentry，以及 §6.2 fresh runtime。P3 不提出这些章节的拟替换文本，不决定 `u64` 是否最终改为 WIT `resource`，不改变 G5/G7 当前门槛。

## 2. Normative delta

**无 ABI normative delta，也不新增独立规范。** 以下仅复述并引用 P1 INV-W2（fresh mutable layer）、INV-W6（host-mediated query boundary）与 INV-W10 第 5 项（digest 输入）的草案边界，作为本实验的安全约束；若 owner 批准后的 P1 文本变化，实验记录必须跟随重新评审：

> 无论 spike 结果如何，resource/table index MUST NOT 进入 evidence、receipt 或 digest；host 对每次 imported call MUST 按当前 attempt、epoch、revocation generation 和剩余 budget 重验，resource 存在或通过类型检查不构成授权。

实验记录使用 host 侧权威身份（例如 `attempt_id`、预注册 `query_id`、`capability_grant_id`、`approval_ref`、`revocation_generation`、`policy_digest`）和语义 digest，不记录 Store-local index 作为证据身份。

### 2.1 实验共同设置

- 在实验开始前生成独立 lock，记录 Rust target、`wasmtime`、`wit-bindgen`、`wasm-tools`、C17 工具链及所有 integrity hash；报告实际版本，不借本计划预设版本号。
- 使用同步 PostgreSQL backend 形状的 host harness；需要验证真实 PG 错误/reentry 时，才在 disposable PostgreSQL 18.4 scratch 中运行。不得引入 component-model-async executor 作为“同步可行”的证明。
- 所有 guest 默认 WASI-off、无网络/文件/env/PG 凭据；测试只使用 synthetic data 和显式有限 budget。
- 每个 case 记录 build/run 环境、精确输入、实际 trap/error、host 重验次数、backend 后续健康调用和产物 digest。
- 结论只取 `GO` / `NO-GO` / `INCONCLUSIVE`；缺少证据、版本漂移或不可复现均为 `INCONCLUSIVE`，不得按成功解释。

### 2.2 S1 — 同步 `HostWithStore` pipeline

**问题**：锁定版本下，host state、`ResourceTable`、sync imports 与 component export 能否在无 async executor 的条件下组成完整调用链？

**方法**：建立最小 host-owned resource 与 bytes 输入/输出 probe；同步 instantiate、调用 export、执行 host import、返回结构化结果；分别覆盖 Ok、guest trap、host typed error 和 budget meet。连续运行 100 个 fresh attempt，并并发运行相互隔离的 backend harness。

**可测量退出标准**：

- Rust host 与 guest 均以锁定版本复现构建；调用链不使用 component-model-async；
- 100/100 顺序 attempt 得到预期结果，无 deadlock、uncontained panic 或残留 resource；
- 并发 case 不共享 Store/ResourceTable/WASI 状态，后续健康调用成功；
- 任一项不能复现则 S1=`NO-GO` 或 `INCONCLUSIVE`，不得转入 ABI 定稿。

### 2.3 S2 — host 预注入时机

**问题**：host 能否在 guest 第一次需要 handle 前，把绑定当前 attempt 的 host object 放入同一个 `ResourceTable`，并保证导出调用/host import 解析到同一对象？

**方法**：对候选创建时机逐一实验：instantiate 前准备 host state、instantiate 后/export 前创建、首次 import 惰性创建。记录每种顺序的实际 API 可行性和 host 重验结果；不预设 export 必须接收 resource 参数。

**可测量退出标准**：

- 至少一种顺序可在首次 guest 使用前完成 host 创建，且对象绑定 principal、run/effect/attempt、fiber/episode、epoch、allowed op、resource scope、expiry、budget、revocation generation；
- 两个 attempt 的 host object 不共用身份；旧 attempt replay 在 action 前被拒绝；
- 若只能惰性创建，报告明确其授权检查点与竞态窗口，不能宣称“预注入”成立；
- 全局 bearer-token map 或仅按 guest 提供 index 查权的结果判 `NO-GO`。

### 2.4 S3 — borrow reentry

**问题**：嵌套 guest→host→guest 调用中，borrow 生命周期、host object 所有权、budget meet 和错误返回是否保持？

**方法**：构造一层嵌套与配置上限处嵌套；覆盖 parent/child 使用同类型不同对象、child 错误、parent 在 child 返回后再次使用 borrow、超深度、预算收窄和 revocation 在嵌套间变化。

**可测量退出标准**：

- 每个 borrow 只在声明 scope 内可用；scope 后使用、超深度和 revoked child 均在副作用前拒绝；
- child 用量计入 parent，effective budget 取 meet；child typed error 不伪装 parent success；
- 无 reentry deadlock、跨对象类型混淆或 PG/Rust 栈错误穿透；
- 真实同 backend 矩阵未完成则 S3=`INCONCLUSIVE`，host import 保持关闭。

### 2.5 S4 — 跨语言 bindings

**问题**：至少 Rust 与一种非 Rust guest 是否能生成并调用同一实验 resource surface？

**方法**：Rust 为必需；C17 为首选非 Rust probe。JS/TS 可另作观察项，但不以 C17 结果推断 JS/TS 可行性，也不把本 spike 当作 G6 语言门槛。每个语言执行相同 bytes envelope、borrow 调用和 abuse 子集。

**可测量退出标准**：

- Rust 与至少一种非 Rust guest 都完成构建、调用和 negative cases；报告各自 bindgen/toolchain 精确版本与生成物；
- 两种 guest 对同一 host 权威上下文产生相同语义 digest，digest 不含 handle index；
- 非 Rust 路线不能复现时，跨语言问题为 `NO-GO`/`INCONCLUSIVE`，不得只凭 Rust 成功宣称 W1 跨语言可行；
- JS/TS 若另行失败，只登记为 G6/W1 风险，不扩大本 spike 的首发语言范围。

### 2.6 S5 — Resource abuse matrix

**问题**：runtime 类型检查与 host 重验组合能否拒绝所有已知 handle 滥用？

**方法**：逐项执行下表，并区分 runtime canonical trap、host typed deny 和测试夹具错误。每个 negative case 后运行健康 attempt，确认无 backend 污染。

| Abuse case | 操作 | 合格结果 |
|---|---|---|
| forged index | guest 猜测/伪造底层整数 index | runtime 或 host 在 action 前拒绝；无授权扩大 |
| wrong resource type | 将 capability handle 用作 query handle 或反向使用 | 类型/authority 检查拒绝 |
| duplicate drop | 对同一 own test handle 重复 drop | 可预测 trap/deny；不影响其他 handle |
| use after drop | drop 后 invoke/query | fail-closed；无 action |
| same-attempt replay | 同一 attempt 重放已消费/过期语义 | 按 host generation/expiry 规则拒绝 |
| cross-instance | 在另一 component instance 重放 index | 新实例无权限；无跨表解析 |
| cross-Store/cross-attempt | 新 Store/attempt 使用旧 index 与旧上下文 | host attempt/epoch 重验拒绝 |
| revocation | 创建后提升 revocation generation 再调用 | 旧对象在 action 前拒绝 |
| budget shrink | 创建后缩小 cap/deadline | 新 meet 生效，不沿用创建时较大预算 |
| nested borrow escape | child 保存并在 scope 后使用 borrow | runtime/host 拒绝；parent 权限不被复制扩大 |

**可测量退出标准**：矩阵每格都有实际结果和后续健康证明；任何一格出现未授权 action、证据包含 resource index 或 backend 污染，S5=`NO-GO`。

### 2.7 S6 — `InstancePre` 无状态证明

**问题**：在锁定 Wasmtime 版本与指定构建配方下，共享 `InstancePre` 是否携带任何 attempt、Store、WASI、resource、revocation、budget 或 guest-visible 状态？

**方法**：结合锁定版本的 API/实现审计与 runtime probe；连续和并发 attempt 分别改变 guest memory、WASI 测试状态、resource table、epoch/fuel、revocation generation 和 principal，检查 `InstancePre` 本身及其闭包/配置捕获。与共享 immutable `Component` 的基线对比，不把性能改善当作无状态证据。

**可测量退出标准**：

- 报告列出 `InstancePre` 创建时捕获的完整字段/闭包与锁定源码依据；
- 所有 attempt 仍新建 Store/Instance/ResourceTable/WASI ctx；跨 attempt probe 零状态残留，并发 probe 零串扰；
- 每次实例化后 host 重新注入当前 attempt/epoch/revocation/budget，旧上下文不可恢复；
- 只有上述全部成立才可报告“在本锁定版本与配方下获得无状态证据”。结论不自动允许 P1 共享，仍须另提 core delta 与 owner 决策；任何未知均按不可共享处理。

## 3. Schema / authority-matrix delta

无。P3 不创建 catalog、approval、capability 或 receipt 表，不新增 role/GRANT，不修改 `0006_wasm`。实验只使用 disposable scratch 和合成身份；若临时表不可避免，必须位于独立 scratch database，不作为 V29 migration 或权威设计产物。

## 4. Conformance vectors（全部 candidate）

以下只是未来 G5/G7 的候选输入，**不是 gate 要求，也不是已通过向量**。

| Candidate vector ID | Gate（candidate） | 来源实验 | 候选通过条件 |
|---|---|---|---|
| P3-CAND-G5-SYNC-001 | G5 candidate | S1 | 100 个同步 fresh attempt 无 async、无状态残留，后续健康调用成功 |
| P3-CAND-G7-INJECT-001 | G7 candidate | S2 | host 在首次 guest 使用前建立当前 attempt 对象；replay 拒绝 |
| P3-CAND-G7-REENTRY-001 | G7 candidate | S3 | nested borrow scope、budget meet、typed error 与 revocation 全矩阵符合预期 |
| P3-CAND-G7-BINDINGS-001 | G7 candidate | S4 | Rust+至少一种非 Rust guest 同语义执行，digest 与 index 无关 |
| P3-CAND-G7-ABUSE-001 | G7 candidate | S5 | 十类 abuse 全部拒绝，无未授权 action，后续健康调用成功 |
| P3-CAND-G5-INSTANCEPRE-001 | G5 candidate | S6 | 指定版本/配方下无状态证据完整；并发/跨 attempt 零串扰 |

## 5. Exclusions / no-go

- 不写 WIT 定稿，不提出 §6.1/§7.1/§7.2/§7.3 的替换文本，不决定 package/world/version 号。
- 不把 resource 描述成密码学 token、绝对不可伪造或天然带业务 expiry/revocation。
- 不使用 component-model-async 结果证明 PG backend 同步 pipeline。
- 不把 wasm-sql 的 arbitrary SQL/pool/transaction、Wassette 的 MCP 控制面或外部项目行号当作 V29 证明。
- 不让 resource index 进入 evidence/digest，不以 runtime 类型检查替代 host 每次授权重验。
- 不开放生产 host import，不创建 PG credential、raw SQL、独立 connection/transaction 或数据库写能力。
- 不顺带完成 W4 surface digest、W5 policy、W8 MCP、W11 cursor 或 W12 composition。
- P3 的任何结果都不自动修改 P1；尤其不自动解除 `InstancePre` 共享禁令。

## 6. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞？ |
|---|---|---|---|---|---|
| OD-P3-1 | 是否授权执行本 spike 及使用独立 scratch 路径 | 授权；修改范围；暂不执行 | 仅授权 disposable scratch，不授权生产源码/SQL | owner 决策记录 | 是，阻塞实验开始 |
| OD-P3-2 | 非 Rust 首选probe失败时是否增加 JS/TS 实验 | 增加；记录失败并停止 | 先完整记录 C17，再由 owner 决定是否增加，避免范围蔓延 | S4 报告 | 阻塞跨语言 GO，不阻塞其他实验报告 |
| OD-P3-3 | S6 有利结果是否允许共享 `InstancePre` | 另提 core delta；继续禁止 | 继续禁止，等待独立审计和 owner 决策 | S6 证据包 | 是，P3 本身无权解除 |
| OD-P3-4 | spike 后是否起草 W1 ABI 变更包 | GO 后起草；NO-GO/INCONCLUSIVE 不起草 | 只对全部关键问题 GO 的锁定版本组合起草 | S1–S6 总结 | 是，阻塞未来 W1 包 |

## 7. Definition of done

### 7.1 计划草案 DoD

- 六个问题均有方法、量化退出标准和 candidate vector；没有任何 ABI 替换文本。
- 明确 Rust+至少一种非 Rust guest、十类 abuse、同步 pipeline 和 `InstancePre` 证明边界。
- 报告与 scratch 产物路径如下，当前均未创建：
  - 实验工作区：`v29/.scratch/wasm-abi-spike-v1/`；
  - 原始结果：`v29/.scratch/wasm-abi-spike-v1/results/`；
  - spike 报告：`docs/reviews/v29-wasm-abi-spike-v1-report.md`；
  - 若 owner 允许保留最小回归夹具，未来单独授权路径，不在本草案预先扩张 G5/G7 文件清单。
- 本文件没有声明任何实验已执行或通过。

### 7.2 未来实验完成 DoD（不是当前状态）

- 锁定工具链、源码/digest、命令、原始结果和清理证据齐全；每个 case 可独立复现。
- S1–S6 均给出 `GO`/`NO-GO`/`INCONCLUSIVE`，负面结果同样保留。
- 报告逐项回答 host 注入、reentry、bindings、abuse 和 `InstancePre`，不含 secret、prompt/content 或 Store-local index 证据身份。
- 只有报告评审和 owner 后续决策才能开启 W1 ABI 变更包或 `InstancePre` 共享 delta。

## 8. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | 初稿：仅 W1 spike；六项可测量实验、候选 G5/G7 vectors、scratch/report 路径和 P1 保守依赖。 |
| 2026-12-15 | 修订：将唯一实验安全约束明确改为 P1 引用/复述，并补齐 OD-P3-1…4 frontmatter。 |
