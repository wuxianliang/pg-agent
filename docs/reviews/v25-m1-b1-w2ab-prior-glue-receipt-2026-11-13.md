# v25 M1 B1 W2A/B prior-glue receipt

2026-11-13. **W2A/B implemented; finite controls exit 0. B1 UNVERIFIED / M1 INCOMPLETE.** This is B1 prior glue, not an execution claim for literal old `m1_a4_suite.run_regressions`. Full corpus, memory-budget qualification, combined W1/W2 recheck, R4 rebind and production prefix/FULL remain pending with root.

Initial read-only hold was respected; writes/tests started only after explicit ROOT HOLD RELEASE. Durable binding and physical checkout matched worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`, root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Final status retains that branch/HEAD, empty index and the four preexisting tracked modifications. No existing dirty/untracked path was removed or reverted.

Only the two source/test paths below and this receipt were written by this worker. No edit overlap: W1's `run_a4` import is retained; sibling W2C process/outer/cleanup tests and completed diagnostic plumbing are untouched. No handoff format, module-global replacement, frozen-source edit, evaluator edit, plan edit, dependency change, Oracle, PG/provider, archive or Git write.

| Changed source | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_regression.py` | 7023 | `9b1adfcc3654343f8e93efe9bb32a0612cab7e53e06b856a1996d280668ad856` |
| `v25/tests/test_b1_prior_glue_controls.py` | 18596 | `4b5f4b6da47cc8c5480edf80242a926851a035c6519d10eba1c86358eb74edf7` |

## Implementation and order

- `run_prior` directly calls `_b1_prior_glue`; original A2/A3 functions remain direct calls one active helper frame below `run_prior`. Original imports/aliases, commands/argv, input bindings, response identity, mismatch output, require reasons, all comparator/review/holder/regeneration/drift/lock/mutant controls and return are retained in order.
- Original A2 prepare and `verify_a2_inputs` precede requests/coverage release. A3 prepare sees both empty and the original expected oracle retained. After original commands and response bindings, only bound `request2` is iterated line by line into the original list-of-dicts shape, before original A2 compare. Successful compares release all three A2 containers before the original remaining controls.
- Second A2 prepare remains independent. `_request_bytes_equal` compares bytes in fixed 1 MiB blocks, fills short reads, consumes both streams to EOF even after mismatch, and retains `b1_a2_reconstructed_requests`. Original compare and `b1_a2_reconstructed_comparison` remain. Its success precedes requests/coverage release; expectations are written next; the object is explicitly deleted before final prior receipt write.
- The recorded adapter is truthfully `m1_b1_regression._b1_prior_glue`.

Exact function-text pins (entire AST line spans, including final newline) are in final `source-audit.json`: `_b1_prior_glue` line 12, 2529 bytes / `248411db619a2faf267c23ea9108f8d189b2caf20108493750820796a7c3ec8d`; `run_prior` line 74, 1550 bytes / `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568`; `run_a4` line 103, 1569 bytes / `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`. These are source pins, **not** an R4 predicate rebind.

## Actual finite controls and evidence

Final evidence: `prompt-exports/v25-m1-b1-w2ab-controls-20261113-02/`. Exact argv/cwd/exit and stdout/stderr: sibling directory `prompt-exports/v25-m1-b1-w2ab-controls-20261113-02-command/`.

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B \
  v25/tests/test_b1_prior_glue_controls.py \
  --evidence-dir prompt-exports/v25-m1-b1-w2ab-controls-20261113-02
# actual exit 0: PASS_B1_PRIOR_GLUE_FINITE_CONTROLS_ONLY
```

- Static inverse checks preserve every original prior statement in order after removing only the counted release/reload additions and local `file_identity` import/docstring. Fixed request/case-set/expected/response constants exactly match the frozen values; no full request read/split is used by `run_prior`.
- Eight dynamic scenarios: positive, unknown, duplicate, missing, negative wrong output, command failure, second-reconstruction byte mismatch and second original-compare mismatch. Exact reasons are retained. Positive event order covers both preparations, verify/release, A3 prepare, both bindings/commands, restore, both comparisons, all original control call sites, independent reconstruction, expectations-after-release and final-write-after-object-release. Original command-file `finally` cleanup is checked including the failure path.
- Dynamic order probes use **identical production code objects in private test namespaces** with explicit small imported collaborators. They do not replace module dictionaries, `sys.modules` or production callbacks. The actual unchanged A2 comparator runs on miniature positive/negative cases. A3/control collaborators are event probes; their full production bodies are not claimed executed by those probes. Original prior-body equivalence is independently checked statically.
- Nine byte-comparison groups cover empty/equal, exact block boundary, independently short reads, both length directions, shared-prefix/different tail, early mismatch with complete EOF consumption, and real file equality/extra tail. Every stream read is bounded to 1 MiB.
- Original A2 `test_m1_a2_contracts.comparator_controls` actually executes all eight controls, including unknown/duplicate/missing and four negative-output cases. The final result checks module globals unchanged and pinned sources stable during execution.
- Weak-reference observation proves the second reconstruction is already released at final prior write, rather than merely after function return. The final test revision strengthened this check and was actually rerun.

A separate narrow source audit actually exited 0 (`PASS_W2AB_SOURCE_AUDIT_ONLY`), saved as final `source-audit.json`. Inverting the listed W2 edits over the **entire regression file** exactly recovers W1's 3738-byte source SHA `62f3a4f8fd28a37474c27dcddaff7ff982378b6c442474ecfbc51cf6701e0d54`; this includes unchanged W1 `run_a4` wiring and sealed entry functions. Seven explicitly checked boundary files match their pre-edit SHA: A4 suite, A2/A3 contracts, original A3 test, common, phase facts and restored A4 contracts (`106670/f5dd73a…`). This local seven-file audit is not a new all689 qualification.

Earlier attempts are not hidden: `uv run --offline` exited 2 before script startup because the adjacent DuckDB wheel was absent; `uv run --offline --no-sync` exited 1 at import because that environment lacks psycopg2. Neither ran the controls. Using the existing W1 interpreter, batch 01 exited 0; after the weak-reference check was strengthened, final batch 02 also exited 0. Prior evidence was not overwritten.

## Remaining boundary

No RSS improvement is claimed from object release alone. No actual full A2/A3 generation, 224813/762 corpus execution, production 278-prefix seals, expensive W3 prefix/FULL, PGNUM or B1 acceptance was run here. W1's historical 747-file aggregate `fbda4165…` is superseded by changed source; root owns the final combined identity/freeze, all689/W1/W2 recheck and R4 rebind while the W2C sibling completes its separate scope. SQL_LOAD_ORDER = N/A.
