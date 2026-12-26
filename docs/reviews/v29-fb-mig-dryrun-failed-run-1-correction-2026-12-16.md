---
id: v29-fb-mig-dryrun-failed-run-1-correction
type: correction-record
status: recorded / public-safe / does-not-modify-original-report
date: 2026-12-16
created_under_activation: ACT-FB-B2PREP-20261216-001
activation_receipt_recorded_at: 2026-12-16T06:46:16Z
corrects: docs/reviews/v29-fb-mig-dryrun-report-2026-12-15.md
original_report_sha256: ab4bc75331db335220ccd609ff46e88d3c0ac77406657c1ec9dddcdeed4cdd87
raw_evidence_sha256: f68eddb93eda12cbe766f82d644352253f427fc386bda0f37d02af3aaf43017d
---

# Correction record: V29 FB MIG-DRYRUN failed run 1

本 correction record 只更正解释，不修改原 public report、raw evidence、harness、fixture 或 scratch tree 的任何字节。原报告仍是 failed-run-1 的 immutable public artifact。

## 1. Corrected lifecycle facts

原报告 §6 将 scratch PostgreSQL lifecycle 表述为 “clusters created, started, connected only through scratch-local Unix sockets with TCP listening disabled, stopped, and destroyed”。该句作为 `ACT-FB-20261216-010` 的事实性 lifecycle 描述不准确。

更正后的事实为：

- 一个 disposable cluster root 被创建；
- `initdb` 完成，returncode 为 0；
- `pg_ctl start` 被尝试，returncode 为 1；
- 没有 `started_at`、`createdb` completion、connection、connection-target confirmation 或 controlled stop evidence；
- positive/negative migration mechanism cases 均为 0/0，未执行；
- transient cluster root 后来被 harness cleanup 移除；
- subscope scratch root 按 failure disposition 保留；
- `all_clusters_destroyed=true` 只表示 harness 记录了 cluster-root removal/destruction，不表示 PostgreSQL started、connected 或 stopped cleanly。

raw evidence 中 `cleanup_proof.postmaster_pid_absent=false` 是由 controlled-stop 后证明字段缺失派生的 false；它表示“没有 controlled-stop 后的 absent proof”，不得解释为“postmaster.pid 当时存在”。

## 2. Root-cause evidence status

failed harness 使用深层 per-cluster socket layout。按失败 run 的 exact construction，完整 Unix socket path 的 UTF-8 长度为 117 bytes，含 trailing NUL 为 118 bytes；Darwin `sockaddr_un.sun_path` 常见限制为 104 bytes including NUL，因此该 socket path 超出限制 14 bytes。该 overlong socket path 是 confirmed fatal harness configuration defect。

由于 harness 只保留了 initdb/pg_ctl stdout/stderr 与 PostgreSQL log 的 SHA256，未保留 bytes，且 transient PostgreSQL log 已随 cluster root 删除，exact fatal error text 不可恢复。因此：

- socket-path overlength：confirmed harness defect；
- 它是本次 `pg_ctl start` failure 的 high-confidence supported proximate cause；
- PostgreSQL 实际 fatal error text：unknown；
- 是否存在另一个更早的独立 startup error：unknown；
- 本 correction 不把未知项写成 confirmed。

## 3. Evidence sufficiency correction

后续 retry harness 必须在 cluster destruction 前把 initdb/pg_ctl/createdb argv、realpath/version、stdout/stderr bytes、PostgreSQL log bytes、timing、socket path byte lengths 与 cleanup proof 写入 private raw evidence。public report 只能在有实际 evidence 时陈述 started/connected/stopped。

## 4. Boundary

本 correction record 不提供 migration implementation authorization、target apply authorization、foundation-v2 prerequisite evidence、algorithm freeze、baseline signoff、gate credit 或 retry activation。retry 只能依据独立 owner activation 与 exact path authorization 执行。
