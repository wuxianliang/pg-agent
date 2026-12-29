# V29 G3s deviation ledger

G3s has no red milestone and no unplanned kernel or migration change. The entries below are accepted scope limits and implementation clarifications that must stay visible so the green matrix is not read as more than it proves.

## D-G3S-01 (severity B, accepted): G3s enforcement is host-only, not SQL-enforced

**Status:** accepted by the plan's zero-DDL boundary; not a failed gate.

`slots.py` validates manifests and scopes before a normal install/activation path is constructed. The frozen kernel still checks manifest shape, address uniqueness, pin freeze and inverse, but it has no phase vocabulary and no SQL CHECK for `slot:<phase>:<stack>`. A direct SQL write or a hand-built envelope can therefore bypass the host rules, including the reserved-phase prohibition.

**Consequence:** SLOT-001/010/013/014 are constructor rejections, not database constraints. SLOT-011B's live descendant check is also a host-side read, not a database trigger.

**Required follow-up if SQL enforcement is wanted:** M5 or a separate additive migration must introduce a version at least 9, the SQL/CHECK or `slot_layers` model, and a new profile. Version 6 remains reserved for wasm. G3s deliberately does not change `schema_v1.sql`, `schema_v2.sql`, `guarded_ddl_manifest.json`, or the `(1,2,3,4,5,7,8)` G3 profile.

## D-G3S-02 (severity C, accepted): the frozen kernel has no per-call `teardown_safe` classifier

**Status:** scope interpretation, closed by the M3 vector.

The plan's SLOT-005 wording refers to provider-retiring non-`teardown_safe` calls. The frozen G2/G3 kernel exposes resolution, activation admission, pin freeze, closing/P6 drain and inverse, but no runtime call API with a `teardown_safe` operation class. G3s does not add one.

The live vector therefore proves the available boundary, not a new call classifier:

1. new resolution and new consumer activation are refused after provider withdrawal;
2. the existing pin keeps the original contribution, episode, epoch, contract digest and frozen descriptor;
3. provider P6 waits while the pin is live;
4. consumer teardown releases the original pin;
5. provider inverse proceeds along that original contribution, without re-resolving latest.

A future runtime call surface that wants `teardown_safe` semantics must implement it in G4/G5/G7 under its own contract; G3s does not claim that surface exists.

## D-G3S-03 (severity C, closed): CLI live target selection

**Status:** implementation clarification, closed.

`slots --profile g3 --live` uses an explicitly specified PostgreSQL target when one is supplied through target-selecting libpq environment variables (`PGHOST`, `PGHOSTADDR`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGSERVICE`, `PGSERVICEFILE`) or a PostgreSQL DSN environment variable (`DATABASE_URL`/`POSTGRES_DSN`/equivalent). Non-target variables such as `PGDATA` do not switch the command out of scratch mode. With no such target it creates a temporary scratch PostgreSQL 18.4 cluster, applies the selected registry profile, reads the projection, and destroys the cluster with cleanup proof.

Before projecting, the command verifies that the target's `v29_migrations.schema_migrations` ledger exactly matches the requested profile (so a G2 target is not mislabeled G3), and it opens the projection inside a read-only session. It never prints a DSN, socket path, credential, or raw connection error, and it never writes authority. The static mode does not connect to PostgreSQL; it does import the migration constants, so the accurate claim is "no connection", not "no driver import". The gate command in the plan is therefore runnable without external setup while still supporting a specified scratch/project database.

## D-G3S-04 (severity C, closed): projection boundary for illegal rows

**Status:** implementation clarification, closed.

`project_slots()` projects service contributions with a parseable `slot:<phase>:<stack>` key in the root realm. Non-service rows, non-root realm rows and malformed slot keys are not projected as slots; they are not legal slot rows under D2. This keeps the projection aligned with the contract rather than turning it into an arbitrary SQL dump. A direct-SQL bypass remains covered by D-G3S-01.

## Closed without deviation

- M1's explicit G3s path matrix is recorded in `docs/reviews/v29-g3s-contract-note.md`; no G2/G3 row was quietly extended.
- M2/M3 did not modify `contributions.kind`, `pins`, `resolve()`, inverse ordering, or the frozen kernel DDL.
- SLOT-009B's two layouts use the same provider episode and prove strict `seq DESC` inverse after pin release; no assumption of episode-atomic release was made.
- No provider network, credential, production write, or destructive cleanup was used. Scratch PostgreSQL 18.4 clusters are destroyed with cleanup proof.

<!-- BEGIN A5 2026-12-28 RECONCILIATION -->
## A5 2026-12-28 — D-G3S-01 / D-G3S-02 的后继状态

本节只补后继引用，不改写上面两条的 accepted 判定。

| 条目 | 2026-12-28 状态 | 后继事实与缺口 |
|---|---|---|
| `D-G3S-01`（slot/phase 只在 host 强制） | **仍 accepted、仍 open** | 无后继实现：本 worktree 上 migration catalog 最大版本为 25（`v29/migrations.py:221`），不存在 G3s 之后新增的 `slot_layers` 表或 `slot:<phase>:<stack>` 的 SQL CHECK；G3s 之后的版本 10–12、14–16、17–25 分别是 exec contract-v2 / Cordis projection / wasm / Cordis stream、harness、episode、cleanup、binding、install、prerequisite、claim-owner、parser-v2 步骤，**没有** slot/phase 约束步骤。`v29/cordis/slots.py` 仍是 host 侧校验。需要的权威仍是"新增 ≥9 版本的 additive migration + 新 profile"，且 version 6 继续保留给 wasm |
| `D-G3S-02`（frozen kernel 无 per-call `teardown_safe` 分类器） | **仍 accepted**（原文记为"scope interpretation, closed by M3 vector"） | 无后继实现：G3/G4/G5 都没有引入 `teardown_safe` 调用类。G4 的 `teardown_uncertain` 恢复只按原资源身份重查与释放（`docs/reviews/v29-g4-deviation-ledger.md:85-93`），不构成 call classifier。若 G7 capability 要消费 slot/phase 或 teardown 语义，必须由所采用的权威路径给出独立证明（`docs/reviews/v29-pre-g7-debt-audit-2026-12-28.md` §G3 表 `G3s D-G3S-01/02` 行） |
| `D-G3S-03` / `D-G3S-04` | closed（不变） | 无需后继 |

### 与 G7 的关系

同步 Host Import 是否依赖 slot/phase 或 teardown 语义尚未定案；若 G7 决定依赖数据库级规则，应在消费该能力前落实 `D-G3S-01`（计划 §4 **B8**）。在此之前，G7 不得把 host-only 校验当作数据库强制。

### 边界

- 本节不关闭 `D-G3S-01`/`D-G3S-02`，也不把 G3s 的 63 static / 277 live green 扩大为 SQL 级强制。
- G3s 的绿色基线仍以 `docs/reviews/v29-g3s-conformance-matrix.md:12-13` 为准（`test_cordis_slots.py` 63 static / 277 live）。
<!-- END A5 2026-12-28 RECONCILIATION -->
