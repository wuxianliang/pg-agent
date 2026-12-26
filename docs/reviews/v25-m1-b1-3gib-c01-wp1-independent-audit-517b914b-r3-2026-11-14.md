# C01 WP1 r3 独立静态审计 — REJECTED — 2026-11-14

审计者 `517B914B-2FEE-4614-BF5F-33D04F5E629E`，非实施者。唯一被审冻结输入为 `dp2-v6/FINAL-STATIC-DELIVERY-v6-r3.json`，20120B / SHA256 `73f2105a3ef3fc6555be345ebae65fa0941d61fc6f2e7fa52941ef8a76a98f8f`。**全 WP1 静态结论 REJECTED：F01–F05 为具体阻断。** WP1a checkpoint 的范围内结论保持；本报告不授予全 WP1 接受、root 接受或任何生产启动权。

本报告供 root 对冻结 r3 作一次聚焦 Oracle 实现 review。私有文件被 ignored、不能 selection，故下文包含实际关键字段、代码摘录和精确 pins，而不以实施者 PASS 标签作为证据。修订中或未来 seal 不属于本次输入，未作循环审查；F01–F05 已集中反馈实施者。

相对路径约定：`B = prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/`，`S = 同 campaign/source-qualification/`，`A = 同 campaign/independent-audit-517b914b-wp1-02/`。源码路径从仓库根起算。所有结论只绑定所列实际字节。

## 审查方法与边界

已读本日 closeout execution plan、Oracle reconciliation、WP1a/WP1b 实施报告和独立 WP1a checkpoint。只读实际源码、冻结包、记录控制、原生产调用点及其输入契约；独立使用 stdlib 的文件/hash/AST/集合/序列/会计计算。先读完整性入口及其 runtime support，再只运行一次 `REVIEW-STATIC-v6-r3.py` 到新独立 out：actual0、1090 files_checked，记录状态为 `STATIC_INTEGRITY_CHECKED_NOT_INDEPENDENT_ACCEPTANCE`。它证明引用完整性，不证明语义可达或业务通过。

另运行独立 `A/audit-r3.py`，19项核验、521个不同引用文件 pin 复核，另外逐字节复核 source750；94个 JSON 节点/1327条活动绝对文件 pin 边的闭包遍历未见环。上述数量不是测试、生产或 proof 通过数量。收据保留每个检查的具体输入、19项证据、521行 pins 和五项 findings。

审计者没有修改被审源码/包、运行 producer/evaluator/consume、重放控制、启动 PG/provider/生产或归档，也没有调用 Oracle 或执行 Git 写操作。只 O_EXCL 新建独立审计工件；私有目录0700、文件0600。前一 checkpoint 的“用户禁Git要求”在此前向澄清为 **“当前计划不Git写的范围边界”**，不推断用户另行新发禁 Git；不覆盖 checkpoint。

已审范围为 WP1 done criteria 对应的源码/冻结面/七域资格、FULL proof 调用与 schedule、实际 reader–producer 字段/基数/终态契约、四层 RSS、reader recipe、reserve、三 lane 包闭合及 prepare/root release/caller 拓扑。未审未来 prefix/FULL 的 actual、fresh preflight/admission/free、binary/PG birth、真实终态或 WP2/WP3 生产接受；未泛化为全项目业务证明、历史归档复验或 root 最终 Oracle review。

## 五项阻断与最小修正边界

### F01 — 三 lane 的 prepare 被说明性历史永久阻断

`B/lanes/{prefix,full1,full2}/PREPARE.py:46`：

```python
assert 'PENDING' not in json.dumps(upstream) and 'PENDING' not in json.dumps(spec)
```

对应 `LITERAL-SPEC.json:161` 的 `original_campaign_history.PG_owner` 为 `NOT_RETURNED_PENDING_EXACT_CLEANUP_EVIDENCE`。该历史域明确 explanatory_only/receipt=false/changes_PG_owner_state=false，却被全文搜索作为活准入条件；正常 upstream 也无法使 prepare 可达。最小修正是仅排除具名 explanatory 历史对象，保持所有 active pending 拒绝、旧 PG 未交还历史原义及新 lane 自身 NONE 语义；不得把历史改成 RETURNED 或泛化跳过 pending。需要具名 history-only 可达正控及 active pending 仍拒负控，并更新必要反向 pins。

### F02 — 业务 assertions6679 被误用为物理 receipts6679

`B/bind-production-audit-v6.py:93` 同时固定 `assertions=6679, assertion_receipts=6679`；FULL reader `_check_full_assertions` :727–730 对实际文件 `len(receipts)` 使用后者。原生产 `v25/harness/m1_b1_suite.py:438–446`：

```python
resolution_proofs, resolutions = build_resolutions(...)
receipts.update(resolution_proofs)
# registry native-order receipt additionally joins ORDER/A2/A3/A4
builder.store.write('b1-assertion-receipts.json', receipts)
```

独立核 matrix registry 为6679项；`m1_b1_resolutions.py:182–208` 与 overlay required_proof_ids 给出13个 registry 外 ID：

```text
B1.CONTROL.HR-N1 / HR-N3 / HR-N6
B1.NATIVE.ORDER
B1.REGRESSION.A2 / A3 / A4
B1.RESOLUTION.REBASE_METHODS
B1.RESOLUTION.RESOURCE004.CALLER_ROLES / ORIGINAL_DIRECT
B1.RESOLUTION.RESOURCE009.CALLER68 / DOUBLE-H9 / H42
```

因此成功完整生产的物理 receipt key union 为6692，业务 assertions仍6679；r3必拒完整生产。最小修正限定在私有 binder/schema/reader 的物理集合及数量映射，明确核 exact registry ∪ 13 proofs；保留原业务6679及原 proof_validator。不能修改生产来丢弃13 proofs、把业务改6692、只放宽为“至少6679”或默认忽略 extra。其余固定 counts 按生产定义对账：commands284（含23 compile）、requests6634、obligations607、A2 224813、A3 762/3locks、PGNUM24672/27detectors/229responsibilities；未发现同类第二个真实基数冲突。counts 相等本身不代替原 exact sets/proof 义务。

### F03 — FULL resolution exact schema 拒绝原生产合法字段

`B/full/full-reader-v3-3gib-c02.py:741–746` 对每个 resolution 仅允许四键：

```python
_expected_keys(row, {'candidate_identity', 'resolution_id',
                    'a4_release_sha256', 'proof_ids'}, ...)
```

原 `m1_b1_resolutions.py:214–217` 确切追加：

```python
# B1.RESOURCE.004
resolution.update(role='RESOURCE_DIAGNOSTIC_ONLY',
    original_direct_class='RecursionError', business_acceptance=False)
# B1.RESOURCE.009
resolution['B3_qualification'] = 'NOT_GRANTED'
```

完整合法生产因此被拒。最小修正为按具名 resolution 定义 exact keys 和上述 exact values，其余 resolution 保持四键；不允许任意附加字段，不改生产 resolution 含义或接受谓词。需要真实 schema 形状正控及错误/未知字段负控。

### F04 — FULL 在正常 PG 已移除后要求活目录 lstat

FULL reader :834–845 的非 synthetic 分支对 `ownership['runtime_directory']` 调用 `directory.lstat()`，要求当前目录0700/uid/device/inode仍存在；同一函数 :856–860 又要求 `NORMAL_DISPOSABLE_REMOVED`、`exists=False`、`retained=False`、`ownership=None`、`cleanup_failed=False`。

原 `m1_a4_suite.py:1060–1072` 先 `super()._remove_runtime()`，再以 `state=='CLOSED' and not cleanup_failed and not actual['exists']` 写正常终态。实际成功 cleanup 后目录不存在，r3必触发 FileNotFoundError；不能用 synthetic 正控（跳过该分支）证明可用。最小修正是通过原历史 ownership/admission/terminal 身份证据核合法创建、归属与已移除终态，按原终态检查当前缺席；retained/failure 分支保持其原义及严格拒绝。不得恢复/新建生产目录、启动 PG、要求保留成功 runtime 或削弱 owner/terminal joins。

### F05 — prefix 诊断返回路径没有 worker.source_aggregate

`B/prefix/prefix-reader-v3-3gib.py:327,334` 无条件要求 `guardian/batch/result.json` 的 source_aggregate 并与 contract 比对。原 `v25/tests/test_b1_contracts.py:93–101` 只在正常 return 时写该字段；prefix 专用诊断由 `m1_b1_suite.py:408` 抛 Unverified，走异常分支，只更新 status/reason，故没有该字段。原预期诊断 exit2 会被 r3误拒；现有 synthetic fixture 自行填上字段不能消除冲突。

最小修正仅为 prefix 原诊断路径的绑定方式：核原 before/AFTER/prefix receipt/contract 的 source 对应关系及原诊断完整义务。FULL 正常返回字段要求保留。不得修改生产补字段、允许缺 source 直接默认通过、削弱三层exit2/专用reason/outer.error null/无A4与RETURNED_UNUSED等原条件。

五项均为私有审计/入口映射缺陷；本审计没有自修，也没有新增计划外门。F01阻断入口可达；F02–F04独立阻断合法完整 FULL 的后续只读审计，F05独立阻断合法 prefix 诊断审计。

## WP1a 及四层 RSS：已审且未新增缺口

保留独立 checkpoint 的27项检查/101工件 pins：source750 / closure46，aggregate `f27ed17f73480757b03bdfac8a22f6c61495ef7b025e56f6af552ac0eaac500a`，本次750个实际源码字节再次复算一致。旧集合746项bytes不变，三个实施文件加已授权 design1792B追加；冻结面为688 exact +唯一具名design例外（逆向移除恢复旧size/SHA），canonical/lib批准insert-only、run_prior/run_a4/_request_bytes_equal及原statement inverse保持。详尽函数pins与逆向证据见 checkpoint，未用“689全等”替代。

实际执行源码摘录：

```python
# m1_b1_process.py:18,21,675
B1_SAMPLED_RSS_LIMIT_BYTES = 3 * GIB
# LIMITS.group_rss_bytes=B1_SAMPLED_RSS_LIMIT_BYTES
elif row['group_rss_bytes'] > limits['group_rss_bytes']:
    resource_reason = 'b1_resource_group_rss'
# m1_b1_outer.py:28,633,752
# 沿原导入复用同一常量，capability owned_rss使用它
resource_required(rss <= B1_SAMPLED_RSS_LIMIT_BYTES,
                  'b1_guardian_rss_resource')
```

owned集合含 live foreground parent；sampling/reason/比较方向不变。WP1a控制是21项：3 whole-file transforms +9 AST/interface mutations +4真实Guardian code object +4完整inner-command code object +1 PLAN-only；隔离协作者、code object identity、生产globals identity断言明确，不另写比较器，不分配3GiB。两组实际2GiB、2GiB+1024、3GiB接受，3GiB+1024拒绝；reason不变。最终真实 disk fresh whole-entry actual0，旧磁盘拒绝actual1保留；whole-entry在错误closure处拒绝的真实transport资格不等于生产prefix接受。

七个原ID与原输入域保持：source/frozen689/insert-only/three-functions；B1Inputs/external/Python；R4-original-named-predicate；W1R/lifetime/glue；W2/W3；W1 copy/equivalence；schema/supplemental。前六域 checkpoint 处置与v2 pins未改变；第七域本次已审，但集成被F02–F05阻断，因此不能宣布七域整体闭合接受。未重开昂贵original8/68/9parts/full finite（remaining0）。

`FOUR-LAYER-CHECK-02.json`记录25项，60包文件核验，关联真实生产分支收据；对profile/recipe/三lane spec与launch/audit/reader的旧2GiB与3GiB+1混配逐一拒绝，另有inner-op、owned-op、owned-old-literal、declaration-old负控。核对实际源码阈值、算子及spec/owner/profile/reader值均3221225472，结合前述实际code object边界证据，未新增RSS缺口。审计者未重放这些控制，记录中的actual0不作为生产通过。

PREFIX/FULL新recipe保持 original_frozen_recipe/common历史对象，并有当前权威字段：

```json
"resource_assertions_forward_superseded": {
  "amendment": "M1-ADJ-B1-RSS-3GIB-20261114",
  "owned_rss_bytes": 3221225472,
  "inner_rss_bytes": 3221225472,
  "sampled_not_hard_allocation_bound": true,
  "all_other_resource_and_business_predicates": "original exact obligations remain mandatory"
}
```

字段还明确旧2GiB只是历史、C01 recipe前向覆盖这两个RSS值，旧PG历史不被解除。不是仅换旧recipe的SHA。两recipe未发现另一个实际RSS冲突；F02–F05说明其原审计义务仍不能由r3具体reader完整履行。

## FULL 61 / 18 / 36 与每次 proof 关联：已审证据及限制

从不变生产调用图和精确matrix/registry/overlay独立推导，不按actual择轮数：build_resolutions一轮；registry索引6528、key `B1.ASSERT.NATIVE.ORDER_INVARIANCE`一轮；obligations603–606各一轮。每轮A2→A3→A4，各consume-before/after，所以6×3=18 consumes、36尾端点；加原前25条得61。a4-after索引24的commands278，25–60为commands284，最后索引60为第18次A4:consume-after，无尾后观察。

生产 `m1_b1_phase_facts.py`、binder schema_input_names与FULL reader都使用四位文件名：`str(i).zfill(4)+'.json'`，实际为`0024.json`、`0060.json`。文档00024/00060是观察标号写法，未据此制造阻断。

FULL reader :783–810实际执行：

```python
require(len(rows)==61, 'consume_observation_count')
require(names==[str(i).zfill(4)+'.json' for i in range(61)], ...)
# 原前25条exact，rows[24].commands==278
for i,row in enumerate(rows):
    require(row['boundary']==expected[i], ...)
    require(i==0 or rows[i-1]['monotonic_ns']<row['monotonic_ns'], ...)
    if i>=25: require(row['commands']==284, ...)
    _RESOURCE['check_association'](state,row,require,canonical,sha256)
for start in range(25,61,2):
    # 完整key严格相邻consume-after
    _check_seals(state)
    # A2/A3/A4 seal facts/readset path+sha与实际captures逐次核对
```

资源helper重新投影原_outer_observation/_inner_observation，核每条observation与样本关联；未只查尾端或去重。原 `consume` :1049–1080每次检查active/phases/seal、before观察、base/input稳定、receipt typed_equal、command[:count] digests及文件、readset流、facts和after观察，失败标session failed；原proof_validator保持，不以read-only reader重跑替代。reader重复检查当前封存原物，历史执行真实性仍须未来生产actual；静态检查不能凭序列证明18次已发生。

现有FULL控制记录3个synthetic positives actual3、22 negatives actual2、driver actual0；已复核bundle pins/结果reason。覆盖错误seal/final/digest、旧6tail、漏轮、乱序错配、短key、中间关联/资源样本、末端与尾后追加。最终reader与受测stage2逻辑AST除VERSION/SOURCE_PINS外相同，当前14个SOURCE_PINS匹配源码。没有另发现schedule映射缺口；这些positives使用缩小receipt集合、四键resolution且跳过真实PG目录分支，不能证明F02/F03/F04不存在。prefix fixture补字段同样不能证明F05不存在。

## reserve：已审逐项账、物化扣除与适用域

每lane19行：原12个core文件各1MiB logical charge，加7个postrun输出：SUPPLEMENTAL-RECIPE、SUPPLEMENTAL-DELIVERY、SUPPLEMENTAL-AUDIT、SCHEMA-BUNDLE、SCHEMA-AUDIT、P-NEW-INDEX、P-NEW-DELIVERY。按实际canonical+LF/字段副本/数字width占位计算七个新shape；FULL capture覆盖61观察（较旧映射新增30端点）及当前源码pin/check输出，prefix337/FULL404 schema members，raw future xattr实例prefix2009/FULL2377。不是只凭candidate字符串长度复用旧R。

| lane | B logical | A allocated | D observed-free-decrease | C=max(B,A,D) | R=payload+C |
|---|---:|---:|---:|---:|---:|
| prefix | 14195284 | 14204928 | 14221312 | 14221312 | 183009280 |
| full1 | 14465510 | 14475264 | 14483456 | 14483456 | 183271424 |
| full2 | 14465510 | 14475264 | 14483456 | 14483456 | 183271424 |

payload charge168787968；writer `m1_b1_regression.py` 27337B / `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`未变；payload count224813 / SHA `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`，device16777230。partial→hardlink→final为同inode生命周期，payload不重复计副本。只按未物化payload/metadata计R；已物化静态包、输入及layout测量文件已反映于当时F，不再次扣，whole-run/baseline增长不计，无旧total-R下限。独立重算rows之和、shape logical+LF、max样本与上述公式一致。

原经验payload与metadata/xattr方法的适用域/保证限制保留，不声称未来充分上界。若未来适用观测要求更高，必须按原方法前向更新当次root admission；owner要求当前candidate静态minimum、component_sum及same device，并执行唯一准入：

```python
os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize     - reserve['R_unmaterialized'] >= 13958643712
```

原run8GiB/scratch6GiB/abort5.5GiB守护另保留。未发现r3 reserve另一个具体漏项/循环/双扣；这不是未来free保证或生产通过。F01–F05修正若改变输出字段/shape/成员或serializer，delta仍需更新受影响reserve行与反向pins，不机械重用r3数字。

## 包 DAG、原入口与 root 授权：机制已审，F01下实际不可达

活动pin链为 source/profile/qualifications/recipes → spec → helper/owner/preflight → manifest/package → caller/launch → delivery → r3 seal。独立递归复核活动绝对path/size/SHA引用，94JSON节点/1327边，无环；PACKAGE-MANIFEST排除自身与EXECUTE-ONCE，caller再pin package，避免反向自环。完整性入口覆盖更宽记录总1090次文件引用，不能与521不同文件或活动边数混用。`recipes/SOURCE-FINALIZATION.json`是原件exact-copy历史数据，其旧regression pin不解释为当前活source；活配方为`SOURCE-FINALIZATION-C01.json`。history/original_domain/old差异记录与活动依赖分开，不宣称旧历史已迁移成新生产证据。

实际冻结调用路径（解释代码，不执行）：root冻结caller `python -I -S -B -c` 加载EXECUTE-ONCE → 原有界owned_b1_command运行PREPARE（原two-stage、samePID bootstrap） → caller自身samePID execve ROOT-OWNED-VALIDATION → owner直接Popen Guardian（two-stage samePID） → admitted worker（two-stage samePID） → 原command groups/fixture。没有新增驻留parent或手拼业务runtime tail。PREPARE是preflight子阶段、完成后退出；正式交棒时caller替换为原foreground owner。

`EXECUTE-ONCE.py:33–41`绑定root upstream SHA与package，冻结preflight argv仅替换明确runtime SHA slot；:48–51严格核preflight退出/监控/cleanup，失败STOP且未交生产。:60–65以O_EXCL先写FOREGROUND-COMMAND/HANDOFF，再同PID execve；owner :94–97以O_EXCL command-intent在Popen前记录attempt1/retry_forbidden。按计划发布独占launch-intent/开始交给原owner链即耗该lane机会，后续失败或UNKNOWN不重试；不能把成功Popen作为唯一消费点。

PREPARE与owner同时核root_candidate_release、root_lane_release、source/count、control_verification/R4、fresh_freeze、coordination pins；FULL另核predecessor独立接受；owner :59–71核RESERVE-ADMISSION source/lane/stage、independently_accepted/method_adopted_by_root、当前静态recipe、分量及F−R。三lane UPSTREAM-INPUTS、ROOT-RELEASE、RESERVE-ADMISSION、preflight-01/execution-01/run-01均未物化，没有伪造未来binary/PID/PG birth。

这些门的结构没有新增具体缺口，但r3的F01使prepare实际不可达，不能用“topology actual0”标签授可执行接受。实施者不可自授accept-static；全WP1非实施者接受后，仍由root核pins与关键字段签唯一ROOT-DP2-ACCEPTANCE，launch_authorized=false。未来逐lane另依原release/前批接受/新鲜准入执行；本报告既不代签，也不新增同义用户批准门。

## 后续 delta 范围与交付状态

本次r3审查已按WP1静态done criteria完成，结论不是待泛化调查，而是五项具名阻断的REJECTED。已审且未再发现问题的schedule、RSS、recipe资源覆盖、reserve会计及DAG/拓扑证据仅在对应pins不变时保留。

后续仅审F01–F05实际改动及其producer契约对齐、定向正负控制、必要反向pins/新seal、schema输出shape与reserve连带变化；核未改域exact pins。若delta实际改变原业务接受谓词/冻结面/生产拓扑，需具名报告其越界，不能暗中当作映射修复；不提前检查修复中版本，不为全项目证明重开昂贵资格或生产。

WP1a范围内ACCEPTED维持；r3全WP1 REJECTED，WP2/WP3未启动，root最终review/静态接受尚未授予。S2归档只作空间背景，不作为源码或生产通过；本次未执行/复验归档，活p0输入仍按原pins使用。

## 精确 pins（供root选择本报告后定位原证）

完整521行引用pins见私有独立收据；下表列当前关键审计输入。B下相对路径均以前述B为根；source源码从仓库根起算。

| 文件 | bytes | SHA256 |
|---|---:|---|
| `B/FINAL-STATIC-DELIVERY-v6-r3.json` | 20120 | `73f2105a3ef3fc6555be345ebae65fa0941d61fc6f2e7fa52941ef8a76a98f8f` |
| `B/REVIEW-STATIC-v6-r3.py` | 2672 | `f78a5bc774e678af1110d411c55a498ec2eead94f5da468a7a814c49ca274cba` |
| `B/bind-production-audit-v6.py` | 11400 | `e402042bec08a51b7aa3b2243d14009d70bb437387e14f6f32124c2321aebd4d` |
| `B/full/full-reader-v3-3gib-c02.py` | 72459 | `40de779f2408059d8e04a992252f1f6be4d85ee534a4c7f20d2b0c25fa780cc3` |
| `B/prefix/prefix-reader-v3-3gib.py` | 69215 | `e59a660ab2db3a9d1ee7d0a7fc571ef82ec2736a56bbb565bfae821bfa615acb` |
| `B/full/CONSUME-SCHEDULE.json` | 4507 | `003247edb8d9ecf9895c9efbaf6f03a7ecc088c4e3f750f4603c6185c91f80c1` |
| `B/full/STATIC-SCHEDULE-DERIVATION.json` | 11644 | `f13a569ff11fc8eb9841abf51ef04746daf45993b42bb81ff9400178260f78f0` |
| `B/RESOURCE-PROFILE.json` | 1014 | `73c13bfd432a9c33c8da262141d28d3118e131730c3c766c16be8789cd2ddaac` |
| `B/FOUR-LAYER-CHECK-02.json` | 4920 | `eaa6bee9bd757ef1dc91cd7f7e5d8b2b7e1a06bda7f50a2fdaa0ed973343b259` |
| `B/READER-FINAL-SOURCE-BINDING-CHECK.json` | 1970 | `308ab8616209f965f034b2715eab6a833a5d2299a2338bf5e908f033cf2d503f` |
| `B/staging/controls-04/RESULT.json` | 39734 | `3aabbf6a4817f60e63aa553353794e133a74811ede9d28263c162b325b8022ac` |
| `B/RESERVE-INVENTORY-v6.json` | 51645 | `70b35bd6b8b3ad5ac12d4040a9a1cf452574ef866d05baa2a156595e2881db17` |
| `B/recipes/PREFIX-INDEPENDENT-AUDIT.json` | 9865 | `9a0f840049151d34bf05dd23d187108c9831506eaccf668831b1174d5fed6242` |
| `B/recipes/FULL-INDEPENDENT-AUDIT.json` | 9925 | `8190b703669c403010c20f01caa7822bf2058cbab60a4664d6c9b730bdc98f38` |
| `B/recipes/SOURCE-FINALIZATION-C01.json` | 146847 | `8536465f72e529c5326465e9fbc63d42ee790f22710ac7b2c903952400f57899` |
| `B/lanes/prefix/STATIC-PACKAGE-DELIVERY.json` | 9486 | `18a0f8db2ff4382f97c37de4f2750478e167b10c93e05ce9dc59b5540c7b7d80` |
| `B/lanes/prefix/PACKAGE-MANIFEST.json` | 7133 | `7b283c14352e8cae7ba3678bd491804152906cde055d9cf7ef0490e4dd90cea2` |
| `B/lanes/prefix/LITERAL-SPEC.json` | 106055 | `07b31c0c219a5f595705372a8e016c089ee05cbb4c68591a3ab4c3a78d71a553` |
| `B/lanes/prefix/PREPARE.py` | 12690 | `5368809da2920c60d2f6f09d98011266c4db3940ec1d02277eb306f2c9f1b759` |
| `B/lanes/prefix/EXECUTE-ONCE.py` | 4938 | `4d8547547ec628e58a76f3d418b2d922c8a52d1acba6df3ad02e34a14bcf58ca` |
| `B/lanes/prefix/ROOT-OWNED-VALIDATION.py` | 15609 | `adc3324034702c0e69d701ed25331fd4d019ffe2d6c50e4bb86fd75c51207d5c` |
| `B/lanes/prefix/RUNTIME-CALLER-LAUNCH.json` | 4311 | `6ce00972fd513eb8f5d7adf42eab89c69ee7315dab51e878ee28c52bad71ca86` |
| `B/lanes/prefix/ROOT-OWNER-LAUNCH.json` | 4571 | `52cc79c53624926fb478bd9317d272cce06cf43a4c6c05a261595fa374cc0819` |
| `B/lanes/full1/STATIC-PACKAGE-DELIVERY.json` | 9458 | `5b4520b4c09309c25e5b3c3a489ea68071455b9ab444d2fcb94bd6756e1a5375` |
| `B/lanes/full1/PACKAGE-MANIFEST.json` | 7112 | `44c1061af9f0f9b61c37cbf54d5a1f10ee1ac09166953546097bb068cdade1f9` |
| `B/lanes/full1/LITERAL-SPEC.json` | 105967 | `d97c6159684d55c05cb04239943ca2acce63da2065d8afe261340eb6a755983d` |
| `B/lanes/full1/PREPARE.py` | 12688 | `844a09923457458b216c92a34f02296299251dc91e595cdf7251287f04d47631` |
| `B/lanes/full1/EXECUTE-ONCE.py` | 4937 | `321dfb569ab2710d20127e9695c611379fb14c5e61d4a59a617d18a56e58003f` |
| `B/lanes/full1/ROOT-OWNED-VALIDATION.py` | 15605 | `9ecb286ce3e7bfe18647cd24a64293b337bea7768c2420da9c8621d400a1bd1f` |
| `B/lanes/full1/RUNTIME-CALLER-LAUNCH.json` | 4303 | `91d30515f6ace79cf3529faf584659d6833c938a4d1bcb1462d6dd614bdf6bfa` |
| `B/lanes/full1/ROOT-OWNER-LAUNCH.json` | 4564 | `9523d73f7acb41f140b4ef8a83aec1fe88e562b853181146f69e77abd03d8ed8` |
| `B/lanes/full2/STATIC-PACKAGE-DELIVERY.json` | 9458 | `943a550fcecc15ccb9758ba73c0ea9eb77ea7773acedbc1fa3e8d4f179832e2f` |
| `B/lanes/full2/PACKAGE-MANIFEST.json` | 7112 | `186618f5532d8c1ef2dea7f998e121f431ff23361519428c7d7dc2e4d3ded56b` |
| `B/lanes/full2/LITERAL-SPEC.json` | 105967 | `7198485349f0b460ef13b2887e7886a71221045505d8510b86aab5a077e15706` |
| `B/lanes/full2/PREPARE.py` | 12688 | `ff941e6374a53bb335d7ea6bb85336213cf5bd79503f088b2043073c6e99bac3` |
| `B/lanes/full2/EXECUTE-ONCE.py` | 4937 | `a40cf4edc99d22ad72a4acbbdfa1efdceb539b1d7e4a320af584a68903ee3c7c` |
| `B/lanes/full2/ROOT-OWNED-VALIDATION.py` | 15605 | `333920a7d513458e1d9c59a69e6ac276be517c3947824327abaef151a32ec396` |
| `B/lanes/full2/RUNTIME-CALLER-LAUNCH.json` | 4303 | `8888af9c560b1735a98cf4e1e123fd1002004b363f52b3c798f16a0cbd32aee7` |
| `B/lanes/full2/ROOT-OWNER-LAUNCH.json` | 4564 | `ea5a29d8596c39d7ae552c78b5967107df4e7046fd79b6ae00db2280a2f31919` |
| `v25/harness/m1_b1_process.py` | 38857 | `63534dcfd4ff79d8ce82760753d42453bc353e91def224a9118824e480676ff4` |
| `v25/harness/m1_b1_outer.py` | 59376 | `d714d66db96b71f9a7a9d11cec744a3fa08770071c4e66b99e436fabc4dc9af1` |
| `v25/harness/m1_b1_phase_facts.py` | 59800 | `2ffa437d4f0fd6a39017538aa19231bc01b8cae43aeb11fefb0d9b6a2cea4813` |
| `v25/harness/m1_b1_resolutions.py` | 18042 | `5660e44304f7dc28d6e685c2fd8b8b670042b0f341c2759d9e0c6545b4118056` |
| `v25/harness/m1_b1_suite.py` | 28434 | `dd063071554cee69ebbfb95fabee353fe6b4c547f4a803f0c011d546b60e1b79` |
| `v25/harness/m1_a4_suite.py` | 87594 | `7c4a3959791c211907e32a30649ca0d2c1b7ea41ab436b7beca8f45514c4c2bc` |
| `v25/tests/test_b1_contracts.py` | 6389 | `3c757d7b18b0e2097876146589230bb9dd036f923ee9c3bc6949f532651e07ae` |

资格与独立证据：

| 文件 | bytes | SHA256 |
|---|---:|---|
| `S/full-entry-retry-01/FINAL-SOURCE-QUALIFICATION-MANIFEST-v2.json` | 5172 | `abce23867e01e42819d6b67319d50c09291f4823410bc3c94f0806be194b2166` |
| `S/full-entry-retry-01/QUALIFICATION-REBIND-v2.json` | 31354 | `edcd38b3ae0610e0ccd5d156afb50b4efa4b9eed1fd2a63bca050eca6947f8a5` |
| `S/CANDIDATE-SOURCE.json` | 121408 | `429098275045adcc8fc8e2ddd72d0f9ed97136450ed442106688e5ed77dfeef8` |
| `S/CANDIDATE-CLOSURE.json` | 1812 | `f2be9727aa025e1eb1a5063e9697f8612987e00f2a02819a82002cd0eacaa687` |
| `S/BRANCH-CONTROLS-RECEIPT.json` | 7581 | `985cbeaad8163e337c8f47172e02f170194dd1aab937ab3cc881fea8386d4d4e` |
| `docs/reviews/v25-m1-b1-3gib-c01-wp1a-independent-checkpoint-517b914b-2026-11-14.md` | 9357 | `0a877462265cc665e802749dd59b4c6c057b05bd670ffa7689656e1d2b95f258` |
| `WP1a独立私有收据` | 53807 | `23efebf54f90649341ca2e17097108ee2ab61b8162e82c5f8514ed0775f7eb42` |
| `A/INTEGRITY-REVIEW-01.json` | 568 | `ebd2dbd05d8c298b4d5cda436d6815c3f8365e85b35fea514972958e6f21a348` |
| `A/audit-r3.py` | 16903 | `090ecfa6af82384ed00b2a6f23655408bb9062f5eed05e03b7b644661f249ab0` |
| `A/WP1-R3-INDEPENDENT-AUDIT-RECEIPT.json` | 185093 | `ab589b7fca9b93ad84ce56fdb88bd2358e2c077969265d3b8f55663d81d60ec9` |
