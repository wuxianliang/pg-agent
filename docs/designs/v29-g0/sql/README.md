# V29 G0 SQL/GRANT/migration reference artifacts

Status: **contract reference candidate / not owner-approved**. These files are exact reference SQL for the G0 contract freeze discussion. They are **not executable G1 migration scripts**, must not be loaded into a database as-is, and do not claim owner approval.

The SQL bodies intentionally fail closed where a function body is shown only to freeze a `SECURITY DEFINER` entrypoint, privilege surface, and `search_path`. G1 must replace those reference bodies with implementations conforming to the contract docs.

## Files

| file | migration | coverage |
|---|---:|---|
| `0001_cordis_base.sql` | 0001 | database roles, `v29_migrations` ledger, `v29_cordis` schema, event allocator, compensation policies, operator approvals, ownership and base grants |
| `0002_cordis_lifecycle.sql` | 0002 | scopes, installs, fibers, episodes, contributions, pins, runs, effects, events, requests, session bindings, successor readiness, debts/resolutions, operator reconcile windows |
| `0003_exec_base.sql` | 0003 | V25 owner incarnations, execution records, boundaries, outcome/settle receipts, evidence index, residual debt/quarantine, exact-input snapshots, external obligations, compensation attempts |
| `0004_exec_runtime.sql` | 0004 | tool result records, owner runtime task support, obligation reconciler leases, restore epochs/checklist rows |
| `0005_runtime_projection.sql` | 0005 | rebuildable `v29_obs` projections/outbox/checkpoints only; no authoritative SessionBinding/Request objects |
| `0006_wasm.sql` | 0006 | `pgagent_wasm` artifact trust catalog, builds, approvals, attestations, step receipts, query logs |
| `security_definer_api.sql` | cross-reference | canonical-bytea API entrypoint names, `SECURITY DEFINER` attributes, fixed `search_path`, execute/revoke matrix |

## Interpretation boundaries

- Fixed migration order is exactly `0001_cordis_base → 0002_cordis_lifecycle → 0003_exec_base → 0004_exec_runtime → 0005_runtime_projection → 0006_wasm`.
- `v29_exec` objects treat Cordis `effect/run/episode/fiber` identifiers as logical references and do not create cross-schema foreign keys into `v29_cordis`, matching the contract.
- No `v29_session` schema is created. SessionBinding and Request authority remains in `v29_cordis`.
- `v29_obs` contains only rebuildable projections/outboxes and is not an event, cursor, Request, or SessionBinding authority.
- DispatchPermit custody is not represented as a SQL object or SQL return value. No SQL function may serialize, mint, clone, or return a permit.
- Function bodies in `security_definer_api.sql` are reference-only fail-closed placeholders. The frozen part is the entrypoint name, canonical bytea interface, owner, fixed `search_path`, security attributes, and execute privileges.
- `v29_wasm_extension_owner`, `v29_wasm_executor`, and `v29_wasm_receipt_writer` are SQL-level refinements of writer subjects named descriptively but not given exact role names in `v29-authority-matrix.md`. This is a candidate resolution, not an owner-approved change to the matrix.

## Source authority

These artifacts are derived from:

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §§4.1–4.3, 5.3–5.8, 8.2–8.8, 9.4–9.5, 10.1–10.4, 11.2, 13.3, 17.2
- `docs/designs/v29-exec-seam-v1.md`
- `docs/designs/v29-obligation-api-v1.md`
- `docs/designs/v29-authority-matrix.md`
- `docs/designs/v29-threat-model.md`
- `docs/designs/v29-retention-restore.md`

Reference assets consulted for shape only, not copied as physical authority: `v24/cordis/sql/*.sql`, `v25/core/src/types.rs`, `v25/core/src/state.rs`, `v26/contracts/schema/0002_pgagent_wasm_catalog.sql`.
