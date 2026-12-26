# V29 G5 admission deviation ledger (2026-12-26)

Recorded during the admission / trust-chain closeout. None of these reopen frozen G0, G1, G2, G3, or G4 bytes.

## D-G5-01 (recorded): wasm admission is version 14, and the unknown probe is 15

Version 13 is `0013_runtime_successor_ready` (G4R). The plan's O-2 rule not to take a used number assigns wasm admission to version 14, step `0014_wasm_admission`, catalog `depends_on (1, 7)`. `G5_REQUIRED_VERSIONS` is G4R's set plus 14. Profiles `g1` through `g4r` keep their previous sets. The unknown-version probe in the G1 negative matrix, `test_contracts.py`, and the G4R successor static check is 15 (`0015_unknown`). Version 6 stays deferred and unregistered. This was accepted before implementation.

## D-G5-02 (recorded): the G1 `v29/wasm` directory predicate is semantic

The old static check refused the tree when `v29/wasm` existed. S0 replaced that filesystem predicate with the rule that the `g1` profile still loads exactly versions 1..5 and does not load versions 9, 13, or 14. `wasm_registrar_present` stays false for `g1` because that profile drops step 14 before the registrar flag is set.

## D-G5-03 (recorded): `artifact_admission_rules` is not granted to PUBLIC

Section 5.1 says the rules function is a public read of constants. Section 5.2 says `REVOKE ALL FROM PUBLIC` on every new function. The implementation follows 5.2. EXECUTE is granted to `v29_readonly`, `v29_loader_admin`, `v29_migration_admin`, `v29_wasm_executor`, and `v29_cordis_executor`. The role audit locks that set.

## D-G5-04 (recorded): T7 cannot store a mutated parser

The plan's T7 row says an owner mutation of the parser coordinate is refused by the CHECK and the recomputed context digest, and that require is denied. The admission row is append-only, so the owner UPDATE raises `55000` before the CHECK runs. A fresh INSERT with a non-singleton parser raises `23514` on `artifact_admissions_profile`. The stored approved row therefore stays `approved`. A require envelope that presents the context digest of the mutated parser is `denied` with `admission_digest_mismatch`. The append-only trigger was not weakened to manufacture a stored mutation.

## D-G5-05 (recorded): approval identity and schema grants that the sketch did not spell out

`grant_seq` is stored because the approval uuid5 formula needs it. A re-approval after revoke is a new row; the partial unique index still allows one active row. `v29_cordis.installs.approval_id` already existed, so the "no other approval column" check is scoped to `pgagent_wasm`, and `approved_by` exists only on `wasm_artifact_approvals`. `v29_wasm_executor` did not have `USAGE` on `v29_cordis`. The wasm step grants that usage. `schema_v1.sql` was not edited. Cordis approval checks use local copies of the uuid5 and section-closed helpers, and the context CHECK stores the singleton digest, so those checks do not need EXECUTE on the wasm helpers.

## D-G5-06 (recorded): the regression command needs `--through`

`tools/check_g3_regression.py` requires `--through`. The closeout runs `uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full`. That is the S0..S8 prefix, the frozen G1/G2 block, and the aggregate suite. A bare `--full` exits 2 before any gate runs.

## D-G5-07 (closed): two G5 gates still bind the retired v1 resolver digest

`test_g5_expected_contract.py`, `test_g5_admission.py`, `test_g5_trust_chain_matrix.py`, and `test_g5_resolver_pin.py` use the pinned resolver manifest/binary (`d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`). At the time of recording, `test_g5_role_audit.py` and `test_g5_approval.py` still read the historical spike v1 resolver at `v29/.scratch/g5-spikes/dig-surface/runs/carrier-final-1/builds/v1/target/debug/v29-dig-surface-resolver-v1` and asserted its digest `fc713059c8b061d7cbba5ddfbdc52fdef54e470efa247d354707ebaf96a70a78`; they built admission envelopes with that digest. The step 14 SQL only requires `resolver_digest` to be 64-hex and does not compare it with `resolver_manifest.json`, so the gates passed. This was a gate-side pin gap, not a SQL change; the executor trust chain must compare the envelope `resolver_digest` with the pinned manifest before any guest entry.

**Closed (2026-12-26, commit `059d3a788d242d4b089f49cc9595121c8f81d19d`):** `test_g5_role_audit.py` and `test_g5_approval.py` now use `resolver_pin.pinned_resolver_binary()` and `resolver_manifest.json`; the manifest integration metadata lists both gates. The D-G5-07 closure dual-round rerun (round-1 and round-2, `uv run --frozen`, all commands exit 0) gives role-audit `cases=339; live=true` and approval `cases=71; live=true`; both rounds agree. The remaining SQL constraint is unchanged: step 14 checks only `resolver_coordinate = parser_coordinate` and a 64-hex `resolver_digest`; the executor trust chain must compare `resolver_digest` with the pinned manifest before guest entry. Evidence: `docs/reviews/v29-g5-admission-dual-reproduction-2026-12-26.md` and `v29/.scratch/g5-admission-dual-repro/`.
