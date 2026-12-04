# v26-Z3 WI3 pure C + wasmtime-c-api candidate

This directory is a spike candidate, not production code. It implements a PostgreSQL 18.4 C extension embedding the fixed WI1 wasm components and invoking them through Homebrew wasmtime C API 51.0.0.

## Exact gate command

Run from the repository root:

```bash
uv run --frozen python v26/z3/c/run_checks.py
```

The gate regenerates `component_bytes.c/h` after verifying fixed artifact hashes, builds dynamic and static extension variants in scratch-copied PostgreSQL installations, runs the SQL/runtime evidence probes, writes machine-readable evidence under `evidence/`, and rewrites this README. Exact compiler/linker argv, cwd, exit codes, durations, output hashes, and previews are in the `commands` arrays of the JSON evidence files.

## Implementation layout

- `z3_c.c` — pure PostgreSQL C extension. Fresh wasmtime engine/store/instance per probe call; fixed fuel budget and fixed numeric store limiter; no candidate Rust code.
- `component_bytes.c`, `component_bytes.h` — generated embedded byte arrays for the fixed hello/trap/host-import components.
- `gen_component_arrays.py` — deterministic generator that validates artifact SHA-256 hashes before emission.
- `Makefile` — scratch-PGXS build logic with dynamic/static wasmtime link modes.
- `z3_c.control`, `z3_c--0.1.sql` — extension metadata and SQL bindings.
- `z3c_harness.py` — candidate-local scratch build/libpq/log helpers.
- `e4_mixed.py` — deterministic mixed error/trap/cancel 100-round E4 runner.
- `p3_runtime_probe.c` — standalone wasmtime C API runtime probe used for P3.
- `p3_config_ordering.py` — focused in-PostgreSQL default/conservative hello-trap ordering matrix in fresh scratch clusters.
- `run_checks.py` — executable evidence gate.

## Four-state evidence matrix

| cell | state | evidence |
|---|---|---|
| P1 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/p1-build-probe.json` |
| E1 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/e1-e5-error-boundary.json` |
| E2 | `not-applicable` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/e2-layering.json` |
| E3 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/e3-longjmp-experiment.json` |
| E4 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/e4-mixed.json` |
| E5 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/e1-e5-error-boundary.json` |
| P3 | `pass` | `/Users/wxl/Projects/pg-agent/v26/z3/c/evidence/p3-api-inventory.json` |

## In-PostgreSQL macOS configuration-ordering matrix

Each row used one fresh backend in one fresh copied scratch PostgreSQL cluster. Conservative means `macos_use_mach_ports(false)` plus `signals_based_traps(false)` before engine creation. Controlled SQLSTATE evidence and backend death are recorded as observations; neither outcome is generalized into safety proof.

| hello config | trap config | outcome | trap SQLSTATE | backend `SELECT 1` | backend death | cluster recovery |
|---|---|---|---|---|---|---|
| default | default | `controlled_sqlstate_38000_backend_alive` | `38000` | `True` | none observed | `postmaster_alive_no_crash_recovery_observed` |
| conservative | conservative | `controlled_sqlstate_38000_backend_alive` | `38000` | `True` | none observed | `postmaster_alive_no_crash_recovery_observed` |
| conservative | default | `backend_death_or_connection_loss` | `—` | `False` | signal 4 (Illegal instruction: 4) | `postmaster_reinitialized_automatic_recovery_completed` |
| default | conservative | `controlled_sqlstate_38000_backend_alive` | `38000` | `True` | none observed | `postmaster_alive_no_crash_recovery_observed` |

## Evidence index

- `evidence/p1-build-probe.json` — dynamic extension build, `CREATE EXTENSION`, exact shared probe output, strictness/volatility notes, cleanup/log scan.
- `evidence/e1-e5-error-boundary.json` — direct PG_TRY/PG_CATCH probe, canonical internal-subtransaction error-to-value baseline, cancel-rethrow behavior, residue observations.
- `evidence/e2-layering.json` — structural not-applicable explanation: no Rust panic layer exists in candidate extension code, while libwasmtime underneath is Rust.
- `evidence/e3-longjmp-experiment.json` — one deliberate siglongjmp through live wasmtime frames in a disposable scratch cluster, plus protected-boundary comparison. `observed_no_crash` is not proof of safety.
- `evidence/e4-mixed.json` — 100-round mixed ordinary-error/trap/cancel evidence with per-round classification hashes/previews, memory integer gate, monitor residue, logs, cleanup.
- `evidence/p3-api-inventory.json` — wasmtime-c-api 51 header/runtime inventory, fuel/epoch/store-limiter/list ownership/component-error facts, dynamic/static linking, otool evidence, and the in-PostgreSQL configuration-ordering summary.
- `evidence/p3-config-ordering.json` plus `evidence/p3-ordering-*-postgres.log` — focused per-ordering backend death/SQLSTATE/cluster-recovery evidence in fresh scratch clusters.
- `evidence/gate.json` — artifact regeneration/hash validation and gate-level consistency record.
- `evidence/evidence-matrix.json` — machine-readable final four-state matrix.
- `evidence/build-*.stdout.txt`, `evidence/build-*.stderr.txt`, `evidence/*postgres.log`, `evidence/p3-runtime-probe-stdout.json` — raw artifacts referenced by hash/path in JSON evidence.

## Main findings and limits

- P1 uses exact scratch-copied PostgreSQL 18.4 tooling and the fixed component artifacts; the shared probe output is compared byte-for-byte.
- E1 intentionally uses a minimal direct PG_TRY/PG_CATCH construction without an internal subtransaction. It captures the ordinary SQL error but also produces the SPI-stack warning, so it is evidence of risk, not the canonical pattern.
- E5 is the canonical small pure-C baseline: internal subtransaction, PG_TRY/CATCH, CopyErrorData, FlushErrorState, rollback/release, context/owner restoration, and SQLSTATE 57014 rethrow.
- E3 is destructive by design. A single backend surviving the deliberate siglongjmp is only `observed_no_crash`; skipped Rust drop/unwind means it cannot establish ABI safety.
- Component `wasmtime_component_func_call` exposes `wasmtime_error_t` but no structured component trap-kind accessor. Trap/fuel/epoch classification relies on conservative error text plus secondary runtime signals.
- Dynamic linking depends on libwasmtime through the machine-local absolute `/opt/homebrew/opt/wasmtime` install name. Static linking experimentally works but creates a much larger extension and emits macOS deployment-version linker warnings; neither is a production distribution decision.
- Version skew is explicit: this candidate exercises wasmtime C API 51.0.0 while the parallel pgrx candidate is locked to wasmtime crate 44.x.
- Destructive tests ran only in copied scratch PostgreSQL clusters with private Unix sockets. The locked sibling install was never written to.

## Git/structural-stop statement

No files were staged, committed, or pushed by this candidate implementation. No `git add`, `git commit`, or `git push` command was run. Writes were confined to `v26/z3/c/` and disposable scratch directories; shared WI1 files and `v26/z3/pgrx/` were not modified.

Gate self-consistency result at last run: {"harness_self_consistent": true, "matrix_complete": true, "result": "PASS"}.
