# V29 G3 — D-G3-01a output-buffer initialization repair plan

**Date:** 2026-12-21 · **Status:** implementation-ready plan; no implementation or gate result asserted · **Base:** `10bf262`  
**Execution:** one bounded Orchestrate implementation run, serial stages only. **Git:** no `git add`, no commit, no push.

## Goal and scope

Repair exactly one output-locality defect in `v29_owner_permit_round_trip_owned`: when a valid ABI invocation supplies a non-null empty execution ID or idempotency key, `ExecutionRecord::new` refuses construction and the export currently returns `1` before writing the caller-owned output buffer. If that buffer still contains a boundary ID from an earlier successful call, the old ID remains visible as though it were the current result.

The required rule is the one already used by later round-trip refusal paths: after an overall refusal, the logical C-string output is either empty or an invocation-local refusal diagnostic, never stale text left by an earlier invocation. Output delivery failure remains a separate `-1` result; callers must discard buffer contents after `-1`.

Authority and context:

- `docs/reviews/v29-g3-d-g3-01-seven-round-investigation-2026-12-21.md` §4 and §7 — the constructor-rejection stale-output counterexample and the instruction to make only this bounded repair.
- `docs/reviews/v29-g3-deviation-ledger.md` — sixth-review outcome and seventh-candidate status; no closure claim here.
- `docs/designs/v29-g3-d-g3-01-split-acceptance-matrix-2026-12-20.md` A4/A5 — initialized-buffer inspection, invocation locality, and coverage of both round-trip symbols.
- `v29/exec/native/src/lib.rs:222-350` — the two round-trip exports.
- `v29/tests/test_g3_export_contract.py:1641-1709` — the existing initialized-buffer round-trip lane.

Do **not** broaden the work: no new mutation families, no acceptance-matrix edit, no deviation-ledger closure wording, no R2/F7 work, no custody/SQL redesign, no G4 change, no speculative refactor, and no claim of D-G3-01a acceptance. The next step after the repaired candidate and evidence packet is the seventh independent review.

## Current-state census of the two round-trip exports

| Path at base `10bf262` | Output behavior | Disposition |
|---|---|---|
| `v29_owner_permit_round_trip` null callback/record/auth guard, `lib.rs:231-233` | Returns `1` without output delivery | Null inputs are outside the supported live/non-null ABI premise; do not probe or redesign sentinel handling. |
| Non-owned claim `Invalid`/`Unknown`, `lib.rs:244-258` | Writes the invocation-local reason and returns `1`/`3` | Already conforming; preserve. |
| Non-owned first-boundary `Conflict`/`Unknown`, `lib.rs:260-265` | Writes the invocation-local reason through `write_outcome` | Already conforming; preserve. |
| Non-owned second-presentation conflict, uncertainty, fresh mint, or mismatched replay, `lib.rs:274-282` | Writes an invocation-local diagnostic, never the first receipt ID | Already conforming; preserve existing controls. |
| Non-owned exact second replay, `lib.rs:275-277` | Writes the validated same-invocation boundary ID and returns `4` | Preserve. |
| Owned null callback/string-pointer guard, `lib.rs:315-317` | Returns `1` without output delivery | Null inputs are outside the supported ABI premise; do not probe or redesign sentinel handling. |
| Owned `ArtifactRef::new` error, `lib.rs:323-327` | Would return `1` without output delivery | Fixed constructor arguments are currently valid, so no independent lane is required; cover the arm through shared initialization rather than a special-case input check. |
| Owned `ExecutionRecord::new` error, `lib.rs:329-334` | Returns `1` without output delivery; empty execution ID, idempotency key, or fence can reach this through valid non-null slices | **Repair.** Empty execution ID and empty idempotency key receive permanent raw-ABI regression coverage. |
| Owned delegation, `lib.rs:348-350` | Delegates record/auth and original output buffer/capacity to the non-owned export | Preserve exactly. |

No other early return in these two exports is a reachable supported-input instance of the same stale-output class.

## Exact tracked-file allowlist

The implementation run may modify only these tracked files:

1. `v29/tests/test_g3_export_contract.py`
2. `v29/exec/native/src/lib.rs`
3. `v29/tests/check_g3_d_g3_01_mutations.py`
4. `docs/reviews/v29-open-issues-2026-12-21.md`

No other tracked file may be created or modified. Private logs may be written only in one fresh ignored `prompt-exports/g3-a4-repair.*` directory per attempt. Scratch PostgreSQL, `.venv`, native build output, and other runtime artifacts remain untracked/ignored. Preserve unrelated checkout edits and never overwrite existing evidence.

## Design

### Production change

In `v29_owner_permit_round_trip_owned`, immediately after the existing null callback/input-pointer guard and before string decoding or constructor calls, initialize logical output through the existing bounded delivery helper:

```rust
    if write_bytes(out, out_cap, b"") < 0 {
        return -1;
    }
```

Then leave the existing constructor error arms returning `1` unchanged. This is deliberately empty output rather than a new diagnostic string: it satisfies the contract without expanding diagnostic vocabulary. Because initialization happens before both constructor calls, it covers the whole constructor-error class, including empty fence, rather than special-casing only the two tested identities. Do not change `v29_owner_permit_round_trip`; its supported outcomes already deliver invocation-local output.

Empty output means a leading NUL in the caller's buffer. It does **not** mean scrubbing every byte of the allocation; tests must inspect the logical C string (`out.value`), not demand zeroed trailing storage.

### Regression coverage

Extend the existing `case_a5_round_trip_owned_reused_output_rejections` in `v29/tests/test_g3_export_contract.py`. Do **not** add a `MANIFEST` row: the active export-contract count remains 63 cases.

Insert the new work after the existing five post-claim rejection sublane loop and after the last currently inventoried assertion at base line 1708, but before the case's `return`. This placement avoids shifting every existing assertion line. Reuse the existing positive control that already captures a real boundary ID in `out`, verifies code `4`, verifies exactly one durable boundary, stores it in `stored_control`, and snapshots the initialized bytes in `good`.

Add two constructor-input sublanes:

| Sublane | Execution ID | Idempotency key |
|---|---|---|
| `empty_execution_id` | empty non-null UTF-8 slice | control record's valid key |
| `empty_idempotency_key` | control execution ID | empty non-null UTF-8 slice |

For each sublane, restore `out.raw = good`, create a fresh `ScriptedLedger({})`, invoke `_round_trip_owned_into` with the control fence and the same initialized buffer, and capture immutable snapshots of lane name, before-output, return code, callback history, and after-output. `ScriptedLedger.calls` records actual callback entry and is the required zero-callback witness; do not infer callback absence from SQL rows, payload-hook counts, or parsed boundary requests.

Use exactly four aggregate `expect()` assertions after both invocations, in this order, so the pre-fix red run exercises both inputs before failing on output locality:

1. both expected lanes are present in order and both before-outputs equal `stored_control`;
2. both return codes are `(1, 1)`;
3. both callback histories are empty;
4. both after-outputs are empty logical C strings.

Keep lane-labeled result tuples in every failure detail so an asymmetric future regression is attributable. Do not use unguarded `all(...)` over a possibly empty collection; compare exact pairs. A suitable shape is:

```python
        constructor_lanes = (
            ("empty_execution_id", "", control_record["idempotency_key"]),
            ("empty_idempotency_key", control_execution, ""),
        )
        constructor_results = []
        for name, lane_execution_id, lane_idempotency_key in constructor_lanes:
            out.raw = good
            before = out.value.decode()
            scripted = ScriptedLedger({})
            code = _round_trip_owned_into(
                scripted, lane_execution_id, lane_idempotency_key, control_fence, out)
            after = out.value.decode()
            constructor_results.append((name, before, code, tuple(scripted.calls), after))
        # then four exact pair-wise expect(...) assertions as specified above
```

The empty string is passed through the existing ctypes helper as a zero-length, non-null UTF-8 slice; do not pass `None` or a null pointer. In the pre-fix run, the first three aggregate assertions should pass and the fourth should fail with both lanes still showing the stale control boundary ID. After repair, all four pass.

### Mutation-audit inventory maintenance

Adding four executed assertions changes the export suite's assertion cardinality but not its manifest case count. Update `v29/tests/check_g3_d_g3_01_mutations.py` only as inventory maintenance:

- change `SUITES["export"]["cases"]` from `210` to `214`;
- add the four final physical assertion line numbers from the modified test file to `EXPORT_ASSERTION_LINES`;
- confirm those line numbers against the pristine focused green witness log and final file bytes;
- do not edit `ROWS`, `REQUIRED_OBLIGATIONS`, `REQUIRED_BEHAVIORS`, `UNWITNESSED`, structural anchors, or any residual disposition.

This is not a new mutation family and credits no new kill. The mutation audit terminal case count is expected to remain 145 because the number of audit lanes and registered mutants is unchanged; only the export assertion classification total changes.

### Documentation reconciliation

After the implementation is green, edit only the command annotations in `docs/reviews/v29-open-issues-2026-12-21.md` §7:

- change the export-contract comment `# 62` to `# 63`;
- change both G4 live-gate comments so they say the commands are focused reruns already included in the `--full` aggregate, not commands outside the suite. For example: `# G4 live gate (focused rerun; already included in the --full aggregate)`.

Because the manifest count remains 63 and no gate count changes, do not alter the recorded `24 gates / 967 cases + 19 aggregate` baseline in that file.

## Stage table

| Stage | Goal | Tracked files it may modify | Required exit evidence |
|---|---|---|---|
| R0 — regression red | Add the two constructor sublanes and prove both reproduce stale output on unmodified production bytes | `v29/tests/test_g3_export_contract.py` | Focused lane exits nonzero specifically at the empty-output assertion; both lanes show refusal `1`, zero callbacks, initialized before-output, stale after-output |
| R1 — production repair | Initialize owned-wrapper output before construction | `v29/exec/native/src/lib.rs` | Same focused lane exits 0; both constructor refusals return `1` with empty logical output and zero callbacks; existing first/second-presentation controls still pass |
| R2 — audit inventory | Re-anchor assertion cardinality/line inventory only | `v29/tests/check_g3_d_g3_01_mutations.py` | Inventory matches the final test bytes and focused green witness (`210` → `214` plus the four final physical assertion lines); no mutation-family, obligation, or residual edit |
| R3 — documentation drift | Correct the two active annotations | `docs/reviews/v29-open-issues-2026-12-21.md` | Diff shows only `# 62` → `# 63` and the two G4 annotations corrected |
| R4 — acceptance and handoff | Run the required gates serially and package evidence | None | Focused export lane, full export gate, full mutation audit, permit gate, native-owner gate, and full regression all green; diff confined to allowlist; stop for seventh independent review |

## Literal commands

Run everything from the implementation checkout root. The checkout must have the repository virtualenv at `.venv`; isolated worktrees that lack it must first materialize the same ignored environment or use a checkout that already has it. Run serially: never overlap these commands or put them in the background, because the native crate uses a shared build output directory and the custody feature set differs by gate.

Preflight once per attempt:

```sh
set -e
export PATH="$HOME/.cargo/bin:$PATH"
test -x .venv/bin/python
umask 077
mkdir -p prompt-exports
EVIDENCE="$(mktemp -d "$PWD/prompt-exports/g3-a4-repair.XXXXXXXX")"
printf 'evidence=%s\n' "$EVIDENCE"
git rev-parse --verify HEAD | tee "$EVIDENCE/head.txt"
git status --short | tee "$EVIDENCE/initial-status.txt"
test "$(git rev-parse HEAD)" = "$(git rev-parse 10bf262^{commit})"
test "$(git hash-object v29/exec/native/src/lib.rs)" = "$(git rev-parse 10bf262:v29/exec/native/src/lib.rs)"
set +e
```

The last two `test` commands prove that R0 starts at the requested head with unmodified production bytes. Failure means the checkout is not the planned baseline; stop rather than overwriting or discarding anyone's edits.

### R0 red proof: after the test edit, before the Rust edit

Do not use `set -e` for this expected failure:

```sh
rc=0
G3_WITNESS_LANE=a5_round_trip_owned_reused_output_rejections \
G3_WITNESS_LOG="$EVIDENCE/red-focused.jsonl" \
.venv/bin/python v29/tests/test_g3_export_contract.py \
  > "$EVIDENCE/red-focused.log" 2>&1 || rc=$?
printf 'red-focused exit=%s\n' "$rc" | tee -a "$EVIDENCE/exits.txt"
```

Inspect `$EVIDENCE/red-focused.log` and `$EVIDENCE/red-focused.jsonl` before editing Rust. Require a semantic stale-output failure, not a build, fixture, SQL, selector, or setup failure. If the failure shape differs, stop and report rather than patching on inference.

### R1 focused green proof: after the Rust edit

```sh
rc=0
G3_WITNESS_LANE=a5_round_trip_owned_reused_output_rejections \
G3_WITNESS_LOG="$EVIDENCE/green-focused.jsonl" \
.venv/bin/python v29/tests/test_g3_export_contract.py \
  > "$EVIDENCE/green-focused.log" 2>&1 || rc=$?
printf 'green-focused exit=%s\n' "$rc" | tee -a "$EVIDENCE/exits.txt"
test "$rc" -eq 0
```

Use the final four assertion events in `$EVIDENCE/green-focused.jsonl` to re-anchor the audit inventory. They must be the four new physical assertion lines, and the focused lane must contain exactly four more assertion events than at base.

### R2-R4 sequential acceptance

Run in exactly this order. Stop at the first nonzero exit; do not continue to a later gate and do not rerun commands concurrently.

```sh
export PATH="$HOME/.cargo/bin:$PATH"
unset G3_WITNESS_LANE G3_WITNESS_LOG
set -e

record_gate() {
  name="$1"; shift
  rc=0
  "$@" > "$EVIDENCE/accept-$name.log" 2>&1 || rc=$?
  printf '%s exit=%s\n' "$name" "$rc" | tee -a "$EVIDENCE/exits.txt"
  test "$rc" -eq 0
}

record_gate focused \
  env G3_WITNESS_LANE=a5_round_trip_owned_reused_output_rejections \
      G3_WITNESS_LOG="$EVIDENCE/accept-focused.jsonl" \
      .venv/bin/python v29/tests/test_g3_export_contract.py

record_gate export \
  env G3_WITNESS_LOG="$EVIDENCE/accept-export.jsonl" \
      .venv/bin/python v29/tests/test_g3_export_contract.py

record_gate mutation-audit \
  env G3_AUDIT_PYTHON="$PWD/.venv/bin/python" \
      .venv/bin/python v29/tests/check_g3_d_g3_01_mutations.py

record_gate permit-authority \
  env G3_WITNESS_LOG="$EVIDENCE/accept-permit-authority.jsonl" \
      .venv/bin/python v29/tests/test_g3_permit_authority.py

record_gate native-owner \
  env G3_WITNESS_LOG="$EVIDENCE/accept-native-owner.jsonl" \
      .venv/bin/python v29/tests/test_g3_native_owner.py

record_gate full-regression \
  .venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

Each `record_gate` call appends its exit status to `$EVIDENCE/exits.txt` before the `test` stops the sequence on failure. The inline `env` assignments keep lane/log selection scoped to the intended command.

Expected terminal facts, assuming no unrelated count drift:

- focused lane: one PASS row for `a5_round_trip_owned_reused_output_rejections`;
- full export contract: `[passed] ... cases=63`;
- mutation audit: `[passed] ... mutants=64/64; unwitnessed=4` and export assertion total 214;
- permit authority: `[passed] ... cases=123`;
- native owner: `[passed] ... cases=31`;
- full regression: `g3_regression=pass through=G3-S8 gates=24 cases=967`, frozen G1/G2 pass, aggregate 19/19 including the two G4 live entries.

Record actual measured counts in the handoff. Investigate any mismatch; never edit expectations merely to hide a count change.

Final read-only workspace checks:

```sh
git diff --check
git status --short
git diff -- v29/exec/native/src/lib.rs v29/tests/test_g3_export_contract.py v29/tests/check_g3_d_g3_01_mutations.py docs/reviews/v29-open-issues-2026-12-21.md
```

The tracked diff must be confined to the four-file allowlist. Do not stage the plan, evidence, logs, scratch output, or any source file.

## Handoff to Orchestrate

One Orchestrate implementation run owns R0-R4 in series. Give it this plan, the exact base `10bf262`, and instruction that user approval for ordinary local edits/tests is already present but git staging, committing, pushing, destructive cleanup, and evidence overwrite remain forbidden. The implementation run must return:

- scoped diff and blob identities for the four allowed files;
- red/green focused logs and witness JSONL, including callback histories;
- final dylib identity printed by the export harness;
- mutation-audit, permit, native-owner, and full-regression logs with exit statuses;
- the return-path census confirming no additional reachable supported stale-output early return;
- confirmation that no closure claim, matrix edit, mutation-family addition, or R2/F7 change was made.

After those artifacts are green, stop implementation. Submit the packet to the seventh independent review; that reviewer owns the A/B verdicts and all residual dispositions.
