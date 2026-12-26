# B1 FULL reader 两项静态映射冲突 — Oracle 裁决输入

状态：发现于 FULL actual 输出之前；UNRESOLVED，不是运行失败或 PASS。本文件是新追加协调材料，不改冻结输入、源码、reader、配方或现有 package。

## 范围与已接受事实

用户授权 DP2 → fresh278/audit → FULL1/audit → FULL2/audit → B1 release，并授权按 Oracle 裁决修订。当前 worktree wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b，branch v25/m0-baseline，HEAD324ca7396b7f72ce5de8555766162bed618a630f；source750/closure46 aggregate9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615。DP2已静态接受，活跃包 lanes-v05/{prefix,full1,full2}。

唯一fresh278正在原caller中运行；不能重启、改源码、改其输入/包/pins。prefix接受规则与完整独立审计保持。FULL1/FULL2从未启动且继续LOCKED；完整finite remaining0。新发现不等于prefix已失败，也不自动要求中止它。

FULL独立静态准备者035F4C27的完整报告在 prompt-exports/v25-m1-b1-original-full-independent-20261114-u692p21x/{READ-PLAN.md,MAPPING-CONFLICTS.json,SOURCE-ANCHORS.json,SOURCE-REFERENCES.json}。该准备未读任何当前run输出，未执行producer/evaluator/seal/consume/测试/PG/网络/Git。actual全部UNRUN。报告保存原31断言、20计数和74源码锚点，静态引用xattrs为NOT_CAPTURED而非完整capture。

## 权威原配方语义

原 FULL-INDEPENDENT-AUDIT.json（7400 B / a8e53dd875a008e0136762f3e4489c3d59d83c192399ff1a8962f2de828a09c6）位于 prompt-exports/v25-m1-b1-validation-preparation-20261113-01/recipes/，DP2 recipes副本字节相同。phase-sequence原断言：

1. Original23 compile-prefix validated early; A2/A3 each278 prefix and A4 original phase at its proper timing.
2. Actual producer->live return->original uncached evaluate->capture/readset->_same_readset->seal paths; original consume verifies[:278] and A4 at original resolution timing.
3. late-catalog original typed_equal; all284 command rows/expected exits/order/admission/raw/terminal/dependency joins complete; four integer env and H42 suffix in same batch.
4. Worker AFTER present and current source/python/external stable. No post-exit evaluator/seal/consume reconstruction.

其他全部原FULL义务保持：exact6634 requests/607 obligations/6679 assertions/30golden/3mutants/6overlay/proof_validator；A2=224813、A3=762/3locks、A4 PGNUM24672/27detectors/229responsibilities；sole PG owner/真实准入与tokens/连接IDLE/事务/RETURNED；三层actual exit0、完整资源监控清理序列、原supplemental7markers/4pins/12anchors与完整producer/schema/metadata。两批分别fresh并独立接受，不拼接。

## C01：A4 seal count 与原阶段时序冲突

受影响 reader：prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/static/static-reader-v3.py（68576 B / 3c6572131a2c5433029cb9e76d6f588c8ef6e4aa120b470dc771cc04721841bf）。_check_seals第512行：

```python
expected_counts = {'A2': 278, 'A3': 278, 'A4': 284}
# 第542行
require(seal['command_digests'] == digests[:expected_counts[name]],
    'seal_command_digests:' + name)
```

SUCCESS-SCHEMA-MAP-v5.json（82976 B / 408ae25611bed8295ce0fce05c4e0cc44b9d601b618d5d9899ffdcacaca8e4a9）/lane_contracts/full1/seal_command_counts/A4同样为284，full2对应义务相同。

原源码 v25/harness/m1_b1_suite.py run_formal_candidate 第425–437行：先_run_case_phase → run_prior_sealed → prior-after-a4-before → diagnostic可停止 → run_a4_sealed → observe_boundary('a4-after') → python_integer_environments → late load_catalog/typed_equal → build_resolutions。原 phase_facts.evaluate_phase 在当前命令前缀上seal；A4 detector的PGBuilder采用独立commands副本（m1_b1_pg.py:39–55）。4 integer-env＋2 H42命令在A4 seal之后；因此静态源码派生A4 seal278，而late最终284仍必需。actual尚未读取、计数仍UNKNOWN。root已直接核suite时序和reader上述代码；不是据运行输出调整期望。

## C02：最后 observation 与原consume冲突

同reader _check_full_consume 第785行：

```python
require(rows[-1]['boundary'] == 'a4-after', 'consume_final_boundary')
for name in ('A2', 'A3', 'A4'):
    # 原reader另要求每项consume-before/after各一次、有序，且在a4-end之后
```

schema也把final_boundary写成a4-after。原源码suite在a4-after后调用build_resolutions；m1_b1_resolutions.py:207–208按(A2,A3,A4)依次regression_facts；m1_b1_phase_facts.consume:1049–1080会追加name+':consume-before'和name+':consume-after'，完整校验原seal和原command-prefix/readset、源稳定，失败抛错。root已直接核这三个源码片段和reader。完整成功序列不能既保存全部consume observations又以较早a4-after结尾；不能删/重排observations或修改生产者迎合reader。

## 待裁决

请逐项判断C01/C02：原权威谓词与私有映射错误如何区分，是否可有界纠正FULL reader/schema而完整保留原合同，还是触发原计划§6.3停止/显式修约。给出准确正/负控和独立接受条件，不将synthetic/schema3或driver0当生产PASS。

必须给出不触碰运行中prefix输入的无环交付路线：哪些新版本reader/schema/FULL-only lanes及依赖需要显式新pins/reserve/封存/接受，如何保留旧DP2和prefix历史，如何保持source750、冻结689、三函数、生产控制/预算/Q不变。不得覆盖lanes-v05、全局替换源SHA、静默rebase、重跑finite或prefix、预先启动FULL。prefix失败则仍按原停止/Q规则；新映射修复不授权任何新生产机会。

还请区分可并行的静态纠错准备与只有prefix独立接受后才允许的FULL1实际准入/调度。所有未知保持具名UNKNOWN；不修改业务false字段，不提前Git写或发布B1 release。
