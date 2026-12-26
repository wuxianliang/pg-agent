---
id: v29-fb-prestart-preparation
type: prestart-checklist-runbook
status: superseded_historical_note
date: 2026-12-15
prepared_at: 2026-12-15T20:00:08+08:00
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 FB 开工前 checklist / runbook

状态：**umbrella_authorized / not_activated / activation_pending_preconditions**。本 runbook 只做准备；不表示任何验证、audit、spike、数据库动作或实施已执行。

## 1. 开工顺序

状态机核对：`umbrella_authorized` 只表示 owner 原则授权；`not_activated` 表示尚未开工；`activation_pending_preconditions` 表示仍缺 exact activation record/即时确认/fixture digest/no-go 前置；`decision_evidence_pending` 表示 batch-2 或具体 change batch 仍缺证据与独立裁决；`not_authorized` 只用于真正越权/范围外动作。

0. **Stop/check**：确认 owner umbrella authorization、pre-decision input bundle、verification plan、path matrix digest `74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3` 与 action-specific activation record 均齐全；读取 `docs/reviews/v29-fb-batch1-decision-bundle-digest-2026-12-15.txt`，现场重算 decision record/current preparation artifact hashes 与 canonical decision bundle digest，全部一致才继续；否则停止。
1. **INV-OFFLINE**：先完成 offline target inventory assessment；只整理书面/离线输入，不连接 live target。
2. **HIST-REVAL**：独立复验 exact historical commit/snapshot/evidence，分离 historical schema validity/authenticity/current regression/owner signoff 四类结论。
3. **foundation-v2 prerequisite track**：按激活顺序准备 `MIG-DRYRUN`、FV2-STATIC、FV2-PROFILE、FV2-REGRESSION、FV2-NONFILE、G1R-SCOPE、G1R-RUNNER、G1R-SESSION。
4. **batch-2 input track**：仅在各自 activation 后执行 W1-ABI、DIG-SECTION、DIG-SURFACE、CBOR-GOLDEN synthetic spikes 与 audit 缺口整理。
5. **review/signoff**：所有 raw evidence 先私有保存，再生成 public-safe report；独立 review 与 owner signoff 另行进行。

## 2. Target audit 准备

- 只准备 inventory template、owner/operator target 清单请求、exclusion reason 栏位、completeness evidence 栏位、pseudonym/owner-label 规则。
- 不收集 DSN/host/port/password，不连接 live managed/persistent/manual/production target。
- inventory completeness 不能证明时，overall 永远 `not_proven`；in-place amendment fail-closed。
- live read-only audit 是未来独立动作，必须另有 action-specific activation。

## 3. Scratch 准备

common scratch prefix：`v29/.scratch/fb-batch1-2026-12-15/`。当前**不创建**。 activation 后每个子项只使用自己的 exact scratch root；开工前检查：

```text
path does not exist OR is explicitly empty disposable scratch owned by this subscope
no symlink component
mode 0700 for directories, 0600 for private files
no provider keys or PG* connection variables in child environment
no managed target registration
no reuse across subscopes
cleanup only applies to this subscope-owned disposable scratch
harness/fixture creation is allowed only inside the activated subscope scratch root; digest them before any verification execution; never create repository source implementation
```

## 4. 路径矩阵摘要

canonical path matrix digest：`74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3`。全量 canonical rows 在 `docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md` §2。摘要：

| operation | allowed path class |
|---|---|
| R | input bundle/authorization/verification plan 与 activation record 中 exact rows |
| C | 子项 scratch root、scratch 内 exact harness path、`fixtures/` 与 fixture manifest、raw evidence JSON、public-safe report exact path |
| M | none（本准备包不允许修改仓库输入、SQL、migration、frozen contract 或历史 evidence） |
| D | 仅子项独占 disposable scratch root；不得清理已有数据库、历史 evidence 或外部对象 |

## 5. No-go gates

任一条件成立即停止：

- exact input digest、tool/commit identity、harness/fixture identity、scratch/report path 任一缺失或 mismatch；decision record current hash、任一 preparation artifact hash 或 detached decision bundle digest 重算不一致；
- scratch root 已存在非空、跨子项复用、含 symlink 或无法设置私有权限；
- 需要外部网络、真实 provider、live target connection、production write 或 destructive cleanup 但无单独即时 owner confirmation；
- 需要修改 frozen contract、SQL、migration、signed evidence 或 P1/P2/P4/P5/0006 implementation；
- 报告路径不是 verification plan/path matrix 中的 exact row，或报告需要包含 secret、DSN、prompt/content/reasoning、artifact bytes 或业务行内容；
- 第二批 decision 需要 target audit/spike 结果但对应报告不存在、不完整或结论不是证据支持。

## 6. Action-specific activation 模板

```yaml
activation_id: ACT-FB-<UTC-date>-<seq>
activation_requested_at: <rfc3339>
owner_umbrella_reference: docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md
owner_immediate_confirmation: <pending-required exact quote/timestamp>
scope_id: <INV-OFFLINE|HIST-REVAL|MIG-DRYRUN|FV2-*|G1R-*|W1-ABI|DIG-SECTION|DIG-SURFACE|CBOR-GOLDEN|other>
exact_input_digest: <required>
path_matrix_digest: 74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3
approved_paths: <exact rows>
operator: <required>
tool_commit_or_digest: <required>
harness_fixture_identity: <required-or-not-applicable>
harness_fixture_digest: <pending-until-created-in-scratch-then-required>
decision_record_sha256: <recomputed-and-matched-to-detached-artifact>
decision_bundle_digest: <recomputed-and-matched-to-detached-artifact>
scratch_root: <exact-or-none>
report_path: <exact-or-none>
side_effect_class: <none|filesystem-scratch|database-scratch|live-target-read|production-write|network|provider|destructive>
preconditions_checked: []
no_go_gates_clear: <true|false>
expires_at_or_condition: <required>
result_status: <not_activated|activated|completed|failed|aborted>
```

## 7. 当前状态确认

本 checklist 创建时没有执行：测试、数据库连接、migration、target audit、spike、网络访问、provider 调用、SQL/migration/frozen contract 修改、git commit。
