# D-G3-01a — bounded round-trip output-locality repair

**Status:** Implementation plan only. No probe or gate result is asserted here.
**Base:** `10bf262`; candidate native bytes `45e6b8a`. Six formal rejections, seventh
independent review pending. **Workflow:** Deep Plan launch denied by the session;
manual planning fallback. Execute through one bounded Orchestrate run.

## Context and scope

Authority: [seven-round investigation and Oracle ruling](../reviews/v29-g3-d-g3-01-seven-round-investigation-2026-12-21.md),
[D-G3-01 split ledger and review outcomes](../reviews/v29-g3-deviation-ledger.md),
and the [fixed twelve-criterion acceptance matrix](v29-g3-d-g3-01-split-acceptance-matrix-2026-12-20.md).
The A4 finding is source-inspected, not reproduced: in
`v29/exec/native/src/lib.rs:328–334`, the owned wrapper returns `1` from the record
constructor's error arm without delivering anything. Valid non-null zero-length
identity slices can reach that arm. A caller reusing the output buffer sees the
prior invocation's boundary ID alongside the new refusal. This is not evidence
of fresh dispatch, a durable write, or rollback.

Do not edit SQL authority, custody semantics, R2/F7, frozen V25 core, migration
catalog, gate registry, or the fixed matrix. Do not change the pointer contract,
add mutation families, pursue speculative residuals, write a closure report,
or claim D-G3-01a acceptance. No git add, commit, or push, including in delegates.

## Stages and exact write allowlist

| Stage | Tracked paths allowed to change | Exit evidence |
|---|---|---|
| R0 — reproduce | `v29/tests/test_g3_export_contract.py` | Both new isolated A4 lanes fail at the stale-output assertion on untouched native bytes; all setup, return-code, and callback checks pass before that assertion. |
| R1 — repair and audit | `v29/exec/native/src/lib.rs` | Same probes now green. Branch-by-branch table for both exports establishes that every applicable completed refusal delivers local output, with documented delivery failure kept separate. |
| R2 — verify | None | Full export gate and sequential full G3-S8 regression green; frozen gates and existing controls intact. |
| R3 — reconcile and hand off | `docs/reviews/v29-open-issues-2026-12-21.md` | Only the named active count/command annotations corrected; diff confined to allowlist; evidence packet submitted to seventh independent review. |

Build and scratch PostgreSQL outputs are untracked runtime artifacts. Write new
private evidence only under a fresh `prompt-exports/g3-a4-repair.*` directory;
never overwrite existing evidence. Preserve unrelated checkout edits.

## R0 — implement the permanent probe first

Use `_rt_fixture` and `_round_trip_owned_into` (near
`v29/tests/test_g3_export_contract.py:1641–1708`). Add two independent `MANIFEST`
rows using the exact case IDs in the commands below, criterion A4 and the owned
symbol. Share test setup if useful; do not fold the cases into one assertion
where the first red masks the second.

For each lane, get a genuine positive round-trip control in a 4096-byte
`ctypes` buffer: require validated replay code `4`, a nonempty boundary ID,
and that it matches the single durable boundary for the control execution.
Pass that **same** initialized buffer and its capacity to the actual owned
symbol for the rejecting invocation. Substitute only the chosen identity
with an empty UTF-8 slice: use live non-null backing storage and length zero.
Keep the other identity and fence valid, and supply a live trusted callback.
Use a fresh rejection transport/counter (or snapshot the count after control)
and measure **all** callback entries, not just boundary calls. Do not pass
null/dangling/aliased pointers or malformed memory. Check refusal `1` and
zero callback delta before checking output.

Record the old ID, before/after raw bytes through the first NUL and whether the
entire buffer stayed unchanged, and record code and callback delta. On red
specifically require a lane assertion showing that the old ID is still the
current output, unchanged; setup/build/SQL/selector failure does not count.
On green require an empty C string (first byte NUL) or the exact chosen
invocation-local refusal diagnostic, with no old ID as current output. Do not
require scrubbing bytes beyond the terminator. Retain all existing positive,
replay, and first-/second-presentation controls, including the non-owned fixture.

### Literal red and green commands

Run from the implementation checkout root, with the repository's working
`.venv`, local scratch PostgreSQL prerequisites, and offline native toolchain.
Never overlap any command rebuilding or loading the same native target.
The custody-disabled toolchain gate can replace the shared dylib while another
gate needs custody symbols. Run sequentially as written; parallelism is only
safe if both build **and actual loader paths** are isolated per invocation.
Use no provider calls and no production database.

Red, before changing Rust (run as a shell block; do not enable errexit within
the expected-failure loop):

```sh
umask 077
mkdir -p prompt-exports
EVIDENCE="$(mktemp -d "$PWD/prompt-exports/g3-a4-repair.XXXXXXXX")"
printf 'evidence=%s\n' "$EVIDENCE"
git rev-parse HEAD 45e6b8a:v29/exec/native/src/lib.rs > "$EVIDENCE/baseline.txt"
git hash-object v29/exec/native/src/lib.rs >> "$EVIDENCE/baseline.txt"
test "$(git hash-object v29/exec/native/src/lib.rs)" = "$(git rev-parse 45e6b8a:v29/exec/native/src/lib.rs)" || exit 1
for lane in a4_round_trip_owned_empty_execution_id a4_round_trip_owned_empty_idempotency_key; do
  rc=0
  G3_WITNESS_LANE="$lane" G3_WITNESS_LOG="$EVIDENCE/red-$lane.jsonl" \
    .venv/bin/python v29/tests/test_g3_export_contract.py \
    > "$EVIDENCE/red-$lane.log" 2>&1 || rc=$?
  printf '%s red exit=%s\n' "$lane" "$rc" | tee -a "$EVIDENCE/exits.txt"
done
```

Inspect both logs before editing production code. If either does not reproduce
the specified failure, stop and report the mismatch; do not patch on inference.

Green, after R1, with the same `EVIDENCE` variable and unchanged probe assertions.
Use a fresh evidence directory for any retry rather than overwriting logs.

```sh
git hash-object v29/exec/native/src/lib.rs v29/tests/test_g3_export_contract.py > "$EVIDENCE/repaired-blobs.txt"
for lane in a4_round_trip_owned_empty_execution_id a4_round_trip_owned_empty_idempotency_key; do
  rc=0
  G3_WITNESS_LANE="$lane" G3_WITNESS_LOG="$EVIDENCE/green-$lane.jsonl" \
    .venv/bin/python v29/tests/test_g3_export_contract.py \
    > "$EVIDENCE/green-$lane.log" 2>&1 || rc=$?
  printf '%s green exit=%s\n' "$lane" "$rc" | tee -a "$EVIDENCE/exits.txt"
  test "$rc" -eq 0 || exit "$rc"
done
```

## R1 — repair the output path, not the test inputs

Route the owned record-construction error through existing `write_bytes`
delivery semantics. Prefer the smallest fix: empty text on local refusal,
return `1` on completed delivery, `-1` if even that delivery fails. No ad hoc
clearing on undeliverable storage and no change to what the caller may treat
as current output after a delivery error. Do not zero buffers globally, add
new identity-specific prechecks, or touch callback/delegated behavior. Empty
fence reaches the same constructor error class (see frozen
`v25-core/src/types.rs:253–257`); the disposition must cover the entire error
arm, not two special-case inputs.

Include this return-path census in the handoff, with final source references
and an observed/structural distinction:

| Path at baseline (`lib.rs:222–350`) | Required disposition/evidence |
|---|---|
| Non-owned callback/record/auth guards; owned callback/string pointer guards | Classify against documented live/non-null pointer premises. No unsupported-pointer probes or changes to sentinel handling. |
| Owned `ArtifactRef::new` error | Trace fixed, valid digests and nonempty approval to constructor checks; unreachable with supported inputs/current constants. Document why no lane is needed; if actually reachable on current bytes, fix only the same output-locality class. |
| Owned `ExecutionRecord::new` error | Both independent red/green lanes; structurally show every constructor error takes the same delivery path, including empty fence. Check successful delivery maps to `1`, failed delivery to `-1`. |
| Owned delegation | Show it returns the non-owned verdict unmodified and passes the original buffer/capacity. |
| Non-owned claim Invalid/Unknown; first boundary Conflict/Unknown | Trace the delivered local diagnostic and original code; retain existing controls. |
| Non-owned second Conflict/Unknown/fresh commit/mismatched replay | Trace local output without prior or first-presentation ID; preserve first/second rejection controls. |
| Non-owned validated matching second Replay; delivery failure | Boundary ID comes from validated same-invocation receipt only; `write_bytes` performs bounded NUL-terminated delivery or reports `-1`. On failure the buffer is not current output; no rollback inference. |

If the census finds another **reachable** supported rejection in these exact
exports with the same class, correct it locally within the allowlist and
present branch evidence. Do not refactor unrelated early returns based on
syntactic similarity. Distinguish paths proved by raw ABI observation from
paths shown by constructor inputs/control flow; no new mutation registration.

## R2 — literal sequential regression

After focused green, run the following in order in the same shell, with no
witness selector/log environment carried into the full runs:

```sh
unset G3_WITNESS_LANE G3_WITNESS_LOG
rc=0
.venv/bin/python v29/tests/test_g3_export_contract.py > "$EVIDENCE/export-full.log" 2>&1 || rc=$?
printf 'export-full exit=%s\n' "$rc" | tee -a "$EVIDENCE/exits.txt"
test "$rc" -eq 0 || exit "$rc"
rc=0
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full > "$EVIDENCE/full-regression.log" 2>&1 || rc=$?
printf 'full-regression exit=%s\n' "$rc" | tee -a "$EVIDENCE/exits.txt"
test "$rc" -eq 0 || exit "$rc"
```

Require one export pass terminal and both new A4 rows PASS. Expect 65 cases
(63 prior plus two new), without weakening any prior rows. Require the
regression pass through G3-S8, frozen G1/G2, S6 export/permit/native-owner/
existing full mutation audit, and the 19-command aggregate, including
`g4_agent_loop_live` and `g4_terminal_barrier_live`. Expect 24 gates / 969
stage cases if the only count delta is these two rows. Record measured counts
and investigate any mismatch instead of changing expectations to hide it.
Do not change the registry or skip gates to obtain green.

## R3 — reconcile and stop

In the open-issues command block (`docs/reviews/v29-open-issues-2026-12-21.md:193–197`),
replace `# 62` with accurate, scoped counts: 63 for the pinned baseline,
plus the measured post-repair count if citing this run. If annotating the
full-regression count there, distinguish the historical baseline 24/967 from
the post-repair count. Mark the standalone G4 live commands as focused reruns
**already included in the `--full` aggregate**, not G3 stage gates. Preserve
historical reports and recorded baseline counts; do not write verdict/closure
language. Check `git diff --check` and compare pre/post status and scoped diff,
including untracked files, against the exact allowlist. Do not stage anything.

One Orchestrate run owns R0–R3 in series. Hand off the exact base and resulting
diff/blob identities, dylib identities from the export harness, red/green
logs and callback observations, return-path census, full regression results,
and the active-doc diff. Once the class is closed across applicable paths and
regression is green, **stop implementation and submit that packet for the
seventh independent review**. The reviewer applies the unchanged matrix, gives
separate A/B verdicts, and owns all four residual dispositions. Reopen only a
specific falsified production path or evidence row. No extra broad repair,
no closure report, no D-G3-01a acceptance, and no inference about R2/F7, overall
G3 closure, or G4 readiness.
