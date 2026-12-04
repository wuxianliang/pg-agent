# v26-Z3 — implementation-language spike scaffold, candidates, and evidence

Date: 2026-12-04 · authoritative plan: `docs/plans/v26-z3-impl-language-spike-plan-2026-12-03.md` · toolchain authority: `v26/toolchain-lock.toml`

This directory now contains the complete Z3 implementation-language spike: the WI1 shared scaffold plus the WI2 pgrx(Rust) and WI3 pure-C candidate probes. It is **not** a production `pgagent_wasm` implementation. The post-Oracle decision is recorded in `v26/designs/engine-language-decision-v1.md`: the selected direction is Rust + wasmtime crate, with pgrx as the provisional PostgreSQL binding/skeleton. The selected Z4 probe handoff is recorded in `v26/z3/z4-handoff.md`. Candidate-specific code remains isolated under `v26/z3/pgrx/` and `v26/z3/c/`.

## Hard boundaries

- Z3 is self-contained here: the component inputs and build chain do not read or invoke `v26/z1a/**`.
- PostgreSQL scratch work uses the lockfile PostgreSQL 18.4 installation rooted at exactly `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin` as its **read-only source**. The harness never writes control files, SQL files, shared libraries, or build output into that sibling installation.
- Candidate agents must not edit this shared scaffold without first reporting back to the coordinator.
- Spike code does not automatically become production C1 code.

## Directory map

| Path | Role |
|---|---|
| `component/z3-hello.wit` / `.wat` | fixed zero-import success-path echo component input |
| `component/z3-trap.wit` / `.wat` | fixed zero-import unconditional-trap component input for E4 trap rounds |
| `component/z3-host-import.wit` / `.wat` | fixed host-import component input for E3 host-error/linkage probes |
| `component/artifacts/` | fixed generated component artifacts plus authoritative `digest-manifest.json` |
| `component/probe-cases.json` | machine-readable component contracts plus byte-level hello/trap cases |
| `shared/toolchain.py` | lockfile reader and exact PostgreSQL bin_dir enforcement |
| `shared/evidence.py` | common evidence JSON writer and command recorder |
| `shared/pg_scratch.py` | disposable copied-installation PostgreSQL 18.4 cluster harness |
| `shared/pq_ctypes.py` | narrow synchronous ctypes binding to the scratch-copied PostgreSQL 18.4 libpq used by E4 |
| `sql/` | candidate-neutral SQL shape checks and E4 self-test inputs |
| `layout_probe/` | dummy one-function extension used only to smoke-test installation layout |
| `build_component.py` | reproducibly check or intentionally regenerate fixed component artifacts |
| `smoke_install_layout.py` | executable relocation + `CREATE EXTENSION` layout smoke |
| `e4_observe.py` | executable E4 baseline/100-round/liveness/residue observer |
| `verify_scaffold.py` | composite WI1 scaffold verification gate |
| `evidence/` | JSON evidence emitted by scaffold verification runs |
| `pgrx/` | WI2 pgrx(Rust) candidate implementation, evidence, README, and candidate gate |
| `c/` | WI3 pure C + wasmtime-c-api candidate implementation, evidence, README, and candidate gate |
| `z4-handoff.md` | selected pgrx probe vehicle handoff for the Z4 lifecycle/epoch spike |

## Fixed shared test components

WI1 now fixes three candidate-neutral components. All use the same exported logical function shape:

```wit
probe: func(input: list<u8>) -> list<u8>
```

Candidates consume the fixed `.wasm` artifacts as inputs. They do not rebuild them as part of candidate evidence.

| Component | Artifact | Imports | Contract / intended use |
|---|---|---|---|
| `hello` | `component/artifacts/z3-hello-component.wasm` | none | success path: output is ASCII `z3-hello:` followed by the exact input bytes |
| `trap` | `component/artifacts/z3-trap-component.wasm` | none | E4 trap path: traps unconditionally after canonical-ABI input lifting and never returns output |
| `host-import` | `component/artifacts/z3-host-import-component.wasm` | `trigger-error: func()` | E3 host-linkage/error path: calls `trigger-error` before echo behavior |

Exact WIT contracts:

```wit
# z3-hello.wit — world z3:probe/hello@0.1.0
export probe: func(input: list<u8>) -> list<u8>;

# z3-trap.wit — world z3:probe-trap/trap@0.1.0
export probe: func(input: list<u8>) -> list<u8>;

# z3-host-import.wit — world z3:host-probe/hosted@0.1.0
import trigger-error: func();
export probe: func(input: list<u8>) -> list<u8>;
```

For `host-import`, both candidates must provide the same world-level host function shape:

```wit
trigger-error: func()
```

If that host function returns normally, the guest's defined behavior is the same echo behavior as hello. If the host function traps/raises/returns an error through the candidate host integration, no probe output is produced. WI1 deliberately does **not** implement that host function; it only fixes the import shape so WI2/WI3 run the same test. In the modern `cm32p2` core encoding used by wasm-tools 1.263.0, this world-level import appears in the handwritten core module as `(import "" "trigger-error" ...)`, while the encoded component exposes the component-level import name `trigger-error`.

Fixed component artifact hashes at the time this scaffold was written:

```text
z3-hello-component.wasm       sha256 657ebf771f20f8f5d20c1fd40c671e6eed2e0fa80af7325881efed2f919c1a87
z3-trap-component.wasm        sha256 3bb4ddfe2f4224f1242cbe5625203a78bdebd167dbd7c0dab1d4596b7cb987ea
z3-host-import-component.wasm sha256 cafd708281620d016d669ac88617c3982c7e30f29bc3a8438bf922bef233e5a5
```

`component/artifacts/digest-manifest.json` is authoritative for all artifact/source hashes and embeds the same component contracts. `component/probe-cases.json` is the smaller machine-readable contract/case index.

Check reproducibility without overwriting the fixed artifacts:

```bash
uv run --frozen python v26/z3/build_component.py --check
```

Intentional regeneration, only when the shared scaffold itself is being revised:

```bash
uv run --frozen python v26/z3/build_component.py --write
```

The builder uses locked `wasm-tools 1.263.0` and locked wasmtime CLI 51.0.0. For every component it validates the exact world shape and `probe` signature. It additionally validates:

- hello success bytes for empty and binary-mixed inputs through the locked wasmtime CLI;
- trap negative evidence: invocation exits nonzero and reports the wasm `unreachable` trap;
- host-import negative linkage evidence: the CLI exits nonzero because component import `trigger-error` has no implementation in the default linker.

Those CLI invocations are artifact validation only; they are not evidence for either PostgreSQL candidate implementation.

## Scratch PostgreSQL 18.4 harness

`shared/toolchain.py` reads `v26/toolchain-lock.toml`, resolves `postgresql.bin_dir`, and requires the resolved path to be exactly:

```text
/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin
```

`shared/pg_scratch.py` then creates an isolated installation layout for every scratch run:

1. copy the complete locked `pginstall` tree to `<scratch>/pginstall` with `/bin/cp -cR` (APFS clonefile request) and fall back to `/bin/cp -R` if needed;
2. use only copied `postgres/initdb/pg_ctl/psql/pg_config` binaries thereafter;
3. verify copied `pg_config` relocation for `--bindir`, `--libdir`, `--pkglibdir`, `--sharedir`, `--includedir-server`, and `--pgxs`;
4. verify copied binaries still report PostgreSQL 18.4;
5. verify copied `share/postgresql/extension` and `lib/postgresql` are writable;
6. initialize a private cluster with `listen_addresses = ''` and a scratch Unix socket.

The relocation is feasible on this machine; there is no relocation blocker. `cp -cR` does not report per-file clonefile accounting, so the harness records the copy command and validates content behavior by path/version/startup/build smoke rather than claiming a block-level clone audit.

Candidate extension installation contract:

- control/sql files belong in `pg.extension_dir` (`<scratch>/pginstall/share/postgresql/extension`);
- shared libraries belong in `pg.pkglib_dir` (`<scratch>/pginstall/lib/postgresql`);
- use `pg.install_extension_files(...)` for control/sql;
- use `pg.install_shared_library(...)` for a candidate-built library;
- compile against the copied tree's `pg_config`/PGXS, not by installing into the locked sibling tree.

The smoke test `smoke_install_layout.py` proves the whole path with a dummy extension that is not a candidate: it copies the installation, builds a one-function C extension in the scratch area using copied PGXS, installs the shared library into copied pkglibdir, installs control/sql into copied extension share, runs `CREATE EXTENSION`, calls the C function, and expects `42`. `evidence/install-layout-smoke.json` explicitly captures relocated `pg_config` paths, copy mode, installed file/library paths, `CREATE EXTENSION` exit/output, the probe result `42`, and drop exit code. One practical detail pinned by the smoke: the dummy control file explicitly sets `module_pathname = '$libdir/z3_layout_probe'`; omitting it left `MODULE_PATHNAME` unsubstituted in this PostgreSQL build.

## Common evidence format

`shared/evidence.py` writes schema `v26-z3-evidence-v1`. Command entries capture:

- exact `argv` and `cwd`;
- `exit_code`, duration, timeout state;
- stdout/stderr byte counts;
- stdout/stderr SHA-256 hashes;
- bounded stdout/stderr previews.

The log also has structured `events`, `sql`, and `artifacts` sections. Scaffold gates set top-level `pass` to `true` or `false` in addition to emitting `RESULT PASS`/`RESULT FAIL`. Full raw output is not embedded by default; if full output is evidence-bearing, write it as an artifact and register its hash. Candidate agents should either reuse `EvidenceLog` or emit the same fields.

## SQL harness shape

Every candidate must install this function in schema `public`:

```sql
z3_probe(input bytea) returns bytea
```

After candidate-specific build/install/`CREATE EXTENSION`, run `sql/probe_cases.sql` in the scratch database. Expected unaligned tuples-only output is exactly:

```text
contract|z3_probe|input bytea|bytea
case-empty|7a332d68656c6c6f3a
case-binary-mixed|7a332d68656c6c6f3a41424300ff
```

`sql/check_z3_probe_contract.sql` is the smaller shape-only check. These files are harness inputs only; they do not create the candidate function.

## E4 observation method

`e4_observe.py` is executable, not pseudocode. Following the scope-control decision, it does **not** parse interactive psql output and does **not** use psycopg2. It uses `shared/pq_ctypes.py`, a narrow synchronous ctypes binding to the copied installation's exact libpq. In this PostgreSQL 18.4 installation the library file is `lib/libpq.5.dylib` (there is no `libpq.18.dylib`); the binding hard-checks `PQlibVersion() == 180004` and `PQserverVersion() == 180004` for target connections.

Method:

1. start an isolated scratch cluster;
2. load copied `pginstall/lib/libpq.5.dylib` by exact path with ctypes and record its hash;
3. open one persistent target libpq connection over the private Unix socket with PG* environment variables scrubbed for connection creation;
4. query `pg_backend_memory_contexts` twice as warmups and use the second aggregate as baseline (`sum(total_bytes)`, context count, used/free bytes);
5. execute the round SQL 100 times by default on the same backend;
6. after every round execute `select 1`; a successful exact single-cell `1` result is the liveness proof;
7. execute final `select 1` and final memory aggregate;
8. while the target connection remains open, use a separate copied-libpq observer connection to query:
   - `pg_stat_activity` for state, backend xid/xmin, transaction start, wait event, backend type;
   - `pg_locks` grouped by locktype/mode/granted/fastpath;
   - `pg_stat_get_backend_subxact` through `pg_stat_get_backend_idset()` joined by backend pid;
9. pass only if all rounds execute within the wall-time budget, every liveness query succeeds, final memory is within baseline ±10%, target state is idle, xid/xmin/xact-start are clear, lock count is zero, and subxact count is zero/not overflowed.

Run scaffold self-tests:

```bash
uv run --frozen python v26/z3/e4_observe.py \
  --round-sql-file v26/z3/sql/e4_selftest_round.sql \
  --evidence-output v26/z3/evidence/e4-selftest.json \
  --label noop-selftest

uv run --frozen python v26/z3/e4_observe.py \
  --round-sql-file v26/z3/sql/e4_error_round_example.sql \
  --evidence-output v26/z3/evidence/e4-error-selftest.json \
  --label sql-error-selftest
```

The generic SQL-error example proved 100/100 error rounds while preserving liveness and zero residue. It validates observer mechanics only; it is not candidate ERROR/trap/cancel evidence.

Candidate use:

```bash
uv run --frozen python v26/z3/e4_observe.py \
  --round-sql-file v26/z3/<candidate>/e4_round.sql \
  --rounds 100 \
  --evidence-output v26/z3/<candidate>/evidence/e4.json \
  --label <candidate>-e4
```

Round-file constraints: one non-comment line ending in `;`. Put complexity inside `z3_probe` or candidate-controlled SQL rather than multi-statement scripts. libpq result status classifies rounds: successful command/tuple statuses are `ok`; SQL `ERROR`/`FATAL` results are `error` rounds and are valid negative evidence. Loss of liveness or failure to execute the round shape is `incomplete`. Row bytes and error text are hashed/previewed in evidence rather than parsed as terminal output. The current synchronous binding enforces only a wall-time budget between round boundaries; query cancellation/interrupt design remains candidate/integration work.

## How candidate directories plug in

WI2/WI3 should keep candidate-specific files inside `v26/z3/pgrx/` or `v26/z3/c/` and follow this sequence:

1. read, but do not rebuild, the fixed component artifacts needed for each probe (`z3-hello`, `z3-trap`, and `z3-host-import`);
2. build the candidate extension using the copied scratch tree's `pg_config`/PGXS or the candidate's locked Rust/pgrx chain;
3. install control/sql/shared library only into the scratch-copied extension/pkglib directories;
4. `CREATE EXTENSION` in scratch and run `sql/probe_cases.sql`;
5. record M1/pass-fail evidence with `EvidenceLog` format;
6. add candidate-specific E1–E5/P3 round SQL and evidence without changing shared files;
7. if a shared scaffold defect blocks progress, report it to the coordinator instead of silently patching shared code in a candidate work item.

## Verification

Composite scaffold gate:

```bash
uv run --frozen python v26/z3/verify_scaffold.py
```

Expected stdout ends with `RESULT PASS` and exit code is 0. The gate currently chains:

- fixed component reproducibility/behavior check;
- isolated installation relocation and dummy `CREATE EXTENSION` smoke;
- E4 no-op 100-round self-test;
- E4 generic SQL-error 100-round self-test.

Individual scaffold evidence files are written under `v26/z3/evidence/`.

Final candidate gates, independently rerun by the coordinator on 2026-12-04:

```bash
uv run --frozen python v26/z3/pgrx/run_checks.py
uv run --frozen python v26/z3/c/run_checks.py
```

Both commands exited 0 and ended with `RESULT PASS`. These gates mean the evidence matrices are complete/self-consistent; they do not mean either probe is production-safe. The final decision selected Rust + wasmtime crate, with pgrx as the provisional PostgreSQL binding/skeleton, while keeping pure C + wasmtime-c-api as an evidence-backed fallback. This is not a verdict that the pgrx guard layer is inherently safe or that the untested hybrid Rust+C-boundary shape is inferior.

## Known scaffold gaps and limits

- The spike `z3_probe` implementations are probe-only SQL functions, not production APIs.
- Candidate evidence now covers wasmtime Rust crate API and wasmtime-c-api inside PostgreSQL, but only in this locked local macOS/PostgreSQL 18.4 environment.
- E4 is an observation harness. It proves fixed-shape mixed-round survival/residue in both candidates under per-SQL-call fresh engine/store/instance; it is not concurrency, RSS, allocator-level/native-heap, persistent-engine, long-running, or production lifecycle proof.
- Round SQL is intentionally constrained to one line/statement shape; multi-statement orchestration must be encapsulated by the candidate probe.
- WI1 fixes only the SQL type shape `z3_probe(input bytea) returns bytea`. Volatility, strictness, null behavior, and transaction-semantics requirements are candidate evidence topics for WI2/WI3 rather than decisions pre-empted here.
- Cleanup uses `pg_ctl -w -m fast` and escalates to `pg_ctl -w -m immediate`; it deliberately does not SIGKILL ambiguous postmaster PIDs. If both stop modes fail, the evidence records cleanup failure instead of hiding it, but manual process inspection may then be needed.
- `pg_backend_memory_contexts` is whole-backend memory, not allocation attribution. Warmup queries reduce catalog noise, but candidates must interpret near-threshold drift cautiously.
- `pg_stat_get_backend_subxact` exposes backend subtransaction cache state; it is used together with xid/xmin, transaction state, memory, and locks as the residue surface.
- The host-import component is now exercised by both candidates. Protected host-callback evidence exists only for narrow cases: pgrx covers division-by-zero, and pure C covers deliberate `ereport`; the production F2 helper, cleanup-failure behavior, and host-callback cancel path remain explicit Z4/C1 obligations.
- E4 cancel rounds are direct SQL `z3_cancel_probe` statement-timeout shapes. They do not prove cancellation while a wasmtime host callback or guest tight loop is on the stack.
- Rust custom `ResourceLimiter` evidence means the API compiled/installed and the callback fired at least once in fixed hello; it does not prove adversarial memory/table growth rejection.
- The macOS mixed conservative/default trap-ordering hazard is an open critical Z4 constraint. Evidence granularity differs by candidate: pure C has a four-row ordering matrix with signal 4 in the mixed row; pgrx has connection loss in the main matrix, signal 4 in the isolated repeat log, and no reverse-mixed row.
- The locked-client issue is closed without interactive psql parsing: canonical E4 evidence uses ctypes loaded from copied `libpq.5.dylib` and validates libpq/server integer version 180004. The narrow binding is synchronous and does not implement PQcancel/asynchronous interruption.
