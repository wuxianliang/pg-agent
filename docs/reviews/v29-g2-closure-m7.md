# V29 G2 closure — M7 review

- Date: 2026-12-25
- Branch: `rp/v29-g2-closure`
- Implementation HEAD: `3c22441387243416fad907fafe5a45c97d8ef6b7`
- Verdict: **COMPLETE — M7a resolved the three coeffect transport gaps; Core closure still requires M8/M9.**
- Scope: M7 only; M8 was not started.

## 1. Owned artifacts

| Path | SHA-256 |
|---|---|
| [`test_g2_core_matrices.py`](../../v29/tests/test_g2_core_matrices.py) | `f7dbede04a6523c0e4ebe5ca1a529477efeffad32d46e712ad29b926f8c6e9b4` |
| [`g2-core-matrices-v2.json`](../../v29/tests/vectors/g2-core-matrices-v2.json) | `f57c04b62afee15b3e6b4a940cd1be5cedbf1d081767b47ec518c30266d4ac53` |
| [`v29-g2-advance-reconciliation-v2.md`](../../docs/designs/v29-g2-advance-reconciliation-v2.md) | `c18db8dc6d9ef3ed3020fd79199994eb878353cdb2882de67039490045768b59` |
| [`v29-g2-closure-m7.md`](../../docs/reviews/v29-g2-closure-m7.md) | this review |

The pre-existing `uv.lock` modification was not touched, staged, or committed.

## 2. Fixed matrix and execution

The reviewed manifest fixes 87 command cells, 12 coeffect cells, and 3,630 bypass cells (10 roles × 33 live relations × 11 entry classes). The 23 D-G2-18 replacements are review items, not live cases.

### Static gate

```bash
.venv/bin/python v29/tests/test_g2_core_matrices.py
```

Actual result: exit 0.

```text
[passed] g2-core-matrices; static_cases=6345; live_cases=0; live=no; lanes=0; cleanup=not_applicable
```

Static validation covers manifest closure, source pins, the 23-replacement inventory, SQL function write closures, AST DB-contact file inventory, D-G2-15 allocator sites, D-G2-17 body-checking boundary, and the full bypass Cartesian product.

### Live gate

```bash
.venv/bin/python v29/tests/test_g2_core_matrices.py --live
```

Actual result after M7a: **exit 0**.

```text
[evidence] m7-core-matrices profile=g2 applied=1,2,3,4,5,7 command=87 coeffect=12 bypass=3630 incomplete=0 static_cases=6345 live_cases=4976
[passed] g2-core-matrices; live=yes; lanes=3729; cleanup=pass
```

The live run used a disposable PostgreSQL scratch cluster, exact g2 chain `1,2,3,4,5,7`, real loader/runtime/operator/readonly/no-group/multi-group LOGINs, internal `SET ROLE` probes for executor/migration/exec-owner/obligation-service, production `SqlCommandPort`, frozen SQL, and production scanner/driver paths. Bootstrap SQL was limited to fixture setup, fault injection, and independent readback.

Lane groups:

| Group | Result |
|---|---|
| Command role/action/state matrix | 87/87 pass |
| Coeffect original / withdraw-replacement / exact-replay | 12/12 pass |
| Coeffect tamper/out-of-bounds | 3/3 pass after M7a |
| Bypass direct DML and structural entry matrix | 3,630/3,630 pass |
| D-G2-15 allocator rollback/commit/replay | pass within live run |
| Cleanup | pass |

Every direct bypass DML cell used live effective ACL plus actual SQLSTATE and a full ordered snapshot before/after rollback. Internal ACL permission was not treated as business authorization.

## 3. Resolved product blocker — M7a

The original M7 run proved that public `SqlCommandPort` rejected the real SQL `receipt_conflict` detail `{reason:"pin_drift",key:<service-key>}` as `invalid_reply`. M7a added the narrow `v29-g2-command-error-detail-v2` union: `{}`, `{reason:string}`, or exact `{reason:string,key:<non-empty string>}` only.

The three affected rows now pass through the public port, return canonical SQL bytes, and remain full-snapshot zero-write:

- `CO-PATH-TAMPER-OOB`
- `CO-CAPABILITY-TAMPER-OOB`
- `CO-BUDGET-TAMPER-OOB`

Direct SQL replay returns the same canonical bytes and remains zero-write. M2 static/live counts increased to 340 static-only and 610 total / 266 live with the new positive/negative detail vectors. No arbitrary detail keys or error semantics were admitted.

## 4. Deviation reconciliation

| Item | M7 disposition | Evidence |
|---|---|---|
| D-G2-10 | **closed** for the replay contract | dual-argument ABI; `(principal,key)` identity; install replay projects only `disposition=replay`; stored bytes unchanged; other commands return stored bytes; changed bytes/kind and bad effect ID conflicts are zero-write |
| D-G2-15 | **accepted severity-C residual** | exactly one G2 and one G4 inline allocator update; same singleton; lock/update/return in writer transaction; rollback restores; commit has no gap; replay allocates nothing; no second allocator |
| D-G2-18 | **accepted severity-C residual** | all 23 signatures/origins/deltas/callers/branches/evidence are itemized in design §6; the Command error-union gap is resolved by M7a and the required Core rows are proven |
| D-G2-17 | **closed, unchanged** | no `check_function_bodies=off`; residual PL/pgSQL SCC and three classified dynamic-SQL sites remain outside ordinary live proof |

The detailed contract is in [`v29-g2-advance-reconciliation-v2.md`](../../docs/designs/v29-g2-advance-reconciliation-v2.md).

## 5. Protective regressions

All commands ran serially from the repository root with `.venv/bin/python`; the aggregate job exited 0.

| Command | Actual result |
|---|---|
| `v29/tests/test_m2_port_boundary.py` | exit 0; `cases=445; live_cases=0; live=no` |
| `v29/tests/test_m2_command_port.py` | exit 0; `cases=340; live_cases=0; live=no` |
| `v29/tests/test_m2_command_port.py --live` | exit 0; `cases=610; live_cases=266; live=yes`; deferred/blocked_unknown/ACK-loss/locked-G/listener-ready/error-detail-v2 evidence present |
| `v29/tests/test_m3_dispose_scanner.py` / `--live` | exit 0; static 224; live 97; cleanup true,true |
| `v29/tests/test_m3_dispose_driver.py` / `--live` | exit 0; static 187; live 77; cleanup true,true,true |
| `v29/tests/test_m3_dispose_recovery.py` / `--live` | exit 0; static 37; live 293; cleanup true,true,true,true |
| `v29/tests/test_g2_upgrade_switch.py` / `--live` | exit 0; 18 lanes; live 145; cleanup pass |
| `v29/tests/test_g2_lifecycle_recovery.py` / `--live` | exit 0; 47 lanes; live 43,785 assertions; cleanup pass |
| `v29/tests/test_cordis_role_audit.py` | exit 0; `cases=4565; parks=0; deviations=1` |
| `v29/tests/test_settlement_projection.py` | exit 0; `cases=130` |
| `v29/tests/test_g2_registry.py` | exit 0; `cases=48` |
| `v29/tests/test_cordis_port_rewriter.py` | exit 0; `cases=11` |
| `tools/compose_schema_v2.py --check` | exit 0; 175 functions; schema `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`; step `19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283`; residual SCC `ensure_branch`/`reconcile_branch` |
| `v29/tests/test_terminal_barrier.py --live` | exit 0; `cases=43; live=true` |
| `v29/tests/test_g2_evidence.py` | exit 0; `cases=405; negative_matrix=pass` |
| `v29/tests/test_g2_accept.py` | exit 0; `cases=60; missing_pg_no_write=pass; mode_0600=pass` |
| `v29/tests/test_g2_cross_coverage.py` | exit 0; `cases=344` |

## 6. Cleanup and repository discipline

- M7 live scratch cleanup: `cleanup=pass`.
- No real provider/network IO.
- No production write, force-push, reset, or hook bypass.
- No M8 file or behavior was added.
- Only the four M7-owned paths are eligible for the commit; `uv.lock` remains excluded.

## 7. Commit / push

The M7-owned commit contains only the four paths in §1 and is pushed to `origin rp/v29-g2-closure`. M7a then added the narrow error-detail contract, M2/M7 regressions, this updated review, and `v29-g2-closure-m7a.md`. The final delivery is COMPLETE for M7 scope; it is not a G2-Core or integrated closure claim.
