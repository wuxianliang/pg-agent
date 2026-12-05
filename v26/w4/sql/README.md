# v26 W4 Lane A SQL load order

Spike-only physical binding for a disposable PostgreSQL 18.4 scratch cluster; this is not production schema/API evidence. Load as a database superuser in a fresh database:

```bash
psql -XAtq -v ON_ERROR_STOP=1 -f v26/w4/sql/000_load.sql
```

`000_load.sql` order:

1. `001_roles.sql` — fixed NOINHERIT scratch roles.
2. `010_schema.sql` — `w4spike` tables/sequence, singleton authority row, non-updatable `w4public.episode_status`; no foreign keys, triggers, rules, event triggers, or updatable views.
3. `020_leaf_writers.sql` — centralized SECURITY DEFINER physical writers; no LOGIN role receives EXECUTE.
4. `030_runtime_lifecycle.sql` — fiber/episode/target/minimal Unloading entrypoints.
5. `031_runtime_invoke_process.sql` — authority-free inverse-bearing forward write and ProcessIntent PLANNED subset.
6. `032_runtime_compensation_intent.sql` — authority-first CompensationIntent PLANNED subset.
7. `033_runtime_consume_inverse.sql` — authority-first seal/`seq DESC` positional-prefix inverse-consumption primitive.
8. `040_fixture_control.sql` — exactly the coordinator-manifest fixture/probe closed set.
9. `050_grants.sql` — schema/table/view/sequence closure plus exact-signature EXECUTE grants (`w4_owner` runtime only, `w4_fixture` fixture only).

Every function file explicitly revokes default PUBLIC EXECUTE immediately after creation. Runtime entrypoints take their frozen contract first row lock before the backend-scoped transaction-scoped advisory root marker, reread authoritative facts after locks, and use static SQL only. The loader is deliberately non-idempotent because authoritative runs use a fresh scratch database.
