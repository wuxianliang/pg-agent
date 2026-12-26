**ACCEPTED**

`blocking: []`

# v25 M1 B1 r17h numeric-freeze execution — independent reconciliation review

Date: 2026-11-17
Reviewer scope: independent, read-only review of the executed direct numeric freeze and its reconciliation against the accepted `C01-NUMERIC-R17H-FREEZE-02` package.
Executed event: `C01-NUMERIC-R17H-FREEZE-01`.
Executed package: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-01/`.
Accepted package, **not executed**: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-rebind-02/`.

B1 is **not released**. This review is not a B1 release, not a root allocation, and not a claim that the accepted `FREEZE-02` wrapper ran.

## 1. Scope, non-claims, and independence

I did not run any freeze, PREPARE, prefix, FULL1, FULL2, PostgreSQL, provider, carrier, launchd, or Git write. I did not run `generate_m1.py --check`; the task instructed me not to, because it is long and the executed package already records a PASS. I did not modify source, vector, lane, evidence, or package bytes. The only file written by this review is this document.

I did **not** execute the accepted `FREEZE-R17H.py` wrapper, did not create a root allocation, did not create `g1-archive/`, `freeze-01/`, `FREEZE-R17H-RESULT.json`, `FREEZE-R17H.stdout`, or `FREEZE-R17H.stderr` under `r17h-numeric-freeze-rebind-02`. That revision still contains only its four package files. The executed path is a different package and a direct generator invocation.

The rejected revision `r17h-numeric-freeze-rebind-01` was not executed. The executed package `r17h-numeric-freeze-01` is a new package, not the rejected `rebind-01` wrapper. This distinction matters for the governance assessment in section 9.

## 2. Executed command and authorization

From `AUTHORIZATION.json` (3,445 B, SHA-256 `2001bcebdf6f1f58ee710160e1aa283eab3b9e5293793298991c8af6f92a527e`), the recorded argv was:

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python
-I
-B
v25/vectors/generate_m1.py
--freeze-pgnum
--evidence-dir
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-01/evidence-01
```

The recorded authorization text is exactly:

```text
授权 C01-NUMERIC-R17H-FREEZE-01
```

The recorded preconditions were PASS (build probe, private fixture probe, cargo registry checksum, fresh evidence dir, target absent), and the package scope excluded a second freeze, r17h PREPARE, prefix, FULL1, FULL2, B1 release, pgembed changes, and Git commit/push. These are operator records, not an independent root allocation; see section 9.

## 3. Artifact pins

All sizes are decimal bytes; hashes are SHA-256 over raw bytes; modes are checked with `stat -f '%Sp'`.

| Artifact | Size | SHA-256 | Mode |
|---|---:|---|---:|
| G1 archive `G1-archive/pg_numeric.json` | 111,716,756 | `b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792` | `0600` |
| Live vector `v25/vectors/v6/canonical/pg_numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` | `0600` |
| `evidence-01/pg-numeric.json` | 111,715,893 | `2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3` | `0600` |
| `evidence-01/pg-responses.json` | 45,714,577 | `664af09f1619eb0dbd60d684787f1c71c07ec93c969e5187426cafa21dd2c3a1` | `0600` |
| `evidence-01/numeric-result.json` | 9,735 | `671dd9287413530acee3f29e9fdb5c773ef1744f3f23334cf11ce7eb4978f0be` | `0600` |
| `G1-G2-COMPARISON.json` | 3,146 | `c968a0ebe8514dc1a08571ee167b18f5a97ff23bdfbe2445896c82b4e18efe43` | `0600` |
| `FREEZE-EVIDENCE-INDEX.json` | 3,709 | `8c1da28db39aff0139afef45d3865de327c7dedabccb53bbfb6da5fc01144c72` | `0600` |
| `FREEZE-RESULT.json` | 2,787 | `e2b3b87891407db75198e0e8030733e43dcb7b73a99f6e0dcf3e4f0b06602436` | `0600` |
| `HANDOFF-R17H.md` | 5,706 | `bc372c0e05ee6f8904233e814148ad249d9023dddc4751c5a119e91bf46c6ce0` | `0600` |
| `G1-ARCHIVE-RECEIPT.json` | 469 | `f2721fd7891e9eb361e39d5e7b1f1106ba202ac8fbb717eb8f549461f72a4e01` | `0600` |
| `PRE-FREEZE-STATE.json` | 5,845 | `9294e01d689fa3ee92c1bc4223863dab9c233ecc18f2b413f70426513fe2c88e` | `0600` |

The package directory and `evidence-01/` are `0700`. The evidence files listed above are `0600`. The two shell logs `logs/freeze-01.stdout` (142 B, `e1ff788b4a4f93c077192575cd59cc860c3b9e45cfeec22d5c939185341643a0`) and `logs/freeze-01.stderr` (0 B, `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`) are `0644`; they sit inside the `0700` package directory. That is a minor hardening difference from the wrapper's `0600` output files, not a disclosure to another user.

`cmp -s evidence-01/pg-numeric.json v25/vectors/v6/canonical/pg_numeric.json` exited 0: the evidence copy is byte-identical to the live vector. `numeric-result.json` says `status=PASS`, `exit=0`, `cases=24,672`, `seed_shapes=24,576`, and its `artifact`/`vector_sha256` both equal `2eeb35b9…`. The G1 archive receipt records `target_absent=true`, the G1 source path, destination, `0600`, size, and hash, consistent with the archive.

## 4. Evidence index: 24/24

I recomputed every entry in `FREEZE-EVIDENCE-INDEX.json` independently: size, SHA-256, and mode. All 24 entries match. The index's `count` field is 24 and its `entries` list has 24 items. There are no missing entries and no size/hash/mode mismatches.

One schema ambiguity: 23 entries are package-relative paths, but the last entry is `v25/vectors/v6/canonical/pg_numeric.json`, which is repo-relative. A verifier must resolve that one entry against the worktree root, not against the package directory. When resolved correctly, it matches the live vector (`111,715,893` / `2eeb35b9…` / `0600`). This is a readability issue for future audits, not a missing or wrong pin; it is recorded as a non-blocking observation in section 10.

The 24 entries cover the authorization, pre-freeze state, archive receipt, comparison, G1 archive, freeze logs, all `evidence-01/build/` files, `deterministic.json`, `numeric-result.json`, the numeric server log, the evidence vector and response transcript, the process-image witness, the three seed witnesses, and the live vector. `FREEZE-RESULT.json`, `FREEZE-EVIDENCE-INDEX.json`, and `HANDOFF-R17H.md` are not themselves in the index; the result pins the index and the comparison, and the handoff reports the result hash. A root addendum should pin the result, index, and handoff together.

The index references only the `evidence-01` evidence directory. There is no `evidence-02`, no retry directory, and no second freeze artifact. The package's `one_shot` record is `authorized=true, consumed=true, executed=true, retry=false, second_freeze=false`.

## 5. G1 versus G2: exact functional equality

I loaded both 111 MB documents with `json.load` and compared the objects directly, not just their hashes.

| Check | Result |
|---|---|
| `cases` exact JSON equality | **true**; 24,672 in both |
| `seed_profiles` exact JSON equality | **true**; 3 profiles (seeds 0, 1, 25) in both |
| Response transcript byte equality | **true**; both 45,714,577 B / `664af09f…` |
| Response rows bind to vector cases | **true**; all 24,672 rows checked |
| `encoding` equality | **true**; both `{server: UTF8, client: UTF8}` |
| `python` equality | **true**; CPython 3.12.11, `int_max_str_digits=4300` |
| `source_before == source_after` | **true** for both G1 and G2 |
| 35 numeric source pins current | **true**; all 35 size/hash pairs match live bytes |
| Only changed 35-pin row | `v25/harness/m1_reference_os.py`, `3056/a85deb92…` → `3289/ef967bb9…` |
| Live `m1_reference_os.py` | `3289` / `ef967bb9e915c854598d54d9eee72b37b5f708e5186ae0e5bedb9dd62965c5d5` |
| Build command exits | `[0, 0, 0]` in both |
| Build binary | G1 `852efbc6…` / 5,249,648; G2 `7d32e619…` / 5,221,248 (instance-specific) |
| SQL `executed_query_count` | 24,672 in both |
| SQL `duplicate_error_statements` | 0 in both |

The G1 response transcript is preserved at its original frozen path, `prompt-exports/v25-m1-p0-repair-20261109-final/freeze-06-numeric/evidence/pg-responses.json`: 45,714,577 B / `664af09f…` / `0600`. I hashed that file directly and also confirmed that G1's own `response_artifact` points to it. Thus the byte-identical response claim does not rest only on the comparison JSON.

The response binding is also complete, not sampled: for all 24,672 observations, `source_sha256` equals the case's source hash, `raw` equals the case's `pg` wire/sqlstate/descriptor fields, and `independent_sqlstate`/`independent_text_sha256` equal the case's SQL state/text hash. The observation ID set equals the case ID set exactly.

The 35-row aggregate of the new vector's `source_before` is `7ffa5ee5bfac30809260546f8615b500ec35abcceb48f703629e278aadfd92a9`, exactly the `PRE-FREEZE-STATE.json` current-inputs aggregate. The rows themselves are identical to that pre-freeze snapshot.

## 6. 750-file B1 source identity

I recomputed the B1 identity with the same algorithm the B1 code uses: load `v25/gate/source_manifest_b1.json`, adapt its `format` to `v25-m0-source`, and call `v25.harness.common.source_identity(..., manifest_path='v25/gate/source_manifest_b1.json')`. The result is 750 files, aggregate:

```text
new: 1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9
```

This matches the executed result's `b1_source_identity.new_aggregate`.

To test the "exactly one changed row" claim, I replaced only the vector record with the G1 record (`111,716,756` / `b174de1d…`) and recomputed the canonical-list aggregate. The result is exactly the old aggregate:

```text
old: 23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d
```

The diff list has exactly one path:

```text
v25/vectors/v6/canonical/pg_numeric.json
  old 111,716,756 / b174de1df6ebea6d64db7f131e796515cf98e76d367475e0ffbf07a7ae8fd792
  new 111,715,893 / 2eeb35b9eb76c96037b560f8265f3664f0a19823aba111afae63aacc25263ee3
```

All other 749 records are identical. This independently confirms the result's `changed_rows` and `detail`, and confirms that the freeze did not change any other B1 source byte.

## 7. Accepted `FREEZE-02` post-freeze predicates

The accepted spec is `LITERAL-FREEZE-SPEC.json` (10,223 B / `44ac7008…`) in `r17h-numeric-freeze-rebind-02`. I read its predicates and the wrapper's post-freeze checks statically. I did not run the wrapper.

| Accepted predicate | Requirement | Executed evidence | Status |
|---|---|---|---|
| `cases` | 24,672 | 24,672 | PASS |
| `cases_equal_g1` | true | exact JSON equality | PASS |
| `seed_profiles` | 3 | 3 (0, 1, 25) | PASS |
| `seed_profiles_equal_g1` | true | exact JSON equality | PASS |
| `encoding_equal_g1` | true | UTF8/UTF8 | PASS |
| `python_equal_g1` | true | CPython 3.12.11 / 4300 | PASS |
| `source_pins_current` | true | all 35 live pins match | PASS |
| `new_aggregate` | computed at run | `1a68e6a0…` | PASS |
| `aggregate_change_count` | 1 | exactly one row | PASS |
| `build_commands_exit_zero` | true | exits `[0, 0, 0]` | PASS |
| `binary_equal_required` | false (instance-specific) | G1 `852efbc6…` / 5,249,648 vs G2 `7d32e619…` / 5,221,248 | PASS |
| `build_binary_hash_ok` | 64 hex chars, positive size | `7d32e619…` / 5,221,248 | PASS |
| new vector mode | `0600` | `0600` | PASS |
| G1 archived | true | `G1-archive/pg_numeric.json`, `0600`, `b174de1d…` | PASS |
| `pg_profile_policy_equal_g1` | true, normalized | true; normalized hash `d93a2a09…` both | PASS |
| `reference_child_allowed_images_equal_g1` | true, normalized | true; both `({'path': '<probe_binary>'},)` | PASS |
| `pg_profile_sha256_raw_equal_g1` | false expected | false: G1 `7eb98386…`, G2 `999a1789…` | PASS (as expected) |
| `numeric_result_pass` | true | `numeric-result.json` PASS / exit 0 / 24,672 / vector hash matches | PASS |

### 7.1 Normalized reference-child policy

I used the wrapper's exact rule from `FREEZE-R17H.py`:

```python
SOCKET_LITERAL = re.compile(r'\(literal "[^"]*v25-m0-pg-[^"]*/pgdata/\.s\.PGSQL\.5432"\)')
BINARY_LITERAL = re.compile(r'\(literal "[^"]*v25-p0-numeric-[^"]*/target/debug/v25-p0-pgnum-probe"\)')
```

I replaced the first with `(literal "<fixture_socket>")` and the second with `(literal "<probe_binary>")`, required exactly one of each, and compared the normalized line tuples. Both G1 and G2 have:

```text
(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote unix-socket (literal "<fixture_socket>")))
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "<probe_binary>"))
```

The normalized policy SHA-256 is `d93a2a09a609667beda50c8dacd7c69a6b85ea5520653bfa88053b652c803436` for both. This matches the accepted package review's independently computed G1 policy hash. The raw profile hashes differ only because the run-specific socket and probe literals differ.

For allowed images, the wrapper keeps only the `path` key for dict entries and normalizes the probe-binary path to `<probe_binary>`. G1 and G2 both normalize to exactly:

```text
({'path': '<probe_binary>'},)
```

Thus `reference_child_allowed_images_equal_g1` is true under the accepted normalization, despite the raw probe image hash and path differing.

## 8. What the accepted wrapper would have produced, and what the executed result supplies

The accepted wrapper would write `FREEZE-R17H-RESULT.json` with a status such as `FREEZE_SUCCEEDED`, `attempt_consumed=true`, and a `checks` object containing named fields including `cases_equal_g1`, `seed_profiles_equal_g1`, `python_equal_g1`, `encoding_equal_g1`, `pg_profile_policy_equal_g1`, `reference_child_allowed_images_equal_g1`, `pg_profile_sha256_raw_equal_g1`, `profile_policy_sha256_g1/new`, `build_binary_equal_g1`, `build_binary_instance_specific`, `build_commands_exit_zero`, `build_binary_sha256_g1/new`, `build_binary_size_g1/new`, `source_pins_current`, `aggregate_delta`, `aggregate_change_count`, `expected_aggregate_delta`, `old_aggregate`, `new_aggregate`, and `numeric_result_pass`.

The executed package instead writes a different schema: `format=v25-m1-b1-r17h-numeric-freeze-result`, `status=PASS`, with top-level `equality`, `counts`, `source_pins`, `b1_source_identity`, `g1`, `vector`, `evidence`, `one_shot`, and `side_effects`. It does **not** have a `checks` object with the accepted predicate names, and it does **not** have `aggregate_delta`, `expected_aggregate_delta`, `build_commands_exit_zero`, `build_binary_instance_specific`, `numeric_result_pass`, `pg_profile_policy_equal_g1`, or `reference_child_allowed_images_equal_g1` as named fields.

That is a schema/evidence-location difference, not a false result. The underlying facts are present in the executed package or are cheaply recomputable, and I recomputed them for this review:

- `equality.cases`, `equality.seed_profiles`, and `equality.response_transcript` are true.
- `counts.cases=24,672`, `counts.seed_profiles=3`, `counts.seed_shapes=24,576`.
- `b1_source_identity.new_aggregate=1a68e6a0…` and `old_aggregate=23eab867…`, with one changed row.
- `source_pins.rows=35`, `source_pins.changed=[m1_reference_os.py]`, `current_pin_matches_live=true`.
- The vector's `build_identity.commands` all exit 0; the binary is 64-hex and positive-size.
- The vector's normalized reference-child policy and allowed images equal G1's.
- `numeric-result.json` is PASS/exit 0 and its vector hash matches the live vector.

I did **not** claim the wrapper ran, did not synthesize a `FREEZE-R17H-RESULT.json`, and did not rename the executed result. The missing wrapper result and root allocation are governance-record gaps, addressed in section 9.

## 9. Governance assessment

### 9.1 Is the executed freeze technically valid?

Yes. The executed freeze produced a new vector with 24,672 exact cases and three exact seed profiles equal to G1, a byte-identical response transcript, a normalized-equal reference-child policy and allowed-image set, all 35 numeric source pins current, one and only one changed 750-file source row, one G1 archive with the exact old bytes, and no residual process/temp side effects. It is substantively the freeze the accepted `FREEZE-02` wrapper was designed to perform. The debug binary differs, but the accepted spec explicitly makes binary equality non-required and instance-specific; the functional equality is cases and seed profiles.

The executed result also does not claim B1 release: `b1_release=false`, `m1_complete=false`, `milestone_acceptance=false`, `scope="numeric corpus only"`.

### 9.2 Does the opportunity-ID mismatch alone invalidate the run?

No. The user's exact authorization text names `C01-NUMERIC-R17H-FREEZE-01`, and the executed event uses that exact ID. The accepted package names `C01-NUMERIC-R17H-FREEZE-02`; the user's exact text did not name that opportunity, and the `-02` package was not executed. The mismatch is between the executed authorization and an unused proposal, not between the execution and the user's authorization. The executed package is also not the rejected `r17h-numeric-freeze-rebind-01`: it is a new `r17h-numeric-freeze-01` package with its own authorization, pre-freeze state, archive receipt, evidence, result, comparison, index, and handoff. The rejected wrapper was not run.

The mismatch does mean that the accepted `FREEZE-02` package's root gate cannot be used as the execution's allocation record. That is a reconciliation issue, not a reason to declare the bytes invalid.

### 9.3 Is the direct-command deviation material or blocking?

It is **material to the governance record**, and it is **not a technical blocker to the freeze**. The differences are:

- **Direct command instead of wrapper.** The direct `generate_m1.py --freeze-pgnum` run bypassed the accepted wrapper's `check_allocation()` gate, its pre-reserved result, its exclusive archive-move ledger, and its `FREEZE_R17H.py` result schema. The direct package has its own receipt, fresh evidence directory, result, comparison, and index, and the observable outcome is substantively equivalent. But the wrapper's one-shot controls were not exercised.
- **No `ROOT-NUMERIC-R17H-ALLOCATION.json`.** The accepted package required a root allocation before execution. None exists. `AUTHORIZATION.json` records the user's text and preconditions, but it is an operator record, not the root allocation the wrapper's `check_allocation()` would have read.
- **No `FREEZE-R17H-RESULT.json`.** The executed result uses a different schema and name. It supplies equivalent underlying facts but not the accepted wrapper's named predicate block.
- **Different evidence/archive paths.** The direct package uses `r17h-numeric-freeze-01/G1-archive/`, `evidence-01/`, `FREEZE-RESULT.json`, and `G1-G2-COMPARISON.json`. These are internally consistent and pinned; they are not the accepted `rebind-02/g1-archive`, `freeze-01/evidence`, or `FREEZE-R17H-RESULT.json`. They must not be silently renamed or presented as wrapper output.

These deviations are material because they mean the accepted `FREEZE-02` root gate was not the execution gate. They are not a reason to re-run the freeze, because the executed run is within the user's exact `FREEZE-01` authorization and every accepted post-freeze predicate is satisfied by the actual bytes.

For B1 release, the root addendum is a gate condition. `blocking: []` in this review means there is no blocker to accepting the freeze's technical substance; it does not mean B1 may be released without the addendum. B1 also remains gated by the rest of the r17h chain.

### 9.4 Minimal honest remediation

The minimal honest remediation is a **root addendum accepting the direct run as the authorized one-shot freeze under `C01-NUMERIC-R17H-FREEZE-01`**, before the r17h re-render/B1 release. The addendum should:

1. Name the executed opportunity `C01-NUMERIC-R17H-FREEZE-01` and the executed package `r17h-numeric-freeze-01`; explicitly state that the accepted `C01-NUMERIC-R17H-FREEZE-02` wrapper was **not executed** and remains unused.
2. Quote the user's exact authorization text and record that the direct `generate_m1.py --freeze-pgnum` command in `AUTHORIZATION.json` was the authorized one-shot execution.
3. Pin the executed artifacts: G1 archive `111,716,756 / b174de1d… / 0600`; live vector/evidence `111,715,893 / 2eeb35b9… / 0600`; responses `45,714,577 / 664af09f… / 0600`; comparison `3,146 / c968a0eb…`; index `3,709 / 8c1da28d…`; result `2,787 / e2b3b878…`; handoff `5,706 / bc372c0e…`; 35-pin `m1_reference_os.py` `3289 / ef967bb9…`; old/new 750 aggregates `23eab867…` / `1a68e6a0…` with the single changed vector row.
4. Record that only `evidence-01` exists, no `evidence-02`, no retry, no second freeze, and that the executed result's `one_shot` fields are accepted as the one-shot ledger for this direct run.
5. State that the addendum does **not** retroactively create a wrapper result, does not rename evidence, does not rewrite G1, and does not convert the run into `FREEZE-02`.
6. State that B1 remains unreleased and that the addendum is a gate condition for the r17h re-render/next B1 stage, not a B1 release.

A second freeze is **not** the minimal remediation. Restoring G1 and running the accepted wrapper under a newly authorized `FREEZE-02` would be a second freeze, would require new authorization and a new root allocation, and would discard a valid executed freeze. A new revision is not needed for the freeze itself; it would be needed only if the operator or root wants to change the freeze procedure or the evidence schema going forward.

Do **not** fabricate `FREEZE-R17H-RESULT.json`, do not rewrite the executed result into the wrapper schema, and do not rename `r17h-numeric-freeze-01` to `r17h-numeric-freeze-rebind-02`. The honest record is that the direct run happened and is accepted on its own evidence.

## 10. Non-blocking observations

These do not change the verdict; they are record-keeping or hardening items for the root addendum or a future revision.

1. **No separate raw `--check` log found.** The executed package records `checks.post_check_status="PASS"` and `checks.post_check_exit=0` in `FREEZE-RESULT.json`, and `HANDOFF-R17H.md` repeats the claim. I did not find a separate raw stdout/stderr file for `--check` in the 24-entry index. I did not rerun `--check` per instruction. If a raw log exists outside the package, the root addendum should pin it; otherwise the result's check record is the available evidence.
2. **Evidence-index path base is mixed.** The live-vector entry is repo-relative while the other 23 entries are package-relative. It is correct when resolved against the worktree root, but the index would be clearer with an explicit base or a package-relative duplicate path.
3. **Freeze logs are `0644`, not `0600`.** They are inside the `0700` package directory, so this is not a cross-user disclosure. The accepted wrapper would have written its stdout/stderr with `0600`.
4. **`FREEZE-RESULT.json` is not inside the 24-entry index.** The result pins the index and comparison; the handoff pins the result. The root addendum should pin the result, index, and handoff together.
5. **The 35-pin `source_pins.changed` and the 750-file `b1_source_identity.changed_rows` refer to different sets.** The former is the 35 numeric `INPUTS` rows (only `m1_reference_os.py` changed relative to G1); the latter is the 750-file B1 identity (only the vector changed). Both are correct, but a reader can confuse them.

## 11. Verdict

**ACCEPTED**

`blocking: []`

The executed `C01-NUMERIC-R17H-FREEZE-01` direct run is technically valid and substantively equivalent to the accepted `FREEZE-02` wrapper's post-freeze predicates. The accepted wrapper was **not executed**, no root allocation exists, and no `FREEZE-R17H-RESULT.json` exists. Those are material governance-record deviations, not technical freeze defects. A root addendum accepting the direct run as the authorized one-shot freeze under `FREEZE-01`, with the pins and non-claims listed in section 9.4, is sufficient and is required before the r17h re-render/B1 release. B1 remains **unreleased**; this review does not release it.

## Appendix A — Commands actually used

The key read-only commands were:

```bash
R=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17h-numeric-freeze-01

stat -f '%z %Sp %N' \
  "$R/G1-archive/pg_numeric.json" \
  v25/vectors/v6/canonical/pg_numeric.json \
  "$R/evidence-01/pg-numeric.json" \
  "$R/evidence-01/pg-responses.json" \
  "$R/FREEZE-RESULT.json" \
  "$R/G1-G2-COMPARISON.json" \
  "$R/FREEZE-EVIDENCE-INDEX.json"

shasum -a 256 \
  "$R/G1-archive/pg_numeric.json" \
  v25/vectors/v6/canonical/pg_numeric.json \
  "$R/evidence-01/pg-numeric.json" \
  "$R/evidence-01/pg-responses.json" \
  "$R/G1-G2-COMPARISON.json" \
  "$R/FREEZE-EVIDENCE-INDEX.json" \
  "$R/FREEZE-RESULT.json"

cmp -s "$R/evidence-01/pg-numeric.json" v25/vectors/v6/canonical/pg_numeric.json

python3 - <<'PY'
# 750-file B1 identity, same algorithm as v25.harness.m1_b1_identity:
# load v25/gate/source_manifest_b1.json, adapt format to v25-m0-source,
# call v25.harness.common.source_identity(..., manifest_path=...), then
# substitute the G1 vector record and recompute the old aggregate.
PY

python3 - <<'PY'
# G1/G2 json.load equality for cases, seed_profiles, encoding, python,
# source_before/source_after, build commands, and 35-pin diff.
PY

python3 - <<'PY'
# Parse evidence-01/pg-responses.json and bind all 24,672 observations
# to the live vector's cases (source_sha256, raw, independent_*).
PY

python3 - <<'PY'
# Apply the wrapper's SOCKET_LITERAL / BINARY_LITERAL normalization to
# reference_capabilities.python.fixture_processes[scope=reference_child],
# compare normalized policy lines and normalized allowed_images.
PY

pgrep -x postgres; pgrep -x pg_ctl; pgrep -x initdb
pgrep -fl 'v25-p0'; pgrep -fl 'guardian'
find /private/tmp -maxdepth 1 -name 'v25-p0-numeric-*' -print
launchctl list | grep -i 'v25\|pg-agent'
git rev-parse HEAD
git -C /Users/wxl/Projects/pgembed status --porcelain
```

The checks returned no surviving `postgres`, `pg_ctl`, `initdb`, `v25-p0`, or `guardian` process; no `/private/tmp/v25-p0-numeric-*`; no matching launchd job; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`; pgembed HEAD `c4ccb135591001e8d08a9a119196e1f556863b4b` with an empty scoped status; and only `evidence-01` under the executed package.

## Appendix B — Self-pin note

This review is not self-pinned. The post-write SHA-256, size, and mode are reported to the parent/root after writing and should be the values pinned by any root addendum. This document deliberately does not include a hash of itself.
