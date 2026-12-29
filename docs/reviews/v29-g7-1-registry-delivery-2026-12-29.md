# V29 G7-1 — synchronous host import migration 26 / registry line

**Status:** delivered as a bounded G7-1 registry slice. Migration 26 is installed,
additive, and **default closed**. No production or qualification activation was
published, no host native symbol exists in the tree, and no guest, callback,
query, child-frame or receipt evidence is claimed.

| item | value |
|---|---|
| base commit | `3dc73d2ff32dc094b2a374f36220184cec8170f7` (`v29: rebind G2 successors and prepare synchronous host import`) |
| worktree | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-agent-789dc9bb-agent` |
| authority | `docs/plans/v29-g7-sync-host-import-deep-plan-2026-12-28.md` §3–§8, §10–§13 |
| slice | G7-1 migration/registry line only (A6-G7-WD-03 shared registry line) |
| commit / push | **none** (not requested) |
| server | PostgreSQL 18.4, `server_version_num = 180004` |

This document records what was executed, with real argv, exit codes, case counts
and cleanup proofs. Anything not executed is listed as `not_run` in §7 and is
**not** counted as pass anywhere in this file.

---

## 1. Execution environment

```
uv 0.8.24 (252f88733 2025-10-07)
UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
sys.executable=/Users/wxl/Projects/pg-agent/.venv/bin/python3
Python 3.12.11
```

`UV_PROJECT_ENVIRONMENT` was set explicitly so `uv run --frozen` reuses the main
worktree interpreter and never materialises a worktree-local `.venv` (an earlier
attempt created one; it was deleted, see §9). No network and no provider call was
made by any command in this document. Scratch PostgreSQL clusters were created
under `v29/.scratch` with Unix sockets in a short `/tmp` directory, exactly as
`v29.migrations.ScratchCluster` already does for every other registry gate.

---

## 2. Write set

### 2.1 Created

| path | sha256 | bytes |
|---|---|---|
| `v29/wasm/pgagent_wasm/sql/schema_v5_host_import.sql` | `5877510f2fbe71c22d54d26aa540036b37adc81306f9e009706f0c49e7f824c9` | 41031 |
| `v29/wasm/pgagent_wasm/host_import_ddl_manifest.json` | `b1ed9c65a4627cf28593dfba098ac6931f956b0cb114720e1a37953758bddd53` | 9122 |
| `v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql` | `7e77ddb3b90f69cad1fdf59604cdc50806d0a477dfb4e353e23efca4c51761b9` | 1513 |
| `v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql` | `4fd5ee75f71884a3ddd8b62ee5a0ff9564cf303174e6634d14fd44c69b7815f4` | 700 |
| `v29/tests/test_g7_registry.py` | `2d5dbb4b8355493f84486a49a73efc7b22e361e749072b8f89bd12305cb75bf0` | 44514 |
| `docs/reviews/v29-g7-1-registry-delivery-2026-12-29.md` | this document | — |

Step 26 buffer (`schema_v5_host_import.sql` interior between its two delimiters):
`step_sha256 = 9749c83c7833147ca6387335325ee937afe213d944c0832e921fc0281874dcdb`,
`step_bytes = 40937`. The same two values are pinned in
`v29/migrations.py` (`HOST_IMPORT_GUARDED_STEP_SHA256/BYTES`) and in
`host_import_ddl_manifest.json`, and `test_g7_registry.py` asserts all three agree.

### 2.2 Modified

| path | sha256 (after) | change |
|---|---|---|
| `v29/migrations.py` | `060ad426d3891693504ee0f8ce22fbf2f664c09ce2b85e4e05442cd516dc848d` | catalog 26, `G7_REQUIRED_VERSIONS`, `g7` profile + registration policy, step-26 guard + marked-catalog assertions, cross-schema dependency, `accept --profile g7`, probe 26 → 27 in the three accept paths |
| `v29/wasm/pgagent_wasm/migrations.py` | `1eb1fc63bcae5a425601aab942017875eb8ddcf734973362aed9dc9ff22d902a` | registrar declaration for version 26 (no new loader) |
| `v29/tests/test_g5_registry.py` | — | 26 registered, probe 27, g7 adjacency/hole negatives |
| `v29/tests/test_harness_registry.py` | — | probe 27 |
| `v29/tests/test_contracts.py` | — | probe 27, current-profile set = `G7_REQUIRED_VERSIONS` + declarations 21…26 |
| `v29/tests/test_cleanup_debt_registry.py` | — | probe 27 |
| `v29/tests/test_episode_registry.py` | — | probe 27 |
| `v29/tests/test_episode_snapshot.py` | — | probe 27 |
| `v29/tests/test_g2_successor_ready.py` | — | probe 27 |
| `v29/tests/test_g5_executor_registry.py` | — | probe 27 |
| `v29/tests/test_harness_attempt.py` | — | probe 27 |
| `v29/tests/test_harness_binding.py` | — | probe 27 |
| `v29/tests/test_harness_lifecycle.py` | — | probe 27 |
| `v29/tests/test_harness_r2_prereq.py` | — | probe 27 |
| `v29/tests/test_stream_registry.py` | — | probe 27 |

`v29/tests/test_g3_registry_catalog.py` is listed in the G7-1 write set but needed
**no edit**: it derives the registered set from `MIGRATION_CATALOG`, so it
automatically starts rejecting registered-version probes. It was re-run and passes
(§6).

### 2.3 Deviations from the enumerated write set (recorded, not silent)

**D-1 — `v29/wasm/pgagent_wasm/pgagent_wasm.control` was NOT modified.**
The task's modify list allowed it; the frozen guard chain forbids it in G7-1.
Machine reason:

* `_validate_g5_executor_step` compares the real control bytes with
  `executor_ddl_manifest.json["control_sha256"]` (`v29/migrations.py`,
  `_sha256_file(G5_EXECUTOR_CONTROL_PATH) != manifest["control_sha256"]`).
* `executor_ddl_manifest.json` is itself digest-pinned inside
  `parser_ddl_manifest.json`'s `frozen_surface`, which
  `_parser_v2_frozen_surface_ok()` re-verifies byte-for-byte before step 25 runs
  and which `test_g5_registry.py` asserts.
* Both manifests and `pgagent_wasm.control` are outside the G7-1 write set.

Therefore any control byte change (including `default_version = '1.1.0'`) breaks
the step-15 executor guard and the step-25 parser guard. Per the plan's stop
condition (“需要修改 frozen SQL/历史 evidence → 停止对应切片”) the extension
version bump is deferred to G7-2, where the native symbol, the pgrx-generated
install script, the control file and the executor manifest move together as one
coordinated additive successor. Current control digest is unchanged and still
matches the pin: `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`
(215 bytes), `default_version = '1.0.0'`.

**D-2 — probe-27 propagation touched 9 test files beyond the enumerated 4.**
Plan §8.2 requires `g5/g8s/g5h` hardcoded unknown probes to move to 27 (“不是只改
新 g7”), and `test_g3_registry_catalog.py` fails if any *registered* version
appears as an unknown probe anywhere under `v29/tests/**` or `tools/**`. The
enumerated modify list under-counted the affected files; the 9 extra files carry
only literal probe-version edits (26 → 27, including the `0027_unknown` step
token and the derived assertion messages). No predicate, case count or evidence
was weakened.

**D-3 — `test_contracts.py` “current profile” assertion widened.**
`_load_step_registry()` with the implicit `current` profile now also discovers 26,
so the branch guard changed from `if 19 in current.steps` to `if 26 in
current.steps` and the expected set from `G5H_REQUIRED_VERSIONS` to
`G7_REQUIRED_VERSIONS`, with declarations 21…26 asserted explicitly. The older
branches are retained unchanged for trees without 26.

---

## 3. Migration 26 contract as installed

### 3.1 Catalog and profile

```python
MigrationCatalogEntry(26, "0026_wasm_host_import", "wasm", "registrar_file",
                      ("sql/schema_v5_host_import.sql",), (15, 22, 23, 24, 25),
                      True, False, False)
G7_REQUIRED_VERSIONS = tuple(sorted(set(G5H_REQUIRED_VERSIONS) | {26}))
```

* `g1…g5h` required/allowed sets are byte-for-byte unchanged
  (`G5H_REQUIRED_VERSIONS` = 1–5, 7–25); only `g7` contains 26.
* Version 6 remains the permanent deferred hole and is rejected by
  `_check_profile_registration("g7", …)`.
* Unknown-version probe is 27 (`max(catalog) + 1`) in `v29/migrations.py`, in all
  registry tests, and in the accept paths (`probe=27` lines).
* `accept --profile g7` is wired in `accept()`, `main()` and the usage text.

### 3.2 Guard

`_validate_host_import_guarded_step(step)` (unconditional, before DDL) enforces:

* manifest identity/schema/`depends_on`/`step_sha256`/`step_bytes`/owner/search_path;
* exact table inventory (5), exact function inventory (11) with name, arguments,
  returns, language, volatility, `SECURITY DEFINER`, `search_path`, grantees;
* per-function `ALTER … OWNER` and `REVOKE ALL … FROM PUBLIC` presence;
* required SQL tokens and forbidden tokens (`CREATE SCHEMA/ROLE`, `DROP …`,
  `TRUNCATE TABLE`, `BEGIN;`/`COMMIT;`, `CREATE/ALTER EXTENSION`, `SET ROLE`,
  `LANGUAGE c`, `CREATE FUNCTION pgagent_wasm._execute_host_step_native`,
  `GRANT INSERT/UPDATE/DELETE/ALL`, `GRANT v29_`);
* a frozen surface of 11 predecessor artifacts (steps 14/15/16/25 SQL, the three
  guard manifests, control file, 1.0.0 install script, and the two declared 1.1.0
  scripts), each re-hashed before the step runs.

`_validate_host_import_marked_catalog(cursor, step)` (after DDL, same
transaction) asserts the applied catalog: 5 relations exist; `host_import_policy`
is empty; every function has the owner/volatility/language/return/`search_path`
from the manifest, no PUBLIC EXECUTE, exactly the declared grantees, and no
execute for `v29_runtime`/`v29_readonly`/`v29_cordis_executor`; `v29_readonly` has
SELECT while executor/runtime/loader have no INSERT/UPDATE/DELETE;
`to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')` is NULL; and
`execute_host_step('{}')` returns `refused / host_import_disabled`.

### 3.3 Objects

Relations (all `SECURITY DEFINER`-free, `v29_wasm_extension_owner`, `REVOKE ALL
FROM PUBLIC`, `GRANT SELECT` to `v29_readonly` only, append-only
update/delete/truncate triggers via `pgagent_wasm.reject_append_only_change()`):

`host_import_policy`, `host_callback_registrations`, `query_registrations`,
`step_execution_links`, `step_query_logs`.

Functions (11, all `search_path = pgagent_wasm, pg_catalog`):

| function | language/volatility | EXECUTE |
|---|---|---|
| `execute_host_step(bytea)` | plpgsql / volatile | `v29_wasm_executor` |
| `host_import_policy_publish(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_import_policy_revoke(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_callback_register(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_callback_revoke(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_query_register(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_query_revoke(bytea)` | plpgsql / volatile | `v29_loader_admin` |
| `host_import_decision()` | plpgsql / stable | owner only |
| `host_envelope_document(bytea, text[])` | plpgsql / immutable | owner only |
| `host_callback_binding_digest(uuid, integer, text, text, text, text, text, timestamptz)` | sql / immutable | owner only |
| `host_digest_text(text)` | sql / immutable | owner only |

No role, schema, extension, trigger-owner or `execute_step` byte is created or
edited. `INSERT INTO pgagent_wasm.host_import_policy` appears only inside the
`SECURITY DEFINER` publisher/revoker bodies; migration 26 itself inserts no row
(`host_import_policy` is asserted empty after apply).

### 3.4 Default-closed / zero-execution semantics

> **Superseded by Addendum 1 (M1/M5/M6).** The step list below was the first-pass
> description: it used `decision_seq` newest-wins across all policies and a
> policy-scoped advisory key. The shipped code scopes the decision by the
> envelope's `policy_id`, refuses `production` outright, and serializes entry,
> publish and revoke on one global advisory key. The current order of decisions is
> in A1.1 (M1, M5, M6).

`execute_host_step(bytea)` is a standalone public entry; core `execute_step` is
untouched. Order of decisions at first pass:

1. envelope length/shape → `refused / malformed_envelope`;
2. advisory lock + read the highest `decision_seq` policy row;
3. no row, or last action `revoke` → `refused / host_import_disabled`
   (`policy_present` `false`/`true`);
4. policy `enable` but `to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')`
   is NULL → `refused / host_native_unwired` (native never resolved/called);
5. only then `pgagent_wasm._execute_host_step_native(payload)`.

Because decision 4 precedes any native call, the missing G7-2 symbol cannot be
reached, simulated or stubbed. There is no test-only linker, GUC, environment
switch or `skip_gate`; there is no `LANGUAGE c` declaration in the migration.

`pgagent_wasm--1.1.0.sql` and `pgagent_wasm--1.0.0--1.1.0.sql` declare exactly one
new member (`_execute_host_step_native`, `MODULE_PATHNAME`,
`_execute_host_step_native_wrapper`) and nothing else — no schema, table, grant or
ACL. They are inert in G7-1: the control file still says `1.0.0`, no step runs
`CREATE/ALTER EXTENSION` for 1.1.0, and installing 1.1.0 before G7-2's symbol
exists fails loudly at `CREATE FUNCTION` rather than silently gaining an entry.

---

## 4. Live case results (PostgreSQL 18.4)

Runner: `/tmp/g7_evidence.py` under the §1 environment, two disposable scratch
clusters (main + rollback), all artefacts under `v29/.scratch/g7-1-registry-evidence/live-cases.out`
(`0700`/`0600`). **17/17 cases pass, exit 0.**

| # | case | observed |
|---|---|---|
| 1 | `fresh.prefix_apply` | applied `[1,2,3,4,5,7,8,9,10,11,12,13,14]` |
| 2 | `noop.replay` | second apply returned `[]` (0 versions) |
| 3 | `fresh.step26_apply+marked_catalog` | 5 relations + 11 functions installed, marked-catalog guard passed, no marker written by the harness |
| 4 | `default_closed.no_policy` | `reason=host_import_disabled`, `policy_present=false`, policy rows `0` |
| 5 | `default_closed.native_symbol` | `to_regprocedure(..._execute_host_step_native(bytea)) = NULL` |
| 6 | `acl.non_grantee_denied` | `16/16` non-grantee probes denied, SQLSTATE `42501` |
| 7 | `policy.enable_then_revoke_ordering` | publish `committed/1` → `host_native_unwired`; revoke `committed/2` → `host_import_disabled`; second revoke `policy_already_revoked` |
| 8 | `registration.digest_and_lifecycle` | callback digest mismatch `digest_mismatch`, commit `committed`, revoke v`2`, re-revoke `registration_already_revoked`; query digest mismatch `digest_mismatch`, commit `committed`, revoke v`2`; `step_execution_links=0`, `step_query_logs=0` |
| 9 | `catalog.append_only` | `update=refused delete=refused` |
| 10 | `profile.hole_6_rejected` | `reserved-hole versions must not be registered [6]` |
| 11 | `profile.g7_missing_26` | `G7 profile requires … missing [26]` |
| 12 | `ledger.probe_27_rejected` | `unknown_higher_version` |
| 13 | `ledger.partial_marker_digest_mismatch` | marker 26 with `digest=0…0` → `digest_mismatch`, DDL not executed |
| 14 | `rollback.step26_transactional` | after `ROLLBACK`: `tables_left=[]`, `marker=0` |
| 15 | `scratch.main_cleanup_proof` | `pg_ctl_returncode=0, postmaster_pid_absent=true, root_removed=true, socket_removed=true, destroyed=true` |
| 16 | `scratch.rollback_cleanup_proof` | same five fields all true |
| 17 | `scratch.cleanup_ok` | `True` |

Cases 7 and 8 run entirely inside a transaction that is rolled back, so no enable
policy, registration or log row is ever committed. Cases 4–5 and 9–14 also leave
no rows. The production-shape negative
(`production` enable without `reentry_evidence_digest` →
`production_evidence_incomplete`) is additionally covered inside the gate test.

The same assertions are asserted inside `v29/tests/test_g7_registry.py::check_live`
and are what its `live=true` marker refers to.

---

## 5. Fresh / upgrade / no-op / rollback matrix

| path | executed | result |
|---|---|---|
| fresh (extension-free prefix 1–14, registry-applied) | yes | 13 versions applied in order, cleanup pass |
| fresh (step 26 on top, real buffer through guard + marked catalog) | yes | 5 relations, 11 functions, ACL matrix, closed entry |
| no-op (re-apply same registry) | yes | `[]` applied |
| rollback (step 26 DDL then `ROLLBACK`) | yes | no relation, no marker |
| partial marker (marker 26 present, wrong digest) | yes | `digest_mismatch`, no DDL |
| unknown probe 27 | yes | `unknown_higher_version` |
| hole 6 | yes | `reserved-hole` rejection in `g7` and in every profile |
| **registry-applied upgrade `g5h → g5h+26`** | **no** | `not_run` — requires the G5 executor extension package (§7) |
| **full-profile fresh `accept --profile g7`** | **no** | `not_run` — same reason (§7) |

The upgrade path is *not* claimed. What is proven is: step 26 applies additively
on a committed 1–14 prefix through its real bytes and both guard halves, inserts
its marker only in the same transaction as its DDL, and disappears completely on
rollback. The registry-level upgrade that also replays 15/22/23/24/25 is blocked
by the environment, not by migration 26.

---

## 6. Gate results (real argv, exit codes, counts)

| # | command | exit | counts / output |
|---|---|---|---|
| 1 | `uv run --frozen python v29/tests/test_g7_registry.py` | **0** | `cases=271; live=true`; `g7_extension_package=not_run:G5ExecutorPackagingError`; `g7_accept=not_run reason=extension_package_unavailable` |
| 2 | `uv run --frozen python v29/tests/test_contracts.py` | **0** | `cases=400; coverage_rows=48; partition=5/8/35`; `static_preflight=pass`; `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| 3 | `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | **0** | `cases=13; stage=G3-S8` (no registered version used as an unknown probe anywhere in `v29/tests/**` or `tools/**`) |

Static halves of the registry gates that cannot run live here (they restage the
extension package), executed directly under the same interpreter:

| gate | static function(s) | cases | exit |
|---|---|---|---|
| `test_g5_registry.py` | `check_catalog_and_profiles`, `check_parser_v2_guard`, `check_wasm_scanner_and_manifest` | 147 | 0 |
| `test_harness_registry.py` | `check_static` | 104 | 0 |
| `test_cleanup_debt_registry.py` | `check_static` | 82 | 0 |
| `test_episode_registry.py` | `check_static` | 85 | 0 |
| `test_stream_registry.py` | `check_static` | 60 | 0 |
| `test_harness_attempt.py` | `check_static` | 20 | 0 |

Profile accept commands (§13.3), all four executed:

| command | exit | output |
|---|---|---|
| `python -m v29.migrations accept --profile g5` | **1** | `g5_accept=fail … reason=extension_package_absent` |
| `python -m v29.migrations accept --profile g8s` | **1** | `g8s_accept=fail … reason=extension_package_absent` |
| `python -m v29.migrations accept --profile g5h` | **1** | `g5h_accept=fail … reason=extension_package_absent` |
| `python -m v29.migrations accept --profile g7` | **1** | `g7_accept=fail … reason=extension_package_absent` |

These four exits are **not pass** and are **not** counted as green. They prove one
useful registry fact: `_load_step_registry(profile=…)` succeeded for all four
profiles (a registry fault would surface as `reason=registry:…` before staging), so
the g5/g8s/g5h/g7 profile sets and the g7 wiring are loadable. They then stop at
extension staging.

---

## 7. Not run — recorded, never counted as pass

| item | reason (machine) | closes with |
|---|---|---|
| `accept --profile g5/g8s/g5h/g7` live apply | `G5ExecutorPackagingError: cargo build exit 101 … error: failed to download addr2line v0.26.1 … --offline was specified` — the offline cargo registry cache is incomplete | A3 re-qualification with a complete offline registry cache (network is forbidden here) |
| registry-applied upgrade `g5h → g5h+26` | same: steps 15/22/23/24/25 need the packaged `pgagent_wasm` extension library | same |
| `test_g5_registry.py` two clean accepts, `test_harness_registry.py` live, `test_cleanup_debt_registry.py` / `test_episode_registry.py` / `test_stream_registry.py` / `test_g5_executor_registry.py` / `test_episode_snapshot.py` / `test_g2_successor_ready.py` / `test_harness_attempt.py` / `test_harness_binding.py` / `test_harness_lifecycle.py` / `test_harness_r2_prereq.py` live halves | `package directory is absent: v29/.scratch/g5-executor-wp1/package` (staging rebuild blocked by the same cache miss) | same |
| A3 native re-qualification (52 / parser-v2 live, G6 B) | unchanged from the plan's `PARTIAL` status; no native code was modified by this slice | G7-5 with a complete toolchain cache |
| G7-2 reentry/firewall, G7-3 capability, G7-4 query, G7-5 integration | out of scope for G7-1 | later slices + independent review |
| production / qualification activation | intentionally not executed; migration 26 inserts no policy row and `host_import_policy` is asserted empty | G7-5, after §9.1 evidence |
| native / reentry / query / receipt evidence | the native symbol does not exist in this tree by design | G7-2+ |

The gate prints these as `not_run` lines and asserts the *state* it can assert
(extension package unavailable, entry closed, no native symbol); it never upgrades
a `not_run` into a pass.

---

## 8. Boundary statement

* Core surface unchanged: no `execute_step` byte, no core contract/manifest, no
  G5 trust/budget/receipt semantics, no second executor, no second SQL loader, no
  new Cordis/V25 authority.
* Migration 26 is additive and default closed: with no policy row,
  `execute_host_step` refuses before resolving any native symbol; the policy table
  is empty after apply and the guard asserts it.
* No enable row is inserted by the migration; the only writer is the
  `v29_loader_admin`-only publisher, and every probe that used it was rolled back.
* ACL: `v29_readonly` may SELECT the five audit relations; `v29_wasm_executor` may
  call only `execute_host_step`; `v29_loader_admin` may call only the six
  registration/policy functions; ordinary/agent/guest roles get nothing.
* The extension generation stays `pgagent_wasm 1.0.0` (see D-1).

---

## 9. Cleanup, hygiene and final tree state

* Accidentally created worktree `.venv` from an early `uv run` → **deleted**;
  `.venv`, `.cargo` and `v29/wasm/pgagent_wasm/target` do not exist in the tree
  (`ls` returns “No such file or directory” for all three).
* Private evidence kept (git-ignored, `0700` dir / `0600` files, 132 KB total):
  `v29/.scratch/g7-1-registry-evidence/{test_g7_registry,test_contracts,test_g3_registry_catalog,live-cases}.out`.
* Both scratch clusters used for the live matrix were destroyed by
  `ScratchCluster.__exit__`; `pg_ctl_returncode=0`,
  `postmaster_pid_absent=true`, `root_removed=true`, `socket_removed=true`,
  `destroyed=true` for each.
* `git diff --check` → **exit 0**, no whitespace errors.
* `git status --short` (final):

```
 M v29/migrations.py
 M v29/tests/test_cleanup_debt_registry.py
 M v29/tests/test_contracts.py
 M v29/tests/test_episode_registry.py
 M v29/tests/test_episode_snapshot.py
 M v29/tests/test_g2_successor_ready.py
 M v29/tests/test_g5_executor_registry.py
 M v29/tests/test_g5_registry.py
 M v29/tests/test_harness_attempt.py
 M v29/tests/test_harness_binding.py
 M v29/tests/test_harness_lifecycle.py
 M v29/tests/test_harness_r2_prereq.py
 M v29/tests/test_harness_registry.py
 M v29/tests/test_stream_registry.py
 M v29/wasm/pgagent_wasm/migrations.py
?? docs/reviews/v29-g7-1-registry-delivery-2026-12-29.md
?? v29/tests/test_g7_registry.py
?? v29/wasm/pgagent_wasm/host_import_ddl_manifest.json
?? v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql
?? v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql
?? v29/wasm/pgagent_wasm/sql/schema_v5_host_import.sql
```

No commit, no push, no staging was performed. No native resolver/admission/host
manifest/C17/Rust guest/README file was touched.

---

## 10. Open items handed to the next slice

1. **G7-2 must move the extension generation.** Install the `_execute_host_step_native`
   symbol, regenerate `pgagent_wasm--1.1.0.sql` from the crate, bump
   `pgagent_wasm.control` to `1.1.0`, and re-pin
   `executor_ddl_manifest.json` + `parser_ddl_manifest.json` frozen surfaces in the
   same coordinated change (D-1). Until then the two declared 1.1.0 scripts are
   inert and pinned byte-for-byte by the step-26 manifest.
2. **A3 cache completion** so `accept --profile g5|g8s|g5h|g7` and the
   extension-backed registry gates can actually run; this slice's live evidence is
   the extension-free prefix plus real step-26 bytes, which is deliberately not
   described as full-profile pass.
3. **Registry-applied upgrade** (`g5h → g5h+26`) must be re-run in that
   environment; the same `test_g7_registry.py` already contains the assertion the
   upgrade run would exercise (`accept --profile g7` → `applied=…,26 probe=27`).
4. `_accept_g8s_registry` / `_accept_g5h_registry` docstrings still say “probe
   21/26”; the code now probes 27. Cosmetic only, left untouched to keep this
   slice's diff minimal.

---

# Addendum 1 — G7-1 registry review fixes (5 majors + low-cost items)

**Review outcome:** no blocker, 5 majors. All five are fixed in-tree, each with a
new positive/negative case, and re-verified with the real gates. The extension
generation is still `1.0.0`; migration 26 is still additive and default closed.

Base commit, worktree and the no-commit/no-push rule are unchanged from §1.

## A1.1 Major fixes

### M1 — production is no longer treated as qualification

`execute_host_step(bytea)` now refuses a `production` enable with the typed reason
`production_activation_unavailable` **before** any qualification binding check or
native resolution. Synchronous G7 therefore only ever enables the qualification
environment, and a valid production policy shape can never be silently downgraded.

Order of decisions in the entry:

1. payload shape → `malformed_envelope`;
2. scoped policy lookup for the payload's `policy_id`;
3. no row → `host_import_disabled` (`policy_present=false`);
4. last action `revoke` → `host_import_disabled` (`policy_present=true`);
5. `environment = production` → `production_activation_unavailable`;
6. qualification binding incomplete → `qualification_binding_incomplete`;
7. native symbol absent → `host_native_unwired`;
8. otherwise the private native call.

Live evidence: `production publish` → `committed`, then the entry returns
`production_activation_unavailable` with `policy_present=true`
(`test_g7_registry.py::check_live`, case "M1").

### M2 — no raw `check_violation` can escape the registration surfaces

Every registrar/policy function now has (a) closed prechecks mirroring each table
CHECK and (b) a `WHEN check_violation` handler returning a typed
`closed_response`. New typed reasons: `invalid_host_contract`, `invalid_digest`,
`qualification_binding_conflict`, `production_binding_conflict`,
`qualification_binding_incomplete`, `production_evidence_incomplete`,
`query_caps_out_of_range`, `policy_binding_rejected`,
`callback_registration_rejected`, `query_registration_rejected`.

`WHEN check_violation THEN` handlers: 6 (publish, policy revoke, callback
register, callback revoke, query register, query revoke) — the guard asserts the
count equals `len(HOST_IMPORT_FUNCTIONS) - 5`.

New negative cases, all live on PG 18.4:

| case | expected reason | observed |
|---|---|---|
| qualification enable carrying `reentry_evidence_digest` | `qualification_binding_conflict` | passed |
| production enable carrying `qualification_cluster_nonce` | `production_binding_conflict` | passed |
| production enable without evidence | `production_evidence_incomplete` | passed |
| qualification enable without nonce | `qualification_binding_incomplete` | passed |
| contract `pgagent:fiber-core@1.0.0#fiber` | `invalid_host_contract` | passed |
| contract `not-a-contract` | `invalid_host_contract` | passed |
| digest of length 3 | `invalid_digest` | passed |
| `max_rows` 100001 / `max_rows` 0 | `query_caps_out_of_range` | passed |
| `max_bytes` 16777217 | `query_caps_out_of_range` | passed |
| `timeout_ms` 60001 / `timeout_ms` 0 | `query_caps_out_of_range` | passed |
| `role_name = 'public'` | `malformed_envelope` | passed |

### M3 — the 1.1.0 successor scripts pin native ACL themselves

Both `pgagent_wasm--1.1.0.sql` and `pgagent_wasm--1.0.0--1.1.0.sql` now carry, for
`_execute_host_step_native(bytea)`:

```sql
ALTER FUNCTION pgagent_wasm._execute_host_step_native(bytea) OWNER TO v29_wasm_extension_owner;
REVOKE ALL ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) FROM PUBLIC;
```

No `GRANT` and no grantee appears in either script, so the host member is
executable only by the `SECURITY DEFINER` entry. This is enforced by a new guard
`_host_import_successor_script_acl_ok(text, relative)` invoked from
`_host_import_frozen_surface_ok()`, which asserts: exactly one declaration, the
owner line, the PUBLIC revoke, no `GRANT`, no grantee, and no
`CREATE SCHEMA/TABLE/ROLE` or `ALTER DEFAULT PRIVILEGES`.

Tests: positive for both scripts, plus two drift negatives (a script with the
PUBLIC revoke removed, and a script that adds a `GRANT EXECUTE … TO
v29_wasm_executor`) — both rejected with `guard_artifact_invalid`.

### M4 — the re-sign list includes the host manifest and frozen surface

Superseding §10.1: the coordinated G7-2 change must re-pin **all** of

1. `v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.1.0.sql`,
2. `v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0--1.1.0.sql`,
3. `v29/wasm/pgagent_wasm/pgagent_wasm.control`,
4. `v29/wasm/pgagent_wasm/executor_ddl_manifest.json`,
5. `v29/wasm/pgagent_wasm/parser_ddl_manifest.json`,
6. **`v29/wasm/pgagent_wasm/host_import_ddl_manifest.json`** (step 26 identity,
   token policy, function/table inventory, successor-script block), and
7. **`HOST_IMPORT_FROZEN_SURFACE` / `HOST_IMPORT_SUCCESSOR_SCRIPTS` /
   `HOST_IMPORT_GUARDED_STEP_SHA256/BYTES` / `HOST_IMPORT_FUNCTIONS` in
   `v29/migrations.py`**,

because step 26's guard re-verifies the control file, both script bytes and every
predecessor manifest. Bumping the control without those six points fails the
step-26 guard *and* the step-15/step-25 guards.

### M5 — decision is scoped per `policy_id`, not global newest-wins

`host_import_decision(policy_id uuid)` and `execute_host_step` both filter
`WHERE p.policy_id = <requested>` and order by `policy_version DESC` inside that
chain. The root envelope carries the `policy_id`; a payload without it is
`malformed_envelope`. The global `decision_seq` ordering and the
`ORDER BY decision_seq DESC` newest-wins query are gone (`decision_seq` remains
only as an append-order audit column).

Live isolation case: two policies enabled, one revoked →
the revoked one returns `host_import_disabled`, the other still returns
`host_native_unwired`. Cross-policy interference is impossible.

### M6 — one global advisory key, so a revoke cannot slip between read and call

`execute_host_step` used `hashtext('host_import_policy:' || wanted_policy)` while
`host_import_policy_publish` / `host_import_policy_revoke` used
`hashtext('host_import_policy')`. Those hash to different advisory keys, so under
READ COMMITTED a concurrent revoke could commit between the entry's policy read
and the native call — the entry would then run on a policy that was already
revoked.

Fix: all three sites now take the same key,

```sql
PERFORM pg_advisory_xact_lock(829051026, hashtext('host_import_policy'));
```

while the *decision* stays scoped by `policy_id` (M5). Serialization is global on
purpose: correctness beats per-policy concurrency for a policy surface with a
handful of rows, and M5 isolation is about *state*, not about the lock.

Enforcement, not comments:

* `HOST_IMPORT_REQUIRED_TOKENS` pins
  `pg_advisory_xact_lock(829051026, hashtext('host_import_policy'))`;
* `HOST_IMPORT_FORBIDDEN_TOKENS` forbids `hashtext('host_import_policy:'`;
* `_validate_host_import_guarded_step` requires exactly 3 occurrences of the
  shared key and rejects any policy-scoped variant;
* `test_g7_registry.py` re-asserts count == 3 and the absence of the scoped key.

Live concurrency proof (two real sessions on PG 18.4, `lock_timeout=500ms`):

| case | expectation | observed |
|---|---|---|
| entry while a publish holds the key | blocks | `LockNotAvailable` (55P03) |
| entry while a revoke holds the key | blocks | `LockNotAvailable` (55P03) |
| entry after that revoke commits | sees the closed state | `host_import_disabled` |
| entry for a *different* policy id while a publish holds the key | still blocks | `LockNotAvailable` (55P03) |

Mutation counter-proof (the same probe against the old disjoint key, run from a
scratch harness that never touches the tracked tree):

* static: the guard rejects the mutated body (`guard_artifact_invalid`, step-26
  byte count differs from the manifest; the lock token and the forbidden scoped
  key would reject it too);
* live: the entry **does not** block — it returns
  `{'reason_code': 'host_native_unwired'}` immediately while a publish is in
  flight. So the new test fails on the pre-fix code and passes on the fixed code.

## A1.2 Low-cost items

| item | change |
|---|---|
| undeclared global default privileges | removed the two `ALTER DEFAULT PRIVILEGES … IN SCHEMA pgagent_wasm` statements from step 26 (step 14 already owns them); now a forbidden token in the guard and asserted absent in the step |
| query actor CHECK vs registrar regex | table CHECK is now `role_name ~ '^v29_[a-z_]+$'`, identical to the registrar precheck |
| DML guard coverage | marked-catalog and the g7 accept contract assert now check executor `INSERT/UPDATE/DELETE/TRUNCATE`, loader `INSERT/UPDATE/DELETE/TRUNCATE`, runtime `INSERT/UPDATE/DELETE/TRUNCATE`, and cordis `INSERT/UPDATE/DELETE/TRUNCATE` on all five relations, and fail with the offending privilege names |
| probe-21 docstrings | `_accept_g8s_registry` / `_accept_g5h_registry` now say probe 27 |
| revoked callback re-registration | must supersede the revoked version explicitly: `supersedes_registration_version=None` after a revoke → `supersedes_mismatch`; `=2` → `committed` with `status='registered'` and `supersedes_registration_version=2` (both live cases) |
| `step_execution_links` / `step_query_logs` writers | **not** added here; the relations stay read-only for every non-owner role and the manifest records `writers: not_in_g7_1`. They remain G7-2/G7-4 deliverables |

## A1.3 Verification (real argv, exit codes, counts)

Environment unchanged from §1 (PG 18.4, `server_version_num=180004`,
`UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv`, `sys.executable`
`…/pg-agent/.venv/bin/python3`).

### Gates

| command | exit | counts |
|---|---|---|
| `uv run --frozen python v29/tests/test_g7_registry.py` | **0** | `cases=335; live=true` |
| `uv run --frozen python v29/tests/test_contracts.py` | **0** | `cases=400`; `static_preflight=pass`; `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | **0** | `cases=13` |

### Four profile accepts — now genuinely live

The G5 executor library builds offline against the 188-crate vendor tree, so the
extension-backed profiles ran for real (previously `not_run`, §7 is superseded
here):

| command | exit | output |
|---|---|---|
| `… accept --profile g5` | **0** | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25 cleanup=pass` |
| `… accept --profile g8s` | **0** | `g8s_accept=pass applied=…,16,17,25 probe=27 cleanup=pass` |
| `… accept --profile g5h` | **0** | `g5h_accept=pass applied=…,24,25 probe=27 cleanup=pass` |
| `… accept --profile g7` | **0** | `g7_accept=pass applied=…,25,26 probe=27 cleanup=pass` |

`accept --profile g7` is the registry-applied **fresh install** of migration 26 on
top of the complete G5H chain, with the unknown-probe-27 rejection and a passing
cleanup proof — this closes the "upgrade/full-profile not_run" gap recorded in
§5/§7. `g5`/`g8s`/`g5h` applied sets are the historical exact sets, so the
"g1…g5h unchanged" claim is now machine-verified with 26 present in the catalog.

### Cleanup

* `pg/orphan` scan after the final batch: `leftover_before=0`,
  `leftover_after=0` — every scratch cluster destroyed itself
  (`pg_ctl_returncode=0`, `postmaster_pid_absent=true`, `root_removed=true`,
  `socket_removed=true`, `destroyed=true`).
* Evidence retained privately (`0700` dir, `0600` files):
  `v29/.scratch/g7-1-registry-evidence/{batch-final,gates-final,accept-shim-rerun,accept-retries,live-cases}.log`,
  plus the superseded first-pass `.out` files. The earlier `not_run` records were
  kept, not overwritten.

## A1.4 Environment note (harness teardown, not migration 26)

Repeated accepts intermittently aborted in `ScratchCluster.destroy()` with
`OSError: [Errno 66] Directory not empty` on macOS: Finder/Spotlight created
`.DS_Store` files deep inside the scratch tree (`…/data/.DS_Store`) while
`shutil.rmtree` walked it. Traceback captured at
`v29/migrations.py::ScratchCluster.destroy → shutil.rmtree(self.root)`.

This is a pre-existing property of the shared scratch harness, unrelated to
migration 26 (`destroy()` is untouched by this slice). The coordinator owns a
`v29/.scratch`-scoped `.DS_Store` cleanup shim, strengthened during this run to
recurse into nested trees. After that, all four accepts pass first-try with
`leftover_after=0` and no manual `rm -rf` pre-clearing. Per-attempt logs are kept
in `accept-retries.log` / `accept-shim-rerun.log` so the flake and its retries are
auditable rather than hidden.

## A1.5 Digest pinning after the fixes

All three places agree:

| object | sha256 | bytes |
|---|---|---|
| step 26 buffer (SQL interior) | `d36ce7363bde09f31f3cf419bea23276ced5c38b06cdd365d6e88d4582dade2e` | 47960 |
| `HOST_IMPORT_GUARDED_STEP_SHA256/BYTES` | same | same |
| `host_import_ddl_manifest.json` `step_sha256/step_bytes` | same | same |

| file | sha256 | bytes |
|---|---|---|
| `sql/schema_v5_host_import.sql` | `cb6383e49b812289cf7bde69b331cc5d5d7629a8b1efbb1c359c6ebc0b68388b` | 48054 |
| `sql/pgagent_wasm--1.1.0.sql` | `96090c544186d3e70f5f912fa1c5b6d990b2c73dd1115f56098b8fffc2149055` | 1895 |
| `sql/pgagent_wasm--1.0.0--1.1.0.sql` | `7fd53982b8c2c6283a00509b6560a79cd01d6d71a3ca6672444fd8fb81d78cc2` | 1048 |
| `host_import_ddl_manifest.json` | `89cc9b0718f4d89e02e8a6183b889c9ec51c2cd7308af87bad9260ac6cad8dc6` | 10506 |
| `pgagent_wasm.control` (unchanged) | `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` | 215 |

## A1.6 Final tree state

`git diff --check` → exit 0. Temporary scaffolding used only to build the
executor library (`v29/wasm/pgagent_wasm/.cargo/config.toml` pointing at the
188-crate vendor tree) was **deleted**; no `.venv`, `.cargo` or
`v29/wasm/pgagent_wasm/target` remains. `test_g7_registry.py` and
`test_contracts.py` were re-run after that deletion and still pass, so the
evidence does not depend on the scaffolding.

No commit, no push, no staging.
