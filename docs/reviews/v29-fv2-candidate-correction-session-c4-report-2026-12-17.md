# v29 foundation-v2 candidate correction — Session C-4 report

Date: 2026-12-17  
Session identity: C-4 / WI2 correction + ordered c4-r2 re-entry + WI3 single final migration revalidation attempt  
Credit emitted: **false**

## 1. Controlling result

WI3 executed the frozen migration revalidation harness **exactly once** as run id `c4-wi3-r1`. No retry occurred.

- Process exit code: `0`
- Raw harness-reported overall: `pass`
- Raw positive cases: `2/2`
- Raw negative cases: `5/5`
- Clusters created/destroyed: `7/7`
- Cleanup balanced: `true`
- Pre-existing scratch preserved: `true`
- Input mutation state: `unchanged_before_after`
- Packaged migration outcome: **`not_proven`**

The distinction is deliberate. The raw harness result is preserved byte-for-byte in the canonical evidence, but it is not accepted as mechanism proof because the positive replay durable-write measurement is internally inconsistent: the fixture baseline and after-state digest are identical, while the measured write count is `97`. Inspection of the frozen output shows that the measurement used the pre-fixture baseline rather than the fixture baseline. Correction after execution was forbidden, and no retry was permitted or performed. Therefore the honest packaged result is candidate evidence of an attempted run with outcome `not_proven`, not a passed final migration mechanism proof.

## 2. Frozen c4-r2 input binding

- scope id: `fv2-candidate-worktree-scope-c4-r1`
- input bundle rule id: `fv2-input-bundle-c4-r1`
- scoped worktree digest: `de9bc113cd82ea7ef1a66c324c3ee59f57d31e731834af5a3b5f77016b8c5578`
- input bundle digest: `037a5fc69ea7fb60ab6e7228560b2be0fce2ce7e9da2ebe8670e7a041e64b653`
- validator implementation digest: `da1c436476c7db8770db3091ca9463f78de67e2cd6c28bbdb9d63333a4a0a4ea`
- harness sha256: `372e918c04c804a608b1cfb8e8906fdb3b8fdb90632c7f6d5e0998fa0274117b`
- final migration schema sha256: `c09a5424b920c617689f48e865a3a57d94f517119af1058a6effa398e1d53ca4`
- fixture manifest digest: `06a942d676c50778cbf0b6e07b63a3018d70c442b4b9055ee9541279c5526600`

Post-run recomputation matched the same scoped worktree and input-bundle digests.

## 3. WI3 preflight and execution

Preflight verified locally before execution:

- report-root parent existed with mode `0700`;
- the `c4-wi3-r1` report root was absent and not a symlink;
- all seven static Unix socket path calculations were 84 bytes including NUL, within the 100-byte limit;
- harness and schema file digests matched the frozen c4-r2 binding.

Exact command shape, with only the private report-root value redacted:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/fv2_final_migration_revalidation_harness.py --run-c4-final --expected-worktree-digest de9bc113cd82ea7ef1a66c324c3ee59f57d31e731834af5a3b5f77016b8c5578 --expected-input-bundle-digest 037a5fc69ea7fb60ab6e7228560b2be0fce2ce7e9da2ebe8670e7a041e64b653 --expected-validator-digest da1c436476c7db8770db3091ca9463f78de67e2cd6c28bbdb9d63333a4a0a4ea --run-id c4-wi3-r1 --report-root <redacted>
```

Observed process capture:

- cwd: repository root
- exit code: `0`
- stdout sha256: `9040cf1422bd202ee1d63f5f986daebe925b3907c5fd586474cb6c0df82623fd`, 555 bytes
- stderr sha256: `eca0bc610fdf8f05d4ec28cc7774ddbbc39ba92e5cdcd20d7012abe82f9630f7`, 312 bytes; digest-only uv environment warning/noise
- canonical result digest: `b5d1c610d1fc512322c5c409b7481bf75977758b0e0521315d0eb85ba08a8afe`
- final migration evidence digest: `2328b7a6e981cc9f0f9540e44f68f0252414fc54a2f470a6cd0f340062b1c0d4`

Raw private evidence:

- retained: yes
- mode: `0600`
- byte length: `132419`
- sha256: `6be0d0000d2462185511cb1f0ceedaafa16859c94fbf9f822cfb2067198e63a0`
- private path: intentionally omitted
- the run report root contains only the retained raw-evidence file after cleanup

Cleanup verification:

- clusters created: `7`
- clusters destroyed: `7`
- per-case cleanup balanced: `true`
- scratch lifecycle balanced: `true`
- pre-existing scratch preserved: `true`
- no `c4-wi3-r1` scratch cluster entries remain

Environment scrub proof summary:

- enforcement state: `enforced`
- input key count: `82`
- retained key count: `10`
- removed key count: `72`
- removed forbidden key count: `16`
- removed non-allowlisted key count: `56`
- forbidden surviving count: `0`
- key names copied: `false`
- key values copied: `false`
- proof digest: `0e3d1c9797e4cda8304ba8a7cc657d9574eb26ffb1b1a36d3f4a0bf40ae7e432`

This proof is internally self-consistent machine evidence emitted by the implementation/harness path. It is not independent third-party verification.

PostgreSQL toolchain summary:

- installation mode: copied tree verified
- copy verification state: verified
- runtime linkage state: version probe passed
- binary digests are recorded in the machine evidence; host/toolchain provenance remains non-hermetic

## 4. Exact case outcomes

All seven raw case rows have explicit fixture/invocation/outcome classification, list-valued `applied_versions`, structured redacted diagnostics, and pre-destruction PostgreSQL log capture.

| case | raw pass | classification | outcome/refusal | applied versions | write measurement |
|---|---:|---|---|---|---|
| MIG-C4-POS-APPLY | true | operation_success | success / none | `[1,2,3,4,5]` | explicitly `not_measured`; no success-derived count synthesized |
| MIG-C4-POS-REPLAY | true | operation_success | success / none | `[]` | measured `97`, but invalid because it used the pre-fixture baseline while fixture baseline and after-state are identical |
| MIG-C4-NEG-MISSING-DEPENDENCY | true | expected_refusal | refused / missing_dependency | `[]` | measured `0` |
| MIG-C4-NEG-UNKNOWN-VERSION | true | expected_refusal | refused / unknown_higher_version | `[]` | measured `0` |
| MIG-C4-NEG-DIGEST-MISMATCH | true | expected_refusal | refused / digest_mismatch | `[]` | measured `0` |
| MIG-C4-NEG-OBJECT-WITHOUT-MARKER | true | expected_refusal | refused / object_without_marker | `[]` | measured `0` |
| MIG-C4-NEG-MARKER-WITHOUT-OBJECTS | true | expected_refusal | refused / object_missing | `[]` | measured `0` |

## 5. Ordinary/static regression evidence re-used from frozen WI2 c4-r2

All commands were executed offline from repository root during WI2 c4-r2 packaging and all exited `0`. They remain bound to the same frozen input revision used by WI3.

| evidence | command | exit | canonical result digest |
|---|---|---:|---|
| contracts | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py` | 0 | `b143b38a40de22e4e210a56bcfbf814a9be9faea41ee2fbb4373a612a639351e` |
| G1 vector runner | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py` | 0 | `a3f1554d18d6422e7875885732ea6f76fd0fa9639eebc56eaed1b5bcdf268b56` |
| session default | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py` | 0 | `3df90b03a39450c9a8c7b4ec49c3f8143eb0e33431f305ded2ffb300786cb20e` |
| session g1-r structural | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r` | 0 | `f0ddce23d5ac8ad960fdcb8460f1494ffa65b7dfb1e1ba8203b1260c04c94d4d` |
| fv2 validation regression | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py` | 0 | `b380f2914f5e11b80753d5d0d1624c3bf1c909e3d78275d0d8d0247f05384d44` |
| non-file keys / scope matrix | `PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys` | 0 | `d330ff9b0bb4fd7af22f63a427b0ecea351b224dbc533c065e3fed940af642e3` |

The c4-r2 negative matrix contains 27 cases and `all_ok:true`.

## 6. Final package validation

The final schema validator command was:

```sh
PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate v29/validation/candidate/foundation-v2-candidate-manifest.c4-r2.json v29/validation/candidate/g1r-mechanism-acceptance-input.c4-r2.json v29/validation/candidate/recomputable-evidence-index.c4-r2.json v29/validation/candidate/c4-final-migration-mechanism-revalidation.c4-r2.json
```

Result:

- exit code: `0`
- valid: `true`
- direction errors: none
- stdout sha256: `917d8a3505611f1833ca952db3cb77d1ee01aa6237adc15d4a6c82231a94edcf`, 4795 bytes
- stderr sha256: `0fcf03513317d560d515b808b5641d7795e72e8968b3036e0ec30ea49b53ae11`, 176 bytes
- canonical static-validation result digest: `729b3f79dee3b0356d35d8e14cca3d22b77738745b974377c0acc48cd868d228`

This is offline schema/manual/package validation only. It does not convert the migration outcome into a pass.

## 7. Produced artifact inventory and sha256

All listed candidate artifacts are mode `0600`.

| artifact | sha256 |
|---|---|
| `v29/validation/candidate/c4-input-bundle.c4-r2.json` | `bd1c1a1aac6af718d6b1023c39ce6e994f6bf9aa607662f64cc25e416cd201f4` |
| `v29/validation/candidate/c4-packaging-negative-matrix.c4-r2.json` | `2ca9773a4293fbf4cea1fb68ac7f2e28adaf1a90fe8d257498daa2ecaac04168` |
| `v29/validation/candidate/c4-ordinary-regression-evidence-contracts.c4-r2.json` | `517ec4a57768f102da358e8f4eac0b22e2be33f9b7d5ae0c0ba4aeeb6bbee6c1` |
| `v29/validation/candidate/c4-ordinary-regression-evidence-g1-vector-runner.c4-r2.json` | `7f16c06dfb86f077b6b7f03ddba30b93c76c2b7478d5a0afb465cb36fabf7277` |
| `v29/validation/candidate/c4-ordinary-regression-evidence-session-g1-default.c4-r2.json` | `2697153a667bcddf48e0d0d466907a2ecb334bb3df0d5fce1fa5ba45668299dd` |
| `v29/validation/candidate/c4-ordinary-regression-evidence-session-g1-r-structural.c4-r2.json` | `b8d8a6e08ea818e4a70177687668051847a9c336a0f244951df99459fe22d7f3` |
| `v29/validation/candidate/c4-static-validation-evidence-fv2-validation-regression.c4-r2.json` | `5f24b0bb5007c7423059322e7e3a2d2379860831b245651f2787b71036a1002d` |
| `v29/validation/candidate/c4-static-validation-evidence-non-file-keys-scope-matrix.c4-r2.json` | `143b1fc7d4f3c8ff42f353689a86c59060fd6c00335805cbb32fe0960c656981` |
| `v29/validation/candidate/c4-wi2-implementation-freeze.c4-r2.json` | `2897fd6376018ed37b99a5113d4ba786dee71be242a28214a6818f6e5863674b` |
| `v29/validation/candidate/c4-wi2-evidence-packaging-manifest.c4-r2.json` | `7a5b0b78a20dac529b0dbc409b6443b6f890f2f13bbe574c5b3e20edb69c21bf` |
| `v29/validation/candidate/c4-migration-mechanism-revalidation.c4-r2.json` | `7991900f9afbc562fd41463b218ca8141d4311e73686b9b644e7cc4eb0417642` |
| `v29/validation/candidate/c4-final-migration-mechanism-revalidation.c4-r2.json` | `7991900f9afbc562fd41463b218ca8141d4311e73686b9b644e7cc4eb0417642` |
| `v29/validation/candidate/foundation-v2-candidate-manifest.c4-r2.json` | `4dfb2a33dc805e99b4140c819f46b72c253c60bcada1c0c6d8e4044a0da37906` |
| `v29/validation/candidate/g1r-mechanism-acceptance-input.c4-r2.json` | `5d09cb1cdd9efd1ac3ec91d1745aa70c7a3d18a59f4030d3d1a05fa44b1ac018` |
| `v29/validation/candidate/recomputable-evidence-index.c4-r2.json` | `47c9782e85c68908b0fc679ef3083b65685841c88623a02cccfccb2b5205c708` |
| `v29/validation/candidate/c4-scope-matrix-coverage-final.c4-r2.json` | `cf9d9036943f2beaf6d826e0d94cf8eea711c7040e9e729417269c1699df01bb` |
| `v29/validation/candidate/c4-static-validation-evidence-final-package.c4-r2.json` | `967483b94367c22fb9296948f12bebc8d28ba06315ee431316795565ee5f7a15` |
| `v29/validation/candidate/c4-packaging-manifest.c4-r2.json` | `f80377630258fed6a876e88fa91da216dde442a5d8a83ca2f87a99dfe228dc45` |

`c4-migration-mechanism-revalidation.c4-r2.json` and `c4-final-migration-mechanism-revalidation.c4-r2.json` are byte-identical. The latter is the controlling validator-bound dedicated companion path because the frozen validator requires `final-migration` in the companion artifact path. The former is preserved as an append-only duplicate and is not the controlling acceptance binding.

## 8. Baseline decision §12.1 item 1–7 status

The item numbering and titles below follow the C-1 report without redefining the requirements.

| item | status after C-4 | reconciliation |
|---|---|---|
| 1. baseline manifest/profile static validation | **partially closed; not complete** | The c4-r2 manifest is schema-valid in the final package validation, uses the c4 scoped input binding, and participates in a clean digest-direction check. End-to-end multi-baseline/signoff/supersession validation remains open because signoff/supersession machine artifacts do not exist and no signoff is claimed. |
| 2. foundation-v2 profile positive/negative evidence | **not_proven** | The final vector universe/partition and receipt/coverage payload remain missing. No final foundation-v2 vector evidence artifact exists. |
| 3. non-file artifact keys | **technically closed as candidate-input shape; no credit** | The acceptance input contains exactly the two required non-file entries, both closed, and package validation passes independent recomputation. This is packaging/recomputation evidence only and emits no gate credit. |
| 4. MIG-DRYRUN mechanism verification | **final-candidate revalidation attempted; still not_proven** | Historical retry-1 remains exact-input historical evidence only. The c4 final mechanism run executed once and raw harness output says pass, but packaged acceptance is `not_proven` because the positive replay write measurement is internally inconsistent. No retry occurred. |
| 5. G1-R scope-matrix full regression | **ordinary subset reusable; full scope-matrix package not_proven** | The c4 ordinary contracts/session/vector commands are digest-bound and green. Full scope-matrix closure remains incomplete; README row 10 remains `continued_not_closed`; vector/payload gaps remain. |
| 6. `g1r_mechanism_acceptance` input package | **schema-valid candidate input; aggregate not_proven** | The c4 acceptance input validates and now uses the dedicated `final_migration_revalidation` companion binding rather than overloading `mig_dryrun`. The aggregate remains `not_proven` because final migration is not proven and vector/payload inputs are missing. |
| 7. independent review input completeness / recomputability | **improved but not_proven** | The c4 evidence index validates and many source bindings recompute locally. Exact one-shot migration evidence is intentionally unrecomputable under the consumed run id; vector partition is missing; host/toolchain execution is non-hermetic; review input completeness is therefore not closed. |

## 9. Evidence classification

### Reusable within stated limits

- c4-r2 scoped input identity and implementation freeze artifacts: reusable as exact input bindings for this correction session only.
- Ordinary regression evidence for contracts, session default, and session g1-r structural: reusable as digest-bound prerequisite candidate-input evidence, not gate credit.
- G1 vector-runner current rerun: reusable only as `historical_regression` with credit `none`.
- Static validation evidence: reusable as offline shape/provenance validation, not migration execution evidence.
- c4 schema family, validators, negative matrix, manifest, acceptance input, evidence index: reusable as candidate packaging inputs subject to the explicit unresolved items.
- Raw c4 migration evidence: reusable as exact diagnostic evidence of the single attempt, including the measurement inconsistency.

### Historical-only

- MIG-DRYRUN retry-1 report/raw/harness identities remain exact-input historical mechanism evidence only.
- G1/G1-R receipt/coverage/conformance/matrix/deviation materials remain historical-only for foundation-v2.
- c1/c2/c3 candidate packages remain immutable historical session artifacts and are not current c4 identity.
- c3 final migration revalidation remains historical diagnostic evidence only.

### Explicitly `not_proven` or missing

- final c4 migration mechanism acceptance: `not_proven`
- vector universe/partition/receipt/coverage payload: missing / `not_proven`
- full scope-matrix regression package: `not_proven`
- independent review input completeness: `not_proven`
- README row 10: `continued_not_closed`
- signoff/supersession machine artifacts: absent

## 10. Limitations and non-claims

- No network or provider access was used.
- No production, managed, persistent, manual, or live target was used.
- Scratch cleanup was limited to newly created disposable scratch clusters.
- Host OS, executables, installed wheels, and external/copied PostgreSQL toolchain provenance are outside repository scope; the copied-tree verification is not a hermetic supply-chain proof.
- Environment scrub proof is internally self-consistent machine evidence, not independent third-party verification.
- The frozen validator compares pre/post digest-reference objects rather than digest values. Equivalent digest references were harmonized in the final migration artifact without changing any digest; this validator usability defect should be corrected only in a future authorized revision.
- Public artifacts intentionally omit private absolute paths, DSNs, hosts, ports, secrets, connection values, prompt/content/reasoning, and business data.
- This session does not claim owner signoff, supersession, gate pass, migration authorization, foundation-v2 credit, G2+ credit, production readiness, or final migration mechanism success.
- `credit_emitted:false` remains controlling throughout.

## 11. Remaining blockers

1. Positive replay durable-write measurement in the frozen c4-r2 harness is invalid; final migration mechanism acceptance remains `not_proven`.
2. Vector universe/partition and receipt/coverage payload contracts are still missing.
3. README row 10 remains continued/not closed.
4. Full scope-matrix regression packaging is incomplete.
5. Signoff and supersession machine artifacts remain absent.
6. Host/toolchain environment is non-hermetic and environment proof is self-consistent rather than independently witnessed.
7. Exact one-shot migration evidence cannot be recomputed under the consumed run id; any future attempt requires a new input revision and fresh run id.

## 12. C-5 recommendations

1.Authorize a new correction/re-entry revision before any further migration execution; do not reuse `c4-wi3-r1` or mutate c4-r2 artifacts.
2. Fix the replay measurement baseline root cause so deliberate fixture setup writes are excluded and positive replay unintended writes are measured against the fixture baseline.
3. Fix the validator pre/post input comparison to compare digest values rather than digest-reference object identity.
4. Choose one canonical final-migration artifact path convention before execution so no duplicate path is needed.
5. Preserve the positive APPLY `not_measured` fail-closed behavior unless a real expected-write exclusion measurement is specified and implemented.
6. Obtain or explicitly declare missing the vector universe/partition and receipt/coverage payload contracts before claiming item 2 or full acceptance progress.
7. Close README row 10 with row-specific static evidence or keep it explicitly open.
8. Consider an independent environment witness or reviewer-controlled environment capture if stronger environment-proof assurance is required.
9. Keep historical `mig_dryrun` strictly historical; continue using only the dedicated final migration binding for final-candidate mechanism evidence.
