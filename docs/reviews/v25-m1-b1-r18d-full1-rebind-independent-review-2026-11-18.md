# v25 M1/B1 r18d full1 rebind independent review — 2026-11-18

**FAIL**

Blocking: `full-equivalence-controller-red`, `prepare-order-state`.

I independently reviewed the r18d full1 rebind at `2026-11-18T18:02:04+08:00`. The review was read-only except for this report, its companion JSON, and a private scratch under `prompt-exports/` that has been deleted; no builder, PREPARE, launch, PG, provider, or Git write was performed. The review was dispatched on the premise that PREPARE had not run for r18d and that no launch existed. The package is byte-exact in all the places checked, and the production live-producer path passes. Two blockers prevent a PASS: the changed test's full equivalence controller is red at the A4 fixture, and PREPARE had already run at 17:48:51-17:49:16 while the review was in flight.

## r18c failure and preservation

The consumed r18c run had 278/278 commands, 4,143.9 s, validator exit 1. Its first `sql_witness_controls` sample carried the masked `a4_witness_control_reason:parameters-lf-True`; the frozen `m1_a4_contracts.py:959-966` discards the guard `ContractError`, so the dirty limb was unknown. The governing record is `docs/investigations/v25-m1-b1-r18c-full1-a4-source-controls-failure-2026-11-18.md` (**4,409 B / b025f2ac899008a44ca9f595150af48b094d401764d68d70c8c437133da1d0a5**).

The r18c run key logs are intact: `guardian/batch/sql-witness-controls/1/input-log` and `a4-server-log.txt` are both **5,945 B / 8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f**; `owner/launcher-failure.json` is **524 B / 4b78a804cb6d14acd6ab9cc69a9085175748902836223b7f7453fe1491a72fa2**; `guardian/launcher-failure.json` is **68 B / f4c3f8c6a1bd75f711188c308bda93ef76b99cb4399e72518f7f2d43dc7733f3**. The r18c run-01 has **28,675 files** and the 4.3G lane is present.

The preceding lane seals are intact: r18b **16/16**, r18c **16/16**, r17j **16/16**. All three W2AB references match: `W2AB-run_a4.txt` **1,569 B / 486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2**, `W2AB-run_prior.txt` **1,550 B / 03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568**, `R4-A4-EXPECTED-INVERSE-v2.txt` **1,525 B / 6ec44b98b99d2899b29c27a94cebd59d5d2fd501706b96810eb1cab4a45524e6**. `prompt-exports/v25-m1-b1-w1r-20261114-01/SOURCE-PINS.json` is **1,929 B / 6e345b3c0452e7e28420b8226ea54fc53a409c54a06ff7a4ca742b436baad134**; its regression row is **27,337 B / 7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8**.

The r18c review's companion JSON (`docs/reviews/v25-m1-b1-r18c-full1-rebind-independent-review-2026-11-18.json`, **58,053 B / d933118849ce01e192ae8b1df1419bd51909e12830dd7a892a8ffb38f86b8e23**) records an 84-entry interval inventory. Every file entry matches on size, SHA-256 and mode; all 84 entries match on mode; 83 of 84 also match on mtime/ctime. The only metadata change is the r18c `lanes/full1` directory (mtime/ctime `1794988104942425265` -> `1794988888515033257`), caused by the later r18c run evidence being added; no r18c file byte changed. The r18c package and seal are 16/16.

## Exact source delta and reorder proof

The r18b-qualified source is **751 files / db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903** (`CANDIDATE-SOURCE.json` **96,028 B / f3f4bda2e4165293892fe1f8739925372dafecbac91540a720e5e2746ab323dc**). The r18d candidate is **752 files / c2e9c645ed3c7a0c6a0d21dc6842474a10787296492b407f95fd4f2e78263d4e** (`CANDIDATE-SOURCE.json` **96,162 B / 130c48037b1a7e3c6c7d39d8c50851a71b4bde3ee64bf7ca0d4e6c02a0b3886e**).

The delta is exactly one added file, two changed files, zero removed files and **749 unchanged**; all **752 rows** were recomputed from disk with zero mismatches, the aggregate was reproduced by `sha256(canonical(records))`, and the B1 manifest expansion reproduces the 752 rows and the aggregate.

| Row | Old | New |
| --- | --- | --- |
| `v25/harness/m1_b1_e11_preflight.py` | absent | **4,320 B / e8f7304633fad064d361e42d690a8d3c078762f13a8f99d69d556f5fd8545b06** |
| `v25/harness/m1_b1_a4_source_controls.py` | 8,072 B / 7cc6928cd5289aa61454046fd338eb4ab4c00d246fb994288414ca712eba2805 | **8,491 B / 62a47bc2c8d43a238637a0e109575a4be877c4bc967799bcd4b908c4c20b8569** |
| `v25/tests/test_b1_a4_source_controls_equivalence.py` | 21,475 B / 8994319b255b30909cead5a7d44f2b948a2df41409226d944bc04749ee96a0ca | **26,860 B / 827f7799f0a5473f0ea88ad32c9d21ee9d036356527eb7d38d0c2824c8c28459** |

The frozen A4 module is unchanged at **106,670 B / f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58**. The B1 regression module remains byte-identical at **27,337 B / 7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8**, and its `run_a4` bytes remain exactly `W2AB-run_a4.txt` at **1,569 B / 486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2**; the preflight is not inside `run_a4`. `run_prior` remains exactly **1,550 B / 03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568**. The R4 receipt confirms `run_a4_only_approved_unique_statement: true`, `inverse_whole_function_exact: true`, `run_prior_exact: true`, `full_child_started: false`, `B1_release: false`.

The `source_controls` producer order in A4 is `claim_boundary_controls`, `copy_order_controls`, `repair_controls`, `int_limit_controls`, `bootstrap_retention_controls`, `held_commit_controls`, `sql_witness_controls`, `evidence_namespace_controls`, `sql_call_projection_controls`, `install_source_controls`. The B1 order is `sql_witness_controls`, `evidence_namespace_controls`, `claim_boundary_controls`, `copy_order_controls`, then the same remaining six and the same tail. The producer set, producer call text and result field set are identical; the non-producer remainder is identical after removing the single preflight; the preflight sits immediately after `document = case_plan()` and before `sql_witness_controls`. `copy_order_controls` is exact AST-equal to the A4 function after normalizing only the declared `copy_source` seam (signature, `source` branch, `validate_workspace` branch). The only production call is `copy_order_controls(store, copy_source=copy_source)`; the other producers are imported A4 function objects.

## Preflight safety

`e11_entry_preflight(store)` reads the suite's `_state()`, `_evidence_native_inputs()`, lock/active/fatal state and the native profile. It calls no E11 writer and assigns no signal, trace, profile, GC, asyncgen or thread state. Its only side effect is one new store record, `a4-e11-entry-before-source-controls.json`, written before `require(not dirty, ...)`; a clean gate therefore proceeds exactly through the reordered producers. The static test's `static_rehome()` returns `PASS_STATIC_REHOME_ONLY` for the exact order above, and the production live producer returns `PASS_UNMODIFIED_NON_PG_PRODUCERS` twice.

## Full equivalence controller (red)

The prescribed command as written (clean `env -i` without the six XDG/UV keys) fails before any child at `test_b1_a4_source_controls_equivalence.py:359` with `KeyError: 'XDG_CONFIG_HOME'`. I reran with `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_DATA_HOME`, `UV_OFFLINE=1`, `UV_NO_SYNC=1` and `UV_NO_ENV_FILE=1`; that reached the child stage. The observed statuses were:

```text
PASS_STATIC_REHOME_ONLY ['case_plan', 'sql_witness_controls', 'evidence_namespace_controls', 'claim_boundary_controls', 'copy_order_controls', 'repair_controls', 'int_limit_controls', 'bootstrap_retention_controls', 'held_commit_controls', 'sql_call_projection_controls', 'install_source_controls']
{"pg_executed":false,"status":"PASS_UNMODIFIED_NON_PG_PRODUCERS"}   (twice)
ContractError: eq_child_terminal:A4
ContractError: b1_a4_e11_entry:before-source-controls:native_profile
```

There is no final PASS line. The A4 original-default path completed; the A4 new-default path exits 1 at `m1_b1_a4_source_controls.py:51` -> `m1_b1_e11_preflight.py:76` -> `m1_a1_identity.py:30`, with `dirty == ['native_profile']`. The controller aborts with `ContractError: eq_child_terminal:A4`. The B1 fixture is not reached; its `new-explicit` path calls the same preflight and has the same absolute-profile mismatch.

The cause is structural: `SQL_EVIDENCE_NATIVE_PROFILE` hardcodes the production ROOT, while the private A4/B1 fixtures compute `_evidence_native_inputs()` under `.rev-r18d-eq/fixtures/<kind>`. The test's own docstring acknowledges that private A4 roots cannot pass the frozen writer's absolute native-profile pin, but the new preflight is invoked in the fixture's new-default/new-explicit assembly and the test does not bypass it. The production live path is green; the changed test's full controller is red.

## Package, qualification and pins

The sealed set is **16/16** exact and the seal is self-excluding. The package manifest is **26/26**, `STATIC-READ-PINS` is **55/55**, and `INDEPENDENT-ACCEPTANCE-INPUTS` is **27/27**; all rows match disk. The Q r18d qualification is **12/12** exact, including `CANDIDATE-SOURCE.json` 96,162/130c48, `QUALIFICATION-REBIND-R18D.json` 3,581/5be598, `R4-REBIND-RECEIPT.json` 1,746/beb4a7, `SOURCE-DELTA.json` 1,949/b3a7c8, `SOURCE-RECHECK.json` 1,356/53bf1e, `RESERVE-DELTA-CHECK-R18D.json` 972/f372bb, `CANDIDATE-CLOSURE.json` 1,562/ad367c, `QUALIFICATION-RESULT-R18D.json` 2,847/2a88ac, `R4-INPUTS-R18D.json` 4,042/6a76b0, `r4-rebind.py` 6,359/c7e936, `FORMAL-B1INPUTS-CAPTURE-R18D.json` 1,214,883/ac5bfd and `FORMAL-EXTERNAL-IDENTITY-R18D.json` 1,093,609/370584. The R4 receipt's `binding_inputs_sha256` is `6a76b02e06b9b5c97e85d4baf3cb1057ee84c8ed7eb30c1fa5acbcb9d2cd8f81`, and its `formal_combined_qualification_sha256` is `2a88ac15f4b61c97df3de39027efbe978a68467ff9122d2b5dc9a4cf0077d68c`.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| LITERAL-SPEC.json | 137,986 | 697a11b5bd8de0f62493c3aa0d6b3b02be2abdfb6a3c4defdc1a66a0d3c36090 |
| ROOT-OWNED-VALIDATION.py | 21,653 | 7609ba3b05c3f67028bd3cc7620279abad417d8caca51e49f8d775cdf53cf0da |
| PACKAGE-MANIFEST.json | 8,747 | 2026ddc421139ed54449b7cc5f733ac9191c499afe32d3ce97543d99a16a68aa |
| UPSTREAM-INPUTS.json | 3,509 | e39b36f631ee93ebe865054db7d18e050ecec1fa0d13e2448b36877e719c684a |
| SEAL-R18D.json | 5,575 | 88fd339833c3b2bb13cafda44259197e14c924017d6a0804ac02f7e7bb259a8a |

The validator embeds the new aggregate exactly once and contains no `r18c` or `r17j` literal; it does not invoke the equivalence test. The spec pins `source_aggregate == c2e9...` and `source_count == 752`, and the validator's inline pin matches. `STATIC-READ-PINS[17]` is still `m1_b1_outer.py` at **68,919 B / add9111815564ed98861c8683baf6f6f7f9c1c33cea04d04f9bde8af52258179**; `STATIC-READ-PINS[27]` is still `m1_b1_regression.py` at **27,337 B / 7fc464...**. `INDEPENDENT-ACCEPTANCE-INPUTS` row 0 is that same payload and row 10 is that same regression module.

The lane now contains **51 files**: the 16 sealed members (14 under `L`, 2 at `P`), `SEAL-R18D.json`, and 34 PREPARE outputs (`preflight-01` 10, `preflight-02` 10, `preflight-03` 13, `ROOT-RELEASE.json` 1). `L` alone has 48 files. `ROOT-RELEASE.json` is **2,900 B / e43ebec584973c7e45c002360cd33b3062c1e879720ded0736f71f74fd08552b**; `preflight-03/FROZEN.json` is **22,190 B / 9aade039b55e0cf31c96ec63103d9ef169daf3cfeb2f7197225230f5df46c287** and records `free_bytes == 19,142,676,480`. The seal and delta still say `prepare_executed: false`; that is a build-time label, not the current state.

The spec has one `PENDING` string, in `original_campaign_history.PG_owner = NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE` (`explanatory_only: true`), and two `r18c` literals: `campaign_retry_of` and the `r18c_source_refresh` lineage block that points at the **r18b** Q. The active `r18d_source_refresh` block points at the r18d Q. The `r17j` literals occur only in the preflight raw `GIT-BEFORE.porcelain.raw` files; there is no active `r18c` or `r17j` pin. The Q rebind itself still says `PENDING_INDEPENDENT_AND_ROOT`; its result is `SOURCE_REFRESH_R18D_FORMAL_CAPTURE_PASS_NOT_ACCEPTANCE` and its R4 is `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`.

## Current admission and owner home

At `2026-11-18T18:02:04+08:00`, available space was **18,873,450,496 B** on device **16777229**. Subtracting the **2,478,190,592 B** reserve leaves **16,395,259,904 B**, exceeding the 13 GiB gate (**13,958,643,712 B**) by **2,436,616,192 B**. HEAD is **324ca7396b7f72ce5de8555766162bed618a630f**, branch **v25/m1-b1-closeout-2026-11-15**, UID **501**. The PREPARE FROZEN observed **19,142,676,480 B**.

`L/owner-home` and its `cache`, `config` and `data` children are all **0700**, absolute/resolved, with **zero files**; no `run-01` exists. `preflight-01` (17:48:51-53), `preflight-02` (17:49:05-06), `preflight-03` (17:49:13-16) and `ROOT-RELEASE.json` (17:49:16) were created while this review was in flight, not by this reviewer.

Scope: `builder_executed=false`; `prepare_executed=false` by this reviewer (PREPARE was observed to have run externally); `launch_executed=false`; `launch_authorization_granted=false`; `business_acceptance=false`; `pg_executed=false`; `provider_executed=false`; `root_owned_validation_executed=false`; `carrier_executed=false`; `tests_executed=true`; `git_write=false`.

## Non-blocking discrepancies

1. **Command-recipe env gap:** the exact clean-`env -i` command omits the XDG/UV keys and fails at `KeyError: 'XDG_CONFIG_HOME'` before any child. Adding the keys reaches the child stage. This is a review-command gap, not a lane defect.
2. **Historical `PENDING` and proposal status:** the spec's only `PENDING` is the explanatory `original_campaign_history` field; the PREPARE explicitly excludes that block from its active-spec PENDING check. The Q rebind's `PENDING_INDEPENDENT_AND_ROOT` is a proposal label; its result and R4 are capture/predicate passes, and the root adoption is `adopted: true`. The independent part is not granted because this review is FAIL.
3. **Historical `r18c`/`r17j` labels:** the spec's two `r18c` occurrences are the retry explanation and the r18b lineage block; the raw `git status` includes untracked r17j paths. None is an active pin, closure or runtime root; the validator has zero `r18c`/`r17j` literals.
4. **Stale seal/delta flags:** `SEAL-R18D.json` and `R18D-DELTA.json` say `prepare_executed: false` and `flags.prepare_authorized: false`; those were accurate at 17:47, before the 17:49 PREPARE. The seal's 16 rows remain exact; the 34 PREPARE outputs are outside the seal. `SEAL-R18D` still correctly says `launch_executed: false`, `r18c_mutated: false` and `parent_run_01_untouched: true`.
5. **r18c directory metadata:** the r18c `lanes/full1` directory mtime/ctime changed when the 4.3G run/preflight evidence was added after the r18c review; all 84 inventory file bytes/modes and the r18c seal are unchanged.
6. **Unreproduced r18c trigger:** two throwaway fresh-process probes did not reproduce the first-sample `a4_witness_control_reason:parameters-lf-True` mask. The preflight is a diagnostic safeguard, not a proven fix; the reorder is the disposition-mandated change. The frozen writer's `ContractError` mask remains, so the dirty-limb blind spot is reduced on entry but not proven eliminated.

## Residual risk and disposition

The source delta, reorder, preflight read-only behavior, sealed package, manifest, static pins, acceptance rows, Q chain and preservation are exact, and the production live producer is green. The changed test's own full controller is red at the A4 fixture because the new preflight's absolute native-profile check is not fixture-safe; the production path is not the failing path. Separately, PREPARE had already run at 17:48:51-17:49:16, so the review-before-PREPARE order stated in the task was not satisfied, `SEAL-R18D`/`R18D-DELTA` carry stale `prepare_executed: false` labels, and `ROOT-RELEASE` asserts `current_controls_independently_accepted: true` before this independent review. No launch (`run-01`) exists, and no launch or business acceptance is granted here.

**Disposition: FAIL; blocking: [full-equivalence-controller-red, prepare-order-state].** Fix the fixture/preflight interaction and rebind to a fresh pre-PREPARE lane before certifying the source change. The package is otherwise byte-exact and the r18c/r18b/r17j/W2AB/SOURCE-PINS evidence is preserved.
