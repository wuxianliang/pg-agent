# r18c FULL1 — A4 source-control failure (2026-11-18)

## Result

The authorized r18c FULL1 launch completed the **278/278** B1 commands
(`commands_started: 278`, elapsed `4,143.9 s`) but the worker returned:

```
status FAIL
exit 1
compiled true
pg_completed false
fixture_launch_attempted false
b1_acceptance false
B3_qualification NOT_GRANTED
m1_complete false
reason a4_witness_control_reason:parameters-lf-True
```

The validator correctly rejected the result and exited 1 at
`postflight.original_outer_terminal`; `run-01/owner/launcher-failure.json` records an
`AssertionError` at line 187 and `run-01/guardian/launcher-failure.json` records
`b1_guardian_batch_failed`. No PG fixture, carrier, or provider started. B1 remains
UNVERIFIED; M1 remains INCOMPLETE. This is not a B1 acceptance.

## Localization

The failing chain is:

```
m1_b1_a4_source_controls.py:60  source_controls -> sql_witness_controls(store)
m1_a4_contracts.py:983          finish('parameters-lf-True', raw, calls)
m1_a4_contracts.py:966          require(reason is not None and str(error)==reason, ...)
                                -> a4_witness_control_reason:parameters-lf-True
```

`parameters-lf-True` is the first **valid** sample (first parameter prefix,
`terminated=True`). The `finish` helper masks the underlying `ContractError` with the
label instead of preserving it, so the worker's `reason` is the mask, not the cause.

The evidence is deterministic and PG-free:

- `run-01/guardian/batch/sql-witness-controls/1/input-log`
  `8ce5e711c4ef76f604e3f83a3595903700e08194d808b7f3fbae72e7578d847f` (5,945 B)
- `.../1/a4-server-log.txt` is the same 5,945 B
- no `a4-sql-observations-before-validation.json` was written, so `A4Witness.finish`
  failed at/before its first `write_sql_evidence` call.

Running `sql_witness_controls` alone in an isolated store on the same source passes
(all 15 checks), and the production `input-log` is byte-identical to that isolated
input. A debug run of the earlier controls `claim_boundary_controls`,
`repair_controls`, `int_limit_controls`, `bootstrap_retention_controls`, and
`held_commit_controls` followed by `sql_witness_controls` also passes. The remaining
predecessor is `copy_order_controls`, called by `source_controls` at line 51, before
`sql_witness_controls` at line 60. It performs private-copy/JSON activity and is the
only remaining candidate to contaminate the process profile required by the E11
`write_sql_evidence` guard; if so, the guard raises before writing the observations,
and `finish` masks that error as `parameters-lf-True`. The exact guard code is not
preserved by the mask, so this is the leading cause, not yet a direct reproduction:
the first r18d qualification step must run `copy_order_controls` with the production
`copy_source` immediately before `sql_witness_controls` and capture the unmasked
error before changing the order.

## Fix

`source_controls` must run the two pristine E11 writers **before**
`copy_order_controls` (and before any other JSON-heavy private-copy work), then run
the copy-order and remaining checks:

```
document = case_plan()
sql_witness = sql_witness_controls(store)
namespace = evidence_namespace_controls(store)
claim_boundaries = claim_boundary_controls(store)
copy_order = copy_order_controls(store, copy_source=copy_source)
...
result['sql_witness_controls'] = sql_witness
result['evidence_namespace_controls'] = namespace
```

A debug run of `sql_witness_controls` followed by `evidence_namespace_controls` in a
fresh store passes (15 and 14 checks). This is a source-control ordering change only;
no product SQL, discovery, payload, reserve, external binding, or argv semantics change.

## Disposition

- r18c is consumed. Its sealed lane and complete `run-01` evidence are preserved
  byte-for-byte; no in-lane retry, no hot-patch, no evidence deletion.
- The fix requires a new source aggregate, a new source-refresh qualification/rebind,
  a new lane (r18d or equivalent), a fresh independent review, PREPARE, and a new
  FULL1 allocation. Those steps require explicit user authorization.
- Disk after the run is 15,786,520,576 B free (13,308,329,984 B free after the
  2,478,190,592 B reserve), which is 650,313,728 B below the 13,958,643,712 B PREPARE
  gate because the r18c run scratch is being preserved. A new PREPARE needs host-cache
  cleanup (never prompt-export evidence) before it can pass the gate.
