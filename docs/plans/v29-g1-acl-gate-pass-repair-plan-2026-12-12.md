# V29 G1 default-ACL repair and gate-pass repair plan — 2026-12-12

Status: **implementation plan only**. This document does not implement code, change freeze/SQL/runner artifacts, execute a database correction, or authorize a commit by itself.

Current baseline for all `file:line` references: `main` commit `86b352165321a8c92ec26bb5dd493c38afcac707`.

## 1. Executive conclusion

`G1-DEFAULT-ACL-001` can be repaired honestly under the owner-approved A+C shape:

- **A:** in a new freeze, remove `IN SCHEMA ...` from exactly the four function default-privilege `REVOKE` statements, while preserving the four table default statements and every explicit object ACL.
- **C:** correct databases created from the old freeze through a separate transactional, idempotent, auditable forward correction that does not replay migration steps, rewrite marker rows, invent version 7, reuse deferred version 6, or edit historical receipts.

A G1 gate pass is **not currently available** and cannot be produced by the ACL repair alone. The final skeleton run `43fd4e8f-1299-4972-935d-a036f35a3356` was `pass_green`, but that verdict means only that the migration skeleton checks passed. It has `vector_execution=not_run` and `vectors.pass=0`; freeze §4 requires closed vectors to pass. All 48 vector entries are currently non-executable candidates.

The minimum honest gate-pass path is:

1. repair and strictly verify the ACL defect;
2. implement a lineage-preserving forward correction for old databases;
3. obtain fresh owner authorization for a narrow vector/evidence amendment and, if the required ES production semantics are absent, for the minimal real canonicalization/envelope implementation;
4. make exactly the five existing `g1_in_scope` vector IDs executable and execute them against the candidate;
5. produce new candidate-bound receipt/coverage evidence, independent review, and a new owner signoff.

If the owner does not authorize the vector/evidence amendment in §7, the strongest truthful result is **“ACL repair verified; V29 G1 gate not passed.”** No Markdown acceptance, flag flip without execution, rewritten marker, edited historical receipt, or omission from coverage may be represented as a pass.

## 2. Current state and true gap

### 2.1 Skeleton evidence is real but limited

The authoritative G1 evidence is consistent:

- Receipt verdict `pass_green`, coverage verdict `checks_recorded`, final run `43fd4e8f-1299-4972-935d-a036f35a3356`.
- `vectors.total=48`, `vectors.pass=0`, `vectors.fail=0`, `vector_execution=not_run`.
- All 48 coverage rows have `vector_result=not_run`; the 13 G1-blocking rows record check outcomes only.
- `pass_green` is explicitly not G1 gate closure, not freeze §4 satisfaction, and not vector execution (`docs/reviews/v29-g1-deviation-ledger.md:26-49`, `docs/reviews/v29-g1-conformance.md:185-199,340-351`).

`G1-DEFAULT-ACL-001` is an owner-accepted scoped skeleton deviation, not a close-out (`docs/reviews/v29-g1-deviation-ledger.md:130-136`). It is deliberately absent from the receipt `deviations` array, passes no vector, and closes no D-item.

### 2.2 The ACL defect

PostgreSQL grants `EXECUTE` on new functions/procedures to `PUBLIC` by default. Tables do not receive default `PUBLIC` privileges. `ALTER DEFAULT PRIVILEGES` is database-local and affects only objects created after the change. Schema-scoped default privileges are additive; they cannot subtract a globally or hard-wired privilege. PostgreSQL's own `ALTER DEFAULT PRIVILEGES` documentation explicitly says that a schema-local `REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` cannot remove the normal public execute privilege and that the global form must be used instead.

The frozen SQL currently uses only schema-local function revokes:

| role | schema | reference location | executable location |
|---|---|---|---|
| `v29_cordis_executor` | `v29_cordis` | `docs/designs/v29-g0/sql/0001_cordis_base.sql:177-181` | `v29/cordis/schema_v1.sql:168-171` |
| `v29_migration_admin` | `v29_migrations` | `docs/designs/v29-g0/sql/0001_cordis_base.sql:182-184` | `v29/cordis/schema_v1.sql:172-175` |
| `v29_exec_owner` | `v29_exec` | `docs/designs/v29-g0/sql/0003_exec_base.sql:400-403` | `v29/exec/schema_v1.sql:389-392` |
| `v29_runtime` | `v29_obs` | `docs/designs/v29-g0/sql/0005_runtime_projection.sql:111-114` | `v29/migrations.py:224-227` |

The four table revokes in the same locations are valid and remain unchanged.

The explicit object ACLs are a separate layer and remain mandatory. `security_definer_api.sql` has 34 function blocks: 32 public entrypoints plus the helpers `v29_cordis.allocate_event_global_seq` and `v29_exec.restore_epoch_record_check`; helpers receive no `GRANT EXECUTE`.

### 2.3 Creation identity is part of the repair

Default privileges are selected by the role that executes `CREATE`, not by a later `ALTER ... OWNER TO`. The current migration application path executes migration buffers on the bootstrap connection and does not evidence a general `SET ROLE` to the four owner roles; `SET ROLE` is used in validation probes. Therefore A alone does **not** make future migration-created functions inherit the four owner roles' default ACLs if those functions are created by the bootstrap/superuser identity.

This plan therefore requires both:

1. the owner-approved global default ACL rows for the four owner roles; and
2. a future-DDL creation-identity rule: every supported migration/deployment path that creates a V29 function must execute the function-creating portion under the intended owner role, normally with a transaction-scoped `SET ROLE`, before `CREATE FUNCTION`.

The existing object-level `REVOKE ALL ON FUNCTION ... FROM PUBLIC` statements remain mandatory even with correct creation identity. They are the explicit object ACL layer; global defaults are defense in depth, not a replacement.

### 2.4 Freeze §4 vector gap

Freeze §4 G1 requires `uv run python v29/tests/test_contracts.py` plus migration conformance with contracts/schema/migration closed vectors passing (`docs/reviews/v29-g0-reference-freeze.md:75-89`). The vector corpus currently cannot satisfy that sentence:

- `manifest.json` has 48 declared IDs, `runner:null`, `owner_signed:false`, and rules saying results must not mark entries executable or count them as passes.
- Every family entry has `executable:false`, `runner:null`, and `harness_input.status:not_executable` with `bytes_pinned:false`.
- The schema `v29-g0-vector-file-v1.schema.json` hard-codes those shapes (`:175-193,:226-228`).
- `validate_g0_artifacts.py` enforces the same invariants (`:201-238`).
- `v29/migrations.py` and `v29/tests/test_contracts.py` hard-code receipt/coverage semantics that reject any positive vector count.

The current G1 classification is:

- five `g1_in_scope` IDs: `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, `ES-VERSION-001`;
- eight partial rows whose full vector assertions require later gates but whose named G1 slices are blocking checks;
- thirty-five later-gate rows.

The original G1 plan already treats the five in-scope rows as the rows whose every pass assertion has a G1 check. The eight partial rows are not full-vector candidates at G1. The minimum non-forged interpretation of freeze §4 is therefore: **the G1 closed-vector set is exactly those five IDs**. That interpretation is a freeze/gate semantic amendment and requires explicit owner approval. If the owner instead decides that all 13 blocking rows must pass as vectors, G1 cannot close without implementing later-gate behavior; that outcome must be reported as not passed, not re-labelled.

## 3. Owner gates

The planning prompt itself is owner acceptance of the A+C repair shape. It is not final approval of unknown future digests, vector semantics, production connection handling, or gate closure. The following gates are required.

| gate | decision required | blocks |
|---|---|---|
| **OG-ACL-REFREEZE-DIGEST** | Approve the final re-frozen artifact digests after A is mechanically applied. The A shape is already accepted; exact digest signoff cannot be precomputed in this plan. | final freeze signoff |
| **OG-VECTOR-CLOSED-SET** | Approve that freeze §4's G1 closed-vector set is exactly `AM-MIG-001`, `AM-MIG-002`, `AM-SEARCHPATH-001`, `ES-CANON-001`, `ES-VERSION-001`; the eight partial rows remain check rows, not vector-pass requirements. | any vector/gate-pass claim |
| **OG-VECTOR-CONTRACT** | Approve the vector schema/manifest/family amendments in §7: five executable entries, runner identity, golden provenance, revised consumption rules, coverage/receipt v2 semantics. | RP-05 |
| **OG-GOLDEN-PROVENANCE** | Approve the independently derived `ES-CANON-001` golden request/response bytes and the search-path literal provenance before they are used for credit. | RP-05 |
| **OG-ES-PRODUCTION-SCOPE** | If the production canonical-JSON or seam-envelope implementation needed by `ES-CANON-001`/`ES-VERSION-001` is absent or insufficient, approve the minimal production implementation scope and exact module/test paths. Without this approval or existing sufficient implementation, G1 gate pass is impossible. | RP-06 |
| **OG-DIGEST-LINEAGE** | Approve the exact historical digest lineage in §5.3 and the rule that legacy marker digests are recognized only together with live corrected ACL state; unknown digests still fail closed. | RP-04 |
| **OG-CREATION-IDENTITY** | Approve the mandatory owner-role creation identity for future function DDL in supported deployment paths. | RP-04 and all future function DDL |
| **OG-REAL-TARGET-CORRECTION** | Before any real database is corrected, approve the exact target, operator, connection/secret mechanism, privileged-writer exclusion window, evidence destination, and incident owner. This is not needed for scratch proof. | production use only |
| **OG-FINAL-G1-SIGNOFF** | Sign the exact reviewed candidate commit and artifact digests as G1-passed. | final gate-pass claim |

## 4. Oracle A: precise new-freeze repair

### 4.1 Exact SQL delta

In each statement below, remove only the `IN SCHEMA <schema>` clause. Keep the role, object type, privilege keyword shape, `PUBLIC`, ordering, and statement terminator unchanged.

| file | current shape | repaired shape |
|---|---|---|
| `docs/designs/v29-g0/sql/0001_cordis_base.sql` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_cordis_executor IN SCHEMA v29_cordis REVOKE ALL ON FUNCTIONS FROM PUBLIC;` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_cordis_executor REVOKE ALL ON FUNCTIONS FROM PUBLIC;` |
| same | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_migration_admin IN SCHEMA v29_migrations REVOKE ALL ON FUNCTIONS FROM PUBLIC;` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_migration_admin REVOKE ALL ON FUNCTIONS FROM PUBLIC;` |
| `docs/designs/v29-g0/sql/0003_exec_base.sql` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_exec_owner IN SCHEMA v29_exec REVOKE ALL ON FUNCTIONS FROM PUBLIC;` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_exec_owner REVOKE ALL ON FUNCTIONS FROM PUBLIC;` |
| `docs/designs/v29-g0/sql/0005_runtime_projection.sql` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON FUNCTIONS FROM PUBLIC;` | `ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime REVOKE ALL ON FUNCTIONS FROM PUBLIC;` |

Line wrapping may follow the surrounding SQL style, but the semantic token sequence must be exactly the global form. The four table statements retain `IN SCHEMA`. No role, schema, table, function, grant, object revoke, transaction marker, migration ordering, or `0006_wasm` content changes. Comments may be corrected only where they currently claim schema-scoped function revokes are sufficient; comment edits must be enumerated in the freeze diff.

Apply the corresponding derived executable edits in:

- `v29/cordis/schema_v1.sql` for step 1;
- `v29/exec/schema_v1.sql` for step 3;
- the embedded `STEP5_SQL` string in `v29/migrations.py` for step 5.

Do not load the reference SQL files as executable input. Preserve the established derivation discipline: reference SQL is frozen contract input; executable buffers are derived and independently validated.

### 4.2 Exact inventory impact

Before the change the inventory contains eight schema-scoped default revokes: four table + four function. After the change it must contain:

- four schema-scoped table revokes, one per `(role,schema)` pair;
- four global function revokes, one per role, represented with `scope=global` or equivalent and `defaclnamespace=0` expectation.

The probe target mapping remains the four `(role,schema)` pairs in §2.2. Because global statements no longer carry schema names, the runner needs an explicit, tested binding constant or a derivation from frozen schema ownership. Preferred implementation: a small constant in `v29/migrations.py` named `DEFAULT_ACL_PROBE_BINDINGS`, with a static test asserting exactly the four pairs and their provenance. Do not infer probe schemas from unrelated object locations.

### 4.3 Freeze artifact and digest regeneration order

For the ACL-only re-freeze, do not touch vector files. The order is:

1. Record the old baseline as historical input: freeze index `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c`, validation summary `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1`, validator `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd`.
2. Edit the three reference SQL files as in §4.1.
3. Derive/edit the executable SQL copies and verify the diff is exactly the approved ACL delta.
4. Update the affected rows in `docs/reviews/v29-g0-reference-freeze.md` for `0001_cordis_base.sql`, `0003_exec_base.sql`, and `0005_runtime_projection.sql`. The freeze artifact count remains 25 unless the separately authorized vector amendment changes the inventory.
5. Run `python3 docs/designs/v29-g0/validate_g0_artifacts.py` without `--write-summary` and require exit 0.
6. Only as part of the authorized re-freeze, run `python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary` once to regenerate `validation-summary.json`. Ordinary acceptance continues to prohibit `--write-summary`.
7. Compute the new freeze-index file digest, validator digest, and validation-summary digest. If the validator file did not change, its digest remains the same and that fact is recorded rather than treated as a mistake.
8. Update `docs/reviews/v29-g0-signoff-package.md` as a **candidate** signoff with the new digests and a clear statement that the old baseline is historical. Do not mark final approval until independent review and OG-ACL-REFREEZE-DIGEST/OG-FINAL-G1-SIGNOFF.
9. Update hard-coded digest constants in `v29/migrations.py` and `v29/tests/test_contracts.py` in the strict-runner implementation slice, never by silent rehash.

Never introduce a self-digest row for the freeze index. Never include mutable signoff prose in upstream artifact digests unless the existing validator explicitly defines that exclusion.

### 4.4 Clean-install versus old-database boundary

- A clean install after the re-freeze applies only the new executable bytes and writes only new marker digests.
- A database with the old marker tuple is not “upgraded” by rerunning steps 1–5. Its markers remain historical evidence.
- A database with no markers is not automatically clean: existing objects without markers still fail closed.
- A database with mixed current/legacy digests, a gap, unknown versions, or extra objects is neither clean nor correctable under the normal path; it is a hard-stop recovery case.
- Version 6 remains deferred. No correction may use version 6 or invent version 7.

## 5. Oracle C: forward correction for existing databases

### 5.1 Entry points

Implement two distinct entries:

1. **Testable library entry:** a new module `v29/correction_g1_default_acl.py` exporting a synchronous function equivalent to
   `correct_g1_default_acl(conn, *, evidence_dir, correlation_id, operator_identity) -> CorrectionResult`.
   It accepts an already established psycopg2-compatible connection. This is the only entry used by automated tests.
2. **Operational entry:** after OG-REAL-TARGET-CORRECTION only, the CLI spelling is `uv run --frozen python -m v29.correction_g1_default_acl --service <service-name> --evidence-dir <path> --correlation-id <uuid>`. `<service-name>` names an owner-approved libpq service defined outside the repository. The command must never print or persist host, socket, port, user, password, DSN, service contents, or secret material, and must write evidence with `O_EXCL`, mode 0600. Automated tests do not use this production CLI.

Automated acceptance entry: `uv run --frozen python v29/tests/test_forward_correction.py`.

### 5.2 Audit and evidence model

Do not create a correction table in `v29_migrations`: any new database object would disturb exact inventory and diverge between corrected and fresh databases. Correction audit is external evidence, while later gates verify live database state.

Each attempt writes an independent JSON correction record containing at least:

- schema/version of the correction record;
- correction identifier `G1-DEFAULT-ACL-001-FORWARD-v1` and correlation ID;
- target pseudonym or target-state digest, never a DSN or secret;
- lineage classification (`current`, `legacy_uncorrected`, `legacy_corrected`, `unknown`, `mixed`);
- complete observed marker tuple digest;
- pre/post global default-ACL observations or canonical digests;
- object ACL inventory digest;
- probe outcomes and cleanup proof;
- outcome: `applied`, `verified_already_correct`, `refused`, `failed_rolled_back`, `outcome_unknown`, or `correction_committed_evidence_incomplete`;
- operator identity and verifier identity, without credentials.

Evidence IO occurs outside the database transaction. If commit succeeds but evidence writing fails, report `correction_committed_evidence_incomplete`; later DDL remains blocked until a verify-only rerun produces valid evidence. If commit acknowledgment is lost, report `outcome_unknown`, reconnect read-only, inspect live state, and only then decide whether a rerun is needed. Do not blindly replay after an uncertain commit.

### 5.3 Lineage preflight

The historical executable digests from the accepted old lineage are:

| version | name | old executable digest |
|---:|---|---|
| 1 | `0001_cordis_base` | `84d601035d6e233b166f1d93ad7d63761c7c8f6216c6783566c7a5c524f915eb` |
| 2 | `0002_cordis_lifecycle` | `5f1e76d709e7339b9c932233a97844e817b296e727667b4609c7a132f3a34d6c` |
| 3 | `0003_exec_base` | `c90bf1eae7c3a0d7f4e791308092074e8fc9408d79c620c244b10de19084b192` |
| 4 | `0004_exec_runtime` | `05af5806334857197225d25da41abf75dbff3828c07fb66805bb9255f1f517e6` |
| 5 | `0005_runtime_projection` | `ba80604cb2e230384b97c2ca999b925b0e3b005595ad3da7cb93068ea1c244e9` |

During RP-03, compute the corresponding new tuple from final bytes and encode an explicit ordered mapping in code/tests, for example `G1_ACL_LINEAGE_V1`. The mapping is not a migration marker and not a rewrite authorization. It exists so a verifier can distinguish a known legacy tuple from arbitrary digest drift.

Rules:

- exact current tuple → `current`; no correction required;
- exact old tuple → potentially correctable legacy lineage;
- any missing row, non-prefix, unknown row, duplicate identity, mixed tuple, or digest outside both tuples → fail closed;
- old digests are recognized only as a complete tuple, not independently per version;
- a corrected legacy database remains a legacy-lineage database forever; it is not relabelled as a fresh install.

### 5.4 Correction transaction

The correction must be narrow, transactional, and idempotent:

1. Validate candidate artifacts and classify lineage before mutation. Resolve the four roles and schemas. Confirm the database identity/pseudonym approved for the run, remembering that `pg_default_acl` is database-local and every database needs its own correction. Confirm the connection identity is authorized both to execute `ALTER DEFAULT PRIVILEGES FOR ROLE` for the four roles and to use the probe `SET ROLE` path; otherwise stop before mutation.
2. Begin one transaction. Use the existing migration advisory-lock discipline or a fixed correction lock key recorded in implementation review; set bounded lock/statement timeouts. The lock coordinates cooperating V29 callers only, so real-target use also requires an owner-approved privileged-writer exclusion window.
3. Under the lock, re-read the complete marker tuple and capture a before image of:
   - `pg_default_acl` rows for the four roles, both global and schema-scoped;
   - exact object ACL inventory for schemas/tables/functions already covered by `_validate_exact_inventory`;
   - object owners and the four probe target schemas.
4. Refuse rather than normalize if required objects are missing, owners differ, object ACLs drift, unexpected in-scope object privileges exist, or an unexpected global function default row already exists. Existing schema-local function revoke rows are expected historical state in a legacy database and are not deleted. This creates an intentional lineage difference: a fresh post-A database has global function rows but no schema-local function rows, while a corrected legacy database has both. Verification must use the lineage-appropriate exact shape rather than forcing the catalogs to be byte-identical.
5. Execute exactly the four global function default revokes from §4.1. Do not mutate table defaults, schema-local rows, object ACLs, markers, roles, schemas, or data.
6. Run the shared strict assertions in §6 inside the same transaction. For probes, use collision-resistant names; set a savepoint after the correction, create probe objects under the intended role/schema, verify them, roll back to the savepoint, then require zero probe survivors and re-read persistent ACL state.
7. Re-read the marker tuple and object ACL before-image. They must be unchanged. Only then commit.
8. After commit, write the external evidence record. A rerun that observes the correct state must return `verified_already_correct` and must not claim it applied the change again.

Any exception before commit rolls back the entire transaction, including default ACL changes and probes. The correction performs no retry loop and no automatic repair of unrelated drift.

### 5.5 Guard for later function DDL

Add a shared preflight at the migration/deployment dispatch boundary before any later V29 function-creating or function-replacing DDL:

1. validate candidate artifacts;
2. classify marker lineage;
3. for legacy lineage, require live corrected ACL state and a matching valid correction record discovered through the operator-approved evidence path; the record alone is never sufficient, and absence of the record blocks DDL even when live state appears correct (a verify-only correction run can regenerate the record);
4. verify global default ACL rows, object ACL inventory, and probe capability as appropriate to the transaction type;
5. require the function-creating portion to execute under the intended owner role;
6. run preflight and DDL in the same session/transaction under the same lock. If a workflow intentionally splits transactions, rerun preflight in the next DDL transaction;
7. fail closed on retry, cached state, stale correction evidence, unknown lineage, or unsupported caller.

This guard applies to supported V29 migration/deployment routes. It cannot govern arbitrary privileged SQL outside those routes; real-target correction therefore requires exclusion of competing privileged writers. A supported route that cannot implement the guard blocks release until fixed.

## 6. Runner strictening

### 6.1 Remove the deviation bypass

Remove the runner's dependence on `_g1_default_acl_deviation_accepted()` and on parsing `docs/reviews/v29-g1-deviation-ledger.md` §4.1. The ledger remains historical documentation. Changing Markdown must never change a runner verdict. Add a negative test proving that the presence of the old acceptance text does not excuse `PUBLIC EXECUTE` on a probe.

### 6.2 Parse and inventory global default ACLs

Extend the static parser around the current `ALTER DEFAULT PRIVILEGES` seam (`v29/migrations.py:2037-2045`) to accept exactly two shapes:

- schema-scoped table revokes: `ALTER DEFAULT PRIVILEGES FOR ROLE <role> IN SCHEMA <schema> REVOKE ALL ON TABLES FROM PUBLIC`;
- global function revokes: `ALTER DEFAULT PRIVILEGES FOR ROLE <role> REVOKE ALL ON FUNCTIONS FROM PUBLIC`.

Reject every other shape. Static executable-equivalence inventory must distinguish schema/global scope so executable SQL cannot silently drift from reference SQL.

### 6.3 Shared live assertion contract

Use one assertion implementation for clean acceptance, forward correction, and the later-DDL guard:

1. **Catalog rows:** for each of the four roles, require a `pg_default_acl` row with `defaclnamespace=0` and `defaclobjtype='f'`. The row must exist; absence is not an empty successful ACL. Exploded ACLs must contain no `PUBLIC` grantee, no unexpected non-owner grantee, and no grant option. Schema-local rows are separately inspected for grants that would defeat the intended result; verification never mutates them. Fresh-lineage databases must not have the removed schema-local function rows; corrected legacy-lineage databases are expected to retain those harmless historical revoke rows in addition to the new global rows. Any schema-local grant to `PUBLIC` or an unexpected grantee is a failure in both lineages.
2. **Eight probes:** for each of the four `(role,schema)` pairs, create one ordinary probe table and one inert probe function as that role in that schema. Verify owner, effective ACL, absence of `PUBLIC` privileges, expected owner privileges, no unexpected grantee, and no grant option. A preexisting object with the probe name is a failure, never reuse.
3. **Object ACLs:** retain exact installed-object ACL validation (`v29/migrations.py:2535-2603`). Probe success does not excuse object drift, and exact object ACLs do not excuse missing global rows or probes.
4. **Cleanup:** record probe identities before rollback, verify absence after rollback, and in live acceptance confirm absence from a fresh session. Cleanup uncertainty is failure.
5. **Actual artifacts:** preserve the existing lazy validation of the actual in-memory receipt/coverage before writing and the forbidden-token scan.

## 7. Vector/evidence amendment for honest G1 gate pass

### 7.1 Required owner-approved interpretation

The recommended minimum amendment is: freeze §4's G1 closed-vector set is exactly these five IDs:

- `AM-MIG-001` — migration ledger negative behavior;
- `AM-MIG-002` — step-5 catalog conformance;
- `AM-SEARCHPATH-001` — pinned function search path;
- `ES-CANON-001` — canonical request/response bytes;
- `ES-VERSION-001` — closed protocol-version surface.

The eight partial rows remain blocking checks but do not count as full vector passes at G1. The 35 later-gate rows remain non-executable and outside G1. This preserves the existing 5/8/35 partition while making the closed subset real.

### 7.2 Manifest/family/schema changes

Under OG-VECTOR-CONTRACT, amend the vector artifacts in place as part of the new owner-signed freeze baseline:

1. For exactly the five IDs above, set `executable:true`, per-vector `runner:"v29-g1-vector-runner-v1"`, `harness_input.status:"executable"`, and add a machine-readable operation binding.
2. Keep the other 43 entries `executable:false`, `runner:null`, `harness_input.status:"not_executable"`.
3. Keep family-level `runner:null` because no single runner executes every vector in a family; per-vector runner identity is authoritative.
4. Update the vector JSON schema to permit the new executable shape while requiring the old null/not-executable shape for all non-executable entries. Because the entire freeze is re-signed, in-place schema amendment is acceptable; if the owner requires a v2 schema artifact instead, that is a larger freeze-inventory change and must be explicitly approved before implementation.
5. Update `manifest.json` consumption rules so they no longer say every entry must remain non-executable. The revised rule must state exactly which five IDs are executable at G1 and must still forbid counting the other 43.
6. Remove or rewrite stale gap entries:
   - `NO-GOLDEN-BYTES` may be removed only after owner-approved golden bytes are embedded or otherwise pinned;
   - `SEARCH-PATH-LITERAL-UNPINNED` may be removed only after the literal is embedded with provenance from frozen SQL;
   - `NO-V29-RUNNER` must be replaced with a scoped statement that a G1 runner exists only for the five closed IDs, not all 48.
   - `W9-NOT-A-THEOREM` remains unchanged.
7. Recompute each changed vector digest using the existing domain-separated canonical digest rule, recompute family file SHA-256 rows in the manifest, recompute the freeze index rows, regenerate validation summary, and update signoff candidate digests.

### 7.3 Harness inputs and golden bytes

The runner identity is `v29-g1-vector-runner-v1`. Implement it as a thin vector adapter over real G1 behavior, not as a parallel hard-coded success machine.

A vector amendment does not create missing production semantics. AM migration/catalog/search-path checks already have live G1 implementations. Before RP-06 is marked implementable, the implementer must identify the production canonicalization path for `ES-CANON-001` and the production protocol-version parser/validator for `ES-VERSION-001`. If either does not exist, RP-06 must either include the minimal owner-approved production implementation and its tests or stop; a test-only clone, hard-coded mapping, or runner-local reimplementation cannot satisfy the vector.

Required operation bindings:

| vector | binding |
|---|---|
| `AM-MIG-001` | execute the existing ledger negative cases and require exact failure of digest mismatch, partial/non-prefix marker, and unknown higher version, with DDL+marker atomicity and no retry/continuation |
| `AM-MIG-002` | inspect/execute `0005_runtime_projection` and the installed catalog to prove it contains only `v29_obs` projection/outbox objects, creates no authoritative SessionBinding/Request there, leaves those authority tables in `v29_cordis`, gives `v29_runtime` no write privilege on them, and does not make `v29_obs` an authoritative event source |
| `AM-SEARCHPATH-001` | compare every installed SECURITY DEFINER function's fixed `proconfig` search path with the frozen literal extracted from reference SQL, then execute the caller-injection probe showing caller-supplied `search_path` is not accepted and only approved methods are exposed |
| `ES-CANON-001` | canonicalize pinned request/response values twice through the production canonical JSON path; prove byte stability, digest stability and sensitivity, UTF-8 key ordering, single string-escape form, rejection of duplicate keys/floats/exponents/lone surrogates, safe-integer-only behavior, and exact golden bytes |
| `ES-VERSION-001` | feed the production seam envelope parser/validator the closed matrix for unknown field, missing/unknown method, `v` other than 1, unknown higher version, seam/core-digest/schema mismatch, and compatibility/version-bump cases; require exact fail-closed error behavior, including `invalid_args` where the contract names it |

`ES-CANON-001` must pin bytes exactly. Preferred representation: embed a small owner-reviewed fixture object in `harness_input` containing independent structured input values, hex-encoded expected canonical request bytes, hex-encoded expected canonical response bytes, their SHA-256 digests, and the literal negative inputs required for duplicate keys, floats, exponents, lone surrogates, unsafe integers, key order, and escaping; set `bytes_pinned:true`. The golden bytes must be derived independently from the frozen canonicalization contract and owner-reviewed. They must not be generated by copying runner output. Encoding, ordering, whitespace, terminal newline, and byte-level UTF-8 behavior are all significant.

`AM-SEARCHPATH-001` must embed the exact search-path literal or a canonical digest plus enough provenance to reconstruct it from the frozen SQL. Do not let the runner read whichever value the implementation happens to install and then compare it to itself.

### 7.4 Receipt and coverage v2 semantics

Create new artifact versions rather than reinterpreting historical v1 artifacts. Recommended names:

- receipt schema/document: `v29-g1-receipt-v2`;
- coverage schema/document: `v29-g1-coverage-v2`.

Required semantics:

- `vectors.total` remains 48;
- `vectors.pass` is exactly 5 only when all five closed vectors genuinely pass;
- any failed closed vector makes the run fail;
- non-executable rows remain `vector_result:not_run` and can never increment pass;
- coverage `vector_execution` becomes a new explicit value such as `closed_set_executed` only after real execution;
- coverage verdict becomes a new explicit value such as `closed_vectors_pass` only when all blocking checks and all five closed vectors pass;
- receipt/coverage bind candidate executable digests, freeze baseline digests, runner identity, vector IDs, vector digests, golden digest for `ES-CANON-001`, cleanup proof, and the strict ACL evidence;
- historical v1 artifacts remain valid history but are not evidence for the new gate.

Update the validators and mutation tests so positive vector counts are accepted only for the exact five executable IDs in v2; all older mutations that forged a pass remain invalid under v1 and invalid under v2 for the other 43 rows.

## 8. Test matrix

All live tests use private scratch PostgreSQL 18.4 (`server_version_num=180004`) under `v29/.scratch/pg/`, unix socket only, no TCP, no DSN evidence, and complete scratch destruction. The current broader runner accepts any PostgreSQL 18.x; for this repair campaign the test harness must additionally assert exactly `180004` before evidence counts. Scratch artifacts are evidence, not commit content.

### 8.1 Static and no-database preflight

Run:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
uv run --frozen python -c "from v29.migrations import _check_static; _check_static()"
```

`v29/tests/test_contracts.py` is not classified as static evidence because its `main()` also invokes live acceptance; it appears in the full aggregate in §8.2. The remaining regression scripts in §8.2 must all pass, whether they are no-connect or live, so a green static preflight is never treated as the whole gate.

Static expectations:

- exactly the four approved default-ACL statement changes;
- no table default or object ACL drift;
- no reference sentinel in executable SQL;
- no `CREATE OR REPLACE` in steps 1–5;
- exactly 34 function blocks and correct helper grant behavior;
- vector schema/manifest/digest consistency;
- unauthorized vector mutations rejected.

### 8.2 Clean-install live suite

Run the full aggregate:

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

Required evidence:

- new marker tuple equals actual applied bytes;
- four global function default rows exist and contain no `PUBLIC` grant;
- four table + four function probes pass;
- exact object ACL inventory passes;
- ledger negative matrix still passes;
- probes absent after rollback and scratch destroyed;
- actual emitted receipt/coverage validate before write.

### 8.3 Forward-correction live suite

Create a simulated legacy database in scratch without depending on Git history or mutable working-tree files: apply the current steps into a disposable cluster, then use explicit test-only setup SQL to replace the new global function rows with the old schema-local function rows and update the scratch marker rows to the exact old tuple in §5.3. This marker update is fixture construction only, is never part of the correction transaction, and is prohibited on real databases. Because explicit object ACLs are the same in both generations, the resulting catalog is sufficient to exercise the ACL lineage/correction boundary. Then:

1. verify the strict runner classifies it as legacy and does not treat it as current;
2. run correction and require `applied`;
3. verify original markers byte-for-byte/digest-for-digest unchanged;
4. verify old receipts untouched;
5. verify global rows, object ACL inventory, probes, and cleanup;
6. rerun correction and require `verified_already_correct`;
7. demonstrate the later-DDL guard admits a supported owner-role function-DDL path only after correction and rejects it before correction.

### 8.4 Negative matrix additions

Extend the existing eight ledger negatives with:

- missing global function default row;
- wrong `defaclnamespace` or wrong object type;
- schema-local row mistakenly treated as sufficient;
- schema-local `GRANT EXECUTE` that re-adds `PUBLIC`;
- wrong role, owner, grantor, grantee, or grant option;
- unexpected explicit object ACL drift;
- probe-name collision;
- rollback after each injected failure point, proving no partial correction;
- unknown, partial, mixed, or tampered marker lineage;
- stale or mismatched correction evidence;
- evidence-write failure after commit and uncertain commit outcome;
- later-DDL dispatch attempted with failed preflight;
- old Markdown deviation text present while a function probe has `PUBLIC EXECUTE` — must fail.

### 8.5 Cross-schema default-ACL proof

In a scratch-only fixture, create a controlled additional schema and verify that a future function created by one of the four owner roles outside its original schema still does not receive `PUBLIC EXECUTE`, proving global rather than schema-local behavior. Add a separate negative fixture in which a local schema grant intentionally re-adds a privilege; verification must detect it in a contracted schema. Use an unaffected creator and table probes as controls.

### 8.6 Vector execution negatives

Prove fail-closed behavior for:

- one of the five vectors disabled or missing;
- altered golden byte, including terminal newline;
- golden generated from runner output rather than independent provenance;
- wrong runner identity or stale runner digest;
- duplicate vector result (coverage must not double-count);
- any pass claimed for one of the other 43 IDs;
- stale receipt or receipt bound to different executable bytes;
- coverage omitted for a required ID.

### 8.7 Independent review

An independent reviewer starts from the exact candidate commit, not the implementer's summary. The reviewer reruns static validation, clean-install acceptance, legacy-correction acceptance, vector execution, and artifact validation; inspects raw receipt/coverage/correction evidence and scratch cleanup; records reviewer identity, commit, commands, digests, exclusions, and verdict. Any byte change after PASS invalidates affected evidence.

## 9. Phased slices

Each slice has a stable ID and independently inspectable outputs. “Write domain” means the only paths that may be edited in that slice. No slice commits `v29/.scratch`, `.egm`, `prompt-exports`, unrelated v26 evidence, or pre-existing untracked noise.

| slice | dependencies | exact write domain | verification / expected artifact | stop conditions and owner gates |
|---|---|---|---|---|
| **RP-01 plan acceptance** | none | `docs/plans/v29-g1-acl-gate-pass-repair-plan-2026-12-12.md` only | reviewed plan at this path | stop if owner rejects the minimum vector-set interpretation; no code work |
| **RP-02 strict-runner preparation** | RP-01 | `v29/migrations.py`, `v29/tests/test_contracts.py` only for parser/probe/test structure that can support both old schema-scoped inventory and new global inventory while the old freeze is still active | static suite and existing live acceptance remain green; no behavior claims changed | stop if supporting both shapes weakens fail-closed parsing; no freeze edits |
| **RP-03 A re-freeze + strict enforcement** | RP-02; A shape already owner-approved | reference SQL files `0001/0003/0005`; executable SQL locations; `docs/reviews/v29-g0-reference-freeze.md`; `validation-summary.json`; candidate signoff text; runner/test digest constants; deviation-bypass removal | static suite + clean-install aggregate green; new candidate digests; strict ACL evidence; **not a gate pass** | stop on any fifth statement change, table/object ACL drift, unexplained digest change, or probe failure; OG-ACL-REFREEZE-DIGEST before final signoff |
| **RP-04 C forward correction + DDL guard** | RP-03; OG-DIGEST-LINEAGE; OG-CREATION-IDENTITY | new `v29/correction_g1_default_acl.py`; new `v29/tests/test_forward_correction.py`; narrowly scoped dispatch/ledger-lineage code in `v29/migrations.py`; correction evidence schema/documentation under `docs/reviews/` if needed | legacy scratch correction matrix green; rollback/idempotency evidence; old markers/receipts unchanged; guard proof | stop on unknown/mixed lineage, object drift, evidence uncertainty, or an unguarded supported DDL path; OG-REAL-TARGET-CORRECTION before any real target |
| **RP-05 vector contract amendment** | RP-03; OG-VECTOR-CLOSED-SET; OG-VECTOR-CONTRACT; OG-GOLDEN-PROVENANCE | vector schema, `manifest.json`, `am.json`, `es.json`, validator/vector digest tooling, freeze index/summary/signoff candidate; no unrelated vector IDs | static vector validation green; exact five executable entries; 43 entries still non-executable; golden provenance documented | stop if golden provenance is runner-derived, if any eighth/partial row is silently made executable, or if owner does not approve exact semantic amendment |
| **RP-06 vector runner + v2 evidence** | RP-04, RP-05, and OG-ES-PRODUCTION-SCOPE when ES implementation is missing | new `v29/g1_vector_runner.py`; new `v29/tests/test_g1_vector_runner.py`; receipt/coverage builder and validators in `v29/migrations.py` and `v29/tests/test_contracts.py`. If production ES semantics are missing, the only additional write domain is the exact canonical/envelope module and test paths approved under OG-ES-PRODUCTION-SCOPE; absent that approval the slice stops before implementation. | full live aggregate emits v2 receipt/coverage with `vectors.pass=5`; all vector negatives pass | stop on any failed/uncovered closed vector, missing production ES semantics, or test-only canonical/envelope clone; do not claim pass with `vector_execution=not_run` |
| **RP-07 conformance and independent review** | RP-06 final candidate | `docs/reviews/v29-g1-conformance.md`, `v29-g1-conformance-matrix.md`, `v29-g1-deviation-ledger.md` addenda, and new independent review artifact only | independent reviewer PASS bound to exact commit/digests | stop on any reviewer finding or post-review byte change; no self-approval |
| **RP-08 final signoff** | RP-07; OG-FINAL-G1-SIGNOFF | signoff package final decision section only, plus deterministic signature/index output if existing mechanism requires it | owner-signed exact candidate baseline | if signing mutates a reviewed input, repeat affected verification/review; otherwise no code changes |

RP-02 is intentionally preparatory so the re-freeze commit need not leave the tree red. RP-03 is atomic for reference SQL, derived executable SQL, digest constants, and strict enforcement because splitting those bytes across commits would create a frozen baseline the runner cannot honestly validate.

## 10. Commit strategy

This planning run makes no commit. During implementation, use narrow path staging only:

1. `v29: plan ACL repair and gate evidence` — RP-01 only.
2. `v29: prepare strict default ACL validation` — RP-02 only.
3. `v29: refreeze and enforce global function default ACLs` — RP-03 only.
4. `v29: add forward correction for legacy G1 ACL lineage` — RP-04 only.
5. `v29: authorize executable G1 closed vectors` — RP-05 only.
6. `v29: execute G1 closed vectors in evidence runner` — RP-06 only.
7. `v29: record G1 ACL and vector conformance review` — RP-07 only.
8. Final owner signoff commit only after review.

Before every commit:

```bash
git status --short --untracked-files=all
git add -- <exact paths>
git diff --cached --name-status
git diff --cached --check
```

Never use `git add -A` or `git add .`; never stage `v29/.scratch`, `.egm/`, `prompt-exports/`, `.venv`, `.pgdata`, or unrelated v26/untracked evidence. If an unrelated dirty file overlaps a required path, stop and coordinate isolation. Follow repository rules: no `--no-verify`, no force-push, and push only after the milestone's tests are green. This plan itself does not authorize a push.

## 11. File-by-file impact

Expected implementation-time write domains, subject to the slice boundaries:

- `docs/designs/v29-g0/sql/0001_cordis_base.sql` — two global function default revokes.
- `docs/designs/v29-g0/sql/0003_exec_base.sql` — one global function default revoke.
- `docs/designs/v29-g0/sql/0005_runtime_projection.sql` — one global function default revoke.
- `v29/cordis/schema_v1.sql` — derived step-1 executable equivalent only.
- `v29/exec/schema_v1.sql` — derived step-3 executable equivalent only.
- `v29/migrations.py` — step-5 constant, static inventory parser, strict ACL validation, deviation-bypass removal, lineage classification, guarded dispatch, receipt/coverage v2, optional vector adapter wiring.
- `v29/tests/test_contracts.py` — digest pins, receipt/coverage validators, mutation tests, vector execution validation.
- `v29/correction_g1_default_acl.py` — new correction library/operator boundary.
- `v29/tests/test_forward_correction.py` — new scratch legacy-correction suite.
- `v29/g1_vector_runner.py` and `v29/tests/test_g1_vector_runner.py` — new vector adapter and execution tests in RP-06.
- production canonical-JSON/seam-envelope modules and tests — only if existing implementation is insufficient and OG-ES-PRODUCTION-SCOPE names exact paths; no test-only clone is permitted.
- vector schema/manifest/`am.json`/`es.json` — only under RP-05 owner authorization.
- `docs/designs/v29-g0/validate_g0_artifacts.py` — only as needed for authorized vector/schema/global-ACL validation changes; recompute its digest even if unchanged.
- freeze index, validation summary, signoff package — regenerated/updated only in their slices.
- conformance docs and deviation ledger — addenda in RP-07; historical entries are not rewritten as if they had always passed.

No change is authorized to `0006_wasm`, G2–G8 implementation scope, wasm registrar behavior, or unrelated runtime modules.

## 12. Final G1 gate-pass decision conditions

G1 may be called passed only when all of the following are true for the same reviewed candidate commit:

1. freeze artifacts validate from actual bytes under the new owner-signed baseline;
2. strict ACL validation passes with four global `pg_default_acl` function rows, four table probes, four function probes, exact object ACLs, and cleanup proof;
3. clean-install and simulated-legacy lineages both pass their respective acceptance paths;
4. old markers and historical receipts are demonstrably unchanged;
5. every supported later-function-DDL path is guarded and uses owner-role creation identity;
6. the owner-approved five closed vectors execute and pass through runner `v29-g1-vector-runner-v1`, including `ES-CANON-001` against independent golden bytes;
7. v2 receipt/coverage artifacts bind the same candidate, freeze digests, vector digests, runner identity, and evidence, and pass actual artifact validation;
8. independent review passes and the owner signs that exact candidate.

If any required vector cannot genuinely execute or produce trustworthy evidence, or if the owner does not approve the five-ID closed-set amendment, the report must be **“ACL repair verified; V29 G1 not passed.”** The following may never be claimed: freeze §4 closure from `pass_green` alone, vector passes from non-executable rows, gate closure from the accepted deviation, production correction from scratch evidence, or historical receipt validity for the new candidate.

## 13. Principal risks and tradeoffs

- **Global blast radius:** global defaults affect future functions created by the four roles anywhere in the database. This is the intended security scope, but real deployment must confirm those roles are not shared with unrelated application workflows.
- **Creator identity:** without owner-role creation identity, global defaults do not protect bootstrap-created future migration functions. The plan therefore requires both creation identity and explicit object ACLs. A rejected alternative is putting defaults on the bootstrap role; that role is local to scratch/deployment and is not a portable frozen identity.
- **Digest-lineage complexity:** accepting historical digests could weaken checksum discipline if done per-version or without live ACL proof. The complete-tuple + correction-evidence + live-state rule is the minimum safe relaxation; arbitrary digests remain hard failures.
- **Evidence/commit atomicity:** database commit and file evidence cannot be one transaction. The plan handles evidence-write failure as an incomplete-correction state rather than pretending atomicity.
- **Vector schema evolution:** amending vector semantics is a real contract change. It is preferable to re-sign a narrow amended freeze than to create ambiguity by treating non-executable candidates as passed. If the owner requires a v2 schema artifact instead of in-place amendment, RP-05 expands and must be re-estimated before implementation.
- **Operational production correction:** scratch proof does not authorize real-target execution. OG-REAL-TARGET-CORRECTION is mandatory.

## 14. Owner decisions recorded 2026-12-13

The owner selected the following defaults after Deep Plan:

- **OG-VECTOR-CLOSED-SET:** exactly the five current `g1_in_scope` IDs are the G1 closed-vector set; the eight partial rows remain check rows and the 35 later-gate rows remain `not_run`.
- **OG-VECTOR-CONTRACT:** amend the existing vector schema/manifest/family artifacts in place and perform a full re-signoff; do not create a parallel v2 schema artifact.
- **OG-GOLDEN-PROVENANCE:** independently derive and review the `ES-CANON-001` golden request/response bytes and search-path literal provenance before using them for credit.
- **OG-ES-PRODUCTION-SCOPE:** if existing production canonical-JSON or seam-envelope semantics are insufficient, the minimal implementation may be added only inside the existing canonical/envelope modules and their exact test paths; no test-only clone is authorized.
- **OG-DIGEST-LINEAGE:** approve the narrow historical digest lineage defined in §5.3, recognized only together with live corrected ACL state; unknown or mixed digests remain fail-closed.
- **OG-CREATION-IDENTITY:** future supported function DDL must execute under the target owner role and retain explicit object-level ACLs.
- **OG-ACL-REFREEZE-DIGEST / OG-FINAL-G1-SIGNOFF:** exact candidate digests and the final G1-pass signature remain deferred until after implementation and independent Review.
- **OG-REAL-TARGET-CORRECTION:** not authorized for this task. Scratch correction proof does not permit production database changes.

These decisions authorize the planned repair work but do not themselves assert that any vector or gate has passed.

## 15. References

- `docs/plans/v29-g1-implementation-plan-2026-12-12.md`
- `docs/reviews/v29-g1-deviation-ledger.md` §4.1
- `docs/reviews/v29-g1-conformance.md`
- `docs/reviews/v29-g1-conformance-matrix.md`
- `docs/reviews/v29-g0-reference-freeze.md`
- `docs/reviews/v29-g0-signoff-package.md`
- `docs/reviews/v29-g0-deviation-ledger.md`
- `docs/designs/v29-g0/vectors/manifest.json`, vector family files, and vector schema
- `docs/designs/v29-g0/sql/0001_cordis_base.sql`, `0003_exec_base.sql`, `0005_runtime_projection.sql`, `security_definer_api.sql`
- `v29/cordis/schema_v1.sql`, `v29/exec/schema_v1.sql`, `v29/migrations.py`, `v29/tests/test_contracts.py`
- PostgreSQL 18 documentation: `ALTER DEFAULT PRIVILEGES`, `pg_default_acl`, and privileges
- Prior input Oracle report: `prompt-exports/oracle-plan-2026-12-12-232148-untitled-chat-3b0390-aafe.md`
- Forward-correction precedent: `v24/kernel/migrate_schema_m2.py`; default-ACL catalog precedent: `v28/storage/migrations.py` and `v28/storage/schema.sql`
