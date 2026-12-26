# v25 M1/B1 r18g — restart prompt and durable checkpoint

2026-11-19, Asia/Shanghai. **User explicitly requested: wait for current child tasks, stop at a restartable point, leave a restart prompt. This checkpoint intentionally stops work. Resume only after the user resumes this session.** Both current pair tasks completed before root stopped. No reserve adoption, final lane render, signing, seal, PREPARE or new prefix/FULL launch at this checkpoint. **B1 UNVERIFIED; M1 INCOMPLETE.**

## Paste this on restart

```text
继续 v25 M1/B1 r18g 收尾。先读 docs/reviews/v25-m1-b1-r18g-resume-prompt-2026-11-19.md，按其中顺序读取 V4 交付和独立审查记录。工作树 /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d，分支 v25/m1-b1-closeout-2026-11-15，HEAD 324ca7396b7f72ce5de8555766162bed618a630f。

十批旧测试输出已验证归档；当前 source753/9b0680… 的七域资格已独立/root 接受。V4 prefix preview04 与24项终态故障控制已完成，但 V4 尚未独立复核，reserve尚未root采纳，正式 TARGET 不存在。不要重跑已完成控制、归档或已消耗的r18；不要继承旧prefix PASS。

继续与 pair CA903C7A-C813-41B0-90DE-760BACCF89E8（实施）和 5C5B0B9D-7087-44F6-928C-EB7F0EFC5037（独立复核）协作；先确认会话状态，再让复核侧审查确切 V4 delta。通过后 root 采纳 V4 reserve/accounting → 最终render及独立包审查 → 按签署说明更新candidate/lane/manifest/upstream → 一次PREPARE → 脱离前台shell的prefix启动。实际fresh prefix独立/root验收后才构建FULL1。原有2→4GiB修约和继续B1授权保持有效，无需重问。Chrome仓库外缓存清理尚未获批，不要删除。
```

## Workspace and immutable boundaries

- ROOT: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.
- Logical repository `pg-agent`; worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`.
- Branch `v25/m1-b1-closeout-2026-11-15`; HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Index observed empty; no commit/push.
- Approved Python `/Users/wxl/Projects/pg-agent/.venv/bin/python`, use `-I -B`.
- Source753 aggregate **9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15**. Root rehashed live source equal to QG2 before qualification acceptance.
- Frozen `v25/harness/m1_b1_regression.py` SHA **7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8**; final root checkpoint rechecked unchanged.
- No real provider/PG in bounded controls; no old consumed run retry; no `git add -A`, force push or incomplete milestone commit. Follow repository AGENTS.md: complete actual milestone tests → closure artifacts → explicit-path commit/push only. Do not switch/main-push by blindly applying the general main example to this branch.
- New source tests do not imply old regression source is disposable. Reclaimed files are independently cleared whole top-level historical output batches, not test source.

Aliases below are relative to ROOT:

- C = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01`
- REV = C/`dp2-v6/revisions`
- B = `prompt-exports/v25-r18g-e11-rss4-build-20261119-01`
- QG1 = REV/`r18g-e11-rss4-source-refresh-01/qualification`
- QG2 = REV/`r18g-e11-rss4-source-refresh-02/qualification`
- RG1 = REV/`r18g-schema-supplemental-rebind-01`
- RG2 = REV/`r18g-schema-supplemental-rebind-02`
- TARGET = REV/`r18g-e11-rss4-prefix-release-01` — **absent at stop**.
- P = B/`PREFIX-RENDER-REVIEW-04` — current unsigned physical preview; embedded TARGET paths are intentional. Do not run preview entries.

## Read first, in order

1. B/`PREFIX-TERMINAL-CLOSURE-HANDOFF-R18G-V4.md` — exact current correction, execution limitations, pins and restart interface.
2. B/`PREFIX-RESTART-CHECKPOINT-R18G-V4.json` — SHA **3ae7fcedd17b224175df94ab2068bea049500971ae86e9d2acefa4d12d532247**. Root verified checkpoint hash and42 direct pins at stop; this is delivery verification, not independent V4 approval.
3. `docs/reviews/v25-m1-b1-r18g-prefix-correction-reserve-independent-review-2026-11-19.md` — scoped V3 reserve PASS, terminal ordering defect; SHA **6bc470442bcbe0d625198ef56f0bd6318a164dd60e3c2e75ac173d508cbf8875**.
4. `docs/reviews/v25-m1-b1-r18g-prefix-signing-plan-2026-11-19.md` — actual PREPARE fields and acyclic signing sequence.
5. B/`PREFIX-FINAL-RENDER-CONTRACT-R18G-V3.md` — schema still applies, but use V4 helper/renderer/policy/evidence pins from V4 handoff, never V3 pins. The suggested preview04 output name in this old contract is already used: next optional preview must be a fresh name such as preview05.
6. `docs/reviews/v25-m1-b1-r18g-current-qualification-independent-review-2026-11-19.md` and QG2/`ROOT-SOURCE-QUALIFICATION-ACCEPTANCE-R18G.json` — completed source qualification.
7. `docs/investigations/v25-m1-b1-r18g-seven-legacy-packs-2026-11-19.md` — completed storage action, protected dependencies and pending external-cache question.

Older route/design investigation remains background, not current unresolved blockers: `v25-m1-b1-r18g-qualification-route-review-2026-11-18.md`, projection implementation/source qualification/fixture/domain45/domain7/RG2 reports. Some older reports are pinned and describe historical checkpoints; do not rewrite them to current state.

## Completed source qualification

Approved E11 lifetime RSS 2→4GiB changed exactly two suite constants plus normative §10. The production frozen-source projection was repaired with strict four-path handling:685 literal inherited rows,3 byte inverses,1 explicit numeric old-identity projection; no fabricated old numeric bytes. Added projection test and fixed one omitted fixture module in copy-adapter test. No further production changes were made in archival/prefix packaging work.

Actual retained evidence: targeted E11 low/high formal-bootstrap SQL15 each, namespace14, synthetic boundaries12+4 mutants; high observed≈2.35GiB. Post-write RSS branches remain static-only. REBASE04 PASS136 on current9b068. QG2 actual source/import/capture/check/R4 exit0 (R4 check_count1, not whole suite). Fresh W1 adapter02/equivalence03 exit0 on9b068; retains `whole_live_equivalence=false` and failed earlier attempts. Domain45/E11 historical behavioral reuse remains explicitly historical. RG2 has12 fresh wrapper checks,48 unchanged reader function/class bodies and15 production pins; old payload remains d817, synthetic FULL exit3 is not runtime PASS, missing timing UNKNOWN. Late RG1 inventories actually exist now.

Final immutable qualification files in QG2:

| File | SHA256 |
| --- | --- |
| QUALIFICATION-DOMAINS-R18G.json | 73dce46710c27b59f66b882e5815ae337f7496c8627289be48361c84231d2ea6 |
| FULL-SOURCE-QUALIFICATION-HANDOFF-R18G.json | 9009842ad15534ee217b40429605ed5bac9296b70d0c1e47169efdf391253317 |
| ROOT-SOURCE-QUALIFICATION-ACCEPTANCE-R18G.json | bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c |

The root receipt is4834B, accepts bounded source qualification only. Assembly creation-time false flags remain unchanged; later independent/root receipts supply the disposition. No package/prefix/runtime/B1 acceptance follows. Independent source review SHA `8dac1522821d543bb40f767ae5a61ec85a7e085ce4dfb39e7e767dbf15f777f9`.

## Completed archival — do not repeat

Three earlier batches plus seven newly completed batches: **14,904,152,064 expanded allocated bytes →1,543,550,326 archive bytes**, plus metadata. These sums are not a mathematical APFS reclaim claim. Existing `prompt-exports-archives/manage_archives.py pack` performed complete stream/file/metadata verification and source stability checks before removing expansions; all generations and receipts retained.

The seven most recent batches were W1 implementation02/03, final-combined-controls, driver-parity-compile-only, original-precheck-segmented02, A4-full-archive-resume04 and A4-archive-dependency-repair-preparation. B/`SEVEN-PACKS-SUMMARY.json` and per-pack directories hold exact receipts. A4 archived only its existing partial state: two present records matched; five binaries were already absent. B/`A4-PARTIAL-STATE-PREPACK-DISPOSITION.json` preserves that limitation.

Actual QG2 POSTPACK10 capture/check exit0; complete capture byte-identical to original QG2,753 source/1456 external/112 Python rows; capture SHA `02ad01e0f05dfa74b7340e9910557284ee05d7dba134a309222212bc7758f23b`. No affected input loss.

Retain A2 (three active external files), WP1-DP2 (reader directly opens APPROVED-DEPENDENCY-CONTEXT-v4.json), validation-preparation, I1, prepared Cargo/Python/tools, current campaign, consumed r18 attempts and archives. No subtree deletion or unqualified archive substitution.

Latest free observation before final report: **14,989,242,368 B**, not runtime admission. Prefix proposed admission14,142,492,672B currently fits; historical FULL1 admission16,436,834,304B still does not, and prefix itself will consume more disk. Recheck later, never lower guards to fit.

A pending async question asked permission to delete exactly `/Users/wxl/Library/Application Support/Google/Chrome/OptGuideOnDeviceModel/2025.8.8.1141` (4,269,944,832 allocated B; no accessible holder at the read-only check). **No answer received, no authorization and no deletion.** User's later “continue with pair agents” is not cache approval. Cache remained present at checkpoint. Do not touch Chrome profile/history/account data or other external paths. User can separately approve this exact regenerable cache or free capacity themselves.

## Current V4 package and controls

V1/2/3 renderers/previews remain immutable. V3 first added finite intent4096/receipt512/log262144/preflight-identity4096 caps and a dedicated noninheritable owner log, raw owner stdio DEVNULL, no inherited RLIMIT_FSIZE or added collector process.56 scoped controls actually passed; two early test-harness failures remain retained across the larger control history. V3 review found completion published before last terminal log/fsync; unchanged prefix reader could accept it despite subsequent log failure.

V4 fixes ordering only: terminal write →fsync →failed flag check →close →completion publication →exit2. No mandatory log IO after completion.47 accepted prefix functions/classes and complete reader bytes unchanged; original guardian cleanup retained. Source unchanged. **24 focused V4 checks pass**, injected write/short-write/fsync/close/failed-flag failures exit1 with no completion, clean synthetic path exit2 and zero post-publication IO. Two V4 control-harness failures (missing sha, then hashlib) retained; successful result03 is separate. No production entry or real guardian executed; no rerun of original56 needed.

| Artifact under B | SHA256 |
| --- | --- |
| PREFIX-RENDERER-R18G-V4.py | 1e452ec33ba4a9be2ce6b4541f68ef6a35225ab9128522dc3c92a2132c996677 |
| PREFIX-DETACHED-OUTPUT-R18G-V2.py | ad9bac58edaf87d65abb23042f448d56b97b3366a27aa93e3bca79c7b9083c09 |
| PREFIX-TERMINAL-CONTROLS-RESULT-03.json | bd93a22a161265780f22b4ba8bf74609a283e82e4205a07e89e3022c08db503c |
| PREFIX-TERMINAL-CONTROLS-EXECUTION-03.json | ac7729cf93e03150f892b5335619220fab03ee9fed4a4f20fac04ce752533228 |
| PREFIX-RENDER-REVIEW-04/DETACHED-OUTPUT-POLICY.json | f72f3067b68de717c8700c3503de995ce3b618d3fa2b593c1072cdb87f3abaa1 |
| PREFIX-RENDER-REVIEW-04/RESERVE-WRITER-EVIDENCE.json | 2d0158b965a07d7b01dc92107a3bcab8f6d0f6d1e04ad1c9ecc0393789cd1a72 |

P has28 files/449318 payload B. **V4 independent correction review not yet performed**: root stopped per user before dispatching it. Root verified only delivery/checkpoint pins, not a substitute independent verdict.

## Exact next steps on explicit resume

1. Confirm worktree/branch/HEAD, source freeze, actual TARGET absence and pair sessions. Use existing pairs via RepoPrompt agent_run steer; do not assume tool handles survived a restart. If a handle expired, inspect persisted sessions once and use supported resume/steer, not a repeated poll loop or duplicate agents.
2. Independent reviewer examines V4 helper/validator ordering, RESULT-03 and exact preview04 pins. Preserve original rejection report; write a new small correction disposition. No broad re-investigation or rerun of unaffected tests.
3. After that review, root explicitly adopts current V4 reserve policy and writes real accounting/disposition files outside TARGET. V3 schema applies with **V4 pins**. Logical policy target is TARGET/DETACHED-OUTPUT-POLICY.json, size2803/mode384/SHAf72f…; renderer memory resolves this before final render. Do not try to open absent logical policy as an already-materialized input. Numbers: payload168787968 +metadata15060992 =R183848960, delta548864. Four rows fully charged at both F checks, conservative policy not APFS theorem. B/PREFIX-CURRENT-DEVICE-01.json (873B/SHA b4904f30211e3950d44b329b2cbf3ab40df97c798a606a828213cfdff5a217d7) proves same APFS/device16777231, not current capacity admission. No1MiB per-file floor follows from f_bsize.
4. Invoke exact V4 `render --reserve-disposition <real absolute receipt> --reserve-sha256 <actual sha>` with approved Python -I -B. Optional preview uses fresh preview05. No old mains. TARGET is one-shot new unsigned materialization; no run/preflight/ROOT-RELEASE yet.
5. Independent final technical package review. Root signs envelope-only transition per signing note: candidate →lane →manifest →upstream; external root approval pins closed result outside manifest. Preserve unsigned reviewed snapshot; do not create circular review/manifest references or substitute package review for control_delivery SHA.
6. Fresh device/input/free-space/PGNONE checks; exact14-key spec environment. PREPARE once, repo root, `--root-inputs-sha256 <final upstream digest>`. Do not precreate preflight-01 or ROOT-RELEASE. PREPARE actual output supplies release digest.
7. Only after package readiness launch via reviewed detached launcher, start_new_session/DEVNULL, immediate return; never hold owner in foreground timeout call. Monitor exact new guardian heartbeat/terminal evidence. Actual prefix expects diagnostic exit2 and278 commands/23 compile-prefix, PG unused; not B1 PASS. Obtain original independent/root prefix acceptance before new FULL1.
8. Build/review fresh FULL1 using current qualification and **actual fresh prefix acceptance**, honest retry_of r18f failure history. Space remains a blocker; no unapproved host cleanup. FULL1/FULL2 validator plus independent acceptance and complete closure docs precede any milestone commit/push.

## Pair sessions at stop

- `CA903C7A-C813-41B0-90DE-760BACCF89E8` — implementation, **Completed**. V4 delivered and stopped; no reserve adoption/final render/signing/PREPARE/launch.
- `5C5B0B9D-7087-44F6-928C-EB7F0EFC5037` — independent review, **Completed**. Last deliverable signing plan; V4 review still pending.
- Earlier `F2612988-D07B-4608-A910-7C3055331515` — seven-domain assembly, **Completed**, no further task.

No background prefix/FULL was launched by this work. All shell jobs started by root in this continuation were collected. Root waits for the user's future explicit resume; do not auto-start work from reading this checkpoint alone.
