---
id: v29-fb-batch1-owner-authorization
type: owner-authorization-record
status: superseded_historical_note
date: 2026-12-15
recorded_at: 2026-12-15T20:00:08+08:00
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 FB batch-1 owner umbrella authorization record

## 1. Owner 原话与时间

- 记录时间：`2026-12-15T20:00:08+08:00`
- owner 原话（逐字引用）：「我授权全部未授权事项，你做好记录和开工前的准备。」

## 2. 解释边界

状态机（与 decision record / verification plan 一致）：

- `umbrella_authorized`：owner 已给出原则授权/授权意向；它不是 evidence、不是 activation、不是 gate pass。
- `not_activated`：范围已被 umbrella 覆盖，但尚未开工。
- `activation_pending_preconditions`：仍等待 exact activation record、即时 owner confirmation、tool/input/harness/fixture digest 或 scratch/no-go preconditions。
- `decision_evidence_pending`：batch-2 或具体 change batch 仍等待 target audit/spike/verification evidence 与独立裁决；不得写成已批准。
- `not_authorized`：只用于真正越权或范围外动作；不得用它描述已被 umbrella 覆盖但尚未激活的事项。

本文件把上述原话记录为 **owner umbrella authorization / authorization intent**：授权完成记录、清单、manifest、verification plan、prestart checklist 等开工前准备，并允许第一批 OD-FB-01/02/07 在 decision record 中记为 `approved_with_conditions` 的准备级授权。它不是 target audit/spike/test/migration 已经完成的事实，也不是第二批 OD-FB-03/04/05/06 的最终决定。

## 3. 授权伞范围

在本 umbrella authorization 下，仅完成：

1. 填写 batch-1 decision preparation record 与精确状态；
2. 建立 pre-decision input bundle manifest 与 canonical digest；
3. 建立 OD-FB-07 exact verification plan，全部子项保持 `prepared/not_executed`；
4. 建立开工前 checklist/runbook、路径矩阵和 action-specific activation 模板；
5. 建立 detached digest artifact，避免 decision bundle digest 自引用。

## 4. 证据边界

- Oracle export 是 AI technical adjudication/review，不是 human owner signoff。
- 本准备包没有运行测试、没有连接数据库、没有访问网络/provider、没有修改 SQL/migration/frozen contract、没有提交。
- target audit、historical independent revalidation、`MIG-DRYRUN`、foundation-v2 verification subscopes 与四个 synthetic spikes 全部仍是 `prepared/not_executed`。
- 第二批 OD-FB-03/04/05/06 仍 evidence-gated/pending；不得以本 umbrella authorization 倒填为已批准。

## 5. 高风险事项的状态归属

下列事项处于 owner umbrella authorization 的原则覆盖范围内，但其具体执行仍是 `decision_evidence_pending` 和/或 `activation_pending_preconditions`：production write、destructive cleanup of existing objects/evidence、live managed/persistent/manual/production target connections、真实 provider、外部网络、executable schema/migration implementation、P1/P2/P4/P5 implementation、`0006_wasm.sql` amendment、version 6/7 target apply、algorithm freeze、gate pass。

action-specific activation 与即时 owner confirmation 是执行控制，不是否定 owner umbrella authorization。只有越过 owner umbrella、公共 change flow、exact path matrix 或 evidence-gated decision 范围的动作（例如绕过流程改写已签历史、伪造 evidence、泄露 secret、把未验证内容声称 gate pass）才是 `not_authorized`。batch-2 OD-FB-03/04/05/06 仍不得因本 umbrella authorization 写成已批准。

## 6. Activation 要求

即使存在 umbrella authorization，任何高风险或副作用动作在具体执行前仍必须具备 action-specific activation record，并保留即时确认字段。最低字段：

```yaml
activation_id: <required>
activation_requested_at: <rfc3339>
owner_immediate_confirmation: <pending-required>
scope_id: <exact verification/change scope>
exact_input_digest: <sha256-or-canonical-digest>
approved_paths: <exact path matrix rows>
operator: <required>
tool_commit_or_digest: <required>
scratch_root: <exact-or-none>
report_path: <exact-or-none>
side_effect_class: <none|filesystem-scratch|database-scratch|live-target-read|production-write|network|provider|destructive>
preconditions_checked: <list>
no_go_gates_clear: <true|false>
expires_at_or_condition: <required>
```

`owner_immediate_confirmation` 未填写、scope/digest/path 不完整、或 side_effect_class 为 `live-target-read/production-write/network/provider/destructive` 而无单独明确确认时，动作保持 not activated。
