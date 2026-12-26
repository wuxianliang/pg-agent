# V29 G5 pgagent_wasm reuse decision (v26 wasm lineage)

**Date:** 2026-12-21  
**Mode:** read-only pre-investigation; no implementation, no G5 file, no builds, no network.  
**This document:** the single new file created by this investigation; uncommitted.

> **Status: BLOCKED / PRE-INVESTIGATION ONLY.** G5 cannot start from this tree. `docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md:105` records `W1-ABI`, `DIG-SECTION`, `DIG-SURFACE` and `CBOR-GOLDEN` as `PENDING-SPIKE`. The three v29 wasm draft packages are `DRAFT / NOT EFFECTIVE` (`docs/plans/v29-wasm-abi-spike-v1-draft-2026-12-15.md:4`, `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md:4`, `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md:4`). A v26 artifact is **closure material**, never proof that a spike is closed; closing any of the four needs a separate owner decision. The four spikes remain the gate to implementation. This document does not authorize implementation, does not open version 6 and does not create `v29/wasm/**`.

## Tree status and measurement basis

- **No G5 implementation exists on this tree.** `v29/wasm/` is absent (`ls v29/wasm` fails); the G5 test/review files in the design's §13.4 file set do not exist.
- **Reserved version 6 is closed.** `v29/migrations.py:169` registers `0006_wasm` with `sparse=True, deferred=True, g1_required=False`; versions 1–5, 7, 8, 9 are registered (`v29/migrations.py:164-172`). Version 6 must not be opened. The 2026-12-18 strategy table says the intended later assignment is `10=G5` (`docs/plans/v29-development-strategy-2026-12-18.md:83`).
- **G3/G4 tree status is not a closure claim.** `D-G3-01` is reopened on this tree (`docs/reviews/v29-g4-deviation-ledger.md:111`), and G4 carries open C-severity deviations `D-G4-03` through `D-G4-08` (`docs/reviews/v29-g4-deviation-ledger.md:33-110`). Nothing here implies otherwise.
- **v24/v25/v27 wasm finding:** `v24` and `v27` contain no wasm executor code; `v25` contains only negative dependency-scan strings (`v25/core/src/bin/v25_core_conformance.rs:1541`, `v25/owner/src/bin/v25_owner_conformance.rs:1384-1411`), not a wasm executor. v26 is the wasm lineage.
- **Measured source facts (verified against the tree, not quoted from memory):**
  - `v26/contracts/wit/fiber.wit` has **15 lines** and package `pgagent:fiber@0.1.0` (line 1), while design §6.1 freezes `pgagent:fiber-core@1.0.0` (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:360-366`). The package/version mismatch is explicit; this document does not silently rename or reversion it.
  - `v26/contracts/schema/0001_pgagent_wasm_catalog.sql` has **267 lines** and the six tables `artifact`, `artifact_build`, `artifact_approval`, `artifact_build_attestation`, `step_receipt`, `step_receipt_query_log` (lines 8, 38, 73, 103, 145, 223).
  - `v26/w2/pgrx/src/lib.rs` has **3,726 lines**, exactly two `#[pg_extern]` functions (`w2_execute_step`, `w2_known_reuse_control`, lines 3185 and 3723), and six SQL uses of its own `pgagent_wasm` tables (lines 828, 865, 893, 926, 2673, 2678).
  - `v26/w2/pgrx/src/cbor.rs` 167 lines; `runtime_manifest.rs` 160; `runtime_config.rs` 23; `util.rs` 87; `src/bin/w2_cwasm_compile.rs` 54; `v26/w3/pgrx/src/lib.rs` 1,026 lines. All match the supplied measurements.
  - `v26/w2/pgrx/Cargo.toml` pins `pgrx =0.19.1`, `wasmtime =44.0.0` with `runtime/cranelift/component-model`, `sha2`, `serde_json`, `bitflags` (lines 18-23); it also contains spike vendor-path patches (lines 41-53).
  - `v26/w3/injectors` has **47 tracked files** (matches "~47"); `find` also sees one additional untracked file.
  - The toolchain result is in §4; the key discrepancy is that `/opt/homebrew/bin/wasm-tools` **exists** as a symlink to wasm-tools 1.263.0 even though `which wasm-tools` fails because `/opt/homebrew/bin` is not on the current PATH.
- **Other doc/measurement drift found:** `docs/plans/v29-development-strategy-2026-12-18.md:26` says v26 has 6,830 tracked files; `git ls-files v26` on this tree returns **4,816**. The supplied source-material measurements otherwise match.

### Explicit G5 non-claims

G5 does **not** claim host imports (they belong to G7 and the `fiber-host@1.1.0` world); does **not** claim UID isolation (design §11.1/§11.3 says G5/G7 are not a UID boundary); does **not** claim a hard wall-clock bound (§6.4 wall-clock is coarse/best-effort; hard wall-clock must be refused or routed to V25); and does **not** claim RSS/native heap as a guest cap (observed/ops only, §6.4). G5 also does not own or certify the G3 permit lifecycle or the G4 run/session authority.

### Dependencies on G3 and G4 (interface only; their status is not restated here)

- **G3 (permit path):** G5 must consume the G3 dispatch/owner permit path and its V25 execution identity; G5 must not mint a parallel permit, execute a second ledger, or claim G3 closure. The design maps `effect_id` / `external_execution_id` / `step_execution_id` through the adapter (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:174-176`).
- **G4 (run/session):** G5 consumes the principal, session, run and attempt/generation identity supplied through the G4 run/session and Cordis Request/SessionBinding path; it must not create a second command receipt or SessionBinding authority (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:154-155, 757-763`). G5's host-generated `step_execution_id` is a mechanism-layer identity, not a V25 `external_execution_id` (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:169, 176`).

## 1. Per-file reuse ledger

### 1.1 Inventory and exclusion rule

**Universe (tracked, not working-tree guesses):** `git ls-files v26` = **4,816** tracked paths. The G5 ledger scope is `v26/contracts/{schema,wit,envelope}/**`, `v26/contracts/README.md`, `v26/contracts/abi-lock-v0.md`, `v26/w2/**`, `v26/w3/**`, `v26/w6/**`, and `v26/toolchain-lock.toml` = **2,402** tracked paths.

**Exclusion rule (applied before the rows):**

1. Exclude any path containing `vendor/`, `evidence/`, `target/`, `__pycache__/` or `.build/`.
2. Exclude timestamped run directories (`YYYYMMDDTHHMMSSZ-*`, `integration-*`, or `w*-*` run directories) and `narrow/` / `handoff/` result directories.
3. Exclude generated/fixture/output directories: `artifacts/`, `generated/`, `build/reproducibility-work/`, `fixtures/`, `corpus/expected/`, `corpus/inputs/`, `probes/inspect/`, `probes/call/`, and `sql/generated/`.
4. Exclude binary/result files (`.wasm`, `.cwasm`, `.o`, `.bin`, `.stderr`, `.stdout`, `.txt`), generated evidence/report JSON, `.gitignore`, and G6-only language bodies/investigation material (`v26/w6/bodies/**`, `v26/w6/investigations/gate-evidence-serialization-2026-12-06.md`).
5. Include one row for each remaining authored code/contract file: `.rs`, `.py`, `.wit`, `.sql`, `.wat`, `.c`, `.cc`, `.md`, `.toml`, `.tmpl`, `.control`, `.lock`, plus hand-authored contract JSON (`contracts/envelope/golden-vectors-v0.json`, probe/fault/expected-ABI/registry/schema/manifest JSON).

After path exclusions, **163** text files remain; applying rule 5 gives **129** first-party source files, one row each below. The other 34 are non-source/fixture/report/lock-ignore text files (for example generated `.json` reports, `.txt` printouts, `.gitignore`, and the G6 bodies excluded above).

**Totals by mode: vendor 0 · port 14 · consult 107 · retire 8 · total 129.** No v26 file is vendor-clean: every candidate carries at least a v26 package/ABI, v26 `pgagent_wasm` schema/identity, or a spike-local fingerprint/CBOR profile. The target paths below follow design §13.4's G5 file set (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1113`) and assume the §2 recommendation; they are not an architecture decision. Gate names are **planned**; none of the G5 gates exists on this tree today.

| source path | mode | target path | deltas if port | gate that will prove it | reason |
|---|---|---|---|---|---|
| `v26/contracts/README.md` | consult | ledger only | — | none (consult only) | v26 contract index/notes; V29 design and G0 freeze are authority; reference only. |
| `v26/contracts/abi-lock-v0.md` | retire | absent | — | none (retire only) | v26 ABI lock is for `pgagent:fiber@0.1.0` and `w2`/`w6` spike ABIs; it cannot govern the frozen V29 `fiber-core@1.0.0` world. |
| `v26/contracts/envelope/golden-vectors-v0.json` | consult | ledger only | — | none (consult only) | v26 `pgagent-envelope-cbor-v1` golden vectors; CBOR-GOLDEN material only, not the V29 profile or V29 gate vectors. |
| `v26/contracts/schema/0001_pgagent_wasm_catalog.sql` | consult | ledger only | — | none (consult only) | v26 wasm catalog contract with v26 table/column names; semantic and trust-chain reference only; it cannot be edited into the frozen V29 0006 candidate. |
| `v26/contracts/schema/0002_pgagent_wasm_catalog.sql` | consult | ledger only | — | none (consult only) | v26 wasm catalog contract with v26 table/column names; semantic and trust-chain reference only; it cannot be edited into the frozen V29 0006 candidate. |
| `v26/contracts/schema/logical-schemas-v0.md` | retire | absent | — | none (retire only) | Superseded by logical-schemas v1/v2; a v0 draft must not become V29 contract authority. |
| `v26/contracts/schema/logical-schemas-v1.md` | consult | ledger only | — | none (consult only) | v26 budget/envelope/receipt contract text; V29 design and G0 freeze are authority; reference only. |
| `v26/contracts/schema/logical-schemas-v2.md` | consult | ledger only | — | none (consult only) | v26 budget/envelope/receipt contract text; V29 design and G0 freeze are authority; reference only. |
| `v26/contracts/wit/README.md` | consult | ledger only | — | none (consult only) | v26 contract index/notes; V29 design and G0 freeze are authority; reference only. |
| `v26/contracts/wit/fiber.wit` | port | `v29/wasm/pgagent_wasm/wit/fiber-core.wit` | Package/version `pgagent:fiber@0.1.0` -> `pgagent:fiber-core@1.0.0`; zero imports; world/export `step: func(input: list<u8>) -> result<list<u8>, string>` retained. This is an explicit normative delta, not a silent rename. | G5 ABI/negative vectors after W1-ABI closure (planned `v29/tests/test_wasm_executor.py`) | v26 zero-import world is the closest starting contract; the frozen V29 package/version mismatch must be reported and owner-frozen. |
| `v26/toolchain-lock.toml` | consult | ledger only | — | none (consult only) | Measured v26 toolchain facts only; it is not an install permission. G5 must record its own V29 lock. |
| `v26/w2/README.md` | consult | ledger only | — | none (consult only) | v26 W2 spike documentation/interface notes; design and interface reference only. |
| `v26/w2/components/README.md` | consult | ledger only | — | none (consult only) | v26 W2 spike documentation/interface notes; design and interface reference only. |
| `v26/w2/components/build_components.py` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/probe-contract.json` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-host-import-negative.wat` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-host-import-negative.wit` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-state-probe.component.wat` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-state-probe.wit` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-unknown-export-negative.wat` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/components/w2-unknown-export-negative.wit` | consult | ledger only | — | none (consult only) | v26 probe/fixture source for the old `w2-pgagent-fiber-step-v1` ABI; negative/freshness method reference, not a V29 artifact. |
| `v26/w2/harness/README.md` | consult | ledger only | — | none (consult only) | v26 W2 spike documentation/interface notes; design and interface reference only. |
| `v26/w2/harness/__init__.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/cbor_commitment.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/comparator.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/evidence.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/install_cache.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/pg_scratch.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/pq_ctypes.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/probe_contract.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/harness/toolchain.py` | consult | ledger only | — | none (consult only) | v26 scratch/evidence harness (comparator, inspector, scratch PostgreSQL); V29 G5 test harness is new; method reference only. |
| `v26/w2/pgrx/.cargo/config.toml` | retire | absent | — | none (retire only) | Offline spike vendor-path plumbing; must not enter the V29 production supply-chain policy. |
| `v26/w2/pgrx/Cargo.lock` | port | `v29/wasm/pgagent_wasm/Cargo.lock` | Regenerate for the V29 package/dependency graph; drop the spike `[patch.crates-io]` vendor-path unit; keep pgrx 0.19.1 and wasmtime 44.0.0 pins; add dependencies only if W6 modules are ported. | G5 planned offline `cargo ... --locked --offline` build gate | Only tracked lock for the pgrx/wasmtime pins; spike vendor patch and package identity require a port. |
| `v26/w2/pgrx/Cargo.toml` | port | `v29/wasm/pgagent_wasm/Cargo.toml` | Rename package to the V29 extension; remove/relocate spike vendor patches; keep pgrx 0.19.1, wasmtime 44.0.0 (`runtime,cranelift,component-model`), sha2, serde_json; add serde/wasmparser only if the W6 inspection modules are ported; add the V29 extension/lib configuration. | G5 planned offline build/install gate | pgrx extension dependencies match the recommended in-backend architecture; the spike patch section must not become production supply-chain policy. |
| `v26/w2/pgrx/README.md` | consult | ledger only | — | none (consult only) | v26 W2 spike documentation/interface notes; design and interface reference only. |
| `v26/w2/pgrx/runtime-manifest.json` | port | `v29/wasm/pgagent_wasm/runtime-manifest.json` | New schema/version and production coordinate status; ABI becomes `fiber-core@1.0.0`; engine/compiler coordinates become V29-owned; remove `non_production`, spike label and `production_canonical_fingerprint_status=missing`. | G5 planned runtime-manifest digest/reproducibility vectors | The structure and coordinate list are reusable, but every v26 value is explicitly spike-local. |
| `v26/w2/pgrx/src/bin/w2_cwasm_compile.rs` | port | `v29/wasm/pgagent_wasm/src/bin/wasm_cwasm_compile.rs` | New binary name; use V29 `runtime_config`/`runtime_manifest`; V29 O_EXCL write policy and result schema; remove v26 labels and path assumptions. | G5 planned cwasm compile/deserialize/reproducibility vector | Same precompile/deserialize coordinate closure is needed; only the coordinate source and naming change. |
| `v26/w2/pgrx/src/cbor.rs` | port | `v29/wasm/pgagent_wasm/src/cbor.rs` | Replace v26 `pgagent-envelope-cbor-v1` / `pgagent-output-hash-schema-v1` and the spike input-hash preimage with the G0-frozen `v29-cbor-profile-v1`; do not infer profile bytes from JSON; port only after CBOR-GOLDEN/OD-FB-06. | G0 CBOR-GOLDEN profile gate (planned) then G5 CBOR vectors | The v26 encoder is profile-specific and is not the V29 frozen profile; reuse of technique is conditional on the G0 freeze. |
| `v26/w2/pgrx/src/lib.rs` | port | `v29/wasm/pgagent_wasm/src/lib.rs` | Schema/column renames (`artifact_digest` -> `logical_artifact_id`, build/cwasm -> V29 build coordinates, `execution_id`/`attempt` -> host-generated `step_execution_id` and attempt mapping); change the entry-point signature/identity wiring; replace own-table reads with V29 authority; remove `w2_known_reuse_control`; replace spike ABI/result/CBOR constants; keep the six-check chain, fresh Store/Instance, fuel/memory limits and typed outcomes. | G5 planned trust-chain/fresh-instance/budget/firewall gate (`v29/tests/test_wasm_executor.py`) plus W3 fault vectors | Largest reusable source: trust chain, fresh execution, limits and receipt path; it also contains the largest set of assumptions that must be rewritten. |
| `v26/w2/pgrx/src/runtime_config.rs` | port | `v29/wasm/pgagent_wasm/src/runtime_config.rs` | V29 wasmtime/pgrx pin; add coarse epoch/cancel handling per design §6.4 without claiming a hard wall-clock bound; keep fuel mandatory; set V29 memory/table/stack limits; remove v26 spike wording. | G5 planned budget/fresh-instance gate | Single source of engine configuration is reusable; v26 explicitly disables epoch and disclaims ticker-backed deadlines. |
| `v26/w2/pgrx/src/runtime_manifest.rs` | port | `v29/wasm/pgagent_wasm/src/runtime_manifest.rs` | New manifest schema and production canonical engine-fingerprint formula; use `fiber-core@1.0.0`; remove `non_production`/`missing` status; validate the actual V29 coordinates. | G5 planned runtime-manifest/reproducibility vectors | Loader/validation logic is reusable; v26 engine/compiler fingerprints are explicitly not production canonical. |
| `v26/w2/pgrx/src/util.rs` | port | `v29/wasm/pgagent_wasm/src/util.rs` | Keep sha256/hex/shape helpers; isolate or drop `canonical_json` from frozen receipt/envelope contracts; do not carry the v26 statement that this is not a production canonicalization contract into a V29 contract path. | G5 planned build/unit gate | Small pure helpers are reusable; the canonical-JSON function is explicitly not a V29 frozen encoding contract. |
| `v26/w2/pgrx/w2_pgrx.control` | port | `v29/wasm/pgagent_wasm/control` | New extension name/version/comment and module path; remove the v26 W2/non-production label. | G5 planned offline extension install/load gate | Required packaging file for the recommended pgrx extension; identity and labels must be V29-owned. |
| `v26/w2/run_checks.py` | consult | ledger only | — | none (consult only) | v26 W2 gate driver; V29 G5 test driver is planned as a new file. |
| `v26/w2/sql/README.md` | consult | ledger only | — | none (consult only) | v26 W2 spike documentation/interface notes; design and interface reference only. |
| `v26/w2/sql/generate_fixtures.py` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w2/sql/templates/ddl_negative_w2_01a.sql.tmpl` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w2/sql/templates/ddl_negative_w2_02a.sql.tmpl` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w2/sql/templates/ddl_negative_w2_02c.sql.tmpl` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w2/sql/templates/seed_chain_with_attestation.sql.tmpl` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w2/sql/templates/seed_chain_without_attestation.sql.tmpl` | consult | ledger only | — | none (consult only) | v26 fixture/seed SQL and templates for the v26 catalog; V29 0006 schema differs; not ported. |
| `v26/w3/COORDINATION-LOG.md` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/INTERFACE-FROZEN.md` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/README.md` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/harness/__init__.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/evidence.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/execution_adapter.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/fault_catalog.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/install_cache.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/matrix.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/pg_scratch.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/pq_ctypes.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/runner.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/sampler.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/sql_surface.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/harness/toolchain.py` | consult | ledger only | — | none (consult only) | v26 W3 scratch/evidence harness and fault matrix; patterns only, not V29 production code. |
| `v26/w3/injectors/README.md` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/build_probes.py` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/fault-catalog.json` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/fault-spec.schema.json` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-echo-control.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-echo-control.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-guest-trap.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-guest-trap.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-host-boundary.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-host-boundary.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-memory-growth.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-memory-growth.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-spin.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-spin.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-table-growth.wat` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/injectors/probes/w3-table-growth.wit` | consult | ledger only | — | none (consult only) | v26 W3 test-only fault probe/catalog; old WIT and `w3_spike` assumptions; reference for G5 budget/firewall vectors, not a V29 gate. |
| `v26/w3/pgrx/.cargo/config.toml` | retire | absent | — | none (retire only) | Offline spike vendor-path plumbing copied for W3; must not enter the V29 production supply-chain policy. |
| `v26/w3/pgrx/Cargo.lock` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/pgrx/Cargo.toml` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/pgrx/src/lib.rs` | consult | ledger only | — | none (consult only) | v26 W3 spike-only interface/evidence documentation; `w3_spike` scratch assumptions; reference only. |
| `v26/w3/pgrx/w3_pgrx.control` | retire | absent | — | none (retire only) | Test-only W3 pgrx extension/control; `w3_pgrx` is not a V29 extension. |
| `v26/w3/run_checks.py` | consult | ledger only | — | none (consult only) | v26 W3 gate driver; V29 G5 test driver is planned as a new file. |
| `v26/w6/README.md` | consult | ledger only | — | none (consult only) | v26 W6 ABI/corpus contract for `pgagent:fiber@0.1.0`; old ABI/corpus is not V29 G5 authority. |
| `v26/w6/abi/expected_abi.json` | consult | ledger only | — | none (consult only) | v26 W6 ABI/corpus contract for `pgagent:fiber@0.1.0`; old ABI/corpus is not V29 G5 authority. |
| `v26/w6/abi_negatives/gen_negatives.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/abi_negatives/probe_host.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/abi_negatives/verify_determinism.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/build/build_components.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/corpus/gen_corpus.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/harness/__init__.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/common.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/comparator.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/evidence.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/identity.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/identity_driver.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/matrix.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/runtime.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/harness/self_test.py` | consult | ledger only | — | none (consult only) | v26 W6 Lane D evidence/matrix harness; V29 G5 harness is new; patterns only. |
| `v26/w6/host/Cargo.lock` | consult | ledger only | — | none (consult only) | v26 host-harness dependency/lock; the G5 pgrx extension lock is separate. |
| `v26/w6/host/Cargo.toml` | consult | ledger only | — | none (consult only) | v26 host-harness dependency/lock; the G5 pgrx extension lock is separate. |
| `v26/w6/host/runtime-manifest.json` | consult | ledger only | — | none (consult only) | v26 host-harness runtime manifest; not the V29 production manifest. |
| `v26/w6/host/src/abi.rs` | port | `v29/wasm/pgagent_wasm/src/abi.rs` | Expected world becomes zero-import `fiber-core@1.0.0`; remove v26 `pgagent:fiber@0.1.0` legacy/async expectations and v26 expected-ABI JSON coupling; keep the component type/surface model. | G5 planned ABI/import/export negative vector gate after W1-ABI closure | Component-surface inspection is reusable; the expected ABI is v26-specific and cannot become V29 authority. |
| `v26/w6/host/src/bin/w6_cwasm_compile.rs` | consult | ledger only | — | none (consult only) | v26 host fixture/identity/manifest/feature reporting; V29 identity/manifest authority differs; reference only. |
| `v26/w6/host/src/bin/w6_host.rs` | retire | absent | — | none (retire only) | Spike W6 host CLI; not the G5 API and not a production artifact. |
| `v26/w6/host/src/byte_inspect.rs` | port | `v29/wasm/pgagent_wasm/src/byte_inspect.rs` | Pin wasmparser to the V29 toolchain; validate zero-import `fiber-core` surface; remove v26 ABI version constants and expected names. | G5 planned ABI negative vectors | Actual-byte inspection is needed by the trust chain; v26 names and versions differ. |
| `v26/w6/host/src/cli_support.rs` | retire | absent | — | none (retire only) | Spike W6 CLI support; not the G5 API. |
| `v26/w6/host/src/feature_evidence.rs` | consult | ledger only | — | none (consult only) | v26 host fixture/identity/manifest/feature reporting; V29 identity/manifest authority differs; reference only. |
| `v26/w6/host/src/identity.rs` | consult | ledger only | — | none (consult only) | v26 host fixture/identity/manifest/feature reporting; V29 identity/manifest authority differs; reference only. |
| `v26/w6/host/src/lib.rs` | retire | absent | — | none (retire only) | Spike host crate root with path-included W2 config; G5 uses its own extension crate root. |
| `v26/w6/host/src/manifest.rs` | consult | ledger only | — | none (consult only) | v26 host fixture/identity/manifest/feature reporting; V29 identity/manifest authority differs; reference only. |
| `v26/w6/host/src/runtime.rs` | port | `v29/wasm/pgagent_wasm/src/runtime.rs` | Fresh Store/Instance and zero-import invocation; V29 limits/fuel/trap taxonomy; remove v26 JSON report/CLI coupling and v26 expected-ABI identity. | G5 planned fresh-instance/ABI/trap gate | Only v26 host runtime source outside pgrx; the execution core is reusable after ABI/identity deltas. |
| `v26/w6/host/src/util.rs` | consult | ledger only | — | none (consult only) | Small duplicate utility; the W2 util is the port source; consult only. |
| `v26/w6/host/tests/w6_host_tests.rs` | consult | ledger only | — | none (consult only) | v26 spike CLI/root/test surface; not the G5 API. |
| `v26/w6/oracle/oracle.py` | consult | ledger only | — | none (consult only) | v26 W6 negative/corpus/oracle generator; G6 language/corpus material and reference only, not G5 production. |
| `v26/w6/registry.json` | consult | ledger only | — | none (consult only) | v26 W6 ABI/corpus contract for `pgagent:fiber@0.1.0`; old ABI/corpus is not V29 G5 authority. |
| `v26/w6/run_checks.py` | consult | ledger only | — | none (consult only) | v26 W6 gate driver; V29 G5 test driver is planned as a new file. |
| `v26/w6/schemas/evidence-case.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/expected-abi.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/handoff.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/identities.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/registry.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/runtime-manifest.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |
| `v26/w6/schemas/summary.schema.json` | consult | ledger only | — | none (consult only) | v26 evidence/ABI schema; V29 test/evidence schemas are new; shape reference only. |

### 1.2 What the totals mean

- **vendor 0:** nothing can be copied verbatim into G5. The zero does not mean "nothing is reusable"; it means every reusable file needs at least one of the Deltas column changes before it can be a V29 file.
- **port 14:** the executor/trust-chain/engine-config/ABI-surface core. These are the files where most of the v26 value sits, and also where the ledger/identity/schema/ABI rewrites in §6 live.
- **consult 107:** evidence harnesses, scratch probes, v26 contract drafts, language/corpus tooling and W6/W3 test fixtures. They are valuable as design intent, negative vectors and failure patterns, but their ABIs, schemas, namespaces and evidence formats are v26 spike formats. They must not enter the V29 production path.
- **retire 8:** files whose v26 identity (old ABI lock, old v0 contract, spike vendor config, test-only control/CLI/root) cannot become V29 authority.

## 2. Architecture question: pgrx extension or Python-loaded Rust crate?

**This is an OWNER DECISION. The recommendation below is not recorded as decided.** The two options are:

- **Option A (recommended):** G5 is an in-backend PostgreSQL 18.4 pgrx extension, deployed as an extension and invoked through SQL in the caller transaction.
- **Option B:** G5 is a vendored Rust `cdylib` loaded and driven from Python through `ctypes`, like the existing G3 native crate; no pgrx and no in-backend execution.

### 2.1 What v26/w2 assumes

- It is a pgrx PostgreSQL extension: `crate-type = ["cdylib"]` (`v26/w2/pgrx/Cargo.toml:7-8`), `pg_module_magic!` (`v26/w2/pgrx/src/lib.rs:22`) and an extension control file (`v26/w2/pgrx/w2_pgrx.control:1-4`).
- It exposes SQL functions with `#[pg_extern]`: `w2_execute_step` and `w2_known_reuse_control` (`v26/w2/pgrx/src/lib.rs:3185, 3723`). The W2 interface is explicitly an extension surface (`v26/w2/README.md:52-63`).
- It reads its trust-chain authority through SPI from its own `pgagent_wasm` tables: `artifact` (line 828), `artifact_approval` (865), `artifact_build` (893), `artifact_build_attestation` (926), and writes its own `pgagent_wasm.step_receipt` (2673 precheck, 2678 insert). The W2 README describes the SPI reads and caller-transaction receipt write (`v26/w2/pgrx/README.md:59, 89`).
- The entry point accepts caller-supplied `execution_id`, `attempt` and `step_label` (`v26/w2/pgrx/src/lib.rs:3186-3198`), and the host control deliberately reuses one Store/Instance (`v26/w2/pgrx/src/lib.rs:3710, 3723-3726`).
- Its runtime-manifest and engine fingerprint are explicitly non-production (`v26/w2/pgrx/runtime-manifest.json:3-4`, `v26/w2/pgrx/runtime_manifest.rs:40-54`).

### 2.2 What V29 currently deploys

- G2, G3 and G4 are Python packages under `v29/{cordis,exec,runtime}/**`; the main migration orchestrator is `v29/migrations.py` (design §10.4).
- G3's native layer is a Rust **`cdylib` + `rlib` loaded in-process by Python via `ctypes`** (`v29/exec/native/Cargo.toml:7-9`; `v29/exec/native.py:16-17, 114-118`). The G3 plan explicitly says: "Vendoring is source vendoring, not a Python translation and not a daemon. The native root is a Rust `cdylib` plus `rlib`, loaded in-process by `v29/exec/native.py` through `ctypes`. There is no PyO3, libpq, async runtime, serde, new database driver, or new registry dependency." (`docs/designs/v29-g3-v25-execution-backend-implementation-plan-2026-12-19.md:57`). G3 SQL runs through Python callbacks on the Python-held connection, not through pgrx/SPI.
- There is no pgrx extension anywhere in the current `v29/` package and no `v29/wasm/` tree. G4's own plan restates that v26's pgrx/wasm/host-mediated code "is not an Agent Run backend and must not enter G4" (`docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md:103`).

### 2.3 Recommendation (owner decision pending)

**Recommend Option A: an in-backend pgrx PostgreSQL extension.** The design's G5 hard gate requires a "real PostgreSQL 18.4 backend executor" and "backend survival after trap/ERROR/cancel" (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1013`), requires PG errors not to cross wasmtime/Rust frames and host errors to use subtransactions with `PG_TRY/PG_CATCH` (`:396`), and describes "库内" wasm compute sharing the composition transaction (`:920`, `:1042`, `:1125`, `:1160`). Option B's separate Python process cannot prove those in-backend facts: a PostgreSQL `pg_cancel_backend`/statement timeout is not an in-process interruption of a wasm loop running in Python, and Python exceptions are not `PG_TRY/PG_CATCH` longjmp boundaries. G7's later host-import path also needs the in-backend native layer (`:479`, `:1042`).

**Cost if Option A is chosen:**

- **Files:** the G5 create/modify set in design §13.4 (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1113`) plus the ported modules from §1: at minimum `control`, `Cargo.toml`, `Cargo.lock`, `src/lib.rs`, `sql/schema.sql`, `migrations.py`, `wit/fiber-core.wit`, and the ported runtime/ABI modules; this is a new extension package and a new G5 test/review set, not a Python module.
- **Build/deploy:** pgrx 0.19.1/cargo-pgrx 0.19.1, PostgreSQL 18.4 server/dev headers, wasmtime 44.0.0, catalog snapshot/extension install into each scratch PostgreSQL, and an offline locked build. The extension must be installed for the G5 test; a Python-only `uv run` path cannot load it.
- **Migration:** a new owner-decided migration version (see §3) and the unresolved 0006/approval-placement and candidate disposition decisions (OD-FB-03, OD-FB-04, OD-P5-5; `docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md:508-509`).
- **Risk:** pgrx/wasmtime version coupling; Rust panic/PG longjmp containment in the same backend; extension upgrade/ownership and per-scratch installation; a second deployment shape beside the Python-driven G2–G4 runtime; toolchain default is nightly 1.102.0 while v26 locks Rust 1.96.0, and the pinned wasm-tools is not on PATH (§4); no wasm32 target is installed (a G6 issue, not a G5 host prerequisite); G5 must rewrite the own-table/identity paths (§6).
- **What breaks:** G5 cannot reuse the G3 `ctypes` callback deployment shape; G3/G4 Python tests cannot simply import G5; the G5 extension must be built/installed before SQL functions exist; G7 must modify the G5 native extension for host imports; and the v26 `w2_pgrx` extension name/control, own-table SPI and caller-supplied identity cannot be carried over unchanged.

**Cost of the alternative (Option B) — for comparison, not recommended:** copying the G3 `cdylib`/`ctypes` shape would preserve the current deployment style and avoid pgrx, but the w2 entry points, SPI trust-chain reads, `#[pg_extern]` surface, receipt writes and same-backend error/cancel semantics would have to be rewritten into a Python callback protocol. It would make the design's in-backend `PG_TRY/PG_CATCH`, `pg_cancel_backend`, outer abort and "backend survives" claims unverifiable unless the design is explicitly revised. Under Option B, the pgrx-specific rows in §1 (notably `lib.rs`, `control`, `Cargo.toml`, `Cargo.lock`, `runtime_manifest.rs`) become much larger rewrites or retirements.

**Owner decision:** choose Option A or Option B, and record any resulting change to design §6.2/§13 G5. This document records the recommendation only.

## 3. Migration/version disposition

### 3.1 What is true on this tree

- Registered versions are 1, 2, 3, 4, 5, 7, 8 and 9 (`v29/migrations.py:164-172`). Version 6 is `0006_wasm`, `sparse=True, deferred=True, g1_required=False` (`:169`); it is an unmarked reserved hole and `G2_RESERVED_HOLE_VERSIONS = frozenset({6})` (`:176-181`). The G1 static checks explicitly reject creating `pgagent_wasm` or `v29/wasm` (`v29/migrations.py:1468-1476`).
- Version 10 is **not** registered. It is currently used as the unregistered "unknown version" probe in G1/G4 negative tests (`v29/tests/test_contracts.py:1495-1501, 1555`; recorded as D-G4-02 in `docs/reviews/v29-g4-deviation-ledger.md:18-31`).
- The 2026-12-18 strategy table says `6=wasm, 7=G2, 8=G3, 9=G4, 10=G5` (`docs/plans/v29-development-strategy-2026-12-18.md:83`). That is a strategy statement, not a registered catalog entry on this tree.

### 3.2 What G5 would need

G5's design owns `pgagent_wasm` catalog/artifact/approval/attestation/step receipt/query log objects (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:907`, and the 0006 candidate at `docs/designs/v29-g0/sql/0006_wasm.sql:12-226`). It therefore needs a **new version with an explicit `depends_on` edge**, not version 6:

- **Recommended disposition (pending owner):** add a future G5 version (the strategy's `10`) whose entry has an explicit `depends_on` edge to the V29 authorities its execution reads. The exact tuple is a G5/owner decision; at minimum it must cover the runtime projection, Cordis kernel, exec obligations and run/session authorities it consumes (versions 5, 7, 8 and 9 are the current candidates). It must not be a wildcard/prefix dependency and must not make version 6 a prerequisite. Like D-G4-02, registering 10 requires moving the current "unknown version 10" probes to an unregistered later version; that is a test/profile maintenance cost, not a reason to open 6.
- **Zero-DDL projection:** not sufficient as a default. G5's trust chain needs the `pgagent_wasm` artifact/build/approval/attestation/step-receipt surfaces; mapping all of them onto existing V29 tables would require an explicit design change and would create a different authority. It is only an owner option if the owner decides G5 owns no new schema and re-points those facts into existing V29 tables. That would also require revisiting design §10.1/§13.4 and the 0006 candidate; it cannot be done silently.
- **0006 candidate:** the signed candidate defines different names/shapes from v26 (`logical_artifact_id`, `build_id`, `step_execution_id`, `step_receipts`, `query_registrations`, `step_query_logs`; `docs/designs/v29-g0/sql/0006_wasm.sql:23, 58, 86, 112, 144, 181, 226`). Its approval placement/FK conflict and copy-on-write amendment are unresolved (`docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md:508-509`; `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md` OD-P4/OD-P5). G5 may use it as reference material, but it must not be opened or treated as already executed.

### 3.3 What must not happen

- Do not open, renumber, apply or silently amend **version 6**; do not change the existing version assignments in `v29/migrations.py`.
- Do not edit the frozen `v29/cordis/schema_v1.sql`, `v29/cordis/schema_v2.sql` or `v29/cordis/guarded_ddl_manifest.json`; they are not G5-owned surfaces.
- Do not create `v29/wasm/**` on this tree; do not create a G5 test, migration file or extension before the spikes are closed.
- Do not add a version 10 registration without moving the existing unknown-10 probes and without an explicit dependency edge; do not use D-G4-02's move as a reason to open version 6.
- Do not use a v26 SQL file as an executable V29 migration or load 0006 as-is (`docs/designs/v29-g0/sql/0006_wasm.sql:1-3`: "candidate / not owner-approved. NOT an executable G1 migration").

## 4. Toolchain gap

### 4.1 Measured current state (2026-12-21, read-only)

| Fact | Measured on this host | Notes |
|---|---|---|
| `rustup`, `rustc`, `cargo` on PATH | `command not found` | They exist at `$HOME/.cargo/bin/rustup`, `rustc` and `cargo`; `/opt/homebrew/bin` and `~/.cargo/bin` are not in the current PATH. |
| Installed Rust toolchains | `nightly-aarch64-apple-darwin` (active default), `nightly-2026-08-15-aarch64-apple-darwin`, `1.96.0-aarch64-apple-darwin`, `1.99.1-aarch64-apple-darwin` | The active default `rustc`/`cargo` are 1.102.0-nightly; v26 pins **1.96.0** (`v26/toolchain-lock.toml:49-60`). |
| Installed Rust targets | only `aarch64-apple-darwin` for `1.96.0` and for the default nightly | No `wasm32-*` target is installed. The toolchain-lock records the same host-only fact (`v26/toolchain-lock.toml:54-60`). |
| `cargo-pgrx` | `$HOME/.cargo/bin/cargo-pgrx` exists | Not run in this read-only investigation; `v26/toolchain-lock.toml:63-74` records 0.19.1. |
| `wasm-tools` | `/opt/homebrew/bin/wasm-tools` is a symlink to `wasm-tools 1.263.0`; `which wasm-tools` fails (`exit 1`) because `/opt/homebrew/bin` is not on PATH | This contradicts "no wasm-tools binary" if read as filesystem absence; it does **not** contradict "not on PATH". `v26/toolchain-lock.toml:38-47` also records wasm_tools 1.263.0 available. |
| `wasmtime` crate | pinned 44.0.0 in v26 Cargo/lock | Not built or fetched in this investigation; `v26/toolchain-lock.toml:77-99`. |
| PostgreSQL 18.4 | `v26/toolchain-lock.toml:14-36` records the sibling pgembed 18.4 install | Not re-run here; no psql/database command was used. |

**Discrepancy summary for the supplied measurements:** `fiber.wit` is 15 lines (not 17); the `wasm-tools` binary exists at `/opt/homebrew/bin/wasm-tools` (not on PATH), and v26's lock records it as available; `rustup`/`rustc`/`cargo` are also not on PATH but exist under `~/.cargo/bin`; `rustup` has four toolchains, not one, although only host targets are installed and there is still no `wasm32-*` target. All other supplied line/file counts verified above match. `v26/w3/injectors` has 47 tracked files (the supplied "~47" is correct).

### 4.2 What G5 must install or vendor

- **Pin and record:** Rust **1.96.0** (with cargo 1.96.0), cargo-pgrx **0.19.1**, pgrx **0.19.1**, wasmtime **44.0.0** and its locked crate graph, wasm-tools **1.263.0**, and PostgreSQL **18.4** server/dev headers. The v26 `toolchain-lock.toml` records facts only; it is **not** an install permission and is not a V29 lock.
- **Offline supply:** G5 must use a V29-owned lock and an offline vendor/lock policy for the pgrx/wasmtime crates. The v26 `vendor/` trees and `.cargo/config.toml` patch unit are spike reproducibility plumbing (`v26/w2/pgrx/Cargo.toml:36-53`) and must not be adopted as production supply-chain design.
- **wasm-tools:** G5 needs the pinned wasm-tools for WIT/component/ABI validation and vector production (design §6.1). The binary is present but not on PATH; a G5 command that relies on PATH resolution would fail. Record the absolute path and hash.
- **wasm32 target:** not required to build the G5 host executor, but required for the **G6** Rust guest (`wasm32-wasip2` per the tightening draft) and for any G6 Rust guest compile/reproducibility claim. It is absent today. G5 must not claim a Rust guest pipeline exists, and must not use the host target as a substitute (`docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` INV-W7).

### 4.3 Offline verification and behavior when a tool is absent

**Offline verification (commands not run here):** check `rustup run 1.96.0 rustc --version` and `cargo +1.96.0 --version`; `rustup target list --installed --toolchain 1.96.0`; resolve wasm-tools by its pinned absolute path, run `--version` and verify its hash; run `pg_config --version`; run `cargo metadata --offline --locked` (and the G5 build with `--locked --offline`); verify every lock/digest against the V29 lock, with no `cargo fetch`, installer or network. The v26 `z0/verify.py` methodology is reference only; no G5 gate ran.

**When a tool is absent, the executor must refuse, never degrade:**

- At the gate/build boundary: fail closed with an explicit `toolchain_missing`/not-run result; do not mark a G5 gate green and do not substitute a different wasm-tools, Rust, wasmtime, pgrx or PostgreSQL version.
- At G5 admission/trust-chain time: if the required pinned parser/validator or precomputed surface evidence is unavailable, reject before guest entry; write no complete step receipt and do not fall back to raw bytes, JSON sniffing, an unpinned host tool, or "best effort" validation.
- At G6: a missing wasm32 target refuses the Rust guest build; it must not fall back to the host target or claim Rust multilingual coverage.
- Do not run installs as part of an executor path.

## 5. Four-spike closure table

**No spike is closed by this table or by any v26 artifact.** All four remain `PENDING-SPIKE` (`docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md:105, 457-460`). The v26 artifacts are closure **material** only; an owner decision and the actual spike work are still required.

| Spike | v26 closure material (not closure proof) | Further work/review still needed | Precise owner question where no v26 artifact suffices | Status |
|---|---|---|---|---|
| `W1-ABI` | `v26/contracts/wit/fiber.wit` (zero-import world, but `pgagent:fiber@0.1.0`); W2 zero-import/host-import-negative probes and fresh Store/Instance tests (`v26/w2/components/w2-*.wat/.wit`, `v26/w2/pgrx/src/lib.rs`); W6 ABI-negative/corpus material (`v26/w6/abi/expected_abi.json`, `v26/w6/abi_negatives/`); W3 test-only host-boundary probe (`v26/w3/injectors/probes/w3-host-boundary.wit`). None contains resource ABI, host pre-injection/borrow/reentry, or a stateless `InstancePre` proof. | Run the W1 spike's S1–S6 questions (sync pipeline, host injection, borrow reentry, cross-language bindings, resource abuse, `InstancePre` statelessness) under the locked versions; review negative results; produce vectors/report. v26 only proves a zero-import bytes-in/bytes-out step and can at most supply patterns and negative cases. | Decide whether G5's core world remains the frozen zero-import `fiber-core@1.0.0` with resource/host ABI deferred to G7, whether to run the W1 resource/`InstancePre` spike at all, and whether shared `InstancePre` remains banned (OD-P3-1..4; the default is to continue the ban until proven). | **NOT CLOSED — PENDING-SPIKE** |
| `DIG-SECTION` | No v26 artifact computes `section_digests`. v26 has raw/source/descriptor digest concepts (`v26/contracts/schema/0001_pgagent_wasm_catalog.sql`), negative mutation manifests (`v26/w6/abi_negatives/artifacts/mutation-manifest.json`) and component-section inspection (`v26/w6/host/src/byte_inspect.rs`), but no versioned section-digest map. | Produce the section-digest profile and golden/tamper corpus; settle raw section bytes vs canonical re-encoding; lock parser/toolchain; run negative and recomputation checks; review report. v26 schema/discovery is reference only. | Choose the `section_digests` representation and exact four required keys, profile/domain/version, parser toolchain coordinate, and where the DIG-SECTION spike lives (OD-P4-1/OD-P4-3). No v26 artifact answers these. | **NOT CLOSED — PENDING-SPIKE** |
| `DIG-SURFACE` | No v26 artifact computes `surface_digest`. v26 has expected ABI and actual-byte surface inspection (`v26/w6/abi/expected_abi.json`, `v26/w6/host/src/byte_inspect.rs`, `v26/w6/host/src/abi.rs`) and ABI-negative cases, all for the old `pgagent:fiber@0.1.0`/result ABI; not a normalized V29 surface digest. | Build the resolved type/resource/function/export representation and its normalized digest; produce a tool-version matrix and non-recomputable negatives; define display-only vs digest input; review. | Choose the `surface_digest` normalized representation and its version guarantee (locked-version-only vs cross-version), whether `wasm-tools component wit` text is display-only, and the parser coordinate (OD-P4-2). No v26 artifact suffices. | **NOT CLOSED — PENDING-SPIKE** |
| `CBOR-GOLDEN` | `v26/contracts/envelope/golden-vectors-v0.json`, `v26/z2/profiles/cbor-profile-v1.md`, `v26/z2/vectors/m1-corpus.json`/`m2-corpus.json`, `v26/w2/pgrx/src/cbor.rs`, `v26/w2/harness/cbor_commitment.py`. These implement/fix the v26 `pgagent-envelope-cbor-v1` six-field fixture envelope, not V29's `v29-cbor-profile-v1`; v26's own contract says they are not production vectors (`v26/contracts/schema/logical-schemas-v2.md:320`). | Establish the independent `v29-cbor-profile-v1` G0 contract bytes and profile digest; build the integer/key-order/indefinite/duplicate/UTF-8/float/NaN/-0/tag/bignum/unknown-field positive/negative corpus; require host canonicalization before receipt/evidence digests; review and freeze via the G0 change flow. The v26 encoder/vectors may be source material after the freeze, not before. | Decide OD-FB-06: the G0 location of `v29-cbor-profile-v1` (independent G0 contract artifact vs other placement) and whether v26 CBOR semantics/vectors are an input or a redraft; do not freeze profile bytes from JSON or adopt v26 vectors as V29 gate answers (OD-FB-06/OD-5). | **NOT CLOSED — PENDING-SPIKE** |

The four spikes above (plus their owner decisions) remain the gate to implementation; none is marked closed here, and v26 evidence cannot substitute for the owner decision or the spike report.

## 6. What must be rewritten and why

### 6.1 Every `pgagent_wasm.` reference in `v26/w2/pgrx/src/lib.rs`

The file has exactly six such references. All six assume the v26 table layout/authority, not the V29 0006 candidate or the V29 ledger:

| line | what it reads/writes | V29 rewrite reason |
|---|---|---|
| `v26/w2/pgrx/src/lib.rs:828` | `pgagent_wasm.artifact` (`source_digest`, `source_blob`, `source_ref`, `descriptor`, `descriptor_digest`, `status`) | V29's 0006 candidate uses `logical_artifact_id` and different source/descriptor columns (`docs/designs/v29-g0/sql/0006_wasm.sql:23-57`); artifact identity must come from the V29 artifact authority, not from the v26 table. |
| `v26/w2/pgrx/src/lib.rs:865` | `pgagent_wasm.artifact_approval` (`approval_id`, `approved_by`, policy/builder fields) | Approval placement/policy authority and the approval/FK conflict are unresolved owner matters (OD-FB-04/OD-P5-5); G5 must bind to the V29 approval authority, not read its own approval table as final authority. |
| `v26/w2/pgrx/src/lib.rs:893` | `pgagent_wasm.artifact_build` (`cwasm_digest`, `cwasm_blob`, `cwasm_ref`, `build_status`) | V29 uses `build_id` and the V29 build coordinates/fingerprint (`docs/designs/v29-g0/sql/0006_wasm.sql:58-111`); v26's engine fingerprint is spike-local, not production canonical. |
| `v26/w2/pgrx/src/lib.rs:926` | `pgagent_wasm.artifact_build_attestation` (`attestation_id`, `artifact_approval_id`, `builder_identity`, `created_at`) | The attestation chain must use V29 attestation/build/approval identities and not create a second builder-identity authority; v26's names and builder binding are not V29 authority. |
| `v26/w2/pgrx/src/lib.rs:2673` | `SELECT 1 FROM pgagent_wasm.step_receipt WHERE execution_id = ... AND attempt = ...` | V29's 0006 candidate has `step_receipts`, host-generated `step_execution_id`, `build_id`, `logical_artifact_id` (`docs/designs/v29-g0/sql/0006_wasm.sql:181-224`); `execution_id/attempt` is the wrong identity shape. |
| `v26/w2/pgrx/src/lib.rs:2678` | `INSERT INTO pgagent_wasm.step_receipt (... execution_id, attempt ...)` | Same schema/identity mismatch; the V29 receipt must be written in the V29 authority/ledger transaction with the V29 receipt columns, never as a complete receipt for an admission failure, and must not replace the G3/G4 effect/run/attempt mapping. |

### 6.2 Identity taken from its own tables/caller instead of the V29 ledger

- **Caller-supplied execution identity:** `w2_execute_step` takes `execution_id`, `attempt` and `step_label` as arguments (`v26/w2/pgrx/src/lib.rs:3186-3198`), and `execute_step_impl` constructs `CallIdentity` from them (`:2755-2764`). V29 design §4.2 says the wasm `step_execution_id` is host-generated, and §4.3 maps Cordis `effect_id`, V25 `external_execution_id` and wasm `step_execution_id` through an adapter (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:169, 174-176`). G5 must generate/bind `step_execution_id` from the V29 run/effect/attempt and G3 permit path, not trust caller text.
- **CallIdentity is not a V29 identity:** `CallIdentity` fields hold only `execution_id`, `attempt`, `step_label`, `artifact_digest`, backend pid/start token (`v26/w2/pgrx/src/lib.rs:126-147`); it has no principal, session, run, effect, or Cordis generation. The V29 identity primitives derive a Request identity from `principal`, `request_key` and payload (`v29/contracts/identity.py:14-35`), and G4 owns the session/run binding.
- **Caller context is database-session identity, not the V29 principal:** `caller_context` reads `current_user`, `current_role`, `backend_start` and `query` from `pg_stat_activity` (`v26/w2/pgrx/src/lib.rs:265-289`). That is a scratch DB session fact, not the verified V29 principal/request identity; G5 must not treat it as authority.
- **Own-table identity:** the four trust-chain reads at lines 828/865/893/926 and the receipt reads/writes at 2673/2678 (above) take artifact/approval/build/attestation/receipt identity from v26's own tables. V29's authorities are the 0006 candidate plus the V29 ledger/adapters; the wasm step must explicitly map to them, not create a parallel identity store.
- **Synthetic control identity:** `known_reuse_impl` hardcodes UUID zero/attempt 0/step label `known-reuse-control` (`v26/w2/pgrx/src/lib.rs:3214-3218`), and `w2_known_reuse_control` exposes it (`:3723-3726`). This is test-only and deliberately contradicts design §6.2's fresh Store/Instance; it must not enter G5's production path.
- **Spike profile/constants are identity-bearing:** `SPIKE_ABI_VERSION = "w2-pgagent-fiber-step-v1"` and `OUTPUT_COMMITMENT_CONTRACT = "pgagent-output-commitment-cbor-v1"` (`v26/w2/pgrx/src/lib.rs:24, 27`) must be replaced by the frozen `fiber-core@1.0.0` ABI and the G0-frozen `v29-cbor-profile-v1`; neither the v26 ABI string nor the v26 CBOR contract may be silently retained.
- **Runtime manifest is non-production identity:** v26's manifest says `non_production: true`, `label = "spike-local-runtime-fingerprint-not-production-canonical"` and `production_canonical_fingerprint_status = "missing"` (`v26/w2/pgrx/runtime-manifest.json:3-4`), and `runtime_manifest.rs:40-54` rejects anything else. G5 must use a V29 production coordinate manifest; a spike engine fingerprint cannot be receipt/approval identity.

### 6.3 v26 assumptions that conflict with frozen V29 surfaces

- **Version 6 / migration assignment:** v26's schema assumes its own `pgagent_wasm` objects can be installed by the wasm step; V29 keeps version 6 deferred/reserved (`v29/migrations.py:169, 176-181`) and no `v29/wasm` tree exists. G5 must not open 6, must not edit the existing version assignments, and must not create `v29/wasm` during this pre-investigation.
- **Frozen Cordis surfaces:** v26's own-table receipt/approval design cannot be fixed by editing `v29/cordis/schema_v1.sql`, `v29/cordis/schema_v2.sql` or `v29/cordis/guarded_ddl_manifest.json`; they are not G5-owned. The approval placement/FK contradictions in the 0006 candidate are owner decisions (OD-FB-04/OD-P5-5; baseline lines 508-509), not edits G5 may make.
- **0006 candidate schema vs v26 schema:** V29's candidate `pgagent_wasm.artifact` has `logical_artifact_id` (`docs/designs/v29-g0/sql/0006_wasm.sql:23`), `artifact_build` uses `build_id`/`compiler_options_digest` (`:58`), `artifact_approval` is at `:86`, `artifact_build_attestation` at `:112`, `step_receipts` at `:181`, `query_registrations` at `:144` and `step_query_logs` at `:226`. v26 uses `artifact_digest`, `artifact_build` with different columns, `step_receipt` singular, and `step_receipt_query_log` (`v26/contracts/schema/0001_pgagent_wasm_catalog.sql:8, 38, 145, 223`; `0002` adds the output contract column at `v26/contracts/schema/0002_pgagent_wasm_catalog.sql:146-225`). The v26 SQL is **not** the V29 0006 candidate; it cannot be loaded as the V29 schema.
- **WIT/ABI:** v26's package is `pgagent:fiber@0.1.0` (`v26/contracts/wit/fiber.wit:1`); design §6.1 freezes `pgagent:fiber-core@1.0.0` and G7 separately opens `fiber-host@1.1.0` (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:360-390`). The v26 zero-import world cannot silently receive host imports; the W6 expected ABI (`v26/w6/abi/expected_abi.json`) and W3 test-only `trigger-error` import (`v26/w3/injectors/probes/w3-host-boundary.wit:6`) are not G5 authority.
- **CBOR/profile:** v26's `pgagent-output-commitment-cbor-v1` (`v26/w2/pgrx/src/lib.rs:27`) and `pgagent-envelope-cbor-v1` implementation (`v26/w2/pgrx/src/cbor.rs:44-60`) are not the G0-frozen V29 profile. Design §5.2/§6.1 require the independent deterministic-CBOR profile bytes to be frozen at G0 and forbid inferring CBOR from JSON before that freeze (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:227, 387`). The v26 golden vectors are six-field fixture evidence, not production vectors (`v26/contracts/schema/logical-schemas-v2.md:320`).
- **Freshness:** `w2_known_reuse_control` deliberately reuses a Store/Instance (`v26/w2/pgrx/src/lib.rs:3710, 3723-3726`; documented at `v26/w2/README.md:81-89`). Design §6.2 requires a fresh Store/Instance for every step and every attempt (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:391-396`); the control must be removed from the production path, not ported.
- **W3 scratch assumptions:** W3's `w3_spike.artifact_registry`, test-only `trigger-error` import (`v26/w3/INTERFACE-FROZEN.md:8-25`), `w3_debug_take_events` / `w3_debug_internal_state` exports (`v26/w3/pgrx/src/lib.rs:951-1024`) and `w3_spike` SQL surface (`v26/w3/harness/sql_surface.py:10-25`) are test-only and must not become G5 production namespace, imports or public SQL.
- **W6 old ABI/corpus:** W6's expected ABI/corpus/vectors are for `pgagent:fiber@0.1.0` and the old result ABI (`v26/w6/README.md:28-33`, `v26/w6/abi/expected_abi.json`), not V29's `fiber-core@1.0.0`; design §13.2 says the old vectors are only semantic reference and cannot be V29 gate vectors (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1042`).
- **Deployment shape:** the w2 `pgrx` extension/control and own-table SPI shape (`v26/w2/pgrx/Cargo.toml:7-8`, `v26/w2/pgrx/w2_pgrx.control:1-4`, `v26/w2/pgrx/src/lib.rs:828-926`) conflicts with the current V29 Python-driven `cdylib` shape (§2.2) unless the owner selects Option A; whichever option is selected, the v26 shape cannot be adopted silently.

### 6.4 Rewrite order (planning only; not started)

1. **Identity/ledger seam:** replace caller-supplied `execution_id`/`attempt`/`step_label` and own-table authority with the V29 host-generated `step_execution_id` + Cordis effect/run/attempt + G3 permit mapping; decide the receipt writer and `step_receipts` schema.
2. **Schema/authority:** settle the new G5 version and the 0006 candidate/approval-placement disposition; port only to the chosen V29 schema, not the v26 `step_receipt` table.
3. **ABI/CBOR:** close W1-ABI and CBOR-GOLDEN (with owner decisions) before porting `fiber.wit`, `cbor.rs`/`lib.rs` ABI and profile constants; do not infer CBOR from JSON.
4. **Runtime:** port `runtime_config.rs`, `runtime_manifest.rs`, `runtime.rs`/`byte_inspect.rs`/`abi.rs` after the engine/ABI coordinates are V29-owned; add fresh Store/Instance, fuel/memory/table limits, epoch/cancel coarse behavior and ensure no spike `w2_known_reuse_control` path.
5. **Deployment:** choose Option A or B in §2, then build the extension/crate, toolchain lock and offline verification in §4.

### 6.5 Owner decisions raised (all pending)

1. **Architecture (A-G5-ARCH):** choose Option A (in-backend pgrx extension) or Option B (Python-driven `cdylib`); if B, record the resulting design revision to §6.2/§13 G5.
2. **Migration (A-G5-MIG):** choose a new version (strategy's 10) with an explicit `depends_on` edge versus a zero-DDL projection; settle 0006 candidate disposition, copy-on-write vs in-place (OD-FB-03), and approval placement/FK (OD-FB-04/OD-P5-5).
3. **W1-ABI (A-G5-W1):** keep G5's core world at zero-import `fiber-core@1.0.0` with resource/host ABI deferred to G7, or run the W1 resource/`InstancePre` spike; decide whether `InstancePre` remains banned (OD-P3-1..4).
4. **DIG-SECTION (A-G5-SECTION):** choose raw section bytes vs canonical re-encoding, the exact four keys/profile domain/parser coordinate, and the spike location (OD-P4-1/OD-P4-3).
5. **DIG-SURFACE (A-G5-SURFACE):** choose the normalized resolved-surface representation, version-stability promise and parser coordinate (OD-P4-2).
6. **CBOR-GOLDEN (A-G5-CBOR):** choose the G0 location of `v29-cbor-profile-v1` and whether v26 CBOR semantics/vectors are input or redraft (OD-FB-06/OD-5).
7. **Toolchain (A-G5-TOOLCHAIN):** accept the pinned Rust 1.96.0 / wasm-tools 1.263.0 / PostgreSQL 18.4 / pgrx 0.19.1 / wasmtime 44.0.0 coordinates and the offline policy; separately decide whether to prepare the missing wasm32 target for G6.

None of these decisions is made in this document. The four spikes remain open; closing them is a separate owner decision after actual spike evidence.
