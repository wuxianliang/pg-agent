# V29 G0 Sign-off Package — owner approved

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | **approved / signed externally in this package** |
| 决策状态 | **APPROVED**；owner approval recorded below at digest baseline `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` |
| freeze index | `docs/reviews/v29-g0-reference-freeze.md` |
| validation summary | `docs/designs/v29-g0/validation-summary.json` |

本 package 记录 owner 对 G0 freeze candidate 的外部批准。它不声称 runtime vector、migration、PostgreSQL parse/execution 或 G0–G8 gate 已通过。批准只接受 §5 中列明的开放偏差；被 freeze index pin 的 artifacts 未因签字而修改。

## 1. Digest and self-reference procedure

`docs/reviews/v29-g0-reference-freeze.md` covers exactly 25 freeze candidate artifacts: 5 contract docs, 3 review artifacts, 9 vector artifacts including `vectors/manifest.json`, and 8 SQL artifacts including `sql/README.md`.

为避免 impossible self-digest recursion：

- freeze index **does not list itself** in its own inventory；
- 本 package 在外部报告 freeze index 当前 bytes 的 digest；
- `vectors/manifest.json` 内部 digest 覆盖 8 个非-manifest vector files，manifest 自身由 freeze index pin；
- 本 signoff package、validation script、validation summary 是 review/validation support，不属于 freeze contract inventory。

| item | SHA-256 |
|---|---|
| `docs/reviews/v29-g0-reference-freeze.md` | `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` |
| `docs/designs/v29-g0/validation-summary.json` | `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1` |
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd` |

完整逐 artifact digest 在 freeze index §1.3 和 validation summary `digests` 字段中。

## 2. Candidate artifact facts for review

### Vector corpus

- location: `docs/designs/v29-g0/vectors/`
- independent machine check: source contract IDs = manifest declared IDs = family-file IDs = **48/48**
- manifest-listed non-manifest file digests: **8/8 match**
- per-vector digests: **48/48 match**
- exclusions: **0**
- candidate invariants: `owner_signed: false`, `runner: null`, every vector `executable: false`, `harness_input.status: not_executable`
- important boundary: these are machine-readable contract candidate entries, not executable harness inputs and not gate passes; `ES-CANON-001` concrete golden bytes remain unpinned

### SQL/GRANT/migration reference artifacts

- location: `docs/designs/v29-g0/sql/`
- files: README + 6 ordered migration reference SQL files + `security_definer_api.sql`
- static function inventory in `security_definer_api.sql`: **34 `CREATE FUNCTION` statements = 32 public API entrypoints plus 2 internal helpers**
- internal helpers: `v29_cordis.allocate_event_global_seq`, `v29_exec.restore_epoch_record_check`
- static migration shape checks pass: required files exist, warnings present, one `BEGIN`/`COMMIT`, no `CREATE OR REPLACE`, table-owner counts match, no migration-file functions
- static SECURITY DEFINER checks pass: bytea envelope shape, fixed nonempty non-`public` search_path, owner statements, `REVOKE ... FROM PUBLIC`, public GRANT surface, no GRANT on the two internal helpers
- forbidden-shape checks pass: no `v29_session` schema, no FakeLedger object definition, no lifecycle-object cross-schema FK from `v29_exec` to Cordis effect/run/episode/fiber tables, no permit object definition
- important boundary: these files are contract reference SQL, not executable G1 migrations; no live PostgreSQL parse or execution was performed

## 3. Machine validation evidence

Exact command run from repository root:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary
```

Result: exit code **0**, `overall_status=pass`.

| check | result |
|---|---|
| JSON validity/deterministic encoding | pass — 8/8 JSON artifacts parse |
| manifest file digests | pass — 8/8 manifest-listed file digests match |
| vector coverage | pass — source contracts 48/48, manifest declared 48/48, family entries 48/48, exclusions 0 |
| vector digests/invariants | pass — 48/48 vector digests match, 0 candidate-invariant failures |
| freeze index digests | pass — 25/25 required indexed artifact digests match, freeze index not self-indexed |
| SQL static artifacts | pass — 34 `CREATE FUNCTION` = 32 public API entrypoints plus 2 internal helpers |

Validation explicitly did **not** cover: PostgreSQL parsing/execution, migration execution, runtime vector execution, owner approval, vendored V25 per-file digest closure, or any G0–G8 gate pass. The validation-summary field `owner_signed: false` is an artifact-self-signature invariant: the freeze-indexed artifacts do not embed their own approval. External owner approval is recorded in §6 of this package.

## 4. Conformance status

`docs/reviews/v29-g0-conformance.md` now separates artifact completion from open evidence/decision state:

- artifact-complete candidate topics: §17.2 items 1, 2, 3, 5, 9, 10, 11
- still partial/open topics: item 4 vendored V25 per-file digest/reference finality, item 6 gate receipt/coverage expansion and runner evidence, item 7 platform/UID/trusted-root decisions, item 8 restore drill/W9 evidence

This is broader and more machine-checkable than the previous document-only candidate. As of §6 it is externally owner-approved at the recorded digest baseline, but it is still not runtime/gate evidence.

## 5. Deviations resolved or accepted by owner

| id | state | owner-relevant meaning |
|---|---|---|
| D1 | closed_by_approval | owner approval is recorded in §6 |
| D2 | open_partially_reduced | machine-readable contract vectors exist, but no executable fixtures/runner/gate evidence |
| D4 | open | V25 vendored per-file path/digest inventory is incomplete |
| D5 | open | worktree/reference baseline is dirty and not final; current digests are working-tree candidate digests |
| D6 | open | JS/TS zero-import remains unresolved |
| D7 | open | W9 COMMIT-in-flight remains evidence-only, not a theorem |
| D8 | open | G3 platform/UID/trusted-root matrix is not selected |
| D9 | open | receipt/coverage schemas are only v0 framework, not fully expanded |
| D10 | open_reduced | static machine validation ran, but no runtime vector, migration, PostgreSQL parse/execution, or gate evidence exists |

D3 is marked `closed_artifact` only: exact reference SQL artifacts exist and are digested. That artifact closure does not imply SQL execution. Owner approval is recorded separately in §6. D2,D4,D5,D6,D7,D8,D9,D10 remain technically open but are explicitly accepted by the owner decision.

## 6. Owner decision record

The owner selected Decision A. Decision B remains unselected. The approval accepts the technically open deviations listed in §5 rather than claiming they are resolved.

### Decision A — approve

- [x] **APPROVE this V29 G0 freeze candidate**

```text
owner: wuxianliang
decision: APPROVE
approved_at: 2026-12-12
approved_commit_or_digest_baseline: 190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c
accepted_open_deviations: D2,D4,D5,D6,D7,D8,D9,D10
notes/conditions: none supplied
```

### Decision B — reject / require changes

- [ ] **REJECT this V29 G0 freeze candidate**

```text
owner: ______________________________
decision: REJECT
decided_at: __________________________
required_changes: __________________________
blocking_deviations: __________________________
notes: __________________________
```

Decision A was explicitly supplied by the owner and recorded here on 2026-12-12. Decision B remains unselected. The freeze-indexed artifacts and freeze index were not modified by this approval, preserving the approved digest baseline.
