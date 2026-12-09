# V28 Native EOS — Final Acceptance Record

- **Status: accepted**
- **Date:** 2026-12-09
- **Main integration commit:** `619fe0c` — `v28: add Native EOS runtime to main repository`
- **Scope:** authoritative design → plan → review → M1/M2/M3 implementation → validation → main integration

## 1. Authority chain

| Stage | Artifact | SHA-256 |
|---|---|---|
| Design | [`docs/designs/v28-native-eos-2026-12-08.md`](../designs/v28-native-eos-2026-12-08.md) | `61e698b6c8f2df6b0be3a47d9edda03df7fbc2713d2ee7a7a9fc42e7934f1df7` |
| Implementation spec | [`docs/specs/v28-native-eos-implementation-spec.md`](../specs/v28-native-eos-implementation-spec.md) | `345a1a590c29cf408a28956f4a00f7bb0acdac97da6158ccf3c4dc2e7b495277` |
| Deep Plan spec | [`docs/specs/v28-deep-plan-spec.md`](../specs/v28-deep-plan-spec.md) | `243d0754d51ea9b2bb9239310eaffdbb7457b919fd1387473e9a6211084a66f9` |
| Deep Plan | [`docs/plans/v28-native-eos-deep-plan-2026-12-08.md`](../plans/v28-native-eos-deep-plan-2026-12-08.md) | `af1bfd21daee8f7c5a3c7e8a5f91410c763336a2f09fc1fac8f4b9c5b1803467` |
| Oracle verdict | [`docs/reviews/v28-eos-loopx-oracle-verdict-2026-12-08.md`](v28-eos-loopx-oracle-verdict-2026-12-08.md) | `adb8fabaa9806d13c4e97852234116d457bd9be7bdc16ad3ce445521ce778733` |
| Deep Plan review | [`docs/reviews/v28-deep-plan-review-2026-12-08.md`](v28-deep-plan-review-2026-12-08.md) | `aecd1eaa32490886a51977439957f6cb121e1bfd57d66002d4773bdaa1a51fc8` |
| Implementation handoff review | [`docs/reviews/v28-implementation-handoff-review-2026-12-08.md`](v28-implementation-handoff-review-2026-12-08.md) | `92a30c130ad563a375f602fd84552b7d52d77dfa0e109f6a576da236630417e5` |
| M1 review | [`docs/reviews/v28-m1-review-2026-12-09.md`](v28-m1-review-2026-12-09.md) | accept |
| M2 review | [`docs/reviews/v28-m2-review-2026-12-09.md`](v28-m2-review-2026-12-09.md) | accept |
| M3 review | [`docs/reviews/v28-m3-review-2026-12-09.md`](v28-m3-review-2026-12-09.md) | accept |
| Conformance | [`docs/reviews/v28-conformance-matrix-2026-12-08.md`](v28-conformance-matrix-2026-12-08.md) | `c72b77c56ed1acc9dd1b48449ea20d3a0cdcbf63db0f74afadf5c7fdffb72f4b` |
| Deviations | [`docs/reviews/v28-deviation-ledger-2026-12-08.md`](v28-deviation-ledger-2026-12-08.md) | `0415a478a79cdd10c2fab566f24181ddbe079e429ed2c9fa7ad1a033281baae7` |
| EGM review | [`docs/reviews/v28-egm-review-2026-12-08.md`](v28-egm-review-2026-12-08.md) | `84517ae6688ddf4f4f79c0a8cc286d052810beef50ef691bc39f8bf1c97bbeb9` |

The Deep Plan review is bound to the normalized final plan bytes and records the implementation authorization. The root contract test preserves the planning-only no-`v28/` assertion behind that authorization.

## 2. Implementation history

| Milestone | Commit | Result |
|---|---|---|
| Deep Plan | `aa05a1e` | accepted plan and review migrated |
| M1 | `815249e` | schema, contracts, Claim/PathClaim, receipts, eligibility |
| M2 | `71d2674` | dispatch, quota, V27 N1, recovery/cancel |
| M3 | `bd6c66d` | proof, Evidence, Gates, settlement, lifecycle, CLI, export |
| Main integration | `619fe0c` | V28 code and authority chain in `main` |

The M3 scaffold and completion were squashed into one milestone commit before integration. The dedicated `pg-agent-v28` worktree was removed after `main` validation.

## 3. Acceptance evidence

All commands were run from the repository root and exited 0:

```text
uv run python v28/tests/test_inventory.py     # 8602 cases
uv run python v28/tests/test_contracts.py     # 582 cases
uv run python v28/tests/test_state_machine.py # 483 cases
uv run python v28/tests/test_storage.py       # 175 migration + 263 M1 cases
uv run python v28/tests/test_vertical_slice.py # 940 M2+M3 cases
uv run python v27/tests/test_vertical_slice.py # 109 cases
python3 -m unittest discover -s tests -v      # 8 tests, 1 skipped
```

The main repository also passed the same five V28 gates and the V27 baseline after integration. `uv.lock` was restored byte-for-byte to HEAD after test-side mirror rewriting.

## 4. Accepted boundaries

- PostgreSQL is authoritative for V28 control state; V24 remains execution authority; V27 N1 remains the session-control seam.
- `_eos/` is a one-way export and never internal authority.
- Production executed-dispatch proof is not available from current N1. Production fails closed with `quiescence_required`; only the scratch harness can issue `m3_fixture` proof.
- No V24/V27 production files, approved design, Deep Plan, root contract semantics, or `.loopx` state were changed by the M3 completion.
- Scope and schema refinements are recorded in D-015 and D-016.

## 5. Final disposition

The design, plan, review, implementation, validation, and main-repository migration chain is complete. V28 Native EOS M1/M2/M3 is accepted on the scratch conformance slice, with the production proof boundary explicitly retained.
