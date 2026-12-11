# V29 Retention & Restore（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认；签认前不是只读合同 |
| 上游 | 主设计 §8.5、§10.3、§12、§17.2 |

## 1. 存储分类

| 类别 | 权威 | 保留/恢复规则 |
|---|---|---|
| PostgreSQL 语义索引 | `v29_exec` evidence index、ledger、obligation、settlement | PG 备份/恢复；恢复后必须确认恢复点 |
| V25 observation evidence | 同主机 append-only JSONL，0700/0600，O_EXCL | partial append/unreadable/digest mismatch fail-closed |
| Content-addressed immutable store | artifact/source/cwasm/可选 evidence payload bytes | 按 digest 校验；外部响应/观察字节不可重建 |
| `v29_obs` projection/outbox | 可重建 projection | 不是 event/cursor 权威来源，可丢弃重建 |

请求字节只能从已保存 exact request/input 和确定性规则重建；外部响应字节不可重建，不得合成 evidence。

## 2. 高水位与 restore epoch

restore epoch 至少记录：

```text
restore_epoch_id, pg_restore_point, evidence_jsonl_high_watermark,
cas_manifest_high_watermark, owner_generation, started_at, reconciled_at?, status
```

重新开放 dispatch 前必须在同一 restore epoch 内确认：

1. PG 恢复点与 `v29_exec` evidence index 一致；
2. observation evidence JSONL 高水位可读且 digest 链无断档；
3. CAS manifest 高水位与 PG digest 索引可对账；
4. owner generation 连续性或新 generation 已显式接管；
5. 尚无不可变结局的 dispatch 已按 unknown/quarantine/debt 分类。

## 3. Absence 规则

同世代条件全部成立时，沿用同世代重读规则：owner generation 连续、仍使用同一本权威账本、未跨 PG 恢复点、evidence store 无断档。

跨 PG restore、JSONL/CAS 与 PG 不一致或 owner generation 不连续后：

- dispatch 默认关闭；
- 缺行不得作为未发送证据；
- 若外呼可能已经发生且恢复后账本不能权威判明结局，尚无不可变结局的 dispatch 记 `unknown` 并隔离，不得判 not-sent；
- 已有不可变 settled/published outcome 的，保留原结局；缺字节只追加 debt/quarantine，不改 unknown、不重发；
- 重新开放 dispatch 前完成 restore epoch 对账。

W9 committed-branch（COMMIT-in-flight）仍是证据项，不写成定理。

## 4. Retention classes

| class | 内容 | 默认处置 |
|---|---|---|
| R1 authority | ledger/boundary/settle/obligation/Request/SessionBinding/debt/readiness | 不得随 projection 清理；保留至 owner 批准生命周期结束 |
| R2 immutable bytes | artifact/source/cwasm/evidence payload | digest 可验证；删除前必须有 PG retention marker |
| R3 observation JSONL | V25 observation evidence | append-only；截断/压缩必须保留 digest 链与高水位证明 |
| R4 projections | v29_obs/outbox/cache | 可重建，可删除 |
| R5 secrets | provider/PG key | 不进入 artifact/evidence/log/receipt |

## 5. Restore drill 判据

G8 drill 至少覆盖：

| vector | 场景 | 通过条件 |
|---|---|---|
| RR-001 | 同世代 crash 后重读 | 无 boundary 可按同世代规则分类；有 boundary 不误判 |
| RR-002 | PG 恢复到旧时间点 | dispatch 关闭；缺行不判 not-sent |
| RR-003 | JSONL 高水位断档 | fail-closed；相关 dispatch unknown/quarantine |
| RR-004 | CAS 缺外部响应字节 | 已发布 outcome 保留；追加 debt/quarantine，不重发 |
| RR-005 | owner generation 不连续 | 新 owner 显式接管前不得 dispatch |
| RR-006 | restore epoch 未完成 | dispatch 保持关闭；operator 可见检查单状态 |
| RR-007 | projection 丢失 | 可由权威 events/ledger 重建；不改变 cursor 证据 |

## 6. Operator checklist

 restore 后开放前，operator 必须确认并记录：PG restore point、JSONL/CAS 高水位、owner generation、open dispatch 分类、quarantine/debt 清单、drill receipt digest。未完成检查单不得宣称 restore 完成。
