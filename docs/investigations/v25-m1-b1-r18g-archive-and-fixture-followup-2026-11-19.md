# r18g archive and fixture follow-up

Status: **three verified archives complete; fresh W1/source/capture/R4 passed; final domain and lane handoff pending. B1 UNVERIFIED, M1 INCOMPLETE.** User authorized reclaiming obsolete test output and continuing closeout. No new lane, PREPARE, FULL, PG/provider, commit or push occurred in this follow-up.

## Reclaimed historical test outputs

The finite successor-consumer review is `docs/reviews/v25-m1-b1-r18g-archive-eligibility-2026-11-19.md`, Appendices A–C. Historical qualifier/timing helper mains are not scheduled; current source-based W1, QG capture/check and new reader controls replace their active consumers. Historical result pins are retained as historical evidence. Any new expanded-file consumer requires restore/review first.

For each exact top-level directory below, the coordinator streamed the existing tar/zstd format to a counting drain without writing an archive, rechecked fresh lsof quiescence and output headroom, then ran the existing `prompt-exports-archives/manage_archives.py pack`. Exit0 means full compressed-stream/file/metadata verification completed, source exact-set/stability was checked, and only then the expanded directory was removed. New archive, manifest, verification and disposal receipts are retained; no subtree was discarded and no prior generation was overwritten.

| Top-level directory under prompt-exports | Original allocated B | g0001 archive B | Archive SHA256 |
| --- | ---: | ---: | --- |
| v25-m1-recovery-r5-current-entry-preparation-20261113-01 | 4544274432 | 516108563 | de8cdb8c690b50d897ec03ee44a5e1b9d4e8b57c5676969442bda2d70525bbd2 |
| v25-m1-recovery-r5-current744-preparation-20261113-02 | 2801917952 | 421836601 | 920dcaa3c8e91477ad60286a799797062b0175eaf6653c982d510297146e804a |
| v25-m1-all284-diagnostic-20261113-01 | 2265206784 | 296762777 | 819261711246649c790ab87701dc217cf7b94b78c6070decc2c9fee1df76d28e |

Totals: 9,611,399,168 allocated bytes in the three original expanded trees; 1,234,707,941 compressed archive bytes, plus manifests/receipts. These sums are not a promise of physical APFS reclaim. Observed free space rose from roughly 2.18 GB before the first pack to 10.73 GB after the third, with host activity between samples. New W1 evidence subsequently used about 524 MB. FULL1 admission still needs the applicable fresh reserve and free-space check; historical total was 16,436,834,304 B.

Evidence is in `prompt-exports/v25-r18g-e11-rss4-build-20261119-01`: `*-STREAM-SIZE.json`, `PACK-*-INTENT.json`, stdout/stderr and execution records. All archive bytes/SHA matched the pre-pack non-writing streams. Real post-three-pack B1Inputs capture/check passed and exactly matched the pre-pack capture, recorded in QG1 `POSTPACK3-CAPTURE-EXECUTION.json`. Validation-preparation, A4-resume, prepared tools, consumed r18 lanes and archive generations remain retained. No Chrome cache was changed and no process was stopped.

## Fresh W1 uncovered a missing fixture dependency

The first new adapter execution passed A4, then B1 failed at import with `ModuleNotFoundError: v25.harness.m1_b1_e11_preflight`. The module already existed and was directly imported by the production A4 source-controls adapter; the test's explicit private fixture list omitted it. The only source correction adds `'m1_b1_e11_preflight'` to `v25/tests/test_b1_a4_copy_adapter.py:39`. Removing that unique insertion reconstructs the old test exactly: 20975 / `8416c57e0fd03938be8b42c003121a044b719421537e3fa5d8e6ddd0fa85e1f1`. Current test: 20998 / `664e6beb4907849f316218b25e22af72cdeb1139618479cbb2bcff546edd472b`. Independent domain7 review §6 confirms necessity and scope.

Production adapter, preflight, suite, resolutions and frozen regression are unchanged by this follow-up. Regression remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`.

The second private W1 runner passed adapter, then equivalence failed while constructing fixture image provenance: its clean PATH omitted the installed `uv`, so `shutil.which('uv')` returned None. No PG fixture started; terminal cleanup was clean, with no resource/monitor failure. The third private runner uses the actual approved lane PATH `/Users/wxl/.local/bin:/usr/bin:/bin`. It reuses the second run's actual successful adapter receipt and executes only equivalence afresh. This is a launcher environment correction, not a product change or a relabelled failed run.

Both failed attempts remain under QG1 `w1-copy-equivalence` and `w1-copy-equivalence-02`. Successful receipts are QG1 `W1-COPY-EQUIVALENCE-R18G-03.json` (adapter attempt02, equivalence attempt03). The report explicitly retains `whole_live_equivalence=false`; actual producers plus bounded assembly comparison are the qualified scope.

## Current candidate and evidence

Current source: **753 rows / `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`**. Relative to prior d817 candidate, exactly one test row changes, 752 remain equal. Production hashes do not change. Prior d817 receipts remain valid historical executions, not current-source executions.

- New `REBASE-CONTROLS-04.json`: actual PASS136 / exit0 on current source.
- QG2 source qualification: actual isolated closure, formal B1Inputs capture/check and original bounded R4 exit0.
- Fresh adapter and equivalence: actual exit0 on current source, `PASS_FRESH_BOUNDED_COPY_EQUIVALENCE`.
- QG2 `FIXTURE-CLOSURE-DELTA.json`: exact one-insertion inverse and preserved failure pin.
- QG2 `E11-IMPACT-REBIND-R18G.json`: immutable 137-member targeted seal, same E11 writer behavior, explicit old execution identity; no claim of a final-source high-memory rerun.
- QG2 `W1-CURRENT-SOURCE-HANDOFF.json`: joins current source/capture, exact fixture delta and actual W1 result.

QG1 = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18g-e11-rss4-source-refresh-01/qualification`.
QG2 = same revisions root, `r18g-e11-rss4-source-refresh-02/qualification`.

Remaining: current-source domain4/5 impact dispositions, final reader identity/schema wrapper rebind and independent joins, exact seven-domain handoff, further storage headroom, then fresh prefix/package review and one-shot execution. Passing these bounded controls does not award B1 acceptance. Milestone commit/push remains gated on the complete acceptance chain.
