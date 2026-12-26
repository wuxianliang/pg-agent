# Final Supplemental Review — r17e Prefix Admission (2026-11-16)

## Final verdict

**ACCEPTED**

`blocking: []`

### Rebuilt candidate and R4

The package contains no `__pycache__` directory and no `*.pyc`; `candidate/prefix/` contains exactly the seven whitelisted regular files. The rebuilt artifact hashes are:

- `R17E-PREFIX-DELTA.json`: 11451 bytes, `029c01a0c4c0d16f2680776f3b287f367088f451f42f1f5328cf2ea1061424ad`.
- `R17E-FIELD-DIFF.json`: 10669 bytes, `ff85580db151bd36349878fc79a1cf88c80407b4cd24d38586c8fb5a2d7a17bd`.
- `EVIDENCE-INDEX.json`: 7927 bytes, `c5968d0682d4a23fcae31747132e0753b937e09f46ffa9124b004c76727975f7`.

All 20 evidence-index pins (7 candidate and 13 evidence) rehashed successfully: 20/20 matched path, size, SHA-256, and mode. `R4_rebind` is byte-identical as a path/size/SHA-256 record across `ROOT-CANDIDATE-RELEASE.json`, `LANE-RELEASE-FIELD-CONTRACT.json`, and `UPSTREAM-INPUTS.json`, and equals the fresh r17e receipt: 1746 bytes, SHA-256 `011052d667802dcdbdca4784e0a2be80a9831194f3cb9685164ffb6f5ca41ba7`.

The fresh R4 predicate was independently rerun from a private scratch copy with exit 0. It produced `source_aggregate=23eab867…`, `check_count=1`, `run_prior_exact=true`, `inverse_whole_function_exact=true`, and `duplicate_and_normalized_rejected=true`. The R4 admission leaf is therefore supportable at the current aggregate.

### Control-slot contract ruling

The literal PREPARE and validator assertions at the control slot were verified. `control_delivery_sha256` remains `73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244`; `control_verification` points to the immutable r17d handoff path and its SHA-256 equals that value. This is the only PREPARE-readable control-delivery slot, and the candidate satisfies it without changing PREPARE or validator bytes.

The fresh r17e boundary rerun has 22/22 controls, receipt size 5211, SHA-256 `4516ed5d6569c61aff74ade4ebbc0f051c682c9d0dc8bed945aa3a8475d8021f`, and aggregate `23eab867…`. The diff against the r17 control is confined to replacing the obsolete whole-file P3 equality with exact RSS-line presence plus accepted-source-pin equality, and recording the relation/accepted outer hash. Independent reconstruction found all three RSS lines in the live file and the live outer hash exactly matched the accepted source pin. The rebase preserves the control's force.

**Contract ruling:** on the combined basis of the immutable r17d handoff as the required delivery slot, the fresh independently verified 22/22 boundary rerun at `23eab867…`, and this independent acceptance, `current_controls_independently_accepted=true` is supportable. The handoff's historical `independent_acceptance=false` does not make the admission contract-blocked: the frozen slot is satisfied literally, while current-identity evidence is supplied by the fresh r17e receipt in `EVIDENCE-INDEX.json`. No PREPARE revision is required for this seven-file admission.

There are no fixable package defects and no contract-frozen control-slot blocker remaining. No PREPARE, validator, consumer, launch, authority, SEAL/VERIFY, provider, PG, carrier, capacity measurement, live-lane write, source/venv/pgembed mutation, or Git mutation was performed. Earlier supplemental and original **REJECTED** records follow unchanged for audit.

# Supplemental Review — r17e Prefix Admission Re-verification (2026-11-16)

## Supplemental verdict

**REJECTED**

`blocking:`

1. The candidate admission DAG still pins `R4_rebind` in `ROOT-CANDIDATE-RELEASE.json` and `LANE-RELEASE-FIELD-CONTRACT.json` to the r17d receipt (`34a48077…`, 2472 bytes), whose binding input is internally inconsistent with its claimed `23eab867…` source aggregate. The fresh r17e receipt (`011052d6…`, 1746 bytes) is present only as evidence and is not the receipt consumed by the candidate DAG/PREPARE inputs.
2. The candidate `UPSTREAM-INPUTS.json` still pins `control_verification` to the old r17d handoff (`73391da8…`), whose `independent_acceptance=false`; it does not pin the fresh r17e boundary receipt (`4516ed5d…`). The fresh control rerun establishes technical control force, but the candidate's `current_controls_independently_accepted=true` remains unsupported until the fresh receipt is wired into the admission inputs and accepted.

## Supplemental re-verification

### Closure and whitelist

`python3 -B` recursive enumeration found no `__pycache__` directory and no `*.pyc` anywhere under the r17e package. `candidate/prefix/` contains exactly seven regular files, with the required seven names and no other object. This prior blocker is cleared.

### Fresh R4 rerun and r17d inconsistency

The r17d receipt was independently checked: its SHA-256 is `34a48077865f92aeab8f6b5578dc78b78b57bfe9ba7ac109d34e76a8caaa4653` and size is 2472; its `binding_inputs_sha256` does resolve to the r17 input, whose aggregate is `8ce4b7506b80eb421efe548dd39840797e322e6af6d2b7573a58457923495858`, while the receipt claims `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`.

I copied `qualification/r4-rebind.py` to a private scratch directory under `prompt-exports/`, ran it against `R4-INPUTS-R17E.json` with the pinned SHA-256, and removed the scratch directory after reading the output. The rerun exited 0 and produced an O_EXCL receipt whose computed SHA-256/size were `011052d667802dcdbdca4784e0a2be80a9831194f3cb9685164ffb6f5ca41ba7` / 1746. It reported `source_aggregate=23eab867…`, `binding_inputs_sha256=205074a16e7114d8c7133ca6b833e030bd211dbf10b3a980840a7b80d7ff83c8`, `formal_combined_qualification_sha256=d099d7d43c03eba9d8739ff53912a19cb3debfd7ddfae6ca80add8ede0fff0d0`, `check_count=1`, `run_prior_exact=true`, `inverse_whole_function_exact=true`, and `duplicate_and_normalized_rejected=true`. The fresh predicate result is independently supportable; the candidate R4 admission leaf is not, because its wired pin remains the inconsistent r17d receipt.

### Boundary control rebase

A unified diff between the r17 control and r17e control is confined to the former whole-file `outer.py` equality assertion being replaced by: (a) exact presence of the three reconstructed RSS-control lines, and (b) equality of the live `outer.py` SHA-256 to the accepted `CANDIDATE-SOURCE.json` pin. The corresponding source-control receipt row adds the stated `outer_p3_relation` and accepted outer hash; no other control logic changed.

Independent reconstruction found all three RSS-control lines present in the live file. The live `outer.py` hash is `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`, exactly matching the accepted source pin and size 59615. The receipt has 22 controls, source aggregate `23eab867…`, SHA-256 `4516ed5d6569c61aff74ade4ebbc0f051c682c9d0dc8bed945aa3a8475d8021f`, and size 5211. The rebase preserves the RSS control's technical force across the accepted r17d closure delta. Its receipt still says `static_acceptance=false`, and it is not referenced by the candidate control-verification pin, so it cannot yet support the candidate's independent-acceptance leaf.

### Evidence index and admission wiring

All 20 `EVIDENCE-INDEX.json` pins (7 candidate plus 13 evidence) were rehashed for path, size, SHA-256, and mode; 20/20 matched. The index correctly records the r17d R4 inconsistency and pins the fresh qualification artifacts. That index is an evidence catalog, not a PREPARE input: searches show the fresh R4 and boundary receipt hashes only in `EVIDENCE-INDEX.json`, while candidate `ROOT-CANDIDATE-RELEASE.json`, `LANE-RELEASE-FIELD-CONTRACT.json`, and `UPSTREAM-INPUTS.json` retain the old r17d references.

Therefore, at aggregate `23eab867…`, `current_controls_independently_accepted=true` is **not supportable in the candidate DAG**, and the R4 admission leaf is **not supportable in the candidate DAG**. Both require the fresh artifacts to replace the stale pins and a new static admission review.

No PREPARE, validator, consumer, launch, authority, SEAL/VERIFY, provider, PG, carrier, capacity measurement, live-lane write, source/venv/pgembed mutation, or Git mutation was performed. The original **REJECTED** review record follows unchanged for audit.

# v25 M1 B1 r17e Prefix Admission Independent Review

Date: 2026-11-16
Package: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17e-prefix-admit-01`

## Verdict

**REJECTED**

`blocking:`

1. `candidate/prefix/__pycache__/ROOT-OWNED-VALIDATION.cpython-314.pyc` is an eighth object; the candidate closure is required to contain exactly the seven whitelisted files.
2. The R4 receipt is internally consistent but is not independently accepted: `independent_acceptance=false` and `status=PENDING_R17D_INDEPENDENT_AND_ROOT_STATIC_REVIEW`. A rerun/independent acceptance is required before the candidate may truthfully set the R4 admission leaf true.
3. The candidate flips `current_controls_independently_accepted=true` without support. The final source qualification handoff has `independent_acceptance=false`, and the referenced `BOUNDARY-CONTROLS-RECEIPT.json` has `static_acceptance=false` with status `PASS_ACTUAL_GUARDIAN_INNER_SPEC_AND_MUTANTS_NOT_ACCEPTANCE`. No independent control acceptance at the proposed bytes is present.

All commands below were read-only and used `python3 -B` (or `PYTHONDONTWRITEBYTECODE=1`); reported successful checks exited 0. No prohibited runtime was invoked.

## Checks

### 1. Whitelist and exhaustive replay

The candidate regular files are the seven expected names: `RESERVE-ADMISSION.json`, `ROOT-CANDIDATE-RELEASE.json`, `LITERAL-SPEC.json`, `ROOT-OWNED-VALIDATION.py`, `ROOT-OWNER-LAUNCH.json`, `LANE-RELEASE-FIELD-CONTRACT.json`, and `UPSTREAM-INPUTS.json`. Recursive enumeration also found the extra `__pycache__` directory and `.pyc` object listed above.

Using `python3 -B`, I applied every `R17E-FIELD-DIFF.json` before-to-after leaf to each superseded copy. Replay matched the candidate bytes for all six JSON files (`True` for each); the validator was checked as text. The actual differing leaf sets are subsets of the adapted r17c changed-leaf set. The `ROOT-OWNER-LAUNCH.json` size entry is listed but is numerically unchanged (15837 to 15837).

The field-diff metadata hashes match the actual candidate hashes, including: reserve `8b6fd88518fce8d34e510f242760b75f08a560cb2147f1a1c2de889b93fbbbd9`, candidate release `083b527b94c17b505f7fcdfcfaa50b09ae01a0d71c724b7545ba613dc6d3191c`, spec `08ee35a405c243670d894bacfe5619ea3b0663c5246c2d3c1ef61d5a42260e64`, validator `156d273124724c1ef8c56f300bf4493a616c4cbc1b1cd652563a4ae8bde5bdf5`, launch `4a942427e3254a2e5a4838dd347f3e4f816cb6b8819ae9606714c65b5603c6fb`, contract `c277a6403eb03b3bd5b253e429f3577469f805afb171ddcdfb7e404b04b1ba68`, and upstream `68d224f93c75fee248611d7b5e880a25652c74b688b4326813e71df308b9cd19`.

### 2. Pin DAG and forbidden index references

The two candidate reserve pins are byte-identical: both point to the proposed reserve bytes, size 2054, SHA-256 `8b6fd885...bbbd9`. Candidate release, lane contract, and upstream pins resolve to the corresponding candidate hashes/sizes. `PACKAGE-MANIFEST.json` points to r5-static-v3 copies; `STATIC-READ-PINS.json` and `INDEPENDENT-ACCEPTANCE-INPUTS.json` contain no references to the seven live lane paths. Searches of `PREPARE.py` and both consumer paths found no `REVIEWABLE-STATIC-INDEX.json` reference. These checks exited 0.

### 3. PREPARE compatibility (static emulation only)

I did not execute `PREPARE.py`. Evaluating its literal assertions against the candidate JSON produced:

- required booleans: upstream root-final/root-run, controls, R4, final root-final, and source-finalization authorization: all `True`;
- `source_finalization_authorized is True`: `True`;
- `"PENDING" not in json.dumps(upstream)`: `True`;
- `"PENDING" not in json.dumps(active_spec)` after PREPARE removes `original_campaign_history`: `True`;
- R4 source aggregate and original check ID join: `True`;
- R4 predicate: `check_count=1`, `run_prior_exact=True`, `inverse_whole_function_exact=True`, `duplicate_and_normalized_rejected=True`;
- control-delivery join: handoff SHA-256 `73391da86a9a01048b608b1a9fb23f69fe49e212028c3302439e9e2862f04244`, matching the candidate release and receipt pin;
- reserve arithmetic: `183300096 = 168787968 + 14512128`, and `stage="prelaunch"`.

These literal assertions can be made to pass from the candidate fields, but they do not cure the unsupported R4/control acceptance findings above.

### 4. R4 receipt

A recursive pin check over `R4-REBIND-RECEIPT.json` verified both embedded path/size/SHA-256 references with no mismatch (exit 0). Its bounded predicate is internally present exactly as required. Independent acceptance from artifacts alone is **not supportable** because the receipt explicitly remains `independent_acceptance=false` and pending. A rerun or independently accepted replacement receipt is required.

### 5. Boundary/reader controls

The handoff records the r17d boundary, capacity, closure, and control artifacts (including C1-C6 references and the source aggregate), but explicitly says `independent_acceptance=false`, `launch_authorized=false`, and `source_frozen=true`. The referenced boundary control receipt records passing AST/guardian/fixture checks, yet explicitly records `static_acceptance=false` and says the result is not acceptance. Therefore the candidate's `current_controls_independently_accepted=true` flip is not supportable from the artifacts.

### 6. Validator

AST parsing with `python3 -B` passed (exit 0). Exactly one source line changed (line 52); line count stayed 184 and token count stayed 109 on that line. The new inline pin resolves to candidate `LITERAL-SPEC.json`, size 108503, SHA-256 `08ee35a405c243670d894bacfe5619ea3b0663c5246c2d3c1ef61d5a42260e64`.

### 7. D0 identity and filesystem checks

Independent recomputation with `PYTHONPATH=. python3 -B` produced source aggregate `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d` over 750 files (exit 0), matching the receipt. The closure receipt hash is `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`, with 112 rows and captured mismatch/missing counts of 0. The external declaration records current device `16777229` (previous `16777226`). `preflight-01` is mode 0700 with 10 files, each mode 0600. `run-01`, `FROZEN.json`, `ROOT-RELEASE.json`, and `carrier` are absent. Current free space was `24301621248` bytes, above the required `14141943808`. These read-only checks exited 0.

### 8. Adjudication

`PREPARE.py` line 79 (the requested line-78 assertion in the package's source-version numbering) requires `final['source_finalization_authorized'] is True`. The candidate sets that field true despite the Opus advice recorded in `D0/INVENTORY.json` recommending false. The override is correct for satisfying the executed PREPARE contract, but it is only a syntactic compatibility requirement and does not establish independent source/control acceptance.

### 9. Hidden PENDING and fail-closed scan

The active PREPARE scan inputs (upstream and active spec) contain no `PENDING`. Historical `original_campaign_history` contains the intentional explanatory `PENDING` string and is excluded by PREPARE. The lane also contains expected pending text in `PREDECESSOR-ACCEPTANCE.json`, comments/strings in PREPARE/validator, and the unaccepted R4 receipt; none was silently treated as an independent acceptance. No `run-01`, FROZEN, root-release, carrier, or REVIEWABLE-STATIC-INDEX dependency was found. The candidate `__pycache__` object remains a whitelist failure.

## Authority boundary

No PREPARE, root-owned validation, consumer, launch, authority, SEAL/VERIFY, provider, PG, carrier, or capacity measurement was executed. No live lane, r17d package, preflight, source, closure, virtual environment, pgembed, or Git content was modified. This document is the sole written review artifact.
