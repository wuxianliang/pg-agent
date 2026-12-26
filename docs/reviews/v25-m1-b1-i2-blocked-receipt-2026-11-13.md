# B1 I2 / DP2 blocked receipt

2026-11-13. **DP2 BLOCKED; I3 LOCKED; B1 UNVERIFIED / M1 INCOMPLETE.** Original external identity validation actually exited 1. The coordinator confirmed this is a frozen-contract blocker and directed completion of useful bounded work only. No final candidate release or closed runtime package is claimed.

`ROOT=/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
`BASE=$ROOT/prompt-exports/v25-m1-b1-i2-finalization-20261113-01`.
`PY=/Users/wxl/Projects/pg-agent/.venv/bin/python`.

## Exact blocker and observations

Unchanged declaration: `prompt-exports/v25-m1-recovery-external-binding-20261112-01/EXTERNAL-THIRD-EPOCH-DECLARATION.json`, **4670303 B / SHA256 `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`**. The original `external_identity(root=ROOT, external_binding=...)` → `_bound_external_identity` → `_binding_observe` raises **`ContractError: b1_binding_current_metadata`**. Actual command/exit/trace are preserved as `inputs-01-{intent,terminal}.json` and `inputs-01-stderr`. It stops at the first mismatch; the subsequent complete observations are diagnostic, not a successful validator run.

All **1443/1443** declared file members were independently streamed and observed. Every member differs only in `device`: expected **16777233**, actual **16777230**. SHA/size/inode/mode/uid/gid/mtime/ctime/xattrs match; no other difference or observation error was found. No causal attribution is made. Example: `prompt-exports-archives/v25-m1-b1-a4-rebase-prep-20261110-01.g0001.manifest.jsonl` retains inode 217716857 and ctime/mtime 1794371005588219869; its device differs as above.

All eight declaration package trees were also checked: **2898/2898** metadata records differ only in device, and each exact member set matches. The original catalog readset's **1166 files** were streamed and SHA-checked. Unread file SHA fields remain declared values and are explicitly not claimed as measured. The package observations do not bypass the original validator's first failure.

| Artifact under BASE | Bytes | SHA256 |
|---|---:|---|
| `EXTERNAL1443-OBSERVATIONS.json` | 1041251 | `7ca198df66942bcae08b21d3fe3fc83549c1dafdaecbc74dd4ac600bffaaaf9a` |
| `EXTERNAL1443-DIAGNOSIS.json` | 1043375 | `90a0f0f1f374de0bc8dfb0b52299c02642315c662b964be2855abdb352e9a1cf` |
| `EXTERNAL-PACKAGE2898-OBSERVATIONS.json` | 2047279 | `ce27b79c6ea469d429b8257da6aa850370961be2aa66a231cf27c38b4140d24d` |
| `EXTERNAL-PACKAGE2898-SUMMARY.json` | 1158 | `03e2a509a2866b21125ae9db21291f1ca2d608da3b8137e290e1961d48b2be38` |

No declaration/validator/source edit, device normalization, external rebind, archive/restore/delete, production prefix/FULL, PG/provider, Q, B2+, or Git write command was performed. No expensive full R4/original8 suite or full-spill producer was rerun.

## Useful bounded results

The source manifest was independently re-expanded, including added/deleted paths, and then compared with the original `b1_source_identity`: **750 files**, aggregate **`b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`**. Current regression/lifetime/glue pins match the assigned 27337/33042/25693-byte versions. Source identity remains unchanged after bounded work.

Frozen689 is exact against the original691 manifest with only canonical.rs/lib.rs excluded. Their original-baseline diffs contain inserts only, **302/5 lines**. All three named functions retain their independently pinned original bytes: run_prior 1550 / `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568`; run_a4 1569 / `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`; _request_bytes_equal 713 / `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b`.

The import-closure child actually exited 0 with **46 repo modules**. Existing Python135 closure, cache125/index1643/tool byte pins were checked, and original Python provenance/full-entry identity was produced before the external failure. These partial results do not constitute accepted combined source/external finalization. `CURRENT-SOURCE.json`, `FROZEN-AND-FUNCTIONS.json`, `IMPORT-CLOSURE.json`, `PYTHON-IDENTITY.json` retain the actual results.

Current-source W2/W3 finite regressions were run anew; historical aggregates/results were not rebased. W2 has 40 seams and five real Python-group controls, including retained historical failure semantics. W3 diagnostic has six parser cases and 11 receipt negatives; full-entry has original F01–F23 plus F24–F26 diagnostic transport cases, 16 child cases, status FOCUSED_ONLY. These are not production prefix/FULL or resource acceptance.

Current I1 correction delivery and six applicable latest finite records/results were byte-verified and associated in `CURRENT-CONTROL-BINDINGS.json`; private reader/controls remain `f9c2250364d079c7de5186a521b08b7c44178f73f1463f454a5cdb8b2fed4fa7` / `d2f7b68f47a748d55b4016c43563b7419dc8cef4a8ed295f8a0e5b450a1499c9`, mode0600. Missing actual supplemental timing is still UNKNOWN. The old full-spill measurement is not a current-source full-spill/resource result. Independent successful-operation AST comparison confirms the three corrected helpers preserve successful operations; unchanged other regression functions were checked byte-for-byte. Changed fd failure paths retain the current I1 fault controls. See `SUCCESS-APPLICABILITY-INDEPENDENT.json` and preserved I1 applicability; no expensive producer repetition was justified.

`ARCHIVED-TARGET-REFS.json` checks the eight precisely named archived candidate/checks targets against current source rows, external1443 paths, all package records and original catalog read paths: **zero references**, all eight expanded targets absent. It does not infer ignored-file absence from a text search or qualify external metadata.

## Actual named-function R4

A new script was explicitly instantiated from `static-api-03/templates/R4-REBIND-v3.py.in`; `R4-EXACT-INSTANTIATION.patch` records every change. Its input is **bounded R4 authorization**, explicitly `root_final_candidate_release=false`, `source_finalization_accepted=false`, `external_qualified=false`. It cannot be used as a candidate/runtime release.

The original isolated-globals bootstrap and complete `-I -S -B -c` vector were actually used. `R4-REBIND-LAUNCH.json` records full code/argv/cwd/clean env/script+input pins; `r4-named-01-intent.json` matches it exactly. Child **exit0**, no stderr, 0.205447125 s. The unchanged predicate ID is `original_prior_A4_exact_function_bytes`, **check_count1**: whole run_prior exact, unique approved A4 statement inverse and whole-function equality, duplicate/already-normalized/altered forms rejected. _request_bytes_equal remains a separate three-function check; no glue-inverse claim is attached to R4.

Receipt: `R4-REBIND-RECEIPT.json`, **1016 B / `d7ce537be6eed8ef03a4c4b80c77e988c4a196826775c86539c10f5498ccf03c`**. It explicitly sets external qualification, source-finalization acceptance, B1 release, M1 completion and full-memory pass to false. The child was synchronously waited by subprocess.run; no independent native group-cleanup qualification is claimed for this no-descendant check.

## Commands, exits and preserved failures

All cwd values are ROOT. Every expanded child argv/actual_argv, environment, command source pin, stdout/stderr pin and actual exit/duration is in `BASE/<name>-intent.json` / `<name>-terminal.json`. `ENVIRONMENT.json` is the explicit I1 E1 environment plus `GIT_OPTIONAL_LOCKS=0`; no PG* or provider key. Recorder form: `PY -I -B BASE/run.py <name> <actual-child-argv...>`.

| Name | Actual child after interpreter flags, or exact vector reference | Exit |
|---|---|---:|
| inputs-01 | `PY -I -B BASE/verify-inputs.py` | **1**, original external metadata rejection |
| external-diagnosis-01 | `PY -I -B BASE/diagnose-external.py` | 0, observation only |
| w2-current-01 | `PY -I -B v25/tests/test_b1_joint_repair_controls.py --mode seams --evidence-dir BASE/w2-current-01-evidence` | 0 |
| w3-diag-current-01 | `PY -I -B v25/tests/test_b1_diagnostic_controls.py --evidence-dir BASE/w3-diag-current-01-evidence` | 0 |
| w3-full-current-01 | `PY -I -B v25/tests/test_b1_full_entry.py --python-closure ROOT/prompt-exports/v25-m1-recovery-full-entry-20261112-01/PROPOSED-PYTHON-CLOSURE.json --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da --evidence-dir BASE/w3-full-current-01-evidence` | 0 |
| prepare-bounded-01 | `PY -I -B BASE/prepare-bounded.py` | 0 |
| r4-named-01 | Complete `R4-REBIND-LAUNCH.json.argv`, SHA `dd3e3458f43299d3816ff7d356ce0f0a2929be469c793ae82674dc3fc3e20d1d` | 0 |
| finish-bounded-01 | `PY -I -B BASE/finish-bounded.py` | 0 |
| verify-bounded-01 | `PY -I -B BASE/verify-bounded-delivery.py` | **1**, raw index byte assertion |
| verify-bounded-02 | `PY -I -B BASE/verify-bounded-delivery-02.py` | 0, verifies BLOCKED delivery only |

First verifier and its failure are retained unchanged. Raw index changed from 200701 B / `46aee040565d0aa189cca2972efbc89934cfb46300f47f0d038353701c9c245d` to 200807 B / `00c8bccdd36039513613474a7224d042c9bab2395c433ec5d24189f6b4a29f80`; no cause is attributed. The second verifier directly checks empty `diff --cached --raw`, original HEAD tree `52b7227f1ef05466cc12e91ce99c6ad73da0c968`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, branch v25/m0-baseline, and all four pre-existing tracked-document bytes. No raw-index byte equality is claimed. `VERIFY-02-EXACT-DELTA.patch` records this checker correction.

Final bounded verification: `BOUNDED-VERIFICATION.json`, **12284 B / `bb7e604cc02468cb1ba247e27f18b4b13052f08a0c308996ed04dbfb3f04702e`**. A successful verification of the BLOCKED delivery is not a successful original external validator or DP2 acceptance.

## Frozen inputs, withheld lanes and resume decision

Before protecting them, the coordinator was notified that the plan, I1 Major receipt, code-review reconciliation and original authority documents enter the additional protected readset. `PROTECTED-AUTHORITY.json` lists exact nine document pins. The existing 750-source manifest was not edited. The coordinator plan and four pre-existing tracked edits remain unchanged; this new receipt is independent progress, outside that protected source set. Existing old package/failure artifacts were not overwritten.

Prefix/full1/full2 package construction was **withheld** following the explicit coordinator instruction after the external failure. `LANE-STATE.json` names three absent proposed paths, preserved original predicate recipe pins and current supplemental reader/control pins. No new success reader or success-schema closure is claimed; the old failure-only checker has not been relabeled. Preflight/freeze/upstream/root release and F_launch remain null/NOT_STARTED; no UNBOUND slot is accepted as pass. The three complete original recipes are copied byte-identically as `PRESERVED-*.json`.

`RESERVE-STATE.json` preserves historical 158695957-byte deterministic payload measurements, current small metadata measurements, one-inode hardlink lifecycle accounting and original guards. **Per-lane R_unmaterialized remains UNKNOWN**: no defensible full metadata/mandatory-input bound was completed after package preparation was stopped. No guessed 64KiB allowance, double payload, extra 6GiB deduction or launch-space claim is made. Already materialized controls are reflected in static free space; F_launch must be the actual later lane value. This unknown independently prevents launch.

Minimum explicit contract decision, detailed in `MINIMUM-RESUME-CONTRACT.json`: **to use the currently observed external identities, authorize a separately named, newly pinned external declaration as an amendment to the fixed approved declaration contract**. Preserve the old declaration/failures, original schema/transition chain/previous metadata, exact sets/bytes and every non-device field. Independently verify the new complete1443+2898 observation domain, then actually pass the original validator using the explicitly approved new binding. No validator normalization/source edit is required or proposed by this receipt; the declaration/path/size/SHA authorization itself must be explicit. This amendment is not implemented or granted here.

After that decision and successful original validation, complete affected static bindings, success readers/schemas and defensible per-lane reserve; construct fresh acyclic packages; then satisfy actual lane preflight/freeze/upstream/release and sequential independent runtime audits. I3 remains locked until DP2 is actually accepted. If the unchanged original declaration instead becomes exactly valid under independent observation, it must actually pass the original validator; no OS/device manipulation is proposed.

Final private file index and delivery are `I2-FILE-INDEX.json` and `I2-BLOCKED-DELIVERY.json`; they pin this receipt and all finite attempts without self-reference. **Recommend DP2 BLOCKED, not accepted.**
