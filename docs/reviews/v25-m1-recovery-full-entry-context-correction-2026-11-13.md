# FULL entry context correction — source-only candidate

**SOURCE_READY / HOLD for fresh scoped source review.** Implementation is limited to `v25/harness/m1_b1_outer.py` and `v25/tests/test_b1_full_entry.py`. Only static syntax/compile/composition checks ran. No payload, control, test, freeze, runtime qualification, full, PG, Cargo, provider, archive or Git operation ran. B1 UNVERIFIED / M1 INCOMPLETE.

## Change and binding

FULL `full_entry_argv` now obtains a payload-specific native `-c` source from `full_entry_source(raw)`. That source defines a temporary preparation function, runs the original FULL qualifications inside it, restores payload module metadata, deletes the helper, then reaches the **unchanged payload bytes as the final native-module suffix**. The preparation function returns before the suffix; there is no `exec(compile(payload))` handoff, extra evaluator, child or replay. The intended one-active-module-frame behavior is encoded in the new positive controls; it has not been executed on this candidate.

The original strict positional keys/order, root/regular stable file read/size/SHA/layer, allowed environment and values, approvedvenv, closure/startup/origin qualification and two same-PID pre-site/site execve stages remain. After validating the stable on-disk payload and its supplied SHA, the actual `sys.orig_argv` code bytes must end with the fixed boundary plus that **exact raw payload**. A changed embedded body or extra trailing source fails `b1_full_payload_body` before project imports. File pinning alone is not treated as embedded-body validation. No identity output schema was expanded.

`FULL_SUPPORT` remains byte-identical. Its source is indented into the temporary preparation function, so its imports, constants and functions are locals captured by the persistent finder/hook. Payload source is not indented, relocated, unparsed or rewritten. `ENTRY_BOOTSTRAP`, `entry_argv`, FULL_PYTHON, `full_python_identity`, and the `worker_entry_argv` source/default branch remain byte-identical to before-copies. The FULL branch obtains the newly composed vector through its existing call.

## Metadata, globals and persistent references

The payload's exact Python module docstring is read from its unmodified AST with `ast.get_docstring(clean=False)` solely as metadata; no AST transformation or future-import hoisting occurs. The preparation return sets __doc__, validated __file__, __name__='__main__', __package__=None; it also retains the existing validated sys.argv handoff. This preserves worker/outer argparse descriptions that use __doc__, even though the payload docstring expression is no longer the native module's first statement. Native builtins remain available; the temporary helper name is removed before payload execution.

Sharing the native module would otherwise let payload bindings such as BASE, Path, importlib or need alter a live finder that resolves support globals. The temporary lexical scope avoids that coupling. It also captures the persistent hooks' builtin dependencies `all`, `str`, `ValueError`, so payload assignments to those names cannot replace the hooks' globals. Compiler-only closure inspection records:

- `find_spec`: BASE, Path, all, approved, importlib, need, root, str are free variables; no LOAD_GLOBAL.
- `deny_business`: ValueError and finder are free variables; no LOAD_GLOBAL.
- `need`: ValueError is a free variable; no LOAD_GLOBAL.

The finder retains its original approved-file/root restrictions, `_b1_full_pins` identity, standard loader behavior and importing flag. Its audit hook retains the same finder object through a closure. Later `full_python_identity` calls can locate/reuse the existing finder by its unchanged pins and toggle that same importing flag; they do not require preparation names in payload globals. Closure cells retain values without retaining an active preparation eval frame. Before-return-only qualification helpers still use ordinary builtins where appropriate. These are static compiler/source findings, not a runtime import-origin acceptance claim.

F08/F09 deliberately replace BASE/Path/importlib/need/all/str/ValueError in the payload module before further project imports. They then check metadata, argv, absence of the bootstrap helper, one active frame and the unchanged semantic_view array/object9995…10000 boundary. These controls are **UNRUN** here.

## Static composition and compatibility

`STATIC-CHECK-v3.py` exited0. It executes only extracted exception/require and source-composer definitions/constant expressions; neither complete formal module nor any composed payload is executed. It compiles source objects, inspects AST/bytecode/free-variable layouts and saves generated source text for review. Current evidence is `STATIC-COMPOSITION-v2.json` SHA `6a2b209c2a60416b79fe69a37020ce7a4b3cd41106ddf57557e5614148b85254`. Earlier static versions and a pre-execution helper-variable correction are retained as preparation history; current readiness refers to v2 evidence and v3 checker only.

Eleven compatibility inputs compile with byte-identical UTF-8 suffixes and matching exact docstring metadata: formal worker and outer; approved runtime03 preflight; historical full-entry controller; R4 FULL dependency shim; its indirect worker; the indirect entry test; measured depth payload; the two old positive qualified payloads; and the newly constructed F08/F09 source. Each has input size/SHA and generated source pins in the current static artifact. The historical controller's assertions still bind old test pins and would require a newly reviewed qualification envelope; syntax compatibility does not make those old assertions current. The R4 shim's existing downstream exec is unchanged and is not the FULL entry handoff corrected here.

Construction rejects future imports, non-UTF-8 encoding declarations/BOM and invalid syntax without moving directives or rewriting bytes. Static examples record reasons b1_full_payload_future / b1_full_payload_encoding / b1_full_payload_syntax. Both proposed embedded-body negatives remain syntactically valid but fail the exact suffix predicate in static construction checks. No actual negative child or runtime validator ran. This supports the admitted scripts only, not an arbitrary packaging facility.

## Exact control scope and pending qualification

The original IDS tuple of21 names and all original rejection reasons remain unchanged. Additions are separately named `F22-embedded-body-mismatch` and `F23-embedded-suffix-extension`; both expect b1_full_payload_body. `FINAL-CONTROL-CONTRACT.json` declares the complete ordered23-ID set. Planned facts:7 plumbing +16 original/additional child cases; children comprise2 positives and14 negatives. The original14 child cases are retained, with2 new negatives. F08/F09 would emit24 reader rows total across both positives. No child has run on this candidate.

F02 binds the newly generated payload-specific code. F21 writes that complete composed code as the rejected script entry. Negative controls retain their exact exit/reason/no-marker/no-payload-event claims; absence is now checked using parsed event records, because bootstrap orig_argv legitimately echoes the embedded payload source text. Raw substring absence would misclassify that code echo as a payload event. Full positive metadata/process/environment checks remain alongside the new frame/doc/argv/oracle checks.

A fresh review must precede actual qualification of all original21 plus these2 additions, with original R1 defaults and exact R4eight/68 checks preserved for the changed candidate. Existing entry/R4 receipts remain immutable historical evidence and cannot qualify this new code/source/vector pin. No full or next execution has been scheduled. The original284 commands and all original full obligations/counts/budgets/early-late checks remain strict; no266-command partial join is permitted. The earlier measured B/C cutoff remains unknown and the original full's exact failing shape/depth/acceptance remain uncaptured.

## Candidate pins and preserved scope

Bound worktree/branch/HEAD remain the previously admitted v25/m0-baseline /324ca7396b7f72ce5de8555766162bed618a630f. Source membership remains743 with exactly the two authorized paths changed. Local candidate source aggregate (not root acceptance): `004f946b0fd882e64482050f6e6d030e6718dc99554cbc2f65aabb6ec1e5996f`, from baseline656e59b95e595c6a6d6c76e4d93ccdb53f235890355d0f165d92fd0b121969fa.

- m1_b1_outer.py:53696 bytes / SHA d1ab0b106e5d310152ea9b7032af3834f612a3e49217fcb6c466e057d7098823.
- test_b1_full_entry.py:13736 bytes / SHA caee1fec159ca6d378d074e68a4f7148041e4fc36c0abbd056fc009745a92b03.
- Current exact diff: EXACT-DIFF-v2.patch,12646 bytes / SHA26a852027fffb8d1d5025535194e5f55a76710c27be3aacf283ff35c593d112f.

Before/after source copies, SOURCE-BEFORE/AFTER, CURRENT-PINS, current static proof, compiled-source text, control contract and original static tool receipts are in the new private root `prompt-exports/v25-m1-recovery-full-entry-context-20261113-01/`. Protected coordination/profile/old-full/probe01/probe02/static-package pins match their before records. Source set comparison proves no other tracked candidate-source payload changed. No profile/oracle/vector/evaluator/identity-schema edit, low-level counter adjustment, recursion setting change or old-evidence rewrite/chmod occurred. Private artifacts are0700/0600/O_EXCL. **SOURCE_READY / HOLD. Fresh root source review and independent new joint pin remain pending.**
