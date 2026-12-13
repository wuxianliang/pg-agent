# V29 G1 Conformance

This document preserves the historical G1S-08 two-checkpoint conformance note. The delimited authoritative schema text below is copied byte-for-byte from `docs/plans/v29-g1-implementation-plan-2026-12-12.md` §10 and must remain unchanged. The G1S-08 result is the historical skeleton closeout; the delimited RP-07 candidate addendum after it is the current candidate documentation state and does not rewrite that history.

<!-- BEGIN AUTHORITATIVE SECTION 10 SCHEMA TEXT exact-bytes sha256=0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246 -->
## 10. Receipt and coverage schema

Freeze §5 schema v0 stays the envelope. `v` remains `1`. The v0 keys remain required. G1 adds a closed set of fields. `additionalProperties` is false. The normative text is this section. The implementation copies it into `docs/reviews/v29-g1-conformance.md` and checks it in `v29/tests/test_contracts.py`. No new JSON Schema package and no new freeze-inventory path.

`deviations` stays a string array so the v0 type does not change. Effects live in `deviation_effects`.

File mode `0600`. The document must not contain a DSN, password, port, socket path, data directory, `Authorization` value, prompt, model content, reasoning, or key. `dsn_recorded` is the constant `false`. A secret-scan failure is `fail_red` even if SQL succeeded.

Canonical JSON for the digest matches `ES-CANON-001` and design §5.2: UTF-8, object keys sorted by UTF-8 bytes, separators `,` and `:`, no insignificant whitespace. Unicode code-point order is not the rule. ASCII keys, which this schema uses, sort the same either way. The checker still implements UTF-8 byte order.

`receipt_digest` is SHA-256 over ASCII `v29.g1.receipt.v1`, a NUL byte, and canonical JSON of the document without `receipt_digest`. `coverage_digest` uses domain `v29.g1.coverage.v1` the same way, over the document without `coverage_digest`.

### 10.1 Receipt shape

The JSON below is a shape. It is not a receipt from a run. Digests of executable SQL do not exist until that SQL is written.

```json
{
  "schema_id": "v29-g1-receipt-v1",
  "v": 1,
  "gate": "G1",
  "run_id": "uuid",
  "started_at": "rfc3339",
  "finished_at": "rfc3339",
  "command": ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept"],
  "verdict": "pass_green",
  "vectors": {
    "total": 48,
    "pass": 0,
    "fail": 0,
    "missing": 0,
    "not_applicable": 0,
    "g1_in_scope": 5,
    "g1_partial": 8,
    "later_gate": 35,
    "static_only": 0,
    "live": 0,
    "pending_mapping": 0
  },
  "external_io_count": 0,
  "retry_count": 0,
  "artifact_digests": {"relative/path": "sha256"},
  "receipt_digest": "sha256",
  "freeze_baseline": {
    "freeze_index_path": "docs/reviews/v29-g0-reference-freeze.md",
    "freeze_index_sha256": "190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c",
    "validator_sha256": "130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd",
    "validation_summary_sha256": "e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1",
    "inventory_match": true,
    "accepted_open_deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"]
  },
  "postgres": {
    "server_version": "PostgreSQL 18.x",
    "server_version_num": 180000,
    "major_ok": true,
    "connection": "unix_socket_scratch",
    "database_name_prefix": "v29_g1_",
    "apply_principal": "scratch_superuser",
    "dsn_recorded": false,
    "scratch_destroyed": true
  },
  "migrations": {
    "order": [
      "0001_cordis_base",
      "0002_cordis_lifecycle",
      "0003_exec_base",
      "0004_exec_runtime",
      "0005_runtime_projection",
      "0006_wasm"
    ],
    "applied_versions": [1, 2, 3, 4, 5],
    "deferred_steps": ["0006_wasm"],
    "six_step_chain_complete": false,
    "loaded_reference_as_is": false,
    "begin_commit_owned_by_runner": true,
    "ledger_rows": 5,
    "unknown_higher_version": false,
    "partial_marker": false,
    "digest_mismatch": false,
    "steps": [
      {
        "version": 5,
        "name": "0005_runtime_projection",
        "reference_path": "docs/designs/v29-g0/sql/0005_runtime_projection.sql",
        "reference_sha256": "6079a7d538b829ef2f2d3a14fdc5ad8b6e6af649641e5ffedf416045e6bf5d1e",
        "executable_path": "v29/migrations.py#0005_runtime_projection",
        "executable_sha256": "sha256-of-executed-buffer",
        "marker_digest": "same-as-executable_sha256",
        "marker_matches_executable": true,
        "function_body_policy": "none",
        "applied": "applied",
        "catalog_check": "pass"
      }
    ]
  },
  "static_checks": {
    "g0_validate_g0_artifacts": "pass",
    "executable_derivation": "pass",
    "forbidden_shapes": "pass",
    "symlink_escape": "pass"
  },
  "live_checks": {
    "parse_and_apply": "pass",
    "replay_idempotent": "pass",
    "am_mig_001": "pass",
    "am_mig_002": "pass",
    "search_path_proconfig": "pass",
    "stub_not_reference_sentinel": "pass"
  },
  "deviations": ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"],
  "deviation_effects": [
    {"id": "D2", "g1_effect": "non_blocking_for_skeleton", "blocks_vector_pass": true}
  ],
  "notes": "Skeleton checks only. vectors.pass is 0 because every manifest entry is executable:false. pass_green is not a G1 gate signature and does not satisfy freeze §4 closed-vector pass."
}
```

`applied` is `applied`, `replayed`, `deferred`, or `failed`. Version 6 on a G1 happy path is `deferred`. `catalog_check` and the check enums are `pass`, `fail`, or `not_run`. `verdict` is `pass_green`, `fail_red`, or `not_run`.

`pass_green` requires every static check `pass`, every live check `pass`, `inventory_match` true, `loaded_reference_as_is` false, `six_step_chain_complete` false, five marker rows on the happy path, `external_io_count` 0, `retry_count` 0, `vectors.pass` 0, `vectors.total` 48, and a coverage document whose blocking **checks** passed. `vectors.pass` counts only IDs whose manifest `executable` is true. A runner that marks an `executable: false` ID as `vectors.pass` is `fail_red`. A checker that requires `vectors.pass > 0` before `pass_green` is wrong under D2.

`live_checks.am_mig_001: pass` means the scratch negative cases passed. It does not move `AM-MIG-001` into `vectors.pass`.

`artifact_digests` includes the executable SQL files, `v29/migrations.py`, and the schema text committed in the G1 conformance note. It does not rewrite G0 files.

### 10.2 Coverage shape

```json
{
  "schema_id": "v29-g1-coverage-v1",
  "v": 1,
  "gate": "G1",
  "verdict": "checks_recorded",
  "vector_execution": "not_run",
  "source_manifest_sha256": "84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb",
  "mapping_draft_sha256": "2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f",
  "rows": [
    {
      "vector_id": "AM-MIG-001",
      "class": "g1_in_scope",
      "manifest_future_gates": ["G1"],
      "evidence": "live_negative_scratch",
      "check_result": "pass",
      "vector_result": "not_run",
      "blocking_for_g1_check": true
    }
  ],
  "g1_in_scope": ["AM-MIG-001", "AM-MIG-002", "AM-SEARCHPATH-001", "ES-CANON-001", "ES-VERSION-001"],
  "g1_partial": ["AM-CROSSLAYER-001", "AM-ROLE-001", "AM-WRITER-001", "ES-CONFLICT-001", "ES-REPLAY-001", "ES-STALE-001", "RR-003", "TM-GATE-001"],
  "later_gate": [],
  "covered": [],
  "missing": [],
  "not_applicable": [],
  "static_only": [],
  "pending_mapping": [],
  "coverage_digest": "sha256"
}
```

The `later_gate` array in a real document lists the 35 IDs from §5.1. The snippet leaves it empty only to keep the example short. A document with an empty `later_gate` array is invalid.

Partition rule: the arrays `g1_in_scope`, `g1_partial`, `later_gate`, `covered`, `missing`, `not_applicable`, `static_only`, and `pending_mapping` contain each of the 48 IDs exactly once. For this plan the last five of those arrays are empty, and the first three hold 5, 8, and 35. `covered` stays empty so it is not read as a vector pass. `static_only` stays empty so the eight partials, some of which are executed fixtures, are not mislabeled as static-only. Their class lives in `g1_partial`, and each row's `evidence` says whether the slice was `static_grant`, `static_source`, `fixture_port`, or `port_fail_closed`.

`class` is `g1_in_scope`, `g1_partial`, or `later_gate`. `check_result` is `pass`, `fail`, or `not_run`. `vector_result` stays `not_run` while `executable` is false.

`verdict` is:

| value | when |
|---|---|
| `incomplete` | `missing` or `pending_mapping` is non-empty, or any `blocking_for_g1_check` row has `check_result` `not_run` |
| `fail` | any blocking check is `fail` |
| `checks_recorded` | every blocking check is `pass` and `vector_execution` is `not_run` |

Do not use `complete` for a G1 coverage document. `complete` would be read as vector closure. Freeze §4's command frame still says closed vectors pass. D2 says they cannot. `checks_recorded` is the honest name.

`source_manifest_sha256` is the freeze digest of `manifest.json`. `mapping_draft_sha256` is the provenance constant `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` from the table at the top of this plan. Copy that constant. Do not open `prompt-exports/` to fill it, and do not treat a missing local note as a check failure.

<!-- END AUTHORITATIVE SECTION 10 SCHEMA TEXT -->

<!-- BEGIN G1S-08 RESULT -->
## G1S-08 result — historical skeleton closeout

result: aggregate_exit_0_pass_green_skeleton_only
aggregate_exit_code: 0
aggregate_completed_at: 2026-12-12T14:28:21Z
schema_text_sha256: 0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246
schema_text_bytes_before_finalize_sha256: 0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246
schema_text_digest_role: artifact_digests input for the authoritative §10 schema text copied in this note

### Scope of this result

This result is only the skeleton command-set result for G1S-08. It is not a G1 gate pass. `vectors.pass` is 0. The coverage verdict is `checks_recorded`, not `complete`; `vector_execution` is `not_run`. Freeze §4's closed-vector sentence is not satisfied. Contract vectors did not execute. G2-G8 did not run. D2, D4, D5, D6, D7, D8, D9, and D10 remain open and are not closed by this note.

The aggregate invoked acceptance twice: once inside `v29/tests/test_contracts.py` (`run_id` `2602081c-f610-4265-b9dd-03b83d0546e9`) and once as the final explicit `python -m v29.migrations accept` (`run_id` `43fd4e8f-1299-4972-935d-a036f35a3356`). These were separate private-cluster runs required by the authoritative plan, not the same-database replay check.

### Aggregate command chain and outcomes

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py \
&& uv run --frozen python -m v29.cli doctor \
&& uv run --frozen python v29/tests/test_contracts.py \
&& uv run --frozen python v29/tests/test_seam.py \
&& uv run --frozen python v29/tests/test_session.py \
&& uv run --frozen python v29/tests/test_v25_port_conformance.py \
&& uv run --frozen python v29/tests/test_evidence_store.py \
&& uv run --frozen python v29/tests/test_artifact_paths.py \
&& uv run --frozen python -m v29.migrations accept
```

| command | outcome |
|---|---|
| `validate_g0_artifacts.py` | exit 0; `overall_status=pass` |
| `python -m v29.cli doctor` | exit 0; imports/freeze/environment pass |
| `test_contracts.py` | exit 0; static cases 61; first independent acceptance `pass_green`; `vectors_pass=0` |
| `test_seam.py` | exit 0; cases 264; `vectors_pass=0` |
| `test_session.py` | exit 0; cases 51; gateless; `vectors_pass=0` |
| `test_v25_port_conformance.py` | exit 0; cases 124; `vectors_pass=0` |
| `test_evidence_store.py` | exit 0; cases 53; `vectors_pass=0` |
| `test_artifact_paths.py` | exit 0; cases 52; gateless; `vectors_pass=0` |
| final `python -m v29.migrations accept` | exit 0; second independent acceptance `pass_green`; `vectors_pass=0` |

### Final explicit acceptance evidence

The private files are mode `0600` and remain untracked runner evidence. This note records only status, counts, paths, and hashes; it does not copy the private JSON documents.

| item | value |
|---|---|
| final run_id | `43fd4e8f-1299-4972-935d-a036f35a3356` |
| receipt path | `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-receipt.json` |
| receipt file SHA-256 | `8f0783663d3d56e8b6610565653c581d38841fbc5f2225d400605b21dfe05a2c` |
| canonical `receipt_digest` | `da87f3bdfb006bad2d286b7fef25b544a7f4ddd986669539358f9ae8020bbf81` |
| coverage path | `v29/.scratch/receipts/43fd4e8f-1299-4972-935d-a036f35a3356-coverage.json` |
| coverage file SHA-256 | `e78a7393cce20a60e6ec3461c2fb9719667f024f9ea3a7f4927b4ab8d61729de` |
| canonical `coverage_digest` | `202a46d6f423555876a18d9430f0e555b2e7c1f73b35a0e7329d0fe397c66e71` |
| receipt verdict | `pass_green` |
| coverage verdict | `checks_recorded` |
| vector execution | `not_run` |
| post-write read-only validation | `validate_receipt=pass`; `validate_coverage=pass`; `validate_receipt_coverage_consistency=pass` |
| receipt started/finished | `2026-12-12T14:28:04Z` / `2026-12-12T14:28:21Z` |

### Artifact digests

| artifact | SHA-256 |
|---|---|
| `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` |
| `v29/cordis/schema_v1.sql` | `6e72fc12582425264296c5b867cadfdadfd152ae1d0fa8b20463352690b81f0c` |
| `v29/exec/schema_v1.sql` | `32b761060eb9e5ba798e1b83615ac08b48ca661dd1a2a126b2f9057da82b41ce` |
| `v29/migrations.py` | `45cd28dd33b075180c09db6224525c146421f2e0b7885490a25b547339543291` |
| `v29/migrations.py#0005_runtime_projection` | `ba80604cb2e230384b97c2ca999b925b0e3b005595ad3da7cb93068ea1c244e9` |

### Counts and checks

#### Vector counters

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

#### Coverage accounting

| counter | value |
|---|---:|
| rows | 48 |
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
| rows with `check_result=pass` | 13 |
| rows with `check_result=not_run` | 35 |
| rows with `vector_result=not_run` | 48 |

#### Static checks

| check | result |
|---|---|
| `executable_derivation` | `pass` |
| `forbidden_shapes` | `pass` |
| `g0_validate_g0_artifacts` | `pass` |
| `symlink_escape` | `pass` |

#### Live checks

| check | result |
|---|---|
| `am_mig_001` | `pass` |
| `am_mig_002` | `pass` |
| `parse_and_apply` | `pass` |
| `replay_idempotent` | `pass` |
| `search_path_proconfig` | `pass` |
| `stub_not_reference_sentinel` | `pass` |

`live_checks.am_mig_001=pass` is the scratch ledger negative-matrix aggregate. In this implementation it is emitted only after all eight negative cases pass: `digest_mismatch`, `unknown_higher_version`, `deferred_marker`, `gap`, `marker_without_objects`, `objects_without_marker`, `skip_to_step3`, and `apply_step6`. This is check evidence only and does not move `AM-MIG-001` or any other manifest ID into `vectors.pass`.

#### Migration and PostgreSQL observations

| observation | value |
|---|---|
| PostgreSQL server version text | `PostgreSQL 18.4 on aarch64-apple-darwin25.6.0, compiled by Apple clang version 21.0.0 (clang-2100.1.1.101), 64-bit` |
| PostgreSQL `server_version_num` | `180004` |
| major version accepted | `true` |
| connection class | `unix_socket_scratch` |
| DSN recorded | `false` |
| apply principal | `scratch_superuser` |
| scratch destroyed by runner | `true` |
| migration order entries | 6 |
| applied versions | `[1, 2, 3, 4, 5]` |
| deferred steps | `["0006_wasm"]` |
| ledger rows | 5 |
| six-step chain complete | `false` |
| reference SQL loaded as-is | `false` |
| runner owned BEGIN/COMMIT | `true` |
| same-database replay | `pass`; second apply added zero versions |
| happy-path unknown higher version | `false` |
| happy-path partial marker | `false` |
| happy-path digest mismatch | `false` |
| external IO count | 0 |
| retry count | 0 |

### Deviation and closure statements

- Open deviations carried by the receipt: `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. None is closed by this result.
- `D2` remains non-blocking for the skeleton command set and blocks any vector-pass claim.
- `D10` remains blocking for the live half; this run satisfied the live skeleton checks but does not close D10 for `0006` or G2-G8.
- `pass_green` here is the §10 receipt verdict for the skeleton migration runner only. It is not a G1 gate signature, not vector closure, and not satisfaction of freeze §4's closed-vector sentence.

### G1-DEFAULT-ACL-001 accepted deviation (historical v1 skeleton state)

- Owner acceptance: 2026-12-12, recorded in `docs/reviews/v29-g1-deviation-ledger.md` §4.1 with status `accepted_g1_deviation`. The acceptance followed live PostgreSQL 18.4 probes showing that the four function default-ACL probes still displayed `PUBLIC EXECUTE` because the per-schema function default revocation does not remove the global default `PUBLIC EXECUTE` grant.
- The final run's live validation did not claim exact proof of those four function default revokes. It proved exact object-level ACLs for installed objects and proved that the four table default-ACL probes had no `PUBLIC` grant; the four function probe outcomes were handled only under `accepted_g1_deviation`.
- `G1-DEFAULT-ACL-001` is not in the receipt `deviations` array, which remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. It does not pass any vector, does not close D2/D4-D10, does not satisfy freeze §4's closed-vector sentence, and is not G1 gate closure.

### Cleanup

- Final receipt field `postgres.scratch_destroyed`: `true`.
- Post-aggregate filesystem check: `v29/.scratch/pg/` existed with entry count 0 and contained no leftover cluster data directories.
- Receipt and coverage files are mode `0600`; scratch runtime output remains untracked.

<!-- END G1S-08 RESULT -->

<!-- BEGIN RP-07 CANDIDATE ADDENDUM -->
## RP-07 candidate addendum — strict ACL and closed-vector evidence

> **Non-closure:** this addendum records candidate evidence only. It is not independent reviewer PASS, not owner `OG-ACL-REFREEZE-DIGEST`, not owner `OG-FINAL-G1-SIGNOFF`, not production correction authorization (`OG-REAL-TARGET-CORRECTION` remains unauthorized), not G2-G8 execution, and not final G1 gate pass. Any post-review byte change invalidates affected evidence.

### RP-07.1 Candidate and authorization state

| item | value |
|---|---|
| candidate commit | `61837ae` (`61837aea1d71a4e1e356aae7c37199b18754a973`) |
| candidate status | pending independent Review and owner final signoff |
| final G1 gate claim | none |
| owner digest signoff | `OG-ACL-REFREEZE-DIGEST` pending |
| owner final signoff | `OG-FINAL-G1-SIGNOFF` pending |
| production correction | `OG-REAL-TARGET-CORRECTION` not authorized; no production correction claimed |

This is only the documentation portion of RP-07. It does not create the independent review artifact required before RP-08 and does not self-approve the candidate.

### RP-07.2 Owner-approved A+C repair boundary

| repair point | candidate documentation |
|---|---|
| owner-approved **A** | exactly four function default-privilege `REVOKE` statements changed from schema-local to global in the new freeze, while preserving the four table default statements and every explicit object ACL |
| owner-approved **C** | lineage-preserving transactional, idempotent, auditable forward correction for legacy databases, without replaying migrations, rewriting markers, inventing version 7, reusing deferred version 6, or editing historical receipts |
| RP-03 enforcement | the new freeze removes the `G1-DEFAULT-ACL-001` bypass/accepted-deviation allowance; strict ACL is enforced rather than accepted |
| RP-04 implementation boundary | legacy forward-correction and later function-DDL guard implementation paths include `v29/correction_g1_default_acl.py` and `v29/tests/test_forward_correction.py`; this is not production correction because `OG-REAL-TARGET-CORRECTION` is not authorized |

### RP-07.3 v2 receipt/coverage semantics addendum

The authoritative §10 schema block above is byte-for-byte unchanged and remains v1-only with digest `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246`. Because that block does not describe the RP-07 v2 evidence shape, the candidate semantics are documented here as an addendum rather than by altering the schema block.

| semantic | v2 candidate rule |
|---|---|
| identity | receipt uses `schema_id=v29-g1-receipt-v2` and `v=2`; coverage uses `schema_id=v29-g1-coverage-v2` and `v=2` |
| digest domains | canonical digests use `v29.g1.receipt.v2` and `v29.g1.coverage.v2`; cleanup proof uses `v29.g1.cleanup-proof.v2` |
| runner binding | receipt `vector_execution` and coverage `runner_execution` bind the same runner identity, runner digest, ordered closed-vector IDs, vector digests, ES golden binding, per-vector results, and execution digest |
| pass semantics | receipt `pass_green` requires exactly five passing closed vectors, zero failed closed vectors, `live=5`, passing static/live checks, strict ACL evidence, cleanup proof, zero external IO, and zero retries |
| coverage semantics | coverage `closed_vectors_pass` requires all blocking checks to pass and exactly the five `g1_in_scope` rows to pass as vectors under `vector_execution=closed_set_executed` |
| non-credit rule | the eight `g1_partial` rows and 35 `later_gate` rows must remain `vector_result=not_run` with no runner credit; they are not vector passes |
| consistency rule | receipt and coverage bind the same `run_id`, artifact digests, freeze baseline, runner evidence, cleanup proof, and strict ACL evidence |

### RP-07.4 Final v2 evidence identity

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

The receipt notes themselves state the boundary: closed-vector evidence only; `pass_green` is not final G1 gate approval or owner signoff.

### RP-07.5 Strict ACL evidence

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

### RP-07.6 Closed-vector execution

The owner-approved G1 closed-vector set is exactly `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, and `ES-VERSION-001`. In the final v2 run, exactly those five vectors executed and passed through runner `v29-g1-vector-runner-v1`.

| runner/evidence item | value |
|---|---|
| runner identity | `v29-g1-vector-runner-v1` |
| runner SHA-256 | `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8` |
| execution status | `executed` |
| execution digest | `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039` |
| `ES-CANON-001` golden SHA-256 | `19b9f479b380e563c67c6d5d26cf82ab5ff317bd8285fb5a5ecdc74f09d6f184` |
| golden request/response SHA-256 | `75a4888c7a86e9389785998cb7f07f0ca783479891de32cecf35d2d1ea0002cb` / `f272640a1147e3e9d492f5cc47d83ea54d849f9934912670336f90b45b3fdb67` |

| vector ID | vector digest | result | vector result digest |
|---|---|---|---|
| `AM-MIG-001` | `fcc0468830a7f105adc80e12851dc4cb03bcb123c4fc681391cb71b664b0348a` | `pass` | `b9d0ddbbda8b734cfea9ab9e064fda583c2cc46f01d0cf86111a9cd54e4c5b39` |
| `AM-MIG-002` | `f52b7d77506370e2b082fb198e990baccf9c26fd66a12d51d9ce39b2e6c55ee5` | `pass` | `2b041507a9092a07ef524e6557eccb88dc06000938bd7549b16f40670354272d` |
| `AM-SEARCHPATH-001` | `14ed9b7c86a2e01814f35eb945d44062918c8ec5fd00459a5faaf5c8391334e9` | `pass` | `0ff10186691e5a24fdcdd0116ea760a19dfce2b6cec0edc69f101a9cf014eb8a` |
| `ES-CANON-001` | `74bee0ac3c751ff63c68cc8214ada395ae181599982d2d1e99c27d79538f3589` | `pass` | `00b08c279c1778d8e36cf9d5d499c48747b362553f026a51487a3cfc68016323` |
| `ES-VERSION-001` | `a0983c29b1b4de5bb2e17678aa14bbfd167700534b7214e75d381605a2e75fe2` | `pass` | `e8081ab8f691c9199860fe54bf166129ac1b5b88eb050ca7c1eb9275503288a5` |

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

The coverage document therefore has five `vector_result=pass` rows and 43 `vector_result=not_run` rows. The partition remains 5/8/35. The eight partial rows and 35 later-gate rows must not be described as vector passes.

### RP-07.7 Freeze baseline and artifact binding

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

Additional v2 artifact digests bound by the receipt:

| artifact | SHA-256 |
|---|---|
| `v29/contracts/envelope.py` | `fed0ec5e2e0ff74898f65ab276ef4e2459594cf2fb72110eaef8736e8e736cfa` |
| `v29/contracts/errors.py` | `917df98cb153df321761385bed1afba5f94cc92cd6e923a085c8a9a154447b25` |
| `v29/contracts/identity.py` | `64648a124bfb7aed0cd48d0fde74cbfeec4987d113c47c1005e1c965eb257133` |
| `v29/cordis/schema_v1.sql` | `3257e13595393073c349b6e4e9c65e1ee196d80ef1448041f98a3abcabae097c` |
| `v29/exec/schema_v1.sql` | `bac2690530ec55ebba3dd5ed881802617f39df188f26c1f36cd88fceae0916da` |
| `v29/exec/seam.py` | `f6597ab1a4a6ff74ab68d520ff89726f7603d2a7f70f5a913f0d90b631d1f420` |
| `v29/g1_vector_runner.py` | `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8` |
| `v29/migrations.py` | `334f0b2343f33c66dab06ada0595eab1c60291324e0dfa018a2591300277e5b4` |
| `v29/migrations.py#0005_runtime_projection` | `b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440` |

### RP-07.8 Aggregate command-log context, distinct from the canonical receipt

The separate private aggregate log directory `v29/.scratch/rp06-clean-install-20261212T223602Z/` records an exit code 0 row for each of its nine commands. These log outcomes are aggregate context only; they are not the canonical final explicit accept receipt/coverage documents identified above and are not independent review.

| aggregate log | recorded outcome |
|---|---|
| `01-validate-g0.log` | exit 0; `overall_status=pass`; executable closed set 5/5 in artifact validation |
| `02-doctor.log` | exit 0; `doctor=pass`; imports/freeze/environment pass |
| `03-contracts.log` | exit 0; static cases 190; internal `migration_accept=pass_green` with `vectors_pass=5` |
| `04-seam.log` | exit 0; cases 296 |
| `05-session.log` | exit 0; cases 51; gateless |
| `06-v25-port.log` | exit 0; cases 124 |
| `07-evidence-store.log` | exit 0; cases 53 |
| `08-artifact-paths.log` | exit 0; cases 52; gateless |
| `09-final-accept.log` | exit 0; final accept `pass_green` with `vectors_pass=5`; the canonical evidence artifact is the final v2 receipt/coverage pair in §RP-07.4 |

### RP-07.9 Deviation and status transition

- The historical `G1-DEFAULT-ACL-001` owner-accepted deviation is superseded/resolved **for this candidate** by the A+C repair path and strict evidence. The historical owner acceptance, the historical v1 receipt, and the historical G1S-08/G1S-09 evidence tables remain unmodified history; this addendum does not erase or rewrite those facts.
- The candidate receipt `deviations` array remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. D2/D4-D10 remain open within their original boundaries, and none is closed by this candidate documentation.
- D2's meaning changed only to the extent that the five owner-authorized closed vectors can count as vector results. The eight `g1_partial` rows still cannot be credited as vector passes, and the 35 `later_gate` rows remain non-credit rows.

### RP-07.10 Remaining decision conditions

Independent Review must still pass the exact candidate commit and artifact digests, and the owner must still sign that exact reviewed candidate under `OG-FINAL-G1-SIGNOFF`; `OG-ACL-REFREEZE-DIGEST` also remains pending. Until those events occur, the strongest truthful statement is: candidate evidence records strict ACL validation and five closed-vector passes, but V29 G1 is not finally passed.

<!-- END RP-07 CANDIDATE ADDENDUM -->

<!-- BEGIN RP-07R REPAIR ADDENDUM -->
## RP-07R repair addendum — post-review artifact binding and validation evidence

> **Non-closure:** this RP-07R addendum records post-review working-tree repair evidence only. It is **not** independent reviewer PASS, **not** a final G1 gate pass, **not** owner `OG-ACL-REFREEZE-DIGEST`, and **not** owner `OG-FINAL-G1-SIGNOFF`. It does **not** authorize production correction (`OG-REAL-TARGET-CORRECTION` remains unauthorized), does **not** execute or close G2-G8, and does **not** close D2 or D4-D10. No repair commit was created for this RP-07R documentation/repair pass.

### RP-07R.1 Review facts and repair status

| item | value |
|---|---|
| reviewed commit | `dcbc08b` (`dcbc08bb3ea5e107936a1a08206b0077699a383a`) |
| independent review verdict | `ACCEPT_WITH_FIXES` |
| blocking finding 1 | the v2 artifact candidate digest binding was incomplete |
| blocking finding 2 | `v29/README.md` still described v1 skeleton semantics (`vectors.pass` always 0 / coverage `not_run` / `checks_recorded` as the only honest verdict) |
| repair evidence status | post-review working-tree repair evidence; it is not evidence that the reviewed commit itself contained these repairs |
| commit/signoff status | no commit was created in this repair pass; this addendum is not owner approval, independent reviewer PASS, or final signoff |

The earlier RP-07 candidate addendum's `pending` rows record the candidate-documentation state when that addendum was written; this RP-07R addendum layers the later review and repair facts without rewriting that history. The first repair is implemented in the working tree by synchronized code/test binding changes and validated evidence below. The second repair is the `v29/README.md` documentation update to current v2 closed-vector semantics; that documentation repair is outside the executable artifact digest set and does not itself create gate approval.

### RP-07R.2 Artifact digest binding repair

`_artifact_digests` in `v29/migrations.py` and `EXECUTABLE_FILE_DIGEST_PATHS` in `v29/tests/test_contracts.py` were extended in sync. The newly bound file digests are:

| newly bound artifact | SHA-256 |
|---|---|
| `v29/correction_g1_default_acl.py` | `56840194b3e2b19ba26dd2be012405c4f2bac69e86df3b913ffbb62507e903a4` |
| `v29/tests/test_contracts.py` | `520b0e0274ec7e4e87e34d0d068c33b4bef1d9344759fad25cd7f223d3399012` |
| `v29/tests/test_forward_correction.py` | `620ec9e096b1d739c32f99fd2b6398b2598bd346317571598ad134ea44237910` |
| `v29/tests/test_g1_vector_runner.py` | `abeeda3d497571dbdb5acb5523a9cbcc42c13e3dd30db765a4e443fd798308e9` |
| `v29/tests/test_seam.py` | `0da86db7b99fa45de07a24d7e966d989e60f2dafab212700616736f296d43153` |

The pre-existing runner/seam/canonical binding paths, including the contract modules, SQL files, step fragment, and schema text, are retained. The post-repair receipt binds exactly 15 artifact digest entries: 13 files plus the `0005_runtime_projection` executable fragment plus the §10 schema-text fragment. The `v29/migrations.py` digest in this post-repair pair reflects the working-tree repair bytes; the earlier RP-07 candidate digest remains historical pre-repair evidence. The full post-repair binding set is:

| artifact digest key | SHA-256 |
|---|---|
| `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` |
| `v29/contracts/envelope.py` | `fed0ec5e2e0ff74898f65ab276ef4e2459594cf2fb72110eaef8736e8e736cfa` |
| `v29/contracts/errors.py` | `917df98cb153df321761385bed1afba5f94cc92cd6e923a085c8a9a154447b25` |
| `v29/contracts/identity.py` | `64648a124bfb7aed0cd48d0fde74cbfeec4987d113c47c1005e1c965eb257133` |
| `v29/cordis/schema_v1.sql` | `3257e13595393073c349b6e4e9c65e1ee196d80ef1448041f98a3abcabae097c` |
| `v29/correction_g1_default_acl.py` | `56840194b3e2b19ba26dd2be012405c4f2bac69e86df3b913ffbb62507e903a4` |
| `v29/exec/schema_v1.sql` | `bac2690530ec55ebba3dd5ed881802617f39df188f26c1f36cd88fceae0916da` |
| `v29/exec/seam.py` | `f6597ab1a4a6ff74ab68d520ff89726f7603d2a7f70f5a913f0d90b631d1f420` |
| `v29/g1_vector_runner.py` | `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8` |
| `v29/migrations.py` | `cebaea363d1ef2f8cdaa9f942a25522308f309b99fe62c04242832e35ebab4d7` |
| `v29/migrations.py#0005_runtime_projection` | `b66f29b80fe7c7615abcc518c9efc1dedcc5e324a135322fd5430cd9711e1440` |
| `v29/tests/test_contracts.py` | `520b0e0274ec7e4e87e34d0d068c33b4bef1d9344759fad25cd7f223d3399012` |
| `v29/tests/test_forward_correction.py` | `620ec9e096b1d739c32f99fd2b6398b2598bd346317571598ad134ea44237910` |
| `v29/tests/test_g1_vector_runner.py` | `abeeda3d497571dbdb5acb5523a9cbcc42c13e3dd30db765a4e443fd798308e9` |
| `v29/tests/test_seam.py` | `0da86db7b99fa45de07a24d7e966d989e60f2dafab212700616736f296d43153` |

The v2 negative validation injects a stale digest (`0` repeated 64 times) into each of all 13 file binding keys in the receipt negative matrix and again in the coverage negative matrix; every such mutated document is rejected. A separate exact-sync check compares the file-binding list produced by `_artifact_digests` with `EXECUTABLE_FILE_DIGEST_PATHS`, so a one-sided future edit is a static failure.

### RP-07R.3 Private JSON write hardening repair and residual scope

`_write_private_json` now refuses to write when the final path is a symlink or when any parent path component is a symlink, before creating or writing the private JSON. The static negative test creates a temporary symlinked parent, proves that the write is rejected, and proves that no file was written through that parent.

This hardening is deliberately scoped to the receipt/coverage private JSON write paths that use `_write_private_json`. It does not broaden the wider scratch-cluster path-hardening envelope; that broader hardening remains residual hardening work and is not claimed here.

### RP-07R.4 Validation facts for the post-repair working tree

These are records of already completed validation. This addendum does not rerun them and does not inflate them into final approval. The underscore-prefixed `_check_static` and `_check_static_contracts` entries are direct private-helper validation invocations, not new public entry points and not changes to the §11 command shape.

| validation | recorded result |
|---|---|
| direct `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | exit 0; `overall_status=pass` |
| direct `uv run --frozen python v29/tests/test_g1_vector_runner.py` | exit 0; cases 37; `vectors_pass=5`; printed summary `execution_sha256=1c037ea297669275b647b72ce334c076c9fe0c3458b6ebd43f9ea721b88506ce` |
| direct `_check_static` invocation | exit 0; `static_preflight=pass`; the hygiene line reports `vectors_pass=0`, which is static-preflight non-credit semantics only |
| direct `_check_static_contracts` invocation | exit 0; cases 218; `coverage_rows=48`; partition 5/8/35 |
| post-write read-only validation of the actual new receipt/coverage pair | exit 0 / pass; file digest recheck pass |

The vector-runner test's printed `execution_sha256` is a local SHA-256 summary of the runner-output JSON. It is **not** the canonical domain-separated vector execution digest. The canonical `vector_execution.execution_digest` in the final accept evidence is `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`.

The sanitized full aggregate log directory is `v29/.scratch/rp07r-aggregate-20261212T235240Z/`. Its recorded command outcomes are:

| aggregate log item | recorded result |
|---|---|
| `00_uv_sync` | exit 0 |
| `01_g0_validator` | exit 0; `overall_status=pass` |
| `02_doctor` | exit 0 |
| `03_test_contracts` | exit 0; contract static cases 218; internal `migration_accept=pass_green` with `vectors_pass=5` |
| `04_test_seam` | exit 0; cases 296 |
| `05_test_session` | exit 0; cases 51 |
| `06_test_v25_port_conformance` | exit 0; cases 124 |
| `07_test_evidence_store` | exit 0; cases 53 |
| `08_test_artifact_paths` | exit 0; cases 52 |
| `09_final_accept` | exit 0; final accept `migration_accept=pass_green exit_code=0 vectors_pass=5` |

This log directory is evidence context for the exact commands it contains. It does not retroactively add the independent vector-runner test or the forward-correction acceptance entry to the §11 aggregate shape.

### RP-07R.5 New canonical v2 final-accept evidence identity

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
| coverage verdict | `closed_vectors_pass` |
| coverage `vector_execution` | `closed_set_executed` |
| `source_manifest_sha256` | `667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080` |
| `mapping_draft_sha256` | `2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f` |
| started/finished | `2026-12-12T23:53:18Z` / `2026-12-12T23:53:47Z` |
| runner identity | `v29-g1-vector-runner-v1` |
| runner SHA-256 | `2f8f60d7f535d1e2a54530782affadb6eebd05547dc776885750072f0eda5ae8` |
| canonical vector execution digest | `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039` |
| `external_io_count` / `retry_count` | 0 / 0 |
| `postgres.scratch_destroyed` | `true` |
| cleanup proof digest | `87066d01cbf04cdf8d3a826b4026a5ec52b64db06dd8f7384410e5234134c2d6` |
| cleanup entries | 9 accept entries plus 9 vector entries |

The owner-approved G1 closed-vector set remains exactly `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, and `ES-VERSION-001`. In this v2 candidate evidence exactly those five rows have vector credit. The eight `g1_partial` rows and 35 `later_gate` rows remain non-credit rows and must not be described as vector passes.

| receipt/coverage count | value |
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

The v2 receipt `deviations` array remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`.

### RP-07R.6 Boundary clarifications that remain in force

- **DDL guard boundary:** the existing guard is only a narrow owner-role function-DDL preflight/primitive on the supported V29 migration/deployment dispatch boundary. It is not a complete migration ledger route, does not govern arbitrary privileged SQL outside supported routes, and is not production correction authorization. Real-target correction still requires exclusion of competing privileged writers and the owner gate.
- **Legacy corrected shape / catalog forensic boundary:** a corrected legacy database is expected to retain both historical schema-local revoke rows and the new global rows; a fresh post-A database has only the global rows. Catalog forensics and verification must therefore use the lineage-appropriate exact shape. Fresh and corrected legacy catalogs must not be forced to be byte-identical. Unknown or mixed lineage is a hard-stop and must not be automatically normalized.
- **`AM-SEARCHPATH-001` proof strength boundary:** the evidence strength is exact equality between frozen SQL static extraction of each function literal/provenance and the installed catalog `proconfig`, plus the caller-injection probe. It is not a proof for arbitrary future functions, arbitrary privileged writers, or a general search-path safety theorem. It is also not runner self-proof: the authoritative literal/provenance is not derived from installed-database output, runner output, or test-output authority. The `W9-NOT-A-THEOREM` boundary is unchanged.
- **Non-file artifact-key residual validation boundary:** the v2 validator independently recomputes the 13 file-path artifact digests. The two non-file artifact keys — `v29/migrations.py#0005_runtime_projection` and `docs/reviews/v29-g1-conformance.md#section10-schema-text` — are bound in the v2 artifacts and produced from authoritative inputs, but the current validator independently checks only their presence and digest shape rather than recomputing their values. Independent recomputation for those two keys is residual hardening and is not claimed by this RP-07R repair.

### RP-07R.7 Remaining decision condition

The strongest truthful statement remains that the post-review working tree has candidate repair evidence for complete artifact binding and five closed-vector passes. Final G1 closure still requires the authorized independent-review and owner-signoff path for the exact bytes being approved. Until then, this RP-07R evidence does not close the gate, does not close D2/D4-D10, does not execute G2-G8, and does not authorize real-target correction.

<!-- END RP-07R REPAIR ADDENDUM -->
