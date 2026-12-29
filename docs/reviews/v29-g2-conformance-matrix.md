# V29 G2 Conformance Matrix

Status: **G2 is not closed.** The 2026-12-25 closure confirmation at HEAD `97b562a` is recorded in `docs/reviews/v29-g2-closure-confirmation-2026-12-25.md`: base acceptance passes, but G2-Core and integrated closure remain incomplete. This matrix records **Stage 0 (registry unfreeze)** and the ported-kernel slices **B1–B7** — B1–B4 in §4a–§4d, B5 (pin/inverse/event/debt/concurrency) in §4e, B6 (operator authority surface) in §4f, B7 (migration receipt/coverage) in §4f.1. The normative §4 coverage rows are unchanged: **2 `pass`, 2 `partial`, 11 `not_run`, 7 non-claims `not_applicable`**; the six §4e.1 parks remain visible, and no row here awards vector credit without its gate.

## 1. Scope and authority

| item | value |
|---|---|
| Stage | G2 Stage 0 — sparse migration registry unfreeze, plus slice evidence for B1–B4 |
| Date | 2026-12-18 |
| Strategy authority | `docs/plans/v29-development-strategy-2026-12-18.md` §3.3 |
| Stage-0 blocking findings closed | `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4 F1, F2, F3, F6 (partially), F7 (partially), F8 |
| Blocking findings still open | F4, F5, F9, F10, F11, F12, F13, F14, F15 (amended, see deviation D-G2-04), F16; B4 also leaves the slice-specific deviations D-G2-10 through D-G2-19 open |
| Gate verdict | **not a G2 gate pass** |

## 2. Stage 0 rows

All commands were run from the repository root with `.venv/bin/python` (the `uv run --frozen` form is equivalent and is what the README documents). Full log: `v29/.scratch/s1-stage0-2026-12-18/aggregate.log` (private, untracked).

| id | check | command | result |
|---|---|---|---|
| S0-01 | `g1` profile registers exactly `1,2,3,4,5`; `g2` registers `1,2,3,4,5,7`; `7` is declared by `v29.cordis.migrations` with `schema_v2.sql` and `depends_on=(1,2,3,4,5)` | `python v29/tests/test_g2_registry.py` | pass |
| S0-02 | version 6 stays a reserved hole: absent from `g2` steps, absent from version 7's dependency edge, catalog keeps `sparse=true` / `deferred=true` | `python v29/tests/test_g2_registry.py` | pass |
| S0-03 | negative: `g2` profile registering version 6 is rejected (`reserved-hole versions must not be registered [6]`); `g2` profile without version 7 is rejected | `python v29/tests/test_g2_registry.py` | pass |
| S0-04 | topological application order is `(1,2,3,4,5,7)` and resumes at `7` once `1..5` are committed | `python v29/tests/test_g2_registry.py` | pass |
| S0-05 | Stage-0 version 7 step creates **no** catalog objects (`_object_names` groups all empty) and is admitted by the post-G1 guarded-DDL policy | `python v29/tests/test_g2_registry.py` | pass |
| S0-06 | live apply on scratch PostgreSQL 18.4: `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass`; replay is idempotent; cleanup proof complete | `python -m v29.migrations accept --profile g2` | pass |
| S0-07 | every G1 catalog invariant still holds for the `1..5` prefix while the live ledger carries six rows (inventory scoped to `1..5`, ledger expectation scoped to `1..5,7`) | `python -m v29.migrations accept --profile g2` | pass |
| S0-08 | G2 ledger additions: exactly one marker per required version, no reserved-hole marker, version 7 name and digest match the executable step, dependencies marked | `python -m v29.migrations accept --profile g2` | pass |
| S0-09 | G1 regression: full §11 aggregate plus the pre-existing independent gates all exit `0`; `migration_accept=pass_green vectors_pass=5` | `bash /tmp/v29_s1_aggregate.sh` equivalent, 13 commands | pass |
| S0-10 | G1 evidence is byte-identical to the pre-change baseline: `test_g1_vector_runner.py` prints `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`, the same value recorded on 2026-12-18 before the change | `python v29/tests/test_g1_vector_runner.py` | pass |

### 2.1 Aggregate command results

| command | exit |
|---|---|
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 |
| `python -m v29.cli doctor` | 0 |
| `python v29/tests/test_contracts.py` | 0 (`migration_accept=pass_green`, `vectors_pass=5`) |
| `python v29/tests/test_seam.py` | 0 (296 cases) |
| `python v29/tests/test_session.py` | 0 (66 cases) |
| `python v29/tests/test_session.py --profile g1-r` | 0 (44 cases) |
| `python v29/tests/test_v25_port_conformance.py` | 0 (124 cases) |
| `python v29/tests/test_evidence_store.py` | 0 (53 cases) |
| `python v29/tests/test_artifact_paths.py` | 0 (52 cases) |
| `python v29/tests/test_g1_vector_runner.py` | 0 (37 cases, `vectors_pass=5`) |
| `python -m v29.migrations accept` | 0 (`pass_green`, `vectors_pass=5`) |
| `python -m v29.migrations accept --profile g2` | 0 (`g2_accept=pass`) |
| `python v29/tests/test_g2_registry.py` | 0 (32 cases) |

## 3. Explicit non-claims

These rows are evidence boundaries rather than executable criteria. They are the complete machine-readable §3 non-claim set; prose elsewhere in the matrix is explanatory evidence metadata.

| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |
|---|---|---|---|---|---|---|
| G2-NC-01 | 3 | Stage 0 is not a G2 gate pass, receipt, or vector execution | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-02 | 3 | The Stage-0 empty step-7 baseline is historical and not lifecycle proof | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-03 | 3 | B4 establishes only the ownerless root install slice and its replay behavior | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-04 | 3 | B4 does not establish the unexercised install, lifecycle, pin, inverse, event, concurrency, scanner, protocol, or receipt surface | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-05 | 3 | A successful advance write does not inventory away direct table-write bypass risk | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-06 | 3 | A domain command receipt is not a migration acceptance receipt | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |
| G2-NC-07 | 3 | Passing Stage-0 or slice rows does not close the open foundation findings | authoritative matrix §3 non-claim | not_applicable | [] | not_applicable |

Historical detail behind these rows: Stage 0 was not vector execution; its empty step-7 baseline is only historical. B4's ownerless root install did not generalize to owner/reuse/child installs, lifecycle, pins, inverse, events, concurrency, scanner, protocol, or receipt conformance. A successful `advance` write does not inventory away direct table-write bypass risk, and a domain command receipt is not a migration acceptance receipt. The pre-B7 statement that `accept --profile g2` emitted no receipt is historical only; §4f.1 records the current B7 evidence without making Stage 0 or B4 retroactively broader.

## 4. G2 gate rows still to cover

The machine-readable rows below are the complete normative §4 criterion set. Their declared results are conservative evidence boundaries: accepted gates do not upgrade unrelated or explicitly bounded residual rows.

| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |
|---|---|---|---|---|---|---|
| G2-COMMAND-API | 4 | install, scope, fiber, episode, and contribution command API on version 7 | design §5.1 plus the bounded root-install slice | partial | ["kernel", "install"] | partial |
| G2-PIN-COEFFECT | 4 | pin and coeffect edge cases not covered by the accepted pin gate or current G3s scoped pin evidence remain unproven | design §5.4 and the B5/G3s pin evidence boundary | none | [] | not_run |
| G2-INVERSE-TEARDOWN | 4 | inverse, compensation, and teardown ordering | design §5.5 and the accepted inverse gate | all | ["inverse"] | pass |
| G2-EVENT-MODES | 4 | event-mode rows not exercised by the accepted event gate or current G4 barrier boundary remain unproven | design §5.6 and the B5/G4 event evidence boundary | none | [] | not_run |
| G2-LIFECYCLE-DEBT | 4 | run lifecycle, dispose, and debt-ledger behavior beyond the bounded exercised slice | design §5.7 and §5.8 | partial | ["kernel", "debt"] | partial |
| G2-SCANNER-DRIVER | 4 | keyset scanner and upgrade/dispose switch driver | v24/cordis/dp6/driver.py port target | none | [] | not_run |
| G2-CONCURRENCY-BYPASS | 4 | write-path bypass exclusion beyond the exercised single-writer, role-ACL and runtime-static slices | single-writer concurrency plus D-G2-16/GC-08 evidence boundary | none | [] | not_run |
| G2-RECEIPT-COVERAGE | 4 | G2 migration receipt and matrix-derived coverage conformance for deviation D-G2-02 | deviation D-G2-02 | receipt | ["kernel", "install", "pin", "inverse", "events", "debt", "concurrency", "operator"] | pass |
| G2-PORT-PROTOCOLS | 4 | conformance of the four Cordis command, query, driver, and session-command port protocols | Cordis port protocol boundary | none | [] | not_run |

The pre-B7 prose status table is superseded by the marked rows above, but its boundaries are preserved: episode and contribution writes remain outside the ownerless root-install evidence; pin/event residuals are not upgraded merely because bounded gates exist; concurrency bypass and direct-write exclusion remain separate from single-connection replay/conflict evidence.

### 4.0 Coverage re-adjudication against current G3/G4 evidence (2026-12-22)

The row-by-row audit is recorded in `docs/reviews/v29-g2-coverage-reaudit-2026-12-22.md`. It changes the evidence assessment, not the normative row results: the current G2 receipt contract binds only the eight G2 gates, so downstream G3s/G3/G4 evidence is not silently inserted into `evidence_gates`. In particular, the old `G4 authority is absent` reasons for successor readiness/creation are stale; G4 now has scoped barrier/successor evidence. Those rows, the debt-producer park and the remaining not-run rows keep their conservative declared results until the cross-gate evidence is bound through an explicit G2 coverage-contract change or new G2 gates.

## 4a. G2 slice B1 — preflight / identity / authorization layer

| item | value |
|---|---|
| landed | at B1, `v29/cordis/schema_v2.sql` step `0007_cordis_kernel` created **14 real functions** (ported from `v24/cordis/sql/40_advance.sql`): `principal_id`, `canonical_json`, `effect_id_for`, `error_v1`, `exact_keys`, `json_uuid`, `json_int`, `json_text`, `json_hex64`, `json_array_valid`, `json_uuid_set`, `role_family`, `role_allowed`, `valid_body` |
| admission | `v29/cordis/guarded_ddl_manifest.json` binds the exact step bytes plus the name/signature inventory; `_validate_g2_guarded_step` admits only a byte-identical payload whose function set equals the manifest |
| fail-closed inventory | `_validate_g2_function_inventory` asserts the live `v29_cordis`+`v29_exec` function set equals the frozen G1 baseline plus exactly the manifest-declared functions, each owned by `v29_cordis_executor` with the documented `search_path` |
| ported semantics | `error_v1` keeps the 24-code closed set verbatim; `effect_id_for` keeps `sha256(principal:kind:request_key)[:32]::uuid`; `role_allowed` keeps the one-grant / no-superuser / class×kind×action allowlist |
| adaptations | A1: `role_family()` checks the fixed `v29_cordis_executor` owner instead of a per-install family. A2: admin/service/operator map onto `v29_loader_admin` / `v29_runtime` / `v29_operator`. Both are recorded in the step's header comment |
| live evidence | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass` |
| G1 regression | `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…` unchanged |
| not yet landed at B1 | `advance()` itself, command seeds, claim/settlement, events, triggers, ACL grants (slices B2–B5) |

## 4b. G2 slice B2 — the `advance` entry point

| item | value |
|---|---|
| landed | at B2, `v29_cordis.advance(p_effect_id uuid, p_request bytea) RETURNS bytea` was ported from `v24/cordis/sql/40_advance.sql:1484–1690`; step 7 then declared **17 functions** |
| canonical JSON | new `v29_cordis.canonical_text(jsonb)` sorts object keys by **UTF-8 bytes**, because `jsonb::text` sorts by length first and does not match `v29.contracts.envelope.canonical_json_bytes`; `canonical_json` and the new `respond(jsonb) → bytea` build on it |
| protocol coverage | request size ceiling, UTF-8/JSON parse, **canonical round-trip byte equality**, class closed set, claim-token shape, `unknown` body exclusions, command body closed keys, base64 `canonical_bytes` re-derivation, lease range, advisory lock, first `role_allowed` check, `effect_id_for` binding, `(principal, request_key)` replay/conflict, reserved key pairing, per-kind preflights, `continuation_state`, closure/lock/closure-drift, claim versus settlement dispatch |
| replay | at B2, returned the **re-encoded canonical bytes** of the stored `response_envelope` (the column is `jsonb`, so byte equality is defined on the canonical form). B4 narrowly amends this for an identical committed `command_install`: the returned bytes keep the stored response fields but project `disposition` to `replay`; see §4d and D-G2-10 |
| deferred to B3/B4 at B2 | `command_seed`, `command_closure`, `discover_closure`, `lock_closure`, `continuation_state`, `settlement_seed`, `interpret_command`, `interpret_settlement`, `validate_and_apply_delta`, `barrier_ready`, `claim_contract`, `claim_execution`, `install_preflight`, `reconcile_preflight`, `dispose_preflight`, `reconcile_payload_valid`. At the B2 baseline, `advance` was created but any command or claim that reached those missing helpers would fail at runtime; B3/B4 later landed them, while §4d proves only the root-install path |
| live evidence | `v29/tests/test_cordis_advance.py` (18 cases): `invalid_args` surface, canonical-parity proof (Python encoder accepted by the SQL serializer), `unauthorized` for a session with no authorization group, `error_v1` unknown-code rejection |
| G1 regression | unchanged (`migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…`) |

## 4c. G2 slice B3 — the ported v24 kernel

| item | value |
|---|---|
| landed | historical B3 measurement: step `0007_cordis_kernel` created **174 functions** (6,362-line SQL file); live scratch inventory was **190 `v29_cordis` functions** (16 G1 baseline + 174 declared) and 208 across `v29_cordis`+`v29_exec` |
| port method at B3 | `tools/port_v24_cordis.py` (table-aware rewriter) + `tools/compose_schema_v2.py` (deterministic compose + manifest regeneration). Hand-porting was rejected: the reachable closure is 150 functions / 5,495 lines |
| rewrite rules | schema rename; `<alias>.id` → `<alias>.<pk>` with per-function alias maps; `%ROWTYPE` variables treated as aliases; explicit PK/column rename tables; `NEW.`/`OLD.` handling for the six single-table trigger guards; topological ordering; unresolved references are reported, never guessed |
| body validation | the step sets `check_function_bodies = off` because ported helpers reference each other in cycles that `LANGUAGE sql` would reject at creation time |
| admission | the guarded manifest now binds 174 function signatures plus the exact step digest; `_validate_g2_function_inventory` still fails closed on any undeclared function |
| live evidence at B3 | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass`; 14/14 aggregate gates exit 0; G1 `execution_sha256=f931811e…` unchanged |
| known gap at the B3 baseline | The B3 kernel compiled and installed, but the **write vocabulary was still v24**. Concretely: (a) `install_payload_valid` enforced the v24 exact key set, so the Q7 `artifact_kind` extension was not applied; (b) there were **16 `INSERT` sites** whose column lists and `item->>'…'` JSON keys still used v24 names (`installs(id,…)`, `fibers(owner_id,…)`, `requests(principal_id,…)`, `effects(parent_id,…)`, `events(seq,…)`); (c) tables that gained NOT NULL columns in v29 (`installs.manifest_digest`, `contracts_digest`, `logical_artifact_id`, `artifact_kind`) had no producer yet. At that baseline the first `command_install` failed closed instead of committing. This is superseded **only for the tested B4 root-install slice** by §4d; unexercised lifecycle paths are not thereby proven |
| B4 outcome | The mechanical rewrite, semantic adaptations, real loader-admin login and commit/replay oracle landed in accepted revision `5029dd911ead60ffa18ea5bb8c14e59fcc85c648`; see §4d. The remaining write-vocabulary and producer debt is recorded in D-G2-11 through D-G2-14 and D-G2-18 |

## 4d. G2 slice B4 — root `command_install` commit and replay

Evidence provenance: this section records the orchestrator-captured bundle `prompt-exports/b4-evidence-2026-12-18.txt` from the main checkout at accepted revision `5029dd911ead60ffa18ea5bb8c14e59fcc85c648` (`v29: B4.2 commit the first root install through the ported cordis kernel`). Pair D did **not** rerun the gates. Before recording them, the bundle's factual claims were checked against the tracked sources in this checkout.

### 4d.1 Artifact and inventory identity

| item | verified value |
|---|---|
| accepted revision | `5029dd911ead60ffa18ea5bb8c14e59fcc85c648` |
| generation inputs | `v29/cordis/schema_v2_base.sql` (17 base functions), `tools/cordis_v2_ports.txt` (157 selected v24 functions), `v24/cordis/sql/*.sql`, and `v29/cordis/schema_v2_adaptations.sql` (12 exact replacements), composed by `tools/port_v24_cordis.py` + `tools/compose_schema_v2.py` |
| step digest | `step_sha256=5856be1a7cd10bd473331c1381e99aabfcd3d24d434809d459c78ede300e05db` |
| whole generated SQL digest | `schema_v2_sha256=059864c5f0b5ec4686f9cfdaab20fdb314261ef40ba6f5909a2714b90f516438` (distinct from the step digest) |
| step interior size | `buffer_lines=6595` |
| manifest binding | `v29/cordis/guarded_ddl_manifest.json` declares exactly 174 function entries and `function_count=174` |
| live step-7 inventory in the gate | `rows=174`, no duplicate names, all owned by `v29_cordis_executor`, all pinned to `search_path=pg_catalog,v29_cordis,pg_temp` |
| writer/ACL shape | `security_definer=1`, and the sole SECURITY DEFINER function is `v29_cordis.advance`; `public_execute=0`; `v29_loader_admin` has exactly one step-7 EXECUTE grant, on `advance(uuid,bytea)`; private helpers executable by the login: 0 |
| runtime | PostgreSQL `server_version_num=180004`; applied versions `1,2,3,4,5,7`; version 6 remains the reserved hole |

The adaptation source carries exactly these 12 replacement definitions: `role_family`, `advance`, `install_payload_valid`, `install_preflight`, `install_delta`, `validate_delta`, `validate_install_domain`, `target_refs`, `lock_closure`, `delta_write_closure_ok`, `validate_and_apply_delta`, and `assert_delta_applied`. The final `role_family` accepts the measured fixed-role shape (`NOLOGIN`, unprivileged, memberless group roles with `rolinherit=true`); `role_allowed` retains the LOGIN+INHERIT, exactly-one-membership policy. The adaptation source documents the single loader-admin grant, and the composer emits it once.

### 4d.2 Commands represented by the evidence bundle

The evidence was captured by the orchestrator from the main checkout; command spellings are repository-root-relative. The fifteen aggregate commands are the rows explicitly marked `exit=0` in the bundle; the composer check is additional and its JSON report is the successful `--check` output.

| command | exit | captured result |
|---|---:|---|
| `python tools/compose_schema_v2.py --check` | 0 | `mode=check`, `base_functions=17`, `generated_functions=157`, `functions=174`, `buffer_lines=6595`, the two digests in §4d.1 |
| `python v29/tests/test_g2_registry.py` | 0 | aggregate line `g2_registry exit=0` |
| `python v29/tests/test_cordis_advance.py` | 0 | aggregate line `g2_advance exit=0` |
| `python v29/tests/test_cordis_install.py` | 0 | `[passed] v29 g2 root command_install commit/replay; cases=185; vectors_pass=0` |
| `python -m v29.migrations accept --profile g2` | 0 | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=2026-12-18T07:23:33Z` |
| `python v29/tests/test_g1_vector_runner.py` | 0 | `[passed] v29 g1 vector runner checks; cases=37; vectors_pass=5; execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978` |
| `python -m v29.migrations accept` | 0 | `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | aggregate line `validate_g0 exit=0` |
| `python -m v29.cli doctor` | 0 | aggregate line `doctor exit=0` |
| `python v29/tests/test_contracts.py` | 0 | aggregate line `contracts exit=0` |
| `python v29/tests/test_seam.py` | 0 | aggregate line `seam exit=0` |
| `python v29/tests/test_session.py` | 0 | aggregate line `session_g1 exit=0` |
| `python v29/tests/test_session.py --profile g1-r` | 0 | aggregate line `session_g1r exit=0` |
| `python v29/tests/test_v25_port_conformance.py` | 0 | aggregate line `v25_port exit=0` |
| `python v29/tests/test_evidence_store.py` | 0 | aggregate line `evidence_store exit=0` |
| `python v29/tests/test_artifact_paths.py` | 0 | aggregate line `artifact_paths exit=0` |

The bundle ends with `ALL DONE`; its aggregate claim is exactly **15/15 commands exit 0**, not any broader vector or receipt claim. Static and hygiene lines in the same bundle are `policy=pass stubs=34 dollar_quotes=34 step5_tables=4 step6_buffers=0 forbidden_steps=5` and `hygiene=pass path_steps=5 digest_steps=5 secret_documents=5 single_loader_hits=1 vectors_pass=0`. The bundle does not contain a separate composer `--write` pass or a `git diff --check` result, so those plan-step items are not claimed as orchestrator evidence here.

### 4d.3 Login, fixture and authorization surface

| item | verified result |
|---|---|
| fixed roles | five fixed roles present; evidence reports `rolinherit` true for `v29_cordis_executor`, `v29_loader_admin`, `v29_operator`, `v29_readonly`, and `v29_runtime` |
| authorization probes | `role_family=v29`, `role_allowed=true`, loader schema USAGE true, loader `advance` EXECUTE true, login schema USAGE true, login `advance` EXECUTE true, `private_helpers_executable=0` |
| real login | scratch-only `v29c_33f9555f73a54223a589`; `session_user` is that login; exactly one membership, `v29_loader_admin`; `pg_has_role=true` |
| derived identities | principal `1791b60e-7ba0-eee8-d559-7ca21044488b`; effect `e3afffe9-0a0c-cc9f-31df-cbaf24bdf471` for the root request key |
| root payload shape | exactly 12 keys: `install_id`, `fiber_id`, `scope`, `owner`, `identity`, `version`, `manifest`, `artifact_digest`, `artifact_kind`, `contracts`, `policy_ref`, `overlay` |
| root fixture values | `scope.mode=root`, `owner=null`, `artifact_kind=process_invoke`, minimal v24 root manifest `{"requires":[],"provides":[],"priority":0,"check":{}}`, `contracts={}`, `policy_ref=null`, `overlay={}` |
| frozen payload digests | canonical payload SHA-256 `f3f8c4eb78d88a87ac3a91acc23c60f4a517fdacf0f676084e1520bfbdd79fa8`; logical artifact id `287bee96f80c6e8b1b9ac310d34da24cb7905205937f20f532dd90a7d4a4feb4` |
| validator state | `install_payload_valid_current=true` for the frozen Q7 fixture |

### 4d.4 Committed root-install slice

The successful real commit through `v29_cordis.advance` produced `disposition=committed` for one canonical root `command_install`. The gate verifies these properties by independent SQL readback:

- Q7 projection: on a fresh install declaration, `artifact_kind` is required, must be `wasm_component` or `process_invoke`, and is carried from payload to delta to `installs.artifact_kind`.
- Required v29 install fields: `manifest_digest`, `contracts_digest`, `logical_artifact_id` and `artifact_kind` match independently recomputed frozen values; `artifact_bytes_digest` equals the payload `artifact_digest`; `build_id`, `approval_id` and `attestation_id` remain NULL; state is `installed`.
- Domain rows: exactly one root scope (`parent_scope_id=NULL`), one install and one ownerless fiber (`want_on=false`, `control_seq=0`, no current episode) exist; episodes, runs, contributions and pins remain count zero.
- Effect rows: exactly one `command_install` effect exists, with the deterministic effect id, `status=succeeded`, the login as `request_actor`, independently recomputed input/outcome digests, no lease/claim owner, and `emitted=[]`; no successor effect was fabricated.
- Event ordering: exactly one `install_created` event exists with the command effect id, install entity id, expected payload, valid payload digest, `entity_seq=1` and `global_seq=1`; the singleton allocator advanced exactly once to `next_global_seq=2`.
- Receipt: exactly one `requests` row stores the principal text, request key, `verb=command_install`, canonical payload bytes, lowercase hex digest, effect id, committed response envelope and `request_state=committed`.

Negative and transaction behaviour verified by the same 185-case gate:

- Missing, null or unknown `artifact_kind` returns `invalid_args` without mutation.
- Non-neutral `policy_ref` or non-empty `overlay` returns `invalid_args` before mutation; this restriction is open deviation D-G2-11, not proof of policy/overlay persistence semantics.
- A wrong effect id returns `effect_id_conflict` without mutation.
- A valid install observed as committed inside a transaction and then rolled back leaves no domain, effect, event or request rows and leaves allocator state unchanged.
- Replaying identical bytes and effect id returns canonical bytes equal to the original committed response except `disposition=replay`; committing that replay leaves the persisted snapshot unchanged. The stored receipt still contains the original committed response (D-G2-10).
- Changing the payload while retaining request key and effect id returns `request_conflict` and leaves the persisted snapshot unchanged.
- A second populated-closure install using the existing root scope is rejected with `invalid_args` / `reason=unique_root` and leaves the snapshot unchanged.
- Snapshot comparison covers `counts`, `effects`, `event_allocator`, `events`, `fibers`, `installs`, `requests` and `scopes`.

### 4d.5 Regeneration, deferrals and G1 invariance

- The successful composer `--check` report proves that the in-memory deterministic render matched both tracked outputs byte-for-byte at the captured revision. Pair D did not perform an additional `--write`/clean-tree regeneration pass, so this section does not claim one beyond the orchestrator's captured check evidence.
- The composer reports the exact classified semantic deferrals `contributions.prev_contribution_id=true`, `installs.policy_ref=true` and `installs.overlay=true` for the mechanical writer. Those are open v29 semantic gaps, not silently dropped fields; see D-G2-11 and D-G2-12.
- The step contains exactly one `SET LOCAL check_function_bodies = off;` because ported helpers reference one another cyclically; the composer ordering note names the cycle among `command_closure`, `command_seed`, `ensure_branch`, `interpret_command` and `interpret_reconcile`. This is open deviation D-G2-17.
- G1 remains byte-identical in evidence: `migration_accept=pass_green`, `vectors_pass=5`, and `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.
- Harness/receipt compatibility: scratch sockets use the short `/tmp/v29s-<12 hex>` shape (with the implementation's `/var/tmp` fallback); `socket_removed` is checked during cleanup but stripped from the frozen G1 receipt shape. This is open deviation D-G2-19.
- Profile validation boundary: the G1 ACL check ignores later-gate functions named in the guarded manifest while the G2 inventory fails closed on undeclared functions; this is not a complete step-7 authorization audit. This is open deviation D-G2-16.
- B4 vector credit remains `vectors_pass=0`; its 185 assertions are gate cases, not G1/G2 vectors.

Slice-specific ledger references: D-G2-10 through D-G2-19, with D-G2-02 still open for migration acceptance receipts.

> **G2 is not closed.** B4 establishes one committed root installation, its V29 projections and its replay behavior through the existing single writer. It does not establish complete lifecycle, execution, concurrency or G2 receipt conformance. `vectors_pass=0` for B4.

**D-G2-17 addendum (2026-12-24):** the historical §4d.5 body-checking exemption above is superseded by the append-only closure in `v29-g2-deviation-ledger.md` §9. The composer now rejects body-checking overrides, the generated chain applies under PostgreSQL's default checking, and the only residual dependency SCC is the real PL/pgSQL pair `ensure_branch` / `reconcile_branch`. This addendum does not change the normative coverage partition or claim validation of the three dynamic-SQL deferrals.

## 4e. G2 slice B5 — pin / inverse / event / debt / concurrency

Five B5.4 gates, each importing the frozen shared fixture `v29/tests/cordis_b5_fixture.py` and
driving the real `v29_cordis.advance` path with a login whose only membership is
`v29_loader_admin` or `v29_runtime`.

| gate | file | cases | what it proves |
|---|---|---|---|
| B5.4-C concurrency | `v29/tests/test_cordis_concurrency.py` | 493 | two connections cannot both commit the same transition; the loser gets a deterministic zero-write refusal; effect idempotency; allocator lock ordering; cursor never passes an uncommitted low value |
| B5.4-I inverse | `v29/tests/test_cordis_inverse.py` | 405 | strict `seq DESC` inverse application exactly once per published contribution, 32+1 boundary, duplicate-request receipts, pin/child barrier |
| B5.4-P pin | `v29/tests/test_cordis_pin.py` | 82 | activation-pin freeze with recomputed canonical digests, withdrawn-provider refusal, frozen-teardown ordering, **all five forgery axes rejected zero-write**, continuation replay idempotency |
| B5.4-E events | `v29/tests/test_cordis_events.py` | 1162 | five dispatch modes, host settlement, waterfall acc chaining, `unknown` as a terminal child that is never a success, frozen listener snapshots, `global_seq` allocation order == lock order == commit order |
| B5.4-D debt | `v29/tests/test_cordis_debt.py` | 136 | `dispatch`/`execution`/`inverse` open-debt projections, replay idempotence, rollback atomicity, no forged resolution/evidence, §5.7 blocking matrix, dispose blocked by an unresolved unknown inverse, and the operator resolution paths |

Kernel gate `v29/tests/test_cordis_b5_kernel.py` runs **96 cases** after the K-1/K-2/K-3 repairs,
including `dispose_blocked unresolved_inverse=blocked_unknown ... zero_write=true` and
`tamper_rejected ... code=receipt_conflict reason=pin_drift zero_write=true`.

### 4e.1 Explicit parks inside the debt gate

| row_id | section | criterion | source | coverage_rule | evidence_gates | declared_result |
|---|---|---|---|---|---|---|
| G2-PARK-SUCCESSOR-READY | 4e.1 | successor_ready_matrix has scoped G4 barrier evidence but is not yet bound into G2 coverage | G4 terminal barrier; cross-gate binding pending | none | [] | not_run |
| G2-PARK-SUCCESSOR-CREATION | 4e.1 | successor_creation_matrix has scoped G4 terminal-steer evidence but is not yet bound into G2 coverage | G4 terminal barrier; cross-gate binding pending | none | [] | not_run |
| G2-PARK-DELIVERY-COMPLETION | 4e.1 | delivery_completion_matrix remains parked because delivery declaration authority is absent | authoritative matrix §4e.1 park; G8 delivery owner | none | [] | not_run |
| G2-PARK-DEBT-MATRIX | 4e.1 | cleanup, compensation, settlement, and delivery debt matrices remain parked because the complete Cordis producer matrix is absent | authoritative matrix §4e.1 park; G3/G4 scoped inputs | none | [] | not_run |
| G2-PARK-EXTERNAL-INVERSE | 4e.1 | external_inverse_link remains parked because trusted effect-observation attempt-receipt binding is absent | authoritative matrix §4e.1 park; G2/G3 joint interface | none | [] | not_run |
| G2-PARK-FRESH-INSTALL | 4e.1 | execution_fresh_install_admission remains parked because chat_tool policy is rejected by preflight | authoritative matrix §4e.1 park; G2 admission/G4 integration | none | [] | not_run |

`test_cordis_debt.py` still prints the original `[park]` reasons as historical gate output. The
2026-12-22 re-adjudication above supersedes their interpretation: successor readiness/creation now
have scoped G4 evidence but lack G2 coverage binding; delivery declaration remains absent; the
debt matrix lacks a complete Cordis producer set despite G3/G4 scoped inputs; external inverse
linkage still lacks the trusted attempt-receipt binding; and fresh `chat_tool` admission remains
rejected by the B5 preflight. None of these rows is a pass or a silently skipped case.

## 4f. G2 slice B6 — operator authority surface

`v29_cordis.debt_resolve(bytea)` is the one frozen G0 entrypoint with **no v24 counterpart**: v24
had no operator commands, so debts were written inline by the single writer. It is implemented in
`v29/cordis/schema_v2_adaptations.sql` and admitted through the composer's frozen stub-replacement
channel (`FROZEN_STUB_CONTRACTS`, exact per-statement ACL allowlist).

| gate | file | cases | what it proves |
|---|---|---|---|
| B6.A operator | `v29/tests/test_cordis_operator.py` | 23 | the entrypoint exists with the frozen signature/owner/search_path, PUBLIC revoked, `v29_operator` granted, runtime-only logins refused; a valid resolution commits once, an identical retry replays with an unchanged history row and the original `resolution_id`, a new reference against a resolved debt returns `already_terminal`, and an uncommitted resolution leaves no trace |
| B6.A debt integration | `v29/tests/test_cordis_debt.py` (`_case_operator_resolution`) | included above | `open → accepted_unknown`, `accepted_unknown → resolved`, `reconciling → resolved`, replay versus conflict, rollback atomicity, authorization negatives |

An Oracle review of this slice found and fixed one P0 (the resolved-retry replay ordering) and two
P1s (the generic function-GRANT pattern in the DDL delta channel; the missing frozen signature
contract for replaced stubs).


### 4f.1 G2 slice B7 — migration receipt and matrix-derived coverage

B7 integrates the committed `v29-g2-receipt-v1` / `v29-g2-coverage-v1` evidence contract into the sole `accept --profile g2` path. The runner executes the eight frozen gates serially with a scrubbed child environment, no retry, finite timeouts, and the single-terminal-`[passed]` classifier unchanged. Raw gate output is not copied into either artifact.

| item | value |
|---|---|
| stage acceptance command | `uv run --frozen python v29/tests/test_g2_accept.py && uv run --frozen python -m v29.migrations accept --profile g2` |
| wiring/storage test | `[passed] v29 g2 accept evidence; cases=60 missing_pg_no_write=pass mode_0600=pass` |
| accept status | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=2026-12-19T06:56:20Z` |
| evidence status | `g2_evidence=pass run_id=0a57992d-4605-4af8-8fff-7a385a6301ea gates=8 cases=2585 receipt_digest=d0dc941e438bbc2c2632ae9454d05b10e8d45b60e4c5a61f41a8b02845472b50 coverage_digest=ed5c5ce98d2ea1cf384278a30d0a95fe4c233feaad4afbb2718f73deb87d3f68 matrix_row_set_digest=8c9f600cf3fbaadc12bd2c30feaa5da56a2d9b7103f177b33ae7192e8ab34350` |
| private artifacts | `v29/.scratch/receipts/0a57992d-4605-4af8-8fff-7a385a6301ea-receipt.json` and `v29/.scratch/receipts/0a57992d-4605-4af8-8fff-7a385a6301ea-coverage.json`; mode `0600`, parent `0700`, untracked/ignored, re-read and revalidated after write |
| observed gate cases | kernel 96, install 188, pin 82, inverse 405, events 1162, debt 136, concurrency 493, operator 23; total 2585 |
| live identity | 208 function inventory rows; 628 effective ACL inventory rows; version `180004`; applied `1,2,3,4,5,7`; hole 6 unmarked; replay idempotent |
| cleanup contract | `pg_ctl_returncode=0`, postmaster pid absent, root removed, socket removed, destroyed; digest revalidated |
| coverage partition | 2 `pass`, 2 `partial`, 11 `not_run`, 7 `not_applicable`; coverage verdict `incomplete` |
| matrix binding | only the marked §3/§4/§4e.1 row set is digested (`8c9f600cf3fbaadc12bd2c30feaa5da56a2d9b7103f177b33ae7192e8ab34350`); this evidence prose and §5 are deliberately outside that digest to avoid a digest cycle |

The `pass_green` receipt proves migration acceptance and B7 evidence generation only. It does not close unrelated G2 criteria, and **G2 is not closed**.

## 5. Authoritative port context and remaining action

G2 Stage 1 was re-scoped after EGM review: G2 is a **port of the validated `v24_cordis.advance` kernel**, not a new command API.

| item | value |
|---|---|
| authority | `docs/designs/v29-g2-advance-port.md` (draft rev 1) |
| withdrawn | the 28-method contract (`v29-cordis-command-contract.md`) — EGM rounds 3–6 found 28 → 36 → 21 → 15 blockers; almost all were artifacts of decomposing a single-writer state machine into a method API |
| v24 kernel facts | `advance(p_effect_id uuid, p_request bytea)` is the only SECURITY DEFINER writer; 172 private helpers across `40_advance`(32), `41_lifecycle`(58), `42_teardown`(29), `43_loop`(27), `44_events`(18), `30_triggers`(8); 40 serial gates |
| frozen surface to port | 5 request classes, 3 command kinds, 5 reconcile actions, 24 error codes, 6 dispositions, 1-group-membership role matrix |
| G2 deliverable | `schema_v2.sql` step `0007_cordis_kernel` (advance + helpers + triggers + ACL), `v29/cordis/advance.py`, 40 ported gates, envelope negative suite |
| not G2 | `43_loop` (G4), `host_io`/V25 execution (G3), wasm (G5) |
| DDL landing | manifest-bound single-transaction guarded seam, unchanged from the G1 rule |

The pre-port caution above is historical, not current state. Real reviewed DDL has now landed: as of B4, step `0007_cordis_kernel` is a manifest-bound 174-function port rather than Stage-0's comment-only scaffold. B7 has closed only the migration receipt/coverage contract recorded in §4f.1. The next conformance work is the unclosed post-B4 surface: owner/reuse/child installs, contribution/pin/run projections, lifecycle and debt behaviour, pin and event residuals, concurrency/write-bypass proof, scanner/driver behaviour, and the four Cordis port protocols. The marked coverage rows remain 2 `pass`, 2 `partial`, 11 `not_run`, and 7 non-claim `not_applicable`; all six §4e.1 parks remain visible. **G2 is not closed.** B4's root-install evidence must not be generalized beyond §4d.

## 6. M9 cross-coverage v2 addendum (2026-12-25, non-normative appendix)

This appendix does not alter any marked §3/§4/§4e.1 row or the normative row-set digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`. The original base coverage remains `2 pass / 2 partial / 11 not_run / 7 not_applicable` with verdict `incomplete`.

The independent v2 derivation at committed implementation HEAD `c00581a3ac85077cd737e399dda4d7d023f59dfe` assessed **9/9 Core required rows closed** and **integrated incomplete**, with partition `9 pass / 2 partial / 4 not_run / 7 not_applicable`. Its run ID is `5769843d-db20-49fa-a42f-5bcc3cdcf952`; document digest is `439a65eefa5f8c244f5a39020b3b29a6f2cc3b5e184078cbd6bc775d3e5cb3f1`. The base pair is run `58d20303-6d86-48a0-9c7a-f70735b6b6b1`, receipt `8defc1b5d0ced6d5d3de5873fe1428db30b3b97017397a10a00f04909961b430`, coverage `8e971ca492df5531e1043043fa20290d3772cba473b4adb3a10dd048a0f7320d`.

Scope v2 digest `b360070a05ffe93a3e736ac6eace6f5a4d6f60f876f9ac2f1685e6676a0e0e4b` preserves v1 claims and explicitly replaces only the full production Driver claim with four Core-v2 subclaims. The two successor parks remain `partial`; delivery completion, the outstanding producer debt matrix, external inverse, and fresh install remain `not_run`. M8's uncommitted red files are excluded from source binding and execution. Full public-safe evidence is in `docs/reviews/v29-g2-closure-result-v2-2026-12-25.md`; raw evidence stays private and ignored.


## 7. M8-R successor-ready addendum (non-normative appendix)

This appendix records scoped M8-R evidence for `G2-PARK-SUCCESSOR-READY` only. It is
non-normative: it changes no marked §2/§3/§4/§4e.1 row, no row result, and not the row-set
digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`. The six §4e.1
parks remain visible and their declared results are unchanged; `G2-PARK-SUCCESSOR-READY`
is NOT promoted to `pass` here and integrated G2 remains incomplete.

Measured at worktree HEAD `7be919d9183cae066bb1eb67a0158b01eebf6c3a` (production baseline
`2a794e1`) against plan `docs/plans/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md` and
contract `docs/designs/v29-g2-successor-ready-v1.md`. Full write-up:
`docs/reviews/v29-g2-closure-m8-r.md`.

| M8-R scope item | measured result |
|---|---|
| `test_g2_successor_ready.py` (static) | `[passed] g2-successor-ready; live=no; lanes=0; cleanup=not_applicable` |
| `test_g2_successor_ready.py --live` | 32 unique `[lane]` in exact R01–R32 order (first `ready.delivery.open`, last `debt_barrier.barrier_before_resolve`); `[passed] g2-successor-ready; live=yes; lanes=32; cleanup=pass`; 2 clusters (`g4r-upgrade`, `g4r-fresh`) created and destroyed, all cleanup proofs true; no 39/M8-C marker |
| R01–R28 matrix | 21 B (`blocked_unknown`, exact `[debt_id]`, 5 stages, 0 ready) + 7 P (committed ready, 6 stages, frozen `debt_ids` incl resolved) + mixed-debt subtest |
| R29–R32 competition | real two-participant lock-wait edges on `v29_cordis.runs` / `v29_cordis.debts`; S0→S1→S2 via independent read-only observer; R31/R32 precondition provenance `production_dispute_after_r29` (preferred path diagnosed unreachable; contract fallback, no fixture) |
| migration 13 / `g4r` | `0013_runtime_successor_ready` step digest `0e967bf28170900d699f3af3c6c08a452964fd54ad60ae906f3f9e720812e3e7`; `schema_v2_ready.sql` sha256 `837ad0a098bf40b63a8ff795935aaf6b637e3690de01eedccc141a34196d430b`; `guarded_ready_manifest.json` sha256 `2e32a8b3634081e1f80ad0d8a816e415c7c763379e2b0d3e49bc6841255d896a` |
| accept `--profile g2` | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass`; `g2_evidence=pass run_id=0a784694-05a2-4337-85d3-e4da9cee90fe gates=8 cases=2585`; eight gates 96/188/82/405/1162/136/493/23, base 2/2/11/7 |
| protective regressions | evidence 405, accept 60, cross-coverage 344, cross-coverage v2 73/62, registry 48, port rewriter 11, contracts 399, role audit 4565, M2 command 610/266, M2 driver 128/74, settlement 130, terminal barrier 9/43, lifecycle recovery 50/43785, core matrices 6345/4976; G3 regression 26 gates / 1318 cases, 19 aggregate commands; composer 175 functions |

Two narrow addenda (recorded in closure §0 and §0.1): (A) `g2-core-matrices-v2.json`
`source_pins["v29/migrations.py"]` updated to reflect R1's legitimate edit; (B) fv2 harness
unknown-version probe derived dynamically from `max(MIGRATION_CATALOG)+1` instead of the
registered version 8.

Boundaries: M8-C 7 cells (`dual_steer.*`, `steer_order.*`) and the four deferred parks
(`G2-PARK-DELIVERY-COMPLETION`, `G2-PARK-DEBT-MATRIX`, `G2-PARK-EXTERNAL-INVERSE`,
`G2-PARK-FRESH-INSTALL`) remain `not_run`/deferred; no `session_steer` change; no 39-lane
rerun; M9 is NOT recomputed (historical 22 rows, v1/v2 scope, `9/2/4/7`, binding-set
`819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03`, manifest
`a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791` unchanged; a separate
M9 successor binding revision is required).

## 8. M9 final-r16 successor binding（2026-12-29，non-normative appendix）

本附录不修改 marked §3/§4/§4e.1 行、declared results 或 row-set digest
`d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`；§6–§7 的历史结果保持原范围。

正式主候选 final-r16 R+C run `3cfb931b-4a2c-46dc-a292-aefd2c34fef3`：base run
`0a1c2e0e-0ed6-4097-8c09-58ff4cbbdddd`，base `2/2/11/7`，assessed **`11/0/4/7`**，
Core `closed`，Integrated **`incomplete`**。R-only run `ca9da695-66ee-417f-b134-ae3dfd2e639d`
assessed **`10/1/4/7`**，唯一 partial 是 `G2-PARK-SUCCESSOR-CREATION`。final-r14 仅保留为
predecessor 历史。两个 successor 行
分别由 `g4r` 的 32 和 7 个 typed lanes 提供 35 与 10 条 evidence refs；四个 deferred park
仍为 `not_run`，七个 non-claim 仍为 `not_applicable`，不声称 `15/0/0/7`。

| 坐标 | R+C | R-only |
|---|---|---|
| result document digest | `eaf3b998244b365a8a2a9119d4d8235eb2aa1beb33e584553fb69f417e50938f` | `f06ce480d6b4ab6d453827213b1d61a33e9d0a749bee9a186bb21f26c2509a52` |
| raw result SHA-256 | `c1d795124ce7806d209edc119c3daa187373a441aed7f9fb80b854747a0e294c` | `81cb6bc19c15b788afa20a4563f7ce1eff367ff70d77e859f50f92bbf09ac6d2` |
| scope manifest | `2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4` | 同左 |
| source-bindings manifest | `3eed04c3fab030b397ca9b2cdecc05fefd3423b39a3e735e4aa8e9eb65ecf66a` | 同左 |
| binding-set digest | `53f813a161471871638370fb6df5b25fadd4951a6c9f5e9754d65ad3958342af` | 同左 |
| gate count | 18 | 17 |

正式命令为 `PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --successor` 与
`--successor --r-only`，均 exit 0；successor pure 为 209 cases，v2 pure 为 73 cases。
M8-R 两 cluster、M8-C 一 cluster 均 cleanup=pass，所有 live gate 的 cleanup predicate 未放宽。
完整公开证据见 `docs/reviews/v29-g2-closure-result-v3-2026-12-29.md`，raw private result
保留在 ignored scratch。同步 G7、完整 G7、G7-X、G5H HM 与 H1–H4 均不由此派生通过。

final-r16 明确 supersede `v29/README.md` Pre-G7 段的 final-r6 坐标，该段仅作
predecessor 历史；README 保留旧坐标是因为它是 final-r16 的绑定输入，不得为修文案再改。
`candidate.diff_sha256` 是 advisory/unverified 自记录，不作为当前 working diff 的强制校验；
final-r16 为 pre-commit binding，提交后需按新 HEAD 重新绑定。
