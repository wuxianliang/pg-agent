# v29 foundation-v2 candidate correction — Session C-5 report

Date: 2026-12-17  
Scope: Session C-5 / WI3 only — frozen controlled migration revalidation, final c5-r1 package regeneration, and final reporting.

## 1. Controlling result

- Frozen preconditions were explicitly evaluated before execution; the recorded decision was `execute_once_permitted`.
- The migration revalidation was **executed exactly once** as run id `c5-wi3-r1`.
- Raw harness process exit: **0**
- Raw harness overall: **`pass`**
- Packaged outcome: **`pass` as candidate mechanism evidence only**
- Positive cases: **2/2**; negative cases: **5/5**; total cases: **7/7**
- Scratch cluster lifecycle: **7 created / 7 destroyed**, balanced
- Input binding before/after: **unchanged**
- `credit_emitted:false` remains controlling.

This result is not signoff, not a gate pass, not foundation-v2 credit, not G2+ credit, not migration authorization, and not production authorization. It is digest-bound candidate mechanism evidence for one frozen input revision and one consumed run id only.

## 2. Frozen c5-r1 input binding

The following identity was recomputed before execution and again after final packaging. Both recomputations matched exactly:

| identity | value |
|---|---|
| scope id | `fv2-candidate-worktree-scope-c5-r1` |
| input-bundle rule id | `fv2-input-bundle-c5-r1` |
| scoped worktree digest | `034f999bec63fb72e7885c0e78f1af49a67c48797ca30d4361a438bb30dda00d` |
| input bundle digest | `f33784a74ada9c498bba3b672940f7a11a852a4fd4585544fbf11bda8d7b4b7a` |
| validator implementation digest | `57a9f31c2347795e299e23bf98b78ab356dabea346a4181ddf9c18107cd52179` |

Frozen implementation-input digests:

- harness sha256: `bf0dbe5dfbcd2d54c72a9dbb708c6e31910da6f159668c1583f027a3e30396b1`
- final migration schema sha256: `0e89813b88c1817cac1dde3d35d0f0f9ecc72500a3e30a607540095fe91b4314`
- fixture manifest digest: `2abe1d84e9f413c7d7fc84c3dd619a58f5e15ea19333aec2eb6f4fd6302a72f9`

The c5 input bundle contains 99 file rows/paths. Generated c5 package artifacts are outside the frozen scoped-input identity under the digest rules; final recomputation after packaging still matched all three controlling digest values above.

## 3. Precondition evaluation and red-regression limitation

Precondition decision artifact:

- `v29/validation/candidate/c5-wi3-precondition-evaluation.c5-r1.json`
- sha256: `f9659f797083162ed84352758a2fbf44c33c589d12b3bf8bef1c81ef6b27d2da`
- `all_preconditions_pass:true`
- `execution_decision:"execute_once_permitted"`
- `credit_emitted:false`

The WI2 static regression `v29/tests/test_fv2_validation.py` is honestly red:

- command: `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py`
- cwd: repository root
- exit: `1`
- stdout sha256: `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`, 0 bytes
- stderr sha256: `6a439f8fd7c5be23df3dd39bb05fc92855b2c25d41a72f0cdf5b0c86d811655a`, 2910 bytes
- canonical result digest: `7800bf3797913423f9fbe7b9c6a13891c9e2cf69c4480e3275082a1711b81b25`

Cause and provenance:

- the immutable historical evidence-index skeleton expects old README digest `61060169a8c54105333ff1206591f54ceece08af2d8a065de3aeef9bb8be10b2`;
- current user-controlled README bytes hash to `3f81430fe814e10dbab464c891c74291b04b10146715eb7fde9881be74bc5f90`;
- the transition was caused by user-controlled commit `ded4b63b318d93944a3a06319ae6879c07291dd8`;
- current `v29/migrations.py` sha256 is `d7822cfbf9a9b6673ac483f645d1222dddfa3ad414445f5f2e7701c62dc6e9fe`;
- README row 10 remains `continued_not_closed`.

The WI2 provenance addendum records that the first c5 packaging attempt failed closed because user-controlled bytes changed during execution; the second packaging attempt started after those bytes and verified input unchanged before/after. WI3 did not overwrite, revert, reclassify, or hide that provenance.

Under PRE-C5-007/PRE-C5-022, this red regression was judged not to invalidate the migration-specific frozen input because it was honestly packaged, reproduced, and the frozen c5 migration input recomputation remained exact. It is carried as a limitation throughout this report and the generated package.

## 4. Migration execution

Exact public command form, cwd, and output digests:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/fv2_final_migration_revalidation_harness.py --run-c5-final --expected-worktree-digest 034f999bec63fb72e7885c0e78f1af49a67c48797ca30d4361a438bb30dda00d --expected-input-bundle-digest f33784a74ada9c498bba3b672940f7a11a852a4fd4585544fbf11bda8d7b4b7a --expected-validator-digest 57a9f31c2347795e299e23bf98b78ab356dabea346a4181ddf9c18107cd52179 --run-id c5-wi3-r1 --report-root '<redacted>'
```

- cwd: repository root
- run id: `c5-wi3-r1`
- attempt count: `1`
- retry occurred: `false`
- exit code: `0`
- stdout sha256: `335a2bc00dccd64a60507c6de7b6e0b40df30e5912f81703705cf7343a38ccfb`, 555 bytes
- stderr sha256: `6a6a5adb8a982ac063648ccc36295fef90e88ddc811bfbca80f05c4664822250`, 312 bytes; digest-only uv environment warning/noise
- canonical result digest: `a7a681c0363217b724289f1c145b96b17fe7086d669ce63d557b4dfca73f9422`
- final migration evidence digest: `164d915427de4931ddfba23220854204fef3b16ae65749c3772b88ab3d24fa3c`
- raw private evidence sha256: `8d4a8c7388f6a89089c974e6565a81f3ca71ecaee74b0fd81ad9182a01f917f6`
- raw private evidence length/mode: 132983 bytes, `0o600`, retained; private path intentionally not copied into public artifacts

Input mutation state was `unchanged_before_after`; post-run worktree and input-bundle digests equal the frozen pre-run values.

Environment scrub proof:

- enforcement state: `enforced`
- input key count: 67
- retained key count: 10
- removed key count: 57
- removed forbidden key count: 15
- forbidden surviving count: 0
- forbidden class counts: api 13, auth/key 12, connection 1, token 1
- forbidden surviving class counts: `{}`
- key names copied: false; key values copied: false
- proof digest: `01964ce6fccec94c562c0d62ac0bca09317dada2ed2b2e4ecb4e56e6d22730a0`

This scrub proof is internally self-consistent machine evidence, not independent third-party verification.

## 5. Exact migration case outcomes

| case | pass | classification | outcome/refusal | unintended durable write measurement |
|---|---:|---|---|---|
| `MIG-C5-POS-APPLY` | true | operation_success | success / none | `not_measured` |
| `MIG-C5-POS-REPLAY` | true | operation_success | success / none | measured count 0 |
| `MIG-C5-NEG-MISSING-DEPENDENCY` | true | expected_refusal | refused / `missing_dependency` | measured count 0 |
| `MIG-C5-NEG-UNKNOWN-VERSION` | true | expected_refusal | refused / `unknown_higher_version` | measured count 0 |
| `MIG-C5-NEG-DIGEST-MISMATCH` | true | expected_refusal | refused / `digest_mismatch` | measured count 0 |
| `MIG-C5-NEG-OBJECT-WITHOUT-MARKER` | true | expected_refusal | refused / `object_without_marker` | measured count 0 |
| `MIG-C5-NEG-MARKER-WITHOUT-OBJECTS` | true | expected_refusal | refused / `object_missing` | measured count 0 |

The positive APPLY `not_measured` state is intentional fail-closed behavior: expected first-apply writes cannot currently be separated from unintended durable writes inside the same invocation. It is not treated as proof of zero writes.

## 6. Scratch cleanup and preservation

- clusters created: 7
- clusters destroyed: 7
- per-case cleanup balanced: true
- scratch lifecycle balanced: true
- `v29/.scratch/pg` entries after the run: zero
- `c5-wi3-r1` PostgreSQL scratch entries remaining: zero
- pre-existing scratch top-level entries, excluding the newly retained report parent: 29
- pre-existing scratch listing sha256 before and after: `32126005ded1bdaf83e6c2c7191ee69efc556757721818a304dfcc0010a4a16d`
- pre-existing scratch entries were preserved

The retained per-run report directory contains the raw evidence file; captured stdout/stderr files are retained beside it in the scratch report parent. A transient WI3 package-generation driver also remains in that ignored scratch parent for audit continuity. Private absolute paths are intentionally redacted from public artifacts.

## 7. WI2 ordinary/static evidence reused in the final package

These are prerequisite candidate-input or historical regression evidence only; none emits gate credit.

| evidence artifact | command | exit | canonical result digest | stdout sha256 / bytes | stderr sha256 / bytes |
|---|---|---:|---|---|---|
| contracts | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py` | 0 | `f0b3697481ffe6118a7e70e268e6bd71b8369d346cac298b10d25d7278f56c2d` | `5da6feb3a14e1c0d3ccca87fd70cc567dda11ffccdd27e49ebc7fa2f393dd0ca` / 692 | `62c05dd9809ecd6cfcf4eb18d754874631c7ed09f4981b572de15a8c7748ed22` / 176 |
| G1 vector runner | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py` | 0 | `f28343e02273dfeb0f38c6236e6160965f84311329a36ba10c866f81189ed5fc` | `df497821cafd93d890f316a1d11748e6a153efee705e35b82d36bd1d8fb45199` / 146 | `a7e62ea6d50982585ab7a267c10125babc43962b7507f25f727b7be141fcb1e4` / 176 |
| session default | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py` | 0 | `ecf474562b94b4a71a64b827eec33be6e401e510d70617d87d15bc056b2f5783` | `703ec7e292b60cc4bb0e9c4c04c9822ece761811d9537b0bff2f64be8f96b173` / 72 | `8bd187069faaea7f5b948e659f687db48734d287d839b75d8e981d93f903d6c4` / 176 |
| session g1-r structural | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r` | 0 | `c04faf16e41337bd8400920728945dee59ade9520b33164bed95595ead115dcc` | `ba4e89b76c1083d34daf2765ccdc3582b89c2ee50ff7605143ebfad5f983f4c9` / 74 | `441930f91493a1ca9b36f35fc32dcbd192e66ac6e55ba2f607d9f79a3e764c30` / 176 |
| fv2 validation regression | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py` | 1 | `7800bf3797913423f9fbe7b9c6a13891c9e2cf69c4480e3275082a1711b81b25` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` / 0 | `6a439f8fd7c5be23df3dd39bb05fc92855b2c25d41a72f0cdf5b0c86d811655a` / 2910 |
| non-file/scope-matrix static check | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys` | 0 | `f0510cb2e22d6f7fdbff5b32cf95fcc4a7e571283bc39a5a8c03b7fea4fdbd00` | `026bdc721ac9da7414d19a7a55a8ccbbb39431a80c4d40a215352e91224e43d2` / 878 | `bf3f96a8901c9ddc7215d3d33bbf7b0ed797a6dc7c0d270d796dd481414283bd` / 176 |

All commands used cwd = repository root.

## 8. Final package validation

The final package validation command was:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate v29/validation/candidate/foundation-v2-candidate-manifest.c5-r1.json v29/validation/candidate/g1r-mechanism-acceptance-input.c5-r1.json v29/validation/candidate/recomputable-evidence-index.c5-r1.json v29/validation/candidate/c5-final-migration-mechanism-revalidation.c5-r1.json
```

- cwd: repository root
- exit: `0`
- overall validation: valid
- stdout sha256: `72b32d5ae0864a9c527144749bcb8415af97dbbbd63dd68d27957c512636052e`, 4795 bytes
- stderr sha256: `00995b7bdd68a0d7729787e2ac40455627f638019d78557e784f36285529c8c3`, 176 bytes
- canonical result digest: `326323de95165cd484c68bfe6f787465491ff2c07a8a7764f449f002f48be87b`
- validation boundary: manifest, acceptance input, evidence index, and the dedicated final migration artifact; scope coverage and packaging manifest are non-schema companions

Exactly one canonical final migration artifact exists:

- `v29/validation/candidate/c5-final-migration-mechanism-revalidation.c5-r1.json`

The forbidden duplicate/non-controlling companion `v29/validation/candidate/c5-migration-mechanism-revalidation.c5-r1.json` does not exist.

## 9. Artifact inventory and sha256

| artifact | sha256 |
|---|---|
| `v29/validation/candidate/c5-input-inventory.c5-r1.json` | `a383777c7c6c8a198ec7e49436bfcee2d469290e4bb4c81c1a7935ab6067c0fb` |
| `v29/validation/candidate/c5-input-bundle.c5-r1.json` | `5bcf84add283dc6d598ef0a6e20dce0bcd20c27c6aa0b744a9bfe3f0e0f881b3` |
| `v29/validation/candidate/c5-wi1-correction-design.c5-r1.json` | `6bb270d1203cd01458a4a3e9d14546fe32ddbf8695363bb73bfe76826e9c4f56` |
| `v29/validation/candidate/c5-migration-revalidation-preconditions.c5-r1.json` | `23e16248a37de74c72cd1e402a0b632c138f9810c0c49fa36953e7529535c0a6` |
| `v29/validation/candidate/c5-vector-receipt-coverage-decision-inventory.c5-r1.json` | `9266e2cfd8e671e290255b910a261c62335a4901aa386a18758aeafdc553aa70` |
| `v29/validation/candidate/c5-wi2-implementation-freeze.c5-r1.json` | `2eb8ebb46db25e184939b15fdbd1c0af818dbf862bd48da0e041ec5eaadd0c2d` |
| `v29/validation/candidate/c5-wi2-evidence-packaging-manifest.c5-r1.json` | `17806b6fe6aa24869791d6c836fe369cd5942dc8aaeb9a3885a227c94df6c8ac` |
| `v29/validation/candidate/c5-wi2-implementation-freeze-evidence-binding-addendum.c5-r1.json` | `a7010c16199ff7ad40b9bdc05bce413c2446b15ec5ddf4469a95f7fc681fa8f0` |
| `v29/validation/candidate/c5-wi2-input-provenance-addendum.c5-r1.json` | `1fc6467592ad0d87b95c12631655650c1263ce6f9dc3a82e68872453bc60b02a` |
| `v29/validation/candidate/c5-packaging-negative-matrix.c5-r1.json` | `d6456d912969c6ca6fe0827bce58864a85961f3dec174d756974cf5d011e684f` |
| `v29/validation/candidate/c5-packaging-negative-matrix-substitution-supplement.c5-r1.json` | `c9df962667a52f5786574f6166ca94e2bb71ff79760685cfa359574135535cb6` |
| `v29/validation/candidate/c5-ordinary-regression-evidence-contracts.c5-r1.json` | `4e5566148428cbee76cac44129c3acacd58384def856b3d734f0001a7e047ef2` |
| `v29/validation/candidate/c5-ordinary-regression-evidence-g1-vector-runner.c5-r1.json` | `d67a87bc27d7d2571ea80ea9f302ac435e8625fce02baca58ebe86475fd0b450` |
| `v29/validation/candidate/c5-ordinary-regression-evidence-session-g1-default.c5-r1.json` | `86951285878ea0b77d16200df132a808cfafcb301b2c166f4dd76f38d1297e2f` |
| `v29/validation/candidate/c5-ordinary-regression-evidence-session-g1-r-structural.c5-r1.json` | `86bb583ed36c85d0212d9361467c693349b7a4a9a47fb9170b5ff71b26f953f8` |
| `v29/validation/candidate/c5-static-validation-evidence-fv2-validation-regression.c5-r1.json` | `e26b984eaccab8538111f36b1ce62ebb91717807b5fc2e06103179b8e3b6ab3c` |
| `v29/validation/candidate/c5-static-validation-evidence-non-file-keys-scope-matrix.c5-r1.json` | `9749cf6e4abe424698a9e25505d647927960873cfbe278e34dcff8ebf173c0bc` |
| `v29/validation/candidate/c5-wi3-precondition-evaluation.c5-r1.json` | `f9659f797083162ed84352758a2fbf44c33c589d12b3bf8bef1c81ef6b27d2da` |
| `v29/validation/candidate/c5-final-migration-mechanism-revalidation.c5-r1.json` | `01d0a4e816e692e7d189cae64a89e4a8cf40678d497702eb09ea18d7fb95e98c` |
| `v29/validation/candidate/foundation-v2-candidate-manifest.c5-r1.json` | `db8cbfb59e5fb1d24cf78f91e33e914452d351bcb1548b10a90953000d17994a` |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.c5-r1.json` | `dec7a0990da3c70aaf824d55e80884f676eeb1affb36de676d530905d542da17` |
| `v29/validation/candidate/recomputable-evidence-index.c5-r1.json` | `086b8cb0a91bd79c1f1349b6186dcb5493eddfc297c4d071aa1da6f2172eb808` |
| `v29/validation/candidate/c5-scope-matrix-coverage-final.c5-r1.json` | `003717a1e6c7317442cc53ac4957a8613158a21be275f8d551f0f57a7903235b` |
| `v29/validation/candidate/c5-static-validation-evidence-final-package.c5-r1.json` | `27d897aa21873cd1c393177c1208371e32a3f82f473472c9a36e73aa32304b5e` |
| `v29/validation/candidate/c5-packaging-manifest.c5-r1.json` | `a8446118d3b5dd94ac83a9b7d87b203a9329025a7c6135e4606a1712b773d305` |

## 10. Baseline decision §12.1 item 1–7 status

The item numbering and titles follow the C-1 report without redefining the requirements.

| item | status after C-5 | reconciliation |
|---|---|---|
| 1. baseline manifest/profile static validation | **partially closed; not complete** | The c5-r1 manifest is schema-valid in final package validation, uses the exact c5 scoped input binding, and participates in a clean digest-direction check. End-to-end signoff/supersession validation remains open because signoff/supersession machine artifacts do not exist and no signoff is claimed. |
| 2. foundation-v2 profile positive/negative evidence | **not_proven** | The final vector universe/partition and receipt/coverage payload remain missing. No final foundation-v2 vector evidence artifact exists. |
| 3. non-file artifact keys | **technically closed as candidate-input shape; no credit** | The acceptance input contains exactly the two required non-file entries, both closed, and package validation passes independent recomputation. This is packaging/recomputation evidence only and emits no gate credit. |
| 4. MIG-DRYRUN mechanism verification | **final-candidate mechanism evidence pass within stated limits; no credit/authorization** | Historical retry-1 remains exact-input historical evidence only. The c5 final mechanism run executed once as `c5-wi3-r1`; raw and packaged outcomes are pass. This is candidate mechanism evidence for the frozen input only, not signoff, gate pass, credit, migration authorization, or production authorization. Positive APPLY unintended-write measurement remains intentionally `not_measured`. |
| 5. G1-R scope-matrix full regression | **ordinary subset reusable; full scope-matrix package not_proven** | The c5 ordinary contracts/session commands are digest-bound and green; the vector-runner rerun is historical-only. Full scope-matrix closure remains incomplete; README row 10 remains `continued_not_closed`; vector/payload gaps remain; the fv2 validation regression is honestly red. |
| 6. `g1r_mechanism_acceptance` input package | **schema-valid candidate input; aggregate not_proven** | The c5 acceptance input validates and uses the dedicated `final_migration_revalidation` companion binding with binding state `bound`. The aggregate remains `not_proven` because vector/payload inputs are missing and README/scope-matrix gaps remain. |
| 7. independent review input completeness / recomputability | **improved but not_proven** | The c5 evidence index validates and many source bindings recompute locally. Exact one-shot migration evidence is intentionally unrecomputable under the consumed run id; vector partition is missing; host/toolchain execution is non-hermetic; README binding drift remains recorded as stale. |

## 11. Evidence classification

### Reusable within stated limits

- c5-r1 scoped input identity, input inventory/bundle, freeze, precondition, and packaging-manifest artifacts: reusable as exact input bindings for this correction session only.
- c5 ordinary regression evidence for contracts, session default, and session g1-r structural: reusable as digest-bound prerequisite candidate-input evidence, not gate credit.
- c5 static non-file/scope-matrix validation evidence and final package validation evidence: reusable as offline shape/provenance validation, not migration execution evidence.
- c5 final migration revalidation artifact: reusable as candidate mechanism evidence for the exact frozen c5-r1 input and consumed run id only.
- c5 schema family, validators, negative matrix, candidate manifest, acceptance input, evidence index, and scope coverage companion: reusable as candidate packaging inputs subject to explicit unresolved items.

### Historical-only

- MIG-DRYRUN retry-1 report/raw/harness identities remain exact-input historical mechanism evidence only.
- G1/G1-R receipt/coverage/conformance/matrix/deviation materials remain historical-only for foundation-v2.
- c1/c2/c3/c4 candidate packages remain immutable historical session artifacts and are not current c5 identity.
- c3/c4 final migration revalidation evidence remains historical diagnostic evidence only.

### Explicitly `not_proven`, missing, or limited

- vector universe/partition/receipt/coverage payload: missing / `not_proven`
- full scope-matrix regression package: `not_proven`
- independent review input completeness: `not_proven`
- README row 10: `continued_not_closed`
- c5 fv2 validation regression: honestly red, not represented as pass
- positive APPLY unintended durable writes: intentionally `not_measured`
- exact c5 migration evidence: unrecomputable under the consumed one-shot run id

## 12. Limitations and non-claims

- No network or provider access was used.
- No production, managed, persistent, manual, or live target was used.
- Scratch cleanup was limited to newly created disposable scratch clusters; pre-existing entries were preserved.
- Host OS, executables, installed wheels, and external/copied PostgreSQL toolchain provenance are outside repository scope; copied-tree verification is not a hermetic supply-chain proof.
- Environment scrub proof is internally self-consistent machine evidence, not independent third-party verification.
- Public artifacts intentionally omit private absolute paths, DSNs, hosts, ports, secrets, connection values, prompt/content/reasoning, and business data.
- This session does not claim owner signoff, supersession, gate pass, migration authorization, foundation-v2 credit, G2+ credit, production readiness, or final vector/receipt/coverage closure.
- Even though migration packaged outcome is pass, it is candidate mechanism evidence only.
- `credit_emitted:false` remains controlling throughout.

## 13. Remaining blockers

1. Final foundation-v2 vector universe/partition and receipt/coverage payload contracts remain missing.
2. README row 10 remains `continued_not_closed`; the immutable historical README digest mismatch remains a red static regression limitation.
3. Full scope-matrix regression packaging remains incomplete.
4. Signoff and supersession machine artifacts remain absent.
5. Host/toolchain environment is non-hermetic and environment proof is self-consistent rather than independently witnessed.
6. Exact one-shot migration evidence cannot be recomputed under consumed run id `c5-wi3-r1`.
7. Positive APPLY unintended writes are not separately measurable under the current mechanism; only exact state convergence and replay/negative measurements are evidenced.

## 14. Follow-up recommendations

1. Freeze or explicitly defer the final foundation-v2 vector universe/partition and receipt/coverage payload contract before any credit-bearing evaluation.
2. Resolve README row 10 and the immutable historical digest drift in a future explicitly authorized revision; do not rewrite c5-r1 evidence.
3. Complete full scope-matrix regression packaging rather than inferring it from ordinary/static evidence.
4. Create any future migration revalidation only under a new input revision and fresh run id; never reuse `c5-wi3-r1`.
5. If positive APPLY write attribution is required, specify and implement a real expected-write exclusion measurement in a future revision; do not silently treat `not_measured` as zero.
6. Improve independent environment/toolchain provenance if credit-bearing review requires more than self-consistent scrub evidence.

## 15. Operational constraints observed

No implementation, tests, schemas, migration code, SQL, README, WI1/WI2 artifacts, c1-c4 artifacts, or historical artifacts were edited during WI3. No git staging, commit, push, worktree operation, network access, or provider access was used. Generated candidate artifacts were written append-only with exclusive creation; no prior evidence was overwritten.
