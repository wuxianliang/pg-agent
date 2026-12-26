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

## D-G5-13 (recorded): guest output returns through execute_step

`execute_step` is SECURITY DEFINER and `_execute_step_native` is INVOKER, so the nested call runs as `v29_wasm_extension_owner`. That role needs SELECT on `v29_cordis.wasm_artifact_approvals` and `v29_cordis.wasm_build_bindings` to take the share locks from D-G5-12. Step 15 grants SELECT only. It does not grant INSERT, UPDATE, DELETE, or TRUNCATE, and it does not change D-G5-09 ownership. Approve, revoke, and supersede stay ungranted. The executor and the receipt writer receive no new DML.

`execute_step` returns the native bytea only when it is UTF-8 and its first 15 characters are `{"backend_pid":`. That document is the guest output. Every other native result, including `b'\\x00'`, remains the `executor_unwired` denial. The function still does not call `step_receipt_append`. Its body still contains no INSERT and no reference to `step_receipts`. Denial paths do not write receipts.

Placeholder cwasm no longer returns `guest_not_entered`. Deserialize fails closed as `cwasm_invalid` with entered 0, no instantiate, and no receipt. Fuel exhaustion is visible as `fuel_exhausted` and is not yet a receipt. Receipt append stays in WP5.

## D-G5-14 (recorded): share locks run as the table owner

PostgreSQL 18 defines the `FOR SHARE` privilege bit as `ACL_UPDATE` (`ACL_SELECT_FOR_UPDATE` is `ACL_UPDATE`). D-G5-13 grants the extension owner SELECT only, and the step 15 guard rejects `GRANT UPDATE`. The extension owner cannot take the plan's share locks directly. `v29_cordis.wasm_execution_share_lock(uuid, uuid)` is SECURITY DEFINER, owned by `v29_cordis_executor`, and returns the locked approval and binding rows. It does not approve, revoke, or write. EXECUTE goes to the extension owner only. The extension owner also receives `USAGE` on schema `v29_cordis` so the existing binding read and that function resolve. Table privileges stay SELECT on the two cordis relations. The executor and the receipt writer receive no new privilege. `wasm_artifact_approval_require` remains the approval authority.

## D-G5-15 (recorded): a 1 MiB input does not fit in the CBOR document

`src/cbor.rs` enforces the frozen profile cap `MAX_INPUT` of 1,048,576 bytes on the whole document. An exec envelope carrying 1,048,577 input bytes is larger than that cap, so decode fails before the input field can be measured. The host returns `malformed_envelope` with entered 0 and does not instantiate. A decoded input that exceeds the caller `input_bytes` budget returns `input_too_large` with entered 0. Either way the guest does not receive more than 1 MiB.

## D-G5-16 (recorded): WP5 receipt append and the execute_step pass-through

WP4 left receipt rows at zero and classified fuel exhaustion without appending. WP5 writes the receipt from `src/receipt.rs` by calling `pgagent_wasm.step_receipt_append`. The shell still does not INSERT and its body still does not name `step_receipts`. D-G5-09 ownership is unchanged: the helper stays owned by `v29_wasm_extension_owner`, and the executor is not granted EXECUTE or table DML.

D-G5-13 returned native bytes only when they were UTF-8 and began with `{"backend_pid":`. That prefix rejected typed trap and denied receipts. `execute_step` now returns native bytes when the UTF-8 text contains `"disposition":"ok"`, `"outcome":"trap"`, or `"outcome":"denied"`. A trust-chain denial has no `outcome` and stays `executor_unwired`. `b'\\x00'` stays unwired. The same input is executed again; there is no catalog-replay short circuit.

`step_receipt_append` runs only after the Wasmtime `Store` and instance are dropped. Cancel and backend FATAL raise after that drop and do not append. An outer `ROLLBACK` drops a receipt that was written in the same transaction. `pg_terminate_backend` delivers SIGTERM to that backend. The connection dies. A new connection can query. The postmaster is not SIGKILL'd. Extension sources do not call `catch_unwind`, so a FATAL is not turned into an ok bytea.

WP3 froze `schema_v2_executor.sql` and `executor_ddl_manifest.json` while the shell was unwired. WP5 has to change the pass-through and therefore `step_sha256`. Those two paths are no longer in the trust-chain protected list. `schema.sql`, `ddl_manifest.json`, `expected_contract_manifest.json`, `contracts/`, `resolver/`, and `0006_wasm.sql` stay frozen.

## D-G5-17 (recorded): WP6 closeout counts, probe 16, and the kept native name

WP6 ran the plan command list twice on fresh scratch under `v29/.scratch/g5-executor-wp6/`. Both rounds agreed on `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15`, step 14 digest `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d`, step 15 digest `fe04cd8c843cb928ddb3271220eca94c24045996940a6d32bcfe8a099b79e915`, resolver binary digest `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`, and exit code 0 for every command. The matrix is `docs/reviews/v29-g5-conformance-matrix.md`.

The unknown probe moved from the historical admission value 15 to 16. Probe 16 is `max(MIGRATION_CATALOG)+1` and is not a registered version. Version 6 stays deferred. D-G5-08 already records that split; this entry is the closeout measurement.

`_execute_step_native` kept its name. pgrx accepted the leading underscore. The SQL binding is `_execute_step_native(bytea)` with wrapper `_execute_step_native_wrapper`. The function stays INVOKER, owned by `v29_wasm_extension_owner`, and the executor is not granted EXECUTE.

`test_g5_admission.py` now stages the executor package into the disposable prefix before apply, the same way `test_g5_trust_chain_matrix.py` does. The applied-chain assertion includes 15 and still excludes 6. The `pgagent_wasm` table assertion still requires `artifact_admissions`, `artifact_admission_rejections`, and `expected_wit_contracts` to be owned by `v29_wasm_extension_owner`, and it also requires `artifact`, `artifact_build`, `artifact_build_attestation`, and `step_receipts` with that same owner. Admission behavior assertions were not relaxed.

Owner `TRUNCATE pgagent_wasm.artifact_admissions` now fails before the append-only trigger. PostgreSQL reports `cannot truncate a table referenced in a foreign key constraint` because `artifact` references `artifact_admissions`. The same assertion still requires that exact foreign-key refusal. A new assertion requires `TRUNCATE ... CASCADE` to fail with SQLSTATE `55000` or the append-only message, so the trigger is still proven once the foreign-key check is satisfied. That new assertion is the admission count change: 354 to 355.

Role audit rose from 339 to 542, a difference of 203, all from loops over the five executor functions and four executor tables:

- Eight groups times the five new signatures `execute_step`, `pgagent_wasm_smoke`, `_execute_step_native`, `step_receipt_append`, and `receipt_budget_closed`: +40 EXECUTE checks.
- Three property checks (owner, SECURITY DEFINER, `search_path`) on each of those five functions: +15. The DEFINER branches stay mutually exclusive, so each function is still three checks. `execute_step` is DEFINER with `search_path=pgagent_wasm, v29_cordis, pg_catalog`. `pgagent_wasm_smoke` and `_execute_step_native` are INVOKER with no `search_path`. `step_receipt_append` and `receipt_budget_closed` are DEFINER with `search_path=pgagent_wasm, pg_catalog`.
- Five business roles times the four tables `artifact`, `artifact_build`, `artifact_build_attestation`, and `step_receipts`: +20. Each check still requires INSERT, UPDATE, DELETE, and TRUNCATE to be false.
- Eight groups times the 16 new statements (INSERT, UPDATE, DELETE, and TRUNCATE on those four tables): +128.

The function-count assertion changed in place from 22 to 27, and the version-load assertion changed in place so it requires versions 14 and 15 and still rejects version 6. Those two are not extra cases.

Approval rose from 71 to 74. Four new step-15 text assertions require that the executor step does not write `v29_cordis.requests`, does not name `query_registrations` or `step_query_logs`, and does not revive `artifact_build_attestation_exact_approval_fk` or `step_receipts_exact_approval_fk`. The catalog block went from five checks to four. The old checks were `pgagent_wasm gained approval_id`, `pgagent_wasm approval columns`, `approval_id missing`, `approved_by missing`, and `approved_by tables`. The current checks are the closed `approval_id` table set (including `wasm_build_bindings`, `artifact_build_attestation`, and `step_receipts`), `approved_by` only on `v29_cordis.wasm_artifact_approvals`, admission did not gain `approval_id`, and rejection did not gain `approval_id`. Net +3.

Registry rose from 61 to 71. Ten assertions were added, and four were reworded in place (`g5 required versions`, the g1 load sentence, the g4r load sentence, and the probe sentence, which now says probe 16). The ten added assertions are: version 15 is registered, its step name is `0015_wasm_executor`, it depends on 14, the unknown probe is `max(catalog)+1`, admission required versions stay through 14, g4r does not allow 15, g1 does not allow 15, the g5 profile loads version 15, the loaded step name is `0015_wasm_executor`, and the loaded step depends on 14.

`test_g5_executor_registry.py` used to expect the WP1 stub `{"disposition":"refused","reason_code":"executor_unwired"}` from `_execute_step_native('\\x00')`. The trust chain now decodes that byte as CBOR and returns `{"disposition":"refused","entered":0,"reason_code":"malformed_envelope"}` before any guest entry. The registry snapshot expects those exact bytes. `execute_step` still masks that denial as `executor_unwired`.

The two release dylib SHA-256 values differ (`32245a24c41116e99d42297ff1685cbc6b1d069759364fdb789920fd8ae104d0` and `7505f44df5c7b458f0c99ef3e432fd4024a271b65f0d58e43d588041e5ebefbc`). Both files are 13,347,632 bytes. The differing bytes are the round digit inside the private cargo target path and the Mach-O UUID. Pin versions were not changed. The install SQL digest remains `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`. The historical skeleton SQL digest `4e8c29aff2837b33b8af61f451831849e4e67155a26da0eafdcb65c4c1dd76ba` stays in the earlier build record.

## D-G5-18 (recorded): G5 x G3/G4 association reads require version 16

The independent live gate `v29/tests/test_g5_g3_g4_integration.py` first ran the public
`pgagent_wasm.execute_step(bytea)` path with synthetic `effect_id` associations and failed
with `permission denied for table effects`. The trust chain runs as the SECURITY DEFINER
extension owner, and step 15 granted SELECT only on `v29_cordis.wasm_artifact_approvals`
and `v29_cordis.wasm_build_bindings`; it did not grant the optional read-only association
relations.

Additive migration version 16 `0016_g5_g3_g4_association_reads` grants `USAGE` on
`v29_cordis`/`v29_exec` and SELECT on `v29_cordis.effects`, `v29_cordis.runs`, and
`v29_exec.execution_records` to `v29_wasm_extension_owner`. It creates no table, row, ledger,
session, permit, or second approval authority. Step 14 and step 15 bytes/digests are
unchanged; version 6 stays deferred; the unknown probe is now 17. Step 16 digest is
`c5f4af7d4958fc268bda9588a5e01fe7d4bc56b8e83d05a92e97d402cfa8c16b`.

The gate passes **238** cases on the production path in two live runs. It covers success for each optional
association and the combined case, wrong actor and missing rows (`association_unverified`
natively, `executor_unwired` through the public wrapper, entered 0, no receipt), and the
authority boundary: `attempt`/`fence`/`generation`/`request_key`/`principal`/`permit`/
`idle_guard`/`session_id` are rejected as `malformed_envelope`; `step_receipts` has no
forbidden identity columns; the extension owner has SELECT-only (no INSERT/UPDATE/DELETE/
TRUNCATE) on the three association relations; `v29_cordis.effects`, `v29_cordis.runs`,
`v29_exec.execution_records`, and `v29_cordis.requests` row counts are unchanged by G5
execution. The gate seeds only synthetic G3/G4 association rows in disposable scratch.

## engine-v2 candidate addendum（Wasmtime 52.0.1，2026-12-27）

本附录记录 branch `v29/engine-v2` 的候选偏差。它不关闭、不改写既有 `D-G5H-*` 行，也不
把 44 坐标的 G5 结论改成 52。所有条目在分支合入裁决前保持 open / candidate。

#### D-ENG2-01 — 引擎坐标换代，44 cwasm 必须重建

- **判定：** `wasmtime 44.0.0 → 52.0.1` 改变 `engine_fingerprint`；44 产出的 cwasm 在 52
  下 6/6 报 `Module was compiled with incompatible version '44'`。重建是强制的，不是可选优化。
- **证据链：** `docs/reviews/v29-wasmtime-52-spike-2026-12-27.md` Q5；
  `docs/reviews/v29-engine-v2-candidate-2026-12-27.md` §3/§4；
  `v29/wasm/pgagent_wasm/runtime_manifest.json`。
- **处置：** 新 fingerprint 下重建 cwasm、追加 build/attestation；旧 44 build 行保持只读历史；
  extension 版本保持 `1.0.0`（manifest 内嵌，无 SQL/migration 变更）。
- **关闭：** 分支合入且两轮 gate 在合入树重跑通过；当前 candidate。

#### D-ENG2-02 — fuel 数值漂移，分类不变

- **判定：** `echo` 的 fuel 消耗从 383 变为 96；9 个引擎层向量的 reason/entered 分类
  逐项不变。fuel 数值不是跨版本硬承诺。
- **证据链：** candidate 报告 §3；`v29/tests/test_g5_executor_budget.py`。
- **处置：** 测试只断言分类与 entered，不断言具体 fuel 数；性能/预算结论不引用该数值。
- **关闭：** 分支合入；当前 candidate。

#### D-ENG2-03 — admission 与 engine 两代 parser 并存

- **判定：** resolver 仍为 `wasmparser/wit-parser 0.263.0`，52 内部带 `0.264.0`；合法
  `fiber` 的 surface 完全一致（`6f98b740…` / `b7ef464d…`），但这是临时混合代际。
- **证据链：** spike 报告 Q3；`v29/tests/test_g5_executor_trust_chain.py:541`（改为断言
  两个版本都在）；`v29/wasm/pgagent_wasm/Cargo.lock`。
- **处置：** `parser-v2` 同代升级 0.264；不得把混合代际写成“同代”。migration 17 已被
  G8-S WP1 占用、18 被 G5H H1 占用，parser-v2 需另排 19+。
- **关闭：** `parser-v2` 重固化 resolver digest 并重跑 admission 证据；当前 open。

#### D-ENG2-04 — 0.263 对 import-only component 的 panic

- **判定：** `wit-parser 0.263` 对 import-only component 在 `decoding.rs:1277` panic
  （rc=101）；0.264 返回结构化 `component_decode_error`。这是 44/0.263 已有的健壮性缺口，
  不是 52 引入的。
- **证据链：** spike 报告 Q3；`docs/reviews/v29-wasmtime-52-spike-2026-12-27.md` §5；
  `v29/wasm/pgagent_wasm/src/resolver.rs`。
- **处置：** `engine-v2` 只记录并复核 pgrx panic 边界；`parser-v2` 用 0.264 结构化拒绝关闭。
  生产路径可达性（经 `admission_binding`）未验证，不得写成已证明。
- **关闭：** import-only component 在 admission 路径返回结构化拒绝且无 panic；当前 open。

#### D-ENG2-05 — extension 版本保持 1.0.0

- **判定：** `runtime_manifest.json` 是 `include_str!` 嵌入，install SQL 不含引擎版本；
  换引擎只换 dylib 与 manifest，`G5_EXECUTOR_INSTALL_SQL_SHA256`、control、step 15 guard
  均不变。
- **证据链：** `v29/wasm/pgagent_wasm/src/trust_chain.rs:36`；
  `v29/migrations.py:5422`；candidate 报告 §1。
- **处置：** 不升 extversion、不新增 migration；引擎代际由 manifest digest 表达。若将来
  需要并行安装或改 SQL，再单独裁决 version bump。
- **关闭：** 分支合入；当前 candidate。

#### D-ENG2-06 — 两次同源构建字节不同

- **判定：** 同源、同大小（11,891,472 bytes）的两次 release build 的 SHA-256 不同
  （`69707a6a…` vs `d002af93…`），差异来自私有 target 路径与 Mach-O `LC_UUID`。
- **证据链：** candidate 报告 §4；`v29/wasm/pgagent_wasm/toolchain-v2.lock`。
- **处置：** 按 observed 记录，不声称字节复现；以行为、大小与符号一致为准。
- **关闭：** 不关闭；这是本机构建的已知 observed 限制。
