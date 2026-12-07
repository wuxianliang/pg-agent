# V25 B3/F2 post-commit focused final review

日期：2026-12-08（UTC artifact timestamps 为 2026-12-07）

审查对象：已提交的 V25 B3/F2 修复链。implementation commit 为 `545b34f93611ac1d64520243a124f79abc19b8fb`（`545b34f`，`v25: separate runtime injection from validator scenario coverage`）。权威 addendum 为 `07cda4464762212c2a4f4e548a8c30b3343449e8`（`07cda44`）中的 `docs/plans/v25-b3-validator-scenario-addendum-2026-12-08.md`。本文是 post-commit provenance/final-review slice，不修改代码、artifact、计划或其他 review 的语义结论。

## 0. Verdict

**Verdict：accept。**

精确含义：

1. **B3：closed。** `545b34f` 按权威 addendum 诚实拆分 required runtime injection 与 required validator scenario；report schema、counts、contracts、retired/forbidden metadata、ordered one-shot consumption 与 gate aggregation 均满足要求。
2. **F2：closed。** M1–M4 implementation commit、addendum document commits、final run ids、artifact digests 与 superseded-history 边界均已区分正确；本文补记 post-commit fact：B3 implementation commit 是 `545b34f93611ac1d64520243a124f79abc19b8fb`。
3. pre-commit review `docs/reviews/v25-b3-semantics-repair-review-2026-12-08.md` 的 accept **可以转移到** `545b34f`； additionally, this post-commit review independently re-checked the committed source/artifacts rather than relying only on transfer。
4. 未发现新 blocker、major 或 minor；未发现残余假绿、production/V26/parity/shadow/daemon 越界。
5. **实现 Todo 可关闭。** 这不是 production approval；E4b 仍 **blocked**。

## 1. Scope and commit boundary

### 1.1 Effective comparison scope

`545b34f` 的直接 parent 是 interleaved V26 commit `5a61d0d3e670d4fb7c80fdb99a0b67e43691e4a4`；`07cda44..5a61d0d` 对 `v25/**`、`docs/designs/v25-*`、`docs/plans/v25-*`、`docs/reviews/v25-*` 无 diff。因此本 review 的有效 implementation diff 是 `5a61d0d..545b34f` 的 V25/docs 范围。所有 V26 committed/dirty/untracked 内容均被排除。

权威 addendum blob 在 `07cda44` 与 HEAD 相同：`d039d25054459cc351bf9ec1bf9b848cb0899ac4`，758 行；`07cda44..HEAD` 对该 addendum 无 diff。

### 1.2 Exact committed file set

`545b34f` 恰好包含 13 个路径：

1. 新增 `docs/reviews/v25-b3-semantics-repair-review-2026-12-08.md`；
2. pre-commit review §7.1 列出的 12 个 frozen-lane 文件：`docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`、三个 README、四个 E2 generated artifacts、`v25_process_build_vectors.rs`、`v25_process_conformance.rs`、`faults.rs`、`e2_vectors.json`。

没有额外路径；没有 `v26/**`、production seam、设计文档或计划文件变更。`git diff --check 5a61d0d..545b34f` exit 0。

本 review 对 13 个 committed paths 逐一比较 `git rev-parse 545b34f:<path>` 与当前 worktree `git hash-object <path>`：13/13 exact same。`545b34f` 后 V25 tracked worktree clean；并行 `.gitignore`/`uv.lock`/`v26/**` 脏文件不属于本验收。

### 1.3 Pre-commit accept transferability

可转移，理由如下：

- committed file set 与 pre-commit review 的 frozen file set 完全一致，只新增该 pre-commit review 本身；
- final E2 vector/manifest/receipt/coverage/fault-report 的 committed blob bytes/sha256 与 pre-commit review 独立重算表 exact一致；`0600` mode 是在 byte-matched worktree files 上重新测量的 filesystem metadata，不是 Git blob 内容（见 §5.2）；
- migration invariant、report invariant、contract projection、digest cross-check 在 committed bytes 上重新 PASS；
- committed source 通过 `fmt --check`、`clippy -D warnings`、68/68 tests；
- 直接阅读 committed `faults.rs`/runner/builder 未发现与 pre-commit review 所述语义不同的 late semantic drift。

透明性限制：pre-commit review 没有为三个 Rust source files 发布独立 sha256 manifest，因此本文不是仅靠“声称未变”来转移 verdict；上述结论依赖于 post-commit 对实际 committed source/artifacts 的重新审查。该限制不构成 semantic drift，也不阻塞 accept。

## 2. Post-commit verification actually performed

所有命令均从仓库根执行。完整 E2 conformance 会重写 final artifacts 并产生新的 run id；`build_vectors` 会重写 generated vector artifact（即使预期 byte-identical）。为避免破坏已冻结 final provenance，本 post-commit review 不再重跑它们；其 final exit-0 事实来自协调者 mandatory run 与 pre-commit review 记录。本文改为独立复算 committed artifact bytes/invariants，并重跑不改写 final artifacts 的静态/单元验证。

| check | result |
|---|---|
| `cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check` | exit 0 |
| `cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` | exit 0 |
| `cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked` | exit 0；68/68 passed；bin/doc test rows 0 failure |
| ephemeral migration invariant checker（committed vector vs `git show 5a61d0d:.../e2_vectors.json`） | PASS；见 §3.2 |
| ephemeral report invariant checker | PASS；见 §3.3–§3.5 |
| independent digest/mode/secret-marker checker | PASS；见 §5.2 |
| receipt/coverage embedded digest cross-check | PASS |
| provenance scan | stale tokens 只在 evidence §10 explicit superseded/intermediate historical section |
| E1/E3 trigger-path diff checklist | empty except documentation-only `v25/owner/README.md`；见 §5.4 |
| hard-boundary scan on modified Rust files | no network/db/provider/wasmtime/V24/V26 imports；no process-command spawn API usage；`provider` hits only negative contract/redaction text |
| commit-scope scan | no path outside allowed V25/docs review scope |

## 3. B3 disposition — closed

### 3.1 Controller closed-set semantics

Committed `v25/process/src/faults.rs` implements the authoritative split:

- `REQUIRED_RUNTIME_INJECTION_POINTS` exactly 14 points in the preserved original relative order: `artifact.verify`, `runtime.verify`, `spawn.before`, `spawn.exec_error_pipe`, `stdin.write`, `stdout.read`, `stderr.read`, `deadline.wait`, `child.exit`, `child.reap`, `process_group.kill`, `cleanup.verify`, `response.decode`, `response.classify`（`faults.rs:18-33`）。
- `REQUIRED_VALIDATOR_SCENARIO_POINTS` exactly 5 points in fixed order: `descriptor.load`, `descriptor.validate`, `artifact.resolve`, `frame.encode`, `descriptor.binding`（`faults.rs:36-42`）。
- `CLOSED_E2_FAULT_POINTS` is the 19-point union and does not contain `argv.build`/`env.build`（`faults.rs:47-67`）。
- `RETIRED_E2_STAGE_ALIASES` exactly names `argv.build`/`env.build` with replacement metadata（`faults.rs:125-136`）。
- `FORBIDDEN_LEGACY_PAIRS` exactly rejects `spawn.before/tamper_cwd` and `frame.encode/exceed_stdout` with replacement explanations（`faults.rs:149-164`）。
- `CLOSED_E2_FAULT_ACTIONS` has 31 actions, retains `exceed_stdout`, and adds `exceed_request`（`faults.rs:166-198`）。

Declaration validation enforces exact fault-object key closure, string `at/action`, object `args`, retired-alias rejection, unknown point/action rejection, forbidden-pair rejection, and exact `(at,action)` uniqueness while permitting distinct actions at the same point. Consumption is ordered, one-shot, class-checked, and fail-closed: runtime injection only on runtime points, validator scenario only on validator points, supplemental only on runtime points and never required-quality（`faults.rs:342-520`）。Unit coverage includes retired aliases, forbidden pairs, exact duplicate rejection, same-point distinct-action order, kind/class mismatch, supplemental non-required behavior, and bounded evidence recorders；process tests pass 68/68。

### 3.2 Vector migration invariants

Independent comparison of committed `v25/process/vectors/e2_vectors.json` against pre-migration baseline `5a61d0d:v25/process/vectors/e2_vectors.json`：

| invariant | verified value |
|---|---|
| vector count | 39 current / 39 baseline |
| vector id order/set | exactly preserved |
| declaration count | 50 current / 50 baseline |
| per-vector `expected`, `kind`, `harness`, `requirement_ids` | unchanged for all 39 |
| per-vector declaration cardinality | unchanged for all 39 |
| non-digest content diff ids | exactly `E2-ART-003`, `E2-ART-005`, `E2-ART-006`, `E2-WIRE-009`, `E2-WIRE-010` |
| embedded digest changed ids | exactly the same five ids |
| fault object exact keys | 50/50 exactly `action,args,at`; all `args={}` |
| exact `(at,action)` duplicate violations | 0 |

Exact migrated declaration counts：

- `descriptor.binding/tamper_argv` = 2；
- `descriptor.binding/tamper_env` = 2；
- `descriptor.binding/tamper_cwd` = 1；
- `descriptor.validate/leak_forbidden_env` = 1；
- `frame.encode/exceed_request` = 1；
- `stdout.read/exceed_stdout` = 2。

Retired/forbidden declarations are zero: no `argv.build`, no `env.build`, no `spawn.before/tamper_cwd`, no `frame.encode/exceed_stdout` in vector declarations.

### 3.3 Report schema and machine-readable counts

Committed `v25/process/conformance/e2_fault_injection_report.json` independently verifies as:

- `schema_version = v25-process-fault-report-v4`；
- `verdict = complete`；
- `consumption_mode = runtime_injection_exact_effect; validator_scenario_input_driven; supplemental_scenario_non_required; declarations_never_imply_coverage`；
- `declaration_use = install_and_validation_only; declarations never imply coverage`；
- no standalone/legacy `observed_runtime_effect_only` claim。

Required arrays exactly match §3.1. `retired_stage_aliases` exactly lists `argv.build`/`env.build`; `forbidden_legacy_pairs` exactly lists `spawn.before/tamper_cwd` and `frame.encode/exceed_stdout`.

Machine-count recomputation:

| metric | exact value |
|---|---:|
| vectors | 39 |
| declarations | 50 |
| consumed declarations | 50 |
| controller consumption rows | 50 |
| runtime-injection consuming rows | 20 |
| validator-scenario rows | 12 |
| validator-scenario consuming rows | 12 |
| supplemental rows | 20 |
| supplemental consuming rows | 18 |
| supplemental non-consuming rows | 2 |
| consuming rows total | 50 |
| flat rows total | 52 |
| runtime required covered | 14/14 |
| validator required covered | 5/5 |

Exactly two non-consuming supplemental rows exist and both are the approved additional-suite evidence rows:

1. `E2-CLASS-002 stderr.read/exceed_stderr`；
2. `E2-WIRE-005 response.decode/return_invalid`。

Both have `consumes_declaration=false` and no `sequence`. The 50 consuming rows join the 50 vector declarations one-to-one by `(vector_id,at,action)`; every `sequence` equals that vector's declaration-array order. No consumed-but-undeclared row, no duplicate consumption, no missing declaration.

### 3.4 Validator contracts are vector-specific and exact

`validator_scenario_contracts` has exactly 12 entries and 12 unique `(vector_id,at,action)` keys:

1. `E2-ART-003 descriptor.binding/tamper_argv`
2. `E2-ART-003 descriptor.binding/tamper_env`
3. `E2-ART-003 descriptor.binding/tamper_cwd`
4. `E2-ART-005 descriptor.validate/return_invalid`
5. `E2-ART-006 descriptor.validate/leak_forbidden_env`
6. `E2-ART-008 artifact.resolve/return_invalid`
7. `E2-ART-009 descriptor.load/corrupt_bytes`
8. `E2-ART-009 descriptor.validate/return_invalid`
9. `E2-WIRE-009 frame.encode/exceed_request`
10. `E2-WIRE-010 descriptor.validate/return_invalid`
11. `E2-WIRE-010 descriptor.binding/tamper_argv`
12. `E2-WIRE-010 descriptor.binding/tamper_env`

Each entry has non-empty exact `stage_boundary` and `predicate`. Every validator coverage row joins exactly one contract, and row `stage_boundary`/`predicate` equal the contract projection. For each of the five validator required rows, `contract_refs` and actual flat coverage keys are exactly equal in the committed artifact. `descriptor.binding` coverage includes all three migrated actions `tamper_argv`, `tamper_env`, `tamper_cwd`.

The runner validates the static contract table length/uniqueness/printability and validates every validator declaration against an exact contract before vector execution（`v25_process_conformance.rs:41-208`, `:760-815`）。Missing contracts fail as infrastructure/assertion errors rather than being silently downgraded.

### 3.5 Runtime/validator execution evidence is not the old false-green

The committed runner now implements the addendum's actual boundary model:

- `E2-ART-003` performs argv/env/cwd tampering, asserts exact descriptor-digest binding refusal, no spawn, and `external_io_count=0`, then consumes the three ordered `descriptor.binding/*` validator scenarios; artifact-path tamper remains only an undeclared additional assertion and is not misreported.
- `E2-ART-005/006` assert descriptor constructor/semantic-validation predicates before validator consumption.
- `E2-ART-008` asserts explicit executable-mode unsupported refusal before verify/spawn with io0.
- `E2-ART-009` separates strict-parse load failures from semantic validation failures and keeps valid digest-changing mutations as positive controls only.
- `E2-WIRE-009` asserts exact 1 MiB request-cap refusal at encode/constructor boundaries, explicitly not stdout semantics, then separately observes real stdout pipe over-cap instrumentation before consuming `stdout.read/exceed_stdout` as runtime injection.
- `E2-WIRE-010` separates descriptor-validation negatives from ordinary invoke-request assertions and adds real argv/env descriptor-binding mismatch assertions.
- `E2-CLASS-009` four natural-lifecycle declarations and `E2-CLASS-104` `child.exit/exit_code` are supplemental scenario rows, not required runtime coverage.
- Required runtime rows are backed by executor/runtime instrumentation or exact lifecycle effects: artifact/runtime verify hooks, `spawn.before` hooks, exec-error pipe proof, stdin/stdout/stderr pipe instrumentation, forced deadline/exit/reap/process-group/cleanup effects, and response decode/classify boundary mutation.

This closes the prior structural misclassification: parser/constructor/binding/resolution refusals are no longer called runtime injection, while true runtime instrumented effects are not diluted into validator coverage.

### 3.6 Report construction and gate completeness

`fault_report` treats flat arrays as canonical source, checks duplicate/retired/forbidden consumption, requires validator evidence+contract joins, compares consuming keys exactly to declaration keys, projects runtime/validator required rows by point, requires the three `descriptor.binding` migrated actions, and enforces the current-corpus regression counts fail-closed（`v25_process_conformance.rs:2314-2640`）。

The gate is honest because receipt verdict is `pass_green` exactly when `fail == 0`（`v25_process_conformance.rs:2841-2842`）; `coverage_verdict="complete"` only when `missing == 0 && fail == 0 && fault_complete`; `run()` returns success only when `fail == 0 && coverage_verdict == "complete"`; `main` exits 0 only on that exact success path and prints `E2 conformance verdict=pass_green coverage=complete`（`v25_process_conformance.rs:2961-3025`）。Thus the exit-0 path implies receipt `pass_green` through `fail == 0`, both required classes must be complete through `fault_complete`, and coverage/fault-report incompleteness cannot independently produce exit 0.

## 4. B3 conclusion

B3 is **closed**. The addendum §11 B3 conditions are satisfied on committed bytes:

- semantic split implemented;
- no false runtime-injection claim for validator/input scenarios;
- `frame.encode/exceed_request` corrected while `stdout.read/exceed_stdout` remains true stdout pipe/read-cap runtime injection;
- `argv.build`/`env.build` retired and forbidden legacy pairs rejected;
- all 39 vectors / 50 declarations preserved and consumed;
- E2 final artifacts are honestly green under v4 semantics;
- no supplemental scenario can satisfy a required row.

## 5. F2 disposition — closed

### 5.1 Commit provenance

Committed evidence correctly distinguishes:

- M1–M4 implementation commit：`55de3e40a83455cc75574a208962f3c1d8de770f`（`55de3e4`，`v25: bind settlement facts, propagate process metadata, enforce dispatch expiry`）；
- B3 addendum document commits：`0d125dfd1296686785a90c4a281d78c059fa0a22`（`0d125df`）and `07cda4464762212c2a4f4e548a8c30b3343449e8`（`07cda44`）；
- B3 implementation commit, now a post-commit fact：`545b34f93611ac1d64520243a124f79abc19b8fb`（`545b34f`）。

These are distinct roles. The evidence file's line 11/§9 limitation was intentionally written pre-commit and does not guess a self-referential hash; this review supplies the actual hash after the fact, so the provenance gap is closed without rewriting history.

### 5.2 Final E2 run and committed artifact digests

`v25/process/conformance/e2_receipt.json` has `run_id = E2-20261207T154815Z-local`, `verdict = pass_green`, counts exactly `total=39,pass=39,fail=0,missing=0,not_applicable=0`; coverage is `complete` with `covered=6,missing=0,not_applicable=0`.

Independent recomputation shows that committed blob bytes/sha256 match the final evidence table exactly. The `mode` column below is filesystem metadata measured on the byte-matched worktree files; Git commit objects do not preserve full Unix permission bits beyond the executable bit:

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/process/vectors/e2_vectors.json` | 17787 | `39970511ee99dbed4596f172197a978f68043c8936d861ef08fe174dcc5473db` | `0600` |
| `v25/process/conformance/e2_manifest.json` | 18285 | `88b734cd2523bee70b1cebf284801ee0bbbdc3fdb1c6675d2f5a531a4f2bd4e6` | `0600` |
| `v25/process/conformance/e2_receipt.json` | 7414 | `63c693d12aee8ea66f6686a9c8d2057c3e0eadd0bb9b2b22a5d0b9b77bde0314` | `0600` |
| `v25/process/conformance/e2_coverage.json` | 3572 | `d34d5de5448d87a6f33e92e407143ba47d4c2807d83fe72322115e6432fe6f87` | `0600` |
| `v25/process/conformance/e2_fault_injection_report.json` | 33174 | `f557b53a88d39968a5c7f049b9821b622d0618410293f3b02ac632a572477e1f` | `0600` |

Receipt embedded manifest/vector sha256 and coverage embedded manifest/receipt sha256 all match current committed bytes. These five files have no trailing LF/NUL and no common secret/provider markers.

### 5.3 E1/E3 committed provenance

E1/E3 current artifacts are byte-identical to their blobs in `55de3e4` for vectors, manifest, receipt, coverage, and owner fault report. Their receipts retain the correct final committed runs:

- E1 `E1-20261207T131146Z-local`, `pass_green`, 46/46 pass；
- E3 `E3-20261207T131151Z-local`, `pass_green`, 27/27 pass。

The final E1/E3 digests in evidence §5 also recompute exactly, including owner fault report `d8e166cb85537b1a939cb56032c44c5fe4b1383073e0186afb482789d83c158d`。

### 5.4 E1/E3 no-rerun rationale

The rationale is valid for this commit. `5a61d0d..545b34f` diffs are empty for:

- `v25/core/src`, `v25/core/vectors`, `v25/core/conformance`；
- `v25/process/src/profile.rs`, `frame.rs`, `descriptor.rs`, `artifact.rs`, `spawn_unix.rs`；
- `v25/process/fixtures/invoke_fixture.py`, `v25/process/src/fixture.rs`；
- `v25/owner/src`, `v25/owner/tests`, `v25/owner/vectors`, `v25/owner/conformance`。

The only `v25/owner/**` diff is documentation-only `v25/owner/README.md`; the only core change is documentation-only `v25/core/README.md`. Therefore neither E1 nor E3 replay/input/conformance semantics changed, and conditional no-rerun is an evaluated no-op rather than an unexamined skip.

### 5.5 Superseded provenance containment

Current provenance scan hits for `3274e48`, `uncommitted working tree`, and old intermediate run ids occur only in `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` lines 288-296, inside §10 explicit **SUPERSEDED intermediate evidence**. The current status/final artifact tables and the three READMEs do not use those stale tokens as current facts.

## 6. New findings

- New blockers: **0**。
- New majors: **0**。
- New minors: **0**。

Non-blocking observation, explicitly not a defect and not a required fix: the required `response.decode` runtime-injection branches could additionally assert `response_decode_error.is_some()` for even sharper local diagnostics. This does not reopen B3 because the injections are white-box runtime mutations applied immediately before strict decode, the fixture baseline is known-valid, positive vectors exercise successful decode in the same gate, and the current behavioral predicate is sufficient under the addendum. No implementation Todo should be created solely for this observation.

## 7. False-green and boundary assessment

No residual false-green was found in the reviewed slice:

- report completeness is derived from flat consumption/evidence rows plus declaration joins, not self-declared vector labels;
- validator rows cannot satisfy runtime rows because controller class checking is fail-closed;
- supplemental rows cannot satisfy required rows;
- non-consuming supplemental rows have no sequence and do not advance the controller cursor;
- exact `(at,action)` uniqueness and ordered one-shot consumption are enforced per vector;
- missing validator contracts/evidence, retired aliases, forbidden pairs, count drift, or unconsumed declarations make the report incomplete and the gate red.

No out-of-scope production or cross-version work was introduced:

- commit paths are restricted to the approved V25/docs review set;
- no V26 content is in the commit;
- modified Rust files contain no network/database/provider/wasmtime/V24/V26 dependency import and no process-command spawn API usage;
- broad `provider` hits are negative validator-contract text or redaction metadata;
- no PostgreSQL adapter, real provider/network/database, daemon/session, host import, multi-owner/multi-host, parity/shadow/UI compatibility, or production approval is claimed.

## 8. E1/E2/E3 Done-when status and E4b

- **E1：satisfied（限 fake/reference core scope）。** Committed run `E1-20261207T131146Z-local` remains valid; B3 does not touch core source/vector/conformance semantics. This still does not prove PostgreSQL durability.
- **E2：satisfied（限 offline process fixture/reference profile scope）。** B2/M2 remain closed, and B3 is now closed by the committed runtime/validator split. Final run `E2-20261207T154815Z-local` is the authoritative E2 provenance.
- **E3：satisfied（限 reference owner/fake ledger-evidence scope）。** The prior formal hold was caused by E2's false-green; that dependency is now honestly green. E3 itself did not require rerun because all trigger paths are unchanged. This is not production-owner approval.
- **E4a：no new adverse finding in this slice.** No new physical V24/V26 binding or production seam was introduced.
- **E4b：still blocked。** This review does not open production seam, PostgreSQL adapter, daemon/session, real provider/network/database, host import, multi-owner/multi-host, wasmtime, parity/shadow/UI compatibility, or production approval.

## 9. Residual documented limitations, unchanged

These are pre-existing explicit boundaries, not new findings:

1. Runtime injection instrumentation is conformance-only; normal production constructors do not enable these hooks.
2. Executable mode remains explicit unsupported/fail-closed on this platform because verified-fd replacement-window closure is unavailable.
3. POSIX process-group cleanup is best-effort verification, not cgroup/namespace isolation.
4. Fake ledger/evidence durability does not prove PostgreSQL transaction semantics, kernel crash, host power-loss, or production durability.
5. Vector object bytes intentionally do not encode runtime/validator/supplemental category; machine-readable category lives in the v4 fault report, per addendum representation decision.

## 10. Final statement

`545b34f` is accepted as the B3/F2 implementation commit. B3 and F2 are closed; the pre-commit accept transfers without detected semantic drift and is independently confirmed on committed bytes. The implementation Todo can close. No minimum repair is required because the verdict is not reject and there are no accept-blocking or accept-with-fixes findings.
