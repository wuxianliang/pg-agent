# V29 G1 Conformance Matrix

Status: **G1S-09 closeout matrix for skeleton checks only**. This matrix records the final G1S-08 evidence without converting any check into vector execution. It is not a gate signoff and does not close the G1 gate or any deviation.

## 1. Authority and inputs

Authoritative inputs used directly for this matrix:

- `docs/plans/v29-g1-implementation-plan-2026-12-12.md` §5 vector mapping, §10 receipt/coverage schema, §12 deviation handling, and §15 evidence artifacts.
- `docs/plans/v29-g1-execution-slices-2026-12-12.md` slice `G1S-09`.
- `docs/reviews/v29-g1-conformance.md` finalized G1S-08 result.
- Final private coverage document `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-coverage.json`.
- Final private receipt `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-receipt.json`.

The 48 row order, class, manifest future gates, evidence label, `check_result`, `vector_result`, and `blocking_for_g1_check` values below are taken from the final coverage document. The remainder text is joined from implementation-plan §5.1 by vector ID.

## 2. Final evidence identity

| item | value |
|---|---|
| final `run_id` | `43fd4e8f-1299-4972-935d-a036f35a3356` |
| receipt path | `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-receipt.json` |
| receipt file SHA-256 | `8f0783663d3d56e8b6610565653c581d38841fbc5f2225d400605b21dfe05a2c` |
| canonical `receipt_digest` | `da87f3bdfb006bad2d286b7fef25b544a7f4ddd986669539358f9ae8020bbf81` |
| receipt verdict | `pass_green` |
| coverage path | `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-coverage.json` |
| coverage file SHA-256 | `e78a7393cce20a60e6ec3461c2fb9719667f024f9ea3a7f4927b4ab8d61729de` |
| canonical `coverage_digest` | `202a46d6f423555876a18d9430f0e555b2e7c1f73b35a0e7329d0fe397c66e71` |
| coverage verdict | `checks_recorded` |
| `vector_execution` | `not_run` |
| `source_manifest_sha256` | `84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb` |
| `mapping_draft_sha256` | `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` |
| receipt started/finished | `2026-12-12T14:28:04Z` / `2026-12-12T14:28:21Z` |

The file SHA-256 values and canonical digests above agree with `docs/reviews/v29-g1-conformance.md`; independent recomputation of the two canonical domain-separated digests also matched the private JSON evidence. Post-write read-only validation of the actual files passed: `validate_receipt`, `validate_coverage`, and `validate_receipt_coverage_consistency`.

## 3. Non-closure scope

This green skeleton is only `checks_recorded` coverage:

- `vectors.pass` remains `0`; all 48 `vector_result` values remain `not_run` because every manifest entry remains `executable: false`.
- Contract vectors did not execute, freeze §4's closed-vector sentence is not satisfied, and no G1 gate closure is claimed.
- `pass_green` is only the §10 receipt verdict for the skeleton migration runner. It is not vector closure, not a G1 gate signature, and not evidence that G2-G8 ran.
- Open deviations `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, and `D10` are not closed by this matrix.

### 3.1 G1-DEFAULT-ACL-001 accepted deviation

`G1-DEFAULT-ACL-001` was accepted by the owner on 2026-12-12 and is recorded in `docs/reviews/v29-g1-deviation-ledger.md` §4.1 with status `accepted_g1_deviation`. The acceptance followed live PostgreSQL 18.4 probes showing that the four function default-ACL probes still displayed `PUBLIC EXECUTE`; exact proof of those four function default revokes is therefore not claimed. The final run's live validation still proved exact object-level ACLs for installed objects and proved that the four table default-ACL probes had no `PUBLIC` grant, while the four function probe outcomes were handled only under `accepted_g1_deviation`.

This accepted deviation is not an entry in the receipt `deviations` array, which remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. It does not pass any vector, does not close D2/D4-D10, does not satisfy freeze §4's closed-vector sentence, and does not close the G1 gate.

## 4. Counts and partition

### 4.1 Receipt vector counters

| counter | value |
|---|---:|
| `total` | 48 |
| `pass` | 0 |
| `fail` | 0 |
| `missing` | 0 |
| `not_applicable` | 0 |
| `g1_in_scope` | 5 |
| `g1_partial` | 8 |
| `later_gate` | 35 |
| `static_only` | 0 |
| `live` | 0 |
| `pending_mapping` | 0 |

### 4.2 Coverage accounting

| counter | value |
|---|---:|
| vector rows | 48 |
| unique vector IDs | 48 |
| `g1_in_scope` rows | 5 |
| `g1_partial` rows | 8 |
| `later_gate` rows | 35 |
| `covered` rows | 0 |
| `missing` rows | 0 |
| `not_applicable` rows | 0 |
| `static_only` rows | 0 |
| `pending_mapping` rows | 0 |
| blocking G1 check rows | 13 |
| blocking rows with `check_result=pass` | 13 |
| later-gate rows with `evidence=none` | 35 |
| later-gate rows with `check_result=not_run` | 35 |
| rows with `vector_result=not_run` | 48 |

Partition arrays in the final coverage document contain each manifest ID exactly once: 5 `g1_in_scope`, 8 `g1_partial`, and 35 `later_gate`; `covered`, `missing`, `not_applicable`, `static_only`, and `pending_mapping` are empty.

## 5. Vector rows in authoritative coverage order

The first 13 rows are the 5 in-scope plus 8 partial rows whose G1 blocking checks passed. Rows 14-48 are later-gate rows with no G1 evidence, `check_result=not_run`, and `blocking_for_g1_check=false`. Every row keeps `vector_result=not_run`.

| # | vector ID | class | manifest future gates | G1 evidence | `check_result` | `vector_result` | `blocking_for_g1_check` | remainder |
|---:|---|---|---|---|---|---|---|---|
| 1 | `AM-MIG-001` | `g1_in_scope` | `G1` | `live_negative_scratch` | `pass` | `not_run` | `true` | none for this ID; the missing cross-schema companion rule is runner behavior, not a new ID |
| 2 | `AM-MIG-002` | `g1_in_scope` | `G1` | `live_step5_catalog` | `pass` | `not_run` | `true` | `RR-007` rebuild stays later; G4 re-run if a later edit adds a SessionBinding or Request writer |
| 3 | `AM-SEARCHPATH-001` | `g1_in_scope` | `G1` | `live_proconfig` | `pass` | `not_run` | `true` | none; do not invent a vector digest for the literal |
| 4 | `ES-CANON-001` | `g1_in_scope` | `G1, G3` | `contract_rule_checks` | `pass` | `not_run` | `true` | a G3 adapter must call this encoder |
| 5 | `ES-VERSION-001` | `g1_in_scope` | `G1, G3` | `parser_closed_surface` | `pass` | `not_run` | `true` | schema-digest branch may re-run after `AM-MIG-001` if it reads the ledger |
| 6 | `AM-CROSSLAYER-001` | `g1_partial` | `G1, G2, G3` | `static_matrix` | `pass` | `not_run` | `true` | G2 Cordis executor, G3 ledger/obligation, G3/G8 resend and CAS |
| 7 | `AM-ROLE-001` | `g1_partial` | `G1, G3` | `static_grant` | `pass` | `not_run` | `true` | process environment and child inheritance are G3, with a possible G8 re-run |
| 8 | `AM-WRITER-001` | `g1_partial` | `G1, G3` | `static_grant` | `pass` | `not_run` | `true` | G2 Cordis effect/run writer, G3 ledger and obligation writers |
| 9 | `ES-CONFLICT-001` | `g1_partial` | `G1, G3` | `fixture_port` | `pass` | `not_run` | `true` | committed PostgreSQL receipt is G3 |
| 10 | `ES-REPLAY-001` | `g1_partial` | `G1, G3` | `fixture_port` | `pass` | `not_run` | `true` | durable ledger replay is G3 |
| 11 | `ES-STALE-001` | `g1_partial` | `G1, G3` | `fixture_port` | `pass` | `not_run` | `true` | generation CAS on a real obligation row is G3 |
| 12 | `RR-003` | `g1_partial` | `G8` | `port_fail_closed` | `pass` | `not_run` | `true` | dispatch quarantine is G8 |
| 13 | `TM-GATE-001` | `g1_partial` | `G3, G4` | `static_source` | `pass` | `not_run` | `true` | managed V25 send is G3/G4; start-as-local-admission is G4 |
| 14 | `ES-BOUNDARY-001` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 15 | `ES-CLAIM-CAS-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 16 | `ES-OUTCOME-001` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 17 | `ES-RETRY-001` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 18 | `ES-RETRY-002` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 19 | `ES-RETRY-003` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 20 | `ES-UNKNOWN-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 21 | `OA-ADMIT-001` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 22 | `OA-ADMIT-REPLAY-001` | `later_gate` | `G3, G4` | `none` | `not_run` | `not_run` | `false` | G3, session recheck may exist at G4 |
| 23 | `OA-APPROVAL-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 24 | `OA-CANCEL-001` | `later_gate` | `G4, G8` | `none` | `not_run` | `not_run` | `false` | G4, G8 |
| 25 | `OA-CLAIM-CAS-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 26 | `OA-CLAIMED-NO-BOUNDARY-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 27 | `OA-COMP-NOTSENT-001` | `later_gate` | `G2, G3, G8` | `none` | `not_run` | `not_run` | `false` | G3; effect non-rewrite can be shown at G2 once the executor exists |
| 28 | `OA-EXPIRY-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 29 | `OA-EXPIRY-002` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 30 | `OA-RESTORE-001` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 31 | `OA-VISIBILITY-001` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 32 | `RR-001` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 33 | `RR-002` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 34 | `RR-004` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 35 | `RR-005` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 36 | `RR-006` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 37 | `RR-007` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8; schema half is `AM-MIG-002` |
| 38 | `TM-CURSOR-001` | `later_gate` | `G4` | `none` | `not_run` | `not_run` | `false` | G4 |
| 39 | `TM-GATE-002` | `later_gate` | `G3, G8` | `none` | `not_run` | `not_run` | `false` | G3, G8 |
| 40 | `TM-HOST-001` | `later_gate` | `G7` | `none` | `not_run` | `not_run` | `false` | G7 |
| 41 | `TM-HOST-002` | `later_gate` | `G7` | `none` | `not_run` | `not_run` | `false` | G7 |
| 42 | `TM-PROC-001` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3 |
| 43 | `TM-PROC-002` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3; G1 artifact/evidence path refusal is a separate gateless check |
| 44 | `TM-PROC-003` | `later_gate` | `G3` | `none` | `not_run` | `not_run` | `false` | G3; G8 may re-run credential stripping |
| 45 | `TM-RESTORE-001` | `later_gate` | `G8` | `none` | `not_run` | `not_run` | `false` | G8 |
| 46 | `TM-UID-001` | `later_gate` | `G5, G7` | `none` | `not_run` | `not_run` | `false` | G7, with a G5 negative that is still not this ID |
| 47 | `TM-WASM-001` | `later_gate` | `G5, G6` | `none` | `not_run` | `not_run` | `false` | G5, repeated at G6 |
| 48 | `TM-WASM-002` | `later_gate` | `G5` | `none` | `not_run` | `not_run` | `false` | G5 |

## 6. Gateless G1 hard-gate checks only

These checks have no ID among the 48 manifest vectors. They are outside the vector table, do not add a 49th vector, do not alter the 5/8/35 partition, and do not count as vector execution.

| gateless check | evidence in this closeout | result | proves | expressly does not prove |
|---|---|---|---|---|
| artifact/evidence symlink and runtime-replacement refusal | final aggregate `uv run --frozen python v29/tests/test_artifact_paths.py` exit 0; 52 cases; noted as gateless in `docs/reviews/v29-g1-conformance.md` | `pass` as a gateless check | implementation-plan §13 hard-gate path refusal | `TM-PROC-002`, the G3 trusted-root matrix, or the G8 security matrix |
| install and import | final aggregate `uv run --frozen python -m v29.cli doctor` exit 0; under §11 and `v29/README.md`, doctor exits 0 only when `v29`, `v29.cli`, and `v29.migrations` import. This row does not claim a separate retabulated `uv sync --frozen` or direct-import invocation inside the final aggregate table. | `pass` as a gateless import surface observation | the package import surface needed by doctor | SQL apply, a gate, or any vector |
| doctor | final aggregate `uv run --frozen python -m v29.cli doctor` exit 0; imports/freeze/environment pass | `pass` as a gateless check | imports, freeze baseline match, and absence of PostgreSQL DSN/provider credential in the inspected environment | SQL apply, a database connection, or any vector |
| session skeleton | final aggregate `uv run --frozen python v29/tests/test_session.py` exit 0; 51 cases; noted as gateless in `docs/reviews/v29-g1-conformance.md` | `pass` as a gateless check | `v29/runtime/session.py` imports and does not open a database connection or claim a six-verb success | `TM-CURSOR-001`, `OA-CANCEL-001`, or six-verb runtime behavior |

`TM-PROC-002` remains vector row 43 in this matrix with class `later_gate`, evidence `none`, `check_result=not_run`, `vector_result=not_run`, and `blocking_for_g1_check=false`. The artifact/evidence path refusal is separate gateless evidence under implementation-plan §5.4; it is not `TM-PROC-002` vector execution and does not mark that ID passed.

## 7. Static and live check summary from the final receipt

### 7.1 Static checks

| check | result |
|---|---|
| `executable_derivation` | `pass` |
| `forbidden_shapes` | `pass` |
| `g0_validate_g0_artifacts` | `pass` |
| `symlink_escape` | `pass` |

### 7.2 Live checks

| check | result |
|---|---|
| `am_mig_001` | `pass` |
| `am_mig_002` | `pass` |
| `parse_and_apply` | `pass` |
| `replay_idempotent` | `pass` |
| `search_path_proconfig` | `pass` |
| `stub_not_reference_sentinel` | `pass` |

`live_checks.am_mig_001=pass` is scratch negative-matrix check evidence only. It does not move `AM-MIG-001` or any other manifest ID into `vectors.pass`.

## 8. Migration and PostgreSQL observations relevant to the matrix

| observation | value |
|---|---|
| PostgreSQL server version text | `PostgreSQL 18.4 on aarch64-apple-darwin25.6.0, compiled by Apple clang version 21.0.0 (clang-2100.1.1.101), 64-bit` |
| PostgreSQL `server_version_num` | `180004` |
| major version accepted | `true` |
| connection class | `unix_socket_scratch` |
| DSN recorded | `false` |
| apply principal | `scratch_superuser` |
| scratch destroyed by runner | `true` |
| post-aggregate filesystem cleanup check | `v29/.scratch/pg/` entry count 0; no leftover cluster data directories |
| applied versions | `[1, 2, 3, 4, 5]` |
| deferred steps | `["0006_wasm"]` |
| ledger rows | 5 |
| six-step chain complete | `false` |
| reference SQL loaded as-is | `false` |
| runner owned BEGIN/COMMIT | `true` |
| same-database replay | `pass`; second apply added zero versions |
| external IO count | 0 |
| retry count | 0 |

## 9. Artifact digests recorded by the receipt

| artifact | SHA-256 |
|---|---|
| `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` |
| `v29/cordis/schema_v1.sql` | `6e72fc12582425264296c5b867cadfdadfd152ae1d0fa8b20463352690b81f0c` |
| `v29/exec/schema_v1.sql` | `32b761060eb9e5ba798e1b83615ac08b48ca661dd1a2a126b2f9057da82b41ce` |
| `v29/migrations.py` | `45cd28dd33b075180c09db6224525c146421f2e0b7885490a25b547339543291` |
| `v29/migrations.py#0005_runtime_projection` | `ba80604cb2e230384b97c2ca999b925b0e3b005595ad3da7cb93068ea1c244e9` |

## 10. Closing statement

This matrix is consistent with the final receipt and coverage evidence: receipt verdict `pass_green`, coverage verdict `checks_recorded`, `vector_execution=not_run`, 13 blocking checks passed, 35 later-gate checks not run, and all 48 vector results not run. It does not assert vector execution, freeze §4 closed-vector satisfaction, G2-G8 execution, or G1 gate closure.
