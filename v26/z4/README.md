# v26-Z4 — epoch interrupt spike (WI5 closeout + owner-resolution addendum + independent-review caveat addendum)

日期：2026-12-04 · owner-resolution addendum: 2026-12-05 · independent-review caveat addendum: 2026-12-05 · 状态：**WI5 closeout complete — final matrix executed and decision recorded; owner semantic/direction approved; Z1b deadline contract slice later upgraded separately; production enablement and owner approval of production implementation not granted**

本目录包含 Z4 epoch/生命周期 spike 的预注册、probe harness、final evidence 与 closeout 入口。**这里没有生产 `pgagent_wasm` 代码、生产实现批准或生产启用批准。** WI5 只写 closeout artifacts 与更新本 README；2026-12-05 owner-resolution update 只做文档状态更新；2026-12-05 independent-review update 只做 caveat/procedure 文档登记。以上工作均未重跑实验、未修改 runner/probe/harness/candidate、未修改 Z1b 合同。

## Closeout index

| file | role |
|---|---|
| `experiment-design.md` | WI1 human review/implementation authority for every pre-registered case；其 top-level WI1 status 是历史输入元数据 |
| `case-registry.json` | machine-readable case registry；row-level states 已反映最终 matrix，但 top-level `status` 仍保留 WI1 pre-registration 字样（WI5 未获授权修改该输入） |
| `source-provenance.json` | exact live SHA-256 digests of Z3 source/config/component/shared-harness inputs copied/adapted by WI2 |
| `wi1-review.md` | WI1 review findings, corrections, validation results, and implementation-readiness assessment |
| `run_checks.py` / `matrix_runner.py` | spike harness/runner；不是生产代码 |
| `evidence/wi3-final-summary.json` | final machine summary for run `matrix-20261204T150944Z` |
| `evidence/matrix-summary.json` / `evidence/matrix-command-log.json` | final matrix counts, per-case result paths, command/run/archive metadata |
| `wi3-rerun-disposition-ledger.md` | corrective integrity artifact: harness defects, overwritten/commingled complete first-failure rows, surviving partial artifacts, rerun legitimacy, and 2026-12-05 independent-review caveats |
| `wi3-progress.md` | partial checkpoint narrative for the manual-epoch stall and non-destructive lifecycle checkpoint |
| `../../v26/designs/epoch-interrupt-decision-v1.md` | Z4 three-candidate adjudication, original 2026-12-04 conditional evidence verdict, and dated 2026-12-05 owner-resolution addendum |
| `../../docs/reviews/v26-z4-epoch-interrupt-spike-conformance-matrix-2026-12-04.md` | WI5 conformance matrix + 2026-12-05 owner-resolution status update + independent-review caveat/procedure addendum |
| `../../docs/reviews/v26-z4-epoch-interrupt-spike-deviation-ledger-2026-12-04.md` | WI5 deviation ledger + 2026-12-05 owner-resolution status update + independent-review caveat/procedure entries |
| `p0-supplement-design.md` | 2026-12-05 design-only pre-registration for the later epoch+fuel overlapping concurrency and signal/mask hardening supplement; no supplement experiment has run and no gate is closed by it |

## Final execution status

Formal command（仓库根，严格形式）:

```bash
uv run --frozen python v26/z4/run_checks.py --matrix
```

Final clean rerun: run id `matrix-20261204T150944Z`, exit code **0**. Machine counts across 39 cases are exactly:

- `pass`: 38
- `not-applicable`: 1
- `fail`: 0
- `not-executed/missing`: 0

Mandatory load-bearing lifecycle cells `L2`/`L4`/`L6`/`L8`/`L9` are all `pass` in the corrected clean rerun. The only `not-applicable` is `S1-NESTED-SHAPE`, because the design itself permits that state when no v26-supported nested concurrent shape exists; it does not weaken the host-external S1 evidence and does not prove nested execution.

Evidence isolation: before the clean rerun, pre-existing per-case evidence and prior top-level matrix command artifacts were archived under `v26/z4/evidence/archive/matrix-20261204T150944Z/`; final case directories under `v26/z4/evidence/cases/` contain only artifacts produced by that run id. The archive preserves what still existed immediately before the clean rerun; it cannot reconstruct earlier overwritten/commingled complete first-failure rows, although several surviving pid/boot-specific exit JSONLs there are useful partial raw evidence.

## Final verdict and owner-resolution status

The decision document's original **2026-12-04 evidence verdict** remains **`conditional owner decision`**. That phrase is historical evidence-provenance language: the matrix itself was not owner approval. The separate **2026-12-05 owner resolution** is recorded verbatim only in `../../v26/designs/epoch-interrupt-decision-v1.md` §0.1.

Owner direction now resolved:

- ordinary in-library `wall_clock_deadline` means **coarse, nondeterministic, best-effort epoch interruption**;
- **fuel remains mandatory**; epoch does not replace the deterministic Wasm operator-cost/work bound;
- this is **not a hard wall-clock guarantee**;
- backend-local epoch ticker is approved **only as a P0 design direction**;
- any call requiring hard wall-clock semantics must be rejected in-library or routed to an independently accepted external executor with termination/fence evidence and unknown outcome semantics;
- nested/reentry and in-backend threaded worker fibers remain closed in P0.

Still not granted or still open:

- **production enablement is not approved**; production use must first pass the 补证 gates;
- Z1b `wall_clock_deadline` enforcement-strength contract slice has since been upgraded separately in `v26/contracts/schema/logical-schemas-v1.md` and inherited by `logical-schemas-v2.md`; that contract upgrade is still not production enablement;
- owner approval of a production implementation is not granted;
- external executor design/validation is incomplete, including termination/fence evidence and unknown outcome semantics;
- the production backend-exit hook/audit channel remains unapproved;
- open 补证 gates include execution of the overlapping concurrent epoch+fuel matrix and signal/mask hardening design now pre-registered in `p0-supplement-design.md`, plus ticker failure injection/heartbeat/join pathology/soak/load, cancel/termination paths, target-platform/release matrix, and independent review/repeatability.

Z4 did not modify Z1b and did not approve production `pgagent_wasm`.

## Evidence confidence and WI3 process deviation

The final matrix is complete, but confidence is explicitly bounded. The first formal runner reused fixed case directories without archiving. Complete first-attempt rows for L4/L8/L9, first L6 attempts, first manual/ticker incidents, and early artifact-control harness failures were overwritten/commingled and cannot be reconstructed. It is overbroad to say every first-attempt exit JSONL was lost: several pid/boot-specific exit artifacts survive as useful partial raw evidence, but not as complete rows. Those failures were classified as harness/probe defects rather than candidate-valid failures; exact first-failure classifications are not uniformly proven. `CTRL-PERSISTENT-BASELINE` is strongest because a pre-fix result survives; L6 non-injection itself is well supported by surviving normal-exit artifacts; stronger caveats apply to the CTRL-EPOCH-TICKER-BASELINE exact first-failure root cause, exact L4/L8/L9 prepare/followup error strings, CTRL-ARTIFACT-INTEGRITY early exception details, and the exact L6 `ps`/connection-close chain. See `wi3-rerun-disposition-ledger.md` for row-by-row disposition.

Therefore final passes mean only: **corrected harness, locked macOS arm64 environment, single clean rerun, narrow spike semantics**. In particular, epoch evidence supports coarse/best-effort interruption of continuous zero-import guest execution, while per-Store deadline selectivity is supported only by the host-external wasmtime primitive probe. The 2026-12-05 independent-review disposition is **maintain + caveat**: no full repetition or mandatory targeted rerun is required merely for narrow spike semantics, and unproven exact historical causes do not by themselves make final rows `fail` or `suspect`. They still do not retroactively prove the overwritten/commingled attempts were free of candidate defects; any future high-assurance/P0 targeted rerun is an explicit downstream gate decision.

The deviation ledger's 2026-12-05 PROC-Z4-11/12/13 entries register corrected-runner future gate hazards (`artifact_hashes`/`harness-evidence.json` ordering, manual duration field provenance, and matrix exit-status semantics) as downstream repeatability/P0 procedure issues. This README update does not edit runner/probe code or evidence.

`RESULT PASS` or matrix completeness is not production approval, and the matrix itself was not owner approval. The later owner resolution approves semantic/direction only; it is not production implementation or enablement approval.

## State vocabulary

Canonical machine states remain exact lowercase tokens:

- `pass` — actually executed and satisfied the row's pre-registered pass predicate; in rows explicitly marked `result_semantics=capture-only`, pass means the physical outcome was completely captured and classified;
- `fail` — actually executed and violated the row's pre-registered pass predicate;
- `not-applicable` — evidence-backed reason the cell does not apply;
- `not-executed/missing` — not executed or insufficient evidence.

Gate-red rule: L2/L4/L6/L8/L9 are mandatory load-bearing cells. In the final corrected clean rerun all five are `pass`; this completeness fact does not erase the process deviation above.

## Evidence boundaries

- macOS arm64 only; no Linux or production-platform extrapolation.
- Host-external S1 is wasmtime primitive isolation evidence only, not PostgreSQL integration proof.
- Capture-only no-crash/no-immediate-symptom rows are not safety proof.
- Mixed trap configurations are forbidden; non-reproduction is not permission.
- P3 calibration is distribution-only empirical input, not an SLA or worst-case wall-clock bound.
- PostgreSQL memory-context residue checks do not cover wasmtime/native malloc heap or RSS.
- Direct SQL cancel controls do not prove host-callback or guest tight-loop cancel; tight-loop `statement_timeout`, `pg_terminate_backend`, SIGTERM/fast-shutdown remain uncovered.
- epoch/fuel do not wake blocking host calls; host import requires separate interrupt-safe design.
- probe-local SQLSTATE `53000` and class tags are not production contract.
- L4/L9 `before_shmem_exit` + JSONL is a probe-only observation channel, not an approved production hook.
- Owner semantic/direction signoff is recorded for 2026-12-05, but there is no production `pgagent_wasm` approval, no production enablement approval, and no owner approval of a production implementation. The later Z1b contract upgrade was a separate contract artifact update, not a Z4 production approval.

## Current content boundary

- spike harness/probe evidence only; no production code approval;
- WI5 made documentation-only closeout updates;
- the 2026-12-05 owner-resolution update made documentation-only edits to exactly four files: `../designs/epoch-interrupt-decision-v1.md` (repository path `v26/designs/epoch-interrupt-decision-v1.md`), the conformance matrix, the deviation ledger, and this README;
- the 2026-12-05 independent-review update made documentation-only caveat/procedure edits to the conformance matrix, deviation ledger, `wi3-rerun-disposition-ledger.md`, and this README;
- no experiment was rerun during WI5, the owner-resolution update, or the independent-review documentation update;
- WI5 did not intentionally modify files outside the two WI5 review artifacts and this README; the owner-resolution and independent-review updates intentionally modified only the documentation files named above;
- during the Z4 WI5/owner-resolution/independent-review documentation updates themselves, Z1b contract, roadmap, upstream designs, Z3, runner/probe/harness, evidence/case artifacts, `pyproject.toml`, and `uv.lock` were not modified; later separately authorized Z1b/roadmap/risk-register cascade updates are outside those Z4 documentation-update windows;
- nothing is staged, committed, or pushed as of this documentation update.
