# V29 G1 Deviation Ledger

Status: **historical G1S-09 closeout deviation ledger, plus the delimited RP-07 candidate addendum in §6**. The historical sections record only the G1 skeleton slice for `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, and `D10`. The RP-07 addendum is the current candidate documentation state; the addendum does not edit, close, or claim to close any item in the G0 ledger or signoff package, and neither the historical sections nor the addendum closes any deviation.

## 1. Authority and references

Read-only references:

- `docs/reviews/v29-g0-deviation-ledger.md` — original G0 open-deviation states.
- `docs/reviews/v29-g0-signoff-package.md` — owner Decision A and externally recorded approval.
- `docs/plans/v29-g1-implementation-plan-2026-12-12.md` §12 — the exact authority for G1 deviation handling.
- `docs/reviews/v29-g1-conformance.md` — finalized G1S-08 skeleton-check evidence.
- Final private receipt and coverage documents for run `43fd4e8f-1299-4972-935d-a036f35a3356`.

Owner approval facts carried forward without modification:

| item | value |
|---|---|
| owner decision | Decision A, `APPROVE` |
| approved digest baseline | `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` |
| `accepted_open_deviations` | `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10` |
| signoff meaning | the owner accepted technically open deviations; the approval did not resolve them |

The G0 ledger and G0 signoff package remain read-only references for this G1 ledger. This file is a pointer and consequence record, not an amendment to either document.

## 2. Final run evidence identity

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
| receipt `deviations` | `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10` |
| receipt `deviation_effects` | `D2`: `non_blocking_for_skeleton` plus `blocks_vector_pass=true`; `D10`: `blocking_for_live_half` |
| receipt started/finished | `2026-12-12T14:28:04Z` / `2026-12-12T14:28:21Z` |
| artifact digest: `docs/reviews/v29-g1-conformance.md#section10-schema-text` | `0b08853e97862c0a99b6634c309f6af6564682d5bfeb5e3685fe04a9eda81246` |
| artifact digest: `v29/cordis/schema_v1.sql` | `6e72fc12582425264296c5b867cadfdadfd152ae1d0fa8b20463352690b81f0c` |
| artifact digest: `v29/exec/schema_v1.sql` | `32b761060eb9e5ba798e1b83615ac08b48ca661dd1a2a126b2f9057da82b41ce` |
| artifact digest: `v29/migrations.py` | `45cd28dd33b075180c09db6224525c146421f2e0b7885490a25b547339543291` |
| artifact digest: `v29/migrations.py#0005_runtime_projection` | `ba80604cb2e230384b97c2ca999b925b0e3b005595ad3da7cb93068ea1c244e9` |

The final evidence is skeleton evidence only. `vectors.pass` remains `0`, all 48 coverage rows have `vector_result=not_run`, contract vectors did not execute, freeze §4's closed-vector sentence is not satisfied, and no G1 gate closure is claimed. G2-G8 did not run. Post-write read-only validation of the actual receipt/coverage files passed all three `test_contracts` validators.

## 3. Summary states

| id | G0 state | G1 consequence authority in §12 | current status |
|---|---|---|---|
| `D2` | `open_partially_reduced` | non-blocking for the skeleton command set; blocking for any vector-pass claim | `open_partially_reduced`, still open |
| `D4` | `open` | non-blocking for migration and schema; blocking for vendoring or executing V25 source | `open` |
| `D5` | `open` | non-blocking while bytes match the approved baseline; blocking on any drift | `open` |
| `D6` | `open` | non-blocking in G1; JS/TS zero-import remains a G6 risk | `open` |
| `D7` | `open` | non-blocking in G1; W9 COMMIT-in-flight remains evidence, not a theorem | `open` |
| `D8` | `open` | non-blocking in G1; platform/UID/trusted-root choices remain unselected | `open` |
| `D9` | `open` | blocking for G1 closeout until the §10 schemas validate inside `test_contracts.py`; non-blocking for G2-G8 | `open, G1 slice specified` |
| `D10` | `open_reduced` | blocking for the live G1 half | `open`; the live G1 skeleton half has evidence, but `0006` and G2-G8 remain unexecuted |

## 4. Per-deviation record

### D2 — executable vector corpus remains absent

- **G0 state:** `open_partially_reduced`. Machine-readable contract vectors existed, but entries explicitly remained non-executable.
- **G1 slice/consequence under §12:** non-blocking for the skeleton command set and blocking for any vector-pass claim. Executable fixtures, a runner manifest, and `ES-CANON-001` golden bytes do not exist. Migration accept and port-shape tests may pass, but `vectors.pass` stays `0`. G1 must not edit `manifest.json`; `owner_signed` stays false, `runner` stays null, and `executable` stays false.
- **Evidence from this run:** final receipt verdict `pass_green`; receipt vector counters `total=48`, `pass=0`, `fail=0`, `g1_in_scope=5`, `g1_partial=8`, `later_gate=35`; coverage verdict `checks_recorded`; coverage `vector_execution=not_run`; all 48 vector rows have `vector_result=not_run`.
- **Current status:** `open_partially_reduced`, still open.
- **Why it remains open:** the manifest entries were not made executable, no vector runner manifest or executable vector corpus was created, `ES-CANON-001` golden bytes remain unpinned, and no contract vector executed. The green skeleton result is check evidence only.

### D4 — V25 vendored per-file inventory remains incomplete

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** non-blocking for migration and schema, but blocking for vendoring or executing V25 source. G1 does not copy `v25/**` and does not add a production adapter. Port conformance uses `test_v25_port_conformance.py`; a missing per-file vendored digest means G1 cannot vendor.
- **Evidence from this run:** the final aggregate reports `uv run --frozen python v29/tests/test_v25_port_conformance.py` exit 0 with 124 cases. That is fixture port-conformance evidence only. The final receipt artifact digest list contains G1 executable artifacts, not a vendored V25 per-file inventory.
- **Current status:** `open`.
- **Why it remains open:** no complete vendored V25 path/digest inventory was produced or approved in this run, and G1 neither vendored nor executed V25 source as a production adapter.

### D5 — approved baseline remains a working-tree digest baseline

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** non-blocking while bytes match the approved baseline and blocking on any drift. The approved baseline is the working-tree digest set, not a git commit. The runner compares current bytes to the freeze index and the two signoff companion digests; it does not rehash and adopt a new baseline. Drift is `fail_red`. HEAD equality is not the check.
- **Evidence from this run:** receipt `freeze_baseline.inventory_match=true`; freeze index SHA-256 `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c`; validator SHA-256 `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd`; validation-summary SHA-256 `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1`; static check `g0_validate_g0_artifacts=pass`.
- **Current status:** `open`.
- **Why it remains open:** the run verified byte equality with the approved working-tree digest baseline, but it did not convert that baseline into a clean committed digest baseline and did not remove the underlying drift risk.

### D6 — JS/TS zero-import remains a G6 risk

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** non-blocking. JS/TS zero-import is a G6 risk. G1 does not add a jco or toolchain task, does not treat C/C++ as a substitute, and does not apply `0006`. The receipt lists D6 under the later-gate effect.
- **Evidence from this run:** applied migration versions are `[1, 2, 3, 4, 5]`; deferred steps are `["0006_wasm"]`; `six_step_chain_complete=false`; no G1 evidence claims wasm or JS/TS toolchain execution.
- **Current status:** `open`.
- **Why it remains open:** G1 intentionally deferred `0006_wasm` and did not validate jco, the JS/TS toolchain, or zero-import behavior; those remain later-gate work.

### D7 — W9 COMMIT-in-flight remains evidence rather than a theorem

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** non-blocking. W9 COMMIT-in-flight stays evidence, not a theorem. G1 may create the `0004` restore tables and the `restore_epoch_record_check` stub, but must not claim a restore or crash theorem. All `RR-*` IDs stay out of `vectors.pass`. The `RR-003` port slice does not close D7.
- **Evidence from this run:** migration step `0004_exec_runtime` applied with `catalog_check=pass`; the `RR-003` coverage row is `g1_partial`, evidence `port_fail_closed`, `check_result=pass`, and `vector_result=not_run`; all other `RR-*` rows are later-gate rows with `check_result=not_run` and `vector_result=not_run`.
- **Current status:** `open`.
- **Why it remains open:** no restore drill, crash-window experiment, or COMMIT-in-flight proof was executed in G1. The `RR-003` fixture port slice is only partial fail-closed evidence and does not establish the broader restore/crash claim.

### D8 — platform, UID, and trusted-root decisions remain unselected

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** non-blocking. G3 platform, owner/child UID, and trusted-root choices stay unselected. G1 symlink and runtime-replacement refusals are the §13 hard gate only; they do not freeze a trusted root and do not pass `TM-PROC-002`.
- **Evidence from this run:** final aggregate `uv run --frozen python v29/tests/test_artifact_paths.py` exit 0 with 52 gateless cases. In the coverage rows, `TM-PROC-002` remains `later_gate`, evidence `none`, `check_result=not_run`, `vector_result=not_run`, and `blocking_for_g1_check=false`.
- **Current status:** `open`.
- **Why it remains open:** the artifact/evidence path refusal is separate gateless evidence only. It does not select the G3 platform matrix, owner/child UID model, trusted root, or G8 security matrix, and it is not `TM-PROC-002` vector execution.

### D9 — G1 receipt/coverage slice specified, later schemas not expanded

- **G0 state:** `open`.
- **G1 slice/consequence under §12:** blocking for G1 closeout until the §10 schemas validate inside `test_contracts.py`; non-blocking for G2-G8. G1 specifies and checks the G1 receipt and coverage documents. That does not expand G2-G8 schemas and does not close D9. The required wording is `D9 open, G1 slice specified`.
- **Evidence from this run:** final aggregate `uv run --frozen python v29/tests/test_contracts.py` exit 0 with 61 static cases before its independent acceptance; the final receipt and coverage documents exist with canonical `receipt_digest` `da87f3bdfb006bad2d286b7fef25b544a7f4ddd986669539358f9ae8020bbf81` and canonical `coverage_digest` `202a46d6f423555876a18d9430f0e555b2e7c1f73b35a0e7329d0fe397c66e71`.
- **Current status:** `open, G1 slice specified`.
- **Why it remains open:** only the G1 receipt/coverage slice is specified and checked. G2-G8 receipt/coverage schemas and examples remain unexpanded, so the G0 deviation cannot be closed.

### D10 — live G1 skeleton evidence exists, but execution coverage remains incomplete

- **G0 state:** `open_reduced`.
- **G1 slice/consequence under §12:** blocking for the live G1 half. Static `validate_g0_artifacts.py` remains a precondition. G1 adds live parse and execution of executable steps 1-5 and the ledger negatives. A static-only result is `not_run` or `fail_red`, never `pass_green`. D10 stays open for every gate this run did not execute, including `0006` and G2-G8.
- **Evidence from this run:** `validate_g0_artifacts.py` exit 0 in the aggregate; PostgreSQL server version text `PostgreSQL 18.4 on aarch64-apple-darwin25.6.0, compiled by Apple clang version 21.0.0 (clang-2100.1.1.101), 64-bit`, `server_version_num=180004`, major accepted; connection class `unix_socket_scratch`; applied versions `[1, 2, 3, 4, 5]`; five ledger rows; all final-receipt static checks passed; all final-receipt live checks passed (`parse_and_apply`, `replay_idempotent`, `am_mig_001`, `am_mig_002`, `search_path_proconfig`, `stub_not_reference_sentinel`); receipt verdict `pass_green`; scratch destroyed by the runner; post-aggregate `v29/.scratch/pg/` entry count was 0.
- **Current status:** `open`; the live G1 skeleton half has evidence, but `0006` and G2-G8 remain unexecuted.
- **Why it remains open:** the live skeleton checks passed for derived executable steps 1-5, but `0006_wasm` was deferred, no contract vector executed, and no G2-G8 migration/runtime/gate evidence exists. This run therefore reduces neither the remaining `0006` obligation nor any later-gate obligation.

## 4.1 G1-DEFAULT-ACL-001 — per-schema function default revoke is ineffective (historical v1 skeleton state)

- **Owner decision:** accepted on 2026-12-12. The owner selected "接受 G1 偏差并继续" after live PostgreSQL 18.4 probes showed that per-schema `ALTER DEFAULT PRIVILEGES ... IN SCHEMA ... REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` does not remove the global default `PUBLIC EXECUTE` grant.
- **Frozen behavior retained:** the frozen reference SQL and its digests are unchanged. G1 does not rewrite the four per-schema function default-revoke statements.
- **Accepted consequence:** exact proof of those four default revokes is not claimed. Live validation instead proves exact object-level ACLs for all installed objects, proves the four table default-ACL probes remove `PUBLIC`, and records that the four function default-ACL probes still show `PUBLIC EXECUTE` as the accepted PostgreSQL 18.4 behavior.
- **Evidence boundary:** this deviation is not part of the receipt `deviations` array, does not pass any vector, does not close D2/D4–D10, and does not claim freeze §4 closed-vector satisfaction. It is a G1-only accepted deviation and must remain visible in the conformance note, matrix, and final review.
- **Status:** `accepted_g1_deviation`, open for any later gate that requires effective per-schema function default revocation.

## 5. Non-closure statement

No entry in this ledger is closed. The G1 skeleton result does not satisfy freeze §4's closed-vector sentence, does not execute contract vectors, does not run G2-G8, and does not convert `pass_green` or `checks_recorded` into gate closure. Any later closure requires the corresponding deviation-specific evidence and an authorized update outside this G1S-09 document pair.

<!-- BEGIN RP-07 CANDIDATE ADDENDUM -->
## 6. RP-07 candidate addendum — deviation status transition

> **Non-closure:** this addendum records candidate evidence only. It is not independent reviewer PASS, not owner `OG-ACL-REFREEZE-DIGEST`, not owner `OG-FINAL-G1-SIGNOFF`, not production correction authorization (`OG-REAL-TARGET-CORRECTION` remains unauthorized), not G2-G8 execution, and not final G1 gate pass. Any post-review byte change invalidates affected evidence.

### 6.1 Candidate and v2 evidence identity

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

### 6.2 Candidate transition record

| item | historical fact | candidate documentation state |
|---|---|---|
| `G1-DEFAULT-ACL-001` | owner-accepted on 2026-12-12 as a scoped v1 skeleton deviation after PostgreSQL 18.4 probes showed schema-local function default revokes ineffective | superseded/resolved for this candidate by the A+C repair path and strict evidence; historical acceptance and v1 evidence remain unmodified history |
| `D2` | executable vector corpus absent in the v1 skeleton; all 48 vector rows were `not_run` | remains open within its original boundary; only the five owner-authorized closed vectors can count, while the eight partial rows still cannot be credited as vector passes |
| `D4`-`D10` | open within their original boundaries | remain open within those boundaries; no item is closed by this candidate documentation |
| candidate receipt `deviations` | v1 receipt carried exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10` | v2 receipt still carries exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10` |

### 6.3 Repair and enforcement boundary behind the transition

| repair point | candidate documentation |
|---|---|
| owner-approved **A** | exactly four function default-privilege `REVOKE` statements changed from schema-local to global in the new freeze, while preserving the four table default statements and every explicit object ACL |
| owner-approved **C** | lineage-preserving transactional, idempotent, auditable forward correction for legacy databases, without replaying migrations, rewriting markers, inventing version 7, reusing deferred version 6, or editing historical receipts |
| RP-03 enforcement | the new freeze removes the `G1-DEFAULT-ACL-001` bypass/accepted-deviation allowance; strict ACL is enforced rather than accepted |
| RP-04 implementation boundary | legacy forward-correction and later function-DDL guard implementation paths include `v29/correction_g1_default_acl.py` and `v29/tests/test_forward_correction.py`; this is not production correction because `OG-REAL-TARGET-CORRECTION` is not authorized |

### 6.4 Strict ACL evidence behind the candidate transition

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

### 6.5 Closed-vector evidence relevant to D2, without closing D2

Exactly five closed vectors executed and passed through runner `v29-g1-vector-runner-v1`:

| vector ID | vector digest | result |
|---|---|---|
| `AM-MIG-001` | `fcc0468830a7f105adc80e12851dc4cb03bcb123c4fc681391cb71b664b0348a` | `pass` |
| `AM-MIG-002` | `f52b7d77506370e2b082fb198e990baccf9c26fd66a12d51d9ce39b2e6c55ee5` | `pass` |
| `AM-SEARCHPATH-001` | `14ed9b7c86a2e01814f35eb945d44062918c8ec5fd00459a5faaf5c8391334e9` | `pass` |
| `ES-CANON-001` | `74bee0ac3c751ff63c68cc8214ada395ae181599982d2d1e99c27d79538f3589` | `pass` |
| `ES-VERSION-001` | `a0983c29b1b4de5bb2e17678aa14bbfd167700534b7214e75d381605a2e75fe2` | `pass` |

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

The coverage document has five `vector_result=pass` rows and 43 `vector_result=not_run` rows. This changes D2 only to the extent that the owner-authorized closed set can count; it does not close D2, does not credit partial rows, and does not execute later-gate rows.

### 6.6 Freeze and cleanup evidence binding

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

### 6.7 Ledger closure boundary

No entry in this ledger is closed by this addendum. In particular, D2/D4-D10 remain open, `G1-DEFAULT-ACL-001` is only candidate-superseded/resolved rather than erased from history, production correction remains unauthorized, G2-G8 did not execute, and final G1 gate pass awaits independent reviewer PASS plus owner `OG-ACL-REFREEZE-DIGEST` and `OG-FINAL-G1-SIGNOFF` for the exact reviewed candidate bytes.

<!-- END RP-07 CANDIDATE ADDENDUM -->
