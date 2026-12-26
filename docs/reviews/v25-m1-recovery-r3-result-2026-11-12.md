# v25 recovery R3 source handoff — 2026-11-12

**SOURCE_READY / HOLD AT JOINT SOURCE BARRIER. Controls UNRUN; R3 NOT RELEASED; B1 UNVERIFIED; M1 INCOMPLETE; PG NONE.** This report delivers reviewable source and static analysis only. Root owns independent peer review, private preparation-error disposition, joint source pin, execution authorization and R3 release. No full-PASS or qualified-seal conclusion follows from this handoff.

## Authority and upstream

Frozen plan: `docs/plans/v25-m1-completion-recovery-2026-11-12.md`, SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`, §§3.3.3–3.3.5, 3.14, 3.17 D2/D3, 6.2–6.3; dynamic coordination log read, never edited. R2 is released for R3 only: source740 `97ae01e121d12c30b092d313b05d215dade8ac99705f15206a5e8468c8c13470`, freeze `0aad0085717f4bbc7dc0e5a4256dff0b31cfe771007039b63a21f30ccec878de`, report `docs/reviews/v25-m1-recovery-r2-permissions-typed-result-2026-11-12.md` SHA256 `0d0777b8b365c9bda41f9d82476448539bd9ca8fb591bfd928420eff272f9cb2`, manifest `d3729adf53c2933eb22f36351a90fad46a04d572db803582346da87307674eba`. Upstream audit results remain upstream facts, not R3 execution evidence.

The latest barrier instruction requires both implementation agents to stop source writes before root publishes a joint source pin. This R3 agent has stopped source writes. No test, source freeze, qualification capture or actual controls batch has run during sibling editing.

## Exact local review pins

These are per-file review pins, verified by a read-only stdlib SHA256 command using the approved interpreter; they are **not** a joint source aggregate, exact freeze/readset or typed-metadata qualification.

| Path | Bytes | SHA256 | R3 ownership |
|---|---:|---|---|
| `v25/harness/m1_b1_phase_facts.py` | 59569 | `310b131a2df8f2280b46126683df80fe1e0e706f06e1c0258e3997e13b864c2a` | changed |
| `v25/harness/m1_b1_suite.py` | 24677 | `a4af9ddafb23ddfcaefcd902932291081f2cb4471f5e31434906655a68fff0fe` | changed |
| `v25/tests/test_b1_recovery_seams.py` | 22905 | `fbfb646cf2fc676c160cea8fc528fd409ca413cd2288d3eb64aefcbcb0552c48` | new; UNRUN |
| `v25/harness/m1_b1_regression.py` | 3642 | `76997cc28daf366d8adaa35aa580a5bc4be0dd582e0278ea490687a56aa8fdcc` | byte unchanged |
| `v25/harness/m1_b1_resolutions.py` | 18042 | `5660e44304f7dc28d6e685c2fd8b8b670042b0f341c2759d9e0c6545b4118056` | byte unchanged |
| `v25/tests/test_b1_recovery_controls.py` | 50966 | `523007e6c70227e9f652e8b4e85ccee57c7eaecc5cce3e42cc5558c965453d15` | original R1/R2 exact62 unchanged, not rerun |
| `docs/reviews/v25-m1-recovery-r3-producer-map-2026-11-12.md` | 81910 | `2026186e592423c018f34887a0eb946c614aec7ef4e43107098f600122fe6bba` | new static map |

Source-before copies and `SOURCE-BEFORE.json` are retained under `prompt-exports/v25-m1-recovery-r3-20261112-01/`. The latter is622 bytes, SHA256 `1e0f3deed30d4f1117bebd6d227ebea27d735eaa0acbc1f1ae1a5df78da592d0`. This preparation record is not a replacement for root's eventual independent before/after exact readset and predecessor pins.

## Implementation and static preservation

`validate_compile_prefix()` uses the original qualification and real-tree `builder.assert_stable()` checks around the same `_command_files()` validator. It runs before `begin`, cases, native, prior and A4. It records only count/order digest/evidence references, bound internally to the same builder/PID/birth/candidate/root/Guardian. It performs no business evaluation and creates no phase session or seal. `begin()` requires its correspondence; the final gate requires completed original phases,284 commands, the same prefix and the same complete validator. No expensive compile was executed here.

The explicit-stack `_same_readset()` replaces deepcopy normalization with the exact existing successful-reader journal `stat.st_ctime_ns` exception. It adds no generalized ignore. Small boundary observations reference existing sampler evidence, batch/source/PID birth/time/domain; they create no sampler, monitor, subprocess, heap dump or large object copy. Full peaks remain unmeasured.

Stdlib AST parsing succeeded for the three candidate Python files without importing project modules. Static source-before/after function-byte comparison found these original bodies unchanged: suite `_run_case_phase`, `verify_assertion`, `load_matrix`, `run_cases`, `run_native`, `assess_complete`; regression `run_prior`, `run_a4`; resolutions `_regression_facts_uncached`, `command_facts`, `build_resolutions`, `verify_resolution`. Whole regression/resolutions/recovery-controls files remain at the pins above. Original case lexical release, comparators, ORDER matrix, business statement sequence, uncached evaluator body and seal ownership/schema are preserved. Static parsing and byte equality are not runtime verification.

The producer map enumerates exact23 compile labels, fixed outputs A2=10/A3=13/A4=32, tree roots A2=3/A3=9/A4=16, all27 detector routes and all229 responsibility source pointers/executor/checks. It maps exact fields, source functions, producer path expressions, write timing, schema/hash domains, normal mutations and rejection classes. Its readset handoff section defines the reviewer source/input/helper/producer/predecessor union; its source-derived path tables do not pretend that future outputs already exist.

## Obligation and control index

All rows below are **source-defined, UNRUN**. The test module exposes `run(part, evidence)` for predetermined independent small commands; no test driver/runtime/audit machinery has been constructed at this barrier. Expected counts are source-derived, not observed execution counts.

| Obligation | Test location / part | Planned controls | Remaining dynamic proof |
|---|---|---:|---|
| Early same-validator rejection before any business/evaluator/seal; original tree call; intent/final/dependency/terminal/raw/cleanup/admission; unique/order binding | `prefix_controls`, `part=prefix` | 25 total for this part | actual23 compile prefix, qualification and durable original command evidence in R5 |
| Prefix count/order/evidence-only receipt, no session/seal; same-batch row/evidence/PID-birth correspondence; final284 same-callable dispatch and283 rejection | same `prefix` part | included above | actual full284 validation, original phases/seals and final correspondence in each R5 batch |
| Exact comparison equivalence against retained original deepcopy reference; only allowed reader ctime accepted; prohibited stat/bytes/xattrs/ancestry/tree/membership/order/type changes rejected; inputs unchanged | `readset_controls`, `part=readset` | 51 | actual produced A3/A4 readset and allowed transition evidence in each R5 batch |
| Original outer/inner domain references; wrong batch/source/Guardian/PID/PGID/birth/domain/time rejection; absent worker explicitly unmeasured | `observation_controls`, `part=observations` | 14 | actual original sampler joins, worker/group/owned measurements and full resource qualification in R5 |
| Preserve R1/R2 exact62 | original controls file byte pin | 62 preserved, not rerun | eventual authorized regression execution, without relabeling this handoff |

Total new planned small controls:90. Prefix negatives include counters asserting zero `begin/cases/native/prior/a4/evaluator/consume` calls. The final284 dispatch test is deliberately synthetic and cannot prove a real full payload. Qualification mocks are limited to the small fixture's named seams and confer no real qualification.

## Open static seam and resource obligations

Root accepted the binding-loss finding at `m1_b1_pg.a4_detector_builder`: reconstruction with four arguments drops sibling's new fifth `external_binding`. Root assigned sibling exactly one constructor keyword pass-through plus a pure no-PG view test. This agent did not edit identity/build/outer/test_b1_contracts/PG. Joint source review must include sibling's final bytes and test disposition. No other unresolved static producer issue is declared closed by marking it U.

Current actual xattr/row-size measurements are pending the joint barrier. Original META-v3 Darwin ctypes semantics/bounds remain: xattr name list1MiB, individual value16MiB; metadata row1MiB. No `os.listxattr`, new metadata ceiling, truncation or generalized ignore was introduced. Legal metadata's hex/JSON representation may conditionally exceed the existing row bound; whether current inputs trigger that issue is U, not a demonstrated defect or a closed obligation. After the joint pin, assess real available inputs and exact paths/maxima; future produced full artifacts require R5 measurement. A demonstrated legal producer/writer/reader mismatch requires explicit synchronized resolution, never silent ceiling changes.

Full R5 obligations remain: two fresh real productions; actual compile prefix/tree/identity/qualification; A3 producer/reader mutations; A4 runtime/helper/driver tokens, retained-bootstrap versus removed normal runtime, actual SQL raw/semantic evidence, all27 detectors/all229 receipts; late original seals; exact final284 same-batch correspondence; metadata representability; resource/free-space qualification. No R3 small witness confers full PASS.

## Preserved preparation failure

The private root and source-before directories were created0700 with umask0077 before first mkdir; source copies and JSON were0600. However, RepoPrompt's edit operation created private `STATIC-MAP.py` as0644. Actual stat observed the0700 directory and0644 file. The file is5987 bytes, SHA256 `e802f54b8bb31d68c9804fa4d782965d9f2687bfae476de333722907f4f4e57a`; **UNRUN**. No retroactive chmod, deletion, repair, control execution or rerun followed. Preserve it for root disposition; this private tree is not qualified for controls. Public map appendices were derived separately from source AST/JSON without importing/executing project producers or that script.

## Barrier disposition

Source writes are stopped. Joint source aggregate, freeze, exact current/source/predecessor readsets, typed stat/xattrs and actual metadata maxima are **not created/UNRUN**. Focused runtime argv/cwd/exit/stderr SHA/PID/PGID/birth/reap/group/errors, stable runtime candidate, manifest and independent guarded read-only/no-spawn audit are likewise **UNRUN/not created**. There is no self-check audit or seal. The eventual fixed audit-output exclusion must include its directory root.

Root must first confirm both agents have stopped source writes and publish the joint source pin/review release. Any later authorized focused batch retains the original approved interpreter, explicit root/hash bootstrap, finite owner outside original guard, sanitized CFUID501 environment, private modes before creation,15s group/240s driver/1800s total limits,128MiB private/32MiB output/2GiB RSS and8GiB free floor. Independent small commands may be predetermined within those bounds; no full payload, coverage reduction, ceiling increase or automatic fix/rerun is authorized. First unexpected execution failure stops and preserves evidence. Runtime/audit machinery is intentionally deferred until after this barrier, as requested.
