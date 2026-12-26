# V29 G5 executor deviation ledger

Recorded during executor implementation. This file does not rewrite `docs/reviews/v29-g5-admission-deviation-ledger.md`. D-G5-01 stays a historical admission sentence.

## D-G5-08 (recorded): admission closeout applied through 14

The admission closeout line `applied=1,2,3,4,5,7,8,9,10,11,12,13,14` is admission evidence, not executor evidence. Those transcripts stay in `v29/.scratch/g5-admission-closeout` and are not overwritten. The executor `g5` profile applies through version 15. The unknown probe is now 16 (`0016_unknown`), which is `max(MIGRATION_CATALOG)+1`. Version 6 stays deferred and is not in any profile.

## D-G5-09 (recorded): receipt writer does not own the catalog

Plan §5.6 names `v29_wasm_receipt_writer` as the owner of `pgagent_wasm.step_receipt_append(bytea)` and grants EXECUTE on that function to `v29_wasm_extension_owner`. `v29/cordis/schema_v1.sql` grants `v29_wasm_receipt_writer` to `v29_wasm_executor`, and PostgreSQL 18 membership inherits the owner's table privileges. Owning `step_receipts` by the receipt writer, or granting the receipt writer INSERT, would give `v29_wasm_executor` INSERT, UPDATE, DELETE, and TRUNCATE. The four `pgagent_wasm` catalog tables and `step_receipt_append` are owned by `v29_wasm_extension_owner`. The function is SECURITY DEFINER with `search_path = pgagent_wasm, pg_catalog`. EXECUTE is not granted to the executor or the receipt writer. `wasm_artifact_approve_for_execution` stays owned by `v29_cordis_executor`, and `wasm_build_bindings` stays owned by that same role. The receipt writer role is unchanged and receives no new privilege. The frozen membership GRANT is not edited.

## D-G5-10 (recorded): execute_step does not call step_receipt_append while native is unwired

Plan §6.3 says the `execute_step` body does not INSERT into `step_receipts` and only calls `step_receipt_append`. WP2 returns the native `executor_unwired` denial and writes no receipt. The shell captures `session_user`, calls `_execute_step_native`, and returns that denial. It does not call `step_receipt_append`, because that call is the receipt write added after the trust chain. The body contains no INSERT and no reference to `step_receipts`.

## D-G5-11 (recorded): live trust-chain matrix follows the g5 chain through 15

`test_g5_trust_chain_matrix.py --live` still loaded profile `g5` and asserted the admission chain ending at 14. Version 15 is not deferred, so that apply reaches `CREATE EXTENSION pgagent_wasm` and fails closed when the disposable prefix has no extension files. The live matrix now stages the WP1 package into its own scratch prefix, the same way the executor gates do, and expects `1,2,3,4,5,7,8,9,10,11,12,13,14,15`. Admission assertions are unchanged. The shared `pgembed` prefix is not written. Historical closeout transcripts that stop at 14 stay admission evidence, as D-G5-08 records.

## D-G5-12 (recorded): pre-guest chain is observed through the native binding

`execute_step` is SECURITY DEFINER owned by `v29_wasm_extension_owner`, and `_execute_step_native` is INVOKER, so a nested call runs as the extension owner. That role owns the `pgagent_wasm` catalog. `v29_cordis.wasm_artifact_approvals` grants SELECT only to `v29_readonly`, and `v29_cordis.wasm_build_bindings` has no SELECT grant. `SELECT … FOR SHARE` needs that privilege. WP3 does not add a GRANT and does not add a second approval function. The trust-chain gate calls `_execute_step_native` as superuser. `execute_step` still masks every native bytea, including `b'\\x00'`, to `executor_unwired`. A full envelope through `execute_step` is not a WP3 observation path.
