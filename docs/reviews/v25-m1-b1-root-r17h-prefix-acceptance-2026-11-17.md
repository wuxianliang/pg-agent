# r17h root prefix-gate acceptance — 2026-11-17

Decision: **ACCEPTED for the r17h prefix gate.**
Opportunity: `C01-PREFIX-R17H-REPLACEMENT-01` (consumed, one attempt, retry forbidden).
Revision: `r17h-source-refresh-01`.
Authority: root-coordinator acceptance after independent audit.
HEAD: `324ca7396b7f72ce5de8555766162bed618a630f` (unchanged; no Git write by this decision).

This acceptance covers the prefix gate only: the single diagnostic prefix attempt,
its 278-command boundary, its resource/cleanup envelope under the 2026-11-16
sampled-RSS 4 GiB amendment, single-attempt integrity, and the absence of
A4/PG/provider/carrier/Git action. It is **not** a business-suite PASS, **not**
FULL1 acceptance, **not** B1 release, and **not** M1 completion.

## Independent audit

A fresh pair agent that neither implemented nor ran the prefix produced
`docs/reviews/v25-m1-b1-r17h-prefix-resource-cleanup-independent-audit-2026-11-17.md`
(`92570395…`) and its machine receipt. Its original strict verdict was FAIL with
four blockers. Two bounded follow-ups resolved them:

| Original blocker | Final disposition |
|---|---|
| Eight live files no longer matched the historical index | `NON_BLOCKING_STALE_STATIC_INDEX_DEVIATION` — the historical index is the unsigned/pre-repair stage; the current eight bytes match admission-02, the 32/32 signed verification, and the signed mirror. The index must not be rewritten. |
| Serialized rows omit the foreground-parent RSS projection | `NON_BLOCKING_RECONSTRUCTIBILITY_LIMITATION` — the recorded aggregate already includes the parent; adding the projection again would double-count it. Peak `3,366,780,928 B` leaves `928,186,368 B` under 4 GiB. |
| Four journal directories had group/other bits | `NON_BLOCKING_INTENTIONAL_FIXTURE_MODE_DEVIATION` — deliberate journal-permission fixtures (0750/0701/0777/0755) containing only fixed 160-byte non-sensitive records or an empty directory, behind 0700 parents. |
| Git index differed from the pre-run pin | `NON_BLOCKING_POST_RUN_INDEX_CACHE_REFRESH_OBSERVATION` — index mtime `03:31:25Z` is ~96.7 s after run end `03:29:49Z`; cached diff empty, HEAD and refs unchanged, consistent with stat/untracked/fsmonitor cache refresh. |

Final independent verdict: **PASS**, `blocking: []`, `root_acceptance: false`
(addendum-02: `93aabfc8…` report, `f6f176d9…` receipt).

### Sampled-RSS residual

The amendment states verbatim: "Sampling remains a sampled-RSS control, not a
hard allocation limit or a guarantee between samples." All 4,753 samples are
`<= 4,294,967,296 B`; the peak includes the foreground parent. The absence of a
continuous between-sample bound is therefore a documented limitation of the
approved control, not an observed exceedance and not a separate acceptance
criterion. This is the one residual the root decision accepts knowingly.

## Accepted evidence

- Terminal: exit `2`, empty stderr, 4,353.846 s, canonical
  `DIAGNOSTIC_PREFIX_ONLY_NOT_ACCEPTANCE`, reason `b1_a2_memory_prefix_stop`.
- Boundary: 278 sealed prefix commands, 23 compile-prefix commands, A2
  `0dad4f44…` (20,450 B), A3 `c299f598…` (90,307 B), final observation
  `prior-after-a4-before`, both A2/A3 seals.
- No A4/PG: `a4_started=false`, `pg_completed=false`,
  `fixture_launch_attempted=false`; PG owner `RETURNED_UNUSED`.
- Resource: peak owned RSS `3,366,780,928 B` (margin `928,186,368 B`), old
  3 GiB ceiling exceeded by `145,555,456 B` under the 4 GiB amendment; peak
  scratch `4,676,038,656 B` < `5,905,580,032 B`; peak tree entries `32,579` <
  `250,000`; minimum free `15,255,773,184 B` > `13,958,643,712 B`; inner peak
  `475,922,432 B`.
- Cleanup: group `GONE`, leader reaped, `errors=[]`, `abort=false`, no surviving
  matching processes or launchd jobs, temporary cwd removed, evidence retained.
- Single attempt: exactly one `run-01`, one one-shot execution authorization,
  retry forbidden and no replacement opportunity.

Pins (full list in the JSON): `PREFIX-R17H-RESULT.json` `bb6f655e…`,
`VERIFY-SIGNED-R17H-RECEIPT.json` `b824d820…`,
`ROOT-PREFIX-R17H-EXECUTION-AUTHORIZATION.json` `f1ec8196…`,
`PREPARE-R17H-CONFIRMATION.json` `655b2ce4…`,
`lanes/prefix/ROOT-RELEASE.json` `3504fadb…`.

## What this unlocks — and what stays locked

- **Unlocked:** FULL1 only for a **separate root dispatch** after this acceptance.
  That dispatch must rebind this acceptance and the independent audit into the
  FULL1 predecessor chain without altering historical/signed bytes, obtain its
  own single PREPARE admission, and run exactly one PREPARE.
- **Still locked:** FULL1 execution (a further explicit root authorization is
  required after the PREPARE result/confirmation), FULL2 (locked behind a fully
  accepted FULL1), B1 release, M1 completion, and any production authorization.
- **Forbidden:** any retry or replacement of the consumed r17h prefix
  opportunity; rewriting the historical `EVIDENCE-INDEX` or signed/repair
  receipts; any Git write.

If new retained evidence contradicts the audited facts, this acceptance is void.
