# V29 foundation-v2 candidate closure — Session C-3 WI3 final report

Date: 2026-12-17  
Work item: Session C-3 WI3, conditional final migration revalidation and final package reconciliation  
Result: **final migration revalidation executed once and is `not_proven`; final schema/digest validation is valid; acceptance aggregate remains `not_proven`; `credit_emitted:false` everywhere**

This report is evidence reconciliation only. It is not owner signoff, not a gate pass, not foundation-v2 credit, not G2+ credit, not migration authorization, and not production/manual/managed/persistent/live-target authorization.

## 1. Executive outcome

The frozen WI2 input binding was recomputed twice before execution and again after execution without mutation:

| identity | value |
|---|---|
| scope id | `fv2-candidate-worktree-scope-c3-r1` |
| input rule id | `fv2-input-bundle-c3-r1` |
| scoped worktree digest | `4116f2040325642f935752175cbd7b09dd9babad68634ff9ff313966fe30c269` |
| input bundle digest | `11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3` |
| validator implementation digest | `2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3` |
| harness path | `v29/tests/fv2_final_migration_revalidation_harness.py` |
| harness raw sha256 | `2474c5aca5863c93f5fe2c6cfbefbafe43b50ef94140aea55f50a8b92365ae1f` |
| fixture manifest digest | `90f622ee5247c324df8e82542f7ea1085c457d0c50bd941a9bea5298c0ff2306` |

The final migration harness ran exactly once. It exited 1 with public state `not_proven`: positive cases 0/2, negative cases 1/5, clusters created 7, clusters destroyed 7, cleanup balanced. It was **not retried**, and no scoped implementation file was edited after the freeze.

The final direct validation command exited 0 with `valid:true` and `direction_errors:[]`. This means schema/digest/direction validity only. The same output records acceptance aggregate `aggregate_input_state:"not_proven"`, `blocking_unresolved_items:3`, `closed_non_file_entries:2`, and `missing_current_regression_entries:0`.

## 2. Preconditions, harness inspection, and scratch state

Read-only preconditions passed before execution:

- WI1 design inputs matched their pinned sha256 values exactly.
- The three frozen input digests and the harness sha256 matched the accepted WI2 freeze.
- The exact case matrix in the harness matched the WI1 precondition matrix: 2 positives (`APPLY`, `REPLAY`) and 5 negatives (`missing_dependency`, `unknown_higher_version`, `digest_mismatch`, `object_without_marker`, `object_missing` for marker-without-objects).
- Static inspection confirmed actual future ScratchCluster socket-path preflight using the harness run id/labels, a 100-byte limit including NUL, exact server version/target confirmation logic, exclusive mode-0600 raw-evidence creation, retention/mode reporting, and cleanup in `finally`.
- The maximum computed future socket path length including NUL was 84 bytes.
- `v29/.scratch/fv2-c3-final/c3-wi3-r1` was absent before execution. Its parent was absent and was created mode 0700. `v29/.scratch/pg` had no entries before execution and no entries after execution. No pre-existing scratch object was deleted.
- Relocatable PostgreSQL input binaries required by the pre-existing disposable-scratch implementation were present. They were copied only into newly created disposable scratch clusters.

Transparent environment limitation: the frozen harness contains a `scrub_environment` helper but does not invoke it. WI3 therefore executed the harness from an externally scrubbed parent environment, removing sensitive key classes before exec and copying no key values into evidence. The migration layer separately invokes PostgreSQL child binaries with a scrubbed environment. This is recorded as a harness/packaging limitation, not patched under the frozen c3 input revision.

Post-run recomputation matched the same scoped worktree, input-bundle, and validator implementation digests. Scratch cluster roots were balanced away; the private report root and raw evidence were retained. Raw evidence facts only: sha256 `ddc9c7b5136004aba8135efe1937c0b4a93364e330a8dac9666998e1057e39e1`, byte length 6788, mode `0600`, retained. No private absolute path, DSN, connection value, secret, provider material, business data, host value, or port value is copied here.

## 3. Controlled migration execution

Exact commanded shell form:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/fv2_final_migration_revalidation_harness.py --run-c3-final --expected-worktree-digest 4116f2040325642f935752175cbd7b09dd9babad68634ff9ff313966fe30c269 --expected-input-bundle-digest 11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3 --expected-validator-digest 2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3 --run-id c3-wi3-r1 --report-root v29/.scratch/fv2-c3-final/c3-wi3-r1
```

Execution capture facts:

| field | value |
|---|---|
| cwd class | repository root |
| exit code | 1 |
| timeout | false |
| stdout sha256 / bytes | `5912b3572baf8549bf9c4b9ef2015e1f1cdf512c4f0258eb318d32a38d4f5e1c` / 528 |
| stderr sha256 / bytes | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` / 0 |
| public state | `not_proven` |
| canonical result digest under `v29.foundation-v2.migration-revalidation-result.v1` | `479bd0ef8255abf6063d48cf8c81dcb12af7c0d0ce816fa44634f0b5d3e99ae4` |
| execution capture artifact, private/non-scoped | `prompt-exports/v29-c3-wi3-r1-execution-capture.json`, sha256 `7e80bdd2ec19de8c991232c02d5d1c744b4f48f3ade7ca37bc1aed60c07f26f2` |

Exact case outcomes:

| case | pass | observed outcome/refusal/detail | unintended durable writes | lifecycle |
|---|---:|---|---:|---|
| `MIG-C3-POS-APPLY` | false | `error` / `unrelated_error` / `ProgrammingError` | 1 | created, target confirmed, stopped, destroyed |
| `MIG-C3-POS-REPLAY` | false | `error` / `execution_error` / `MigrationConfigurationError` | null because setup did not complete | created, target confirmed, stopped, destroyed |
| `MIG-C3-NEG-MISSING-DEPENDENCY` | true | `refused` / `missing_dependency` / `orchestrator_fail_closed` | 0 | created, target confirmed, stopped, destroyed |
| `MIG-C3-NEG-UNKNOWN-VERSION` | false | `error` / `execution_error` / `MigrationConfigurationError` | null because setup did not complete | created, target confirmed, stopped, destroyed |
| `MIG-C3-NEG-DIGEST-MISMATCH` | false | `error` / `execution_error` / `MigrationConfigurationError` | null because setup did not complete | created, target confirmed, stopped, destroyed |
| `MIG-C3-NEG-OBJECT-WITHOUT-MARKER` | false | `error` / `execution_error` / `MigrationConfigurationError` | null because setup did not complete | created, target confirmed, stopped, destroyed |
| `MIG-C3-NEG-MARKER-WITHOUT-OBJECTS` | false | `error` / `execution_error` / `MigrationConfigurationError` | null because setup did not complete | created, target confirmed, stopped, destroyed |

The canonical result is preserved exactly. It contains an anomalous non-list `applied_versions` value in the final marker-without-objects row, apparently indicating corruption in the harness result construction/capture path. WI3 did not repair, hide, or reinterpret that anomaly; it is part of the digested `not_proven` evidence.

Because the positive apply itself errored, the replay and four fixture-dependent negative cases generally failed while constructing their version-1 fixture state. That is not a negative-case pass. Only missing-dependency failed closed with the exact expected refusal class.

## 4. Final c3-r2 artifact inventory

All files were created with exclusive creation; no c1/c2/c3-r1/WI2 artifact was overwritten.

| final artifact | raw sha256 | canonical/domain digest where applicable |
|---|---|---|
| `v29/validation/candidate/c3-migration-mechanism-revalidation.c3-r2.json` | `7f442991f24908a0879e342670cf3a6419788fe184b76c3827fd3654fe2f3e57` | migration result `479bd0ef8255abf6063d48cf8c81dcb12af7c0d0ce816fa44634f0b5d3e99ae4` |
| `v29/validation/candidate/foundation-v2-candidate-manifest.c3-r2.json` | `0fb6d7d1ab8fcef39b774581400ddc56cae126570ff756c5ecb16664baa32694` | manifest `1195581031067f851e97f5e2c755c070a6478c7cb9594fd97b4c539feb62b50b` |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.c3-r2.json` | `a2056ed3697c98aafb845cdca03ca479cd8615675ef674642cfcb33342ed0357` | package `ecff7b0dcbd68b44a1530193b2ab0193f71a100866b3fc545e0ac72e07ec2a9b` |
| `v29/validation/candidate/recomputable-evidence-index.c3-r2.json` | `2a17502407c4ec9258bb993f6c8159fa9dd6219cd64d132007cbd4c6fa2dbdce` | index `9671c97b033004f703be51a516633a46468add08ce48bd70a40fcc3d1b5c969d` |
| `v29/validation/candidate/c3-scope-matrix-coverage-final.c3-r2.json` | `3682609b4454ebba6101f2c21c843279dc124b08d1689747526f282dce8495ba` | n/a — non-schema packaging artifact |
| `v29/validation/candidate/c3-static-validation-evidence-final-c3-package-validation.c3-r2.json` | `9ecf155e98b74c488cd8407c2ac4b4a8ab92d9592251dcb3e382ba3ce9d8c95b` | static result `5589260c04f10b1d6d252d57042fd78c0c736fdb54c1f2a38089dd214104f506` |
| `v29/validation/candidate/c3-packaging-manifest.c3-r2.json` | `4b6f503c2b169846ca6d59a5095eaa1c82a2d5568aabe1f429470d9d0214ec9d` | n/a — inventory/non-evidence artifact |

The standalone migration artifact contains the exact argv, cwd class, exit code, stdout/stderr sha256 and byte lengths, frozen input binding, harness and fixture digests, canonical result and digest, exact case outcomes/refusal classes, cluster create/destroy counts, cleanup proof state, raw evidence sha256/length/mode/retention, `evidence_class:"mechanism_evidence"`, credit `candidate_input/foundation-v2`, `transferable_to_g2_plus:false`, `credit_emitted:false`, limitations, and non-claims.

Important schema limitation: the existing acceptance schema has `mig_dryrun` for historical retry-1 and no dedicated field for final-candidate migration revalidation. WI3 did **not** misuse `ordinary_regression_evidence` and did not pretend that the acceptance schema binds final migration evidence. The final representation is therefore the standalone machine artifact plus the evidence-index entry. This is an explicit C-4 schema/packaging gap.

## 5. Final validation evidence

Exact validation command:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate v29/validation/candidate/foundation-v2-candidate-manifest.c3-r2.json v29/validation/candidate/g1r-mechanism-acceptance-input.c3-r2.json v29/validation/candidate/recomputable-evidence-index.c3-r2.json
```

Observed twice with identical public output digest: once inside final packaging and once as a read-only confirmation.

| field | value |
|---|---|
| exit code | 0 |
| stdout sha256 / bytes | `db12f8150975f10da0c9ea06dba2889e64187bac3701f2952ec92adc19a70d67` / 4433 |
| stderr sha256 / bytes | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` / 0 |
| `valid` | true |
| `direction_errors` | `[]` |
| document validity | manifest true; acceptance true; evidence index true |
| acceptance aggregate | `not_proven`; blocking unresolved items 3; closed non-file entries 2/2; missing current regression entries 0 |
| index state counts | `missing:1`, `stale:1`, `unrecomputable:1`, `not_attempted:0` |

Finalization orchestration command, non-scoped and not evidence of correctness:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python prompt-exports/v29-c3-wi3-finalization-helper.py write
```

It exited 0; stdout sha256/bytes `7f8bad70116bd4ea0725af5fc582cb022289157da1d96108585ff4b29601155e` / 7599; stderr sha256/bytes `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` / 0. Helper raw sha256: `774126965fff1f86acf570dbf3ecdf6b3bda731286d4e881b37d87ce491d0391`. The helper is deliberately outside the frozen scoped input set and is recorded as a non-scoped packaging limitation.

## 6. WI2 c3-r2 input/evidence artifacts reused without rerun

No ordinary regressions were rerun in WI3 because the scoped inputs did not change. WI2 negative-matrix coverage remains 24/24 (`total_cases:24`, `pass_count:24`, `fail_count:0`), canonical matrix digest `f9f85072da5ef2c680a0dca96a94240a79c343f4fa420888508ab47780a7764c`. Offline validation regression remains `cases=569`.

| WI2 artifact | raw sha256 | canonical/digest fact |
|---|---|---|
| `c3-input-bundle.c3-r2.json` | `8498869f3a582e7d9efaed9f43f86dddea06203034b19425dfc2d9333a9eff6d` | input bundle `11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3` |
| `c3-packaging-negative-matrix.c3-r2.json` | `759f684814c07514547e4ef08c8454a458ee0693109d13247da4b355adafc2e7` | `f9f85072da5ef2c680a0dca96a94240a79c343f4fa420888508ab47780a7764c` |
| `c3-historical-lineage.c3-r2.json` | `5433bd9c4886759074d28bf084bd67e7fc65707c7b9b10bf58070d88cd7b3516` | lineage `d73e8048224b7ce975b8714ba0a0eabb280f3912963004a0d663a053d725e14f` |
| `c3-vector-partition-state.c3-r2.json` | `f93d81ff0076f0eddcea8d17f5294b0e48e3228c94fca33c8eda5695565da527` | explicit missing/not_proven state |
| `c3-accepted-deviations.c3-r2.json` | `30a5b385efbc1114817b43a5109b81ccd77724446408eadc59356351911d7acc` | explicit empty accepted-deviation set |
| `c3-scope-matrix-coverage.c3-r2.json` | `2b93e0d8571d24f7e9d0f3e0598b2ff6b2af0453f33b2439b9c512c39c1d118d` | WI2 pre-final reconciliation superseded by final coverage artifact |
| `c3-ordinary-regression-evidence-contracts.c3-r2.json` | `b67263562747f6639e8cdef1478c8c9e99fbb5aa7129b7ed29da854015e6be6c` | `b7467a9eb27c961ff62d4347dada02cb9931061fbea735bd344e89184224160d` |
| `c3-ordinary-regression-evidence-g1-vector-runner.c3-r2.json` | `ef31641ea3d815a5878079159dcc154a1f3b68443ac747cd690c2b853f4d3031` | `96efb9b5adc22119bb02b1cba06c391a4603a70b79adb607466af28379833cd3` |
| `c3-ordinary-regression-evidence-session-g1-default.c3-r2.json` | `b9c6d4fcc681d3bf0505c6a2c69eb9d4a221197c678e2b8c404c494326ae9391` | `40d29e63d969a8f089ad5ce3b05ed48f4b7e4e46dd7d2596c47f09cf939cfabe` |
| `c3-ordinary-regression-evidence-session-g1-r-structural.c3-r2.json` | `f9abced3696f371c0ffd2bafd04437f5d1f2590935e3e4a6037c10a3b4bcfa55` | `5477df4c7321a79c256eaaa0afbed0d6b813f472b2087eb0f0a10580a5f5ad52` |
| `c3-static-validation-evidence-fv2-validation-regression.c3-r2.json` | `e5469a80552d2ef663b4074e9e1b2cc1a15c38706911874c3626506e0e42ba80` | `401c67e908fefcf43b38b919ca2750026c803159e4d34f9ef27017b1190640ca`; cases=569 |
| `c3-static-validation-evidence-non-file-keys-scope-matrix.c3-r2.json` | `f6c35360065f4850de95c1374af925382ac5045ac638ae2cc6468d8ee310fc90` | `77ca8b104d984bf3d04822f6ece0118e9aceb05a1ca2fb7c24ce9179d095a236` |
| `c3-static-validation-evidence-c3-package-validation.c3-r2.json` | `5917462bc4cd9c61c3905d4a49f2aed750e511bf10469866ce099be6da89f09e` | `85b470df1f74a986b1eecde5cbc78b5e527bcf5256c2daa4a6f4dd41d4c2e5ca` |
| `foundation-v2-candidate-manifest.c3-wi2-r2.json` | `0708ebef3a429c33663601d1fe803391fb0c5d7533439f1ebbdd8afa113ba9ac` | manifest `1e5fecd472c61e22fe532469768db3702790ab6d8bae7b46642b0852b7557b70` |
| `g1r-mechanism-acceptance-input.c3-wi2-r2.json` | `f0e2cea4bbe89e66c36901f3fc103921a6fa4b09e16d4c7361ad4668876a4473` | package `6c25faa7305d89bcd9290451f916ae239c058606720ea4e490e64fba2a04bd01` |
| `recomputable-evidence-index.c3-wi2-r2.json` | `dc1bec807dcaa2fe91a83927ede7bea1efe8b003a11f29c857a10c4b109a6c1e` | index `e1b2b45e80ea6dcc201d5c17e46ef7d3c77b88a5c170b7d8a12bf778c76219e3` |

WI2 command-output facts, reused as input-bound evidence rather than rerun:

| lane | exit | stdout sha256/bytes | stderr sha256/bytes |
|---|---:|---|---|
| `test_contracts.py` | 0 | `5da6feb3a14e1c0d3ccca87fd70cc567dda11ffccdd27e49ebc7fa2f393dd0ca` / 692 | empty hash / 0 |
| `test_g1_vector_runner.py` | 0 | `df497821cafd93d890f316a1d11748e6a153efee705e35b82d36bd1d8fb45199` / 146 | empty hash / 0 |
| `test_session.py` | 0 | `703ec7e292b60cc4bb0e9c4c04c9822ece761811d9537b0bff2f64be8f96b173` / 72 | empty hash / 0 |
| `test_session.py --profile g1-r` | 0 | `ba4e89b76c1083d34daf2765ccdc3582b89c2ee50ff7605143ebfad5f983f4c9` / 74 | empty hash / 0 |
| `test_fv2_validation.py` | 0 | `26f0398ff23e29ddd3318a4f80fc1de8c23dfa04ddd5a93e1fc1db189b081649` / 70 | empty hash / 0 |
| `check-non-file-keys` | 0 | `026bdc721ac9da7414d19a7a55a8ccbbb39431a80c4d40a215352e91224e43d2` / 878 | empty hash / 0 |
| WI2 `validate-c3-package --c3-revision r2` | 0 | `dcc2a4cb97c3b3723b200fadd8026fd28c053ca17f6b74f3294ba2bbe894f286` / 178 | empty hash / 0 |

The empty stderr sha256 is `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` in every row above.

## 7. Protected-file verification

The following protected inputs/artifacts were rehashed and preserved byte-identically. Presence of a row here is a hash observation, not evidence of correctness or credit.

| protected file | raw sha256 |
|---|---|
| `foundation-v2-candidate-manifest.skeleton.json` | `966a6e3af95133662cc266da2e05a8c73ff6836a4ab1057383f538dfdf36e14f` |
| `g1r-mechanism-acceptance-input.skeleton.json` | `590ecffcc32694d1c1d71dfc03b5f829851f31f35b46fd3fc77ff1af0c92e5f7` |
| `recomputable-evidence-index.skeleton.json` | `0d2c131f81eb304cc002fb7c97838e47aed995a8204f337dc5a6b911a33382d9` |
| `docs/reviews/v29-fv2-candidate-prep-session-c1-report-2026-12-16.md` | `b643185c030606cd48a218603d4783a9c1508d81b0a45a25505e6fa80ae5c994` |
| `docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md` | `9b99e857cc00ba0e258cc41c79240d3852d40b48c89c1f58b9043b8c03c4565c` |
| `foundation-v2-candidate-manifest.c2-r1.json` | `40f9cf8942844804396d57fc5d583828750f03e893ba5e3197db629ede1be03b` |
| `g1r-mechanism-acceptance-input.c2-r1.json` | `d1c96d7d2ef27793332a8b82f7ca6ccdad13fbe39336d2ab1c124921dca45c36` |
| `recomputable-evidence-index.c2-r1.json` | `a8eadae9edadbe960a5789e4c55fd346b9238ecb6e7e44e188144874d40bc75e` |
| `uv.lock` | `12659559e6c275ee642be9fb93585556537a5529b2cbf68850db99a48ec942e9` |
| `foundation-v2-c3-final-input-closure-design-2026-12-17.md` | `1ee98991977b363004e01161fdaac637e3a4ff9223e2bbd8c1b8c1216684a5b9` |
| `c3-input-inventory.r1.json` | `73de43195ad0192c9bdcb6436fa0ba59a5fb71610b1fb3ccf68d0d3a83c8f3ec` |
| `c3-scope-matrix-row-inventory.r1.json` | `36e63795a98065e3eb1a8a944e9dac7d919bc4e717e45abd46713cead9aa4bc3` |
| `c3-migration-revalidation-preconditions.r1.json` | `d1872847b8aa11fd95a3bd2597dc0ebda01f6d077918a794498508d37dc6a58f` |
| `c3-accepted-deviation-design.r1.json` | `75100d5baa5ce34dc652342b3625f3524dc9aef6113be458417e739bb0e04af5` |
| `c3-wi1-input-gap-inventory.wi1-r2.json` | `56350bc329312075c8a97bcdf16e451a1ac8d64b5f4f8a9bc889c7732f72bce7` |
| `c3-wi1-scope-matrix-row-inventory.wi1-r2.json` | `865b465aec86ee120e3ffa967a07929e9f7e8ab6edddce4ca7f4b6b67aebdcb6` |

Preserved failed/superseded c3-r1 WI2 artifacts remain present. Key hashes include: input bundle `7600f71323b44dce8d51cfa9a9d1fc4cfed86b41f558d15e7313fe89cb64130e`; manifest `84d3fdd4d1fa4b146e40ee60b778940424ec6b491f245d85fdf212b0df3a3695`; acceptance `2f8514823555d03e2fde520171eb1a623b2c2f802575aafdbaeb509e3564b1b7`; index `8bf7b187a7136611855946102bfe60789e9bfbd8e6075c22d2d0092685f0e043`; packaging manifest `750cbac7f1948370b1b25ebfd00af32d260d0d0633b22826bb390b99dacf71b9`; failed validation evidence `b6c32a6231c5e410cf648665de716e66e2d02a0942962b92cf2fd05e41be0d36`. These artifacts are preserved as superseded historical/failed revision evidence only.

Why c3-r2 is the final revision: the first WI2 c3-r1 attempt is explicitly failed/superseded. Its package-validation evidence exited 1 because validation expected a packaging manifest path that was not yet present in the non-circular checked set, and its input/validator digests are not the accepted frozen c3-r2 binding. WI2 corrected the packaging boundary and regenerated the c3-r2 revision without overwriting c3-r1. WI3 therefore uses only the accepted c3-r2 freeze and treats c3-r1 as preserved history, never as current evidence.

## 8. Scope-matrix reconciliation

Final coverage artifact: `v29/validation/candidate/c3-scope-matrix-coverage-final.c3-r2.json`, raw sha256 `3682609b4454ebba6101f2c21c843279dc124b08d1689747526f282dce8495ba`. Aggregate remains `not_proven`.

| row | inclusion | classification | final closure/proof state | evidence binding |
|---:|---|---|---|---|
| 1 | include | final_candidate_revalidation_required | migration evidence bound, outcome `not_proven` | final migration artifact |
| 2 | include | final_candidate_revalidation_required | migration evidence bound, outcome `not_proven` | final migration artifact |
| 3 | include | needs_new_rows_or_evidence | vector partition/payload missing, `not_proven` | static validation regression reference only |
| 4 | include | ordinary regression rows | prerequisite evidence bound, not credit | contracts |
| 5 | include | ordinary regression rows | prerequisite evidence bound, not credit | contracts + G1 vector runner |
| 6 | include | ordinary regression rows | prerequisite evidence bound, not credit | both session profiles |
| 7 | include | ordinary regression rows | prerequisite evidence bound, not credit | contracts |
| 8 | include | historical_only | current rerun bound as historical regression, credit none | G1 vector runner |
| 9 | include | ordinary regression rows | prerequisite evidence bound, not credit | both session profiles |
| 10 | include | needs_new_rows_or_evidence | README-specific static evidence missing, `not_proven` | none |
| 11 | include | historical_only | fixed historical provenance, credit none, `not_proven` | none |
| 12 | exclude | needs_new_rows_or_evidence | exclusion boundary static evidence only, `not_proven` | validation regression |
| 13 | exclude | needs_new_rows_or_evidence | exclusion boundary evidence only, `not_proven` | session profiles |
| 14 | exclude | ordinary regression rows | exclusion boundary ordinary evidence only; no modification permission | contracts |
| 15 | exclude | ordinary regression rows | exclusion boundary ordinary evidence only; no modification permission | session profiles |
| 16 | exclude | needs_new_rows_or_evidence | exclusion boundary static/ordinary evidence only, `not_proven` | validation regression + contracts |
| 17 | exclude | final_candidate_revalidation_required | migration evidence bound boundary-only, outcome `not_proven`; no production/manual target evidence | final migration artifact |

## 9. Baseline decision §12.1 items 1–7 updated status

| item | Session C-3 final status |
|---|---|
| 1. baseline manifest/profile static validation | **partially closed; schema/direction validation now green for the final c3 package, but lifecycle closure remains open.** The final manifest/acceptance/index validate with no direction errors. Historical lineage is represented as derived historical lineage, owner-signoff and supersession schemas exist as schema inputs, and accepted deviations are an explicit empty set. No owner-signoff artifact, receipt/coverage payload, or external supersession entry exists, so end-to-end lifecycle validation remains incomplete. |
| 2. foundation-v2 profile positive/negative evidence | **still unresolved/not_proven.** The evidence envelope and credit matrix are validated offline, but the final foundation-v2 vector partition and receipt/coverage payloads remain missing. No final evidence artifact can be invented from the G1 5/8/35 partition or G1-R v3 artifacts. |
| 3. non-file artifact keys | **candidate-package closure improved but prerequisite-only.** The final acceptance output records 2/2 closed non-file entries and zero missing current regression entries. Negative matrix coverage is 24/24. This is candidate input only, not gate credit. |
| 4. MIG-DRYRUN mechanism verification | **final-candidate revalidation attempted and `not_proven`; remains blocking.** Retry-1 remains historical exact-input evidence only and unrecomputable. The new c3 run executed once, cleaned up 7/7 clusters, and failed the case matrix (positive 0/2, negative 1/5). It is mechanism evidence of the exact outcome, not a pass. |
| 5. G1-R scope-matrix full regression | **17/17 rows represented, but full proof remains `not_proven`.** Ordinary/static rows are bound as prerequisite evidence; historical/excluded rows are not inflated; rows 1/2/17 now bind final migration evidence with a `not_proven` outcome; vector/README/historical gaps remain. |
| 6. `g1r_mechanism_acceptance` input package | **schema-valid final input package; aggregate remains `not_proven`.** The final package validates structurally and in digest direction, but still has 3 blocking unresolved items. Its `mig_dryrun` field remains historical retry-1 only; final migration evidence is external to that schema field because no dedicated field exists. |
| 7. independent review input completeness / recomputability | **improved but still incomplete.** Exact c3 scoped/input/validator digests are fixed, final artifacts are hash-inventoried, the evidence index is internally consistent (`missing:1`, `stale:1`, `unrecomputable:1`, `not_attempted:0`), and ordinary/static evidence is input-bound. Completeness is still blocked by the missing vector partition/payload, migration `not_proven`, retry-1 unrecomputability, README drift/provenance, environment non-hermeticity, and the schema representation gap. |

## 10. Evidence reuse classification

Reusable as candidate input within exact limits:

- c3-r2 ordinary regression evidence for contracts, G1 vector runner, and both session profiles; exact input-bound executions only.
- c3-r2 static validation evidence for offline validation regression, non-file/scope-matrix recomputation, and WI2 package validation.
- final direct validation evidence for the three final schema artifacts; schema/digest/direction validity only.
- final migration standalone artifact as honest `not_proven` mechanism evidence for the exact c3 frozen input and single execution.
- final scope-matrix coverage artifact as a reconciliation map only.

Historical-only or superseded:

- G1/G1-R signed or candidate historical artifacts, including G1-R v3 receipt/coverage identities; credit none for foundation-v2.
- MIG-DRYRUN retry-1: exact-input mechanism evidence, harness bytes unavailable, unrecomputable, never final-candidate evidence.
- failed-run-1 and c3-r1 WI2 artifacts: diagnostic/superseded history only.
- c2 candidate artifacts: byte-preserved previous revision/provenance, stale as current c3 identity.

Explicitly `not_proven` or missing:

- final migration mechanism case matrix;
- foundation-v2 vector partition and receipt/coverage payload;
- scope rows 1, 2, 3, 10, 11, 12, 13, 14, 15, 16, and 17 as proof rows (several have boundary or prerequisite evidence but remain not proof);
- owner signoff, gate pass, foundation-v2 credit, G2+ credit, production/managed/manual/live-target authorization.

Final-candidate revalidation requirements that remain:

- a future corrected implementation/input revision must create a new freeze and a distinct run id/report root before any migration rerun;
- final vector universe/partition and receipt/coverage contracts must be authoritatively frozen before payload evidence can exist;
- schema work must add a dedicated final migration evidence representation instead of overloading historical `mig_dryrun` or ordinary regression evidence.

## 11. Remaining gaps and C-4 recommendations

1. Investigate the positive apply `ProgrammingError` from first principles under a new work item/input revision. Do not mutate the frozen c3 implementation or retry under `c3-wi3-r1`.
2. Fix or redesign the harness result-construction defect that produced the anomalous non-list `applied_versions` value in the final row; preserve the c3-wi3-r1 corrupted evidence byte-identically.
3. Make environment scrubbing explicit and enforce it in the harness or specified launcher contract under a new freeze; the current helper is dead code and WI3 used external scrubbing as an orchestration control.
4. Add an acceptance-schema field or companion schema for final-candidate migration revalidation, including exact case outcomes, cleanup proof, raw-evidence references, and explicit not-proven states. Do not reuse `mig_dryrun` or ordinary regression fields.
5. Freeze the foundation-v2 vector universe, partition rule, receipt payload contract, coverage payload contract, validation separation rules, and c3/c4-bound execution evidence requirements.
6. Close or explicitly continue the README-specific row-10 evidence gap and keep README drift as provenance rather than a hidden deviation.
7. Produce no signoff or supersession artifact unless separately instructed; when in scope, validate the full manifest → evidence/acceptance/index → signoff → external supersession direction without cycles.
8. Treat host OS, executables, installed wheels, pgembed/PostgreSQL binaries, time, and process environment as non-hermetic limitations unless a future scope explicitly captures them.
9. Preserve all c1/c2/c3-r1/c3-r2 WI2/c3-wi3-r1 artifacts byte-identically; future packaging must append new revisions rather than overwriting.

## 12. Explicit non-claims and operational boundary

This session did not access network/provider services, production targets, managed targets, persistent targets, manual targets, or live targets. It did not perform destructive cleanup outside newly created disposable scratch clusters. It did not rerun ordinary regressions because the inputs did not change. It did not stage, commit, push, force-push, or modify git history. It did not overwrite or delete c1/c2 artifacts, WI1 inputs, c3-r1 failed artifacts, c3-r2 WI2 artifacts, retry/historical evidence, or existing evidence.

Nothing in this report is or implies:

- owner signoff or human approval;
- a G1-R gate pass or foundation-v2 gate pass;
- foundation-v2 current gate credit or G2+ credit;
- migration implementation/target authorization;
- production, managed, persistent, manual, or live target authorization/evidence;
- schema_v2, version 6/7 apply, 0006 amendment, or G2 business implementation;
- a claim that the migration mechanism passed. It did not: the final c3 migration revalidation is `not_proven`.
