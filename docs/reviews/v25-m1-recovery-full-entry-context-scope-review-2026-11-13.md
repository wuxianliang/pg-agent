# v25 M1 FULL entry context — fresh scoped source review

**Disposition: no material source finding in the admitted current payload domain. SOURCE REVIEW ONLY; qualification remains UNRUN. B1 UNVERIFIED / M1 INCOMPLETE.** This report grants no runtime, full, PG, next-stage or release acceptance.

## Scope, authority and pins

Reviewed only the changes to `v25/harness/m1_b1_outer.py` and `v25/tests/test_b1_full_entry.py`, against the delivered exact before-copies. The supplied correction report and delivery manifest are the authority for this candidate; Git diff is not the baseline for these files. No Git command was run. RepoPrompt reports the bound worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`, branch `v25/m0-baseline`. HEAD `324ca7396b7f72ce5de8555766162bed618a630f` and zero staged entries are coordinator-supplied context, not newly measured Git facts in this review.

Start and end reads match the following pins:

| Material | Bytes | SHA256 at start and end |
| --- | ---: | --- |
| Correction report `v25-m1-recovery-full-entry-context-correction-2026-11-13.md` | 9539 | `6804f9e06e674db2fcf59d7147e9723099c87ccb6d2226622e56a0b35f37424e` |
| Author `DELIVERY-MANIFEST.json` | 23016 | `34a739f5a15ae56b4a8d1f9d81ad2979c5872f2fa834ee6c4baf6e14dbc47da4` |
| `m1_b1_outer.py` | 53696 | `d1ab0b106e5d310152ea9b7032af3834f612a3e49217fcb6c466e057d7098823` |
| `test_b1_full_entry.py` | 13736 | `caee1fec159ca6d378d074e68a4f7148041e4fc36c0abbd056fc009745a92b03` |
| `BEFORE-outer.py` | 52025 | `6adea8e1def3bf110c02c10a7ccc15b4a0ef891c387e9197cf60f9f1e2f5f0ed` |
| `BEFORE-test.py` | 10821 | `363e0e6dffaad8d022227d37a1052430abb9b02fc34efe1ac154cd093a1a109b` |
| `EXACT-DIFF-v2.patch` | 12646 | `26a852027fffb8d1d5025535194e5f55a76710c27be3aacf283ff35c593d112f` |
| `STATIC-COMPOSITION-v2.json` | 12002 | `6a2b209c2a60416b79fe69a37020ce7a4b3cd41106ddf57557e5614148b85254` |
| `FINAL-CONTROL-CONTRACT.json` | 1535 | `e8620e53b51b521f7cff79b5d368230ad1b86eace261299ba8fa08143d93e6d1` |

All 743 supplied source-member size/SHA rows were independently re-read at start and end; canonical row aggregate is `004f946b0fd882e64482050f6e6d030e6718dc99554cbc2f65aabb6ec1e5996f`. Comparison to `SOURCE-BEFORE.json` identifies exactly the two authorized changed members, from baseline aggregate `656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa`. This is verification of the supplied membership, not a fresh Git inventory. Independently reconstructed unified diff bytes equal the pinned patch exactly.

All author-manifest members and `CURRENT-PINS.json` protected records match their delivered size/SHA pins. The protected coordination log still has its author-before/after pin `c5abf208ef07daf8c1486be3bebd4ad5ae143a197fc4f75fcb83d1758883cc8a`; its missing later source-ready section is intentional coordinator context, not drift. No protected artifact was edited or chmodded.

## Findings and contract assessment

**Material findings: none (no P0/P1/P2 source issue identified within this scope).** The following informational limits are explicit parts of that conclusion.

**I1 — Informational: suffix binding requires the admitted complete program/vector.** `m1_b1_outer.py:323–324`, `m1_b1_outer.py:383–406`, `m1_b1_outer.py:418–431`; controls at `test_b1_full_entry.py:164–171`. After the stable file read, size and SHA checks, the actual native `sys.orig_argv` code must end with the fixed newline/comment boundary plus the exact raw on-disk payload. Editing that final body, truncating it, or appending bytes after it fails the predicate when the original validator is reached. F22 changes the marker-write body while leaving file pins intact; F23 appends a syntactically valid comment. Both target `b1_full_payload_body` before project import or marker creation.

This predicate is deliberately not equality of the whole program. Inserting executable source before the final boundary, duplicating a payload earlier and retaining the correct final suffix, or changing the bootstrap itself is not excluded by `endswith`. Such source can run before the validator, or bypass it. The source composer deterministically emits one qualification prefix and one unchanged suffix; the admission envelope must bind that complete generated code, interpreter/flags, all positional qualification fields and payload tail. There is no self-authentication of an arbitrary replacement `-c` program here. This is a proof limit, not a material regression for the current coordinator-bound source/vector contract. Old code/vector receipts cannot qualify the new payload-specific argv. F02 binds the complete generated code element and existing worker-tail plumbing; it is not an independent execution-time attestation of every argv element.

**I2 — Informational: runtime coverage remains pending.** `test_b1_full_entry.py:101–125`, `test_b1_full_entry.py:181–206`, `test_b1_full_entry.py:219–226`. The proposed assertions are meaningful, but neither their success nor a recovered depth boundary is established by compilation. No changed-candidate payload or control ran in this review.

### Qualification and native handoff

At `m1_b1_outer.py:310–378`, the original ordered keys, root and containment, pre-import project-module prohibition, stable regular-file read, payload size/SHA, layer, closure size/pin/schema/content, approved interpreter, environment keys/values/PATH/private HOME/XDG, startup layout and origin checks remain. `FULL_SUPPORT` is byte-identical to the before-copy; it retains the existing installed-closure enumeration and comparison rather than relaxing the approved 135-file closure. No live installed-file measurement was performed by this review.

The pre-site branch still requires `-I -S -B`, validates closure/startup inputs before enabling site, and execves the same composed code with `-I -B` and only the site-stage value changed. The site branch rechecks the file/body/closure and calls unchanged runtime identity before inserting ROOT or handing off payload argv. The process observation schema and two-stage process identity checks are retained. Same-PID/site acceptance is planned runtime evidence, not a result of this source review. Existing unchanged limitations of startup/closure checks are not expanded into claims of universal import security.

The generated native module defines `_b1_full_prepare`, calls it through `globals().update`, deletes its name, and then reaches the unchanged payload suffix (`m1_b1_outer.py:380–406`). Both the nested `full_entry` and preparation function return before payload execution. Independent AST inspection of all saved compositions finds no `exec`/`eval` call in the preparation tree. This supports removal of the persistent FULL handoff eval frame; closure cells do not retain an active preparation frame. It does not assert a single frame inside every later project function or downstream script-owned exec. The existing R4 shim's downstream exec remains outside this corrected handoff.

### Metadata and persistent references

`m1_b1_outer.py:367–368` returns validated `__file__`, `__name__='__main__'`, `__package__=None`, and exact `ast.get_docstring(clean=False)` metadata. The original payload docstring bytes stay in the suffix; explicitly restoring `__doc__` handles the fact that the docstring expression is no longer the native module's first statement. `sys.argv` remains `[validated_payload, *tail]`. The temporary helper is deleted before the payload. Native builtins remain available. This preserves the specified metadata and current argparse use; it does not claim identical code-object filenames, traceback line numbers, or arbitrary script introspection behavior after prefixing.

The indented, unchanged support code now closes over preparation locals. Fresh compile-only code-object inspection confirms `find_spec` captures `BASE, Path, all, approved, importlib, need, root, str`; `deny_business` captures `ValueError, finder`; and `need` captures `ValueError`. Their candidate code-object names contain only the expected attribute accesses, with these dependencies supplied by cells. In particular, the captured `all`, `str`, and `ValueError` come from the explicit builtins import, so payload assignments cannot redirect the persistent hook through module globals. The finder still uses the standard PathFinder/loader, the same approved/root/base origin rules, `_b1_full_pins`, and importing flag.

At `m1_b1_outer.py:271–303` and `m1_b1_outer.py:409–415`, later unchanged `full_python_identity` creates its own support namespace and finds an existing finder by the same approved pin tuple. Its importing flag is toggled on that same object, which the audit closure retains; it does not require preparation names to remain in payload globals. That reuse is supported by source inspection, not exercised here. F08/F09 exercise imports after shadowing support names, but do not themselves execute an unmocked later `full_python_identity` reuse path.

### Source admission and known compatibility

`m1_b1_outer.py:390–406` detects source encoding before composition, admits strict UTF-8 without BOM, rejects future imports, parses the unmodified payload, inserts only doc metadata into the prefix, and compile-checks the combined source with `dont_inherit=True`. Unsupported syntax/encoding/future directives fail construction; none is relocated or rewritten. The final UTF-8 suffix preserves raw bytes, including existing newline spelling. Unknown/malformed encoding declarations can be reported through the syntax-error path; fail-closed behavior does not imply one universal rejection reason for every encoding error.

I independently reconstructed the prefix from AST literal reads and ordinary string construction, without calling the project composer or evaluating project definitions. For all 11 inputs, reconstructed bytes exactly equal the current saved `COMPOSED-v2-*` artifact, input size/SHA matches, exact doc metadata matches, and compilation succeeds: formal worker; formal outer; approved preflight; historical entry controller; R4 dependency shim; its indirect worker; current full-entry test; measured depth source; the two historical qualified positive payloads; and proposed F08/F09 source. The historical controller's embedded assertions/pins remain stale. Syntax compatibility does not make that controller a valid new qualification envelope.

The new independent compile-only checks used host CPython 3.14.6 (`/opt/homebrew/opt/python@3.14/bin/python3.14`), not the admitted 3.12.11 runtime. They supplement the pinned author static evidence and source analysis; they establish no 3.12 runtime, import, frame-depth or recursion result. Compatibility conclusions are restricted to these admitted inputs, not general arbitrary scripts.

### Preserved controls and meaningful added coverage

Before/after AST source-segment comparison independently confirms byte identity for `ENTRY_BOOTSTRAP`, `entry_argv`, `FULL_PYTHON`, `FULL_SUPPORT`, `full_python_identity`, and the entire `worker_entry_argv`, including its default branch. Only its existing FULL call receives the newly composed source. Original R1 behavior is not reimplemented or widened.

The original ordered 21 IDs and all original rejection-reason mappings match the before-copy. The declared result is 23 facts: seven plumbing facts and 16 child cases, comprising two positives and 14 negatives. Original 14 children remain, plus F22/F23. F21 now writes the complete composed program to the rejected script entry, preserving its actual-entry-position meaning. There is no changed acceptance count hidden behind the old IDS tuple.

F08/F09 count active frames at native module top level before further project calls, check exact module/doc/argv metadata and helper removal, shadow `BASE/Path/importlib/need/all/str/ValueError` before further project imports, and require six persistent shadow values to remain None afterward. Path is deliberately rebound by its later ordinary import; the preceding project import exercises finder isolation while it is shadowed. Both positives require exact array/object observations at depths 9995…10000: accepted through 9997, then `python_decode/RecursionError`. That is 12 reader observations per positive, 24 total, using unchanged `semantic_view`, not a replacement evaluator or relaxed profile. Runtime timing/resource suitability remains UNRUN.

Negative cases retain exit 2, exact reason, no marker and no parsed `minimal-payload` event, plus original terminal/cleanup checks. Parsing every stdout record is appropriate because bootstrap `orig_argv` now legitimately includes the payload source containing the event label; a raw substring search would confuse an echo with a payload event. Malformed JSON or a real matching event still fails. These finite negative claims are not proof against arbitrary malicious payloads or arbitrary replacement bootstraps. No business command or provider/PG action was admitted by this review.

## Evidence and proof limits

Review-owned private evidence is under `prompt-exports/v25-m1-recovery-full-entry-context-review-20261113-01/`: `START-PINS.json`, `START-SOURCE.json`, `STATIC-REVIEW.json`, `END-PINS.json`, `END-SOURCE.json`, and `REVIEW-DELIVERY.json`. New private root is 0700; files are 0600 and created with O_EXCL. The end source and protected-artifact reads match the start pins; no drift was observed.

Only stdlib hash/read/AST/string-construction/compile/code-object-metadata operations ran. No project module, composer function, composed payload, test, probe, control, freeze, Cargo, PG, provider, archive or Git operation ran. Original probe/disassembly research was not rerun. No source fix, old-evidence edit or coordination-log append occurred.

The measured historical evidence remains exactly bounded: A accepted 9995–9997 and rejected 9998–10000; B/C rejected all tested 9995–10000, with exact cutoff unmeasured; the original full's failing shape/depth remains uncaptured. This review does not convert those facts into changed-candidate results. The original failed 266-command prefix cannot be joined to a future suffix; original 284-command/full counts, budgets and early/late obligations remain strict. Current entry 21+2 and exact R4 eight/68 requalification, a fresh coordinator-bound complete vector/envelope, and any later full admission are separate pending work. **B1 UNVERIFIED / M1 INCOMPLETE.**
