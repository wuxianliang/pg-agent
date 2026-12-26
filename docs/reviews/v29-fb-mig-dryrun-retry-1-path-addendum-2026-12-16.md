---
id: v29-fb-mig-dryrun-retry-1-path-addendum
type: verification-path-addendum
status: superseded_historical_note
date: 2026-12-16
created_under_activation: ACT-FB-B2PREP-20261216-001
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 FB MIG-DRYRUN retry-1 exact path addendum

本 addendum 只定义 retry-1 可被未来 exact owner execution activation 引用的 path rows。它不自行激活任何动作，不修改原 verification plan、decision record、decision bundle、failed-run evidence、harness、fixture 或报告。

原 path matrix canonical digest：`74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3`。本 addendum 是对该 matrix 的窄范围补充，不是替换；若本 addendum 与原 matrix 冲突，以 fail-closed/no-go 处理并请求 owner 裁决。

## 1. Canonical rows

canonical line 格式：`<subscope>|<operation>|<path>`；operation 只含 `R/C/M/D`。canonical digest 输入为第一行 `v29-fb-mig-dryrun-retry-1-path-matrix-v1` 加以下行，每行 LF 结尾，顺序即下列顺序。该 digest 不包含本文件自身。

retry_path_matrix_addendum_canonical_digest: `b98a4edc2273125779b36d49a22091671eeed2445b23c86ba2c0f5d525f9f957`

```text
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/harness/mig_dryrun_harness.py
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/manifest.json
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/object_without_marker_setup.sql
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/unknown_version_marker_setup.sql
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/digest_mismatch_setup.sql
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/marker_without_objects_setup.sql
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/missing_dependency_registry.json
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c0/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c0/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c0/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c0/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c1/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c1/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c1/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c1/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c2/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c2/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c2/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c2/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c3/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c3/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c3/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c3/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c4/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c4/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c4/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c4/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c5/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c5/data/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c5/s/
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c5/postgres.log
MIG-DRYRUN|C|v29/.scratch/fb-batch1-2026-12-15/reports/mig-dryrun-retry-1-raw-evidence.json
MIG-DRYRUN|C|docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/harness/mig_dryrun_harness.py
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/manifest.json
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/object_without_marker_setup.sql
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/unknown_version_marker_setup.sql
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/digest_mismatch_setup.sql
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/marker_without_objects_setup.sql
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/fixtures/missing_dependency_registry.json
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/reports/mig-dryrun-retry-1-raw-evidence.json
MIG-DRYRUN|R|docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c0/postgres.log
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c1/postgres.log
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c2/postgres.log
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c3/postgres.log
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c4/postgres.log
MIG-DRYRUN|R|v29/.scratch/fb-batch1-2026-12-15/mig-r1/c5/postgres.log
MIG-DRYRUN|D|v29/.scratch/fb-batch1-2026-12-15/mig-r1/
```

## 2. Row semantics and boundaries

- `C` on `v29/.scratch/fb-batch1-2026-12-15/mig-r1/` includes creation of harness-declared transient descendants necessary for the approved disposable PostgreSQL clusters, including PostgreSQL implementation-defined files under each approved `c<N>/data/` directory. This is limited to the retry scratch root and does not authorize reading those descendants after activation expiry.
- The exact `c<N>/postgres.log` `R` rows are catalogued so a future evidence-review or failure-diagnosis activation can read them without inventing new paths. They are not active permissions by themselves.
- `R` rows are evidence/review catalog rows only. They become operative only through a future exact activation that references this addendum or through another exact owner authorization.
- `M` is intentionally absent. No existing file may be modified.
- `D` on the retry scratch root is conditional catalog permission only: it may be activated only for owner-approved cleanup after successful evidence capture. Any failure causes failed diagnostic evidence to be preserved; no automatic deletion of failed diagnostic evidence is authorized. Safety cleanup of transient PostgreSQL cluster state is allowed only after sufficient diagnostic bytes have been captured into private raw evidence.
- Fixture files are synthetic test-only inputs and must not enter the central catalog.
- Raw evidence is private; public report must contain only status, counts, digests, tool/input identity and failure class, with no secrets, DSN, prompt/content/reasoning, artifact bytes or business rows.
- Any digest mismatch, missing exact input, unexpected pre-existing path, symlink component, unexpected write, network/provider/live-target requirement, or authorization ambiguity is a no-go.

## 3. Required retry harness properties

The future retry activation must fix harness/fixture digests before verification execution. The retry harness must use shallow socket layout `c<N>/s`, record socket dir/file UTF-8 byte lengths with and without trailing NUL, fail before PostgreSQL start if the owner-approved length threshold is exceeded, preserve initdb/pg_ctl/createdb stdout/stderr bytes and PostgreSQL log bytes in private raw evidence before cluster destruction, record exact argv/realpath/version/timing/cleanup proof, use directories mode 0700 and private files mode 0600, strip provider keys/secrets/auth material/PG* connection variables from child environments, and make public-report lifecycle statements conditional on actual evidence.

## 4. Non-authorization

This addendum does not authorize initdb, pg_ctl, PostgreSQL start, database connection, migration, test, spike, network, provider, live target access, production write, destructive cleanup, executable schema/migration implementation, reference SQL execution as migration, version 6/7 target apply, central-catalog fixture registration, P1/P2/P4/P5/0006 implementation, algorithm freeze, baseline signoff, gate credit, or git commit.
