# v26 W4 fixtures

Spike-only fixture inputs for the Lane A PostgreSQL binding. They are not authoritative production runtime data.

- `positive_control.sql` — legal baseline replay. Run after `v26/w4/sql/000_load.sql` as database user `w4_owner`; do not wrap the file in one transaction. It creates `fixture-fiber-a` / `fixture-episode-a`, two inverse rows (`target-b` program order 1 / seq 1, `target-a` program order 2 / seq 2), and the Unloading transition.
- `corruption_variants.json` — machine-readable positive controls, corruption injections, active-intent seal blockers, lock-probe examples, expected outcomes, and corruption reasons. Consumption order is always the materialized `seq DESC` positional roster, never numeric gap/count/max inference.
- `fixture_catalog.json` — compact catalog of fixture families and injector functions. `seed_baseline.sql` / `seed_corruption_shapes.sql` are optional deterministic manual seeds using non-contiguous sequence values 30 then 20; the primary replay path remains `positive_control.sql` plus the manifest-frozen fixture functions.
- `write_surface_manifest.json` — coordinator-frozen write-surface copy. It must remain byte-for-byte identical to `v26/w4/manifest/authorized_write_surfaces.json`; do not edit it here.
- `manifest.json` — SHA-256 inventory for the generated Lane A SQL/fixture files and the coordinator/frozen fixture manifest pair. It intentionally does not hash itself.

Fixture mutation entrypoints are the nine manifest-frozen `w4fx_*`/`w4probe_lock_row` functions implemented in `v26/w4/sql/040_fixture_control.sql`. They are SECURITY DEFINER and executable only by `w4_fixture`; the probe only takes row locks and writes no business rows.
