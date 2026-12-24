# G3 contract v3 — D-G2-17 freeze revision (2026-12-24)

## Scope and lineage

This is the explicit successor required by `docs/designs/v29-g2-dp1-evidence-contract-freeze-revision-2026-12-21.md` for a legitimate G2 byte change. It does not activate the reserved DP1 G2 evidence-contract cutover.

- `v29/exec/g3_contract_v1.json` and `v29/exec/g3_contract_v2.json` remain byte-identical. Their SHA-256 values and all historical pins are recorded in v3 `successor_lineage` / `d_g2_17_amendment`.
- v3 inherits every v2 vocabulary, entrypoint, frozen-evidence command, gate, permitted-edit row, and closeout constraint unchanged. Its `permitted_edits` list is exactly v2's list; the D-G2-17 paths are a transition-only amendment allowlist, not a standing relaxation.
- Only the live `forbidden_edits` digests for `v29/cordis/schema_v2.sql` and `v29/cordis/guarded_ddl_manifest.json` are superseded. The other three pins remain unchanged and live-checked.

## Technical amendment

The deterministic v24-to-v29 rewriter now proves consistent UNION projections and follows inverse physical-column renames in derived-table consumers. `ensure_emission_missing` therefore emits `par.effect_id` rather than the nonexistent `par.id`. The composer rejects any `check_function_bodies` override. Residual dependencies are reported as actual Tarjan SCCs; the only remaining SCC is the creation-order-independent PL/pgSQL pair `ensure_branch` / `reconcile_branch`.

No migration, table, GRANT, or RLS is added. Legacy profiles and the reserved version 6 hole remain unchanged. Generated SQL and its guarded manifest are refreshed only by `tools/compose_schema_v2.py --write`.

## Gate evidence

The amendment status is `active_after_gates_pass`; ledger closure is recorded separately only after the focused rewriter, G2 acceptance, G3 contract/regression, and M2 Command live gates pass. The live M2 ensure probe must return a closed domain response (observed `stale_generation` / `ensure_no_work`), never SQLSTATE 42703.
