# V29 G5 executor deviation ledger

Recorded during executor implementation. This file does not rewrite `docs/reviews/v29-g5-admission-deviation-ledger.md`. D-G5-01 stays a historical admission sentence.

## D-G5-08 (recorded): admission closeout applied through 14

The admission closeout line `applied=1,2,3,4,5,7,8,9,10,11,12,13,14` is admission evidence, not executor evidence. Those transcripts stay in `v29/.scratch/g5-admission-closeout` and are not overwritten. The executor `g5` profile applies through version 15. The unknown probe is now 16 (`0016_unknown`), which is `max(MIGRATION_CATALOG)+1`. Version 6 stays deferred and is not in any profile.

## D-G5-09 (recorded): receipt writer does not own the catalog

Plan §5.6 names `v29_wasm_receipt_writer` as the owner of `pgagent_wasm.step_receipt_append(bytea)` and grants EXECUTE on that function to `v29_wasm_extension_owner`. `v29/cordis/schema_v1.sql` grants `v29_wasm_receipt_writer` to `v29_wasm_executor`, and PostgreSQL 18 membership inherits the owner's table privileges. Owning `step_receipts` by the receipt writer, or granting the receipt writer INSERT, would give `v29_wasm_executor` INSERT, UPDATE, DELETE, and TRUNCATE. The four `pgagent_wasm` catalog tables and `step_receipt_append` are owned by `v29_wasm_extension_owner`. The function is SECURITY DEFINER with `search_path = pgagent_wasm, pg_catalog`. EXECUTE is not granted to the executor or the receipt writer. `wasm_artifact_approve_for_execution` stays owned by `v29_cordis_executor`, and `wasm_build_bindings` stays owned by that same role. The receipt writer role is unchanged and receives no new privilege. The frozen membership GRANT is not edited.

## D-G5-10 (recorded): execute_step does not call step_receipt_append while native is unwired

Plan §6.3 says the `execute_step` body does not INSERT into `step_receipts` and only calls `step_receipt_append`. WP2 returns the native `executor_unwired` denial and writes no receipt. The shell captures `session_user`, calls `_execute_step_native`, and returns that denial. It does not call `step_receipt_append`, because that call is the receipt write added after the trust chain. The body contains no INSERT and no reference to `step_receipts`.
