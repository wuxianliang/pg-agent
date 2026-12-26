# R18G archive eligibility — four exact top-level candidates

**Latest disposition (00:46 CST): Appendix A clears current-entry for whole-top-level verified pack within the reviewed finite consumer closure. It supersedes that candidate's initial dependency block below. Capacity admission and fresh pack-time quiescence remain separate. The other three dispositions are unchanged.**

Date: 2026-11-19, Asia/Shanghai. **Disposition: no candidate receives unconditional whole-top-level pack eligibility from this audit.** Current744 and all284 have concrete historical executable-read dependencies requiring disposition in the fresh qualification route; A4-resume has pinned historical evidence references and an incomplete expanded artifact state; current-entry is the best next candidate but absence of a successor runtime dependency is not proved. Space admission for a new verified archive is also unestablished. This is not a revocation of the user's archive authorization.

Read-only scope: this worktree only, existing evidence/policy, metadata enumeration of the four named trees, declared-input/pin traversal and live process/open-file observations. The only write is this report. No pack/restore/delete, process stop, Chrome/cache action, source modification, gate/PG/provider, launch, copy test or delegation occurred. No existing receipts or archive generations were changed.

## 1. Scope, policy and exact candidate table

`ROOT=/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`. All candidate names below are immediate children of `ROOT/prompt-exports/`.

Aliases: `C=prompt-exports/v25-m1-b1-3gib-c01-20261114-01`; `REV=C/dp2-v6/revisions`; `QF=REV/r18f-device-refresh-01/qualification`; `LF=REV/r18f-full1-release-01/lanes/full1`; `W1=prompt-exports/v25-m1-b1-w1r-20261114-01`.

Authority: `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md` permits a new whole-top-level generation, complete compressed-stream/file/metadata verification, stable original exact set, then disposal of the expanded copy. It requires users/processes to have finished and PG ownership to be returned. Historical inode/ctime differences after restoration must be recorded, not patched into old receipts. The E11 proposal's “Archive and new-lane order” additionally requires successor transitive-read and owner checks, preserves consumed r18 evidence, archive generations/maps and prepared tools, and explicitly retains validation-preparation. Neither policy allows a zero direct-binding count to stand in for dependency review.

Measurements completed 00:30:17 CST and repeated at 00:37:09 CST. Logical bytes below count regular files only; allocated bytes sum `lstat.st_blocks * 512` over all entries, including directories. These are not guaranteed APFS reclaim amounts: hardlinks/shared extents may reduce reclaim.

| Exact top-level candidate | Regular-file bytes | Summed allocated bytes | Files / dirs / symlinks | Eligibility now |
| --- | ---: | ---: | --- | --- |
| `v25-m1-recovery-r5-current744-preparation-20261113-02` | 2,734,631,430 | 2,801,917,952 | 27,248 / 3,495 / 0 | **BLOCKED pending W1/qualification read disposition**, plus archive-space uncertainty. Exact bindings file is still referenced by retained qualifier code and a pinned dependency record. |
| `v25-m1-recovery-r5-current-entry-preparation-20261113-01` | 4,467,515,637 | 4,544,274,432 | 30,639 / 4,457 / 0 | **BLOCKED: no complete successor absence proof**, plus archive-space uncertainty. No direct pin edge found in the defined traversal; observed mentions are historical text. This is the strongest next candidate, not a certified eligible directory. |
| `v25-m1-all284-diagnostic-20261113-01` | 2,219,976,187 | 2,265,206,784 | 17,360 / 4,132 / 0 | **BLOCKED pending supplemental/adapter control read disposition**, plus archive-space uncertainty. Actual retained controls read original command/owner records here. |
| `v25-m1-a4-full-archive-resume-20261111-04` | 2,479,809,340 | 2,552,668,160 | 29,159 / 7,646 / 1 | **BLOCKED pending historical-evidence consumption/restoration disposition**, plus archive-space uncertainty. Current QF-bound release pins artifacts here; five listed binaries are already absent. |

All four complete metadata walks reported zero errors and no special files. No matching completed `<name>.g*.receipt.json` was found directly in `prompt-exports-archives/` for these exact names. That bounded lookup does not assert that no older evidence exists under another name/location.

## 2. Completed dependency checks and their limits

The audit did not repeat the earlier 2,500-file capped probe. The following explicitly defined sets were read completely, with no count cap:

| Read set | Files / bytes read | Finding |
| --- | --- | --- |
| Current expansion of `v25/gate/source_manifest_b1.json`, including that manifest | 753 / 246,791,611 | No literal full candidate name in file contents. This was a read-only source inventory while coordinator work remained active, not a fresh B1Inputs capture or source-qualification receipt. |
| `QF/FORMAL-B1INPUTS-CAPTURE-R18F.json.external.files` | 1,456 / 456,640,636 | No candidate directory directly bound. One content hit: formal `coordinator-a4-release.json` references A4-resume. |
| LF top-level `.py`/`.json` files | 15 / 300,950 | No direct full-name content hit for the four candidates. |
| Top-level `.py`/`.json` files in r18d build, r18f build, QF and r18d qualification directories | 36 / 10,050,629 | R4 input/script positively reference validation-preparation. No direct four-candidate hit. |
| Unique worktree-local pin targets in LF `STATIC-READ-PINS`, `INDEPENDENT-ACCEPTANCE-INPUTS`, `PACKAGE-MANIFEST`, plus r18d `R4-INPUTS-R18D.json` and W1 `SOURCE-PINS.json` | 93 / 32,359,712 | All present. The resolutions source differs from two historical pins as expected during the approved source change. Source-finalization positively references validation-preparation. |

QF capture immutable bytes inspected: **1,214,894 / `3451e48b449f1d10f0a75407d8a873f2a53016cb9089fbf9822150dc21272f2d`**. Its `check_completed` is historical QF evidence; it does not certify the current candidate or metadata following any future archive/restore.

A further **declared-pin graph traversal completed**, seeded by the five pin-bearing inputs above plus LF `UPSTREAM-INPUTS.json`. It followed nested JSON dictionaries containing `path` and `sha256`; exact candidate/validation targets were recorded as boundary leaves, rather than expanded into their full evidence graphs. Other worktree-local file targets were read, JSON targets recursively examined, and symlink files not followed. It visited 252,565 distinct path candidates, read 25,663,907,888 bytes, and drained its queue to zero in 247.7 seconds, ending 00:36:52 CST. Read-order path/content digest: `749dd48006b3c681d1be1b4116454b67261ba369de8cfbcb91a52ed22eb375a5`.

**This graph is not a complete executable read closure.** It includes historical snapshots and synthetic test layouts, follows generic pin records without their consumer-specific semantics, does not resolve computed Python opens, does not descend JSONL records, and does not reinterpret every archive/cache-relative path. It reported 94,192 absent/unresolved path candidates (examples are registry-relative `.cache` paths), 929 outside-root targets excluded from reads, and three intentionally un-followed symlink fixtures. These counts must not be labelled missing production dependencies. Historical old/new-source records naturally produce pin mismatches; this traversal was not a package acceptance check. Non-JSON synthetic files bearing `.json` names were also not recursively parsed. Thus zero edges is a bounded finding, not global absence.

Observed candidate boundary edges were current744 **1**, current-entry **0**, all284 **12**, A4-resume **173**; these count declaration occurrences, not unique files or current runtime opens. The important load-bearing edges were separately inspected below. No other user workspace was traversed.

## 3. Concrete positive dependencies and consumer distinctions

### Current744: an actual historical qualifier input, not just a report mention

`W1/qualification-01/qualify-inputs.py:82–85` reads:

`prompt-exports/v25-m1-recovery-r5-current744-preparation-20261113-02/CURRENT-INPUT-BINDINGS.json`

then takes `bindings['closure']` and checks that pin. Helper pin: **7,441 / `6cd5f33816ee4144a15254bd4549d0c3e1b3f946a1d765eaf61f6f54c7c53197`**. The older `prompt-exports/v25-m1-b1-i2-resume-20261113-01/qualify-inputs.py:23` does the same.

The actual target is **399,727 / `c24eac1cfef1cc9338cfd5b36b6f4c231193fc42a59591ff78c4142eaa6e229c`**, matching `…/v25-m1-b1-i2-resume-20261113-01/STATIC-DEPENDENCIES.json#/bindings`. That dependency record is **1,021 / `55d9e656b8b5a0973059565fbcd4b322c8397671d98c95c380e5d5e1ba0ecbdf`**.

Declared path from current lane: LF `STATIC-READ-PINS` → `REV/r5-static-v3/QUALIFICATION-DOMAINS.json` → `C/source-qualification/full-entry-retry-01/QUALIFICATION-REBIND-v2.json` → `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/ROOT-DP2-ACCEPTANCE-v5.json` → `FINAL-DELIVERY-v5.json` → `DELIVERY-FILE-INDEX-v5.json` → `PROTECTED-HISTORY-BEFORE.json` → the I2 static-dependencies record.

This chain contains historical-protection references; it does **not** prove the old qualifier runs in current LF. The fresh route proposes an r18d-derived capture using QF inputs, which can avoid rerunning this old helper. To clear eligibility, explicitly bind that successor capture/closure route and account for any required W1 qualification rereads. Do not silently reuse the old helper after packing current744, or treat the presence of its source pin as proof its inputs are unused.

### All284: original timing fixtures used by supplemental and adapter controls

`prompt-exports/v25-m1-b1-i1-p-20261113-01/supplemental-controls.py:36–39` reads the candidate's `execution-03/guardian/batch/commands/a2-full-224813.json` and derives its original owner intent/result. The identical WP1 supplemental helper and `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/adapter-controls-v3.py:18–20` also read these original timing inputs. Supplemental helper pin: **10,536 / `d2f7b68f47a748d55b4016c43563b7419dc8cef4a8ed295f8a0e5b450a1499c9`**; adapter helper: **6,104 / `952f8410974024bed4f5ee959622134536d843a6027245aca0eefba825cd3f77`**.

LF `STATIC-READ-PINS` → `REV/r5-static-v3/QUALIFICATION-DOMAINS.json` → `prompt-exports/v25-m1-b1-i2-finalization-20261113-01/CURRENT-CONTROL-BINDINGS.json` → `prompt-exports/v25-m1-b1-i1-p-20261113-01/major-corrections-01/supplemental-evidence-03/result.json` (15,781 / `9636c6d92cb0d9e8ad1391501cb1b64099d799fa302896a60787da40ce126079`). Its `/directed/timing/7/captures` records:

- `execution-03/guardian/batch/commands/a2-full-224813.json`: `dd6eb14ef247a214f0f04846fba03844d11acaf6b2249b2c9bb44ce50ad604c1`.
- `execution-03/guardian/batch/owner/84346985553875-e327b6ff8148-intent.json`: `463cb797d981e4c56958b78a15b14f1ba79ee2d23ae592a8a5b2211ab27fd430`.
- Corresponding `…-result.json`: `b5c0ac92d9f15a66744bac42adaee0e655776a7b4edec2aa1b049bdc70d9648b`.

The receipt explicitly says `current_candidate_qualification=false`; these are historical interval fixtures, not current B1 acceptance. Nevertheless the changed resolutions/reader pins require an affected-control disposition in the new seven-domain qualification. If these helpers will be rerun, expanded inputs are needed; if only verified old results are retained, document that finite consumer choice before packing. No rerun or new fixture copy was performed here.

### A4-resume: QF-bound release references and incomplete expansion

`v25/gate/b1_input_catalog.json` binds `prompt-exports/v25-m1-b1-formal-integration-20261111-01/prerequisites/coordinator-a4-release.json` (16,502 / `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`). This file is in QF external. Its `/batches/04` pins two currently present matching artifacts inside A4-resume:

- `batch/compile-checkpoint.json`: **526,968 / `dd9f080ff31c420f883ec78862df074fbfd5d0b27528447a9ea8b3583e10a544`**.
- `batch/final-a4-candidate-identity.json`: **3,389,958 / `d309a65e0a47c1ad11080bae5ef6ae2830cc16a0ae0d54bc33a5452fd3a1302f`**.

Its five `/new_artifacts` targets are absent at their recorded paths: candidate-target `pg-agent-pump` and `pg-agent-backend-launcher`, and checks-target deps `a2_contract_driver-6e0c4a6fcb0bc0d8`, `a3_journal_driver-8a60ff636a8af5e6`, `a4_db_clock_driver-846d803b5926776c`. This observation does not identify why they are absent or authorize recreating/deleting anything. A new archive would preserve the present tree, not prove restoration of the historical release's complete artifact set.

The production catalog binding alone reads the release record; it is **not evidence that production recursively opens all its nested artifact paths**. Similarly, the pin graph's 173 references are historical evidence edges. Eligibility remains blocked pending an explicit successor reader/restoration disposition, rather than an invented claim that all 173 are live runtime reads.

### Current-entry: limited negative finding, not eligibility

No direct candidate path binding appeared in the complete source/QF/direct-lane sets or the declared pin graph. The six graph-reached files mentioning it were coordination/review documents and admitted historical transcript JSONL files, including the first-full result/package-ready reports and `…/root-q05-capture-preparation-02/offline/root-historical-prefix.jsonl`. They are not, by themselves, active expanded-input consumers.

The unresolved consumer-relative/dynamic edges and not-yet-final successor owner/validator/control package prevent a full absence certificate. A next review should resolve the actual executable consumer set for this candidate, rather than repeat another broad lexical scan or interpret zero pin edges as permission. This candidate has the fewest discovered dependency obstacles.

### Validation-preparation remains retained

The direct positive R4 bootstrap reference is `prompt-exports/v25-m1-b1-validation-preparation-20261113-01/references/ISOLATED-GLOBALS-BOOTSTRAP.txt` (602 / `2fe9e59656257fd91d00cd324f20b483ea4e108cd3685c40982eac3647c276fe`). r18d `r4-rebind.py` also consumes the W2AB/original inverse references there. `REV/r17d-release-01/recipes/SOURCE-FINALIZATION-R17.json` binds its historical recipe and `references/R4-A4-EXPECTED-INVERSE-v2.txt`. Fresh R4/W1 source-proof planning retains these inputs. Its zero direct QF external rows therefore demonstrably did not imply eligibility.

LF `PREPARE.py:63,69–75` explicitly verifies campaign/package/authority/static pins; the owner/validator and private reader sources are additional executable consumers. The old LF is consumed and source-stale; it supplies a dependency baseline, not approval for a fresh r18g package. No source qualification, R4 or reader script was run by this audit.

## 4. Live owner/writer observations

At **00:30:12 CST**, `ps -axo pid=,ppid=,lstart=,command=` filtered in memory for this root/four names returned no matching process command. `lsof -nP -Fpcfan` with four exact `+D ROOT/prompt-exports/<candidate>` operands returned exit 1, empty stdout and empty stderr: no accessible matching open file/cwd descriptor was observed. No outside workspace was recursively searched. This is a point-in-time observation, not a lock or proof that an idle actor cannot later reopen a path.

At **00:33:06 CST**, recorded owner/group PIDs from the selected owner/spawn/terminal records were checked against live `ps`. Candidate owner PIDs 67189 (current744), 22310 (current-entry), 45487 (all284), plus current744 dispatch 67066, were not present. Two recorded group PID numbers were now unrelated system processes started on November 18: 814 and 90921. They are PID reuse, not surviving November 13 test owners. No signal was sent.

Historical records inspected:

- Current744 owner `command-result.json`: exit 1, `group_gone=true`, `leader_reaped=true`; SHA `a416c906281deda2890e8563ba4b2335da26db2624b158365e5cd51f5bf6adb7`. Final registered-process record has 268 groups, all `state=false`, no errors, guardian reaped. Earlier guardian cleanup contains false fields; those historical failure observations were not rewritten or presented as passing cleanup.
- Current-entry owner result: exit 1, gone/reaped true; SHA `05f6e57ef60577b28c68d9bbdd39e01498ef54d52d194b9859cfeb3cea4fc362`. Its terminal registered record has 282 groups, all false/no errors. `terminal-seal/PG-OWNERSHIP-TERMINAL.json` (427 / `4407c87cd0c1c4fad1eb5b6b2a3517769c2ab3e61ab36b8bbca972092d2bdb84`) says PG never acquired and returned unused after original terminal.
- All284 owner terminal (341 / `f213399072dd645fe6b9b071183c349d61005c2f84cb4da60d2e9f6098e650f8`) records exit 1, gone/reaped true. `POST-RESOURCE-OWNERSHIP.json` has 25 groups, all false/no errors, explicitly a later admission observation that does not rewrite original cleanup FAIL.
- A4 controller command: exit 0, gone/reaped true. `controller/runtime-terminal-observations.json` (341 / `1ebe7bd612736a4e95f65b7e501e408e3be6bce925f7cf199b1fd4b4592251dd`) records `NORMAL_DISPOSABLE_REMOVED`. The QF-bound coordinator release records PG returned; controller completion alone still names the historical coordinator ownership role and was not treated as a live owner.

The complete metadata sequence was identical between the two four-tree walks. For sorted depth-first paths, each hashed record was compact JSON `[relative_path, mode, size, device, inode, mtime_ns, ctime_ns]` plus newline:

| Candidate | Metadata SHA256 | Regular files with nlink > 1 |
| --- | --- | ---: |
| current744 | `990f3fc8d490fc33e69a613c6356023018a648774b032daa2bf20d54a95a251d` | 534 |
| current-entry | `69f8cf7c397e8d56529c18b1decd22658f72135342569eb5e75563a3ff4e9f11` | 558 |
| all284 | `4b214fb2ad102db7eb0159c3b151406394eb94bd71ea66092a7384567a495263` | 90 |
| A4-resume | `6084f9169099dd948053cdc2168584efd98f04ffa285cac898fd9268df1fc857` | 0 |

This establishes observed metadata stability, not full file/xattr verification or an exclusive no-writer guarantee. The sole A4 symlink points within its own copy-order negative fixture and was not followed. Active-owner checks must be fresh immediately before any separately authorized pack. No active owner/writer was observed during these checks; dependency and capacity blockers remain independently applicable.

## 5. Space and actionable disposition

`statvfs(ROOT).f_bavail * f_frsize` observations: **2,177,527,808 B** at 00:29:23; **1,982,967,808 B** at 00:36:12; **1,978,445,824 B** at 00:37:09 CST. These are available bytes, not an attribution of the change to any process.

Read `prompt-exports-archives/manage_archives.py` without importing/running it. Packing streams tar into a new zstd `-6 -T2` partial archive; verification streams decompression and does not require a second expanded copy. It keeps the source until complete verification. `HashedReader.read` rejects below **536,870,912 B** free, but `pack` has no candidate-specific compressed-output reservation and also needs manifest/receipt space. At the last observation only **1,441,574,912 B** remained above that floor. Every candidate's regular-file payload exceeds that amount before tar/manifest overhead. Therefore a conservative incompressible-output admission cannot be established; actual compressed fit is **unknown**, not proven impossible. No compression probe was run and no compression-ratio guess is an admission receipt. A failed attempt can retain a partial archive as well as its source.

Do not pack any of these four based solely on this initial disposition. The smallest next decision is to close the exact successor consumer disposition for current-entry, and explicitly decide whether the current744 W1 qualifier and all284 timing controls will be rerun or only their qualified results consumed. Preserve the corresponding historical pins either way. For A4-resume, first distinguish the present partial expansion from the historical artifact set and identify the retained archive/restoration evidence without modifying it. Then remeasure space, establish a bounded new-archive output allowance, recheck owner/writer quiescence, and use the existing verified whole-top-level mechanism if eligibility is established. No subtree carve-out or direct deletion is approved here.

## Appendix A. Current-entry bounded consumer closure — eligibility established

Follow-up completed **2026-11-19 00:46 CST** at the user's request. **This supersedes the current-entry dependency-blocked disposition in §§1/3/5:** `prompt-exports/v25-m1-recovery-r5-current-entry-preparation-20261113-01` is **ELIGIBLE FOR WHOLE-TOP-LEVEL VERIFIED PACK within the finite consumer closure below**. The directory need not remain expanded for those consumers. Capacity admission and the pack-time quiescence/stability checks remain separate execution conditions. No conclusion for the other three candidates changes.

This is a consumer-source review, not another pin-graph scan. The finite scope is current B1 source/external identity enumeration; the r18f PREPARE/root-validator and inherited full/supplemental readers with their fixed reserve helpers; the new r18g source qualification/capture scripts; and the bounded W1/R4 source-proof reads. The successor may derive from these reviewed consumers with fresh source/lane pins and outputs outside current-entry. **Any later change that adds a current-entry path, makes it a declared package or lane root, or broadens enumeration into it withdraws this eligibility until re-reviewed or restored under policy.** Proving absence for arbitrary future code is not required.

### A.1 Actual enumeration and read boundaries

| Consumer | Inspected behavior establishing the boundary |
| --- | --- |
| `v25/harness/m1_b1_identity.py:32` → `v25/harness/common.py:229` (`source_identity`) | Expansion follows `source_manifest_b1.json.include`. Its globs are rooted in named source trees; `prompt-exports` is excluded. The recursive symlink checks at common.py:253 are rooted at each glob's fixed source prefix, not repository-wide. Neither source hashing nor workspace validation enters current-entry. |
| `m1_b1_identity.py:165–264`, `_bound_external_identity` | Direct observations follow the explicit declaration/transition rows. Restored-package enumeration at lines 250–252 is `base = root/'prompt-exports'/name; base.rglob('*')`, where `name` must match catalog/declaration package keys. It does not enumerate all top-level exports. The fallback `external_identity` at lines 267–334 has the same per-package boundary; its restore-map glob is restricted to that package name. |
| Current catalog and QF declaration | Both name exactly eight packages: `v25-m1-b1-prep-20261110-01`, source-draft `20261110-01/02/03`, `v25-m1-b1-a4-rebase-prep-20261110-01`, `v25-m1-b1-caller-profiles-20261110-01`, `v25-m1-b1-leaf-oracles-20261110-01`, `v25-m1-p0-repair-20261109-final`. None is current-entry. The previously completed QF external scan covers its 1,456 actual file rows. QF declaration and Python closure contain no current-entry path. |
| `LF/PREPARE.py:27–30,63,69–77,150–175` | `verify` reads the specified file only. Campaign/package/authority/static/receipt lists are iterated explicitly; JSON text is not recursively interpreted as a request to open historical mentioned paths. B1Inputs capture uses the declared external/Python bindings. Cargo enumeration is rooted at the explicitly prepared A3 coordinator cargo home, not exports. `global_parent_rows_frozen=False` is explicit at line 176. |
| `LF/ROOT-OWNED-VALIDATION.py:8,13–16,34–54,153,179–204` | Fixed release/spec/pin reads followed by new `BASE/run-01/guardian` observations. Its command-intent and inner-expectation globs are under that RUN only. Filesystem free-space observations concern available capacity, not current-entry content or continued existence. |
| `REV/r17-wi3-rss4gib-01/full/full-reader-v4-4gib.py:166–190,270–278` | `Subject.root` is the supplied lane root; capture paths must equal `root/rel`. `dir_names` calls `scandir(root/rel)` for lane evidence. Fixed reads at lines 159–164,730–741,1131–1153,1226–1234 consume pinned dependency/shape/input-reference/source/closure/resource-helper files. No global exports traversal or current-entry-name construction. Inheritance must keep the new lane root outside current-entry. |
| Supplemental/resource readers | `REV/r5-static-v3/readers/supplemental-reader-v3.py` opens explicit captures; its line-306 `private.iterdir()` is the recipe's private evidence directory. `REV/r17-wi3-rss4gib-01/readers/resource-profile-v2.py:13–16,25–38,50–52` reads samples below `state.root`, with relative-scope enforcement. They do not resolve historical document mentions into filesystem reads. |
| Reserve helper invoked by PREPARE/validator | `REV/r17i-full1-release-01/PRODUCTION-CONSUMER.py:60–73,115–147,169–191` hashes a fixed capture-tool list, fixed live lane templates and explicit reserve/acceptance records. Its `FORWARD-CAPACITY.py:43–49` checks named r11 files; `PRIVATE-IO.py` opens passed files. These are bounded file reads, not a recursive scan of the historical paths described inside measurement records. |
| `prompt-exports/v25-r18g-e11-rss4-build-20261119-01/QUALIFY-SOURCE-R18G.py` | Lines 81–94 enumerate current source records/globs; 95–125 read exact original691, baseline Rust and DP0 function files; 127–137 read fixed historical authorities. Lines 161–165 take QF `external_declaration`/`python_closure` and invoke the new capture. Lines 174–182 derive the fixed r18d R4 input/helper. No old whole-export qualifier or current-entry execution is invoked. |
| Same build directory, `CAPTURE-R18G.py:24–34` | Reads the supplied spec, calls `external_binding_from_cli`, then `B1Inputs.capture` and `check` with the two explicit bindings. No independent directory discovery. |
| `REV/r18d-source-refresh-01/qualification/r4-rebind.py:52–77` | Reads candidate source rows, named control/amendment/recheck/bootstrap/qualification/regression pins, `W1/SOURCE-PINS.json` and fixed validation-preparation references. W1 use is the regression source tuple, not replay of W1's historical qualifier. No current-entry name construction or exports-wide scan. Even the previously noted W1 old qualifier reads **current744**, not current-entry. |

Other inspected B1 enumeration sites are bounded to the active build/evidence store, named dependency/cache trees, guardian requests/heartbeats or retained phase subdirectories (`m1_b1_build`, `m1_b1_outer`, `m1_b1_phase_facts`, `m1_b1_suite`, `m1_a1_deps`, `m1_build`). `m1_b1_phase_facts.py:68–82` explicitly excludes ancestor member lists/size/mtime/ctime from ancestor identity, allowing siblings to change. Removing this unbound sibling after verified packing therefore does not inherently invalidate those ancestor captures. This does not waive a file-specific identity check or permit changing the exports parent's identity/permissions/xattrs.

### A.2 Pinned inspection scope and live observation

The following pins identify the inspected consumer versions; old package source pins still require their normal successor qualification updates:

| File | Bytes / SHA256 |
| --- | --- |
| `m1_b1_identity.py` | 22916 / `fd3779626118dcf24b2daf2e815c7be0198065b26d1e93b35eba522fbb7955f2` |
| `source_manifest_b1.json` | 3424 / `1daeb4f40d23739fea6f249b0a972b141f39b02e6ed712cd2d57a5c33416715b` |
| `b1_input_catalog.json` | 87520 / `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47` |
| `LF/PREPARE.py` | 20805 / `09546bc90d13f43f78e1d38c86720be25af3e25a98dc23eb11267772dbf25c47` |
| `LF/ROOT-OWNED-VALIDATION.py` | 23051 / `f162d7343e2581e5f8bb9f9b892e5d50376ffc6af8b1b6edca44e04cef07b253` |
| `full-reader-v4-4gib.py` | 78466 / `804d5cf89681bcbd53333ae431782f1927bd919faee496d98500839469446344` |
| `QUALIFY-SOURCE-R18G.py` | 11553 / `9de68a9fee40b380c69bffd7c82d9e835626e012271e628c64636b0c26dc14b1` |
| `CAPTURE-R18G.py` | 2016 / `6607e7b4cfeb6ce57e622dbfa3177332e954a211c738735351ff30da982cb9ca` |

At **00:46:17 CST**, a fresh exact-directory `lsof -nP -Fpcfan +D <current-entry>` again returned exit 1 with empty stdout/stderr: no accessible open-file/cwd holder observed. Earlier owner exit/PG-unused return and stable metadata observations in §4 remain the historical/quiescence evidence. No helper was executed and no directory was packed, copied or modified during this follow-up.

Historical coordination/review/transcript mentions do not become active file dependencies. This consumer analysis closes the specific uncertainty previously used to block current-entry; unresolved unrelated pin-graph paths are not grounds to keep this candidate blocked.

### A.3 Execution conditions, separate from dependency eligibility

The user-authorized operation may now use the existing **whole-top-level verified pack** mechanism for this exact current-entry directory after the coordinator's independent output-space estimate and fresh pack-time quiescence checks. Preserve historical receipts; retain the new archive/manifest/verification/disposal receipts. Do not change old pins to pretend restored inodes/ctime are original.

**Capacity clarification:** the 4,467,515,637 regular-file bytes are not a lower bound on compressed output. The earlier comparison to free space describes only a conservative no-compression reservation, not a finding that streaming compression cannot fit. The coordinator's non-writing stream compression estimate determines feasibility; this follow-up makes no compression estimate and adds no capacity-based dependency block. Eligibility does not authorize launch, certify B1 acceptance, or extend to any other top-level directory.

## Appendix B. Current744 successor consumer disposition — dependency block closed

Follow-up **2026-11-19 00:55 CST**. This supersedes the current744 dependency block in §§1/3/5: `prompt-exports/v25-m1-recovery-r5-current744-preparation-20261113-02` is **ELIGIBLE FOR WHOLE-TOP-LEVEL VERIFIED PACK within Appendix A's finite successor consumer closure**, with the following explicit execution choice. It is not a pack, capacity admission, or fresh owner/writer receipt.

The successor does **not** execute `W1/qualification-01/qualify-inputs.py` or the I2 historical qualifier. Its already executed QG `QUALIFY-SOURCE-R18G.py` / `CAPTURE-R18G.py` independently capture the current source/import closure and QF-declared external/Python inputs, then call `B1Inputs.check`. Fresh W1 uses current source `test_b1_a4_copy_adapter.py` and `test_b1_a4_source_controls_equivalence.py`. Historical W1 outcomes remain historical, joined only through an explicit source/input impact rebind.

The source read boundaries confirm this choice is executable: copy adapter `make_fixture` (lines 287–316) copies a fixed module/test/host/Rust list from current ROOT and writes a small explicit fixture manifest; equivalence `live_producer` (195–226) uses current `b1_source_identity`, native-profile-bound writers and current Rust recipe; `fixture_child` (229–298) reads its generated marker, enumerated fixture files and the exact new `live-producer/runs.json`. Neither constructs a current744 path or enumerates all exports. R4 reads `W1/SOURCE-PINS.json` for its fixed regression tuple, without running the W1 qualifier. Source/external enumeration and fixed PREPARE/root-validator/full/supplemental-reader boundaries remain those inspected in Appendix A.

Consequently the one previously identified `CURRENT-INPUT-BINDINGS.json` edge is **historical protection/provenance, not an active read in this chosen closure**. Retain the old dependency/result records; their nested pin text does not require opening the archived original. Current QG capture and post-current-entry-pack capture are byte-identical: 1,215,033 bytes / `7e4c1f27078c4add63a4e082f54e1047b99b82047e272b3eee33c7d4bcff0aae`, with `check_completed=true`; this supports the actual replacement input route, not a claim that old helpers ran again.

Any later invocation of either old qualifier, addition of current744 to a source/external/lane declaration, or new direct expanded read **withdraws this eligibility and requires restore/review first**. No arbitrary-future-code absence claim is made. Pack-time quiescence/stability and compressed-output reservation remain coordinator execution conditions; §4's checks are historical only. No new scan, archive operation, test, or source edit was performed. All284 and A4-resume dispositions are not changed by this appendix.

## Appendix C. All284 historical timing disposition — finite dependency block closed

Follow-up **2026-11-19**, after Appendix B. This supersedes the all284 dependency block in §§1/3/5: `prompt-exports/v25-m1-all284-diagnostic-20261113-01` is **ELIGIBLE FOR WHOLE-TOP-LEVEL VERIFIED PACK within Appendix A's finite successor consumer closure, plus the explicitly bounded R18G reader route below**. This is dependency eligibility only: no pack was performed, capacity was not estimated, and no fresh owner/writer check or domain7 acceptance is granted.

The authorized successor does not rerun the I1/WP1 `supplemental-controls.py` or WP1 `adapter-controls-v3.py` mains. It retains their historical timing results and pins as history, without relabelling their source or claiming a current timing observation. The concrete old all284 reads in §3 occur only when those helpers execute the historical interval fixtures. The unchanged production readers instead read the supplied current lane's delivery/recipe captures, not every historical path mentioned in retained qualification documents.

The source qualification review's §6 independently compares the relevant reader function bytes: `time_envelope`, `original_interval` and `read_json` are exact across original/v2/inherited-v3 readers; their actual inputs are historical record fields, timing labels, canonical/hash/require and capture validation. The new suite RSS constants and resolutions projection are outside those predicates. The historical results remain valid for their historical predicate/schema scope, without reopening all284: supplemental result **15781 / `9636c6d92cb0d9e8ad1391501cb1b64099d799fa302896a60787da40ce126079`**, WP1 `ADAPTER-CONTROLS-v3.json` **71173 / `2661a54072594239f6eddb14fa717e7602d4d193d1e4c781fed63339e87512ba`**. Their nested captures are provenance, not instructions for a generic recursive validator.

The replacement route is `REV/r18g-schema-supplemental-rebind-01` (`RG`). Its `READSET-AND-BUDGET.json` is **13992 / `898ea4cb6124ffbe7945c5bdb0ee41096668a049787e6c934a2444bbd70e81f5`**, with 46 fixed derivation inputs: QG capture/qualification/R4, small historical reader/schema/fixture inputs, 15 source pins, the 9.6 MB registry and generated private synthetic fixtures. It contains **zero all284 raw input paths**, explicitly excludes old helper mains, and says new controls do not reuse historical timing evidence. All 48 old/new full-reader function/class bodies compare byte-identically; the inherited supplemental/resource readers also remain byte-exact. Their bounded read semantics are those in Appendix A.

Actual replacement-consumer records now exist, so eligibility need not wait for an unrelated aggregate controls PASS:

- `RG/controls-01/full-positive-EXECUTION.json`: **2203 / `dd8e2338c2733fd8b95d075c7998708ececa56e9db28f55550836ffa5f1d72ff`**. Actual/expected exit 3, no failures, synthetic schema validated, runtime false; uses the new RG bundle.
- `RG/controls-02/supplemental-missing-original-timing-EXECUTION.json`: **3447 / `d90aae1f80c111f5fe60af9f24e436c7118b589e39bb3b8d3a4082dbd257d198`**. Actual/expected exit 2; reads the new private synthetic delivery, returns `UNKNOWN_ORIGINAL_EXECUTION_TIMING` and no production acceptance. It does not fabricate timing from old all284.

Both records' script/stdout/stderr pins were independently verified. These are scoped positive evidence of the chosen replacement consumers, not a system-call audit of arbitrary future runs. Initial aggregate controls failures are preserved in the source review and still block domain7 completion; they do not make all284 a dependency when the selected controls consume new synthetic inputs. The finite dependency conclusion relies on the fixed consumers/readset and the user's explicit decision not to invoke old helpers, not on an unbounded negative graph search.

**Withdrawal condition:** scheduling either old historical helper main, adding any all284 expanded input to the declared source/external/lane/reader/control readset, or adding a consumer that resolves historical timing capture paths requires restore/review before that read. Successor helper changes may continue only inside this same bounded input scope; a new outside input withdraws eligibility. Preserve the old result records and archive/verification receipts. Pack-time quiescence, metadata stability and compressed-output capacity remain separate coordinator conditions; raw payload size is not a compressed-output lower bound. A4-resume remains retained. **B1 stays UNVERIFIED; no package/production acceptance or launch authority follows.**

### C.1 Final consumer handoff confirmation (2026-11-19, 07:04 CST)

**The all284 finite-consumer dependency block remains CLOSED.** Independently checked `RG/CONTROL-RECEIPT-FINAL.json` (**12078 / `32ceb3ad7734d5b2ca7e65baf72a92c49a569ab4da5926ddd09e61521c133a4c`**), `SCHEMA-SUPPLEMENTAL-HANDOFF.json` (**5624 / `62d375afc0c74b111d94c274887e0e79eaad8e057e3f47b95bb14ba976fe151c`**) and `FORWARD-ACCEPTANCE-INPUTS-FINAL.json` (**4992 / `4e6422d845421483bf99dd1688665893e4eec496e0f6e4dc014e987ccedd6244`**). Their current pins match. The handoff explicitly has `all284_timing_dependency=false`; the controls record `raw_read=false`, `timing_reused=false` and retains historical parent failures. `COMPLETE-EXECUTION.json` (**684 / `b1162fb047b7ea98a3fa50d831fd270d2256726e2f449d9646b26e93a9670165`**) records actual exit 0 and its script hash matches.

Read-only source inspection of `COMPLETE-CONTROLS.py` confirms the selected route: line 22 checks the 46 explicitly declared input pins; lines 23–51 call only the unchanged reader's numeric predicate on newly constructed intervals; lines 65–90 verify saved new-reader executions and the new RG synthetic captures. It does not invoke either old supplemental/adapter helper main or reopen the original all284 timing fixtures. Both initial controller audit hooks also explicitly reject all284 path opens; this is supporting evidence, not a claim that a Python hook traced every child syscall. Fixed consumer semantics and the inspected final forward input list establish the finite closure.

Thus old timing result pins can remain historical/provenance-only while the new route uses new synthetic fixtures. They are not active expanded reads in this closure. Initial parent exit 1 records do not change that dependency conclusion; the final completion joins the actual retained successful subprocess observations rather than pretending to rerun them. Current-entry/current744 verified-pack completion and all284 stream estimate **296,762,777 B**, required allowance **859,451,007 B**, free approximately **8.59 GB** and stable source were supplied by the coordinator; this reviewer did not rerun those checks. Their capacity/quiescence execution receipts remain separate from dependency eligibility.

At this read checkpoint, the separately named `RG/FINAL-INPUT-READSET.json` and `FINAL-INTEGRITY.json` were not yet present at the exact bound-worktree paths. No nonexistent pins are asserted here. The final controls/handoff plus the inspected explicit readset and code are already sufficient for this finite dependency disposition; the separately promised inventory/integrity files are an outstanding deliverable-verification item for domain7 review, not an invented all284 active consumer. When present, verify that their input set remains within this closed scope. Any new old-helper invocation or expanded all284 read still triggers the withdrawal/restore rule above.

## Appendix D. Five historical test roots and three additional candidates

Follow-up **2026-11-19 07:14–07:18 CST**. **Seven candidates below are dependency-eligible for whole-top-level verified pack in the finite successor closure; A2 must remain expanded.** This is not a pack or deletion operation. Existing user authorization does not require another approval request; the coordinator still performs capacity, final quiescence/stability and verified-pack checks. No source, pinned sourcequal/domain7 review, archive, process or protected directory was modified here.

| Exact top-level name under `prompt-exports/` | Finite-consumer disposition | Basis / limit |
| --- | --- | --- |
| `v25-m1-b1-w1-implementation-20261113-02` | **ELIGIBLE** | Old test output; no selected consumer opens it. Fresh W1 adapter02/equivalence03 are under QG1 and bind QG2 source. |
| `v25-m1-b1-w1-implementation-20261113-03` | **ELIGIBLE** | Same boundary; its old source-controls/copy/final-audit trees are not selected by the current route. |
| `v25-m1-b1-final-combined-controls-20261113-01` | **ELIGIBLE** | Historical combined execution/delivery, not the fresh W1 or retained W1R/current-campaign dependency root. Its RUN/JOIN helper is not scheduled. |
| `v25-m1-b1-driver-parity-compile-only-20261111-01` | **ELIGIBLE** | Historical compile-only output; no current direct source/external/lane input or selected helper reads it. Preserve compile-only and unexecuted limitations. |
| `v25-m1-b1-original-precheck-segmented-20261112-02` | **ELIGIBLE** | Historical segmented precheck, not current validation/prepared-tools. Preserve failed-chunk/partial and pending records without upgrading them to acceptance. |
| `v25-m1-a4-full-archive-resume-20261111-04` | **ELIGIBLE — CURRENT PARTIAL STATE ONLY** | Supersedes §§3/5 retain decision within this bounded closure. Catalog reads the coordinator release record, not its nested historical artifacts. See D.2. |
| `v25-m1-a2-20261109-01` | **RETAIN — ACTUAL LIVE INPUT** | QG2 external directly binds three files here; catalog lists the same files and required top-level. No archive substitution has been qualified. |
| `v25-m1-a4-archive-dependency-repair-preparation-20261111-01` | **ELIGIBLE** | Historical repair/preparation output, not the protected `v25-m1-b1-validation-preparation-20261113-01`. No selected current input/helper opens this root. Its old repair/restore helpers are not scheduled. |

### D.1 Explicit scope and observed dependencies

Scope is Appendix A's source/external enumeration, fixed inherited PREPARE/root-validator/full/supplemental consumers, QG2 qualification/capture/R4, fresh source-based W1 and the current RG reader route with a narrowly constrained RG2 wrapper rebind. No recursive historical pin graph was scanned. A complete lexical check of `v25`'s321 visible files found no small5 names. The independently enumerated **172-file** immediate consumer/input set also had no small5 names: LF/QG2/RG/build top-level Python/JSON, W1R source pins, catalog/manifest, fresh W1 receipt, and the existing direct file targets of LF static/independent/package lists, RG final forward list and QG2's13 R4 pins. This bounded negative evidence supplements the actual reader semantics; it is not an arbitrary-future-code absence proof.

QG2's1456 declared external rows contain **zero direct bindings for each eligible root**, but **three for A2**. The source manifest excludes `prompt-exports`; external enumeration opens declared files and only the catalog's named restored packages. `m1_b1_identity.py:165–212` observes fixed declaration rows and iterates named package keys; it does not recursively interpret nested release-record artifact pins. None of the seven eligible roots is such a named current package. Fresh W1 copies current explicit source modules/Rust inputs into its own new fixture; it does not execute the historical W1 helpers or read the old five test roots. Current R4 keeps validation-preparation/W1R references, not these candidates.

A2's positive reads are conclusive and stop its eligibility investigation:

- `v25/gate/b1_input_catalog.json:263`: `python-depth-investigation-01/observations.json`, 7767 / `9f36c5ae81a5cdc95a849bac30ed67ca36867aa5c2ecbd4cf8939a0eb46b6e0e`.
- Catalog line268: `review-repairs-01/finish-01/disassembly-run-01/stdout`, 103150 / `e36e77b8dcd6607491c9cc400c37b78cf453160d78efb0cc1c45643fdae40b60`.
- Catalog line273: `review-repairs-01/finish-01/reader-budget-run-01/stdout`, 109781 / `db151828715ebf4310324085121efeae6f73603c666eabfbfc9eb88b730f2b87`.

Those exact paths appear in the actual QG2 capture external list. Catalog line1568 additionally names the required A2 top-level; `a2_python_profile.json` references its provenance. A proposed pack-controller allowlist mentioning A2 does not override these live bindings. **Do not pack A2 under this disposition.**

At inspection `REV/r18g-schema-supplemental-rebind-02` had only its in-progress `REBIND.py`, not a finished RG2 acceptance/readset. Its inspected inputs are QG1/QG2/QF/BG, RG1, fixed f07/r17/r17d/r18d/r18f records, W1R and current source; its only historical directory inventory is `OLD=RG1`, not all exports. It reads saved execution/authority receipts without replaying historical helper mains. This archive conclusion permits the planned RG2 wrapper only while it stays inside that finite input closure; it does not assert RG2 completion. Any subsequently added read into one of the seven roots withdraws that root's eligibility until restore/review. The fresh QG2/W1 evidence review is separately recorded in `v25-m1-b1-r18g-fixture-followup-review-2026-11-19.md`.

### D.2 A4-resume partial-state preservation and actual future audit scope

Rechecked the seven A4-resume targets embedded in the current external-bound `coordinator-a4-release.json`: `batch/compile-checkpoint.json` and `batch/final-a4-candidate-identity.json` still exist and match the §3 pins; all **five historical binaries remain absent**. Missing binaries are a historical completeness limitation, not a requirement to leave the remaining unrelated bytes expanded forever.

The selected production catalog/lifecycle reads the release **record**. The existing full/supplemental readers and the selected `recipes/FULL-INDEPENDENT-AUDIT-R18G-FINAL.json` audit the supplied **fresh lane**: its original command/terminal/producer evidence, current source/input joins and exact lane manifest. The recipe's `source` explicitly treats old reference source pins/paths as historical; its mandatory original audit obligations do not instruct it to reopen these historical A4-resume binaries. No selected consumer dereferences the release record's `new_artifacts` as live executable inputs. Therefore the prior nested-pin obstacle is closed for this finite route.

The archive must truthfully describe **the current partial tree**, preserving the two present records, existing failure/incomplete reports and all presently existing entries. It must not claim to recover or include the five missing binaries, to certify complete historical release restoration, or to turn the old release into current runtime acceptance. Keep a coordinator-side disposition record outside the candidate with the missing five paths from §3 and the present-tree archive identity; do not edit historical receipts or create replacement binaries. A future request to reopen any such historical artifact requires restore/review; restoring this new archive alone will not supply files that were already missing before packing.

### D.3 Live observation and execution conditions

At **07:15:26 CST**, an exact seven-directory `lsof -nP -Fpcfan` call using one `+D` operand per eligible candidate returned exit1 with empty stdout/stderr. A concurrent `ps -axo pid=,ppid=,lstart=,command=` candidate-name check found no matching actor. No signal was sent. These point-in-time checks observed no accessible open file/cwd holder; they are not exclusive locks and do not certify that an idle actor can never reopen a root.

No payload-size or compression estimate was rerun. The small5 approximate sizes supplied by the coordinator (530/530/539/335/276MB), the additional527MB repair preparation, and approximately10GB free are planning inputs, not independent compressed-capacity admission. Pack-time verification must independently establish current metadata stability, no active writer, output allowance/reserve, exact current-tree membership and verified archive integrity before removing any expansion. There is no subtree carve-out or direct-deletion permission in this review. Preserve all failure/partial history, and retain prepared tools, validation, I1, current campaign and A2. **No B1/package/runtime acceptance is implied.**
