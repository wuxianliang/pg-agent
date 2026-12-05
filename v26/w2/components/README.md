# v26 W2 Lane C probe components

Lane C owns this directory.  These are handwritten spike probes for the frozen
W2 ABI `w2-pgagent-fiber-step-v1`: exactly one component export

```text
step: func(input: list<u8>) -> list<u8>
```

and zero component imports.  Nothing here is a production artifact identity,
production ABI, or production capability surface.

## Probe contract

Input is exactly 9 bytes:

- byte 0: `0x01`
- bytes 1..8: the first 8 bytes of
  `sha256(run_id || "|" || case_id || "|" || execution_id || "|" || attempt || "|" || step_label)`

Output is exactly 66 bytes:

| bytes | meaning |
|---|---|
| 0..3 | magic `W2P1` |
| 4 | output version `1` |
| 5 | category mask `0x0f` (memory/global/table/handle present) |
| 6..13 | memory initial 8 bytes |
| 14..21 | memory written marker8 |
| 22..29 | memory readback |
| 30..33 | mutable-global initial u32le |
| 34..37 | mutable-global written u32le (first marker half) |
| 38..41 | mutable-global readback |
| 42..45 | table initial tag u32le |
| 46..49 | table written tag u32le |
| 50..53 | table readback tag u32le |
| 54..57 | handle initial representation tag u32le |
| 58..61 | handle written representation tag u32le |
| 62..65 | handle readback representation tag u32le |

Table tags are nonzero type/offset encodings, not marker bytes.  Handle tags are
the representation value stored in a genuine component-model resource table
entry.

## Handle feasibility result

The handle category is **implemented and feasible** for the spike probe.  The
positive full-component WAT uses:

- `(type $w2_handle_resource (resource (rep i32)))`
- canonical `resource.new`, `resource.rep`, and `resource.drop` functions
- an internal core instance exporting those canonical intrinsics to the probe
  core module

The resource type is deliberately **not** part of the component's external
import/export WIT surface.  The component has zero host/component imports and
still exports only `step`.  A guest mutable global stores only the resource-table
index needed to find the same handle across calls; the measured handle state is
the instance-private resource-table representation.  The probe intentionally
does not drop the resource inside `step`, because dropping it would erase the
cross-call signal being measured; instance destruction owns cleanup.

Exact evidence is in `handle-experiments/internal-resource-smoke.json` and the
authoritative immutable contract/inventory is `probe-contract.json`.

## Files

- `w2-state-probe.component.wat` — handwritten full component positive probe
- `w2-state-probe.wit` — pinned external positive WIT surface
- `w2-host-import-negative.wat` / `.wit` — same export shape plus one import
- `w2-unknown-export-negative.wat` / `.wit` — `step` plus an unknown extra export
- `build_components.py` — offline build/validation/reproducibility checker
- `artifacts/` — generated component/core/module artifacts and wasm-tools metadata
- `probe-contract.json` — artifact sizes, SHA-256 digests, imports/exports,
  build commands, tool versions, ABI layout, and handle conclusion

## Verification commands used

From the repository root:

```bash
uv run --frozen python v26/w2/components/build_components.py --check
```

That command rebuilds the three components into a temporary directory, compares
bytes with the checked artifacts, validates each component, checks the pinned
WIT target surface, extracts component WIT, and re-checks the positive probe's
whitespace/index-tolerant internal-resource shape.  During implementation the
positive artifact was also smoke-run with local `wasmtime 51.0.0`; for input
`01 02 03 04 05 06 07 08 09` it emitted the exact 66-byte layout recorded in the
handle experiment JSON, with handle initial/write/readback tags `0 / 0xc1 / 0xc1`.

## Important artifact facts

Authoritative digests must be read from `probe-contract.json`.  At the time this
note was written:

- `w2-state-probe.component.wasm`: 2052 bytes, SHA-256
  `aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34`
- `w2-host-import-negative.component.wasm`: 1278 bytes, SHA-256
  `a6cb543fd0ff6408d989177af4cb230d558f6e979a397b7b02209d5e04ac1da0`
- `w2-unknown-export-negative.component.wasm`: 1306 bytes, SHA-256
  `ae0758d72c74bef84cce480ffcc1a85cc69bdb99b357ea45790d6e95c8a51a18`
