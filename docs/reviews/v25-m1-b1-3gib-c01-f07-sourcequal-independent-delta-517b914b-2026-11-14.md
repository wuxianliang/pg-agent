# C01 F07 源码/资格 delta 独立审计 — 2026-11-14

结论 **F07_ACCEPTED_WITHIN_SOURCEQUAL_SCOPE_WP1b_PENDING**。非实施审计者 `517B914B-2FEE-4614-BF5F-33D04F5E629E` 未发现本次 F07 具名 delta 的具体缺口。全 WP1 尚未接受，旧 r3 **REJECTED 保持**；最终 verdict 须合并 WP1b 最终封存包的 F01–F06/F08 及必要反向 pins/reserve delta，root 另行接受，launch_authorized=false。

权威范围是当前执行计划§4.1及实施 Oracle 对账 I01–I21。没有再次调用 Oracle，没有读取修改中的 dp2-v6 包、修改被审文件、重跑控制/业务/producer/evaluator/consume、生产/PG/provider/full finite，亦未进行 Git 写操作。本次仅执行自写 stdlib 文件/hash/AST/集合核验，独立工件 O_EXCL 新建，私有目录0700/文件0600。原 r3 已证未变域不泛化重审。

相对根：`Q=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/source-qualification/f07-sourcequal-v3/`；`A=同campaign/independent-audit-517b914b-f07-delta-03/`。19项独立核验、90个工件pin实际复核，另逐字节复算750项source。此数字不是新业务测试通过数。

## 实际代码与 inverse

唯一源码 delta：`v25/harness/m1_b1_resolutions.py`，原18042B / `5660e44304f7dc28d6e685c2fd8b8b670042b0f341c2759d9e0c6545b4118056` → 当前19143B / `57ac65e9fe12f6a8d883308fe8190aad44ceae1c16be194dbff842fd9e5162d0`。保存的.before与旧f27源清单该行一致；新清单和源码include规则同为750项，余749项字节不变。closure46成员、解释器/version与上次一致，仅source_aggregate包装变化。

当前源码 :30–35 固定唯一design路径及三组字节pin，:61–77实际顺序为：

```python
require(sum(row['path'] == _B1_RSS_3GIB_DESIGN for row in old_files) == 1,
        'b1_rebase_rss3gib_design_set')
# 仍按原691循环，canonical/lib走原insert-only分支
raw = (ROOT / row['path']).read_bytes()
if row['path'] == _B1_RSS_3GIB_DESIGN:
    old_size, old_sha = _B1_RSS_3GIB_DESIGN_OLD
    append = raw[old_size:]
    require((row['size'], row['sha256']) == (old_size, old_sha)
        and (len(raw), sha256(raw)) == _B1_RSS_3GIB_DESIGN_CURRENT
        and (len(append), sha256(append)) == _B1_RSS_3GIB_DESIGN_APPEND,
        'b1_rebase_rss3gib_design_inverse')
    raw = raw[:old_size]
require(len(raw) == row['size'] and sha256(raw) == row['sha256'],
        'b1_rebase_inherited_source_drift')
# unchanged仍689，返回原old_689_sha256及method_preservation形状
```

独立读取design实际字节，结果为：

| 对象 | bytes | SHA256 |
|---|---:|---|
| 当前整文件 | 53049 | `d240ac2f22fdc69de9880ce121c2bd6a7318c111ae1f0f51d96cd20e3d5213be` |
| 唯一授权追加段 | 1792 | `3689daef59c5cbe3e3d497e6cf292bffd2ed3ebf19b1ae0245a019fa7abf5007` |
| inverse后旧前缀 | 51257 | `e11af25e02183261c411126c50578c0a1670b8f77e4a027632465542a5bf63e4` |

旧 `CURRENT-A4-SOURCE-691.json` 未覆盖（432640B / `35a3df838ccb5f68b854aa2bcdecd75c19c020d93383e5a5f96730d909b3a398`）；唯一design row仍旧51257B/SHA。除canonical/lib外689项中，688项当前bytes exact，design只在上述全部检查后截回旧前缀，继续原row判定。原689行canonical摘要仍 `3216ceea436e2c07f6140d195ff91dfa46b2eeb3e0f6cd41b518cb605e6b4dad`。未将收据当作文档输入，也未引入任意append豁免、新baseline或新live external依赖。

独立AST逆向移除四常量、一条唯一design-set检查及一个精确inverse分支后，与旧模块AST完全相同；其余所有函数逐字节相等。canonical/lib仍原302/5行insert-only，run_prior/run_a4/_request_bytes_equal及RSS三文件保持上一阶段字节。

尤其 `verify_resolution` 当前仍3620B / `da2dbd229f98bf64d0185c6176e2da31688270faa3ddb199605867eb4cf0c533`，:245读proof facts后在:251–252执行：

```python
if proof_id == REBASE:
    typed_equal(facts, rebase_facts(builder))
```

所以生产验证仍重新读取原绑定manifest与实际源码，重算完整facts再比较；不是只读取独立inverse收据就放行。原业务proof验证代码没有被修改。

## 控制与七域依据

已读两控制脚本及原执行intent/exit/stdout/stderr。主19项中正控直接调用当前production.rebase_facts；变异使用同一真实函数code object加隔离read-path/globals副本，保持生产module globals identity；verifier控制仅隔离候选身份import，REBASE分支仍用真实rebase_facts。追加2项对其他旧文档的append/同长修改，仍原严格拒绝。审计者没有重跑这些控制。

21条记录覆盖：旧rebase对当前design确实拒绝；当前生产rebase接受且facts与旧文档counterfactual相同；同长追加段变异/任意append/前缀变异/截断/旧未修约文档/错误old size或SHA/重复或缺design row拒绝；同步整文件pin后追加段仍拒，合法追加inverse后原row仍拒坏前缀；其他Rust和canonical/lib旧字节变异拒绝；其他旧文档两变异拒绝。未改verify_resolution接受正确facts，伪造old_689 digest以 `b1_response_value` 拒绝。实际reason与expected逐条相同，不能以PASS标签替代这些目标。

source-recheck、B1Inputs、主F07 controls、有界R4及追加controls五个独立执行记录均actual0/timeout=false/stderr0，流pins匹配；主19+追加2，未重跑原RSS21/full-entry或昂贵finite。

七行原ID顺序及完整previous_domain对象与已核v2精确一致；处置限定如下：

| 原域 | 本次变化/复用的实际依据 |
|---|---|
| source/frozen689/insert-only/three-functions | 新750实际bytes/aggregate；唯一resolutions delta、旧691与精确design inverse、688exact及原冻结面 |
| B1Inputs/external/Python | 新candidate fresh capture(full_python)+check actual0；capture.source及AFTER.source为新源；python/external/external_binding对象与前capture exact，仍绑定原f64声明与root修约收据，不代签未来fresh lane |
| R4-original-named-predicate | 新candidate有界actual0/check_count1；r4-rebind.py与前版bytes相等；原run_prior、唯一run_a4 statement inverse及重复/normalized拒绝保持 |
| W1R/lifetime/glue | regression/glue/lifetime相关实现及tests bytes不变；受影响rebase由本次实际code-object控制覆盖，finite remaining0不重开 |
| W2/W3 | process/outer/recovery及bounded tests不变；这些控制不调用rebase；复用前RSS21与真实disk whole-entry actual0的行为证据，不改称新candidate实跑 |
| W1 copy/equivalence | 原copy/source-controls adapter、tests与run_a4字节不变，仅source包装重绑定；不声称新live producer链 |
| schema/supplemental | **PENDING WP1b**；new_receipts为空，新aggregate/module pin及F01–F06/F08真实形状映射待最终seal后delta核验 |

复用证据列出的15个行为输入pin实际匹配，且均在749未变source内；没有仅因aggregate变化一概废旧资格或把旧资格重发成新运行身份。B1Inputs实际external键为binding_scope/dynamic_documents/external_binding/files/restore_mappings，Python键为full_entry/provenance/runtime_verified；这里只核新capture与原资格的等价，不接受修改中reader的F06/F08处理。

## 边界与后续

本阶段F07源码/资格delta可供最终包绑定；新的source aggregate为 `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，旧f27/v2保留历史，不再作为最终candidate。尚未核WP1b私有映射、真实形状控制、preflight新attempt语义、失败明细落盘、包反向pins或reserve连带变化；等待用户给最终seal后，仅审这些具名delta及未改域pins，不重开原27KB报告的所有域。

本报告不是全WP1/root静态接受，也不是prefix/FULL生产或3GiB成功保证。原r3的F01–F05拒绝与后续具名F06/F07/F08归因均保持；F07接受范围不可用来提前解锁生产。

## 关键输入及独立工件pins

| 文件 | bytes | SHA256 |
|---|---:|---|
| `Q/FINAL-SOURCE-QUALIFICATION-HANDOFF-v3.json` | 4191 | `9e97aae1c31b71511bf26cf4080f76df2bf7e252076174c076cca4afff5e98aa` |
| `Q/QUALIFICATION-REBIND-v3.json` | 44091 | `2bc17de3a616771849bcd7f43611510edbad5f49d9dc8d1a40d113bdd14b11cb` |
| `Q/CANDIDATE-SOURCE.json` | 121408 | `e5aa302db16b196d395dc8938aa4ec886df975f3e2a9eb7f74c1e778bcaefcb7` |
| `Q/CANDIDATE-CLOSURE.json` | 1812 | `db2b482e21101963be811edd856e5801f387f8bae28875ec22239d9641ab628c` |
| `Q/F07-REBASE-CONTROLS-RECEIPT.json` | 6950 | `e95c255e01c2b9b7f6549e09e75c2ee364f9cacc4df6b32caa108c5438cddc0d` |
| `Q/F07-OTHER-DOC-CONTROLS-RECEIPT.json` | 1154 | `c9b212bb986e8b5a8c34ef85afd3e1fa193562cf02b29a2a8bd5e6d23a9977b0` |
| `Q/f07-rebase-controls.py` | 10812 | `f33bd2b2bdaa8d8062132ad1bbf4dbd19518e1903132d1884657233b68ee1b15` |
| `Q/additional-doc-controls-and-handoff.py` | 2889 | `be18f39efc9fce4b94e593bdb01339be50a1510666a58dd29ecdce38b2bf763d` |
| `Q/inputs-v3/QUALIFICATION-RESULT.json` | 2803 | `6ab78390ecdc5406fe763ddea233bb5007d1e6c0f9bbea8763f4cd101d86c0d1` |
| `Q/R4-REBIND-RECEIPT.json` | 1746 | `d79212c8f94373028da69dd759d43313131e814e04bf5b1a4f418693403451ba` |
| `Q/REUSE-EQUIVALENCE.json` | 7025 | `8b964d27fb587f266c31d5acdeb7a9b104873863ed74023bcc4308ea4cc1c512` |
| `A/audit-f07.py` | 13511 | `449ea47370e657ac14a6d1bb0ad644e9ff31a6a279a404c6bd5419a5616c869c` |
| `A/F07-INDEPENDENT-SOURCEQUAL-DELTA-RECEIPT.json` | 39846 | `8257d31ff7f4d3580eda90118699bfeb0233e8a15e1f95a7492f62ffe6c3d0f1` |
