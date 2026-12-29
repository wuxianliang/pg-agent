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
| `D10` | `open_reduced` | blocking for the live G1 half | `open`; the live G1 skeleton half has evidence, `0006` and G5-G8 remain unexecuted; **2026-12-21 更新**：G2–G4 随后各有 live gate 证据 |

## 4. Per-deviation record

### D2 — executable vector corpus remains absent

- **G0 state:** `open_partially_reduced`. Machine-readable contract vectors existed, but entries explicitly remained non-executable.
- **G1 slice/consequence under §12:** non-blocking for the skeleton command set and blocking for any vector-pass claim. Executable fixtures, a runner manifest, and `ES-CANON-001` golden bytes do not exist. Migration accept and port-shape tests may pass, but `vectors.pass` stays `0`. G1 must not edit `manifest.json`; `owner_signed` stays false, `runner` stays null, and `executable` stays false.
- **Evidence from this run:** final receipt verdict `pass_green`; receipt vector counters `total=48`, `pass=0`, `fail=0`, `g1_in_scope=5`, `g1_partial=8`, `later_gate=35`; coverage verdict `checks_recorded`; coverage `vector_execution=not_run`; all 48 vector rows have `vector_result=not_run`.
- **Current status:** `open_partially_reduced`, still open.
- **Why it remains open:** the manifest entries were not made executable, no vector runner manifest or executable vector corpus was created, `ES-CANON-001` golden bytes remain unpinned, and no contract vector executed. The green skeleton result is check evidence only. **2026-12-28 更新（A5）**：本句后半已过期。`ES-CANON-001` concrete golden bytes 已 pin（`v29/g1_vector_runner.py:138` 拒绝 `bytes_pinned is not true`，`:141` 拒绝 golden 缺失；`docs/designs/v29-g0/vectors/manifest.json:82` 要求该 ID `executable:true`），runner 为 `v29-g1-vector-runner-v1`。本 worktree 实跑 `v29/tests/test_g1_vector_runner.py` exit 0、`cases=37; vectors_pass=5; execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`（与冻结 G1 execution SHA 相同）。仍 open 的只剩 43 行（8 `g1_partial` + 35 `later_gate`）没有 executable fixture/golden。详见 §8。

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
- **Current status:** `open`; the live G1 skeleton half has evidence, but `0006` and G5-G8 remain unexecuted. **2026-12-21 更新**：G2（`accept --profile g2` + `g2_evidence=pass`）、G3（`check_g3_regression.py --through G3-S8 --full`，23 gate / 881 例）、G4（`test_agent_loop.py --live` 102、`test_terminal_barrier.py --live` 43）随后都已实跑并留证；`0006_wasm` 仍是保留洞，G5–G8 仍未执行。 **2026-12-28 更新（A5）**：`G5–G8 仍未执行` 已过期，现为 G5/G5H/G6 已执行且各有实跑坐标（G5 `g5` 链含 14/15/16/25、Wasmtime `52.0.1`、`gates=26 cases=1318`；G5H `g5h=1–5,7–25`；G6 revision-2 `17/17` under B scope），G7 仍未执行；`0006` 保留洞保留（`v29/migrations.py:261` `G2_RESERVED_HOLE_VERSIONS=frozenset({6})`，六条 profile 链均不含 6）。详见 §8 与 `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §3。
- **Why it remains open:** the live skeleton checks passed for derived executable steps 1-5; `0006_wasm` is still deferred and G5-G8 have no migration/runtime/gate evidence. The later-gate evidence reduces the G2-G4 portion of this deviation, not the remaining `0006` obligation nor G5-G8. This G1 record is not closed by later-gate runs; see the 2026-12-21 note.

## 4.1 G1-DEFAULT-ACL-001 — per-schema function default revoke is ineffective (historical v1 skeleton state)

- **Owner decision:** accepted on 2026-12-12. The owner selected "接受 G1 偏差并继续" after live PostgreSQL 18.4 probes showed that per-schema `ALTER DEFAULT PRIVILEGES ... IN SCHEMA ... REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` does not remove the global default `PUBLIC EXECUTE` grant.
- **Frozen behavior retained:** the frozen reference SQL and its digests are unchanged. G1 does not rewrite the four per-schema function default-revoke statements.
- **Accepted consequence:** exact proof of those four default revokes is not claimed. Live validation instead proves exact object-level ACLs for all installed objects, proves the four table default-ACL probes remove `PUBLIC`, and records that the four function default-ACL probes still show `PUBLIC EXECUTE` as the accepted PostgreSQL 18.4 behavior.
- **Evidence boundary:** this deviation is not part of the receipt `deviations` array, does not pass any vector, does not close D2/D4–D10, and does not claim freeze §4 closed-vector satisfaction. It is a G1-only accepted deviation and must remain visible in the conformance note, matrix, and final review.
- **Status:** `accepted_g1_deviation`, open for any later gate that requires effective per-schema function default revocation.

## 5. Non-closure statement

No entry in this ledger is closed. The G1 skeleton result does not satisfy freeze §4's closed-vector sentence, does not execute contract vectors, does not run G2-G8, and does not convert `pass_green` or `checks_recorded` into gate closure. (2026-12-21 note: G2–G4 have since been run by later gates; this statement records the G1 run itself and is not rewritten.) Any later closure requires the corresponding deviation-specific evidence and an authorized update outside this G1S-09 document pair.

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

<!-- BEGIN RP-07R REPAIR ADDENDUM -->
## 7. RP-07R repair addendum — deviation non-closure and residual risk

> **Non-closure:** this RP-07R addendum records post-review working-tree repair evidence only. It is **not** independent reviewer PASS, **not** a final G1 gate pass, **not** owner `OG-ACL-REFREEZE-DIGEST`, and **not** owner `OG-FINAL-G1-SIGNOFF`. It does **not** authorize production correction (`OG-REAL-TARGET-CORRECTION` remains unauthorized), does **not** execute or close G2-G8, and does **not** close D2 or D4-D10. No repair commit was created for this RP-07R documentation/repair pass.

### 7.1 Review facts and repair status

| item | value |
|---|---|
| reviewed commit | `dcbc08b` (`dcbc08bb3ea5e107936a1a08206b0077699a383a`) |
| independent review verdict | `ACCEPT_WITH_FIXES` |
| blocking finding 1 | incomplete v2 artifact candidate digest binding |
| blocking finding 2 | `v29/README.md` still described v1 skeleton semantics |
| repair evidence status | post-review working-tree repair evidence; not proof that the reviewed commit itself contained the repairs |
| commit/signoff status | no commit created in this repair pass; no owner approval, independent reviewer PASS, or final signoff is created by this ledger |

The earlier RP-07 candidate addendum's `pending` rows record the candidate-documentation state when that addendum was written; this RP-07R addendum layers the later review and repair facts without rewriting that history. The README repair is a documentation semantic repair only. The artifact-binding repair is a working-tree code/test repair with evidence below. Neither repair closes a deviation by itself.

### 7.2 Artifact-binding and hardening repair facts relevant to deviations

`_artifact_digests` and `EXECUTABLE_FILE_DIGEST_PATHS` were extended in sync. The five newly bound files and digests are:

| newly bound artifact | SHA-256 |
|---|---|
| `v29/correction_g1_default_acl.py` | `56840194b3e2b19ba26dd2be012405c4f2bac69e86df3b913ffbb62507e903a4` |
| `v29/tests/test_contracts.py` | `520b0e0274ec7e4e87e34d0d068c33b4bef1d9344759fad25cd7f223d3399012` |
| `v29/tests/test_forward_correction.py` | `620ec9e096b1d739c32f99fd2b6398b2598bd346317571598ad134ea44237910` |
| `v29/tests/test_g1_vector_runner.py` | `abeeda3d497571dbdb5acb5523a9cbcc42c13e3dd30db765a4e443fd798308e9` |
| `v29/tests/test_seam.py` | `0da86db7b99fa45de07a24d7e966d989e60f2dafab212700616736f296d43153` |

The prior runner/seam/canonical binding paths remain present. The post-repair receipt binds exactly 15 artifact digest entries: 13 files plus the `0005_runtime_projection` step fragment plus the §10 schema-text fragment. Static negative validation injects a stale digest into each of all 13 file binding keys in both the v2 receipt and v2 coverage negative matrices and requires rejection in every case; a separate exact-sync check compares the two file-binding lists.

`_write_private_json` was locally hardened to reject a final-path symlink or any symlinked parent component before writing. The static test proves rejection through a temporary symlinked parent and absence of a written file behind that parent. This is limited to receipt/coverage private JSON write paths. It does not expand broader scratch-cluster path hardening, which remains residual hardening work.

### 7.3 Validation facts without closure effect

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

The vector-runner test's printed `execution_sha256` is a local summary digest of runner-output JSON, not the canonical domain-separated vector execution digest. The canonical digest in the final accept pair is `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039`. The forward-correction acceptance entry was not an aggregate step in this log directory.

### 7.4 New canonical v2 evidence identity carried by this ledger addendum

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

The count evidence is receipt `vectors.total/pass/fail/g1_in_scope/g1_partial/later_gate/live` = 48/5/0/5/8/35/5 and coverage rows 48 with `vector_result` pass/not-run = 5/43, `check_result` pass/not-run = 13/35, partition 5/8/35. Strict ACL evidence is `strict_ok=true`, `global_function_rows_exact=4`, `object_grants_exact/expected=159/159`, `table_probes_without_public=4`, `function_probes_without_public=4`, `fresh_session_probe_absent=8`, `probe_cleanup_absent/expected=8/8`, and default ACL observation SHA-256 `39f1c9023c777502aab171438d805d1989c983e6ae73a8c3c11c75b13506cef7`.

### 7.5 Deviation non-closure and residual risk

- D2/D4-D10 remain open within their original boundaries. The five owner-authorized closed vectors have candidate vector credit, but that credit does not close D2, does not credit the eight `g1_partial` rows, and does not execute the 35 `later_gate` rows.
- The receipt `deviations` array remains exactly `D2`, `D4`, `D5`, `D6`, `D7`, `D8`, `D9`, `D10`. No deviation is closed by this addendum.
- The historical `G1-DEFAULT-ACL-001` record is not rewritten. RP-07R does not convert the prior candidate supersession/resolution statement into owner-final closure or erase the v1 skeleton history.
- Production correction remains unauthorized. The forward-correction implementation and its scratch-only acceptance entry do not constitute production correction; `OG-REAL-TARGET-CORRECTION` is still required before any real-target correction, together with exclusion of competing privileged writers.
- The evidence is for the post-review working tree, not a newly reviewed commit. Final use requires the authorized review/signoff path for exact bytes; this ledger does not supply that approval.
- Broader scratch-cluster path hardening beyond the receipt/coverage private JSON write path remains residual hardening work.

### 7.6 Boundary clarifications that remain in force

- **DDL guard boundary:** the existing guard is only a narrow owner-role function-DDL preflight/primitive on the supported V29 migration/deployment dispatch boundary. It is not a complete migration ledger route, does not govern arbitrary privileged SQL outside supported routes, and is not production correction authorization. Real-target correction still requires exclusion of competing privileged writers and the owner gate.
- **Legacy corrected shape / catalog forensic boundary:** a corrected legacy database is expected to retain both historical schema-local revoke rows and the new global rows; a fresh post-A database has only the global rows. Catalog forensics and verification must use lineage-appropriate exact shape, must not force fresh and corrected legacy catalogs to be byte-identical, and must hard-stop on unknown or mixed lineage rather than automatically normalizing it.
- **`AM-SEARCHPATH-001` proof strength boundary:** the evidence is exact equality between frozen SQL static extraction of per-function literal/provenance and installed catalog `proconfig`, plus the caller-injection probe. It is not a general theorem for arbitrary future functions, arbitrary privileged writers, or general search-path safety, and it is not runner self-proof derived from installed-database output, runner output, or test-output authority. `W9-NOT-A-THEOREM` remains unchanged.
- **Non-file artifact-key residual validation boundary:** the v2 validator independently recomputes the 13 file-path artifact digests. The two non-file artifact keys — `v29/migrations.py#0005_runtime_projection` and `docs/reviews/v29-g1-conformance.md#section10-schema-text` — are bound in the v2 artifacts and produced from authoritative inputs, but the current validator independently checks only their presence and digest shape rather than recomputing their values. Independent recomputation for those two keys is residual hardening and is not claimed by this RP-07R repair.

This addendum is a deviation-ledger consequence record only. It neither closes nor reopens any ledger item and does not authorize later-gate execution.

<!-- END RP-07R REPAIR ADDENDUM -->

<!-- BEGIN A5 2026-12-28 RECONCILIATION -->
## 8. A5 2026-12-28 — D2、D4–D10 后继引用与 RP-07R 继承关系

本节只追加后继引用，不改写 §4/§4.1 的历史记录、§5 的非关闭声明、§6 RP-07 附录或 §7 RP-07R 附录。

### 8.1 继承关系（谁继承谁）

- G1 骨架记录的 `D2`、`D4`、`D5`、`D6`、`D7`、`D8`、`D9`、`D10` 直接继承 G0 台账同号条目；G1 不新开编号。
- **RP-07 候选附录（§6）** 是"候选文档状态"层，不关闭任何一条；**RP-07R 修补充附录（§7）** 在 §6 之上再叠加 review/修复事实，同样不关闭任何一条。
- RP-07R 的 receipt `deviations` 数组仍是精确的 `D2`、`D4`、`D5`、`D6`、`D7`、`D8`、`D9`、`D10`（§7.4 末行），因此 A5 的后继引用必须逐号给出，不能合并成"D2–D10 全部解决"。
- G1-R ledger 的 §1 表逐号继承同一批编号；A5 对 G1-R 的后继坐标写在 `docs/reviews/v29-g1-r-deviation-ledger.md` §6.1。

### 8.2 逐号后继引用（2026-12-28）

| G0/G1 id | G1 记录状态 | 2026-12-28 后继事实 | 依据（文件:行） |
|---|---|---|---|
| D2 | open_partially_reduced | runner 与 `ES-CANON-001` golden pin 均已存在；closed set 5/5 实跑通过；剩余 43 行无 executable fixture | `v29/g1_vector_runner.py:138,141`；`docs/designs/v29-g0/vectors/manifest.json:82`；本 worktree 实跑 `cases=37; vectors_pass=5`；§6.5 的 5 行清单 `docs/reviews/v29-g1-deviation-ledger.md:215-219` |
| D4 | open | G3 补三份逐文件 port ledger 与 76/68/36 reference tests；其余 V25 资产 disposition + owner freeze 仍缺 | `docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`；`docs/reviews/v29-g3-conformance-matrix.md:51-53` |
| D5 | open | 无后继实现，仍是 working-tree digest baseline | §4 D5；`docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §2 |
| D6 | open（G6 风险） | G6 JS/TS S1 `NO-GO`、S3 `INCONCLUSIVE`；2026-12-28 用户选择 B 口径，`D-G6-01` RESOLVED（R-10） | `docs/reviews/v29-g6-js-ts-verdict.md`；`docs/reviews/v29-g6-scope-decision-2026-12-28.md`；`docs/reviews/v29-g6-conformance-matrix.md:3` |
| D7 | open | 无后继实现；`W9-NOT-A-THEOREM` 保持 | §7.6 末项；`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:49-61` |
| D8 | open | trusted-root 有 scoped 证据（`process_security.rs` + 13 例）；平台矩阵与 owner/child UID 仍缺；lane 限 macOS POSIX | `docs/reviews/v29-g3-conformance-matrix.md:56`；`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:60` |
| D9 | open, G1 slice specified | 逐 gate 局部 receipt/coverage schema 已存在（G1 v2/v3、G2 v1、G3 v1 + closeout v2）；全量对照仍缺 | §7.4；`docs/reviews/v29-g1-r-deviation-ledger.md` §6.2 的 DEV-05 行；`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:38` |
| D10 | open（live skeleton half 有证据） | G2–G6 均有实跑坐标；G5/G5H/G6 具体坐标见 G0 addendum §3；G7 未执行；`0006` 洞保留 | `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §3；`v29/migrations.py:261` |

### 8.3 RP-07R 残余项的现行状态

| RP-07R 残余（§7.5/§7.6） | 现行状态 | 说明 |
|---|---|---|
| 两个非文件 artifact key 未独立重算 | 仍 open | `v29/migrations.py#0005_runtime_projection` 与 `docs/reviews/v29-g1-conformance.md#section10-schema-text` 仍只校验存在与 digest 形状（§7.6 末项） |
| broader scratch-cluster path hardening | 仍 open | `_write_private_json` 的符号链接拒绝只覆盖 receipt/coverage 私有 JSON 写路径（§7.2） |
| production correction（`OG-REAL-TARGET-CORRECTION`） | 仍未授权 | forward correction 实现与 scratch-only 验收不等于生产更正（§7.5） |
| G1-DEFAULT-ACL-001 | 历史项，未改写 | §4.1 与 §6.2 的历史记录保持 |

### 8.4 边界

- 本节不关闭 §4 的任何一条，也不把 §6/§7 的 candidate 状态升级为 gate pass。
- `docs/reviews/v29-g1-conformance.md` 与 `docs/reviews/v29-g0-reference-freeze.md` 被 `v29/migrations.py` 的 artifact/索引检查引用，A5 **不改动**这两份文件；G1 侧的引用只落在本 ledger。
- G0 主台账与 G0 conformance 被 `docs/designs/v29-g0/validation-summary.json` 的 `digests.reviews` 冻结索引，A5 用新增 addendum 承载 G0 侧引用（同 2026-12-21 模式）。

<!-- END A5 2026-12-28 RECONCILIATION -->
