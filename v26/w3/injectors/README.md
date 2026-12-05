# v26 W3 Lane A fault injectors

Status: spike-only WI3 artifact surface, frozen for the current W3 orchestration.
This directory is owned by Lane A. Nothing here is a production ABI, production
artifact identity, production host-import/capability approval, or production
error/budget semantics proof.

The authoritative machine bindings are:

- `fault-catalog.json` — artifact digests, source digests, per-fault artifact
  bindings, build commands, tool versions, strict params schemas, and expected
  hit events
- `fault-spec.schema.json` — closed machine JSON Schema for `fault_spec`
- `artifacts/digest-manifest.json` — fixed generated-artifact digests and build
  inventory/smoke facts

## Frozen ABI and artifact digest rule

Spike ABI version: `w3-pgagent-fiber-step-v1`.

Every component exports exactly:

```text
step: func(input: list<u8>) -> list<u8>
```

Five control/guest-resource probes are zero-import components. Exactly one
probe, `host-boundary`, has exactly one test-only world import:

```text
trigger-error: func()
```

No other import is permitted. The host-boundary import exists only so Lane B can
exercise the protected host-boundary firewall construct; it does not open any
production import, capability, resource-transfer, or handle semantics.

For every artifact:

```text
artifact_digest = sha256(exact *.component.wasm bytes)
component_sha256 = artifact_digest
```

There is no stronger or separate artifact-digest formula in WI3.

## Fixed probe artifacts

| artifact id | component file | imports | input contract | bytes | SHA-256 artifact digest |
|---|---|---|---|---:|---|
| `echo-control` | `w3-echo-control.component.wasm` | none | arbitrary bytes | 1160 | `700037e46f599c294c7c3b069debc1d69bdce63a872f604aef4b2b93ca1cce62` |
| `guest-trap` | `w3-guest-trap.component.wasm` | none | arbitrary bytes; traps after input lifting | 1106 | `e663428c1c0070ac73b31a63d32b0800e48697a742fc224dd1e29e78360e2e49` |
| `spin` | `w3-spin.component.wasm` | none | exactly empty bytes | 1268 | `1903ee56362d43f6c65c8919e1b9fb579dccf3449938d2d0271c097accff34c5` |
| `memory-growth` | `w3-memory-growth.component.wasm` | none | exactly 4 bytes, u32le `delta_pages`, range 0..16 | 1248 | `b9e97d14c24997a9fd84abae2eea85c3b37e118a61309d61875715d3d100f9b2` |
| `table-growth` | `w3-table-growth.component.wasm` | none | exactly 4 bytes, u32le `delta_elements`, range 0..1024 | 1285 | `b6e08d66835d05a672b1eedeb21d9aa63b2cb56a1562a2aaffe5994ea32cc5ed` |
| `host-boundary` | `w3-host-boundary.component.wasm` | exactly `trigger-error: func()` | arbitrary bytes | 1284 | `684bdb1701171a2de5af4fd756e9927199245efddd82152139dcadb1e60ef368` |

Behavior notes:

- `echo-control` returns the exact input bytes and is the success/echo control.
- `guest-trap` executes an unconditional guest `unreachable` after canonical
  input lifting and never returns output.
- `spin` performs nonzero guest work in an unbounded loop and has no normal
  return edge. It is the long-running target for fuel, cancel, statement
  timeout, finite epoch deadline, and classification-overlap constructs.
- `memory-growth` performs one `memory.grow(delta_pages)` request. On success it
  returns u32le old/new page counts. Growth failure traps; it is not converted
  to a business return by the guest.
- `table-growth` performs one funcref `table.grow(delta_elements)` request using
  null funcref filler. On success it returns u32le old/new element counts.
  Growth failure traps; it is not converted to a business return by the guest.
- `host-boundary` calls `trigger-error` before echoing. If the import raises or
  traps, there is no output. Lane B decides the test-only import behavior from
  the strict `fault_spec` parameters.

## Closed `fault_spec` schema

The frozen root shape is exactly:

```json
{
  "kind": "none|guest_trap|protected_pg_error|outer_pg_error|cancel_barrier|fuel_exhaustion|budget_cap|classification_barrier",
  "spike_only": true,
  "params": {}
}
```

Admission must reject unknown root keys, unknown kinds, `spike_only` values
other than `true`, malformed kind-specific params, and unknown params keys. The
single required `kind` field means one fault_spec can enable at most one fault;
there is no representation for simultaneously enabled faults.

Kind-specific params owned by Lane A:

| kind | strict params |
|---|---|
| `none` | `{}` |
| `guest_trap` | `{}` |
| `protected_pg_error` | `{"host_action":"division_by_zero"}` exactly |
| `outer_pg_error` | `{"outer_action":"raise_after_cleanup"}` exactly |
| `cancel_barrier` | `cancel_channel` is `explicit_pg_cancel` or `statement_timeout` |
| `fuel_exhaustion` | `{}` |
| `classification_barrier` | exactly `barrier:"after_trap_before_classification"`, `trap_source:"fuel"|"epoch"`, and integer `hold_ms` in 0..2000 |
| `budget_cap` | exactly one cap-specific object; see below |

`budget_cap` cap-specific params:

| `cap_field` | additional keys | artifact binding |
|---|---|---|
| `wall_clock_deadline` | required `deadline_construct`: `finite_coarse_epoch` or `invalid_nonfinite` | `spin` for finite execution; invalid input is admission rejection |
| `guest_memory_limit` | none | `memory-growth` |
| `table_limit` | none | `table-growth` |
| `host_sql_time_limit` | required integer `host_delay_ms`, 1..60000 | `host-boundary` |
| `host_sql_row_limit` | required integer `host_rows`, 1..1000000 | `host-boundary` |
| `host_sql_bytes_limit` | required integer `host_bytes`, 1..1048576 | `host-boundary` |
| `input_bytes_limit` | none | `echo-control` |
| `output_bytes_limit` | none | `echo-control` |
| `compile_time_limit` | none | `echo-control` |
| `instantiation_time_limit` | none | `echo-control` |
| `serialization_bytes_limit` | none | `echo-control` |
| `max_nesting_depth` | none | machine construction `not_applicable`; no nested-request shape exists |

The schema deliberately does not encode a hard-wall-clock request; W3-MISS-05
remains missing. Catalog budget constructs carry a machine `construction`
state: `constructible`, `admission_rejection`, `unmeasured`, or
`not_applicable`. Compile-time and instantiation-time caps are `unmeasured`
because deterministic construction is not established. `max_nesting_depth` is
`not_applicable` under the frozen interface and must never be scored pass from
these artifacts.

## Fault-kind artifact bindings

`fault-catalog.json` binds every closed fault kind directly to artifact digest,
component SHA-256, WAT/WIT source digests, build commands, tool versions,
`spike_only:true`, strict params schema, and expected hit events. Summary:

- `none` -> `echo-control`
- `guest_trap` -> `guest-trap`
- `protected_pg_error` -> `host-boundary`
- `outer_pg_error` -> `echo-control`
- `cancel_barrier` -> `spin`
- `fuel_exhaustion` -> `spin`
- `budget_cap` -> construct-specific artifact listed above
- `classification_barrier` -> `spin`

Expected hit events use only the frozen W3 event names. They are an unordered
required subset of hit-confirmation evidence, not a complete lifecycle event
set; `required_event_order` records the ordered causal subset where one is
frozen. Lane B/Lane C remain responsible for executor implementation, raw
interrupt state, evidence writing, and final pass/missing adjudication.

## Offline build and reproducibility check

From the repository root:

```bash
uv run --frozen python v26/w3/injectors/build_probes.py --check
```

`--check` is the normal reproducibility mode. It rebuilds all components in a
temporary directory, compares every generated artifact byte-for-byte through
SHA-256, validates fixed WAT/WIT source digests, validates zero-import versus
exactly-one-test-import component inventories, validates the exact `step`
function shape, runs CLI smoke checks, exercises valid and invalid strict
fault-spec examples, and verifies that `fault-catalog.json` matches the frozen
artifact/source/tool metadata. Successful output ends with `RESULT PASS` and
exit code 0.

Intentional regeneration is explicit:

```bash
uv run --frozen python v26/w3/injectors/build_probes.py --write
```

The builder is stdlib-only and offline. It uses the existing local executables;
it does not install dependencies and does not use the network. Fixed tool
versions are:

- `wasm-tools 1.263.0`
- `wasmtime 51.0.0 (32656dc48 2026-11-20)` for Lane A CLI artifact smoke only

The wasmtime CLI smoke tool is not the executor runtime version. The frozen W3
interface requires Lane B to compile/execute with wasmtime 44; Lane A does not
claim wasmtime-44 runtime compatibility because only the CLI smoke runtime was
available here. These Lane A artifacts are component bytes and metadata.

CLI smoke coverage:

- echo control: empty and binary inputs echo exactly
- guest trap: nonzero invocation with unreachable/trap evidence
- spin: malformed non-empty input traps quickly; valid empty input remains
  running until a one-second external smoke timeout (this is not the W3
  fuel/cancel/timeout matrix)
- memory/table growth: fixed low growth inputs return exact old/new counts
- host boundary: wasmtime CLI fails without a `trigger-error` implementation,
  confirming the one-import inventory rather than providing that import

## Files

- `build_probes.py` — offline build/check/generation script
- `fault-spec.schema.json` — closed machine JSON Schema
- `fault-catalog.json` — authoritative generated fault/artifact binding catalog
- `probes/*.wat` / `probes/*.wit` — fixed probe sources
- `artifacts/*.component.wasm` — fixed component bytes used for artifact digests
- `artifacts/*-core.wasm`, `*-embedded.wasm`, `*-print.txt`, `*-wit.json` —
  generated intermediate and inventory artifacts
- `artifacts/digest-manifest.json` — fixed generated artifact/source/inventory
  digest manifest
