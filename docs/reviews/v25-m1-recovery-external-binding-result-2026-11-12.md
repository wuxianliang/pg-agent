# v25 external third-epoch binding — static barrier delivery

2026-11-12. Status: **STATIC READY / SOURCE-FREEZE HOLD**. No freeze, actual controls, current full-scope qualification, B1Inputs.capture on the real workspace, PG, Cargo, provider, archive operation, or Git write was performed. M1 remains INCOMPLETE; B1 remains UNVERIFIED; external identity remains UNBOUND; PG owner NONE. Root must confirm both writers stopped, review the combined scope and explicitly authorize the joint candidate before any execution.

## Scope and implementation

Frozen authority: `docs/plans/v25-m1-completion-recovery-2026-11-12.md` §3.15/§4 and the coordination log's external qualification, witness and rebind requirements. R2 entry03 is released for R3 only; its evidence is not an external-binding qualification.

- `v25/harness/m1_b1_identity.py`: immutable `ExternalBinding(path,size,sha256)`, explicit CLI conversion/serialization, separate opt-in validator, and retention through `B1Inputs.capture/check`. The original `external_identity` body remains after the optional branch, including its strict old device predicates and historical default restore selection. No-input results/argv are unchanged.
- `v25/harness/m1_b1_outer.py`: three optional CLI arguments and append-only propagation to the worker. Guardian, admission, environment, ownership and order are unchanged.
- `v25/tests/test_b1_contracts.py`: the same optional arguments, validation and explicit capture input. Business body/order remain unchanged.
- `v25/tests/test_b1_restore_binding.py`: focused synthetic private-chain controls; no real workspace capture or DB fixture. Results are all UNRUN.
- `v25/harness/m1_b1_pg.py`: root's subsequent explicit scope extension only. The `A4DetectorInputs` reconstruction now passes `external_binding=inputs.external_binding`. All other bytes are unchanged, checked statically against the private before-copy. Two pure builder-view controls cover object identity/default None and retained bookkeeping isolation; neither calls check, capture, run_pg or a DB fixture.

`m1_b1_build.py` required no edit: it already receives the captured inputs. Contracts/helper/original verifier, Guardian/admit/finite owner, guard, v24, SQL, vectors and sibling-owned R3 files are read-only here. No cross-file collision was observed.

## Two exact scopes and archive chain

Append-only declaration: `prompt-exports/v25-m1-recovery-external-binding-20261112-01/EXTERNAL-THIRD-EPOCH-DECLARATION.json`, 4,670,303 bytes, SHA256 `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab`.

It declares 16777226 → 16777233 using only pinned old documents and the explicitly supplied target device. It is **not a current metadata observation or accepted rebind**. Original transition pin: `prompt-exports/v25-m1-b1-executor-integration-20261111-01/ENVIRONMENT-DEVICE-TRANSITION-01.json`, 3,554,404 bytes, SHA256 `289dba11de4193972aeb694a7b10914d2c281859d8066a137ff230f1e7b13dfd`. Its original 16777229 → 16777226 history is preserved.

The declaration contains full previous/current metadata for all 1,443 transition files and all 2,898 epoch rows, including 2,261 files and 637 directories. The transition scope includes 24 archive documents, 1,166 package readset files and 253 nonpackage files. Exact archive/manifest/receipt pins and all eight epoch-pinned restore paths/size/SHA are retained in `STATIC-SCOPE.json`; no glob/latest selection is used by the opt-in path. The p0 restore is exactly `prompt-exports-archives/v25-m1-p0-repair-20261109-final.restore-1794376604611650000.json`, SHA256 `4000a79c15c27e02b078011a4d97d06f6dd7b97da0b31c456833ca0c0bf802fe`.

The opt-in path requires exact declared file/package/epoch sets with duplicate rejection, original chain bytes, original restore identity relationships, both current-device predicates, inode, exact ctime, kind, size, mode, owner, mtime and Darwin xattrs. It retains the original bytes/read_paths obligations. The document's own absolute path, size, SHA and file identity enter external identity; check reuses the immutable explicit input. No generic drift option or environment fallback exists. Full original compressed-stream verification remains a separate archive-manager obligation.

The 1,095 p0 files outside declared read_paths are checked for metadata/size, not newly hashed as compressed-stream payloads. Their SHA values in the declaration are historical declarations, not a current bytes proof. The corrected witness ctime is exactly 1794371005588219869; the rounded R0 prose value is not used. Historical probe results and root's independent samples are referenced as route evidence only, not reproduced current qualification.

## Controls and release proposal

`STATIC-REVIEW-PINS.json` is the effective final owned-source pin list (1,823 bytes, SHA256 `7f5c572154b86c9fb70bcc0150be818c3e403433459d299896036dda789d9146`); `STATIC-SCOPE.json` is an earlier append-only construction snapshot. `REVIEW-READY-PROPOSAL.json` is 3,109 bytes, SHA256 `e72f75d68afadd10ee3ef7bdc3004bc82d641229d72efa038bca78510e6aaa77`. It includes the exact 72-item UNRUN control inventory, declared byte totals, explicit binding argv, and execution/qualification obligations for root review. Syntax checks parse source with stdlib AST only; no project import or behavior test ran.

| Final owned source | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_identity.py` | 22288 | `4927949b87462cffaa45b7760329219196505630487ea304e241a241ee960a0a` |
| `v25/harness/m1_b1_outer.py` | 37093 | `ae328f9b36be799ce883c72df1198ca0c396761c04824104c09e382843cf3b12` |
| `v25/tests/test_b1_contracts.py` | 5355 | `8b96d00078e12e68a63e60a13bc53ad346ef340fc613b9fcd98bd250fb87650c` |
| `v25/tests/test_b1_restore_binding.py` | 21145 | `2e455f6f49d250376cb1efc08bba139a20ca934e356cabd0ce2450a957a0cf6d` |
| `v25/harness/m1_b1_pg.py` | 12246 | `1b1451b00e340cd87812febe78db5555c2214f8a08a3ec07a7d4f149c9e97806` |

PG before-copy: 12,196 bytes, SHA256 `d3fc103a65274c6a4a31fee9bad321d27146a47bb3deae7e3cbd0117f66b5306`. Exact `PG-PLUMBING.diff`: 577 bytes, SHA256 `d595f93bebe474e5574937d7748014117c4886962ad21f7779f6567c23ed94bf`; it adds only `external_binding=inputs.external_binding` to the existing reconstruction. The unchanged-rest assertion compares entire file bytes after that single replacement.

Planned controls include valid exact binding; each default device predicate independently rejecting; missing/wrong/stale document; transition and package/epoch omissions, duplicates and extras; archive/manifest/receipt and restore pin failures; wrong prior/current or mixed epoch; every nondevice field in both scopes; a newer invalid restore decoy that cannot affect selection; actual private nonpackage/readset/exactset mutations; capture/check retention and postcapture document mutation; explicit CLI/no fallback; append-only worker argv; and the two no-DB detector builder views. All use fresh small synthetic trees and exact expected rejection reasons.

After root release, the single frozen focused batch must retain original 15s group / 240s driver / 1800s total, 128MiB private, 32MiB output, 2GiB RSS and free≥8GiB limits. Approved Python, explicit root/hash bootstrap, exact sanitized UID501/CF environment, original finite owner monitoring outside the child guard, denied spawn/network and denied writes outside the new private root remain required. Full typed metadata/xattrs, exact readsets and candidate/protected predecessor before/after checks are required. No os.listxattr fallback is introduced. First unexpected execution failure stops and preserves evidence; no source repair/retry is authorized.

Actual full-scope qualification must separately validate the 1,443 + 2,898 declared rows, required bytes, both predicates and all eight exact chains. If necessary, split predetermined bounded read-only qualification commands with complete coverage and unchanged limits; no reduced coverage or raised budgets. Real B1Inputs.capture/full remains forbidden without separate explicit release.

Actual argv/cwd/exit/stderr SHA/PID/PGID/birth/reap/group/cleanup, behavior results, report manifest and independent read-only no-spawn coordination audit are **UNRUN**, not zero or PASS. Root arranges focused peer review and owns release. This static prerequisite is not milestone completion; no staging/commit/push is due or authorized.
