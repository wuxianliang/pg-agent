# v25 M1 B1 r17h coordination

Revision: `r17h-source-refresh-01`
Status: the single prefix execution is consumed and reached its designed
diagnostic terminal; the lane is NOT accepted, not retryable, and FULL1/FULL2 are
locked. B1 remains UNVERIFIED and M1 remains INCOMPLETE.

## Observed failure

The r17g prefix lane was consumed by `numeric_source_drift` after 3,442.8 s
(34/35 numeric inputs matched; only `v25/harness/m1_reference_os.py` had drifted).
The r17g opportunity is consumed and retry-forbidden; r17h is a replacement, not
a retry.

## Source refresh

The numeric vector was re-frozen under the separately authorized
`C01-NUMERIC-R17H-FREEZE-01`, producing aggregate
`1a68e6a05d6353754f694a33553959f1d76e0e81259dc5751c982848a4a390f9`
(750 rows; one changed row, the vector).

`r17h-source-refresh-01` re-renders the prefix/FULL1/FULL2 static candidates and
re-runs the fresh `B1Inputs.capture` plus the unchanged bounded R4 predicate.
No capacity receipt was re-rendered; per-lane reserve is unchanged and `delta_R=0`.

## Independent review

`docs/reviews/v25-m1-b1-r17h-source-refresh-independent-review-2026-11-17.md`
(`e63169cb3b928bf60ed117998e5cbaf3fdabd7e87ee866d6adfe9df3ef4fed53`) returned
**ACCEPTED** with `blocking: []` for the UNSIGNED static candidate only. It
independently recomputed all 750 source rows, the 112-row closure, the real
capture, the bounded R4 receipt, every lane pin, the frozen control, and the
protected-tree/Git invariants.

## Allocation, signature, reserve repair

Root allocated `C01-PREFIX-R17H-REPLACEMENT-01` as a replacement, not a retry,
after the independent review. The allocation authorized the offline signature
only, with every release flag false.

- Allocation: `ROOT-R17H-OPPORTUNITY-ALLOCATION-03.json`
  `f08de393587b80c92caac594e836b2678769cd121ad72dbc92ec56d96cedf832`.
- Signature: `SIGN-R17H-RESULT.json`
  `d2e9cbc6ad8209ae355ccf7b9f077c011a178b111f42104ecffcf6f0b960e211`,
  `R17H_PREFIX_RELEASE_SIGNED`; signed bytes mirrored under `signed/prefix/`.
- Reserve-stage repair: `REPAIR-R17H-RESERVE-STAGE.json`
  `8b8ed80e0d210fc01bf86769e492ac97465bb0f11b0c477a1a83554b5d4cce92`;
  `reserve.stage` moved to `prelaunch` so PREPARE and
  `ROOT-OWNED-VALIDATION` accept the signed release.
- Re-signed release admission: `ROOT-PREFIX-R17H-RELEASE-ADMISSION-02.json`
  `ae418e90029fd9fc00710135efb7dd1f10f5f08abb7d3a9522c940e8143ebe29`.
- Signed verification: `VERIFY-SIGNED-R17H-RECEIPT.json`
  `b824d820db9469bf3eb2e6d39d6894752232d3cf0136c481a8cf9271462d0162`,
  `PASS`, 32 pin checks, all release/execution flags false.

## PREPARE

A separate explicit root answer authorized the single r17h prefix PREPARE
(`ROOT-PREFIX-R17H-PREPARE-ADMISSION.json`
`c40bdaf02f730e5b2a4f1346a0efd43603ff853a19648980bf7c665925c7521b`).

`PREPARE-R17H-RESULT.json`
`6b974b4696504db4ebf97a78ba7c89d70c5ba817dd8c42fe4f0076f1c42ed234`
records `PREPARE_SUCCEEDED`: exit 0, 3.092 s, empty stderr,
`prepare_attempt_consumed=true`, `launch=false`, `run_01_exists=false`.
The fresh preflight is `lanes/prefix/preflight-01/FROZEN.json`
(22,201 B, `066db69518939456ee3bcbfc3e80a600128ce17cfa99e5c10321db344d18bee6`);
`lanes/prefix/ROOT-RELEASE.json`
(2,908 B, `3504fadbb179767b88310beaaa10c22f4875ae5b96e921f4734a1e473a40eeb4`)
now pins the fresh freeze and retains `root_run_release=true`,
`root_final_candidate_release=true`, `production_authorized=false`.
External scope at PREPARE: 1,443 transition files, 2,898 epoch rows, 8 packages.

## Confirmation

`PREPARE-R17H-CONFIRMATION.json`
`655b2ce424121b1ea4c598514d413b2f69de5546368cd82d014821c61b0e8764`
independently re-reads the entry result, stdout, freeze, release, signed literal
spec, source aggregate, and run-01 absence: `PREPARE_CONFIRMED`, `blocking: []`.
No lane, PG, provider, carrier/launchd, or Git write was performed.

## Prefix execution

A separate explicit root answer authorized the single prefix execution
(`ROOT-PREFIX-R17H-EXECUTION-AUTHORIZATION.json`, 1,360 B,
`f1ec8196a6dcc5ab7dc285f26a815a873247ddfd72c1e3f8ca345c9ea3b19299`; one-shot,
retry-forbidden, pinning release `3504fadb…` and confirmation `655b2ce4…`).
`RUN-PREFIX-R17H.py` launched exactly one validator run.

`PREFIX-R17H-RESULT.json`
`bb6f655ee24fabdfa75e007bf4b414045cf3325e5dd1f1cc963f830e1c06d195`
records exit 2 after 4,353.846 s with empty stderr. The canonical terminal is
`DIAGNOSTIC_PREFIX_ONLY_NOT_ACCEPTANCE` (`b1_a2_memory_prefix_stop`): 278 sealed
prefix commands, 23 compile-prefix commands, both A2/A3 seals and the
`prior-after-a4-before` boundary, and no A4/PG start (`RETURNED_UNUSED`,
`fixture_launch_attempted=false`). The wrapper's `PREFIX_FAILED` is its coarse
exit-2 label, not a business verdict.

Guardian: 4,753 samples, clean cleanup (`GONE`, leader reaped, `errors=[]`), peak
owned RSS 3,366,780,928 B (3.13 GiB) under the 4 GiB limit but **above** the former
3 GiB ceiling by 145,555,456 B; peak scratch 4,676,038,656 B; minimum free
15,255,773,184 B; peak tree entries 32,579. Full detail:
`docs/reviews/v25-m1-b1-r17h-prefix-result-2026-11-17.md`.

The attempt is consumed; retry is forbidden and no replacement opportunity is
allocated. No provider, carrier, launchd, or Git write occurred.

## Next gate

The diagnostic prefix evidence requires an independent resource/cleanup audit and
a root acceptance decision. FULL1 remains locked behind that acceptance plus a
separate root dispatch; FULL2 remains locked behind a fully accepted FULL1.
