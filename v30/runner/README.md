# V30 synchronous policy runner (K0.4)

`Loaded::decide` is the native call seam. A trusted host first parses the pinned [profile](../contracts/runner/profile.json), obtains a policy artifact and its independently trusted hash, and calls `load`. Each invocation passes the original [canonical point frame](../contracts/frames/cbor.md) and an independently trusted 32-byte expected binding. The runner validates canonicality, state digest, binding and loaded artifact before producing WIT values. A selected offer and correct echo are **not** permission to act.

The Engine is private to one loaded policy; a call needs exclusive access. The `AgentPre` holds only statically qualified code and export indices. Memory, Store state, watchdog and instance are invocation-local. The wall deadline guards guest instantiation and execution cooperatively via epoch interruption; it is not a deadline for compilation, a hard native process timer, or an RSS cap. The output limit counts accepted logical bytes after lifting, separate from guest memory/table/instance and stack limits. Declared policy faults, host refusals and execution traps are returned separately. Runtime errors do not return partially accepted selections.

The [engine lock](../contracts/runner/engine.lock.json) pins the locally retained 52.0.1 Rust link closure plus the selected compiler, sysroot and fixture tools. To build and qualify without network:

```sh
uv run --offline --frozen python -B v30/tests/k0/test_engine_admission.py
```

The gate optionally takes `--deps` (directory of exact pinned libraries) and `--delivery` (the two verified K0.2 components and their `build.json`); by default it finds independent private V30 retention inputs. It uses pinned `wasm-tools` at build time for type reference and fixtures only. No Cargo dependency resolution, Wasmtime CLI, Python decoder, fixture adapter, DB or WASI implementation is linked into the normal runtime. The separate test driver has no production ambient authority. The dependency binaries are not distributed here; qualifying a from-source rebuild is K0.7 work.
