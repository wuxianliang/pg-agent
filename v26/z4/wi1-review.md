# v26-Z4 WI1 implementation-readiness review

Date: 2026-12-04  
Scope: review of the already-corrected pre-registered WI1 design candidate before WI2 implementation. This file is a review/implementation handoff note, not an experiment result.

## Verdict

The corrected on-disk WI1 design is implementation-ready. WI2 did not discover a design inconsistency requiring a semantic change or a stop-and-report decision. The implementation follows the registered evidence boundaries and remains scratch-only spike infrastructure.

## Pause/restart hash transition

`RESTART_PROMPT.md` carried pause-time digests that no longer match four of the five WI1 files. The current files therefore cannot be silently equated with the pause snapshot. They were treated as the corrected post-pause design candidate because the user instruction explicitly says to start from the already-reviewed pre-registered design and because the on-disk registry/design already contain the resolved decisions.

Current digests at implementation review time:

| file | SHA-256 |
|---|---|
| `README.md` | `ab82139c18b0b1c7a6dba83e424990d41e7110ade356cddb8634a9a1e9df4122` |
| `_wi1_generate.py` | `cbd4ae03739428bf0dec799f9d50e00104444c650d997f687764ad041d950e4c` |
| `case-registry.json` | `b73f11f4e5fe0a3b09fdf45898a33e988e5ac66a913ecd1fc7951ba7518cf57c` |
| `experiment-design.md` | `5f4e90426c6cbc70aa0d338065ff16c34c89e63aa743eb0bd98c37886c2f19df` |
| `source-provenance.json` | `1c21df00766a378c1ec6cf7cfb9b8bf1b7335bace00095419d4901b80d5f7753` |

The restart prompt still says 38 cases, while the corrected registry contains 39. This is the same corrected-candidate transition: the added positive-control row is intentional, not an accidental matrix execution. The registry remains authoritative for execution mechanics; `experiment-design.md` is the human-facing explanation.

## Mechanical registry validation

At the start of WI2 the corrected candidate was mechanically checked before implementation:

- `case_count`: 39
- all 39 rows were `not-executed/missing`
- mandatory load-bearing lifecycle rows L2/L4/L6/L8/L9 were present
- required machine-result fields and observed-outcome vocabulary were present
- heterogeneous per-row config shapes exist; consumers must not assume one flat schema
- capture-only semantics are explicit: a capture-only `pass` means the physical outcome was captured/classified, never that hazardous behavior is safe
- no matrix row was marked `pass` or `fail` during WI2

Final WI2 state check: `case_count=39`, states `{not-executed/missing: 39}`.

## Resolved design decisions consumed by implementation

1. **S1 evidence shape:** host-external standalone Rust probe only. One wasmtime `Engine`; two independent `Store`/`Instance` pairs on two non-PostgreSQL worker threads. It answers wasmtime primitive behavior only and must not claim PostgreSQL integration evidence.
2. **Backend-persistent shape:** lazy backend-local persistent `Engine` plus read-only component cache; fresh `Store` and `Instance` for every typed call; no Store/Instance pooling.
3. **Conservative full lifecycle policy:** `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`, cranelift, no async, no effective parallel compilation.
4. **Exact controls:** fresh-per-call engines may use exact boolean combinations as controls; mixed configurations are hazard-only and visibly gated.
5. **Ticker shape:** backend-local owner, default 10 ms, created only after first wasm use/initialization, no PostgreSQL APIs, and a block-all-signals mask installed at thread start.
6. **Exit observation:** backend-main-thread `before_shmem_exit` hook, pre-opened per-backend JSONL file, real ticker stop/join, and external PID/server-log corroboration. No PostgreSQL logging/API is used by the ticker.
7. **Finite/spin artifact freeze:** Z4 finite-work/spin artifacts are fixed handwritten WAT/WIT + wasm-tools artifacts. Frozen bytes and manifests must not change after freeze.
8. **Cancel/fuel formulas:** the S2 fuel budget formula is fixed in the registry and must not be altered after measurements.
9. **Hazard rows:** deliberately hazardous ticker/PostgreSQL interactions are compile- and token-gated, scratch-only, and never part of normal probe operation.

## WI2 implementation notes and honest limitations

These are implementation facts, not registered semantic design changes:

- `z4_epoch_probe` is explicitly Z4/scratch-only and is not production `pgagent_wasm`.
- The ticker implementation is in `pgrx/src/ticker.rs` and has no pgrx/PostgreSQL import. The same source is reused by the host-external probe.
- The first minimal hello/trap smoke completed before a full 10 ms tick in one run, so the exit JSONL can legitimately show `ticks: 0`; the load-bearing smoke check is that the ticker was present, stop was requested, and join completed without error.
- Hazard and positive-control code compiled with `--features positive-control,ticker-hazards`, but hazard behavior was not executed in WI2. The ordinary smoke install used the default feature set.
- Python formal L/S/P case runners are present only as non-executing skeletons. They reserve per-case evidence directories and produce matrix-update preview records with `apply=false`; they intentionally exit 2 and do not mutate the registry.
- The residue helper is a harness-validation implementation. It records activity/locks/prepared-xact/debug state but does not claim the full formal P-matrix evidence model.
- `Engine::current_epoch()` is private in wasmtime 44.0.0; instrumentation records ticker-owned increment counts rather than reading engine epoch through a private API.

## Frozen artifact facts

The component reproducibility check passes byte-for-byte. Relevant frozen component digests:

- `z4-finite-work-component.wasm`: `557d7ec474fe2912992bf58e498738f87e559d014f895c68c7d6156360675d1b`
- `z4-spin-component.wasm`: `49368b5c69244c9f6fe7b2ea8789257010342eea87253ab4fae413fb8e0d6822`

Once frozen, correcting these artifacts requires a new artifact identity and explicit pre-execution registry amendment.

## Implementation readiness conclusion

WI1 is ready for controlled WI3/formal execution planning, subject to the pre-registered rules: fresh scratch clusters, exact case rows, full machine evidence, honest failure capture, and no interpretation of capture-only hazard rows as safety evidence. WI2 proves build/install/harness mechanics only; it is not matrix execution and does not establish lifecycle conclusions.
