# C01 WP1a 独立静态核验 checkpoint — 2026-11-14

审计者 `517B914B-2FEE-4614-BF5F-33D04F5E629E`，非实施者。结论 **WP1a_ACCEPTED_WITHIN_SCOPE_WP1b_PENDING**；这是阶段 checkpoint，不是全 WP1 / DP2 接受。`WP1_accepted=false`、`launch_authorized=false`，root 另行接受。没有发现本阶段具体阻断缺口。

已读本日 closeout execution plan 与 Oracle reconciliation；只读当前源码及 source-qualification 证据，独立执行 stdlib 文件/AST/hash 核验。没有运行被审计控制、producer、evaluator、consume、生产、PG/provider、归档或 Git，没有调用 Oracle。没有读取或修改尚未封存的 `dp2-v6/`。独立工件以 O_EXCL 创建；私有目录0700、文件0600。27项独立核验通过，101个不同工件的引用pins实际读取匹配；另独立核验750个source成员实际bytes，不能把这些数字解释成生产测试数量。

## 当前源码、冻结面及阈值

source750 / closure46，实际重展清单并逐文件复算，aggregate `f27ed17f73480757b03bdfac8a22f6c61495ef7b025e56f6af552ac0eaac500a`。与原9691集合完全相同，746项bytes不变；恰好三个实现文件加已授权design追加四项差异。没有以aggregate改变废弃所有旧资格。

| 当前源码 | bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_process.py` | 38857 | `63534dcfd4ff79d8ce82760753d42453bc353e91def224a9118824e480676ff4` |
| `v25/harness/m1_b1_outer.py` | 59376 | `d714d66db96b71f9a7a9d11cec744a3fa08770071c4e66b99e436fabc4dc9af1` |
| `v25/tests/test_b1_recovery_controls.py` | 50997 | `4341959175cfe0f4985ff1d643d2c88f2e21b4362034385d9ae7d410d8b346cf` |
| `docs/designs/v25-rust-control-pump-2026-11-06.md` | 53049 | `d240ac2f22fdc69de9880ce121c2bd6a7318c111ae1f0f51d96cd20e3d5213be` |

三个完整文件对旧已接受source行及保存的before字节做唯一批准变换比对：process增加具名常量并替换default；outer增加import并替换capability与执行阈值；recovery获取owner并替换PLAN值。没有其他文件内差异。因此采样/接口/reason/业务谓词及非B1的2GiB字段没有附带改变。

可供root实现review的实际关键摘录：

```python
# m1_b1_process.py:18–22
B1_SAMPLED_RSS_LIMIT_BYTES = 3 * GIB
# LIMITS: group_rss_bytes=B1_SAMPLED_RSS_LIMIT_BYTES
# owned_b1_command, line 675: 严格大于才拒绝
elif row['group_rss_bytes'] > limits['group_rss_bytes']:
    resource_reason = 'b1_resource_group_rss'
# m1_b1_outer.py:630ff capability
# limits: owned_rss=B1_SAMPLED_RSS_LIMIT_BYTES
# Guardian.tick, line 742ff: owned集合 + live foreground parent
rss = sum(observed[pid][3] * 1024
          for pid in known | {self.parent['pid']} if pid in observed)
# heartbeat先write，再资源拒绝；line 752
resource_required(rss <= B1_SAMPLED_RSS_LIMIT_BYTES,
                  'b1_guardian_rss_resource')
# test_b1_recovery_controls.py:475: PLAN
# group_rss_bytes=owner.B1_SAMPLED_RSS_LIMIT_BYTES
```

原691清单排除canonical/lib得到689，当前688项exact；唯一例外design追加1792B，移除后51257B / `e11af25e02183261c411126c50578c0a1670b8f77e4a027632465542a5bf63e4`，与旧整文件SHA一致。canonical/lib仅原批准302/5行插入，当前SHA分别 `392f7754984b700fd9a3a0f9982b6ea97b34481a5275f46afcb5cacd2dc6900c` / `2b9db59fce052aaaf3dc5bdf7be91b9ae69fe57e96146029dcde50589b19a2ee`。

三函数原字节独立截取核验：run_prior1550B / `03fb5224ecf4e6194be51f77357e9aceb9edee2c36f68c2950dfab4c41935568`；run_a41569B / `486c5d973e6a6960844c4005a33d8880f9e60b23c9cc04dfc90899609d0252d2`；_request_bytes_equal713B / `564593d46c7434246a0273b6ee5f6fd4cb47ee17ed45535269450b541863929b`。run_a4唯一批准statement inverse独立恢复1525B期望SHA `6ec44b98b99d2899b29c27a94cebd59d5d2fd501706b96810eb1cab4a45524e6`。

## 21 controls 与真实 whole-entry 证据

21项是3 whole-file exact transforms + 9 AST/interface mutations + 4 Guardian + 4 inner command + 1 PLAN-only。已读脚本，动态控制用 `types.FunctionType(fn.__code__, dict(fn.__globals__) + isolated collaborators, ...)`，断言code object恒等；Guardian复制真实__init__/tick、inner复制完整owned_b1_command；并非另写比较器。生产module globals保持identity不变的断言位于末尾。内存样本是整数，不分配3GiB；Popen为隔离协作者。

两组各实际记录2GiB、2GiB+1024、3GiB接受，3GiB+1024拒绝，reason分别保持 `b1_guardian_rss_resource` / `b1_resource_group_rss`。Guardian记录含live parent、排除无关sibling、heartbeat先于拒绝；PLAN-only在写PLAN后停止，不运行历史driver。AST负控是辅助证据，执行边界由真实code object控制记录证明。执行record actual0、stdout记录count21，stdout/stderr pins已核；审计者未重跑这些控制。

最终whole-entry是原测试脚本fresh evidence重新执行，argv保持 `python -I -B v25/tests/test_b1_full_entry.py --python-closure ... --python-closure-size 25793 --python-closure-sha256 18d81bf9e61b420482be736e64abb59fdb46edbd077e5c666368c2afa576d4da --evidence-dir <fresh>`，只换evidence-dir，cwd/env与旧intent精确相同，记录actual0 / timeout=false / stderr0。原actual1 / `b1_guardian_start_free`及所有失败attempt均保留。

此入口实际语义：whole-entry driver逐项执行F01–F23及F24–F26 transport控制；F26直接构造真实Guardian → `Guardian.launch` → 原flagged worker bootstrap，在closure pin故意错误处拒绝，未进入worker业务，未创建batch。核对实际F26capability的owned_rss3221225472、两层exit2/classified2及registered cleanup gone/errors空。它是whole-driver actual0与真实disk资格证据，绝不是生产prefix通过或原isolated F26 seam冒充whole-driver成功。`environment_pending=false`只取最终v2语义。

## 七域原ID / 输入与处置

七行顺序、ID及每个original_domain对象与原QUALIFICATION-DOMAINS逐项相同；其原收据pins、新candidate以及新增收据pins均实际读取核对。

| 原ID | 本阶段实核依据及边界 |
|---|---|
| source/frozen689/insert-only/three-functions | 上述当前750bytes、原集合、文档inverse、insert-only与三函数 |
| B1Inputs/external/Python | 新capture/check actual0；external/external_binding/python与旧capture对象精确相等，仅source变化；closure46集合/解释器/version与旧相等，新probe记录stdout与closure一致 |
| R4-original-named-predicate | 新有界actual0/check_count1；脚本与旧版仅SOURCE-PINS路径重绑定；原statement inverse与duplicate/normalized拒绝不变，未重跑完整R4 |
| W1R/lifetime/glue | regression/glue/lifetime输入bytes仍旧source exact；静态glue/rehome记录actual0，资源变更由分支controls覆盖；finite remaining0不重发 |
| W2/W3 | W2/W3 diagnostic actual0；最终真实disk whole-entry actual0；旧actual1完整保留 |
| W1 copy/equivalence | copy seam actual0及静态inverse/rehome/glue；producer/test输入不变，仅此有限范围复用，未新跑live producer |
| schema/supplemental | **PENDING WP1b**，new_receipts空、FULL映射未代签 |

## 待封存后核对，尚未授予接受

WP1b当前尚未交付最终seal，因此FULL61/18consume/36端点（00024/00060与严格配对）、每次seal/readset/facts/时序/资源样本/proof关联、实际配方逐层入口拓扑、四层3GiB、reserve新增输出域与物化扣除公式、三lane包pins DAG及root授权门，全部 **PENDING**。最终唯一全WP1独立报告将写入这些实际代码摘录/字段和pins，供root聚焦Oracle实现review；本checkpoint没有用计划或PASS标签替代上述证据。

root唯一ROOT-DP2-ACCEPTANCE仍待全WP1独立接受后按计划另签，且静态收据必须launch_authorized=false。本阶段不新增门，不自修问题，不将归档或historical qualification解释为源码/生产通过。checkout HEAD/branch仅引用已封存交付上下文，本审计依用户禁Git要求未重新调用Git核对。

## 精确工件pins

source-qualification相对根 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/source-qualification/`；独立私有根 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-wp1a-01/`。

| 文件 | bytes | SHA256 |
|---|---:|---|
| `full-entry-retry-01/FINAL-SOURCE-QUALIFICATION-MANIFEST-v2.json` | 5172 | `abce23867e01e42819d6b67319d50c09291f4823410bc3c94f0806be194b2166` |
| `full-entry-retry-01/QUALIFICATION-REBIND-v2.json` | 31354 | `edcd38b3ae0610e0ccd5d156afb50b4efa4b9eed1fd2a63bca050eca6947f8a5` |
| `CANDIDATE-SOURCE.json` | 121408 | `429098275045adcc8fc8e2ddd72d0f9ed97136450ed442106688e5ed77dfeef8` |
| `CANDIDATE-CLOSURE.json` | 1812 | `f2be9727aa025e1eb1a5063e9697f8612987e00f2a02819a82002cd0eacaa687` |
| `BRANCH-CONTROLS-RECEIPT.json` | 7581 | `985cbeaad8163e337c8f47172e02f170194dd1aab937ab3cc881fea8386d4d4e` |
| `guard-controls-v1.py` | 12424 | `3e87251c8e09a6564902e9256530fedd12b2e935cb56108befb3e3506173fb59` |
| `full-entry-retry-01/FULL-ENTRY-RETRY-DELTA-RECEIPT.json` | 5327 | `06b1f03680bbabf717383f1feccb4b62c751cffd40361451a5fc33a531abda45` |
| `independent audit-wp1a.py` | 14942 | `f29433fd956e0f2a66d893da0caf44b4bdcfa6fdeb3aa5b8790a80853d72a9d2` |
| `independent WP1A-INDEPENDENT-STATIC-RECEIPT.json` | 53807 | `23efebf54f90649341ca2e17097108ee2ab61b8162e82c5f8514ed0775f7eb42` |
