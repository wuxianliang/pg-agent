# v25 M1 A2 新增实现审查对账（2026-11-09）

**Oracle reconciliation**：两条 lane 均完成（L1 `claude-opus-5-5`，L2 `gpt-6.1-sol-xhigh`），无缺失 lane。本次是A2唯一一次有界新增实现review，不重做P0/A1裁决或原scope审查。**A2 INCOMPLETE，M1 INCOMPLETE**；accepted表示采纳主张／修复要求，不表示已修复或验收通过。

审查source为658文件，aggregate `aad242f9945b5a7e3f850a335c56c2fbafa829f7c700eadf0cd81c968dbcbeb1`，完整before=after对象与pair的source-freeze-01相同。三个完整附件位于 `prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-review-01/frozen-inputs/`：A2源码packet SHA `a01471b77f9dd741ca5bcc43a30be30b4b69a48c5d224624f6b99320f791697e`，共享build packet SHA `fcfe5fde225e3f9420c80a8c90748c0f339f749a708d71efd0f6c5a9de6b527a`，PGNUM/checkpoint packet SHA `15b8af3712c819aa6c3f08895c227fd2c2fcd9a04c57e52d6d29562a28230dc6`。Git snapshot为2026-11-09/2204；未跟踪的P0/A1文件不因此全部算新scope。

Oracle group `79E95958-EA23-4629-BA8B-03258C4458D6`；chats `new-chat-5FB8E1`、`new-chat-oracle-2-379E90`。完整双lane导出：`prompt-exports/oracle-review-2026-11-09-222119-new-chat-5fb8e1-66ee.md`。L2后半重复的同编号结论合并一次，保留来源；不按lane顺序或结论标题投票。

## 全部实质主张清单

| ID | 来源 | 已核证据及处置要求 | disposition | 实施／验收状态 |
|---|---|---|---|---|
| R01 binary64最短表示 | L1 F9；L2 1 | 协调者实际执行冻结candidate-01 driver，bits `3e70000000000000`实际输出`5.9604644775390625e-08`，Python为`5.960464477539063e-08`；同函数在审查source未变。须修算法并补全部有限二次幂及相邻ULP，覆盖scalar/嵌套/Python/helper/transmission | accepted | OPEN，阻断A2 |
| R02 Python decode首错顺序 | L1 F1；L2 3 | 源码先完成Parser后检查policy；4301位整数后尾逗号、9998层未闭合输入实际旧driver均先报invalid_json。须在token/压栈时执行Python限制，按真实首错比较reason/phase/class | accepted | OPEN |
| R03 Python encode代理项首错顺序 | L1 F2 | quote立即拒代理项；协调者旧driver实跑代理项在Infinity前时返回lone_surrogate，Python最终UTF8编码前应先遇非finite ValueError。helper值与key路径须分别按原实现核对 | accepted | OPEN |
| R04 尾随内容reason | L1 F3；L2 2 | State::End仍返回trailing_source；实际旧driver对01如此。修复后的oracle将JSONDecodeError映射invalid_json，需统一稳定reason并保留offset、添加组合输入 | accepted | OPEN |
| R05 snapshot原始来源检测 | L1 F4 | driver目前仅返回exact.canonical_bytes及范围，没验证原slice/token；重编码可掩盖来源丢失。需直接返回并比较wire slice、原tokens与基址转换后的绝对span，补非canonical词法负控 | accepted | OPEN |
| R05b slice内span必然违反API | L1 F4子主张 | PgExactSource保存其自己的source bytes，source_span相对此source属一致语义；exact_at已返回wire基址范围。不能仅因局部span即判API错误；要求测试显式组合基址，不强制改坏现有局部含义 | rejected | 不作为额外API缺陷 |
| R06 宽泛error负控假绿 | L1 F5；L2 6 | matches(error=True)只检查reason存在；坏版本的空对象可转而因路径缺失拒绝。需有效完整envelope只变版本，精确reason；token/v5/SQLSTATE负控也须独立分类，破坏控制应命中预期原因 | accepted | OPEN |
| R07 资源失败不能冒充数据拒绝 | L1 F6 | pg_sqlstate默认22P02覆盖allocation_failed，sqlstate-only比较可能接纳无关资源失败。需独立非SQLSTATE／资源分类，不能把资源失败当规定负例通过 | accepted | OPEN |
| R08 Python bytes输入域 | L1 F7；L2 4 | 当前oracle明确json.loads(bytes)，Rust仅严格UTF8；协调者旧driver实跑BOM拒绝、UTF8 surrogatepass提前decode失败。须明确区分Python bytes来源与journal/旧v1先严格UTF8解码的str入口；不得把bytes宽域倒灌后者 | accepted | OPEN，保持J/PG原严格域 |
| R09 stats字节证据 | L1 F8 | 当前value比较经Python重新canonical化，不能证明Rust实际发出的canonical bytes。应提供真实Rust canonical hex检查；词法1e0与1.0被Python视为同float本身不是差异，新增字节检查不要求保留非canonical原词法 | accepted | OPEN，收紧证据而非新增词法合同 |
| R10 stats深层往返 | L2 5 | RoundStats::value再次默认serde_json::from_slice，driver又默认serde请求parser；其约128层限制会收紧arena允许的合法last_reply。须去除转换／输入承载路径的额外递归限制，覆盖128附近及冻结Python边界 | accepted | OPEN |
| R11 helper递归边界 | L1 F10 | pair2178条与协调者独立1436条观察证实同值异栈资源失败；新单问题责任澄清 M1-CLARIFY-HELPER-RESOURCE-20261109 已逐条对账。H完整UTF8成功域作bytes对照，RecursionError单列resource_failure，必需case仍阻断；不同profile不合并、不设cap、不授registry资格 | accepted | 责任已澄清；源码/profile/分类负控及最终回放仍OPEN，见[新澄清](v25-m1-helper-resource-clarification-2026-11-09.md) |
| R12 PG指数阈值记忆性主张 | L1 F11 | 固定18.4 numeric.c:7248实际条件为`exponent > PG_INT32_MAX / 2`；冻结NUMERIC-036中0e1073741823实际接受，037的+1拒22003，040/041负指数拒22003。当前Rust阈值与这些证据相符；不采纳>=／22P02推测 | rejected | 不改PG规范／旧corpus |
| R13 prepare先于source capture | L1 F12 | prepare读取规范／源码／oracle后才A2Build捕获source，期间编辑可产生混合候选而before=after仍相同。须在prepare前捕获并贯穿准备、构建和比较检查 | accepted | OPEN |
| R14 Python实际执行身份及漂移 | L1 F13；L2 7后半 | provenance仅一次按路径hash，没有将实际运行解释器与声明binary绑定，也未持续重验libpython/header等新外部输入。须命令前后/seal复核并有私有漂移负控 | accepted | OPEN |
| R15 原workspace闭包漂移 | L2 7前半 | manifest显式Rust列表忽略新文件；assert_stable不重验原workspace完整集合。需持续exact-file/symlink检查并有中途新增／替换负控；A1默认语义保持 | accepted | OPEN |
| R16 继承A1 freeze/verify | L1 F14 | A2 CLI不调用这两方法，当前无可达CLI绕过；但继承会误用A1 identity/发布逻辑。采纳显式拒绝override作为低成本防误用，不宣称已有CLI漏洞 | accepted | OPEN |
| R17 public policy绕checked | L1 F15a | 字段公开可构造低于640的非零整数政策。采纳私有字段／校验构造与窄getter，负控禁止未检policy | accepted | OPEN |
| R18 malformed int_limit默认 | L1 F15b | driver对错误类型静默unwrap_or默认4300。需缺字段默认与显式坏类型分开，坏输入fail-closed，避免假测试覆盖 | accepted | OPEN |
| R19 两处磁盘floor | L1 F15c | prepare前与cache-copy前分别检查资源，阶段间资源可变；重复不是缺陷，保留防御，不能借review降低floor | rejected | 保留 |
| R20 fair期望overlay | L1 F15d | 冻结fair仅pending_work=false/progress=5/stop_reason=null，恰与single输入的stats投影一致；A2表明仅纯stats投影，真实fair执行归C3。不是实际矛盾，不能称A2已验fair调度 | rejected | 责任边界保持 |
| R21 registry投影精确集 | L2 8 | 协调者已读generate_m1.numeric_document:266–309，函数只核numeric corpus，未独立核registry；A2循环也无独立精确集，删项会同步少生成expected。疑点已确认，需冻结registry IDs／三投影精确集合及删/重/替换负控 | accepted | OPEN |
| P01 arena深度结构 | L1 checked | 已读Node、Parser、encode，容器使用索引/显式worklist，clone/drop不递归；不代表stats的serde中间层也安全 | accepted | 结构观察 |
| P02 J既有顺序 | L1 checked | number token即时、object close duplicate/key scalar、最后value scalar与旧hook次序对应；保留新增混合负例及独立J深度域 | accepted | 结构观察，仍需最终回放 |
| P03 key与escaping | L1 checked | Python codepoint排序、PG按UTF8长度/bytes排序和小写控制字符转义源码对应；不因此豁免R01/R03 | accepted | 结构观察 |
| P04 token与20stats | L1 checked；L2概述 | ClaimToken对应worker._fair_token；merge仅六计数及非空last_reply，progress五项，20字段已列；深层往返仍须R10修复 | accepted | 结构观察 |
| P05 初次exact闭包 | L1 checked；L2概述 | manifest尾部与RUST_FILES一致，初次validate_workspace exact；不替代R15持续检查 | accepted | 结构观察 |
| P06 A1 hooks默认 | L1 checked；L2概述 | 默认source_identity/validate_workspace/rust_files指向原A1规则；不放宽A1骨架，后续修复保持此性质 | accepted | 结构观察 |
| P07 未重建／空间限制 | L1 known；L2限制 | 修复候选仅源码控制/rustfmt通过，完整Rust回放和协调者独立新build均未运行；原candidate-01 FAIL不得拼成PASS。资源约1.4–1.7GiB，低于2GiB开工floor | accepted | A2/M1 INCOMPLETE |
| P08 mixed nesting建议 | L1 known | 混合array/object邻界是可采纳额外探针，不是原Done when新增硬门槛；不据此缩减原全部必需检查 | accepted | 可并入R02/R10小型控制 |

## 协调者实际反例与后续

协调者使用原冻结driver、OS network guard、owned process group／30s截止，实际执行8项定向反例，exit0且进程组清理；binary before=after。原始input/output/command及结果在 `a2-review-01/independent-repros/`。反例执行成功的含义是**确认当前实现缺陷**，不是合同PASS，不替代修复后验收。

协调者另以固定stable1.96.0的真实rustc编译小型standalone基础探针，OS guard／owned group／30s截止、tool before=after，执行全部有限二次幂及±1ULP／双sign，共12,582唯一pattern。`LowerExp`与Python repr的精确十进制值有4个差异：`3e60000000000000`及负sign、`4310000000000001`及负sign。证据在 `a2-review-01/rust-shortest-probe/`；因此不能把直接替换`format!("{v:e}")`认定为R01修复。该探针是实际FAIL，不是pump构建或A2验收；四反例已交pair并入产品差分。

协调者随后对真实canonical.rs冻结私有副本作std-only固定rustc小探针（无Cargo/PG），compile/run实际exit0、OS guard/owned30s、源码/tool before=after、binary稳定。R01 formatter覆盖24,872唯一有限bits（二次幂邻值双sign＋三个seed各4096＋边界），与Python repr精确bytes零差异；证据 `a2-review-01/r01-real-module-probe-01/`，binary SHA `a5071e49879cbd4339f07cb2ed953a93f169c67f3fe131835855db9472e98782`。这是局部formatter通过，不替代产品完整build/嵌套/helper/传输回放。

另一个真实模块小探针258项中，协调者初版J期望生成误对bytes调用encode造成4项UNCLASSIFIED，原现场保留；修正期望后同冻结输入/输出仅剩2项：未闭合 `[`×9997，实际Python在该固定调用上下文RecursionError，Rust为invalid_json。已交pair核对实际必需oracle profile及首错顺序，不凭该单上下文改统一cap。实际新校验证据 `a2-review-01/codec-real-module-probe-01/oracle-correction-01/run-02/`，exit0、身份稳定；stdout469416bytes/SHA `c10ce47d3a48858353de697830956eedb586dbc02f30561fb4e9a073a8e1e767`。先前run-01因resolved解释器脱离venv缺psycopg2/exit1保留，不计覆盖；run-02使用venv入口并核target/pyvenv身份。此轮另核当前harness oracle(null,j)实际返回正确bytes。协调者曾误读其原条件表达式，现核对.encode原只作用else分支，J分支本就正确；不登记不存在的A2缺陷或修复。显式分支/J正控仅增强清晰性与证据。不将小探针执行exit0当业务全PASS。

全部修复交原A2 pair处理；不重新Oracle review。修复期间只能小型源码／Python控制，更多构建和PG待空间满足；不删历史P0/A1／candidate-01／审查快照。修复后必须新身份、完整规定构建／全corpus/负控及协调者独立验收，然后才放行A3/A4/B1依赖链。无暂存/提交/推送，SQL_LOAD_ORDER=N/A。
