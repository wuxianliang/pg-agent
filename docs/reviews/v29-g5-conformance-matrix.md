# V29 G5 executor conformance matrix (2026-12-26)

This matrix records the G5 executor closeout. Every row is `hard`, `coarse`, or `observed`. Wall-clock and process RSS are coarse or observed. Epoch interruption is enabled, and it is not a hard deadline.

The historical admission closeout remains in `docs/reviews/v29-g5-admission-conformance-matrix.md`. That closeout applied versions through 14 and did not execute a guest. Its counts (expected contract 20, resolver pin 122, registry 61, admission 354, role audit 339, approval 71, trust chain 92) are admission evidence. The executor counts below are the WP6 measurements.

Production activation and owner signoff stay unauthorized. G6 and G7 are not complete.

A post-closeout addendum at the end records the independent G5 x G3/G4 live gate and additive version 16 association-read grants. The WP6 rows below remain the historical two-round closeout at versions through 15 and probe 16.

## Reproduction

Both rounds were fresh scratch trees under `v29/.scratch/g5-executor-wp6/`, serial, offline, on this Darwin host (`arm64`, macOS 26.6.2 build 25G83). PostgreSQL `pg_config` reported 18.4. Live gates require `server_version_num` 180004. Cargo used `+1.99.1` with `--locked --offline` in `v29/wasm/pgagent_wasm`, a private `CARGO_TARGET_DIR` per round, and `CLANG_NO_DEFAULT_CONFIG=1`. The shared prefix `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` was not an install destination. Both rounds recorded an empty `pgagent_wasm*` file list there before and after.

Python gates ran as `uv run --frozen python v29/.scratch/g5-executor-wp6/runner/run_gate.py <round> ...`. The runner rewrites scratch path constants into that round's `redirect/` tree and points `migrations.SCRATCH_ROOT` and `G5_EXECUTOR_PACKAGE_DIR` at the round. The logical commands are the plan list. Assertions stay in the test files. Two assertion updates are part of this closeout and are recorded in the deviation ledger: the admission gate stages the extension and expects version 15, and the executor registry gate expects the native one-byte refusal `malformed_envelope` with `entered` 0.

Protected scratch trees (`g5-admission-closeout`, `g5-admission-dual-repro`, `g5-resolver-pin`, `g5-cbor-freeze`, `g5-toolchain-closure`, `g5-executor-wp1` through `g5-executor-wp5`) had no paths newer than the round stamp. `git diff` of `v29/wasm/pgagent_wasm/sql/schema.sql` and `v29/wasm/pgagent_wasm/ddl_manifest.json` was empty in both rounds.

| Round | Driver start (UTC) | Accept |
|---|---|---|
| 1 | `2026-12-26T07:21:07Z` | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15 cleanup=pass` |
| 2 | `2026-12-26T07:52:39Z` | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15 cleanup=pass` |

Version 6 stayed unloaded. The unknown probe is 16.

## Digests

| Fact | Class | Value |
|---|---|---|
| Step 14 `ddl_manifest.json` `step_sha256` | hard | `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d` |
| Step 15 `executor_ddl_manifest.json` `step_sha256` | hard | `fe04cd8c843cb928ddb3271220eca94c24045996940a6d32bcfe8a099b79e915` |
| Resolver binary SHA-256 on this Darwin host | hard | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| Expected surface digest | hard | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334` |
| Install SQL `pgagent_wasm--1.0.0.sql` | hard | `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b` |
| `schema_v2_executor.sql` | hard | `d7598320ff5c7b1a5cca16bb34b63999a814a16e4a3150ead60dd946b2ed5574` |
| `schema.sql` file SHA-256 | hard | `c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6` |
| `ddl_manifest.json` file SHA-256 | hard | `b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50` |
| Round 1 release `libpgagent_wasm.dylib` | observed | `32245a24c41116e99d42297ff1685cbc6b1d069759364fdb789920fd8ae104d0` |
| Round 2 release `libpgagent_wasm.dylib` | observed | `7505f44df5c7b458f0c99ef3e432fd4024a271b65f0d58e43d588041e5ebefbc` |

Both dylibs are 13,347,632 bytes. They differ in 249 bytes: the private `CARGO_TARGET_DIR` path embeds `round-1` or `round-2`, and the Mach-O `LC_UUID` differs (`6AF440E6-1279-3B27-8FD8-0CE2AADC8D75` and `F95B737B-EE0A-3FA4-ABEF-743EA6207A5D`). This closeout does not claim byte-identical release builds. The historical skeleton digest `c2a377d4b6b9290988985d7ab579c87b6dd41ca63c6330e6587cd99b80400db0` stays in the toolchain lock build record.

## Gates

Both rounds exited 0 with the same counts.

| Gate | Exit | Class | Result |
|---|---:|---|---|
| `cargo +1.99.1 metadata --locked --offline` | 0 | hard | metadata locked offline |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18` | 0 | hard | release cdylib built in the round target dir |
| `uv run --frozen python -m v29.migrations accept --profile g5` | 0 | hard | applied `1,2,3,4,5,7,8,9,10,11,12,13,14,15`, `cleanup=pass` |
| `uv run --frozen python v29/tests/test_contracts.py` | 0 | hard | `[passed] v29 contract schema static checks; cases=400; coverage_rows=48; partition=5/8/35; vectors_pass=0` |
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | hard | `cases=20` |
| `uv run --frozen python v29/tests/test_g5_resolver_pin.py` | 0 | hard | `cases=122`; resolver and surface digests above |
| `uv run --frozen python v29/tests/test_g5_registry.py` | 0 | hard | `cases=71; live=true` |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | hard | `cases=355; live=true` |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | hard | `cases=542; live=true` |
| `uv run --frozen python v29/tests/test_g5_approval.py --live` | 0 | hard | `cases=74; live=true` |
| `uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | hard | `cases=92; live=true` |
| `uv run --frozen python v29/tests/test_g5_cbor_profile.py` | 0 | hard | `cases=6814; corpus_cases=199; positive=60; negative=139; error_categories=22; rust_toolchain=1.96.0; rust_unit_tests=10` |
| `uv run --frozen python v29/tests/test_g5_executor_registry.py` | 0 | hard | `cases=127; live=true` |
| `uv run --frozen python v29/tests/test_g5_executor_role_audit.py` | 0 | hard | `cases=101` |
| `uv run --frozen python v29/tests/test_g5_executor_trust_chain.py` | 0 | hard | `cases=111` |
| `uv run --frozen python v29/tests/test_g5_executor_budget.py` | 0 | hard | `cases=244` |
| `uv run --frozen python v29/tests/test_g5_executor_firewall.py` | 0 | hard | `cases=195` |
| `uv run --frozen python v29/tests/test_wasm_executor.py --live` | 0 | hard | reruns firewall `cases=195` then budget `cases=244` |
| `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | 0 | hard | `cases=13; stage=G3-S8` |
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | hard | `overall_status=pass` |
| `python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py` | 0 | hard | `pgagent_component_freeze=pass artifacts=4` |
| `uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full` | 0 | hard | `g3_regression=pass through=G3-S8 gates=26 cases=1318`; `g3_frozen=pass`; `g3_aggregate=pass commands=19` |

`test_contracts.py` also printed `migration_accept=pass_green`. `vectors_pass=0` is that file's static-check line, and the process exited 0.

## Executor rows

| Row | Class | What the gates require |
|---|---|---|
| PostgreSQL 18.4, `server_version_num` 180004 | hard | live admission, approval, trust-chain, budget, and firewall gates |
| Profile `g5` applies 1–5 and 7–15; version 6 stays deferred; probe 16 is rejected | hard | accept output and executor registry |
| Step 14 digest unchanged; step 14 files have an empty diff | hard | both rounds |
| `_execute_step_native` keeps that name; wrapper is `_execute_step_native_wrapper` | hard | extension members and role audit; pgrx accepted the leading underscore |
| Smoke returns `pgagent_wasm 1.0.0` | hard | executor registry snapshot |
| One-byte native probe returns `{"disposition":"refused","entered":0,"reason_code":"malformed_envelope"}` | hard | executor registry; `execute_step` still masks that bytea as `executor_unwired` |
| Guest `step` runs in the calling backend PID | hard | budget gate compares `backend_pid` |
| Fresh Store and Instance; a repeated input gets a new `step_execution_id` | hard | budget and firewall ok sections |
| Pre-guest refusals stay at `entered` 0 and write no receipt | hard | trust chain: `cas_digest_mismatch`, `expected_contract_mismatch`, `resolver_digest_mismatch`, `binding_absent`, `builder_mismatch`, `engine_fingerprint_mismatch`, `cwasm_digest_mismatch`, `approval_id_mismatch`, `cwasm_invalid`, `malformed_envelope`, `approval_absent` |
| Fuel ceiling 1_000_000_000, memory 16 MiB, table elements 1024, input and output 1 MiB, depth 1, component bytes 65536 | hard | budget source ceilings and the live refusals `fuel_exhausted` (entered 1), `memory_exceeded`, `table_exceeded`, `input_too_large`, `output_too_large`, `depth_exceeded`, `component_too_large` |
| A document larger than 1 MiB is `malformed_envelope` before the input field is measured | hard | budget gate, D-G5-15 |
| Zero-import linker; WASI is off | hard | budget source scan and runtime manifest `wasi=off` |
| `epoch_interruption(true)` and `consume_fuel(true)` | hard | runtime source and manifest |
| `signals_based_traps(false)` and `macos_use_mach_ports(false)` | hard | runtime source |
| Epoch period is a 1 second deadline callback | coarse | enabled, and it is not a hard wall-clock guarantee |
| Mid-compile interrupt | coarse | `budget.rs` does not install a compilation interrupt; best-effort only |
| Process RSS and native heap | observed | no guest RSS ceiling was measured; the 16 MiB figure is the Wasmtime memory limiter |
| Ok and fuel-trap receipts commit with the statement; outer `ROLLBACK` drops the receipt | hard | firewall ok, fuel, and rollback sections |
| `pg_cancel_backend` ends the spin as SQLSTATE `57014` with no ok receipt, and the backend still answers `SELECT 1` | hard | firewall cancel section |
| Backend FATAL drops the connection; a new connection can query; extension source has no `catch_unwind` | hard | firewall fatal section |
| Revoke-then-execute and execute-then-revoke both finish | hard | firewall concurrency section |
| Executor role has no INSERT, UPDATE, DELETE, or TRUNCATE on the seven `pgagent_wasm` tables | hard | role audit, 542 cases |
| Owner `TRUNCATE` of `artifact_admissions` fails on the `artifact` foreign key; `TRUNCATE CASCADE` still fails append-only | hard | admission gate |
| Step 15 does not write `v29_cordis.requests`, does not create query tables, and does not revive the 0006 approval foreign keys | hard | approval gate |
| Resolver bytes on another host or OS | observed | the pin match is this Darwin host; no other host was measured |
| Release cdylib byte identity across rounds | observed | the two hashes above differ by the private target path and `LC_UUID` |

## Post-closeout addendum — G5 x G3/G4 association gate (2026-12-26)

The WP6 closeout above remains the historical two-round evidence (versions through 15, probe 16). After that closeout, the independent live gate `v29/tests/test_g5_g3_g4_integration.py` was added.

The first run exposed a missing read privilege: the SECURITY DEFINER extension owner could not SELECT `v29_cordis.effects`, `v29_cordis.runs`, or `v29_exec.execution_records` from the trust-chain association checks. Additive migration version 16 `0016_g5_g3_g4_association_reads` adds SELECT-only grants to `v29_wasm_extension_owner` (no row writes, no second authority). Version 6 remains deferred; the unknown probe is now 17. Step 14 and step 15 bytes/digests are unchanged.

| item | value |
|---|---|
| gate | `uv run --frozen python v29/tests/test_g5_g3_g4_integration.py` |
| class | hard (live) |
| result | two live runs, each `[passed] v29 g5 g3 g4 integration; cases=238; live=true` |
| step 16 | `0016_g5_g3_g4_association_reads`, `depends_on=(15,)`, digest `c5f4af7d4958fc268bda9588a5e01fe7d4bc56b8e83d05a92e97d402cfa8c16b` |
| success associations | `effect_id`, `run_id`, `external_execution_id`, and combined, through `pgagent_wasm.execute_step` |
| refusal paths | wrong actor and missing row return `association_unverified` (native) / `executor_unwired` (public wrapper), entered 0, no receipt |
| authority boundary | `attempt`, `fence`, `generation`, `request_key`, `principal`, `permit`, `idle_guard`, `session_id` are rejected as `malformed_envelope`; `step_receipts` has none of the forbidden identity columns; the extension owner has SELECT-only (no INSERT/UPDATE/DELETE/TRUNCATE) on the three association relations; G3/G4 authority row counts and `v29_cordis.requests` are unchanged |
| production activation | still not enabled |

The gate seeds only synthetic G3/G4 association rows in disposable scratch. It does not exercise G3 permit issuance or G4 lifecycle writers and does not create a second G5 authority.

## engine-v2 candidate — Wasmtime 52.0.1 (2026-12-27)

**Status:** candidate evidence on branch `v29/engine-v2`. Not merged, not pushed, not a
production activation, and it does **not** rewrite the 44-coordinate sections above. G5
remains accepted on `wasmtime 44.0.0`; this section supersedes the engine coordinate only
for the successor line, and only after the branch is accepted.

| item | value |
|---|---|
| scope | one engine axis: `wasmtime 44.0.0 → 52.0.1`; no SQL, migration, profile, extension-version, resolver, or ceiling change |
| evidence | `docs/reviews/v29-engine-v2-candidate-2026-12-27.md`; branch `v29/engine-v2` |
| engine | `wasmtime 52.0.1`, `default-features=false`, `runtime,cranelift,component-model` |
| engine_fingerprint | `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5` |
| manifest_digest | `2837f946f6aeb18f3fe4b0a72eb1afa107a896ee1142aa6b4a0868520461f26d` |
| compiler_options_digest | `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` (unchanged) |
| resolver_digest | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` (unchanged) |
| parser coordinate | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0` (unchanged; engine internals carry 0.264.0) |
| extension / migration | `1.0.0` / profile through 16, unknown probe 17 (unchanged) |
| dylib | 11,891,472 bytes, `69707a6a714f7d191ec2f175e9fe7f7b692368b39dc93eb91bceadcd35a58b45` |

### Executor gates (two independent process rounds)

| gate | round 1 | round 2 |
|---|---|---|
| `test_g5_executor_budget.py` | 244 exit 0 | 244 exit 0 |
| `test_g5_executor_firewall.py` | 195 exit 0 | 195 exit 0 |
| `test_g5_executor_trust_chain.py` | 111 exit 0 | 111 exit 0 |
| `test_g5_executor_role_audit.py` | 101 exit 0 | 101 exit 0 |
| `test_g5_g3_g4_integration.py` | 238 live exit 0 | 238 live exit 0 |
| `test_g5_executor_registry.py` | 131 live exit 0 | 131 live exit 0 |

### G5 regression gates (single run, all exit 0)

| gate | cases |
|---|---|
| `test_g5_cbor_profile.py` | 6814 (corpus 199) |
| `test_g5_expected_contract.py` | 20 |
| `test_g5_resolver_pin.py` | 122 |
| `test_g5_registry.py` (admission trust chain) | 79 live |
| `test_g5_admission.py` | 355 live |
| `test_g5_approval.py --live` | 74 live |
| `test_g5_role_audit.py --live` (admission) | 542 live |
| `test_g5_trust_chain_matrix.py --live` | 92 live |

### Claim classes

| claim | class | evidence |
|---|---|---|
| 52.0.1 accepts the same `pgagent:fiber-core@1.0.0` guest and preserves all 9 engine-level reason/entered classifications | hard | budget gate, two rounds; candidate report §3 |
| 44-built cwasm cannot be deserialized by 52 (`incompatible version '44'`); rebuild is mandatory | hard | candidate report §4; spike Q5 |
| a build row seeded with the 44 fingerprint is refused with `engine_fingerprint_mismatch` | hard | trust-chain gate, two rounds |
| no SQL, migration, profile, extension-version, resolver, or ceiling change is needed for the engine axis | hard | `git diff` of the candidate branch; matrix coordinate row |
| fuel numbers drift (echo 383→96) while classifications stay stable | coarse | budget gate; do not read the numbers as a performance promise |
| cancel/FATAL timing is bounded by the fuel budget and wall clock | coarse | firewall gate, 195 cases; no semantic relaxation |
| two clean builds are byte-identical | observed | not claimed; `69707a6a…` vs `d002af93…` differ by Mach-O target path and `LC_UUID` |
| admission and engine use one parser generation | observed | 0.263 resolver vs 0.264 engine internals; `parser-v2` closes (D-ENG2-03) |

The candidate branch touches only the extension crate, its manifest, two test files, and
evidence docs. Production activation remains not enabled.
