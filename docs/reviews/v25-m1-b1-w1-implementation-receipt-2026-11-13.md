# v25 M1 B1 W1 implementation receipt

2026-11-13. **W1 accepted by root after independent frozen689/results audit, using the authorized bounded qualification-method correction now recorded in r2 §9.** B1 acceptance/M1 completion remain false. Root ended the W1 source hold and released W2 siblings to edit their assigned code. This W1 writer performed no W2 implementation, FULL/prefix/PG/provider run, archive, staging, commit or push.

## Binding and changed paths

Before edits, durable worktree binding and physical checkout both matched:

- Root: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
- Worktree: `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`.
- Branch: `v25/m0-baseline`; HEAD: `324ca7396b7f72ce5de8555766162bed618a630f`.
- Initial index empty; 4 tracked modifications / 1503 untracked paths. Initial per-file size/SHA snapshot retained in final audit evidence.

Only these five source/test paths were written by W1, plus this new receipt:

| Path | Change | Final bytes / SHA256 |
|---|---|---|
| `v25/harness/m1_a4_contracts.py` | Exact original restored | 106670 / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58` |
| `v25/harness/m1_b1_a4_source_controls.py` | New 133-line, two-function rehome; explicit original dependencies, including `LOCAL_TESTS` | 8072 / `7cc6928cd5289aa61454046fd338eb4ab4c00d246fb994288414ca712eba2805` |
| `v25/harness/m1_b1_regression.py` | `run_a4` source-controls import switched; other A4 imports retained | 3738 / `62f3a4f8fd28a37474c27dcddaff7ff982378b6c442474ecfbc51cf6701e0d54` |
| `v25/tests/test_b1_a4_copy_adapter.py` | Separate original/B1 fixture imports, new module pin, CA28 AST/import checks | 20975 / `8416c57e0fd03938be8b42c003121a044b719421537e3fa5d8e6ddd0fa85e1f1` |
| `v25/tests/test_b1_a4_source_controls_equivalence.py` | Actual non-PG production chains, exact static proof and separately labelled assembly differential | 21475 / `8994319b255b30909cead5a7d44f2b948a2df41409226d944bc04749ee96a0ca` |

Both immutable original copies named in r2 were read and matched the restored A4 exactly. No other frozen source, baseline, allowlist, normalizer, `rebase_facts` or evaluator was changed by W1. No manifest edit was needed: the existing Python wildcard includes both new files.

## Final commands and evidence

All paths below are relative to the physical root. Final evidence batch:

`prompt-exports/v25-m1-b1-w1-implementation-20261113-03/`

The exact argv, sanitized environment, source-at-start/end, stdout, stderr and exit are retained under `commands/{copy-adapter,source-controls}/`. The command runner and final audit source are retained under `tools/`. No gate result is inferred from the runner's own exit.

```bash
W1_PYTHON=/Users/wxl/Projects/pg-agent/.venv/bin/python
W1_BATCH="$PWD/prompt-exports/v25-m1-b1-w1-implementation-20261113-03"
"$W1_PYTHON" -I -B "$PWD/v25/tests/test_b1_a4_copy_adapter.py" \
  --evidence-dir "$W1_BATCH/copy-adapter" --python "$W1_PYTHON"
# exit 0: PASS_COPY_SEAM_ONLY
"$W1_PYTHON" -I -B "$PWD/v25/tests/test_b1_a4_source_controls_equivalence.py" \
  --evidence-dir "$W1_BATCH/source-controls" --python "$W1_PYTHON"
# exit 0: PASS_BOUNDED_NON_PG_SOURCE_CONTROLS_QUALIFICATION
"$W1_PYTHON" -I -B /tmp/v25-w1-final-audit.py
# final audit revision exit 0: PASS_W1_FINAL_AUDIT
```

- `copy-adapter/result.json`: all 28 IDs passed, seven copy controls; source rejection reasons, missing/extra/bytes/duplicate/symlink/wrong-root/pending-lock cases preserved. `copy-order-controls.json` is exactly 3087 bytes / `b8cf38e1650f64b9bc40c0eaf3a0cc3f15cd70b6a0e5c31ca8ad3e278905ce19`. The fixed `copy-order-controls/symlink/workspace/extra.rs` remains a symlink in private negative fixtures.
- `source-controls/live-producer/` and `live-producer-repeat/`: two actual B1-explicit complete `source_controls` chains on the native-profile-bound root. All non-copy producers are the original function objects; the original consumers and writer execute. No production control/global is replaced.
- Original non-PG results include claim 12, repair 27, integer projection 96 positives / 171 rejected mutants / 32 wide parses, bootstrap 18, held 397, SQL witness 15, evidence namespace 14, SQL projection 41, install source 84. Full raw artifacts and native returns are retained, not reduced to these counts.
- `source-controls/result.json`: all three assembly pairs are exactly equal across the entire returned document, including captured raw non-copy returns; copy JSON is byte-equal to the actual live production output. Assemblies are explicitly labelled `ASSEMBLY_DIFFERENTIAL_ONLY`.
- `source-controls/children/*/terminal.json`: both live producers and both assembly children exited 0, native group observation GONE, cleanup errors empty, no timeout/resource/monitor/evidence failure. Original 240s / 2 GiB / 32 MiB limits were retained. Live chains took about 25.4s / 24.4s; peak sampled group RSS was 282984448 / 286310400 bytes.
- `final-audit-02/frozen689.json`: all 689 expected/current size/SHA records match; original manifest is 432640 bytes / `35a3df838ccb5f68b854aa2bcdecd75c19c020d93383e5a5f96730d909b3a398`. Existing canonical/lib insert-only relationships also passed.
- `final-audit-02/exact-function-inverse.json`: entire function text matches the frozen original after only the listed signature/forward/source-validator inverses. The qualification also checks original global dependencies, all nine original non-copy producers, original scan targets and exact producer order; import closure passes in actual and private fixture roots.

The four final W1 command source snapshots and the W1 audit captured **747 files / aggregate `fbda4165a4af0ccc4385b9b537def2c13f45511c750af1a33991049447cd3a99` at check time**. This is the historical W1 checked identity, including sibling plumbing visible then, not a claim about the later current checkout. Subsequent W2 changes are expected; this writer did not investigate or recheck them. Root owns the later combined-candidate freeze/reverification. Old 744-source identities and historical partial/FULL evidence were not reused.

## Qualification correction and precise limitations

The root explicitly authorized this bounded method during implementation: actual unmodified producers/original consumers + exact frozen function/global/order proof + separately labelled assembly differential using captured raw non-copy returns + CA28/copy controls. The assembly seam creates private `FunctionType` instances with copied globals and nine recorded-return providers; production module dictionaries/functions remain untouched. Every provider checks its assembly store binding; the captured record is SHA-pinned in each fixture marker. Entire raw return values pass through, with no PID/time/path transformation.

**Three-mode whole live equality is not claimed.** The first attempted unmodified original-default full chain in a private A4 root was rejected by frozen E11: `_evidence_native_inputs()` reports fixture-root `common.py` and `journal.py` paths, while `SQL_EVIDENCE_NATIVE_PROFILE` pins the physical checkout paths. Exact failure evidence remains at:

`prompt-exports/v25-m1-b1-w1-implementation-20261113-01/source-controls/children/A4/stderr`

The cause chain is `BoundaryError('e11_native_profile')` → `ContractError('a4_witness_control_reason:parameters-lf-True')`; terminal exit 1, approximately 5.18s, GONE/errors[]. No profile, frozen source or validator was relaxed. On the live B1 root, original-default also has the deliberately incompatible 18-file validator; CA02/CA03 prove its exact rejection.

Independent actual live repeats produce **56 raw differences**, fully enumerated with both values in final `source-controls/result.json: live_repeat_raw_differences`. The exact JSON-pointer field set is the Cartesian product of indexes `{9,10,11,12,13,14,16,18,20,22,23,24,25,26}` and these four suffixes:

- `/repair_controls/checks/<index>/leader_pid`
- `/repair_controls/checks/<index>/launch/leader_pid`
- `/repair_controls/checks/<index>/launch/pgid`
- `/repair_controls/checks/<index>/launch/start_monotonic_ns`

These are original subprocess launch observations: the OS allocates fresh PIDs/groups, and the original launch recorder reads a fresh monotonic start time. All remain unmodified. Bootstrap receipts additionally retain original temporary directories, inodes, start times and disk observations; its source-controls return is the original count 18, not those receipts. The bounded PASS does not assert equality of independent native observations.

Earlier evidence is preserved: batch 01 copy gate exit 0 / full private-root attempt exit 1 as above; batch 02 copy exit 0 / complete supporting qualification exit 2 (`UNVERIFIED_W1_WHOLE_LIVE_EQUIVALENCE`) before root's method adjudication. A preliminary stdin-only closure probe exited 1 because its synthetic `__main__.__file__` was outside the manifest; the actual source-file entry closure checks passed. An initial final-audit attempt exited 1 on an overbroad assumption that root-owned r2 would remain byte-identical; the corrected audit records root's before/after identities without rewriting it. No failed evidence was overwritten or promoted to PASS.

## Preservation and writer stop

At the captured W1 final-audit time: same branch/HEAD, empty index, no preexisting path missing. The four original tracked modifications remain byte-identical. Changes outside W1 are only root-owned r2 and the four disclosed sibling plumbing paths; W1 neither edited nor reverted them. Root independently rehashed all 689 rows and checked final batch 03 command exits/results before requesting writer-stop.

No source/test edit or test followed that request. After root accepted W1 and released W2, only this receipt was updated to record acceptance and the historical identity boundary. W1 writer-stop remains in effect. W2/W3, R4 predicate rebind, A4 PGNUM 24672 / 27 detectors / 229 responsibilities and B1 release remain outside this receipt. SQL_LOAD_ORDER = N/A.
