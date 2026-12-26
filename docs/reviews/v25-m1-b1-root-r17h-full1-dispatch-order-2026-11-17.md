# r17h root FULL1 dispatch order — preparation only (2026-11-17)

Dispatch: **ROOT-FULL1-R17H-DISPATCH-01**
Lane: `full1` · Opportunity: `C01-FULL1-REPLACEMENT-02` · Revision: `r17h-source-refresh-01`
HEAD: `324ca7396b7f72ce5de8555766162bed618a630f` · Branch: `v25/m1-b1-closeout-2026-11-15`

## Authority

This is the separate root dispatch unlocked by
`docs/reviews/v25-m1-b1-root-r17h-prefix-acceptance-2026-11-17.json`
(`6ff76df6…`), which accepted the r17h prefix gate only. The independent audit
(`f6f176d9…`, addendum-02) is PASS with `blocking: []`. The r17 static
acceptance (`50f005ed…`) covers the source/qualification, forward capacity,
final static package, and release-contract rebind. The 2026-11-16 amendment
(`1772a81e…`) is the 4 GiB sampled-RSS authority.

## Authorized

Prepare FULL1 only:

1. Create new FULL1 artifacts that bind the actual independent prefix audit PASS
   and the root prefix acceptance as the predecessor.
2. Create a new FULL1 root candidate/run release binding with the accepted
   predecessor, the accepted r17 static package, the 4 GiB sampled-RSS
   amendment, reserve `R=2478190592`, and opportunity
   `C01-FULL1-REPLACEMENT-02`.
3. Regenerate only the derived manifest/pin files needed for that binding; every
   new pin must be materialized and reported.
4. Create exactly one `ROOT-FULL1-R17H-PREPARE-ADMISSION.json`.
5. Run exactly one `lanes/full1/PREPARE.py` with the exact root-inputs pin,
   preserve stdout/stderr, `preflight-01` and `ROOT-RELEASE.json`, and run one
   read-only confirmation.
6. Write new prepare/confirmation receipts and a result note; report all paths,
   sizes, hashes, and deviations.

## Not authorized

- Any FULL1 execution, `run-01`, guardian launch, PG start, provider call,
  carrier or launchd creation.
- Any FULL2 preparation, allocation, or launch.
- Any prefix retry or replacement opportunity.
- Any edit, rewrite, or deletion of historical/signed r11–r17h evidence, the
  historical `EVIDENCE-INDEX`, or the `signed/prefix` mirror.
- Any change to the 750-row source aggregate or the full1 execution payload /
  static bytes. If such a change is needed, stop and report BLOCKED: a new
  sealed revision is required.
- Any Git write (`add`, `commit`, `push`, `reset`, `checkout`, `stash`, branch
  switch). No force-push.

## Conditions

- One PREPARE attempt only. A failed or partial PREPARE is consumed and
  preserved; no retry without a new root authorization.
- New artifacts only, created `O_EXCL` at `0600`; no existing file overwritten.
- PREPARE must still prove source750/aggregate, the 23-writer/forward-capacity
  coverage, reserve `R`, control/R4 receipts, HEAD/branch, free space, and the
  4 GiB envelope before freezing.
- If any static pin, lane byte, source identity, reserve, or contract binding
  cannot fit without changing the accepted payload, stop and report BLOCKED;
  do not hot-patch.
- Execution remains locked until root reviews
  `FULL1-PREPARE-RESULT.json` and `FULL1-PREPARE-CONFIRMATION.json` and issues a
  separate execution authorization.

## Expected outputs

- New FULL1 predecessor-acceptance binding.
- New FULL1 root candidate/run release binding.
- `ROOT-FULL1-R17H-PREPARE-ADMISSION.json`.
- `lanes/full1/preflight-01/` (`FROZEN.json` and prepare evidence).
- `lanes/full1/ROOT-RELEASE.json`.
- `FULL1-PREPARE-RESULT.json`, `FULL1-PREPARE.stdout`,
  `FULL1-PREPARE.stderr`.
- `FULL1-PREPARE-CONFIRMATION.json` and a human result note.
