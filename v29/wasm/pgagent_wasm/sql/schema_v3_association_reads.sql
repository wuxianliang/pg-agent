-- v29-migration-step: 0016_g5_g3_g4_association_reads
--
-- The G5 executor trust chain verifies optional read-only G3/G4 associations
-- (`effect_id`, `run_id`, `external_execution_id`) while running as the
-- SECURITY DEFINER extension owner.  These are SELECT-only grants on the
-- existing G3/G4 authority relations; no row, table, ledger, session, permit,
-- or second approval authority is created here.
GRANT USAGE ON SCHEMA v29_cordis TO v29_wasm_extension_owner;
GRANT USAGE ON SCHEMA v29_exec TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE v29_cordis.effects TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE v29_cordis.runs TO v29_wasm_extension_owner;
GRANT SELECT ON TABLE v29_exec.execution_records TO v29_wasm_extension_owner;
-- v29-migration-step-end: 0016_g5_g3_g4_association_reads
