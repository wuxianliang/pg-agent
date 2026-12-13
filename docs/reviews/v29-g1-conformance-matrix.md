# V29 G1 Conformance Matrix

Status: **historical G1S-09 closeout matrix for skeleton checks only, plus the delimited RP-07 candidate addendum in §11**. The historical sections record the final G1S-08 evidence without converting any check into vector execution. The RP-07 addendum is the current candidate documentation state; neither the historical sections nor the addendum constitutes a gate signoff, and neither closes the G1 gate or any deviation.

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

### 3.1 G1-DEFAULT-ACL-001 accepted deviation (historical v1 skeleton state)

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

<!-- BEGIN RP-07 CANDIDATE ADDENDUM -->
## 11. RP-07 candidate addendum — closed-vector matrix

> **Non-closure:** this addendum records candidate evidence only. It is not independent reviewer PASS, not owner `OG-ACL-REFREEZE-DIGEST`, not owner `OG-FINAL-G1-SIGNOFF`, not production correction authorization (`OG-REAL-TARGET-CORRECTION` remains unauthorized), not G2-G8 execution, and not final G1 gate pass. Any post-review byte change invalidates affected evidence.

### 11.1 Candidate and v2 evidence identity

| item | value |
|---|---|
| candidate commit | `61837ae` (`61837aea1d71a4e1e356aae7c37199b18754a973`) |
| candidate status | pending independent Review and owner final signoff |
| final G1 gate claim | none |
| owner digest signoff | `OG-ACL-REFREEZE-DIGEST` pending |
| owner final signoff | `OG-FINAL-G1-SIGNOFF` pending |
| production correction | `OG-REAL-TARGET-CORRECTION` not authorized; no production correction claimed |

| item | value |
|---|---|
| final v2 `run_id` | `5ca8fb97-12c6-4d9e-a7bd-64c3521605e8` |
| receipt schema | `v29-g1-receipt-v2`, `v=2` |
| receipt path | `v29/.scratch/receipts/5ca8fb97-12c6-4d9e-a7bd-64c3521605e8-receipt.json` |
| receipt file SHA-256 | `599395c8ff90a0900421296d2e22e0cacf01b05a223f600917fa427967e06d1f` |
| canonical `receipt_digest` | `d822c16e962b4356c099edace7723f1d169da2b20702525266db0b332784459f` |
| receipt verdict | `pass_green` |
| coverage schema | `v29-g1-coverage-v2`, `v=2` |
| coverage path | `v29/.scratch/receipts/5ca8fb97-12c6-4d9e-a7bd-64c3521605e8-coverage.json` |
| coverage file SHA-256 | `7a217aa9e4c56db8da0dca3732454bd9f17a6d7745a2281c345f02bc822f75af` |
| canonical `coverage_digest` | `746e8140c47d82eb1fe022517a6229871bbcccdd7c56f23579bf6fbdb4b97c8a` |
| coverage verdict | `closed_vectors_pass` |
| coverage `vector_execution` | `closed_set_executed` |
| `source_manifest_sha256` | `667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080` |
| `mapping_draft_sha256` | `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` |
| started/finished | `2026-12-12T22:36:33Z` / `2026-12-12T22:37:04Z` |

### 11.2 Credited closed-vector rows in candidate evidence

The owner-approved G1 closed-vector set is exactly five IDs. In the final v2 run, exactly those five vectors executed and passed through runner `v29-g1-vector-runner-v1` (`runner_sha256` `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8`, execution digest `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`).

| vector ID | vector digest | result | vector result digest |
|---|---|---|---|
| `AM-MIG-001` | `fcc0468830a7f105adc80e12851dc4cb03bcb123c4fc681391cb71b664b0348a` | `pass` | `b9d0ddbbda8b734cfea9ab9e064fda583c2cc46f01d0cf86111a9cd54e4c5b39` |
| `AM-MIG-002` | `f52b7d77506370e2b082fb198e990baccf9c26fd66a12d51d9ce39b2e6c55ee5` | `pass` | `2b041507a9092a07ef524e6557eccb88dc06000938bd7549b16f40670354272d` |
| `AM-SEARCHPATH-001` | `14ed9b7c86a2e01814f35eb945d44062918c8ec5fd00459a5faaf5c8391334e9` | `pass` | `0ff10186691e5a24fdcdd0116ea760a19dfce2b6cec0edc69f101a9cf014eb8a` |
| `ES-CANON-001` | `74bee0ac3c751ff63c68cc8214ada395ae181599982d2d1e99c27d79538f3589` | `pass` | `00b08c279c1778d8e36cf9d5d499c48747b362553f026a51487a3cfc68016323` |
| `ES-VERSION-001` | `a0983c29b1b4de5bb2e17678aa14bbfd167700534b7214e75d381605a2e75fe2` | `pass` | `e8081ab8f691c9199860fe54bf166129ac1b5b88eb050ca7c1eb9275503288a5` |

### 11.3 Non-credited rows and partition

| count | value |
|---|---:|
| receipt `vectors.total` | 48 |
| receipt `vectors.pass` | 5 |
| receipt `vectors.fail` | 0 |
| receipt `vectors.g1_in_scope` | 5 |
| receipt `vectors.g1_partial` | 8 |
| receipt `vectors.later_gate` | 35 |
| receipt `vectors.live` | 5 |
| coverage rows | 48 |
| coverage rows with `vector_result=pass` | 5 |
| coverage rows with `vector_result=not_run` | 43 |
| coverage rows with `check_result=pass` | 13 |
| coverage rows with `check_result=not_run` | 35 |
| coverage partition | 5 `g1_in_scope` / 8 `g1_partial` / 35 `later_gate` |

The eight `g1_partial` IDs remain check rows, not vector passes: `AM-CROSSLAYER-001`, `AM-ROLE-001`, `AM-WRITER-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`, `ES-STALE-001`, `RR-003`, `TM-GATE-001`. The 35 `later_gate` rows also remain `vector_result=not_run`. The partition remains 5/8/35; no 49th vector is added.

### 11.4 Repair, strict ACL, freeze, and cleanup binding

| repair point | candidate documentation |
|---|---|
| owner-approved **A** | exactly four function default-privilege `REVOKE` statements changed from schema-local to global in the new freeze, while preserving the four table default statements and every explicit object ACL |
| owner-approved **C** | lineage-preserving transactional, idempotent, auditable forward correction for legacy databases, without replaying migrations, rewriting markers, inventing version 7, reusing deferred version 6, or editing historical receipts |
| RP-03 enforcement | the new freeze removes the `G1-DEFAULT-ACL-001` bypass/accepted-deviation allowance; strict ACL is enforced rather than accepted |
| RP-04 implementation boundary | legacy forward-correction and later function-DDL guard implementation paths include `v29/correction_g1_default_acl.py` and `v29/tests/test_forward_correction.py`; this is not production correction because `OG-REAL-TARGET-CORRECTION` is not authorized |

| strict ACL evidence | value |
|---|---:|
| `strict_ok` | `true` |
| `global_function_rows_exact` | 4 |
| `object_grants_exact` | 159 |
| `object_grants_expected` | 159 |
| `table_probes_without_public` | 4 |
| `function_probes_without_public` | 4 |
| `fresh_session_probe_absent` | 8 |
| `probe_cleanup_absent` | 8 |
| `probe_cleanup_expected` | 8 |
| `default_acl_observation_sha256` | `39f1c9023c777502aab171438d805d1989c983e6ae73a8c3c11c75b13506cef7` |

| evidence item | value |
|---|---|
| freeze index SHA-256 | `b17edca60c5e4abc25379e5145f549117aefdc4569c83d8e766417e9777b6cdc` |
| validation summary SHA-256 | `cc7c21adc3c668b34e4a03a2321ea733d398171240ed113e8a8eb50d0ad8c7c6` |
| validator SHA-256 | `ad9210011415d7ab76b59cb12b2f4fc962ece08acdd64a1fa26e48b7030556ce` |
| freeze `inventory_match` | `true` |
| artifact digest `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` |
| PostgreSQL version evidence | PostgreSQL 18.4, `server_version_num=180004` |
| connection evidence | `unix_socket_scratch`; no DSN recorded |
| `external_io_count` / `retry_count` | 0 / 0 |
| `postgres.scratch_destroyed` | `true` |
| cleanup proof digest | `87066d01cbf04cdf8d3a826b4026a5ec52b64db06dd8f7384410e5234134c2d6` |
| cleanup entries | 9 accept entries plus 9 vector entries; each has `destroyed=true`, root removed, postmaster absent, and `pg_ctl_returncode=0` |

### 11.5 v2 matrix semantics and deviation transition

The historical matrix above remains the v1 skeleton record in which all 48 vector rows were `not_run`. In the v2 candidate coverage document, only the five `g1_in_scope` rows carry runner identity, vector digests, and vector result digests; partial and later-gate rows carry no runner credit. Coverage `closed_vectors_pass` is a candidate evidence verdict, not a final gate signoff.

- The historical `G1-DEFAULT-ACL-001` owner-accepted deviation is superseded/resolved **for this candidate** by the A+C repair path and strict evidence. The historical owner acceptance, the historical v1 receipt, and the historical G1S-08/G1S-09 evidence tables remain unmodified history; this addendum does not erase or rewrite those facts.
- The candidate receipt `deviations` array remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. D2/D4-D10 remain open within their original boundaries, and none is closed by this candidate documentation.
- D2's meaning changed only to the extent that the five owner-authorized closed vectors can count as vector results. The eight `g1_partial` rows still cannot be credited as vector passes, and the 35 `later_gate` rows remain non-credit rows.

<!-- END RP-07 CANDIDATE ADDENDUM -->

<!-- BEGIN RP-07R REPAIR ADDENDUM -->
## 12. RP-07R repair addendum — post-review count and vector-credit matrix

> **Non-closure:** this RP-07R addendum records post-review working-tree repair evidence only. It is **not** independent reviewer PASS, **not** a final G1 gate pass, **not** owner `OG-ACL-REFREEZE-DIGEST`, and **not** owner `OG-FINAL-G1-SIGNOFF`. It does **not** authorize production correction (`OG-REAL-TARGET-CORRECTION` remains unauthorized), does **not** execute or close G2-G8, and does **not** close D2 or D4-D10. No repair commit was created for this RP-07R documentation/repair pass.

### 12.1 Review facts and repair status

| item | value |
|---|---|
| reviewed commit | `dcbc08b` (`dcbc08bb3ea5e107936a1a08206b0077699a383a`) |
| independent review verdict | `ACCEPT_WITH_FIXES` |
| blocking finding 1 | incomplete v2 artifact candidate digest binding |
| blocking finding 2 | `v29/README.md` still described v1 skeleton semantics |
| repair evidence status | post-review working-tree repair evidence; not proof that the reviewed commit itself contained the repairs |
| commit/signoff status | no commit created in this repair pass; no owner approval, independent reviewer PASS, or final signoff is created by this matrix |

The earlier RP-07 candidate addendum's `pending` rows record the candidate-documentation state when that addendum was written; this RP-07R addendum layers the later review and repair facts without rewriting that history. The README repair changes current documentation to v2 closed-vector semantics. It does not alter the historical v1/G1S matrix above and does not convert any partial or later-gate check row into vector credit.

### 12.2 Artifact-binding and hardening repair facts

`_artifact_digests` and `EXECUTABLE_FILE_DIGEST_PATHS` were extended in sync. The five newly bound files and digests are:

| newly bound artifact | SHA-256 |
|---|---|
| `v29/correction_g1_default_acl.py` | `56840194b3e2b19ba26dd2be012405c4f2bac69e86df3b913ffbb62507e903a4` |
| `v29/tests/test_contracts.py` | `520b0e0274ec7e4e87e34d0d068c33b4bef1d9344759fad25cd7f223d3399012` |
| `v29/tests/test_forward_correction.py` | `620ec9e096b1d739c32f99fd2b6398b2598bd346317571598ad134ea44237910` |
| `v29/tests/test_g1_vector_runner.py` | `abeeda3d497571dbdb5acb5523a9cbcc42c13e3dd30db765a4e443fd798308e9` |
| `v29/tests/test_seam.py` | `0da86db7b99fa45de07a24d7e966d989e60f2dafab212700616736f296d43153` |

The prior runner/seam/canonical binding paths remain present. The post-repair receipt artifact-digest count is exactly 15 entries: 13 files plus the `0005_runtime_projection` step fragment plus the §10 schema-text fragment. The full digest table is recorded in `docs/reviews/v29-g1-conformance.md` §RP-07R.2; this matrix records the same binding facts without duplicating every row.

Static negative validation injects a stale digest into each of all 13 file binding keys in both the v2 receipt and v2 coverage negative matrices and requires rejection in every case. A separate exact-sync check compares the `_artifact_digests` file list with `EXECUTABLE_FILE_DIGEST_PATHS`.

`_write_private_json` was locally hardened to reject a final-path symlink or any symlinked parent component before writing. The static test proves rejection through a temporary symlinked parent and proves that no output was written through it. The scope is limited to receipt/coverage private JSON write paths; broader scratch-cluster path hardening was not expanded and remains residual hardening.

### 12.3 Validation facts behind the repaired count matrix

The underscore-prefixed helper entries below are direct private-validation invocations, not new public gates or changes to the §11 command shape.

| validation | recorded result |
|---|---|
| direct `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | exit 0; `overall_status=pass` |
| direct `uv run --frozen python v29/tests/test_g1_vector_runner.py` | exit 0; cases 37; `vectors_pass=5`; printed summary `execution_sha256=1c037ea297669275b647b72ce334c076c9fe0c3458b6ebd43f9ea721b88506ce` |
| direct `_check_static` invocation | exit 0; `static_preflight=pass`; hygiene-line `vectors_pass=0` is static-preflight non-credit semantics |
| direct `_check_static_contracts` invocation | exit 0; cases 218; `coverage_rows=48`; partition 5/8/35 |
| sanitized aggregate log directory | `v29/.scratch/rp07r-aggregate-20261212T235240Z/` |
| aggregate exit statuses | `00_uv_sync`, `01_g0_validator`, `02_doctor`, `03_test_contracts`, `04_test_seam`, `05_test_session`, `06_test_v25_port_conformance`, `07_test_evidence_store`, `08_test_artifact_paths`, and `09_final_accept` all exit 0 |
| aggregate key counts | contracts cases 218; seam 296; session 51; v25 port 124; evidence store 53; artifact paths 52; final accept `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| post-write read-only validation | actual new receipt/coverage pair validation exit 0 / pass; file digest recheck pass |

The vector-runner test's printed `execution_sha256` is a local summary digest of runner-output JSON, not the canonical domain-separated vector execution digest. The canonical digest for the final accept pair is `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`. The aggregate log does not include the forward-correction acceptance entry as an aggregate step.

### 12.4 New canonical v2 evidence identity for this matrix addendum

| item | value |
|---|---|
| final v2 `run_id` | `fc6f655b-94d5-4af8-8e46-4c34313688e5` |
| receipt schema | `v29-g1-receipt-v2`, `v=2` |
| receipt path | `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-receipt.json` |
| receipt file SHA-256 | `d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620` |
| canonical `receipt_digest` | `d42b755b9b4a966d1e833ded99aa42b278f553c9bbed73c6556d0cb6bd6c5fa0` |
| receipt verdict | `pass_green` |
| coverage schema | `v29-g1-coverage-v2`, `v=2` |
| coverage path | `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-coverage.json` |
| coverage file SHA-256 | `5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e` |
| canonical `coverage_digest` | `91e58552c5d2a988df539b4a3481680097703c5acc48aa6dc0c8aed5594a2451` |
| coverage verdict / `vector_execution` | `closed_vectors_pass` / `closed_set_executed` |
| `source_manifest_sha256` | `667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080` |
| `mapping_draft_sha256` | `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` |
| started/finished | `2026-12-12T23:53:18Z` / `2026-12-12T23:53:47Z` |
| runner SHA-256 | `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8` |
| canonical vector execution digest | `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039` |
| `external_io_count` / `retry_count` | 0 / 0 |
| scratch destroyed / cleanup proof digest | `true` / `87066d01cbf04cdf8d3a826b4026a5ec52b64db06dd8f7384410e5234134c2d6` |
| cleanup entries | 9 accept entries plus 9 vector entries |
| receipt `deviations` | exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10` |

### 12.5 Vector credit and non-credit matrix after repair

The owner-approved G1 closed-vector set is exactly `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, and `ES-VERSION-001`. In the new v2 candidate evidence, exactly those five rows executed and passed. Receipt `pass_green` is candidate closed-vector evidence only; coverage `closed_vectors_pass` under `vector_execution=closed_set_executed` is likewise not final gate approval.

| count | value |
|---|---:|
| receipt `vectors.total` | 48 |
| receipt `vectors.pass` | 5 |
| receipt `vectors.fail` | 0 |
| receipt `vectors.g1_in_scope` | 5 |
| receipt `vectors.g1_partial` | 8 |
| receipt `vectors.later_gate` | 35 |
| receipt `vectors.live` | 5 |
| coverage rows | 48 |
| coverage rows with `vector_result=pass` | 5 |
| coverage rows with `vector_result=not_run` | 43 |
| coverage rows with `check_result=pass` | 13 |
| coverage rows with `check_result=not_run` | 35 |
| partition | 5 `g1_in_scope` / 8 `g1_partial` / 35 `later_gate` |

The non-credit `g1_partial` rows remain `AM-CROSSLAYER-001`, `AM-ROLE-001`, `AM-WRITER-001`, `ES-CONFLICT-001`, `ES-REPLAY-001`, `ES-STALE-001`, `RR-003`, and `TM-GATE-001`. Together with all 35 `later_gate` rows, they account for the 43 `vector_result=not_run` rows. Passing static, fixture, or partial checks on those rows are check results only, never vector passes.

Strict ACL evidence in the same pair is `strict_ok=true`, `global_function_rows_exact=4`, `object_grants_exact/expected=159/159`, `table_probes_without_public=4`, `function_probes_without_public=4`, `fresh_session_probe_absent=8`, `probe_cleanup_absent/expected=8/8`, and default ACL observation SHA-256 `39f1c9023c777502aab171438d805d1989c983e6ae73a8c3c11c75b13506cef7`.

### 12.6 Boundary clarifications and residual matrix risk

- **DDL guard boundary:** the existing guard is only a narrow owner-role function-DDL preflight/primitive on the supported V29 migration/deployment dispatch boundary. It is not a complete migration ledger route, does not govern arbitrary privileged SQL outside supported routes, and is not production correction authorization. Real-target correction still requires exclusion of competing privileged writers and the owner gate.
- **Legacy corrected shape / catalog forensic boundary:** a corrected legacy database is expected to retain both historical schema-local revoke rows and the new global rows; a fresh post-A database has only the global rows. Catalog forensics and verification must use lineage-appropriate exact shape, must not force fresh and corrected legacy catalogs to be byte-identical, and must hard-stop on unknown or mixed lineage rather than automatically normalizing it.
- **`AM-SEARCHPATH-001` proof strength boundary:** the evidence is exact equality between frozen SQL static extraction of per-function literal/provenance and installed catalog `proconfig`, plus the caller-injection probe. It is not a general theorem for arbitrary future functions, arbitrary privileged writers, or general search-path safety, and it is not runner self-proof derived from installed-database output, runner output, or test-output authority. `W9-NOT-A-THEOREM` remains unchanged.
- **Non-file artifact-key residual validation boundary:** the v2 validator independently recomputes the 13 file-path artifact digests. The two non-file artifact keys — `v29/migrations.py#0005_runtime_projection` and `docs/reviews/v29-g1-conformance.md#section10-schema-text` — are bound in the v2 artifacts and produced from authoritative inputs, but the current validator independently checks only their presence and digest shape rather than recomputing their values. Independent recomputation for those two keys is residual hardening and is not claimed by this RP-07R repair.

No count in this addendum closes a deviation, adds a 49th vector, promotes partial rows, executes later gates, or supplies final signoff.

<!-- END RP-07R REPAIR ADDENDUM -->
