# v26 W3 cross-lane frozen spike interfaces

Status: frozen by the coordinator at Orchestrate start, 2026-12-05. This file is a coordination artifact only. It does not amend the authoritative plan `docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`; if a conflict appears, the plan wins. All interfaces below are spike-only and non-production.

## Path ownership resolution

The authoritative plan §4 wins over loose summaries elsewhere:

- Lane A owns `v26/w3/injectors/**`.
- Lane B owns `v26/w3/pgrx/**`.
- Lane C owns `v26/w3/harness/**` and `v26/w3/run_checks.py`.
- The coordinator owns `v26/w3/README.md`, this file, review matrix/ledger, and final missing adjudication.
- `v26/w3/evidence/**` and `v26/w3/handoff/**` are written only by gate runs.

No lane may modify `v26/w2/**`, `v26/z*/**`, `v26/contracts/**`, or `v26/designs/**`.

## ABI and artifact registry

1. Spike ABI version: `w3-pgagent-fiber-step-v1`.
2. Component export surface: exactly `step: func(input: list<u8>) -> list<u8>`.
3. Control probes must be zero-import. Host-boundary probes may use exactly one test-only import, named exactly `trigger-error: func()` at world level, and must be marked `spike_only=true` in Lane A's catalog; this does not open production host imports/capabilities.
4. Harness creates this scratch-only registry in the scratch database before warmup:

```sql
CREATE SCHEMA IF NOT EXISTS w3_spike;
CREATE UNLOGGED TABLE IF NOT EXISTS w3_spike.artifact_registry(
  artifact_digest text PRIMARY KEY,
  component_sha256 text NOT NULL,
  abi_version text NOT NULL,
  spike_only boolean NOT NULL,
  component bytea NOT NULL,
  catalog_row jsonb NOT NULL
);
```

5. `w3_execute_step` resolves `artifact_digest` only through `w3_spike.artifact_registry` in the scratch DB. It must verify SHA-256(component) equals both `component_sha256` and `artifact_digest` unless Lane A explicitly defines a distinct artifact-digest formula in its catalog; any distinct formula must be machine-documented and digests must still bind the component bytes.
6. Components are compiled from component bytes with wasmtime 44 for each execution unless a documented compile-cache experiment is explicitly separated. Each execution must use a fresh `Store` and fresh component instance. A backend-cached `Engine` is allowed because the plan only requires fresh Store/Instance.

## SQL surface owned by Lane B

Required test-only SQL functions:

```sql
w3_execute_step(
  artifact_digest text,
  execution_id text,
  attempt integer,
  step_label text,
  abi_version text,
  input bytea,
  budget_context jsonb,
  fault_spec jsonb
) returns jsonb;

w3_debug_take_events() returns jsonb;
w3_debug_internal_state() returns jsonb;
```

`w3_debug_take_events()` drains and returns the current backend-local event ring. `w3_debug_internal_state()` reports at least backend pid/start token, transaction nesting/subtransaction state, event-ring occupancy/capacity/dropped count, active call count, last store/instance ids when available, `InterruptPending`, and `QueryCancelPending` as raw spike observability. These are observability/debug surfaces only, not production audit or capability APIs.

## Result shape

`w3_execute_step` returns a JSON object with schema version `w3-execute-step-result-v1`. Required top-level keys:

- `schema_version`, `status`, `failure_stage`, `failure_class`, `failure_detail`
- `typed_error` (`null` or object with closed-set `code`)
- `guest_entered`, `output_hex`, `fuel_consumed`, `budget_usage`
- `backend_pid`, `backend_start_token`, `execution_id`, `attempt`, `step_label`
- `store_id`, `instance_id`, `teardown_model`
- `events` (best-effort inline copy; the backend-local ring remains authoritative when outer SQL ERROR/cancel prevents a return)

Allowed `typed_error.code` values are exactly: `budget_exhausted`, `guest_trap`, `business_error`, `host_sql_error`, `load_rejected`, `authorization_denied`, `capacity_denied`. SQLSTATE `57014`, statement timeout, FATAL, outer SQL ERROR, and outer abort must never be represented as typed errors.

## fault_spec closed schema

`fault_spec` must be a JSON object. Unknown keys, unknown kinds, malformed kind-specific parameters, or more than one simultaneously enabled fault are admission failures.

Frozen shape:

```json
{
  "kind": "none|guest_trap|protected_pg_error|outer_pg_error|cancel_barrier|fuel_exhaustion|budget_cap|classification_barrier",
  "spike_only": true,
  "params": {}
}
```

`kind:"none"` is the success control. `params` is kind-specific and owned by Lane A's catalog, but Lane B must validate it strictly. Lane A catalog entries must include exact parameter schemas, probe artifact digests, source digests, build commands, tool versions, and expected hit events.

## Backend-local event ring

Lane B implements a bounded current-backend event ring, suggested capacity 4096 events. Events are ordinary Rust memory protected by a mutex; this ownership and its leak/failure risk must be documented in README/ledger. The ring is drained only by explicit `w3_debug_take_events()` and must not depend on Rust destructors for PostgreSQL resource cleanup.

Every event has at least: `event_seq`, `event`, `at_unix_ms`, `backend_pid`, `execution_id`, `attempt`, `step_label`, plus optional `store_id`, `instance_id`, `stage`, and `details`.

Required event names are exactly those in plan §5.2: `admission_begin`, `admission_end`, `budget_validated`, `artifact_validated`, `compile_begin`, `compile_end`, `instantiate_begin`, `instantiate_end`, `fuel_armed`, `epoch_deadline_armed`, `guest_entered`, `fault_armed`, `fault_hit`, `host_boundary_enter`, `pg_try_enter`, `subxact_begin`, `sqlstate_captured`, `pg_catch_enter`, `subxact_rollback_begin`, `subxact_rollback_end`, `stable_error_copy_end`, `trap_observed`, `cancel_pending_observed`, `classification`, `instance_drop_begin`, `store_drop_begin`, `instance_drop_end`, `store_drop_end`.

If an event is not applicable to a case, Lane C must emit a `not-applicable` cell with plan/design authority rather than treating silence as pass.

## Epoch/cancel spike semantics

Lane B may adapt the Z4 spike pattern for wasmtime 44: `signals_based_traps(false)`, `consume_fuel(true)`, optional `epoch_interruption(true)`, `store.epoch_deadline_trap()`, `store.set_epoch_deadline(...)`, and a backend-local ticker thread for controlled interruption. This is spike-only. It does not claim production epoch enablement, hard wall-clock guarantees, signal/mask hardening, or ticker failure pathology coverage.

After any wasmtime interruption point or host boundary, Lane B must inspect raw backend interrupt state. If cancel is pending, classification must prefer raw SQLSTATE `57014`/F5 behavior over fuel/epoch budget classification. If such observation cannot be implemented safely, the corresponding hit-confirmation/overlap cells are `missing`, never `pass`.

## Lane C evidence interface

Lane C owns evidence construction exactly per plan §11. Each iteration JSON uses schema `w3-evidence-v1`; summary uses `w3-summary-v1`; handoff uses `w3-to-w7-v1`. Gate output must end with `RESULT PASS` or `RESULT FAIL`. Preauthorized missing IDs are only W3-MISS-01 through W3-MISS-15 in plan §13. Any other missing cell makes the gate red.

Lane C may create helper modules under `v26/w3/harness/**` by copying/adapting W2 harness code. It must not import mutable state from `v26/w2` at runtime in a way that writes there.
