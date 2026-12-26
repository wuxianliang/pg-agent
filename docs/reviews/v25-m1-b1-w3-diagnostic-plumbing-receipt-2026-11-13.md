# B1 W3 diagnostic-stop plumbing receipt

2026-11-13. **PLUMBING / FINITE CONTROLS COMPLETE ONLY; B1 UNVERIFIED / M1 INCOMPLETE.** No production prefix, FULL candidate, Cargo build, PG, provider, Oracle, archive or Git write was performed. `test_b1_full_entry.py` below is the finite bootstrap infrastructure script, not a FULL candidate run.

## Binding and scope

RepoPrompt durable binding: `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`. Both initial and final physical checks report root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, empty staged index. Initial status: four existing tracked modifications and 1504 untracked paths; existing dirty work retained. Final tracked modifications are the same four paths (design, conformance matrix, deviation ledger, v25 README).

Changed by this W3 task:

- `v25/harness/m1_b1_outer.py`: flag-only parser/forwarding/vector hunks, plus conditional preservation of the diagnostic worker reason after Guardian classifies clean exit2. Missing/malformed worker results retain the wrapper reason; resource/cleanup failures retain their cause.
- `v25/harness/m1_b1_suite.py`: optional default-false diagnostic branch after `run_prior_sealed` and `prior-after-a4-before`, before A4. Explicit input check → import closure → stable check → private AFTER. Diagnostic receipt pins actual A2/A3 seal/facts/readset, prior begin/end, compile-prefix and boundary observations; checks 278 exact command digests including the 23 compile prefix; raises `Unverified('b1_a2_memory_prefix_stop')`.
- `v25/tests/test_b1_contracts.py`: reject non-full diagnostic use before store/build; pass flag to formal candidate; retain existing exit2/result/cleanup behavior.
- `v25/tests/test_b1_full_entry.py`: original F01/F02 vectors retained; F24 true/explicit-false vectors, F25 non-full rejection, F26 real Guardian/admission/scanner/request/ack/intent transport.
- `v25/tests/test_b1_diagnostic_controls.py` (new): finite synthetic worker/suite/outer parser seams and diagnostic evidence rejection controls.
- This receipt.

No edits to W1-owned files, root r2 plan, frozen689 inputs, evaluator bodies, `m1_b1_phase_facts.py`, budgets, 278/23/284 counts or late FULL validation. No W2 cleanup overlap was needed. Diagnostic `guardian_window` contains pinned observation references and explicitly requires independent resource/cleanup audit; it does not grant resource qualification.

## Actual commands and exits

Commands ran from the bound root. Private evidence directories were fresh and retained, including failed attempts.

```sh
uv run python v25/tests/test_b1_diagnostic_controls.py --evidence-dir prompt-exports/v25-w3-diagnostic-finite-20261113-01
```

Exit **2 before test startup**: uv metadata resolution could not find the relative local DuckDB wheel under the worktree parent. No dependency or repository configuration was changed. Subsequent finite scripts used the existing environment with `--no-sync`.

```sh
uv run --no-sync python v25/tests/test_b1_diagnostic_controls.py --evidence-dir prompt-exports/v25-w3-diagnostic-finite-20261113-01
uv run --no-sync python v25/tests/test_b1_diagnostic_controls.py --evidence-dir prompt-exports/v25-w3-diagnostic-finite-20261113-02
```

Both exited **0**. The second is the final expanded control set: non-full outer/worker rejection before store creation; diagnostic worker return2 with dedicated reason/AFTER/no A4/no PG/no formal evidence; default FULL reaching the A4 sentinel; all three AFTER checks failing closed; 11 receipt negative controls; six outer parser/reason controls (dedicated stop, flag absent, resource, cleanup, missing result, malformed result).

**These worker controls replace compile/case/prior producers and input capture through test-only mocks. Their `compiled=true` and tiny 278 synthetic command artifacts are seam observations, not compilation, evaluator, production seal, prefix or resource evidence.** Outer parser controls use a finite fake Guardian and do not qualify production cleanup.

```sh
uv run --no-sync python v25/tests/test_b1_full_entry.py --evidence-dir prompt-exports/v25-w3-full-entry-finite-20261113-01 --python-closure /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da
```

Exit **1** at new F26: its environment used `/usr/bin:/bin`, so bootstrap rejected `b1_full_environment_path` before the intended closure-pin rejection. Original F01–F23 had completed. Corrected only the new fixture to the existing FULL PATH/encoding contract.

```sh
uv run --no-sync python v25/tests/test_b1_full_entry.py --evidence-dir prompt-exports/v25-w3-full-entry-finite-20261113-02 --python-closure /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da
```

Exit **0**. All original F01–F23 and new F24–F26 passed. F26 passed actual flagged worker argv through unmodified EvidenceStore scanner and real admission to a deliberately bad bootstrap closure pin, before worker business: actual worker/classified exits **2**, `fixture_runtime=null`, native cleanup GONE/errors empty, request digest/ack and `worker-intent.json.actual_argv` exact. Its reason is deliberately `b1_full_closure_pin`, **not** the production diagnostic stop. This is transport evidence only.

Additional command `python3 - <<'PY'` read and `compile(..., dont_inherit=True)` checked the five changed Python paths above without writing bytecode: exit **0**. Initial/final `pwd -P`, `git rev-parse --show-toplevel`, `git branch --show-current`, `git rev-parse HEAD`, read-only status/index checks also exited **0**.

Final private summaries: `prompt-exports/v25-w3-diagnostic-finite-20261113-02/result.json` (`FINITE_DIAGNOSTIC_SEAMS_ONLY`), `prompt-exports/v25-w3-full-entry-finite-20261113-02/result.json` (`FOCUSED_ONLY`). No PASS/acceptance conclusion is derived from them.

## Remaining true-prefix audit after W1/W2 and candidate freeze

- W1/W2 completion/rechecks, exact R4 rebind and final candidate/source closure freeze remain coordinator work; this task did not update aggregates or production receipts.
- Run the authorized fresh production prefix once, via the real full outer→worker path. Independently inspect actual A2/A3 seal, facts and readset files, prior begin/end and `prior-after-a4-before` observation. Require exact 278 digests containing the production 23 compile commands; retain late FULL=284. Existing `consume` requires prior+A4 completion and is unchanged; its actual prefix consumption remains a FULL audit.
- Verify both A2 generations and original comparisons, A2/A3 uncached evaluators, both captures/readset comparisons, actual command/admission/cleanup evidence and explicit diagnostic AFTER under this same candidate/batch. Synthetic control artifacts do not count.
- Audit every Guardian/owner window, owned RSS including live parent ≤2 GiB, inner ≤2 GiB, all resource/evidence/source/external failures and original cleanup consumers. No memory or EPERM fix is claimed here.
- Audit real worker, outer and launcher exit2 independently: dedicated `b1_a2_memory_prefix_stop` remains visible; result UNVERIFIED, PG incomplete, fixture launch false/null; no PG acquisition, A4 phase, formal evidence or PASS. The finite parser and bootstrap controls do not fulfill these three production audits.
- Diagnostic evidence cannot migrate to FULL. FULL1/FULL2 remain unrun and require the plan's separate complete independent acceptance sequence.

SQL_LOAD_ORDER: N/A. Stop here as requested; production validation follows W1/W2 and candidate freeze.
