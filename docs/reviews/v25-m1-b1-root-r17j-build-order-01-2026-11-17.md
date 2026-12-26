# ROOT-R17J-BUILD-01 — r17j full1 lane rebind order

- Date: 2026-11-17 (CST)
- Issued by: root-coordinator
- Authority: user message `我授权你继续推进` (2026-11-17), continuing the v25 M1 B1 full1 closeout
- Status: `ISSUED_FOR_ONE_PREPARE_AND_ONE_FULL1_LAUNCH`
- Package: `r17j-full1-release-01` (new lane revision; 16 sealed files)

## Why

The sealed r17i `ROOT-OWNED-VALIDATION.py` still pins the r17d consumer, acceptance,
forward module, and reserve recipe. It fails at line 91
(`assert reserve['forward_module']==_forward_module`) before creating `run-01`. The
finding is recorded in
`docs/reviews/v25-m1-b1-root-r17i-launch-validator-blocker-2026-11-17.md`. The r17i
package remains sealed and untouched; no launch attempt was consumed.

## Scope

Create `r17j-full1-release-01` as an execution-lane rebind of the accepted r17i full1
closure:

- Reuse the six r17i closure files byte-for-byte: `FORWARD-CAPACITY.py`,
  `PRIVATE-IO.py`, `PRODUCTION-CONSUMER.py`,
  `FORWARD-CAPACITY-ACCEPTANCE-R17I.json`,
  `rendered/full1-RESERVE-RECIPE-R17I.json`, `FORWARD-CAPACITY-REVIEW-R17I.md`.
- Copy `PREPARE.py`, `STATIC-READ-PINS.json`, `RESERVE-ADMISSION.json`,
  `PREDECESSOR-ACCEPTANCE.json`, and `ROOT-CANDIDATE-RELEASE.json` byte-for-byte.
- Rebind nine r17j lane files: `LITERAL-SPEC.json`,
  `INDEPENDENT-ACCEPTANCE-INPUTS.json`, `CARRIER-TEMPLATE.json`,
  `INSTANTIATE-CARRIER-COMMAND.json`, `LANE-RELEASE-FIELD-CONTRACT.json`,
  `PACKAGE-MANIFEST.json`, `UPSTREAM-INPUTS.json`, `ROOT-OWNER-LAUNCH.json`, and
  `ROOT-OWNED-VALIDATION.py`.
- `ROOT-OWNED-VALIDATION.py` changes only: the `_production`, `_acceptance`,
  `_forward_module`, and `static_recipe` literals move from the r17d closure to the
  accepted r17i closure; the LITERAL-SPEC pin moves to the r17j spec. No launch logic
  changes.
- Add `ROOT-ADOPTION-R17J.json`, `R17J-DELTA.json`, and `SEAL-R17J.json`.

No closure byte, source file, acceptance number, or numeric gate changes.

## Gates (all required, in order)

1. Independent review of the r17j rebind with `blocking: []`.
2. Root acceptance of the r17j package.
3. Fresh free-gate PASS: `free - R_unmaterialized >= 13,958,643,712`.
4. One PREPARE invocation for r17j.
5. One full1 launch through `ROOT-OWNED-VALIDATION.py --root-release-sha256
   <ROOT-RELEASE sha> FULL1_ONLY`.

FULL2 remains unauthorized. Git write remains unauthorized for this v25 B1 line. No
retry, no hot-patch, no deletion of sealed evidence, no lowering of the numeric gate.
If the validator refuses before `run-01`, the opportunity stays unspent and no attempt
is consumed.

## Non-goals

This order does not accept B1, does not complete M1, and does not authorize FULL2. The
root dispatch, not the package flags, authorizes the one full1 launch.

## Evidence

- `docs/reviews/v25-m1-b1-root-r17i-launch-validator-blocker-2026-11-17.md`
- `prompt-exports/v25-r17j-build-20261117-01/BUILD-R17J.py`
- `prompt-exports/v25-r17j-build-20261117-01/VERIFY-R17J.py`
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/R17J-DELTA.json`
- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17j-full1-release-01/SEAL-R17J.json`
