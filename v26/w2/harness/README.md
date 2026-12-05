# v26 W2 Lane C harness/comparator notes

Lane C owns this harness.  It is copied/adapted from the z3/z4 scratch-PostgreSQL
patterns without modifying z3/z4.  It is a spike checker only: it does not
implement or authorize production artifact identity, external references,
approval policy, canonical runtime fingerprints, compiler-options semantics, or
Q2 composition.

## Modules

- `toolchain.py` — verifies the lockfile-pinned PostgreSQL 18.4 install at the
  pgembed path rather than PATH; constructs scrubbed offline environments.
- `pg_scratch.py` — copies the locked PostgreSQL installation into scratch,
  verifies copied layout, starts/stops private Unix-socket postmasters, and
  removes scratch state.
- `pq_ctypes.py` — ctypes bindings to the copied `libpq.5.dylib`; harness target
  and observer connections remain separate.
- `install_cache.py` — offline Lane B pgrx bootstrap/install-cache adapted from
  z4.  It is used only when the integrated path actually runs.
- `probe_contract.py` — frozen 9-byte input derivation and strict 66-byte probe
  output parser/decoder.
- `cbor_commitment.py` — dependency-free canonical-CBOR encoder subset and
  independent SHA-256 output-commitment spot checker for
  `["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", [0, {"result": output}]]`.
  The receipt enum expected by the comparator is the frozen
  `pgagent-output-commitment-cbor-v1`.
- `evidence.py` — deterministic JSON helpers and harness command/SQL event log.
- `comparator.py` — strict four-state machine comparator (`pass`, `fail`,
  `not-applicable`, `missing`) for the W2 case/cell matrix.  Any required
  non-pass cell makes the case and gate red.  `missing` is never converted into
  green.

`../run_checks.py` is the fixed gate entrypoint.  It creates a fresh unique
`run_id`, writes per-case JSON and `summary.json` only under
`v26/w2/evidence/<run-id>/`, prints `RESULT PASS` or `RESULT FAIL`, and exits
nonzero when red.  It never reuses an existing run directory.

## Fixture protocol discovered during this pass

Lane A's generated authoritative machine protocol is
`v26/w2/fixtures/catalog-coordinates.json`; `fixtures/manifest.json` is a payload
digest inventory, not the execution plan.  The harness consumes:

- `seed_order`: generated catalog seed SQL files applied after the unchanged
  authoritative `0002` DDL
- `cases.W2-POS-01`, `W2-ZI-01`, `W2-01B`, `W2-02B`, `W2-02C`, `W2-03A/B/C`:
  exact runtime artifact coordinates and seed SQL paths
- `cases.W2-01A`, `W2-02A`, `W2-02C-DDL`: write-time DDL negative SQL inputs

Lane C does **not** run Lane A's `generate_fixtures.py`, because that script
writes Lane-A-owned files.  If generated fixtures are absent, the gate honestly
emits required cells as `missing` and `RESULT FAIL`.

## Comparator shape notes

The comparator targets Lane B's actual JSON event shape:

- trust-chain stages are in event `stage` (for example `artifact_source_verify`)
- lifecycle begin/end names are in event `phase` (for example `store_create_begin`)
- validated ABI inventory uses `abi_import_count` / `abi_export_count` and digest lists
- successful results include `output_hex`, `validated`, lifecycle `events`, and
  receipt metadata; harness SQL independently projects receipt rows for exact
  coordinate comparison

The comparator checks the frozen chain ordering, zero-import closure, fresh
Store/Instance lifecycle uniqueness, exact marker write/readback, fresh versus
inherited initial state, pre-guest zero receipt deltas, exact receipt coordinate
equality, canonical-CBOR output commitment, DDL write-time rejections, catalog
zero deltas, and explicit known-reuse control sensitivity/boundary.

For `W2-04B`, the rollback attempt is marked `expect_receipt=false`; receipt
coordinate equality is required only for settled attempts that are expected to
leave a receipt.  Rolled-back output evidence is still used for freshness and
write/readback comparisons.

## Current verification status in this pass

Dependency-free checks completed:

```bash
python3 -m py_compile v26/w2/run_checks.py v26/w2/harness/*.py
uv run --frozen python v26/w2/run_checks.py
```

The gate run in this pass used a fresh run id and correctly reported red because
Lane A generated fixture outputs were absent.  It did not fake integration.  The
run emitted only missing cells: 64 missing, 0 pass/fail/not-applicable.  This is
not a W2 gate pass claim.

Synthetic dependency-free comparator checks were also run for Lane-B-shaped
positive and ABI-negative observations.  They exercised chain order, lifecycle
uniqueness, probe parsing, exact receipt coordinates, canonical-CBOR output
commitment, zero-import rejection, no guest entry, and zero receipt delta.  They
are harness self-checks only, not integration evidence.

## Known integration caveats

1. No full scratch-PostgreSQL W2 integration run has completed in this pass.
2. Lane B `src/lib.rs` appeared during the pass, but Lane A generated fixture
   outputs were still absent when the gate was run.
3. If fixture generation later appears, the first integrated run may expose real
   cross-lane mismatches.  Those must be reported as fail/missing according to
   the evidence, not patched in Lane A/B by Lane C.
4. `UV_NATIVE_TLS` deprecation warnings from `uv` are environmental noise, not
   gate evidence.
