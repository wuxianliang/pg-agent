# C17 host-world probe (`pgagent:fiber-host@1.1.0#fiber`)

G7-1 admission probe for the synchronous Host Import slice. It proves that the
host world can be built from the central contract and admitted; it is **not**
the G7-2 reentry matrix and it performs no business work.

## What it builds

`build.sh` compiles `src/guest.c` with the pinned freestanding wasm32 clang
recipe, componentizes it against the central contract
`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit`
(read directly, never copied), then appends the canonical host
`pgagent:component` declaration section.

Published artifacts (only these, inside `$OUT_DIR`):

| file | content |
|---|---|
| `core.wasm` | clang core module, imports `invoke`/`query`, exports `step` |
| `component.wasm` | component before the declaration section |
| `declared.wasm` | final component including `pgagent:component` |
| `build.json` | digests, sizes, toolchain, gate results |

Build scratch (two independent clean rounds) lives under `$OUT_DIR` and is
removed on exit, so nothing is written outside the out directory.

## Canonical ABI actually used

Measured against `wasm-tools 1.264.0`, not assumed:

```
import invoke: ($root "invoke") (u64, i32, i32, i32, i32, i32) -> ()
import query:  ($root "query")  (u64, i32, i32, i32) -> ()
export step:                    (i32, i32) -> i32
```

`result<list<u8>, string>` is returned through a 12-byte area:
`+0` i32 discriminant (0 = ok, 1 = err), `+4` i32 payload pointer,
`+8` i32 payload length. `step` returns a pointer to that area.

Two details that only show up when the artifact is really built:

- world-level function imports use core module name `$root`; using the
  function name as the module name fails with
  `module requires an import interface named invoke`;
- a `result<...>` return uses a trailing return pointer, so the imports return
  nothing and `step` returns `i32`. Declaring a return value fails with
  `type mismatch ... expected [...] -> [] but found [...] -> [i32]`.

Because clang/LLD garbage-collects unreferenced imports, the imports are
referenced from a branch that no admitted request can reach (first input byte
`0x00`, impossible for a CBOR wrapper). Without that branch the component would
silently resolve to a world with no imports and the admission gate would reject
it.

## Probe semantics (deliberate)

For every canonical `v29-g7-host-step-input-v1` wrapper the guest returns the
canonical ABI `err` variant with `host_probe_admission_only`. An admission
probe must never be mistakable for a completed synchronous host step: real
capability handles, child calls, budgets and receipts are G7-2/G7-3 work.

## Build

```bash
OUT_DIR=/tmp/c17-host ./build.sh --out-dir /tmp/c17-host
```

Exit code 0 means every gate passed: toolchain pins, declaration bytes,
component size, exact WIT import/export surface, two clean rounds with equal
digests, and a parsable `build.json`.

Offline: no network, no package manager, no database, no host runtime. Only the
pinned clang, `wasm-tools` and `python3` (to parse `build.json`) run.

## Verification recipe (offline, not part of build.sh)

With the pinned resolver from `v29/wasm/pgagent_wasm/resolver`:

```bash
resolver resolve --mode admit-host \
  --profile v29-wasm-host-admission-profile-v1 \
  --input "$OUT_DIR/declared.wasm" \
  --expected-wit v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit
```

Expected: `status=ok`, `surface_digest=1f18b8537ee56dd6c8997ce551392f39d2eca49ee68634335154c252dea33384`,
imports `invoke`,`query`, exports `step`.

## Scope and non-goals

- No reentry, no callbacks, no capability handles, no SQL, no receipts.
- MoonBit host worlds are not qualified; JS/TS host worlds are out of scope.
- Passing this build is not G7 acceptance and does not enable Host Import.
