# v26-W2 制品信任链与最小执行纵切 — conformance matrix

日期：2026-12-05 · 状态：**W2 spike gate 实测通过** · 性质：spike 证据矩阵，不是生产批准

权威计划：`docs/plans/v26-w2-trust-chain-plan-2026-12-05.md`。机器 state 严格使用 `pass/fail/not-applicable/missing`。本矩阵只按下列 evidence run 回填；它不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。

## 正式 gate

```bash
uv run --frozen python v26/w2/run_checks.py
```

实测：已运行。stdout 末尾 `RESULT PASS`；exit code：`0`。
run id：`w2-20261205T030153Z-27505x711000`。
证据目录：`v26/w2/evidence/w2-20261205T030153Z-27505x711000/`。
汇总：`pass=66, fail=0, not-applicable=0, missing=0`；red cases：无。

独立复核：2026-12-05 协调者另行复跑同一命令（同一最终源码树），run id `w2-20261205T030734Z-37372x945000`，同样 `RESULT PASS`、exit code `0`、`pass=66 / fail=0 / missing=0`。两次运行相互独立，均落在 `v26/w2/evidence/`。

## Case × 必需观测矩阵

| case_id | kind / level | gate 焦点 | evidence JSON | state | 备注 |
|---|---|---|---|---|---|
| W2-POS-01 | positive / gate | 完整信任链、zero-import、fresh lifecycle、receipt、probe output | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-POS-01.json` | `pass` | 7/7 cells pass；guest output 66 bytes；receipt count 1 |
| W2-ZI-01 | adversarial / gate | host import / 未知 export 在 ABI 阶段拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-ZI-01.json` | `pass` | 4/4 cells pass；pre-guest rejection，receipt delta 0 |
| W2-01A | adversarial / gate | inline source tamper 被 DDL CHECK 拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-01A.json` | `pass` | 2/2 cells pass；catalog zero delta |
| W2-01B | adversarial / gate | external source bytes tamper 被 loader 在 `artifact_source_verify` 拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-01B.json` | `pass` | 5/5 cells pass；`deserialize_attempted=false` |
| W2-02A | adversarial / gate | inline cwasm tamper 被 DDL CHECK 拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-02A.json` | `pass` | 2/2 cells pass；catalog zero delta |
| W2-02B | adversarial / gate | external cwasm bytes 对调被 loader 在 `cwasm_bytes_verify` 拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-02B.json` | `pass` | 5/5 cells pass；未 deserialize、未进 guest、receipt delta 0 |
| W2-02C | adversarial / gate | attestation 缺失/错绑分别被 loader/FK 拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-02C.json` | `pass` | 5/5 cells pass；runtime missing-attestation 与 DDL FK variant 均有证据 |
| W2-03A | adversarial / gate | engine fingerprint 不匹配在 build 坐标阶段拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-03A.json` | `pass` | 5/5 cells pass |
| W2-03B | adversarial / gate | compiler-options digest 不匹配在 build 坐标阶段拒绝 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-03B.json` | `pass` | 5/5 cells pass |
| W2-03C | adversarial / reference | digest 正确但 malformed cwasm 在 deserialize fail-closed | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-03C.json` | `pass` | 4/4 cells pass；reference case 的已分配检查均执行 |
| W2-04A | adversarial / gate | 同 backend 同 fiber_label 跨 step 无可变状态继承 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-04A.json` | `pass` | 6/6 cells pass；两次独立 Store/Instance |
| W2-04B | adversarial / gate | 同 execution_id 跨 attempt/rollback 无可变状态继承 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-04B.json` | `pass` | 7/7 cells pass；attempt1 rollback 后 residual receipt rows=0 |
| W2-04C | positive / reference | 跨 backend 标记不互污染 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-04C.json` | `pass` | 5/5 cells pass；reference case 的已分配检查均执行 |
| W2-04D | control / gate | known-reuse control 能检出继承 | `v26/w2/evidence/w2-20261205T030153Z-27505x711000/W2-04D.json` | `pass` | 4/4 cells pass；memory/global/table/handle 四类均检出继承 |

## Assertion × case 覆盖矩阵

| assertion_id | 覆盖 case | expected 摘要 | state | evidence refs |
|---|---|---|---|---|
| `chain_order_exact` | 11 个 runtime/reference case | A→B→C→D→deserialize→ABI 顺序，失败即停 | `pass` | 各 case JSON `cells.chain_order_exact` |
| `receipt_zero_delta` | 7 个 guest entry 前拒绝 case | `step_receipt` 差量为 0 | `pass` | 各 rejection case JSON |
| `digest_actual_matches_declared` | positive 与篡改负例 | 正例匹配；负例 mismatch 且被拒 | `pass` | W2-POS-01/W2-01B/W2-02B |
| `deserialize_not_attempted` | W2-01B/02B/02C/03A/03B | `deserialize_attempted=false` | `pass` | 各 rejection case JSON |
| `deserialize_fail_closed` | W2-03C | malformed cwasm 在 deserialize 阶段 fail-closed | `pass` | W2-03C JSON |
| `zero_import_closed_world` | W2-POS-01/W2-ZI-01 | 正例 imports empty；负例 ABI 拒绝 | `pass` | W2-POS-01/W2-ZI-01 JSON |
| `fresh_creation` | positive/W2-04A/B/C | 每 step/attempt 新 Store/Instance 且释放事件齐全 | `pass` | 各 positive/freshness JSON |
| `guest_initial` | W2-04A/B/C/D | fresh 首读为固定初值；control 复用读出旧标记 | `pass` | W2-04* JSON |
| `guest_write_readback` | positive/W2-04A/B/D | 当次 marker 精确读回 | `pass` | 各 positive/freshness/control JSON |
| `guest_inherited_markers` | W2-04A/B/C | fresh path 无先前 marker | `pass` | W2-04A/B/C JSON |
| `sensitivity_control` | W2-04D | known-reuse control 逐类报告继承 | `pass` | memory/global/table/handle 全 true |
| `receipt_coordinates_exact` | positive/W2-04A/B 成功结算格 | receipt 坐标与验证链完全一致 | `pass` | W2-POS-01/W2-04A/W2-04B JSON |
| `output_commitment_spot_check` | W2-POS-01 | 独立 canonical-CBOR recomputation 等于 receipt output_hash | `pass` | W2-POS-01 JSON |
| `rollback_zero_residual` | W2-04B | attempt1 rollback 后 residual receipt rows 为 0 | `pass` | W2-04B JSON |
| `ddl_write_rejection` / `catalog_zero_delta` | W2-01A/02A/02C-DDL | 写时 constraint/SQLSTATE 拒绝且无 catalog residue | `pass` | W2-01A/W2-02A/W2-02C JSON |

## 四态汇总

| state | count |
|---|---:|
| pass | 66 |
| fail | 0 |
| not-applicable | 0 |
| missing | 0 |

## 独立复核摘录

- positive artifact digest：`a0b1d7973d8a64b7333d748d3a0aa3cce87b327146001527df6da54f7e3fcef1`。
- positive component SHA-256：`aa460cb246576821a21dc3634f01600484494399d89ca71af20bd476d1badf34`；probe contract matches=true。
- authoritative DDL SHA-256：`d67a0defe1870bdfef72e8cf3e9cbeb999c3d4e72badd4885411f5234f087852`。
- catalog coordinates SHA-256：`4e6e5b48aa797f928ef40e80fa10a18d536f87b9a04f9f90c1163b46b59ba2c9`。
- runtime manifest SHA-256：`4dd0a2368e5853741f72e70a10d75e0a16149eea9e2e5a8f55d9880ba2d5c5ea`。
- 协调者独立 Python 重算 W2-POS-01 spike-local input_hash：`36eabe2875974719091f0eaee212c3143b73db890bf83bce4cdccabea6ad0ba9`，与 executor result 和 persisted receipt 完全一致；preimage length 149 bytes。
- W2-POS-01 output_hash 由 harness 独立 canonical-CBOR recomputation 通过；recomputed=`8d1ed3fbab69ec1a6c70d0944912dfc522797e968d536cacdc1258bf25310c73`，与 receipt 相同。

## 边界文本

本矩阵只支持 W2/P1 在指定 spike 版本、夹具、角色、调度及故障窗口下的四态判断；不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。66/66 pass 是 spike gate 结果，不是生产安全性、生产指纹、生产 external-ref、生产权限或生产 commitment vectors 的证明。
