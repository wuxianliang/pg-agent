# V29 G3s conformance matrix

**Verdict: the G3s M1–M4 gates are green on this tree, with the accepted trust-boundary limits recorded in the deviation ledger.** G3s is an appended segment after G3; it does not rewrite G2/G3 artifacts, does not change the migration catalog, and does not claim G4/G5/G7 or a production runtime. The frozen `0007_cordis_kernel` and `guarded_ddl_manifest.json` remain byte-identical.

| item | value |
|---|---|
| gate segment | G3s (appended after G3) |
| plan | `docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` |
| contract note | `docs/reviews/v29-g3s-contract-note.md` |
| type layer | `v29/cordis/slots.py` |
| gate | `v29/tests/test_cordis_slots.py` |
| static gate | `.venv/bin/python v29/tests/test_cordis_slots.py` — 58 cases, exit 0 |
| live gate | `.venv/bin/python v29/tests/test_cordis_slots.py --live` — 245 cases, exit 0 on scratch PostgreSQL 18.4 |
| CLI | `python -m v29.cli slots --profile g3` (static) and `--live` (read-only projection) |
| applied chain (live) | `1,2,3,4,5,7,8`; version 6 remains the reserved wasm hole |
| G3 closure precondition | G3-S8 completion evidence in LoopX records `g3_accept=pass`; G3s did not modify `v29/exec/**` and did not rerun G3 acceptance |
| kernel mutation | none: zero DDL, zero new migration, zero `v29/cordis/schema_*` changes |

## 1. Milestones

| milestone | result | evidence |
|---|---|---|
| M1 | pass | `5f9e984`: plan status active; `v29-g3s-contract-note.md` freezes D1–D7, failure semantics, drain-and-cutover and the explicit G3s path matrix; design §5.1 adds the phase derivation; G0 validator pass |
| M2 | pass | `e8295c6`: static type layer and vectors; `test_cordis_slots.py` 58 cases; no PostgreSQL and no DDL |
| M3 | pass | `2f9777c`: live fixture and default lifecycle; install/pin/inverse/g2-registry/g3-registry regressions green; M4 later added the live projection vector, bringing the final live run to 245 cases |
| M4 | pass | CLI projection, conformance matrix, deviation ledger and README increment; all stage gates rerun on the final tree and pushed |

## 2. Vector results

| vector | result | proof |
|---|---|---|
| SLOT-001 | pass | static: `prompt` is an unknown phase; phase errors are distinguishable from mechanism-kind errors; the manifest cannot add a `phase` field |
| SLOT-002 | pass | live: a second provider at the same slot stays unregistered and fails with `provide_conflict/address_conflict`; a direct duplicate contribution insert is rejected by the existing partial unique index (`23505`) |
| SLOT-003A | pass | static: one manifest requiring `slot:model:main` and `slot:model:cheap` is rejected |
| SLOT-003B | pass | live: two independent consumer fibers pin main and cheap independently; both pins retain the provider contribution, epoch, contract digest and frozen descriptor |
| SLOT-003C | pass | live: `run_bindings_valid()` accepts one `model_call`, rejects two `model_call` entries, and accepts model plus tool |
| SLOT-004 | pass | live: a withdrawn and then released cheap provider is unresolvable; the live main provider remains resolvable and is never used as a fallback |
| SLOT-005 | pass | live: a default provider withdrawn under a live pin keeps the pin's contribution, episode, epoch, contract digest and frozen descriptor; provider P6 is deferred; consumer teardown releases the original pin; the provider inverse follows the original contribution. See D-G3S-02 for the call-classification limit |
| SLOT-006 | pass | live: one manifest exports model and tools; both contributions register and both phases project |
| SLOT-007 | pass | live: `project_slots()` is zero-write and matches contribution and pin rows; the CLI live run against a seeded scratch cluster matched the same projection |
| SLOT-008 | pass | live: `slot:tools:cheap` is one full pin key with frozen provider epoch, contract digest and descriptor |
| SLOT-009 | pass | live: replace starts with withdraw/drain, replacement activation fails while the old pin is live, no inverse occurs early, and replacement succeeds after pin release |
| SLOT-009B | pass | live: a two-phase provider is held at the pin barrier in both pinned-high and pinned-low layouts; after release, inverse follows strict `seq DESC`; no partial release is assumed |
| SLOT-010 | pass | static: `workspace`, `memory` and `event` are unknown phases and rejected |
| SLOT-011A | pass | static: local scope `slot:*` realm overrides and intercept rules are rejected |
| SLOT-011B | pass | live: inherited `slot:*` override/intercept, a closed scope, a missing scope and a non-root effective realm all fail closed |
| SLOT-012A | pass | static: `uses`, `exports` and any extra manifest top-level field are rejected |
| SLOT-012B | pass | live: `manifest_shape_valid()` rejects the negative manifest and accepts the legal slot manifest; the normal install entry rejects the negative and accepts the legal one |
| SLOT-013 | pass | static host constructor: `slot:model:*` with non-`model_call`, and `slot:tools:*` with non-`tool_call`, are rejected |
| SLOT-014 | pass | static host constructor: reserved phases are rejected as live provides/requires; the live gate runs these constructor checks too. The kernel itself has no phase vocabulary (see D-G3S-01) |

## 3. Regression evidence

Run on the final tree, from the repository root:

```bash
uv run --frozen python v29/tests/test_cordis_slots.py
uv run --frozen python v29/tests/test_cordis_slots.py --live
uv run --frozen python v29/tests/test_cordis_install.py
uv run --frozen python v29/tests/test_cordis_pin.py
uv run --frozen python v29/tests/test_cordis_inverse.py
uv run --frozen python v29/tests/test_g2_registry.py
uv run --frozen python v29/tests/test_g3_registry.py
uv run --frozen python -m v29.cli slots --profile g3
uv run --frozen python -m v29.cli slots --profile g3 --live
```

Recorded results: slots static `58` cases; slots live `245` cases; install `188`; pin `82`; inverse `405`; g2 registry `48`; g3 registry `100`; CLI static exit `0`; CLI live exit `0` (temporary scratch cluster, empty projection; a separately seeded scratch cluster produced model/tools rows and matched `project_slots()`). G0 artifact validation remains pass.

## 4. What G3s adds and does not add

G3s adds a host-side type system:

- the seven-value `phase` vocabulary and full `slot:<phase>:<stack>` key grammar;
- constructor checks for manifests, capabilities, model-slot cardinality and reserved scope keys;
- a fail-closed live scope-ancestry check;
- a read-only `slots` projection over existing `contributions/pins` rows.

G3s does not add:

- any SQL table, column, index, CHECK or migration version;
- a change to `contributions.kind` or `pins` semantics;
- middleware stacking, per-hook/per-kind `uses` routing, or reload widening approval;
- a production runtime default component (the fixtures are ordinary install/activation probes);
- a guest-imported `ask`/consent API;
- any G4/G5/G7 contract or implementation claim.

## 5. Evidence boundary

The live gate uses the repository's scratch PostgreSQL 18.4 path and destroys the cluster with cleanup proof. It does not use a provider network, credentials or production database. The CLI live path is read-only; when no explicit PostgreSQL target is supplied it creates a temporary scratch cluster only to exercise the read path, and it never prints a DSN, socket path or credential. The projection filters to legal slot rows (service contribution, root realm, parseable slot key); direct SQL or a hand-built envelope that bypasses the host constructor is outside the G3s trust boundary.
