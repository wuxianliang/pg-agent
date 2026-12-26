# B1 A-W1R：W1 释放窗口修订申请

日期：2026-11-13。状态：**READY_FOR_USER_DECISION / NOT AUTHORIZED**。本文件是可审阅的合同提案，不是实施许可。DP2 BLOCKED / I3 LOCKED / Q=false；生产 reserve UNKNOWN。未修改源码、启动新 full、运行 PG/provider 或进行 Git 写操作。

## 1. 为什么需要新决定

最新唯一有限诊断在 prepare 返回、verify 进入后因 owned RSS 越限失败：sampled 2183168000 B > 2147483648 B，producer -9、recorder 1。monitor PASS、cleanup GONE 不补足缺失的完整 spill/restore/result。19 个事件只取得 0..3，唯一机会已消耗。具体 verifier 内语句、堆对象和生产可行性仍 UNKNOWN。

两路 Oracle 均确认现有合同内没有已证合法 P/test 修复，但推荐不同：L1 选择提前释放 requests/coverage；L2 选择冻结 verifier 的流式等价例外。协调者建议优先 A-W1R，因为它保留 frozen689、原 verifier、三命名函数与运行时冻结声明，先改变没有后续 live 读取者的两条赋值位置。此选择不保证降低 RSS，更不保证通过 2GiB。

裁决及完整主张对账见 `docs/reviews/v25-m1-b1-verify-block-oracle-reconciliation-2026-11-13.md`。原计划和 R/F 收据保留，不追改为已批准。

## 2. 申请的精确范围

**一项合并决定，包含源码合同修订与最多一次新的完整有限控制；两者当前均未授权。**

| 条文/工件 | 建议修订 |
|---|---|
| closeout §4.1 W1 | prepare 返回后、原 verify 调用前立即置空 requests 和 coverage；expected 仍须经过原 verify、完整 spill/scan/publish/capture、request2 pin、pin captures 全成功后才清空 |
| closeout §4.2.7 | writer 故障仍 poison 并保留 expected；requests/coverage 已按新窗口释放，不要求在故障时恢复；异常继续传播，不进入后续业务窗口 |
| closeout §5.2 / glue inverse | 允许且仅允许该两条置空赋值的各一次重定位；用封闭 literal inverse 恢复旧 P，再沿原 inverse 核原合同，不能以被测当前源码生成 expected |
| full_spill phase inverse | 删除固定 phase 插入，再逆向恢复该两条赋值位置，必须恢复原1986 B函数及固定 SHA；不删旧义务 |
| R14/R25/F22/RESOURCE-DECISION | 历史机会仍已消耗；另申请仅对新 A-W1R 候选一次 full finite child，retries=0，启动即消耗，失败停止 |

获批后允许修改的业务源码仅三路径：

1. `v25/harness/m1_b1_regression.py::_b1_prior_glue`：将 W1 的 `a2.requests=[]`、`a2.coverage=[]` 移到 `prepare_a2` 返回后、原 `verify_a2_inputs` 前。W1 后段只清空 expected；W4 的三字段清空不变。
2. `v25/tests/test_b1_prior_lifetime_controls.py::full_spill`：同步移动到事件02 prepare-return之后、03 verify-enter之前。事件11/12仅围住 expected 清空；19事件编号/名字不变。新增小控制可在该既有测试路径内有界增加。
3. `v25/tests/test_b1_prior_glue_controls.py`：封闭 inverse 和小协作者动态序列同步迁移，保留全部原 modes/reasons/比较器/第二prepare/字节比较义务。

另允许全新私有批中的 phase-controls 新版本、W1R 小控制、qualification/recipe/receipt；原 `phase-controls.py` 及旧收据不覆盖。不新增其他受管源码路径。

**不申请修改：** frozen689、canonical/lib insert-only基线、prepare/verify/file_identity/canonical/producer/oracle/comparator、run_prior/run_a4/_request_bytes_equal 字节、command/原finally/两mismatch后单require、W2–W8、原schema和实际 release次数、原资源预算、FDS-1、shared process/recorder源码、Q条件或完整验收义务。实际字段语义仍须说明两早释放点，不能借沿用 schema 隐去新窗口。

## 3. 原始身份与审阅锚点

worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。当前 aggregate `2b06941289baf37a8c1ccda1054e28b2516639967cc237f959556d8dc7597557`，source750仅为当前事实，新候选重新展开，不硬编码数量。

| 当前文件 | bytes | SHA256 |
|---|---:|---|
| regression | 27337 | af543bb6e399ffb4b76c021e15fcd594228e6f32006dc27e00e4a8e65d3596fe |
| glue controls | 25693 | 7dc1608ced6cac24ba2c2f8d349f2fa1b8eebf3cf55335a09c661db86c270892 |
| lifetime controls | 35316 | 67f0d6ac94bb784f669b62011605381d834312d3f29e68e6251bfb9be9bf275b |
| full_spill.before.py（私有历史基准） | 1986 | b5ea3210fc1b40660752d4aafac9db7b7f287bea3f0d43a1bddb2096e26e9e7d |

读取义务：原 `verify_a2_inputs` 仅访问 cases.expected 及 request/case-set 文件；spill使用expected；request2 pin从原文件读取并用expected核ID；pin-capture只处理pin。W4所需requests经原pin恢复。静态读取分析和独立别名调查结果见下节，不能等同运行堆或RSS证明。

## 4. 批准前证据附件

两项只读调查均completed，无运行producer或控制。别名调查session `C3B95E18-2927-4135-AF26-54FB53E857A9`；时序调查session `1FEA77A6-3CB0-497C-8C00-4633B8C888A5`。

**消费者与别名。** `m1_a2_helper.bind_required`185–196的requests/expected映射、run_oracle及validate_observations的局部对象均在prepare返回前完成；它回写coverage的expectation_sha256，prepare随后写请求/coverage文件与expected身份。root已直接核bind_required及verify/glue。所查正常调用链未见模块级业务容器缓存；`EvidenceStore.write`同步编码落盘。这个静态结果支持两属性无后续live消费者，不能升级为“唯一强引用已证明”或“所有alias均不存在”。可能的异常traceback根、allocator arena和RSS归还仍UNKNOWN。test自身的prepared列表可保留Cases对象，但并不保留其被替换前的属性容器。`expected`必须继续保留。

**事件和采样。** 两处源码均用time.monotonic_ns，事件pid98024、control_dir与launch业务域匹配；四事件严格落在launch→cleanup范围，数值一致，无单位混用。prepare-return `17258334688916 ns`和verify-enter `17258335088125 ns`落在同一采样间隙，无法分辨两事件之间RSS。verify后6个ps采样的owned依次为1974255616、1974255616、2004336640、2046246912、2089074688、2183168000 B；首末差208912384 B，末值与terminal.sampled_peak一致。root直接spot-check `sample-0285.json`：ps窗口 `[17258364005250,17258377477875] ns`，owned1974255616 B，单个pid98024。事件前sample0284 owned1880506368 B的窗口结束为17258249152375 ns；到0285起点间隙约114.853ms。这些是前后观测，不能把两端owned当作事件时刻严格上下界，也不能把差值当某条语句成本。native maxrss与sampled peak仍分开，缺verify-return不补写。

**控制迁移的精确说明。** root已读原phase-controls完整114行。保留STAGES/EVENTS及19个phase调用原位，不采纳“移动赋值必然重排19事件”的说法。新私有控制将先逆移两赋值，再删除原19行/签名/CLI插入，恢复原1986 B full_spill和原lifetime基准；不重铸/覆盖before-image，不笼统放宽delete计数。小协作者检查分段为事件0..2三根尚存、3..11仅expected存、12起三根均空；verify/spill/pin断言同步。历史原函数仍在其独立旧namespace验证旧行为，不把新窗口套到旧函数；只把声明的两赋值重定位作为新旧行为差异。新增赋值/漏赋值/多移一处/错误事件应有负控。

## 5. 必须通过的有界控制

- W1R-1：绑定冻结 verifier exact pin并核其 cases 使用域；核 prepare→spill/pin/restore消费者，无 live requests/coverage 需求；不能仅搜索到属性名就当完整安全证明。
- W1R-2：生产glue与finite W1精确顺序：prepare→两字段清空→verify→spill→request2-pin→pin-captures（生产）→expected清空；小控制可忽略finite专有类型/结果测量语句时须逐项列明，不能宽泛删 AST 节点。
- W1R-3：私有 namespace 的真实code object小协作者在verify观察requests/coverage为空、expected完整，后续从原artifact恢复；不修改生产globals。
- W1R-4：早释放后注入spill故障，expected仍完整、store.poisoned=true、01 marker不存在、后续write被拒、业务不继续；verify失败亦不得继续spill。保留原异常类别。
- 双重exact inverse恢复旧P及历史1986 B full_spill；完整源inverse只允许具名的两字段赋值重定位与原批准插入，不改写旧before-image；保留原动态8模式、顺序、reason、second prepare与完整字节比较等义务。
- 重跑受影响的普通lifetime/A3行为、旧glue、T06、phase controls及新增W1R控制，逐次保留实际argv/exit。不运行producer的小控制先全部通过；无源变的recorder历史控制仅按其原适用域复用，不重新声称当前跑过。

## 6. 获批后的资格重建与唯一执行申请

1. 实施并定向review：只核该两赋值移动及测试迁移。发现额外冻结/声明/消费者冲突即停，不扩scope。
2. 重新展开source/aggregate/import closure，核689/insert-only/三函数bytes；原资格只证明原候选，不rebase。用原批准external binding重新执行B1Inputs.capture(full_python)/check及bounded R4，新receipt均O_EXCL。
3. 新recipe绑定新候选、新控制、原FDS-1及不变recorder实际pins；重新核紧邻Popen的空间/身份/资格准入。旧admission不可复用，production reserve仍UNKNOWN。
4. **申请最多一次新全尺寸finite控制**，原E1环境及2GiB/CPU240/245/wall300/0.1s/cleanup5/FDS-1等界不变；实际child启动即消耗，任何非零、资源/监控/身份/证据/清理失败或UNKNOWN均停止，无重试或环境轮换。
5. PASS须原完整功能exit0、全部19事件与源/结果/224813count/158695957bytes/A2_EXPECTED/类型/restore/captures，以及resource/monitor/cleanup全接受。仅得到该新候选finite控制证据，之后仍须完成production reserve/readers/closed packages和DP2独立接受。

失败后保持B1 UNVERIFIED / M1 INCOMPLETE，另作具名问题判断；本合同不授予自动冻结改造、追加full、涨预算、Q或生产prefix。即使批准，也不保证资源成功。

## 7. 用户决定

待决定：是否批准上列 A-W1R 窗口/失败语义/inverse 修订，并在有界控制与新资格全接受后授予一次新的完整有限控制？拒绝则保留全部失败及当前阻断状态，不改源码。
