# V29 G2 closure — M7 review

- Date: 2026-12-25
- Branch: `rp/v29-g2-closure`
- Implementation HEAD: `3c22441387243416fad907fafe5a45c97d8ef6b7`
- Verdict: **INCOMPLETE — do not mark M7 or Core closed.**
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

Actual result: **exit 2 (declared INCOMPLETE, not a harness crash)**.

```text
[evidence] m7-core-matrices profile=g2 applied=1,2,3,4,5,7 command=87 coeffect=12 bypass=3630 incomplete=3 static_cases=6345 live_cases=4973
[incomplete] g2-core-matrices; live=yes; lanes=3726; incomplete=3; cleanup=pass
```

The live run used a disposable PostgreSQL scratch cluster, exact g2 chain `1,2,3,4,5,7`, real loader/runtime/operator/readonly/no-group/multi-group LOGINs, internal `SET ROLE` probes for executor/migration/exec-owner/obligation-service, production `SqlCommandPort`, frozen SQL, and production scanner/driver paths. Bootstrap SQL was limited to fixture setup, fault injection, and independent readback.

Lane groups:

| Group | Result |
|---|---|
| Command role/action/state matrix | 87/87 pass |
| Coeffect original / withdraw-replacement / exact-replay | 9/9 pass |
| Coeffect tamper/out-of-bounds | 0/3 pass; 3 INCOMPLETE |
| Bypass direct DML and structural entry matrix | 3,630/3,630 pass |
| D-G2-15 allocator rollback/commit/replay | pass within live run |
| Cleanup | pass |

Every direct bypass DML cell used live effective ACL plus actual SQLSTATE and a full ordered snapshot before/after rollback. Internal ACL permission was not treated as business authorization.

## 3. Remaining product blocker

### Public Command error union drops the SQL `pin_drift` key

For each coeffect axis (`path`, `capability`, `budget`), M7 tampered the provider descriptor through the labelled fixture path and then invoked the real claim-time continuation.

Observed direct frozen SQL response:

```json
{"v":1,"error":{"code":"receipt_conflict","detail":{"reason":"pin_drift","key":"<service-key>"}}}
```

The full snapshot remained unchanged.

Observed production `SqlCommandPort` result:

```text
PortError("invalid_reply")
```

`validate_command_response` permits error detail `{}` or `{"reason": string}` only, so the SQL-produced `key` field is rejected before commit. The transaction rolls back and the full snapshot remains unchanged. This is safe fail-closed behavior, but the public Command contract cannot transport a real SQL branch.

Affected rows:

- `CO-PATH-TAMPER-OOB`
- `CO-CAPABILITY-TAMPER-OOB`
- `CO-BUDGET-TAMPER-OOB`

Required follow-up: version the Command error-detail union or narrow the SQL detail without losing the key, then add M2 and M7 regressions. M7 does not weaken the validator, delete the key, or relabel these rows as pass.

## 4. Deviation reconciliation

| Item | M7 disposition | Evidence |
|---|---|---|
| D-G2-10 | **closed** for the replay contract | dual-argument ABI; `(principal,key)` identity; install replay projects only `disposition=replay`; stored bytes unchanged; other commands return stored bytes; changed bytes/kind and bad effect ID conflicts are zero-write |
| D-G2-15 | **accepted severity-C residual** | exactly one G2 and one G4 inline allocator update; same singleton; lock/update/return in writer transaction; rollback restores; commit has no gap; replay allocates nothing; no second allocator |
| D-G2-18 | **open_C — reconciliation complete, acceptance pending product gap** | all 23 signatures/origins/deltas/callers/branches/evidence are itemized in design §6; acceptance is not claimed while the Command error-union gap remains |
| D-G2-17 | **closed, unchanged** | no `check_function_bodies=off`; residual PL/pgSQL SCC and three classified dynamic-SQL sites remain outside ordinary live proof |

The detailed contract is in [`v29-g2-advance-reconciliation-v2.md`](../../docs/designs/v29-g2-advance-reconciliation-v2.md).

## 5. Protective regressions

All commands ran serially from the repository root with `.venv/bin/python`; the aggregate job exited 0.

| Command | Actual result |
|---|---|
| `v29/tests/test_m2_port_boundary.py` | exit 0; `cases=445; live_cases=0; live=no` |
| `v29/tests/test_m2_command_port.py` | exit 0; `cases=311; live_cases=0; live=no` |
| `v29/tests/test_m2_command_port.py --live` | exit 0; `cases=581; live_cases=266; live=yes`; deferred/blocked_unknown/ACK-loss/locked-G/listener-ready evidence present |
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

The M7-owned commit contains only the four paths in §1 and is pushed to `origin rp/v29-g2-closure`. The commit hash is reported in the handoff; this review intentionally does not self-reference a commit hash. The commit records an INCOMPLETE M7 evidence delivery, not a closed milestone.
