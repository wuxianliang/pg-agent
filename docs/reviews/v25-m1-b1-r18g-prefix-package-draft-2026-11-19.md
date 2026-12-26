# r18g fresh prefix package — concrete unsigned V3 handoff

2026-11-19. **Concrete renderer and bounded controls complete; reserve adoption and independent package acceptance pending. NOT READY FOR PREPARE/LAUNCH. B1 UNVERIFIED; M1 INCOMPLETE.** Source qualification has now been independently/root accepted. The new prefix is a fresh source-qualified package, not inherited/relabelled r17h prefix PASS. This task executed no seal, PREPARE, launch, provider/PG/build, production test suite, stage or commit, and modified no production source. Existing user authorization covers routine rendering and the later reviewed one-shot dispatch; the remaining gates below are technical inputs/reviews, not another permission request.

## Current concrete deliverable

ROOT = `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`, branch `v25/m1-b1-closeout-2026-11-15`.

B = ROOT/`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`.

REV = ROOT/`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`.

QG2 = REV/`r18g-e11-rss4-source-refresh-02/qualification`.

TARGET = REV/`r18g-e11-rss4-prefix-release-01`; L = TARGET/`lanes/prefix`. **TARGET remains absent.**

Current P = B/`PREFIX-RENDER-REVIEW-03`: **28 files,442232 B**, concrete PREPARE/validator/launcher/spec/reader/manifest/upstream plus dependency and reserve-policy files. Embedded paths intentionally name the final TARGET; preview-local path mapping is for review only. Root candidate, run, package and runtime authority remain false. No run-01, preflight, ROOT-RELEASE or seal exists in the preview.

The authoritative implementation/input contract is B/`PREFIX-FINAL-RENDER-CONTRACT-R18G-V3.md`; earlier draft schemas are superseded. V3 supports accepted-reserve attachment and exclusive final unsigned rendering. Actual final reserve attachment/render has not executed because the adopted reserve receipt is still absent.

| Artifact under B | Bytes | SHA256 |
| --- | ---: | --- |
| PREFIX-RENDERER-R18G-V3.py | 50392 | `c5c37535217c7e71cb8736f627e8819044c6b87307269a3c321e496b5bfb7cc5` |
| PREFIX-DETACHED-OUTPUT-R18G-V1.py | 5487 | `0bbbefd920749100d6f858b2811ba2129b35c723a1aaf0adf9be15d4da7d85b5` |
| PREFIX-RENDER-PREVIEW-EXECUTION-04.json | 1612 | `3319e65d370ea8302b14eda36c4f2656cbe1d26777546a3387b822fdf889aa27` |
| PREFIX-BOUNDED-CONTROLS-RESULT-02.json | 20887 | `0aba8589b187c8b9e3d155c119f942f9c93a9d1e9b81f89ba4f84fa3bae64437` |
| PREFIX-BOUNDED-CONTROLS-EXECUTION-02.json | 956 | `e876585afa510f9327b8f89da2657b91114a615edf1486da9bca7cef8d01f4fd` |
| PREFIX-FINAL-STATIC-SNAPSHOT-01.json | 11383 | `5e4a046d59886acefb3ea1c4e8a42f2b497e4dd6998657867211760af92d6ec8` |

Snapshot verified all31 original co-resident files unchanged; task private payload before final Markdown was2270379 B, well below20 MB. Private outputs use0600 files/0700 directories. No real run/evidence trees were copied. Consumed r18, historical attempts and WP1 are retained.

## Delivered qualification and retained reader obligations

Source remains **753 rows / `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`**. V3 actually re-enumerated live source and matched the entire QG2 identity while rendering. Fixed input pins:

- QUALIFICATION-DOMAINS-R18G.json: `73dce46710c27b59f66b882e5815ae337f7496c8627289be48361c84231d2ea6`.
- FULL-SOURCE-QUALIFICATION-HANDOFF-R18G.json: `9009842ad15534ee217b40429605ed5bac9296b70d0c1e47169efdf391253317`.
- ROOT-SOURCE-QUALIFICATION-ACCEPTANCE-R18G.json:4834 B / `bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c`.
- Source independent review: `docs/reviews/v25-m1-b1-r18g-current-qualification-independent-review-2026-11-19.md`, `8dac1522821d543bb40f767ae5a61ec85a7e085ce4dfb39e7e767dbf15f777f9`.

V3:185 checks the actual delivered schema, seven domain IDs/order and source joins. Assembly acceptance flags remain false; only the separate root receipt grants bounded source qualification. Package/runtime/launch/new-prefix/B1 acceptance remain false. E11 historical execution and W1 whole-live limitations are preserved.

V3:438 uses the actual accepted r17h prefix reader dependency `REV/r17d-release-01/prefix/prefix-reader-v4-4gib.py`. Only VERSION, SOURCE_PINS and INPUT_IDENTITY_REFERENCE_PIN change; **all47 functions/classes and recipe checks/common remain byte-exact**. RG2's FULL body is not widened into prefix. Current RG2 reference/capture and identical resource helper are joined, while original prefix-only entry, diagnostic exit2,278 commands,23 compile, missing worker source handling, no-consume/no-PG and failure predicates remain intact.

V2/V3 correct two readset findings: preserve the union of all27 original source-validator paths plus reader paths (V3:585), and generate a real AUDIT-TOOLS-MANIFEST-R18G.json. A dedicated PACKAGE-COORDINATION.json replaces the mislabelled source review as coordination input; generated PREPARE:319 now uses the same upstream coordination pin. Historical tuples remain provenance rather than being recursively re-stamped as current acceptance.

## Exact HOME discrepancy and implemented minimum correction

Both retained specs are one-line JSON files:

- REV/`r17h-source-refresh-01/lanes/prefix/LITERAL-SPEC.json:1`, pointer `/expected_worker_environment/HOME`, was `…/lanes/prefix/owner-home`.
- REV/`r18f-full1-release-01/lanes/full1/LITERAL-SPEC.json:1`, same pointer, was `…/lanes/full1/owner-home`.
- Their expected worker XDG values also used owner-home. Outer `/environment/HOME` correctly used owner-home.

Actual production behavior: `v25/harness/m1_b1_outer.py:1122` initializes worker env; `:1126` sets `home = store.path / 'python-home'`; `:1127`–`:1129` create private home/config/cache/data; `:1130`–`:1132` set HOME/XDG/environment values. `:921` adds V25_B1_GUARDIAN_ROOT from the guardian store path. No production change was necessary.

| JSON pointer | Naively relocated old value | Implemented P/lanes/prefix/LITERAL-SPEC.json:1 |
| --- | --- | --- |
| /expected_worker_environment/HOME | L/owner-home | L/run-01/guardian/python-home |
| /expected_worker_environment/XDG_CONFIG_HOME | L/owner-home/config | L/run-01/guardian/python-home/config |
| /expected_worker_environment/XDG_CACHE_HOME | L/owner-home/cache | L/run-01/guardian/python-home/cache |
| /expected_worker_environment/XDG_DATA_HOME | L/owner-home/data | L/run-01/guardian/python-home/data |

Outer environment retains exactly14 owner-home keys; worker has exactly15 keys including L/run-01/guardian. Other values, including PATH, are preserved. Worker HOME/run-01 are not precreated. Old prefix PREPARE:123–125 only scanned/recorded expected worker env; old validator:56,83,97 used the actual outer env. New guards explicitly check both contracts and embedded spec pins. This implements the coordinator-accepted minimum template correction.

## Independent findings addressed by V3

Review of preview01: `docs/reviews/v25-m1-b1-r18g-prefix-preview-independent-review-2026-11-19.md`, SHA `c26dab0fac173dd5eeaa1d1497a2b52314ea4850fde08998672106b2041240d9`, **CHANGES REQUIRED**, remains unchanged. Its reserve/package acceptance was withheld; the following work is not a claim that a reviewer has now accepted it.

V1 renderer remains40585 B / `96c540b36367ec60385898f4b3c1669fcca4a7e6718d69e1384283519efbd58b`, exactly matching preview01's recorded renderer pin. V2 remains44087 B / `6b8bfb3b2452a2f5def4dbc3dfb68f0996ae0d867bf5fb8ff4a9ead3299aa0cc`, matching preview02. V3 and preview03 are new files, not mutations of executed versions.

The helper's exact implementation anchors are B/PREFIX-DETACHED-OUTPUT-R18G-V1.py:11 (caps),:20 (preencode),:28 (exclusive JSON write),:40/:50 (sole bounded log writer),:63 (progress),:76 (diagnostics),:94 (startup/terminal boundary).

Generated launcher:160 writes bounded intent;:161 uses DEVNULL for raw owner stdout/stderr, preserving one Popen/start_new_session/close_fds;:163 writes bounded receipt. No raw log fd reaches owner or guardian. Owner entry holds one non-inheritable descriptor for launch.log. Validator:303 preserves ordinary progress fields/schedule through the bounded logger;:314 is the original finish_group cleanup;:358 rejects logger failure before prefix completion. Startup/import/preflight errors are recorded at the owner_entry boundary; progress overflow is a named AssertionError subtype handled by the original cleanup path. Terminal/diagnostic exhaustion is nonaccepting. There is no collector, RLIMIT_FSIZE, rotation, retry or production writer modification.

Intent cap4096 B; receipt512 B; log262144 B. Progress caps512 B and482 records; diagnostics8192 B; worst combined254976 B. A conservative normal progress serialization using the three longest historical command labels, signed31-bit PID and existing wall budget is225 B. Actual runtime still enforces the exact byte cap; this is not a live progress trace. Missing log evidence from failure before the helper can open it remains nonaccepting, not silently successful.

PREPARE:230 measures F;:322 rechecks inputs;:326 materializes capped4096-B process identity after F. That shifted record is **explicitly charged**, in addition to the three detached outputs. Intent is before validator F; receipt can race after F; log continues growing. All four allowances are conservatively retained at both F checks.

## Exact reserve proposal and missing input

| Component | Proposed bytes |
| --- | ---: |
| Historical payload, unchanged | 168787968 |
| Historical metadata | 14512128 |
| New intent / receipt allowances | 8192 + 8192 |
| New bounded log allowance | 524288 |
| Shifted preflight identity allowance | 8192 |
| **Positive total ΔR** | **548864** |
| **New metadata / total R** | **15060992 / 183848960** |
| **Required actual F** | **14142492672** |

Per-file allowance is twice4096-rounded logical cap. This extends the review's540672-B three-output proposal by8192 B for the shifted PREPARE record. It is an explicit **APFS allocation/free policy requiring independent/root adoption**, not an APFS theorem or fresh measured allocation/free bound. Same device16777231, existing parent directories, one exclusive file, no new per-output directories/clones/hardlinks/xattrs, inode/directory/COW assumptions and larger applicable floors are explicit. Unjustified/exceeded allowance means REJECT/UNKNOWN, not acceptance. Baseline6GiB remains excluded;23 unchanged writers justify source-writer ΔR0 only. No new APFS allocation probe was executed.

| Current P artifact | Bytes | SHA256 |
| --- | ---: | --- |
| DETACHED-OUTPUT-POLICY.json | 2703 | `a1ca9aa1b12dd105a670753e6b9bcdd1d31a24d5e5a16f782255613f53974e33` |
| RESERVE-WRITER-EVIDENCE.json | 15583 | `d7f4ef9e67ef2c2eb54671821276aff1e9189fbb541c2a42954ec9f621181622` |
| lanes/prefix/LITERAL-SPEC.json | 134190 | `9866b7dd80e09f45b8d58e9ae768f35462ca7d3b0da40e71bcf095af74a50dff` |
| lanes/prefix/PREPARE.py | 25951 | `172335de98d3ae8750c7fa307875b8709769fa877228f26965b7fd2502c0f246` |
| lanes/prefix/ROOT-OWNED-VALIDATION.py | 28637 | `022e5790e0f83927b8e727c59f1ecfca82f301351d1e7829858e1ff2dd617da7` |
| lanes/prefix/LAUNCH-DETACHED.py | 7813 | `87a86ed0e2b227ee87e3c052321775e0d408cddbe9823fedbb2dcb9118dc3467` |
| lanes/prefix/PACKAGE-MANIFEST.json | 8394 | `5003253faa531ba950f964cfe534d41901b3d26bf6e86c70074816ad41260e32` |
| lanes/prefix/UPSTREAM-INPUTS.json | 4074 | `316b9d642bdb4acd97e943be2954c46f33622ec20a79575c0f7c507dff1d5b5b` |

**Only missing render input:** actual accepted `r18g.prefix-reserve-disposition.v1` receipt and exact SHA. B/PREFIX-FINAL-RENDER-CONTRACT-R18G-V3.md lists its complete enforced schema, required current-device/review/accounting pins, positive floor and policy/evidence joins. V3:241 rejects a missing/unaccepted disposition, wrong source/device, ΔR0 for the proposed package, absent policy adoption or uncharged PREPARE stage. The source-qualified wrapper is generated by V3 and is not a further producer blocker.

Reserve-policy review must pin immutable policy/helper/renderer/evidence/controls, not a downstream package containing its own receipt. Policy and writer-evidence bytes do not depend on the receipt. Final package review then pins the rendered package separately; this avoids circular report pins.

## Actual scoped controls and downstream steps

**56 scoped controls passed**, via B/PREFIX-BOUNDED-CONTROLS-R18G-V2.py. They cover syntax, new-package JSON/manifest pin closure, executed renderer preservation,47 exact reader bodies, recipe obligations, all original source-validator paths, actual prefix entry/worker predicates, JSON cap refusal before inode creation, exact-cap writes/one-shot refusal, log count/diagnostic caps, actual extracted cleanup AST with stubbed process IO, startup error and diagnostic exit2, DEVNULL/no inherited RLIMIT, HOME, one-shot PREPARE structure, coordination consistency, reserve arithmetic, existing-output refusal, missing-reserve render refusal, and12 memory-only semantic guard mutations. Synthetic accepted-shape fixtures never became files or receipts. No generated runtime entry or production tests were executed.

The first control script failed with NameError for an omitted synthetic argv stub while exercising cleanup; V1 script, scratch and EXECUTION-01 remain unchanged. Corrected V2 used a fresh scratch directory; its RESULT-02/EXECUTION-02 are the actual successful result. This is not an APFS measurement, actual guardian execution or independent package acceptance.

Remaining concrete sequence:

1. Independent/root adopts the current reserve policy (or a larger justified allowance), supplies its actual receipt/device evidence. No further source qualification input is missing.
2. Invoke unchanged V3 with `preview --out <new B/PREFIX-RENDER-REVIEW-04> --reserve-disposition <absolute receipt> --reserve-sha256 <sha>` or `render --reserve-disposition <receipt> --reserve-sha256 <sha>` from ROOT using approved Python `-I -B`. `render` creates TARGET once, unsigned. Neither command seals/prepares/launches.
3. Independently review the final concrete package. Root then issues technical package/run authority and closes downstream pins in order: candidate → lane → manifest → upstream; any changed spec requires validator → launcher → owner closure as well. V3 intentionally does not implement signing/sealing.
4. Fresh source/input/device/free/PGNONE admission and the already authorized one-shot PREPARE/detached PREFIX_ONLY invocation occur in a later task. Actual fresh prefix acceptance is still required before FULL1. FULL1 space readiness is not inferred from prefix admission.

