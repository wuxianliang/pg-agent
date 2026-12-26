---
id: v29-g1r-scope-matrix-snapshot
type: scope-matrix-snapshot
status: superseded_historical_note
date: 2026-12-15
source: docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md §4
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 G1-R scope matrix snapshot（canonical section）

状态：**prepared / snapshot-only**。本 artifact 固定 decision record §4 的 exact scope matrix 文本，用于避免把 `docs/reviews/v29-g1-r-conformance-matrix.md` 整文件 digest 误当作 §4 scope matrix digest。它不是测试、验证、owner signoff 或 gate pass。

canonical section digest 计算方式：UTF-8 bytes of the exact fenced block below, LF line endings, including the final LF after the last table row; 不包含本文件 frontmatter/说明文字/fence 自身，也不包含最后一个 table row 之后、下一节标题之前的空行。

scope_matrix_canonical_sha256: `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`

```markdown
## 4. G1-R scope matrix

下表是采纳 G1-R 为过渡底座时必须逐项审查的范围。`包含` 只表示可作为 candidate mechanism 进入 foundation-v2 评估，不表示已经 owner-approved 或 gate pass。

| 项 | 具体对象/路径 | 包含/排除 | 处置与边界 |
|---|---|---|---|
| data-driven migration catalog/registry | `v29/migrations.py` 的 `MIGRATION_CATALOG`、`RegistrarBinding`；`v29/cordis/migrations.py`；`v29/exec/migrations.py` | **包含** | 作为过渡承载机制评估；catalog 认识 v6/v7 不等于授权应用 v6/v7 |
| sparse ledger 与依赖拓扑 | `_validate_ledger`、`_application_order`、dependency metadata | **包含** | 可评估 sparse hole/missing dependency/object-marker fail-closed；不授权任何新物理 migration |
| profile/evidence 分离 | 默认 v2 与 `--profile g1-r` v3 receipt/coverage | **包含但限过渡** | v3 仍沿用 G1 5/8/35 分区；foundation-v2 必须新建 schema/domain/profile |
| versioned stub policy | `G1_FAIL_CLOSED_STUB_POLICY`、34 个旧 stub body | **包含** | 旧 stub 逐字节不变；新 sparse step 不受旧 policy 误约束 |
| frozen runner registry | `_load_step_registry(profile="g1")`、`_g1_registry_view`、`v29/g1_vector_runner.py` | **包含** | 只固定 G1 closed-vector regression；live sparse registry 不得改变历史五向量 |
| session G1/G1-R test profile | `v29/tests/test_session.py` default inert profile 与 `--profile g1-r` structural profile | **包含** | 是测试/结构约束，不是 G4 runtime 实现或 gate pass |
| contract/companion validator regression tests | `v29/tests/test_contracts.py` | **包含为 candidate regression/validation tests** | 承载 companion pins、v2/v3 validator shape、sparse negatives 与 frozen registry assertions；只作回归/负例证据，不产生 gate credit |
| G1 vector runner regression gate | `v29/tests/test_g1_vector_runner.py` | **包含为 historical regression gate** | 承载 G1 五向量 runner regression 与 frozen runner behavior 断言；结果必须标为 `historical_regression`、`credit=none` |
| Cordis 四 Protocol | `CordisCommandPort`、`CordisQueryPort`、`CordisDriverPort`、`CordisSessionCommandPort` in `v29/cordis/ports.py` | **包含为类型骨架** | 纯 Protocol、无连接、无表写授权；不是 G2 command/business implementation |
| README | `v29/README.md` G1-R addendum 与命令说明 | **包含为 candidate 文档** | 明确非 signoff；不得改写为 gate pass |
| G1-R 评审工件 | `docs/reviews/v29-g1-r-conformance.md`、`-conformance-matrix.md`、`-deviation-ledger.md` | **包含为 candidate evidence/review** | 不回写 G1 signoff，不关闭 D2/D4–D10 |
| `schema_v2.sql` | 未来 Cordis G2 schema artifact | **排除** | 当前不存在已授权 artifact；不得借 G1-R 创建或注册实施 |
| G2 业务实现 | lifecycle/inverse/events/scanner、command 实现、reconcile/event/dedupe 等 | **排除** | 属 G2 change batch；G1-R 不得夹带 |
| 已签 schema/contract 业务语义 | `v29/cordis/schema_v1.sql`、`v29/exec/schema_v1.sql`、`v29/contracts/envelope.py`、`v29/exec/seam.py` | **排除修改** | 只作历史/回归输入；修补必须走新 artifact 或 errata/v2 |
| runtime 业务实现 | `v29/runtime/session.py`、`worker.py`、`gateway.py` 实质 G4 改造 | **排除** | 只允许 session test profile 的结构性检查演进 |
| Wasm artifact/executor | future/absent implementation tree `v29/wasm/**`（当前不存在；此处不是现存路径事实）、future executable version 6 implementation（当前缺席；implementation `decision_evidence_pending`/`activation_pending_preconditions`）、`0006` amendment | **排除** | 属 0006/Wasm v3+ batch 与独立 owner 裁决；G1-R 不得把该未来树或未来 executable 当作已有实现引用 |
| production/manual target 修改 | 任何持久数据库、生产库、手工数据库 | **排除** | 当前第一批不激活 live target connection；未来 live read-only audit 属 umbrella 原则范围但仍需独立 decision/evidence/activation；禁止写 |
```
