# Rust host-world probe (`pgagent:fiber-host@1.1.0#fiber`)

G7-1 admission probe for the synchronous Host Import slice, written in Rust as a
second, independent language tree next to `languages/c17/host`.

It proves that the host world can be produced from the central contract and
admitted under the host profile. It is **not** the G7-2 reentry matrix, it holds
no capability handles, performs no SQL and executes no business logic.

## What it builds

`build.sh` compiles `src/lib.rs` offline with the pinned toolchain
(`rustc 1.100.0`, `wasm32-unknown-unknown`, zero dependencies, `#![no_std]`,
`panic = "abort"`), componentizes it against the central contract
`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit`
(read directly, never copied), then appends the canonical host
`pgagent:component` declaration section.

Published artifacts (only these, inside `$OUT_DIR`):

| file | content |
|---|---|
| `core.wasm` | cargo-produced core module: imports `$root::invoke`/`$root::query`, exports `memory`, `cabi_realloc`, `step` |
| `component.wasm` | component before the declaration section |
| `declared.wasm` | final component including `pgagent:component` |
| `build.json` | digests, sizes, toolchain, gate results |

Build scratch lives in a private `mktemp -d` work directory with per-round
`CARGO_TARGET_DIR`/`CARGO_HOME` and is removed on exit; only `$OUT_DIR` is
written. `KEEP_WORK=1` keeps the work directory for debugging.

## Build

```bash
OUT_DIR=/tmp/rust-host ./build.sh
```

Overrides (still pinned by SHA-256): `RUSTC_BIN`, `CARGO_BIN`,
`WASM_TOOLS_BIN`.

Gates: toolchain versions and binary digests, `wasm32-unknown-unknown` target
present, `Cargo.lock` contains exactly the root package, `#![no_std]` present,
host contract still declares `world fiber` plus `invoke`/`query`, declaration
bytes/size exact, core imports exactly `invoke query`, core exports exactly
`cabi_realloc memory step`, WIT surface exactly one export `step`, component
size ≤ 65536, and **two independent clean rounds with byte-identical core,
component and declared digests**.

Cargo runs with `CARGO_NET_OFFLINE=true`, `--locked --offline`, a private
`CARGO_HOME`, and under `sandbox-exec` with `(deny network*)` when available.

## Canonical ABI actually used

Measured with `wasm-tools 1.264.0`, not assumed:

```
import invoke: ("$root" "invoke") (u64, i32, i32, i32, i32, i32) -> ()
import query:  ("$root" "query")  (u64, i32, i32, i32) -> ()
export step:                      (i32, i32) -> i32
```

World-level function imports use core module name `$root`; naming the module
after the function fails with `module requires an import interface named
invoke`. A `result<...>` return uses a trailing return pointer, so the imports
return nothing and `step` returns `i32`.

## Return-area and allocator constraints

- There is **no heap and no allocation**. `cabi_realloc` returns the caller's
  pointer unchanged and ignores the size arguments, so the guest never claims
  memory it did not receive.
- `step` writes into a single static 12-byte result tuple
  (`static mut RESULT: [u32; 3]`): `+0` discriminant (`0` = ok, `1` = err),
  `+4` payload pointer, `+8` payload length. It returns that tuple's address.
- The two host imports receive `static mut RET_AREA: [u8; 64]` as their return
  pointer. Because the result tuple and the return area are static, a returned
  pointer stays valid until the next `step` call in the same instance; nothing
  is carried across instances.
- Input is never copied or retained: only `input_ptr[0]` is read, and only
  while `input_len > 0`.
- Memory is compiler-default (`memory 17` pages here, no explicit maximum); the
  admission ceiling that applies is `component_bytes ≤ 65536`, not a
  guest-declared memory cap. G7-2/G7-3 own instantiation-level memory limits.
- The imports are referenced from a branch that no admitted request can reach
  (first byte `0x00`, impossible for a canonical CBOR wrapper). Without that
  branch, LLD garbage-collects both imports and the component would resolve to a
  world with no imports.

## Probe semantics (deliberate)

For every canonical `v29-g7-host-step-input-v1` wrapper the guest returns the
canonical ABI `err` variant `host_probe_admission_only`. An admission probe must
never be mistakable for a completed synchronous host step.

## Verification recipe (offline, not part of build.sh)

```bash
pgagent_wasm_resolver resolve --mode admit-host \
  --profile v29-wasm-host-admission-profile-v1 \
  --input "$OUT_DIR/declared.wasm" \
  --expected-wit v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit
```

Expected: `status=ok`,
`surface_digest=1f18b8537ee56dd6c8997ce551392f39d2eca49ee68634335154c252dea33384`,
imports `invoke`,`query`, exports `step`.

The core resolver (`v29-dig-surface-resolver`) is a separate frozen binary and
does not serve `admit-host`.

## Scope, default closed and not_run

- Non-production fixture: nothing here is a shipped guest, a production
  artifact, or evidence of activation.
- Host Import stays closed: no policy row exists, and this tree contains no
  `execute_host_step`, no host linker and no host callback path.
- Not covered here and not claimed: reentry and PG error firewall (G7-2),
  capability handles and nested budgets (G7-3), query/RLS/`REPEATABLE READ`
  (G7-4), integration closeout (G7-5), external continuation (G7-X).
- MoonBit and JS/TS host worlds are out of scope.
- `M01` (migration 26 / probe 27) belongs to the shared registry line.
- A local extension rebuild from this tree was not achieved in this
  environment (offline pgrx + wasmtime build exceeds available disk); that
  remains A3/G7-5 work.
- Passing this build is not G7 acceptance.
