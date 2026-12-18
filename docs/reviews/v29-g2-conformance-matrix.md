# V29 G2 Conformance Matrix

Status: **G2 is not closed.** This matrix currently records only **Stage 0 (registry unfreeze)**, the prerequisite that lets the G2 gate start at all. Every G2 gate row in §4 is `not_run`, and no row here awards vector credit.

## 1. Scope and authority

| item | value |
|---|---|
| Stage | G2 Stage 0 — sparse migration registry unfreeze |
| Date | 2026-12-18 |
| Strategy authority | `docs/plans/v29-development-strategy-2026-12-18.md` §3.3 |
| Blocking findings closed | `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4 F1, F2, F3, F6 (partially), F7 (partially), F8 |
| Blocking findings still open | F4, F5, F9, F10, F11, F12, F13, F14, F15 (amended, see deviation D-G2-04), F16 |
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

- Stage 0 is **not** a G2 gate pass, not a G2 receipt, and not vector execution. `vectors_pass` stays `0` for every Stage-0 row.
- The Stage-0 version 7 step creates no Cordis tables, functions or grants. No lifecycle, pin, inverse, event, scanner or reentrancy behaviour is implemented or claimed.
- `accept --profile g2` emits no receipt artifact. Receipt/coverage evidence remains G1-only until a G2 receipt schema is designed (deviation D-G2-02).
- Passing S0 rows does not close the open F-findings listed in §1.

## 4. G2 gate rows still to cover

| criterion (source) | row status |
|---|---|
| install / scope / fiber / episode / contribution command API on version 7 (`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5.1) | not_run |
| pin / coeffect semantics and forged pin-digest rejection (§5.4) | not_run |
| inverse / compensation and teardown ordering (§5.5) | not_run |
| event modes, `seq DESC` roster and unknown-listener termination bound (§5.6) | not_run |
| run lifecycle and debt ledger (§5.7 / §5.8) | not_run |
| keyset scanner and upgrade/dispose switch driver (ported from `v24/cordis/dp6/driver.py`) | not_run |
| concurrency: no write path bypasses the single writer; replay/conflict semantics | not_run |
| G2 conformance of the four `CordisCommandPort` / `CordisQueryPort` / `CordisDriverPort` / `CordisSessionCommandPort` protocols | not_run |

## 4a. G2 slice B1 — preflight / identity / authorization layer

| item | value |
|---|---|
| landed | `v29/cordis/schema_v2.sql` step `0007_cordis_kernel` now creates **14 real functions** (ported from `v24/cordis/sql/40_advance.sql`): `principal_id`, `canonical_json`, `effect_id_for`, `error_v1`, `exact_keys`, `json_uuid`, `json_int`, `json_text`, `json_hex64`, `json_array_valid`, `json_uuid_set`, `role_family`, `role_allowed`, `valid_body` |
| admission | `v29/cordis/guarded_ddl_manifest.json` binds the exact step bytes plus the name/signature inventory; `_validate_g2_guarded_step` admits only a byte-identical payload whose function set equals the manifest |
| fail-closed inventory | `_validate_g2_function_inventory` asserts the live `v29_cordis`+`v29_exec` function set equals the frozen G1 baseline plus exactly the manifest-declared functions, each owned by `v29_cordis_executor` with the documented `search_path` |
| ported semantics | `error_v1` keeps the 24-code closed set verbatim; `effect_id_for` keeps `sha256(principal:kind:request_key)[:32]::uuid`; `role_allowed` keeps the one-grant / no-superuser / class×kind×action allowlist |
| adaptations | A1: `role_family()` checks the fixed `v29_cordis_executor` owner instead of a per-install family. A2: admin/service/operator map onto `v29_loader_admin` / `v29_runtime` / `v29_operator`. Both are recorded in the step's header comment |
| live evidence | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass` |
| G1 regression | `migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…` unchanged |
| not yet landed | `advance()` itself, command seeds, claim/settlement, events, triggers, ACL grants (slices B2–B5) |

## 4b. G2 slice B2 — the `advance` entry point

| item | value |
|---|---|
| landed | `v29_cordis.advance(p_effect_id uuid, p_request bytea) RETURNS bytea`, ported from `v24/cordis/sql/40_advance.sql:1484–1690`; step 7 now declares **17 functions** |
| canonical JSON | new `v29_cordis.canonical_text(jsonb)` sorts object keys by **UTF-8 bytes**, because `jsonb::text` sorts by length first and does not match `v29.contracts.envelope.canonical_json_bytes`; `canonical_json` and the new `respond(jsonb) → bytea` build on it |
| protocol coverage | request size ceiling, UTF-8/JSON parse, **canonical round-trip byte equality**, class closed set, claim-token shape, `unknown` body exclusions, command body closed keys, base64 `canonical_bytes` re-derivation, lease range, advisory lock, first `role_allowed` check, `effect_id_for` binding, `(principal, request_key)` replay/conflict, reserved key pairing, per-kind preflights, `continuation_state`, closure/lock/closure-drift, claim versus settlement dispatch |
| replay | returns the **re-encoded canonical bytes** of the stored `response_envelope` (the column is `jsonb`, so byte equality is defined on the canonical form) |
| deferred to B3/B4 | `command_seed`, `command_closure`, `discover_closure`, `lock_closure`, `continuation_state`, `settlement_seed`, `interpret_command`, `interpret_settlement`, `validate_and_apply_delta`, `barrier_ready`, `claim_contract`, `claim_execution`, `install_preflight`, `reconcile_preflight`, `dispose_preflight`, `reconcile_payload_valid`. `advance` is created but any command or claim that reaches them will fail at runtime until B3/B4 land |
| live evidence | `v29/tests/test_cordis_advance.py` (18 cases): `invalid_args` surface, canonical-parity proof (Python encoder accepted by the SQL serializer), `unauthorized` for a session with no authorization group, `error_v1` unknown-code rejection |
| G1 regression | unchanged (`migration_accept=pass_green`, `vectors_pass=5`, `execution_sha256=f931811e…`) |

## 4c. G2 slice B3 — the ported v24 kernel

| item | value |
|---|---|
| landed | step `0007_cordis_kernel` now creates **174 functions** (6,362-line SQL file); live scratch inventory is **190 `v29_cordis` functions** (16 G1 baseline + 174 declared) and 208 across `v29_cordis`+`v29_exec` |
| port method | `tools/port_v24_cordis.py` (table-aware rewriter) + `tools/compose_schema_v2.py` (deterministic compose + manifest regeneration). Hand-porting was rejected: the reachable closure is 150 functions / 5,495 lines |
| rewrite rules | schema rename; `<alias>.id` → `<alias>.<pk>` with per-function alias maps; `%ROWTYPE` variables treated as aliases; explicit PK/column rename tables; `NEW.`/`OLD.` handling for the six single-table trigger guards; topological ordering; unresolved references are reported, never guessed |
| body validation | the step sets `check_function_bodies = off` because ported helpers reference each other in cycles that `LANGUAGE sql` would reject at creation time |
| admission | the guarded manifest now binds 174 function signatures plus the exact step digest; `_validate_g2_function_inventory` still fails closed on any undeclared function |
| live evidence | `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass`; 14/14 aggregate gates exit 0; G1 `execution_sha256=f931811e…` unchanged |
| known gap (B4 scope, measured) | The kernel compiles and installs, but the **write vocabulary is still v24**. Concretely: (a) `install_payload_valid` enforces the v24 exact key set, so the Q7 `artifact_kind` extension is not applied; (b) there are **16 `INSERT` sites** whose column lists and `item->>'…'` JSON keys still use v24 names (`installs(id,…)`, `fibers(owner_id,…)`, `requests(principal_id,…)`, `effects(parent_id,…)`, `events(seq,…)`); (c) tables that gained NOT NULL columns in v29 (`installs.manifest_digest`, `contracts_digest`, `logical_artifact_id`, `artifact_kind`) have no producer yet. The first `command_install` therefore fails closed instead of committing |
| B4 plan | 1) teach the rewriter the `INSERT INTO <table>(…)` column list and the matching `item->>'col'` keys; 2) hand-write the v29 adaptation for `installs` (compute the three digests and require `artifact_kind`) in a dedicated adaptations block that the compose step appends after the generated ports; 3) live smoke with a `v29_loader_admin`-only login asserting `disposition=committed` |

## 5. Next authoritative action

G2 Stage 1 was re-scoped after EGM review: G2 is a **port of the validated `v24_cordis.advance` kernel**, not a new command API.

| item | value |
|---|---|
| authority | `docs/designs/v29-g2-advance-port.md` (draft rev 1) |
| withdrawn | the 28-method contract (`v29-cordis-command-contract.md`) — EGM rounds 3–6 found 28 → 36 → 21 → 15 blockers; almost all were artifacts of decomposing a single-writer state machine into a method API |
| v24 kernel facts | `advance(p_effect_id, p_outcome)` is the only SECURITY DEFINER writer; 172 private helpers across `40_advance`(32), `41_lifecycle`(58), `42_teardown`(29), `43_loop`(27), `44_events`(18), `30_triggers`(8); 40 serial gates |
| frozen surface to port | 5 request classes, 3 command kinds, 5 reconcile actions, 24 error codes, 6 dispositions, 1-group-membership role matrix |
| G2 deliverable | `schema_v2.sql` step `0007_cordis_kernel` (advance + helpers + triggers + ACL), `v29/cordis/advance.py`, 40 ported gates, envelope negative suite |
| not G2 | `43_loop` (G4), `host_io`/V25 execution (G3), wasm (G5) |
| DDL landing | manifest-bound single-transaction guarded seam, unchanged from the G1 rule |

No real `schema_v2.sql` DDL may land until the port spec is reviewed. Stage-0's `COMMENT ON SCHEMA` scaffold remains the only content of step `0007_cordis_kernel`.