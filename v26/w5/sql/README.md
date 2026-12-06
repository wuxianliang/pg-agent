# v26 W5 Lane A scratch-only SQL load order

This directory is a spike-only PG-native retirement binding for a disposable PostgreSQL 18.4 scratch cluster. It is not production schema/API evidence, not a production role/GRANT/RLS model, and not the W5 authoritative gate.

Load as a database superuser in a fresh database:

```bash
psql -XAtq -v ON_ERROR_STOP=1 -f v26/w5/sql/000_load.sql
```

Order:

1. `001_roles.sql` — fixed scratch-only roles (`w5_catalog_owner`, `w5_owner`, `w5_fixture`, `w5_ordinary`, `w5_auditor`).
2. `010_schema.sql` — `w5spike` core tables, Q3 fixture carriers, scan-only intent/debt carriers, and non-updatable `w5public.episode_status`.
3. `020_fixture_control.sql` — fixture-injected row writers for `w5_fixture`; these are not runtime lifecycle writes.
4. `030_retirement.sql` — PG-native `RetirementTx` consumption and independent final-close `LifecycleTx` entrypoints.
5. `035_compensation.sql` — scratch-only provider/process/external CompensationSpan intent/control/settle/reconcile entrypoints. SQL performs no external IO; Lane B fake executor invocation is outside DB transactions.
6. `040_readface.sql` — scratch ordinary approved read/admission functions plus the single-key forward-write surrogate used only for W5-03 holder atomicity binding.
7. `050_grants.sql` — exact positive grants; ordinary has no base-table access and can execute only the approved ordinary read/admission/forward-write surface, auditor is read-only, and only `w5_owner` can execute retirement/compensation runtime write entrypoints.

The loader is deliberately non-idempotent and assumes a fresh scratch database. CompensationSpan control/settle/reconcile is implemented only as a scratch SQL/control slice for Lane B fake-executor coordination; it is not proof of real external conditional execution.
