# r18b — B01 discovery errno remediation (2026-11-18)

## Defect

The independent review of `r18-full1-release-01` found blocker **B01** at
`v25/harness/m1_b1_outer.py:527`. `discovery_state()` returned `IDENTIFIED`
whenever the shared observation's `state` was `IDENTIFIED`, without checking
`immediate_errno`. A full-size `BSDInfo` with a matching PID, non-terminal
status, and `errno=EPERM` (or `ESRCH`) was therefore admitted as ownership
evidence, registered, and left no unresolved obligation. The adopted contract
(`docs/plans/v25-m1-b1-r18-guardian-discovery-plan-2026-11-17.md:39`) requires
`IDENTIFIED` to carry errno zero; every other full-size/errno combination is
`UNKNOWN` and must fail closed.

The shared cleanup classifier `cleanup_identity_observation()` is unchanged:
its `IDENTIFIED` state remains the strict shared primitive. The predicate is
applied in the discovery layer only.

## Fix

```python
def discovery_state(native):
    if native.get('state') == 'IDENTIFIED' and native.get('immediate_errno') == 0:
        return 'IDENTIFIED'
    ...
```

No cleanup, signal, argv, payload, closure, reserve, or external-identity
function changes. No sealed r18 byte is modified; the rejected r18 package
remains intact.

## Controls added

`v25/tests/test_b1_discovery_controls.py` now rejects, with
`b1_guardian_observed_identity_unknown` and no registration/debt:

- `live-full-size-eperm`: full-size live identity, errno `EPERM`;
- `live-full-size-esrch`: full-size live identity, errno `ESRCH`.

The mislabelled `pid-mismatch` control was renamed `identity-none-eperm`,
which is what it actually injects. The pre-existing 18 controls remain.

## Source identity

- aggregate: `db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903`
- count: 751
- `v25/harness/m1_b1_outer.py`: 68,919 B,
  `add9111815564ed98861c8683baf6f6f7f9c1c33cea04d04f9bde8af52258179`
- `v25/tests/test_b1_discovery_controls.py`: 19,735 B,
  `2e3219f18a9a1a553bfe1da5f414ec8d8c720bfe71d6d5b1c1150ec445613a84`

## Status

New qualification and lane package `r18b-*` still require independent review,
root adoption, PREPARE, and the single authorized FULL1 retry. Nothing here
authorizes production, B1, or M1 acceptance.
