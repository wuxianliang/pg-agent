# v24 session-control M4 sign-off plan — focused critique (2026-11-06)

## Scope and method

This critique compares `docs/plans/v24-session-control-m4-signoff-2026-11-06.md` only with the generated-plan material in `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md`: the first lane at export lines 357–749, the second lane beginning at line 759, and the second complete variant at lines 1393–2015. The first second-lane response is truncated at line 1391; the later variant is therefore important independent baseline content, not a footer to ignore. The composed prompt and selected-file dump were used as context only.

O1=A, O2=B, O3=A, O4=B, O5=B and O6=A are treated as settled. This review checks their application rather than reopening them. Spot-checks were limited to the five named code seams and the directly cited documentation anchors. No full M4 gate, database, provider, commit, or push was run.

> 处置说明（2026-11-06）：以下 10 条已并入 `docs/plans/v24-session-control-m4-signoff-2026-11-06.md`；本文件保留为评审记录，不代表计划仍处于被批评的状态。所引 `prompt-exports/...` 是私有临时导出，评审后删除，行号仅作历史定位。

## Findings

### 1. Blocker — the S1 contract can prevent the required REJECTED fallback and contradicts local-only O6

`docs/plans/v24-session-control-m4-signoff-2026-11-06.md:131-138` requires all eight statuses and says any missing item stops at S1. That conflicts with:

- the aggregation rule at `:170`, where any REJECTED dominates;
- the state machine at `:311-312`, where any REJECTED enters fallback;
- fallback completion at `:472`, which explicitly permits saved REJECTED/PENDING states; and
- the export's complete variant at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1125`, which preserves still-undecided items as PENDING on fallback.

As written, a rejection of item 2 while item 8 is still undecided must both stop for a missing status and enter fallback.

**Correction:** make the decision procedure exactly:

1. Any actual REJECTED → fallback; record every remaining undecided item as PENDING, without manufacturing a decision.
2. Otherwise, all eight ACCEPT with valid authority → main path.
3. Otherwise → STOP, unstaged.

This applies O3=A without reopening it: PENDING alone stops; REJECTED takes the fallback branch.

There is a second contradiction at plan `:135` and `:151`: a valid fallback instruction is required to authorize pushing the fallback branch. But O6=A and `:354` say fallback is local-only by default, while `:138` says missing any input stops before fallback. Section 9 `:479` again asks whether to push fallback, despite the settled default.

**Correction:** require commit-plus-main-push authorization only for the main path. A REJECTED result follows the authorized local branch-preservation path without any fallback-push authorization. Do not push that branch unless the explicit overturn condition in O6 is separately satisfied; do not present branch publication as an unresolved default in §9.

### 2. Blocker introduced by this review task — the requested critique is outside the exact 34-path entry and completion sets

The plan requires the working tree to equal exactly 34 paths at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:24`, `:269`, `:331`, and `:440`; staging must equal that same set at `:299` and `:470`, and completion requires no task residue at `:471`.

Creating this requested file adds:

`docs/reviews/v24-session-control-m4-signoff-critique-2026-11-06.md`

Under the stated baseline, S0 will now see a 35th untracked path and stop. Silently adding it would violate the fixed staging set; silently leaving it untracked would violate the final no-task-residue condition.

**Required decision before S0:** either explicitly authorize this critique as a 35th committed review input and update every count/set assertion, or explicitly classify it as an uncommitted review-only exception in both the entry-status check and final cleanliness criterion. This cannot be delegated to the executor's ad hoc choice.

### 3. Major — the sign-off record schema loses rejection semantics and decision provenance

The narrative input contract at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:136` asks for the actual decider, role, timestamp and original-source location, but the fixed fields at `:156-169` omit:

- a mandatory rejection `reason`;
- the original decision source/quotation or a durable private reference to it; and
- an `authority_basis` for every item, rather than only item 4.

The export's complete variant requires per-item `authority_basis` and `reason` at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1503-1517`. Fallback at plan `:348` requires rejection reasons that the canonical schema cannot represent.

Plan `:174` also says the `accept` text is recorded verbatim regardless of the actual status. Under REJECTED, an unqualified field containing `- ACCEPT:` is ambiguous. The export correctly treats this as retained *proposed* approval text alongside the actual rejection reason.

**Correction:** retain the proposed acceptance and non-claims text under an explicitly named `proposed_acceptance`/`limitations` field; add actual `status`, mandatory `reason` for REJECTED, `authority_basis`, and `decision_source_ref` for every item. No JSON is needed—this fits O1=A in the decision record.

Two substantive non-claims from the complete export variant were also dropped:

- S4: using `provider_unavailable` for waiter failure does **not** imply that the same FAILED driver instance can resume (`prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1551-1554`).
- S7: accepting the orphan-scope residual does **not** authorize an automatic cleanup algorithm (`:1573-1579`).

Add those limitations. The other acceptance/non-claim content for S1–S3, S5–S6 and S8 is materially preserved and should not be generalized away.

### 4. Major — mirror requirements are named, but their positive consistency contract is under-specified

`docs/plans/v24-session-control-m4-signoff-2026-11-06.md:214-240` identifies the correct six current-state mirrors and preserves the important API `:774` location, append-only ledger/matrix treatment, and C-23 residual. However:

1. The matrix row says only “append a sign-off section.” The export at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:509` also requires the eight statuses and verification commands/exit codes. The plan never defines the matrix addendum's minimum fields.
2. The README row hard-codes `accepted residuals (sign-off 2026-11-06)` at plan `:225`. That is false on fallback if C-5 or C-23 is REJECTED or still PENDING because another item triggered fallback. Mirror wording must be status-driven on both branches.
3. The PENDING grep is only a negative check. It cannot detect a missing SC-M4-Sn entry, one mirror saying ACCEPT while another says REJECTED, omitted authority, or altered limitations. Yet `:466` treats “six mirrors consistent” as a completion condition without an executable comparison.

**Correction:** require each current mirror to contain all eight fixed IDs, their actual statuses, and a reference to decision record §9.1; compare that tuple mechanically across all six. Check canonical authority/reason fields separately. Define the matrix addendum to carry the eight statuses plus already-known W10/offline evidence and command references. Fresh V-post results must not be edited into tracked mirrors after the full rerun unless O4=B is run again; plan `:294` already provides the simpler commit-message/private-record route for those results.

Neither the export nor the plan fully solves O1=A text integrity: IDs and statuses do not detect a post-approval edit to acceptance text or limitations. Add a SHA256 of the exact approved §9.1 record and its decision-source reference to the private entry/sign-off evidence, then compare it before staging. Any semantic change invalidates the corresponding approval and returns to S1; editorial mirror repairs do not. This is a Markdown digest check, not a reopened JSON carrier decision.

### 5. Major — two receipt invariants and per-assertion evidence were dropped

The receipt procedure at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:242-261` is otherwise detailed and should remain so. Across the generated lanes, two explicit receipt-contract assertions were lost or left implicit:

- `receipt["source_manifest"] == runner.SOURCE_MANIFEST`;
- top-level `receipt["source_unchanged"] is True`.

The runner writes both fields independently at `v24/ui/run_m4_checks.py:181-185`. Equality of the top-level maps does not make the recorded boolean redundant as a receipt-contract assertion: a malformed or inconsistent receipt must be rejected, not repaired by inference.

The trust-order sentence at plan `:246` is good; make its first pre-import check operational by comparing the receipt's recorded runner and manifest digests with the current files before `exec_module`, then perform the full map comparison. Also retain a private per-assertion pass/fail report with the failing object, as required by the export at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1269-1275`. A successful status/count summary alone is not enough to audit which assertions were actually implemented.

Do not weaken the existing checks for exact ordered `CHECKS`, per-row maps, log uniqueness, SHA256, final line, `[SKIP]`, interpreter-path tolerance, or immutable receipt bytes.

### 6. Major — the entry-tree snapshot no longer proves that staged/committed bytes are the tested bytes

The export specifies path, type, mode and SHA256, explicit exclusions, and staged non-document blob comparison; see the complete variant at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1661-1672` and the earlier second-lane staged check at `:1347-1349`. The plan reduces this to “path, mode, SHA256” at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:440`, with comparisons around V-post and commit but no staged-blob comparison.

Consequences:

- file type is no longer checked;
- “non-document” does not explicitly define the allowed docs/README exception or exclude ignored evidence, PGDATA and virtual environments;
- `git diff --cached --name-only` at `:299` checks names, not that staged runtime/test blobs equal the entry snapshot;
- a hook or commit-time mutation can reach S5 without an explicit stop-on-dirty rule.

**Correction:** restore path/type/mode/SHA256, the precise exclusion set, and a private snapshot location. Compare immediately before commit every staged non-document blob against both the entry snapshot and, for manifest members, the verified receipt map. After commit, compare committed non-document blobs again and require no unexpected tracked/untracked task residue before push. Any mismatch stops delivery.

Two command-level details also need correction:

- `git status --porcelain=v1 -uall` at plan `:269` emits status prefixes, not bare paths, so its raw output cannot be “line-for-line equal” to §5.2. Parse and compare the path set and expected `M`/`??` statuses explicitly.
- Add the repository-mandated `git status` review after staging; the current staged commands at `:298-304` inspect only the diff.

### 7. Major — evidence archive content is weakened and its ordering is not executable

The export requires the archive to contain the original/new evidence, entry-tree snapshot, offline report, Oracle/sign-off source references, and execution results at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1074-1088`. Plan `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:356-366` retains only receipt/log copying, an index, and execution results. It omits the snapshot, offline report, and decision-provenance references. More importantly, the implementation order at `:438-447` has no archive step at all, so §4.9 can be skipped without violating the listed sequence.

The runner adds an ordering constraint. `v24/ui/run_m4_checks.py:82-95` rejects an existing log directory and historical M5/source-set locations; it creates parents and applies mode 0700 explicitly only to the leaf. Therefore:

- the runner cannot use an archive root that already contains the copied W10 evidence as its own `--log-dir`;
- relying on `mkdir(parents=True)` does not by itself guarantee the requested archive-root permission contract.

**Correction:** put an explicit evidence step before staging: after original-receipt verification, exclusively create the archive root with mode 0700 and copy/verify W10 under a dedicated child; after S2, run the fresh gate into a separate, still-nonexistent child (or copy a separately produced fresh result into one); then add the index, entry snapshot, offline report and private decision references and recheck modes/hashes. Any archive failure stops staging. Preserve the existing rule that receipt-internal absolute log paths are not rewritten.

### 8. Major — the tracked “§6 execution record” and final status wording conflict with final-byte verification

Plan `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:226` and `:374` require this plan's §6 to receive an execution record, but §6 is only an implementation-order list and has no execution-record schema. If actual V-post results are inserted there after the 34-command run, that is another documentation edit and invalidates the ruling that the full run follows document edits. The actual SHA/push results are rightly assigned to the private record at `:366`, making the tracked requirement both undefined and unnecessary.

**Correction:** use the named simpler design already present in §4.9: the private execution record holds all actual V-post/commit/push outcomes; tracked files are finalized before V-post. The commit message can carry the fresh receipt SHA as already specified. If any tracked result text is edited after the full run, the full 34 must be rerun.

O2=B is also only partially applied to the mirrors. Plan `:100` calls for three axes plus an overall close condition, but the mirror instruction at `:221` says only “three-axis status.” The “随本提交落盘” wording at `:102` handles self-SHA avoidance but does not state that remote delivery has not yet occurred.

**Correction:** in closeout §0 and the mirrors, retain the four technical DoD items and explicitly state the overall condition: technical verification + eight valid ACCEPT decisions + one commit contained in `origin/main`. The tracked Git-delivery axis must describe that condition without preclaiming push success; actual SHA and inclusion belong to the private record. Fallback says BRANCH-ONLY/INCOMPLETE and cannot satisfy the main-path overall condition.

### 9. Blocker — non-fast-forward recovery does not revalidate the actual rebased deliverable

The rebase branch at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:322-327` allows integration when “protected paths” are untouched, but never defines that set. It stops explicitly for runtime changes, not for changed test scripts or signed governance text. After rebase it runs only freeze, identity and “staged checks.” That is insufficient for three reasons:

1. After a successful rebase the index is normally empty; cached-diff checks do not inspect the new commit's tree.
2. The original W10 manifest does not cover many test scripts. An upstream test-only change can leave old-receipt identity green while changing the meaning of the 34 checks.
3. A rebased commit has a new parent and potentially a new tree; the pre-rebase full run is not execution evidence for the exact deliverable that will be pushed.

The export's more specific remote-diff commands at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1965-1979` were also reduced to a qualitative judgment.

**Correction:** before rebase, inspect `git diff --name-status 994860d..origin/main` and define the protected set explicitly—at minimum all 34 candidate paths plus the frozen set and any other file whose change would alter signed behavior or text. Any conflict or change to approved implementation/test/sign-off bytes aborts and returns to the responsible owner (with re-approval where semantics changed). If an otherwise disjoint rebase is allowed, compare the candidate blobs in the rebased commit with the pre-rebase commit, replace the meaningless cached checks with committed-tree checks, and rerun full V-post—including all 34 on the rebased tree, receipt assertions, mirror/PENDING checks, and final cleanliness—before pushing. Bind the post-rebase receipt and rebased SHA in the private execution record. If that cannot be done without changing signed bytes, stop and ask.

Also add ordinary fetch/push network or authentication failure to the failure table: preserve the local commit, record the error, and do not claim delivery. The non-fast-forward row is not a handler for every push failure. The final criterion of remote *containment*, rather than permanent tip equality, is correct and should remain.

### 10. Major — failure recovery omits semantic re-approval and artifact-specific cancellation behavior

The state-machine line at `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:316` says “S2 文档改写（§4.4/§4.5）”; §4.5 is receipt verification, not document rewriting. Point this to §4.4 plus the D1/W/§0/C-23 corrections in §2.5/§5.1 so the state machine cannot bypass the required fixes.

The export's failure table at `prompt-exports/oracle-plan-2026-11-06-160704-orchestrate-v24-m4-c-8c03.md:1714-1724` contains two material behaviors missing from the plan:

- mirror mismatch returns to the document stage, but any substantive sign-off-text change obtains fresh approval;
- interruption resumes only from the last actually recorded result, never from expected success.

Add both, together with a non-hook commit-failure stop and a no-push rule for hook-produced dirt.

Neither baseline gives concrete cancellation rules for the new artifacts. Because the runner creates its log directory before executing checks (`v24/ui/run_m4_checks.py:98-103`) and refuses an existing directory, an interrupted full run leaves a partial directory that cannot simply be reused. **Specify:** preserve and label partial run/archive output as incomplete; do not stage or treat a missing/partial receipt as evidence; retry only in a fresh directory; recheck the entry snapshot; and record the last completed stage, branch/commit, partial paths and handoff owner in the private record. Do not automatically delete partial evidence or restore the whole worktree.

### 11. Major gap in both baselines — a local ignored archive is not by itself durable, independently auditable delivery evidence

Both the export and plan reduce temporary-directory loss by copying evidence into ignored `prompt-exports/`. That preserves bytes on this workstation only. `origin/main` receives derived documentation and commit-message hashes, not the receipt/log bytes or the private execution record. Host loss, workspace removal, or another auditor cloning the repository still makes the claimed evidence unavailable.

This is an ownership and lifecycle gap, not a request to commit `prompt-exports/` or expand into a new evidence service.

**Required decision:** either explicitly accept “local private evidence only” as a documented delivery limitation, or name the durable handoff/backup owner and retention expectation before calling the result auditable. In either case, record who owns archive retention, who owns resume/handoff after STOP, and how an auditor obtains the private execution record and verifies its hashes. Do not claim remote independent auditability merely because a local ignored copy exists.

## Export or plan details that should *not* be restored

These are precise cases where code, the task, or the already-selected simpler design disproves or replaces baseline material:

1. **“No tests are in the manifest” is false.** `v24/ui/m4_source_manifest.json:4` includes `v24/session/*.py`, and `v24/ui/run_m4_checks.py:55-66` does not exclude test names. Expanding the current manifest yields 32 files, including `v24/session/test_session_verbs.py` and `v24/session/test_session_driver.py`. Plan §2.3 is correct; the first lane's contrary statement at export `:389` and the “mismatch necessarily means runtime” statements must stay rejected.
2. **The three-line W fix and “keep `test_real_entry.py` at W7” are wrong.** Closeout §6 assigns that file to W8 at `docs/plans/v24-session-control-m4-closeout-2026-11-06.md:682`; the service/driver/backend/test rows also span W2/W5/W7/W9 as derived in plan §2.5. The plan's full O5=B table matches the §6 Key-files mapping. Do not restore export `:1004-1005` or `:1599-1600`.
3. **The D1 correction is accurate and necessary.** `v24/session/service.py:897-899` keys by `(run["run_id"], registration, after)`, and `:936-938` shows that `registration` is `registration_generation`. Change closeout `:167` to the triple, keep projection dedup by `run_id`, and do not change code.
4. **The API section is an extension, not a retryability rewrite.** The master table still lists `session_busy` under steer and `provider_unavailable` under start with retryable=false at `docs/designs/v24-session-control-api-2026-11-05.md:762-765`; §6.1 `:772-774` extends their execution-infrastructure use. The plan's S4 text is accurate. Do not turn `provider_unavailable` itself into a retryable code or “fix” the master table in this documentation-only task.
5. **The C-23 residual is real.** `v24/session/store.py:623-629` says “one atomic write” and “file ... replaced only once,” while `:669-670` performs `_write_turns()` then `flush()`. Keep the per-file wording and ledger residual; do not edit the frozen docstring in this task.
6. **The export's `docs/`-reader scan and focused-rerun alternative are unnecessary under O4=B.** A complete 34-command run after all tracked document edits is the named simpler, stronger design. Do not reintroduce the first lane's uncertain `grep -ln 'docs/'` scan or an `incomplete` focused receipt as a substitute.
7. **A new receipt cannot repair missing or failed original evidence.** The first lane's fallback to a new receipt when W10 is missing at export `:622` weakens the fixed-SHA trust anchor. The plan correctly stops instead. Likewise, automatic restoration of source drift is correctly rejected; only classified, explicitly authorized recovery is possible.
8. **Optional JSON, focused-group, and “any non-ACCEPT goes fallback” branches are superseded, not omissions.** O1=A, O4=B and O3=A replace them. The critique above addresses only the inconsistent application of those rulings.

## Material questions to resolve before execution

1. **Review artifact:** will this sign-off critique be the authorized 35th committed path, or an explicitly tolerated uncommitted review-only file? This changes S0, staging and the final cleanliness check.
2. **Evidence durability:** is local ignored evidence sufficient for the intended audit claim? If not, who owns the durable handoff/backup and retention, and what is delivered to later auditors?
3. **Upstream movement:** which exact upstream path set may be rebased without new sign-off? If “disjoint from the 34 paths” is considered sufficient, the plan must still require the full post-rebase validation above; otherwise the simpler rule is to stop on any upstream movement and ask.

These questions materially change the path manifest, evidence architecture, or implementation order. They should be answered explicitly rather than left to executor judgment.
