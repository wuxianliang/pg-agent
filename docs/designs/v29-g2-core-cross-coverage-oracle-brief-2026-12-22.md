# V29 M1 — G2-Core Scope & Cross-Coverage Oracle brief

日期：2026-12-22。来源：RepoPrompt Oracle plan chat `untitled-chat-67AA41`；完整导出为 `prompt-exports/oracle-plan-2026-12-22-203544-untitled-chat-67aa41-3564.md`。

本文件只固定 M1 的开发边界，不替代规格、矩阵或独立复核。

## 1. 目标

建立一个**不改变现有 G2 八门 receipt、原矩阵规范行和生产语义**的独立 cross-coverage v1：

- 保留 `v29-g2-receipt-v1` / `v29-g2-coverage-v1`。
- 保留 `accept --profile g2` 的八门组成、terminal classifier 和原 22 行结果。
- 保留当前 matrix row-set digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`。
- 新增版本化 scope manifest，为每行登记 scope、owner、requirement、子要求、允许的证据绑定和残余条件。
- 新增独立 runner/validator，派生 `v29-g2-cross-coverage-v1` 私有证据文档。
- 第一轮有效绑定后停止扩展 evidence framework，进入 M2 ports；M3 自主 dispose 是后续工程检验点。

## 2. 分层判定

- `G2 migration acceptance`：现有八门 receipt。
- `G2-Core conformance`：Cordis 自身拥有的命令、生命周期、恢复、接口和写边界。
- `G2 integrated conformance`：跨 G3/G4/G8 的完整执行、债务、交付及恢复。

三层不可互相替代。原始 G2 仍可保持 `not closed`，而未来 G2-Core 可以在有限范围内关闭。

## 3. 第一版输入

只绑定以下当次证据：

1. G2 base：`accept --profile g2` 新生成并验证的 receipt/coverage pair。
2. Role audit：`v29/tests/test_cordis_role_audit.py`。
3. G3s live：`v29/tests/test_cordis_slots.py --live`。
4. G4 barrier live：`v29/tests/test_terminal_barrier.py --live`。

第一版不要求重跑完整 G3 closeout，不引入 GC-08 130-case gate，不新增 migration profile 或第二套 migration runner。

## 4. Scope manifest 合同

建议新增 `docs/reviews/v29-g2-core-scope-v1.json`。每行固定：

- `row_id`
- `scope`: `core` / `integration` / `non_claim`
- `owner`
- `requirement`: `required` / `re_owned` / `deferred` / `non_claim`
- `claims`: 可验证子要求
- `evidence_bindings`: 允许的 gate、执行模式和证据范围
- `remaining_conditions`
- `source_ref`

绑定完整原始 matrix row-set digest；拒绝缺行、重复行、额外行和未知 gate。manifest 不允许直接指定 `assessed_result`；结果必须由 validator 推导。

## 5. 派生文档

建议新增 `v29/g2_cross_coverage.py` 与 `v29/tests/test_g2_cross_coverage.py`，提供：

```bash
.venv/bin/python -m v29.g2_cross_coverage
```

输出独立私有文档 `v29-g2-cross-coverage-v1`，至少包含：

- `run_id`、HEAD、tree digest、tracked-source digest；
- scope manifest digest 与原始 matrix row-set digest；
- G2 base receipt/coverage run ID 与 digest；
- 每个补充 gate 的名称、模式、profile、cases、terminal digest 与 source binding；
- 每行 `base_result`、`assessed_result`、证据引用与未满足子要求；
- 独立 `core_verdict`、`integrated_verdict` 和 domain-separated document digest。

`base_result` 永远是原 G2 coverage 结果；`assessed_result` 才是跨 gate 重算结果。

## 6. 预期结果（目标，不是已实跑结论）

| 行 | Base | Cross-coverage 目标 |
|---|---|---|
| COMMAND-API | partial | partial |
| PIN-COEFFECT | not_run | partial |
| EVENT-MODES | not_run | partial |
| LIFECYCLE-DEBT | partial | partial |
| CONCURRENCY-BYPASS | not_run | partial |
| SUCCESSOR-READY | not_run | partial |
| SUCCESSOR-CREATION | not_run | partial |
| 其他行 | 原值 | 不变 |

目标分区：原 G2 `2/2/11/7`；cross-coverage `2/7/6/7`。两个视图都保持 `incomplete`。

## 7. 必须覆盖的负例

- 缺失/不匹配/过期 base pair。
- static 冒充 live、错误 profile、缺 gate、重复 gate、错误 terminal、非零退出、超时。
- 手改 partial 为 pass、空 evidence、错用其他行 gate、删除未满足子要求。
- matrix/scope/gate source 未授权漂移。
- re-owned 自动算 pass、deferred 改成 non-claim、fixture 冒充生产 writer。
- 执行期间 HEAD/tree/source 改变、重复 run ID、覆盖私有证据。

执行模型复用 B7/GC-09：串行、有限超时、scrubbed environment、不自动重试、前后输入一致、私有目录 0700/文件 0600、`O_EXCL`、写后重读、无有效证据不产成功文档。

## 8. 明确不做

- 不修改生产 SQL、runtime、native、migration profile。
- 不修改原 G2 矩阵机器可读行或八门 receipt。
- 不把 partial/deferred/re_owned 计算成 pass。
- 不恢复已撤回的 28-method API。
- 不新建第二套 migration 或 evidence 存储系统。
- 不追求 22/22 pass。
- 不引入新的授权、签认或激活流程。
