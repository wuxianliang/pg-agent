# B1 收尾为何反复：两周根因调查与收敛计划

调查窗口：北京时间 2026-11-07 至 2026-11-21。截止快照：2026-11-21 15:13:34 +08:00。

状态：**调查与计划；未实施、未运行 gate/PG/provider、未控制目标 session、未暂存/提交/推送。**

## 1. 摘要：根因结论与因果链

**根因是：B1 的验收工具链本身仍在开发，完整验收却持续承担了调试这套工具链的工作。** 局部控制通过，不能保证真实生产者→消费者→终态接通；昂贵运行依次暴露小接线缺陷，修复再触发相关身份与资格重建。容量紧张和原异常丢失放大了返工成本。【推论；E03、E05、E10–E17】

这不是今天才暴露的风险。11 月 12 日复盘已明确承认“完整链的轻量接线验证做得不够早”，但 11 月 17 日仍发现 pin 固定到 accepted=false 的自锁，11 月 20 日仍有 pretty JSON 对 canonical reader 的冲突，11 月 21 日局部控制仍漏过 final_serializer 的真实调用。因此，**已识别的问题没有转化成一个能约束后续尝试的全路径验证与退出规则**，是反复持续的流程根因；具体失败各不相同。【E03:27、E10、E12、E16】

| 层次 | 为什么会反复 | 代表证据 |
|---|---|---|
| 发现太晚 | 没有先把真实入口的轻量正路径跑通，就进入昂贵批次；修一个才能看到下一个 | controller 未导入、accepted=false、JSON 字节契约不一致 |
| 验证不闭合 | 测试覆盖局部函数/合成对象，却未触达最终 consumer | 新8项控制未调用 final_serializer，JSON比较函数仍收到 bytes |
| 变更被放大 | 源码、工具、external、运行资格相互绑定，晚期修复影响多个下游 | source修复需新资格；但纯verifier ctime只需局部重绑 |
| 诊断与容量不足 | 包装异常丢失底层原因；大量展开证据挤占下一轮运行空间 | r18f两个stderr为空；归档2421叶释放约12.5GB后仍撞身份拒绝 |

```mermaid
flowchart LR
  A[局部修补与窄控通过] --> B[真实consumer路径仍缺覆盖]
  B --> C[完整运行或新工具首次暴露接线缺陷]
  C --> D[生成后继候选并重绑受影响依赖]
  D --> A
  C --> E[证据增长与首错信息丢失]
  E --> D
```

本计划采用已裁定的最小路径：复用现有依赖图、pin/readset和handoff，补齐原consumer完整正负路径，完成有限生命周期后再按原合同推进 fresh PREFIX→FULL1→同版本 FULL2。原验收强度保持；不启动通用runner重构。管理上的“一次批量修复”是明确假设，见§3.6。

## 2. 当前状态分析

### 2.1 目标、事实源与调查边界

本次目标是解释 session `221A1CCC-B020-47CE-9D7B-D0055DD26B69` 及其前驱为何在两周内反复不能完成 B1，并提出保持原验收强度的收敛路径。调查不控制仍在活动的目标 session，也不把历史 handoff 当作当前操作入口。【观测；E01】

事实源位于独立工作树：

- W：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- worktree ID：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`
- 截止快照 branch：`v25/m1-b1-closeout-2026-11-15`
- 截止快照 HEAD：`324ca7396b7f72ce5de8555766162bed618a630f`
- C：`W/prompt-exports/v25-b1-r18i-item1-source-coordination-20261120-01`

本窗口没有加载 W；三路只读探针读取 W，父调查通过根外只读命令核对承重引文。主 checkout 同相对路径查不到，不能否定 W 中工件存在。本文引用原始工件和 history，不以随后被覆盖的底稿行号作证。【观测；E01】

引用约定：

- **【观测】**：冻结材料中的直接观察或策展引文，不表示本次重新执行核查。
- **【推论】**：由所列观察支持的因果解释，不冒充已测量结论。
- **【建议】**：后续实施措施；O1–O3已裁，偏好驱动的部分保留假设标记。
- **【未知】**：冻结材料不能确定；注明执行时的核对方式。
- E 编号对应文末原始工件/历史事件索引；W/C 为物理路径前缀，单行 JSON 的字段引用使用文件 `:1`。

History 注册 workspace 实名为 `stannum`；按 `pg-agent` 查询为空属于路由问题。11/07–11/21 查询返回的 237 sessions 包含其他工作和本次调查，不能解释成 B1 运行次数、失败次数或成本。分段结果可能边界重复，活动记录也可能新增；history 有截断或旧索引，复查应使用 session UUID、0-based turn 和对应 UTC 日期。累计 Codex tokens 不能当作新增花费。【观测；E01】

### 2.2 按日关键事件与已查样本边界

| 日期 | 关键事实及其含义 | 出处与边界 |
|---|---|---|
| 11/07 | M0 r2 计划固定基线、采集/归一化、向量、独立 oracle、runner/receipt 和完整性纪律；文件自身仍标“计划，未实施”。M4 锚点为 `c1456908e3617a2e5382fbcb1bd681800269a9c3`，不能用历史 `994860d` 替代。 | 【观测；E19】这是谱系材料，不能据其静态状态推断后续从未执行 Rust。 |
| 11/08 | W 的 M1 计划将 B1 定义为 descriptor/schema/result/page/render 五模块纯工具合同，依赖 A2，原估 3–4 人日。 | 【观测；E02】定义和估时不等于实际投入或运行结果。 |
| 11/09 | 主协调前驱 `56E6BD7B-D54F-4642-81BE-1B529125EBAE` 收到持续推进整个 M1 的用户指令。 | 【观测；E06】turn0，2026-11-09T13:03:21Z。 |
| 11/10 | 冻结证据未提供可独立定位的当日首错样本。 | 【未知；E01、E06】不据此推断当天没有工作或失败。 |
| 11/12 | 用户在 turn9（UTC 11/11 23:21，北京11/12 07:21）主动要求暂停并解释。 | 【观测；E06】用户暂停属于应遵守的指令，不是工程根因。 |
| 11/12 | pause-and-failure 报告记录 13 项 clippy lint、混合整数 profile/reference reason 适配、70 条 case_ref 分支缺失、mutant 无区分力、R21 RSS 2,747,531,264B 超原 2GiB、cleanup PermissionError/UNKNOWN、约 634MB 冻结请求与辅助 256MiB 预算冲突，以及审计脚本路径/schema/xattr 错误。报告已经承认完整链轻量接线验证过晚、内存生命周期处理晚于功能、取证框架本身也是大量新代码。 | 【观测；E03】这些是前半窗口已识别的机制，不能写成今天才发现。 |
| 11/12 | 另一个 stalled-acceptance 样本中，controller 第 3 行 import `v25` 失败，8 个 child 全未启动；新增 before==after 封印还与 Cargo 合法 `.cargo-ok` 0→125 transition 冲突。 | 【观测；E05】前者不能因任务显示 Completed 或 handle expired 就算验收完成；后者有静态充分证据证明误拒，不能写成新候选第二次实跑失败。 |
| 11/13 | deep-plan 明确最终 source/资格、fresh278 PREFIX、fresh FULL1、同版本 fresh FULL2，以及每批 supplemental/resource/cleanup/PG 合取。 | 【观测；E04】不是修复一个局部模块即可宣布 B1 PASS。 |
| 11/14 | C01 FULL1 执行至 88/284 后出现 `b1_resource_monitor_failed`。 | 【观测；E07:10–16】原件未保存底层errno，不能据此判owner死亡或归因宿主取消。 |
| 11/15 | 11/15–16 的 r16 样本 owned RSS 为 3,291,889,664B，超过当时 3GiB。 | 【观测；E08】不是磁盘证据。 |
| 11/16 | 随后用户批准 B1 sampled RSS 4GiB。 | 【观测；E08】不能继续把旧 3GiB 当现行 B1 sampled 预算。 |
| 11/17 | r17j 出现 guardian identity 对短命进程/zombie 的发现竞态；另有前台 owner 消失导致 abort 的独立样本。 | 【观测；E09】不能统一归为 Rust 业务合同失败。 |
| 11/17 | PREPARE 固定 pin 指向 `accepted=false` proposal，原字节下 consumer 必拒；root 口头接受或 monkeypatch 不能满足正式 consumer。 | 【观测；E10】这是可在 FULL 前发现的确定性自锁；报告同时给出新 sealed closure 的修复边界。 |
| 11/18 | r18f 运行 4314s 后失败；确认 B1 sampled current 4GiB 与 E11 同 worker lifetime `ru_maxrss` 2GiB 的预算域错配。4752 次 heartbeats 的 sampled peak 为 2,914,811,904B；异常被 ContractError label 替换，两个 stderr 为空，原始异常链未保存。 | 【观测；E11】确认机制不等于确认历史首错；不能断言 `guard_calls==2048` 或唯一 RSS 归因。报告抬头已注明后续受控诊断复现与修约。 |
| 11/18 | 一次容量盘点中，`prompt-exports` 约 64.5 万文件、逻辑 68.4GB，包含非 B1；一个 C01 目录约 35.5 万文件、allocated 37.9GB。 | 【观测；E18】历史采样；allocated 不等于 APFS 可独占回收空间。 |
| 11/19 | 冻结材料未提供独立、可定位的当日运行结论。 | 【未知；E01】不补造事件。 |
| 11/20 | r18g PREFIX 实际完成 278 命令，exit 2 为预期诊断；producer pretty JSON 与 reader canonical+LF 不兼容，postterminal binder 拒绝。随后还发现 78,354,039B A3 fixture 超过旧 64MiB read-budget；128MiB 读上限修约已获。 | 【观测；E12】64MiB 是历史缺口，不能继续写成当前未修 blocker。 |
| 11/20 | r18h PREFIX 独立 PASS/root predecessor；其 FULL1 随后 fixture bootstrap 失败，PG 为 `FAILED_RUNTIME_RETAINED`。解释器诊断显示 worktree `uv` 选到了缺 `pgembed` 的 `.venv`；显式 `UV_PROJECT_ENVIRONMENT` 的 import-only 对照通过。 | 【观测；E13】原调用的 `ModuleNotFoundError` 未直接保存；诊断对照不能冒充原始异常。 |
| 11/20–21 | r18i 已完成正式 capture/check。`source757` 先为 `459793…`，后为 `d73a6c0971556cd7e36c532c7ad3056d9a36e451731b7186f8bd4f7a3c832bbd`；旧 candidate03 已被后继替代。 | 【观测；E14】不能沿用暂停时 NOT_STARTED，也不能把旧 candidate03/live 不等写成尚未处理漂移。 |
| 11/21 | 主协调 turn3 中，两批 2421 叶经归档及 hash/gzip 核验，净 free 增加 12,499,505,152B；空间缓解后立即遇到 helper identity 拒绝。 | 【观测；E18、E15】free 约 16.5GB 只是当时值；该样本说明空间不是充分根因。 |
| 11/21 | 历史 qid1907 actual exit 1，helper 身份比较拒绝，失败发生在 lease/Guardian/helper/PG 前。现时 verifier 的 ctime 与已存值不同、SHA 一致，但当次完整 identity 未保存。 | 【观测；E15】不能确定唯一原因，也不能归因于归档。formal 主线不绑定该 verifier ctime，已有局部重绑可保留 accepted capture 的依据。 |

上述时间线是**已查样本的机制归纳**，不是全部 PG 尝试或全部失败的穷举。【推论；E01、E18】

### 2.3 原始目标、验收规模与当前状态

B1 被验对象是五个纯工具合同模块：descriptor、schema、result、page、render；依赖 A2。五模块为纯合同层，不代表其完整验收可以删除 resource、cleanup 或 PG 义务。【观测及推论；E02、E04】

原验收规模保持：

| 项目 | 必须保持的口径 |
|---|---:|
| 主集合命令 | 284 |
| obligations | 607 |
| assertions | 6679 |
| cases | 6634 |
| golden | 30 |
| mutants | 3 |
| overlays | 6 |
| A2/A3/A4 | 原 authority 中的数字及要求全部保持 |

原合同§7.2明确：A2=224813，A3=762及3locks；late H42=42及4 integer environments；A4 PGNUM=24672、27detectors、229responsibilities。还须核两轮A2/原comparators、两278seals及actual consume、23compile早核/late284 join、三个gap类别为空、六overlay resolutions及原false字段。每批独立审计覆盖actual success delivery/schema/exact members/bytes/metadata、原资源样本与清理、source/Python/external before/after及完整supplemental。核exact sets和原proof_validator，不能只比标量。【建议；依据：E04、E20】

此前候选已有 6634 请求差分、6633 公共比较、唯一 RESOURCE004 原诊断角色，以及 native/allocator 分项核合；但同一候选完整链没有闭合。因此，历史分项结果只能按其原身份引用，不能拼成新的 B1 PASS。【观测；E03】

截止快照：

- `FULL1 FAILED / B1 UNVERIFIED / M1 INCOMPLETE`。
- publication 已完成，172 个 READY inputs。
- 当时 qid `fcc281cadadd481d97173923ae46ab70` 尚无 PTY、READY、owner、reserve、receipt；READY deadline 为 300s。
- free、F−R、qid、argv、环境、当前 checkpoint 均须执行时重取，不能从本文直接启动。【观测；E17】

### 2.4 确认、推论、未知与反例

| 类别 | 结论 |
|---|---|
| **确认** | 曾有 import、accepted pin、JSON 编码、类型边界、解释器选择、身份比较及资源预算域等不同首错；它们不是一个业务 bug。【观测；E05、E10–E16】 |
| **确认** | 11/12 已指出轻量全路径接线过晚；后续仍有原 consumer 才能暴露的问题。【观测；E03、E12、E16】 |
| **确认** | 在 checkpoint30 的对应版本，新增 8 个控制未触达 `final_serializer`；bytes 被交给仅接收 JSON 类型的 `same()` 仍会拒绝。【观测；E16】不能据此断言活动版本至今未修，当前版本须由完整 fixture 判定。 |
| **确认** | 源码 bytes、device、verifier ctime 的失效面不同；formal 主线不绑定上述 verifier ctime。【观测；E15–E17】 |
| **推论** | “局部 PASS→昂贵完整运行发现接线缺口→修复及相关重新资格→再次完整运行”是共同返工放大器。【推论；依据：E03、E05、E10、E12、E16】 |
| **推论** | 缺少原始异常链会降低归因确定性，增加诊断往返；不能据此量化多花了多少时间。【推论；依据：E11、E13、E15】 |
| **未知** | 活动 handoff 的最新状态，以及 qid1907 当次完整 identity。【未知；E06、E07、E15】 |
| **未知** | 高频窄 steering 是否增加总耗时、增加多少。没有完整逐工具计时因果证据，不给百分比、平方级复杂度或成本估计。【观测及推论；E18】 |

必须保留的反例：

1. 用户主动暂停不是工程根因。【观测；E06】
2. r17j 的短命进程/zombie 竞态不能判为 Rust 业务合同失败；前台 owner 消失是另一独立样本。【观测；E09】
3. qid1907 未保存当次完整 identity，不能称 ctime 为唯一原因，也不能归因归档。【观测；E15】
4. 腾空间后立即撞上 helper identity，说明磁盘不足不是充分根因。【推论；依据：E15、E18】
5. 早期 serializer→model→stage1→serializer 只是当时的循环风险；后续 10/8 边界控制及 stage1 construction 已通过，不能继续把早期循环风险列成当前未修事实。【观测；E16】
6. 静态 `NO_RUST_BUSINESS_OR_PG_EXECUTED` 不证明两周内从未执行 Rust；历史 reader64MiB blocker 也不能覆盖已获 128MiB 修约的后续状态。【观测；E01、E12】

## 3. 设计

### 3.1 组件、接口、状态与端到端数据流

#### 现存 W 控制面

下表描述已获证的职责，不虚构未提供的实际脚本名或函数签名。

| 组件/接口 | 现有职责、所有权与约束 |
|---|---|
| checkpoint / active handoff | 提供当前候选、指针、资格和启动约束。它是定位入口；历史 checkpoint 不授予当前运行权限。【观测；E16、E17】 |
| `current_inputs.helper` | 活指针，不能当作文档静态字段；对应完整模型需要第四个 substitution，不能坚持旧 exact-three。【观测；E16】 |
| chain / model / stage1 | 组装并验证实际工具链依赖。其真实调用边、导入来源和输入输出必须在执行前从原入口解析，不能用 AST 相同或 pin 长度相同替代行为证明。【建议；依据：E05、E16、E21】 |
| serializer / final serializer | 消费严格类型和 schema 的输入，产生原合同输出；`remember(path)` 不接受 pin dict，JSON 比较器不能直接接收 bytes。【观测；E16】 |
| finalizer / postterminal binder | 消费实际终态及其字节合同。pretty JSON 与 canonical+LF 的历史不兼容证明此边界必须覆盖真实读写双方。【观测；E12】 |
| 六个 authority | 保持原字段集合；按原顺序 keyset 数量为 22/21/10/8/10/24，不在本计划内增加字段。【观测；E16】 |
| 三个 serializer 输出 | 分别受 793/1727/15864、合计 18384 的原上限约束；执行时核对原 authority 对单位及计量边界的定义。【观测；E16】 |
| root / PTY / stdin | root 持有原 PTY/stdin；READY、exactPID issuer、独立身份/age/freshF、唯一 receipt、实际终态的顺序不能改变。【观测；E17】 |

实际生命周期沿用原接口：

```text
读取活动 handoff
→ 核对固定内容、全部preF root records/authorizations及已发行的有限source/tool input-use许可
→ root持有原PTY/stdin，单次启动；不重复已消费的publisher/source/tool发行
→ 同次 READY
→ issuer02显式绑定exactPID
→ 独立只读allpins＋完整identity＋age＋final freshF/F−R
→ 原协议允许的唯一receipt-pin JSON+LF
→ 实际终态
→ 另行授权、仅三个 serializer 输出
```

对截止快照的有限fixture，全部preF root records/authorizations与有限source/tool发行在PTY前完成；C49已发行的publisher/source/tool不得重复。READY后的issuer02按原合同发行当次剩余绑定。finalF是同次READY及原许可发行之后的最后容量采样，不能挪到PTY前。最终独立核验包含allpins、完整identity、age及F−R；pin不符亦须停止。receipt-pin与既有运行证据仍按原协议产生，不扩大finalF后写入集合或三个输出授权。未来PREFIX/FULL从当时active handoff映射原步骤，不复用旧qid或旧发行工件。【建议；依据：E17】

没有 READY、真实进程或终态时，不得用 task Completed、过期 handle、预期 exit 或人工描述代替。READY/终态有序事件必须来自同一次实际运行；重复通知只能关联原运行，不能产生第二次启动或第二份 receipt。【建议；依据：E05、E17】

#### main 侧谱系及可复用纪律

M0 计划的责任分工是：capture 观察原生产边界，normalize 先验证完整性/身份/digest 再归一化，oracle 提供独立期望，runner 串行组织完整集合，receipt 记录真实结果，source manifest 覆盖实际执行闭包。其评审特别纠正了事务边界、完整 consumer 观察、秘密扫描、fixture 单一所有权和中断收尾问题。【观测；E19、E21】

本次复用这些纪律，**不新增一套通用 runner，不复制另一套 source 判定器，不把 M2 全量 corpus 追加为 B1 新义务**。设计 §3.6 在此提供证据完整性原则；B1 的具体验收集合继续由原 authority 决定。【建议；依据：E04、E20–E22】

### 3.2 闭合依赖图与一套冻结输入：复用现有载体

**Oracle-adjudicated 2026-11-21，O1选A。** 先复用已有 ACYCLIC 图、FILE-PINS、index、readset及handoff；不强制新增execution-package.json、schema或递归验证器。“一套冻结输入”是这些现存权威共同指向的内容集合，不是另一套批准协议。

| 必须保留的信息 | 唯一主载体与不变量 |
|---|---|
| 来源 | handoff抬头记录物理worktree、branch/HEAD、活动入口及其摘要；历史值作比对，不切回历史HEAD |
| 内容身份 | 既有source aggregate与FILE-PINS记录工具bytes、原schema/manifest/规范身份 |
| 节点与边 | 现有ACYCLIC图＋readset；每节点实际绝对路径、角色、类型/编码、生产者/消费者、aggregate/authority引用；动态指针必须有当次明确目标 |
| 运行观测 | 原READY/receipt记录qid、PTY/owner、完整identity元组、age、环境及reserve来源；不倒灌稳定内容摘要 |
| 复用与失效 | handoff新增人可读表，列原版本、依赖节点、可引用范围、失效触发与原证据引用 |
| 完整覆盖 | 同表逐边引用完整正路径、精确拒绝场景、真实结果及其hash；已通过同版本控制按原身份引用 |
| 限制与责任 | 直接引用原authority的命令/退出语义、预算、允许输出、终态consumer及UNKNOWN/PG责任，不复制为新权威 |
| 状态及版本 | 表头注明format/版本，逐项列准备、依赖核对、fixture验证、正式采用、内容冻结的证据是否成立；未核或阻塞明确标出，不另设机器状态机、不映射B1 PASS |
| 裁决适用性 | 引用本计划§3.6及执行时是否命中推翻条件；本轮裁决不在实施时重复 |

每项信息有一个权威来源，表只是视图。存在冲突，以原consumer及原authority为准。图、pin和readset已有承载能力须在实施前核对，不能假定现成图已经正确。

闭合检查的具体做法：从活动入口沿实际pin、aggregate、导入、子进程和动态指针展开；逐边登记合同；检查缺失节点/循环/旧目标；以原fixture实际读集核对静态图，缺边、多出闭包外输入、错误目标均阻塞。沿用已有展开器与检查接口，固定遍历顺序；图遍历是节点/边的线性工作，但不以此承诺文件读取或fixture耗时。单做AST一致、pin长度或静态图不能证明消费成功。

**只有某个必需字段确实无现存载体时，才使用单一私有sidecar承载缺失的稳定字段。** 不建schema注册表或新准入层。新路径必须未用、O_EXCL创建、目录0700/文件0600、禁止symlink逃逸；如已存在先读其真实状态，不覆盖。未知format版本不得被整理工具当空记录消费。动态状态继续进原授权通道。

禁止摘要自引用：稳定内容hash不含自身digest、由自身digest决定的绝对路径、尚未产生的READY/receipt/终态hash；FILE-PINS不把自身列入自身输入。外层handoff可记录sidecar路径和hash，sidecar不反向pin外层。不得为了满足“冻结”预造PID或未来证据。所有准备性变更须在对应finalF前完成，既有运行记录按原协议另行产生。

§3.4列的是完整检查义务，不是一组必须全部新跑的测试：逐行对照当前同版本证据，仅补缺口。当前重点是原final_serializer真实正路径及path/JSON/bytes、canonical字节边界；三个已知拒绝场景若已在同版精确覆盖则直接引用。独立边界控避免一个失败遮蔽其他缺口，最终完整正路径单次执行。

### 3.3 稳定内容身份、运行观测与影响范围复用矩阵

**Oracle-adjudicated 2026-11-21，O2选A：保留原检查，按真实依赖限制重验。** 分层用于解释依赖和决定重验范围，不删除ctime/device、不改变consumer拒绝合同。【建议；依据：E15–E17】

| 变化 | 直接失效面 | 重验与复用规则 |
|---|---|---|
| 执行闭包内源码 bytes 改变 | source 资格，以及真正引用该 source aggregate 的下游 | 重新计算闭包和资格，按依赖图重建下游。不能只看入口或 Git 零 diff；也不能无依赖证据地宣布所有历史工件失效。 |
| device 改变 | 绑定该 device 的 external/准入 | 按原 identity 元组重新绑定并验证相应准入；不自动推翻仅绑定内容身份的独立结果。 |
| verifier 纯 ctime 改变、SHA 不变 | helper 辅助身份路径 | 当前证据支持局部重绑可保留 accepted capture；仍须走原 consumer 所需身份校验，不能仅在说明文件改值。 |
| qid、PTY、PID/birth、age 或 reserve 改变 | 当次运行资格和 receipt | 创建合法新运行绑定；旧 receipt 不可复用，也不可把旧 PID 当当前 owner。 |
| schema、编码、消费者 bytes 改变 | 对应 producer→consumer 边及其下游 | 重新跑真实边界正负路径；只有同版本控制才可引用。 |
| 未变化、且无上述传递依赖 | 原证据身份保持 | 引用原结果及原哈希，不 retag 成新版本结果。 |

以上前三行的失效边界来自现有策展结论；具体下游集合须由执行时的实际依赖图决定。【观测及建议；E15–E17】

同版本FULL1/FULL2按原合同§7.2核共同source aggregate、规范/策略、SOURCE-FINALIZATION共同输入pins、Python provenance、批准external declaration SHA及具名三函数bytes。各lane的spec/owner/caller/package实际pins另记，因绝对路径不同不要求整个文件SHA相等；candidate_key、home/workspace/target/build/binary/PGID/birth和真实metadata各批分别记录，不做归一化。FULL1审计接受后才准FULL2；若需改候选source则不能沿用FULL1做“同候选FULL2”。【建议；依据：E04、E20】

### 3.4 原 consumer 验前覆盖与既有义务映射

所有新增覆盖均用于证明既有义务已接通，不增加 284/607/6679/6634/30/3/6，不改 A2/A3/A4，不新增完整 FULL 层级。预期拒绝场景由控制的父级检查其确实拒绝；不能将负例 exit 1/2 混作正式验收成功。

| 建议措施 | 对应既有义务 | 必须拒绝的具体场景 | 必须通过的完整正路径 |
|---|---|---|---|
| 闭合依赖图 | 总计划 §3.5；M0 source-manifest 纪律 | 漏 helper、动态指针仍指旧目标、aggregate 漏输入或出现未解循环 | 从活动入口递归解析至全部真实 consumer，实际读取与图一致 |
| 身份分层 | 总计划 §3.5；原 identity/准入合同 | 用 SHA 相同绕过原 ctime 检查；device 已变却沿用其旧准入 | 原字段完整校验，按真实边局部重绑，保留没有依赖的 accepted 证据 |
| 一套冻结输入（现有载体，条件性sidecar） | 总计划 §2.2、§3.5 | pin 仍指 `accepted=false`，靠口头批准或 monkeypatch 放行 | 原 consumer 读取新 sealed closure，正式采纳结果与冻结输入完全一致 |
| 原 consumer 完整正负路径 | 总计划 §2.2；M0 capture/normalize 纪律 | pin dict 送入 path 接口、bytes 送入 JSON `same()`、pretty JSON 送入 canonical+LF reader | 原入口实际经过 model/stage1/final serializer/finalizer 所需路径，消费真实输出并到达合法终态 |
| 影响范围复用矩阵 | 总计划 §3.5；设计 §3.6 的身份原则 | 源码变了仍引用其旧 aggregate 结果；纯 helper ctime 变化却强制重做无依赖 capture | 变更节点的传递闭包重验，其他精确同版本控制按原身份引用 |
| 有限停止与批量纠错 | 总计划 §2.2、失败纪律；M0 incomplete 纪律 | 达阈值后换 qid、换缺陷标签继续无界重试 | 一次批量修复后完整 fixture 通过，重新正式采纳再进入昂贵运行 |
| 容量保留及预算域核对 | 原 resource/cleanup/PG 义务；M0 measure 纪律 | F−R 不足、R 从剩余反算、把 lifetime `ru_maxrss` 当 sampled current、压缩后未核验即删原叶 | 按原域计量，容量准入成立，归档可核验且 PG/UNKNOWN 责任仍可追踪 |
| 原始异常链保存 | 总计划 §2.2 receipt；M0 capture/中断纪律 | 注入底层异常后仅剩 ContractError label，或收集器丢 stderr 却声称诊断完整 | 原错误类型、cause/context、阶段、退出事实在原授权证据通道保留，上层分类仍能回溯根异常 |

历史 78,354,039B fixture 应按**已获修约的 128MiB reader**验证实际消费路径及上限边界，不能重新以旧 64MiB 判拒，也不能因此扩大其他预算。【建议；依据：E12】

### 3.5 错误、边界及有限失败停止条件

#### 有限停止与一次批量纠错——已裁的管理假设

**Oracle-adjudicated 2026-11-21，O3选A；次数是管理偏好，没有实测最优性。** 只约束未来按本计划明确开立的一轮收敛工作，不追溯计数、不控制活动目标session。

1. 活动上下文核对完成后，在既有handoff登记本轮起点与既有证据。首次控制面失败即保留原件和原链，不因换qid自动续跑。
2. 汇总全部已证接线缺口，每项列原件、生产者→消费者边、实际拒绝与未证义务。未证猜测不进修复清单；先用相互独立的边界观察避免首错遮蔽后续缺口。
3. 至多一次集中修复；补齐受影响控制后，以原consumer单次完整正路径判定闭合。其他同版本控制按原身份引用。
4. 集中修复后控制面问题复发或出现新结构性阻塞，本轮以INCOMPLETE结束；输出原件/原链、差分、未证义务、UNKNOWN/PG/cleanup责任。按失败边及缺失义务识别同类，不靠改标签、qid、目录或candidate名称重置次数。
5. 后续新尝试须提供此前缺失的、针对具名根因边的新证据，解释为何原修复集合不足，并符合原有授权、引用上轮INCOMPLETE。默认不再新增强制Oracle审查；没有新证据不得把失败升级成无界循环。若新证据证明串行遮蔽使一次集中修复不可达，明确调整有界分段规则后才执行。
6. FULL中出现的控制面问题记为此前覆盖缺口；若已进行本轮集中修复，则按第4–5项以INCOMPLETE结束该episode，保留、分析后仅在具名新根因证据与原授权成立时开新轮。FULL阶段、换qid或改标签均不产生第二次修复额度，不自动重跑FULL或再交Oracle。真实业务合同失败按原B1规则；资源floor/abort、用户暂停、宿主中断按原guardian/用户指令处理，不伪装成新业务通过，也不解除责任。

本轮停止仅禁止继续产生该轮新尝试；必要的有界收尾、UNKNOWN保留及PG/lease责任持续。【建议；依据：E03、E11、E16、E18】

#### 异常链与中断

失败记录至少保留：

- 原异常类型、模块、可保留的traceback、cause/context；不输出secret、prompt或凭据。
- 发生阶段及最后完成的协议步骤。
- 实际 argv/环境身份的安全引用、PID/birth、exit/signal。
- stdout/stderr 是否为空、未产生、收集失败或达到原输出上限。
- 原始错误与上层稳定分类之间的对应关系。helper身份拒绝另保存已存元组与当次完整identity及逐字段差分，明确观测时点；不以事后ctime替代当次记录。

记录必须使用原授权日志/receipt 通道，服从秘密扫描及单命令 32MiB 上限；不能通过无限日志旁路扩大预算。若通道无法保留必要原链，应判证据不完整并停止进入 FULL，而非丢失后继续推断唯一首错。【建议；依据：E11、E13、E21】

timeout、SIGINT/SIGTERM、owner 丢失或证据写失败时，停止新准入，按原有界收尾与进程组终止/reap 规则执行；已可能产生外部 IO 的操作继续保持 unknown，不改写为“未执行”，不换 key/qid 自动重放。【建议；依据：E09、E21】

#### 容量与保留

保持原限制：

| 项目 | 原限制 |
|---|---:|
| start | 13GiB |
| floor | 8GiB |
| abort | 5.5GiB |
| scratch | 6GiB |
| B1 sampled current owned/group RSS | 4GiB |
| E11 whole-worker lifetime ru_maxrss（已获独立修约） | 4GiB，仍有180s/512MiB文件及原recursion/native/origin/restoration限制 |
| 采样间隔 | 0.5s |
| 单命令 | 240s / 32MiB |
| full / outer | 14400s / 14430s |
| 准入可用量 | F−R ≥ 13GiB |

B1 sampled current与E11 lifetime peak数值同为4GiB但指标不互换；释放内存不重置lifetime峰值，瞬时未采到的>4GiB峰仍可被E11拒绝。E11声明与enforcement须原子一致，无env override；冻结m1_b1_regression.py不得修改。依据`W/docs/reviews/v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md:3`、`:7`、`:29`及当前`v25/harness/m1_a4_suite.py:36`、`:49`。

F 必须临启动实测；R 取原 reserve authority 的独立需求，不能从“剩余还能凑多少”反算。scratch 与 R 的计入关系沿用原定义，核对时禁止漏计或重复扣减。floor/abort 触发后按原 guardian 规则停止准入或执行 abort，不延迟到 outer timeout，也不擅自修改 UNKNOWN 分类。【观测及建议；E18】

容量保留采用已存在的归档模式：先确定可归档叶及其责任边界，再建立 hash 清单、压缩并做 gzip/hash 核验，最后才能按授权处理原叶，并记录净 free 实测差。allocated、逻辑大小、压缩大小和实际净 free 分开记录；归档不改写历史 lane，也不删除 retained PG 或 UNKNOWN 的责任索引。【建议；依据：E18】

必须继续保留：

- `/private/tmp/v25-m0-pg-9vt2qfhf`、另一个 retained runtime 及共同 lease 的责任。
- PID369 UNKNOWN。
- PID926 birth reuse 的核对责任。
- 晚期 GONE 不能追溯改写为历史 cleanup 成功。
- 不以数字 PID 单独识别进程，不误杀复用 PID 对应的 `syslogd`。【观测；E18】

### 3.6 已裁决的选择、理由及可推翻条件

2026-11-21批量裁决两路均完成，均选A；本轮已经处理，实施阶段仅核对适用性。主观置信度用于说明证据强弱，不代表成功概率。

| 项 | 已选方案及理由 | 置信度/假设 | 什么证据能改变它 |
|---|---|---|---|
| O1 现有入口 vs 通用runner | 闭合现有fixture/chain，复用现有图/pin/readset/handoff；已到READY准备仍重构框架会扩大资格面。保留完整信息，仅无载体字段用单一sidecar | 中高；**现有载体能无损承载全部信息是保守范围假设** | 具体缺失字段触发sidecar；只有可复现证据显示原入口无法满足原合同且定点修补不可行，或用户明确扩大范围，才另议通用runner |
| O2 局部重验 vs 删除身份检查 | 保留source/device/ctime全部原检查。已知formal主线不绑定该verifierctime，所以只重绑实际依赖部分 | 高，限于现有依赖证据；无删除字段授权 | 实际readset显示capture绑定该字段或source bytes变了，则扩大对应失效面；删字段须具名合同修约和替代正负路径证明 |
| O3 有界纠错 vs 持续候选链 | 未来一轮至多一次集中修复；复发/新结构性阻塞结束为INCOMPLETE，后续须有新根因证据及原授权，不默认递归Oracle审查 | 中；**次数是管理偏好，用户可覆盖** | 具体串行遮蔽证据证明一次集中修复不可达，可改有界分段；用户改变预算偏好或获得相关实测计时也可调整；“只差一点”不构成理由 |

独立critique可以纠正事实、恢复遗漏、指出新缺口；只有命中上表推翻条件的具名新证据才重开既决选择。O1/O3不是用户亲自选择的偏好，保留assumption标记。当前无法恢复的开放事实只有qid1907当次完整identity/首错与未留存的历史异常，不以重复读日志或新增模型投票补造。

## 4. 逐文件影响

本次实际交付只有本文文本。下列 W 改动和收尾工件均为未来收敛落点，不代表本轮写入。

以C46为截止前已完成stage2的具体定位快照；实施时再核最新active handoff，已消费路径只读、不复跑。执行准备在既有handoff表登记逐文件条目：**绝对路径、现存/新增、角色、实际符号、输入输出合同、变更理由、依赖、复用/重验范围**。未解析条目不得进入修复或封版。定义CH=`W/prompt-exports/v25-b1-r18i-fixture-chain-actual-preparation-20261121-01`，SER=`W/prompt-exports/v25-b1-r18i-serializer08-actual-preparation-20261121-01`。C46:24–50列出了以下实际路径，供定位而非授权。

| 文件/落点 | 现存接口或建议新增 | 变化及原因 | 依赖与边界 |
|---|---|---|---|
| `docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md` | **现存文档，本次唯一交付目标** | 扩展根因、证据、有限收敛路径、裁决项和执行索引 | 不写 W，不表示 B1 或 M1 已完成 |
| `C/ACTIVE-CONTEXT-CHECKPOINT-30.md`、`C/ACTIVE-CONTEXT-CHECKPOINT-49.md` | **现存历史快照，只读** | 作为引用保留；不覆写旧状态或结果 | 最新入口从活动 handoff 解析，不能假定 49 仍最新 |
| 活动 handoff/checkpoint 的实际路径 | **现存接口，执行时定位** | 按既有格式交接当前包身份、责任和阻塞 | 不改历史 checkpoint；准备写入须在 finalF 前 |
| CH/chain_staging_contract_08.py、CH/FINALIZE-ISSUANCE-INPUTS-CANDIDATE-10.py及CH/s/{m.json,l.py,p.json} | **现存接口，执行时逐文件登记** | 只修完整 fixture 证明的接线、类型、readset/substitution 缺口 | 与被改 consumer 的控制一起更新；真实缺口才改 |
| SER/ROOT-READBACK-SERIALIZER-CANDIDATE-ACTUAL-STAGE1-K3.py及SER/SERIALIZER08-MODEL-ACTUAL-STAGE1-B2.json | **现存接口，执行时逐文件登记** | 分开 path、JSON、bytes 合同；保留 exact-type/schema 和三输出限制 | 与生产者及完整 consumer 正负路径验证原子完成 |
| CH/stage2/FILE-PINS-01.json所指finalizer/binder/reader及SER/SERIALIZER08-FIXED-INPUT-SCHEMA-ACTUAL-STAGE1-K3.json | **现存接口，执行时逐文件登记** | 仅在当前版本仍有证据缺口时修编码/终态消费；验证已获 128MiB 修约 | 不把历史缺陷当当前必改；不扩大原 authority keysets |
| v25/harness/m1_b1_helper_identity.py及C46:16的D05 core04/envelope02实际路径 | **现存接口，执行时定位** | 按实际身份元组局部重绑；保存当次完整观察 | 不删除 ctime/device；不无故重做 accepted capture |
| v25/harness/m1_b1_fixture.py及CH/stage2/READY-INPUT-LIST-01.json所指wrapper/issuer | **现存接口，执行时定位** | 明确解释器及 `UV_PROJECT_ENVIRONMENT` 来源，覆盖 import→实际启动 | import-only 是预检，不能替代生命周期结果 |
| 原 authority、pin、source/capture 工件 | **现存合同** | 原样引用；只有真实依赖变化才创建合法后继 | 不 monkeypatch、不 retag、不原地改 accepted 历史 |
| 既有handoff中的失效/覆盖表；必要时单一私有sidecar | **表为建议增补，sidecar仅条件分支** | 无损承载§3.2信息，优先引用现有ACYCLIC图/FILE-PINS/readset | 只补无载体的稳定字段；不加入六authority键集、不新增准入 |
| 原 fixture 日志、stderr、receipt 通道 | **现存输出接口** | 保存原始异常链、真实生命周期及退出事实 | 遵守原写入授权、秘密扫描和预算，不另开无限日志通道 |
| W 中该阶段 `README`、matrix、ledger、Result | **既有W/v25/README.md及stage收尾工件** | 关联同版本完整结果、失败保留和 PG/cleanup 责任 | B1 完成不等于整个 M1 完成 |
| `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md` | **总计划指定，已核W中存在，main未有该文件** | 后续在正确交付树更新合同→case→真实结果映射 | 本轮不新建或补写 PASS |
| `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md` | **总计划指定，已核W中存在** | 记录精确重验、修约、UNKNOWN 和未关闭责任 | 不覆盖历史 lane 或关闭无证据债务 |
| `docs/plans/v25-rust-control-pump-2026-11-06.md` 的 Result | **现存文档** | 未来按正式结果增补 B1 子项及 M1 整体状态 | 保留历史；不因 B1 单项通过标 M1 完成 |

M0 计划、M0 critique、v25 设计稿和 `AGENTS.md` 在本次作为只读权威。五个 Rust 生产模块的修改**不属于本收敛方案的默认范围**；若真实 B1 合同失败需要改生产源码，应按其 source 影响范围另行建立新候选。

## 5. 风险、证据兼容与保留

| 风险 | 处理及退出条件 |
|---|---|
| 活动 session 已超出截止快照 | 执行时核对最新 handoff、物理树和候选；旧 qid/argv 不再用。本计划不能覆盖活动协调者责任。 |
| 图/表被误当新authority | 现有 consumer 不必读取该文件；所有正式批准仍经原 pin/accepted/receipt 接口。若原协议之外又依赖侧记签字才能放行，先纠正这种扩大。 |
| 收敛检查反而增加一套验收 | 每项检查按 §3.4 映射既有义务；不增加产品 corpus、FULL 层级或新里程碑。 |
| 身份分层被误用来跳过安全检查 | 保留所有原字段校验；分层只决定失效范围。删除字段须另行修约。 |
| 不同候选结果被拼接 | 逐项绑定原身份；最终 FULL1/FULL2 及各批合取满足原同版本规则，历史 PASS 不 retag。 |
| 异常保存再次失败 | 完整 fixture 必须证明底层异常能穿过现有包装保留；仅剩 label 或缺失通道即阻塞 FULL。 |
| 归档改变 metadata 或破坏引用 | 归档前登记依赖，核验 hash/gzip，保留历史索引；按真实变化局部重绑，不能事后臆测因果。 |
| PG/进程清理被误判 | UNKNOWN、birth reuse、retained runtime 和 lease 责任持续保留；缺证据不写 cleanup PASS。 |
| 文档收尾改变 source 身份 | 按原 manifest 区分规范输入与结果报告；若正文或规范属于闭包，先完成输入修改再验收，不在 receipt 后改输入。 |

没有生产数据库或 journal schema 迁移。handoff表标注format/版本；条件性sidecar也遵循同样版本识别，旧工具不消费它，未知版本不能当空记录。它不修改旧 receipt，也不把旧结果重新解释为新规格通过。【建议；依据：E20、E21】

## 6. 实施顺序、验证与执行索引

### 6.1 顺序与依赖

以下全部是未来执行规程，当前未执行。

1. **准备闭合原 consumer fixture 入口。**  
   核对活动上下文，定位实际文件，展开依赖、环境、身份和输出边界，复用现有图、pin/readset，登记尚未闭合字段与覆盖缺口。发现已解决事项直接记录其精确版本，不重复修复。

2. **核对已裁决方案的适用性。**  
   O1–O3本轮已裁，实施只核对§3.6推翻条件；无新证据不重复Oracle。若当前成果已完成某步，精确核原证后接续，不能因本计划重开已消费stage1/stage2/capture/controls。

3. **完成一次有范围的批量纠错。**  
   只改完整 fixture 所证明的缺口。以下变化必须原子完成：producer/consumer 类型或编码修复及其正负控制；helper 绑定及其校验；依赖图与实际输入集合。不能留下“局部控制绿、原入口仍坏”的中间资格。

4. **有限实测生命周期。**  
   按§6.2原入口验证preF准备、真实PTY/READY/issuer、独立allpins/identity/age/freshF、唯一receipt-pin、终态和最终consumer；按裁定阈值失败即止。这里证明的是工具链闭合，**不是B1**。

5. **formal source/current/seven-domain/tool adoption 与一套输入冻结。**  
   fixture实际终态、原consumer/readback及root qualification成立后，完成原合同的source/current/seven-domain/tool adoption，再冻结现有载体所指内容集合。按影响矩阵保留无依赖accepted capture，不改变历史accepted证据。fixture实测前所需有限source/tool input-use、owner/reserve等许可必须由原链先满足，不得等此步才补授权；有限许可保持原false状态，不等同完整adoption，不追认旧执行。PREFIX/FULL各自仍有独立准入和finalF，不能转借fixture容量或运行权限。

6. **fresh PREFIX。**  
   执行原 278 命令诊断路径，检查原预期诊断、实际命令数量、终态和 binder 接受。预期 exit 2 不等于完整 B1 通过；也不能只看 exit 2 就判失败或通过。

7. **fresh FULL1。**  
   执行原 284 命令及其全部义务；source、资格、资源和证据有效。失败保留原链并按停止规则处理，不自动形成下一候选。

8. **同版本 fresh FULL2。**  
   满足原同版本约束；逐批重新核对运行身份和容量。若内容或合同改变，不能继续称为同版本 FULL2，须按影响矩阵重新建立相关资格和验收序列。

9. **硬性收尾。**  
   PREFIX、FULL1、FULL2 及各批 supplemental/resource/cleanup/PG 按原规则合取；核对所有原计数、A2/A3/A4、UNKNOWN 和责任记录。fixture 成功、分项成功或 serializer 输出成功均不能替代。

10. **更新正式收尾工件。**  
    README、matrix、ledger、Result 关联真实证据，SQL 登记项按无新增 SQL 记 N/A。本文不授权暂存、提交、推送。未来只有完整计划里程碑满足验收及适用授权时才按 AGENTS 收尾；B1 不得被拆作整个 M1 已完成，v24 分支例外不套给 v25。

### 6.2 验证命令与人工检查

#### W 侧：执行时从 active handoff 读取

W 侧不提供旧 qid 的可执行命令。每次调用必须完成以下完整规程：

1. **准确查找。**  
   在获准访问的执行环境中确认物理 W、worktree ID、branch/HEAD；读取最新 active handoff，并核对其关联 checkpoint、候选和授权。需要 history 时使用 workspace `stannum`，以 UUID/turn/UTC 日期复核，不用 main 搜索结果代替。

2. **核验调用闭包。**  
   从 handoff 提取完整 argv、解释器、cwd、环境、输入/输出路径、pin、helper 和 authority。递归核对实际读取目标及摘要，确认第四个 fullmodel substitution、六 keysets、三输出限制和 reader 修约均属于当次版本。

3. **按调用阶段核验资格与环境。**  
   有限fixture前核对stage2/capture等实际依赖及当次有限source/tool input-use、owner/reserve等许可与范围；原模板的`execution_authorized=false`、`source_adopted/domain_complete=false`保持，不要求fixture后才产生的完整formal adoption。PREFIX/FULL1/FULL2前分别核对原合同的source/current/seven-domain/tool adoption、source/capture、各lane实际执行准入及容量资格；有限fixture许可不得转借。两类调用均明确`UV_PROJECT_ENVIRONMENT`及`pgembed`所在解释器；导入通过只属预检。

4. **核验容量、所有权与preF准备。**  
   核对原R来源与F−R需求、scratch、RSS预算域、deadline、PTY/stdin owner及PG/lease/UNKNOWN责任。当前有限fixture须在PTY前完成全部preF root records/authorizations，核对已发行的有限source/tool许可，不重复publisher或source/tool发行。READY后的当次发行仍按原issuer合同；最终F留到第5步实测，所有准备性写入须在该finalF前完成。

5. **单次调用。**  
   使用核验后的原完整argv，root持有原PTY/stdin。按同次READY→issuer02显式exactPID→独立只读allpins＋完整identity＋age＋final freshF/F−R→唯一receipt-pin JSON+LF发送至原PTY的顺序推进。无READY、pin或身份不符、超龄、容量不足即按原规则结束，不换旧qid重试。PREFIX/FULL使用当时active handoff对应的原接口，不硬编码本快照的发行文件或qid。

6. **终态处理。**  
   等待实际终态，核对 exit、输出、原异常链及 retained 责任；不把过期 handle 当完成。只有取得后续对应授权，才产生原三个 serializer 输出；不额外生成未经授权的 postterminal 工件。

7. **记录复用或停止。**  
   按影响矩阵登记结果；达到停止阈值即保留 incomplete，结束本轮并保留差分与未证义务；仅有新根因证据和适用授权才开后续尝试，不自动重跑capture/PREFIX/FULL。

人工签核必须覆盖：实际入口触达final serializer、JSON/bytes/path边界、canonical+LF、有限fixture许可与完整adoption的阶段区分、preF及post-READY原顺序、独立allpins及正式accepted pin、完整identity/age/freshF、唯一receipt-pin的实际字节合同、原异常链、同版本关系，以及各批PG/cleanup合取。

#### 参考命令：总计划§3.6继承回归闭集（不在main另跑一套）

以下仅保留总计划既有命令以便执行者核对；本次未运行。未来只在当前获授权的正确工作树、按原里程碑要求执行，与B1 reader/fixture命令分开；不能拿main结果给W候选背书，也不因为列入本附录就重复跑一套。它们不增加B1原命令计数。最后一项 fresh 日志目录应由执行者按原私有证据规则预分配，不能复用旧目录。

```bash
uv run python v24/load.py
uv run python v24/s1/setup_db.py --self-check
uv run python v24/s1/test_ddl.py
uv run python v24/s1/test_g1.py
uv run python v24/s2/test_g3a.py
uv run python v24/s3/test_g2.py
uv run python v24/s4/test_g2b.py
uv run python v24/s5/test_g4.py
uv run python v24/s6/test_g5.py
uv run python v24/s8/test_g7.py
uv run python v24/s7/test_g6.py
uv run python v24/s9/test_g8.py
uv run python v24/s10/test_g9.py
uv run python v24/s11/test_g10.py
uv run python v24/s11/test_node.py --node
uv run python -m v24.host.plugin_smoke --multilingual-smoke
uv run python v24/s12/test_g11.py
uv run python v24/host/test_worker_phases.py
uv run python v24/ui/run_m4_checks.py --log-dir <fresh-private-directory>
```

前 11 条保持历史 closeout 顺序；其后 extension/M4 不重命名历史计数。M4 内部保持 34 checks，s13 项逐项映射，不以旧 receipt 代替当次义务。【观测；E20】

#### 参考命令：M0§6.4冻结证明接口（历史阶段语义）

```bash
git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 -- v24
git status --porcelain -- v24
git ls-files --others --exclude-standard -- v24
git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 -- v24/sql v24/load.py v24/host/deepseek.py
git diff --exit-code c1456908e3617a2e5382fbcb1bd681800269a9c3 -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 v24/s6 v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12
test ! -e v25/rust
```

这些命令保留 **M0 阶段语义**：最后一条只适用于 M0 重建/审计，不能用来拒绝 M1 合法存在的 Rust workspace；M0 的 `v24` 整树零改动也不能未经阶段核对直接套用所有后续阶段。main 的结果不能证明 W 候选身份。`994860d→B-M4` 历史差异审计单独保留，非零如实记录，不能通过重定基线造零。【观测及建议；E19、E20】

所有未来 gate 仍遵守 Fake provider、外部 IO 不进入数据库事务、原权限和私有证据纪律；本计划没有真实 provider 授权。

### 6.3 执行索引

规模表示相对工作量：小＝局部整理/核对；中＝跨多个 consumer 的接线或 fixture；大＝原诊断批次；很大＝原完整 FULL。规模不预测通过概率或完成日期。

| 项 | 目标（Goal） | 完成条件（Done when） | 关键文件（Key files） | 依赖（Dependencies） | 规模 |
|---|---|---|---|---|---|
| C0 证据、活动上下文与适用性 | 分清截止事实和当前入口 | 物理树、活动 handoff、责任及未知项登记；逐项核§3.6适用性，保留原责任 | 本文、活动 checkpoint、原 history 引用 | 无；详见 §2.1、§6.2 | 小 |
| C1 闭合依赖图 | 定位原 consumer 的全部真实输入 | 每节点有实际路径、类型、摘要、边和失效范围；无未解析动态指针 | 原chain/model/stage1/serializer/finalizer；现有图＋handoff表 | C0；详见 §3.1–3.3 | 中 |
| C2 适用性核对 | 使用本轮已裁O1/O2/O3 | 新证据未触发推翻条件；已完成步骤有原证引用 | 本文§3.6、active handoff | C1；裁决本身已完成 | 小 |
| C3 批量纠错 | 修复已证实的控制面缺口 | producer/consumer 与正负控制一起完成；没有偷偷改预算/键集 | §4列出的实际文件及当前后继 | C2；详见 §3.4、§3.5 | 中 |
| C4 有限 fixture 生命周期 | 证明原入口到终态闭合 | 完整正路径通过；拒绝场景确实拒绝；异常链可回溯；停止阈值有效 | 原 fixture、PTY/receipt/终态消费与日志通道 | C3；详见 §6.2 | 中 |
| C5 adoption 与冻结 | 建立正式可执行输入 | fixture终态/consumer/readback及root qualification成立后完成source/current/seven-domain/tool adoption；原consumer接受sealed closure；复用矩阵成立；一套输入及准备写入在finalF前冻结 | 原 authority/pin/helper/source；现有图＋handoff表 | C4；详见 §3.2、§3.3 | 小至中 |
| C6 fresh PREFIX | 完成原 278 命令诊断 | 原预期诊断、计数、实际终态及 binder 均满足原要求 | 当时 active handoff 指定入口和证据 | C5 | 大 |
| C7 fresh FULL1 | 验证第一批完整 B1 | 284/607/6679/6634/30/3/6、A2/A3/A4 及本批合取满足原合同 | 同内容集合完整入口、resource/cleanup/PG 证据 | C6 | 很大 |
| C8 同版本 fresh FULL2 | 排除跨候选拼接 | 与 FULL1 满足原同版本要求，本批全部义务通过 | 同版本入口及独立 fresh 证据 | C7；身份变化按 §3.3 处理 | 很大 |
| C9 硬性收尾 | 形成可复核结论 | 各批 supplemental/resource/cleanup/PG 合取；无缺证据项；工件真实同步 | README、matrix、ledger、Result | C8；详见 §6.1 | 中 |

### 6.4 原始证据索引

W/C/CH/SER均按§2.1/§4的物理路径展开，不能用main同名文件代替。下列行号指原工件，不引用已经覆盖的底稿；history为0-based turn。关键承重原件经父调查窄读复核，表中历史采样不视为当下事实。

| ID | 原始位置 | 证明什么 |
|---|---|---|
| E01 | `C/ACTIVE-CONTEXT-CHECKPOINT-46.md:5`、`:12`；`C/ACTIVE-CONTEXT-CHECKPOINT-49.md:3`；history.list_sessions(workspace=stannum,11/07–11/21) | 路径/HEAD/分支及截止状态；237为当次总会话查询口径，含非B1，非运行总数 |
| E02 | `W/docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1047` | B1五模块、依赖A2、3–4人日规划估算 |
| E03 | `W/docs/reviews/v25-m1-b1-pause-and-failure-analysis-2026-11-12.md:7`、`:15`、`:27`、`:42` | 分项已执行；早期失败分类；接线太晚及协调责任；controller未导入 |
| E04 | `W/docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md:9`、`:22`、`:237`、`:246`、`:248` | release合取、完整计数、跨批共同域与lane特有差异；§7.3旧2GiB已被后继修约，不沿用旧限值 |
| E05 | `W/docs/investigations/v25-m1-864a-stalled-acceptance-2026-11-12.md:44`、`:62`、`:75`、`:111` | import故障及0/8、Cargo合法marker与全等封印冲突 |
| E06 | history `56E6BD7B-D54F-4642-81BE-1B529125EBAE` turn0=2026-11-09T13:03:21Z、turn9=2026-11-11T23:21:01Z、turn10=2026-11-12T00:54:30Z | 连续推进授权；用户暂停在北京时间11/12，不算工程根因 |
| E07 | `W/docs/reviews/v25-m1-b1-3gib-c01-full1-independent-failure-audit-2026-11-14.md:3`、`:10`、`:13`、`:15` | 88/284与parent_identity监控丢失；底层errno未存，PG责任UNKNOWN |
| E08 | history `48161A3F-CCFB-402E-890B-494A1FACA87B` turn15；`19AA98EB-B324-461B-A2DD-DEC80358512B` turn0；`W/docs/plans/v25-m1-b1-r17-rss-4gib-closeout-plan-2026-11-16.md` | r16实测RSS超3GiB及随后B1 sampled4GiB修约 |
| E09 | `W/docs/investigations/v25-m1-b1-r17j-guardian-identity-failure-2026-11-17.md:5`、`:18`、`:40` | guardian竞态；0.3074s是候选子进程持续时间，不是精确首错PID证明 |
| E10 | `W/docs/reviews/v25-m1-b1-full1-acceptance-pin-blocker-2026-11-17.md:20`、`:34`、`:44` | accepted=false自锁；需要新sealed closure，不能热补丁 |
| E11 | `W/docs/investigations/v25-m1-b1-r18f-deep-root-cause-and-space-2026-11-18.md:3`、`:96`、`:109`、`:327` | RSS域错配、原链丢失、sampled peak、历史首错未知；后续诊断不恢复原异常 |
| E12 | `W/docs/investigations/v25-m1-b1-r18g-prefix-terminal-binder-refusal-2026-11-20.md:13`、`:24`、`:34`；`W/docs/reviews/v25-m1-b1-r18h-prefix-full-progress-2026-11-20.md:9`、`:19` | 预期PREFIX exit2、canonical拒绝、128MiB修约及后继PREFIX接受 |
| E13 | `W/docs/investigations/v25-m1-b1-r18h-full1-fixture-python-selection-failure-2026-11-20.md:18`、`:21`、`:24`、`:37`、`:46`、`:50` | 278命令后fixture失败、异常遮蔽、discovery债务、uv差异与诊断边界、源码修复影响 |
| E14 | history `221A1CCC-B020-47CE-9D7B-D0055DD26B69` turn2；`C/ACTIVE-CONTEXT-CHECKPOINT-30.md:13`、`C/ACTIVE-CONTEXT-CHECKPOINT-46.md:16` | capture已完成及757/d73…后继；旧candidate03不是当前输入 |
| E15 | history `7189BC20-25D6-4E31-8EE5-E06F4A1FFC8A` turns0–2；核心session turn3；`37249827-FACE-4DB5-AE68-8BCDFDE36EF3` turns0–1；C30:13 | helper identity当次完整元组缺失；纯ctime仅影响辅助路径；file-only非runtime采用 |
| E16 | `C/ACTIVE-CONTEXT-CHECKPOINT-30.md:16`、`:21`、`:37`、`:45`、`:55`、`:59`、`:65`；C46:22 | 类型错误、早期cycle风险及后继解除、新8漏finalizer、活helper指针/第四substitution |
| E17 | `C/ACTIVE-CONTEXT-CHECKPOINT-49.md:5`、`:7`、`:9`、`:13`；C46:24–50 | publication/172输入、历史F、300s READY、原PTY/stdin与receipt流程；stage2已完成 |
| E18 | history `6008EA74-F9A5-4B22-9A1C-F6E868CCC0C3` turn0；核心session turn3；C46:14；C30:30；`W/docs/reviews/v25-m1-b1-r18i-paused-next-session-prompt-2026-11-20.md:27`、`:90` | 历史存储规模、2421叶净回收、资源预算及PG/UNKNOWN/birth-reuse责任 |
| E19 | `docs/plans/v25-m0-baseline-2026-11-07.md` §4.2–§4.10、§6.4、§8 | M0谱系/冻结与完整性纪律，非本次运行结果 |
| E20 | `docs/plans/v25-rust-control-pump-2026-11-06.md:277`、`:283`及§2.2、§4.4、§5 | source闭包、每里程碑继承回归/收尾/失败纪律 |
| E21 | `docs/reviews/v25-m0-baseline-plan-critique-2026-11-07.md:13`、`:69`、`:144` | 正反路径与证据完整性；历史早稿问题不能重列当前bug |
| E22 | `docs/designs/v25-rust-control-pump-2026-11-06.md` §3.2–3.4、§3.6 | 设计与完整性原则；M2/M3不加给B1做新范围 |
| E23 | `AGENTS.md:9`、`:24`、`:50`、`:65` | gate实际通过、收尾、逐路径提交；当前只计划不触发Git里程碑操作 |

### 6.5 规划证据对账与保留范围

**Oracle reconciliation：** 初稿2路中GPT完成、Opus provider_error无正文（1/2）；其完整规划正文作为保留基线。随后具名裁决2路均完成（2/2），并非初稿补成双路通过。以下是全部实质主张类别的处置；相同主张合并但保留来源。O表示裁决Opus、G表示裁决GPT、B表示初稿GPT。

| 主张 | 来源 | disposition | 核对依据及本稿位置 |
|---|---|---|---|
| 工具链仍在开发/FULL发现接线缺口/窄控不闭合 | B/O/G | accepted | E03/E10/E12/E16；§1、§2 |
| 原规模、分项不可拼接、fixture非B1 | B/O/G | accepted | E04/E13；§2.3、§6 |
| 时间线/路由/截止/会话数与成本口径 | B | accepted | E01/E06–18；§2和索引，补完整UUID/原行号，纠正北京时间 |
| 定量耗时/穷举次数/原RSS唯一首因 | B保留未知、O一处错误宽归因 | rejected | E11原异常未存；不作穷举或成本归因 |
| 源码/device/ctime不同失效面、原检查保留 | B/O/G | accepted | E15、C30:13；§3.3 |
| 旧cycle/旧64MiB/旧candidate必须按后继理解 | B/O/G | accepted | C30:45、C46、E12；历史不重列当前blocker |
| 组件/原READY与PTY/六authority/三输出 | B/O/G | accepted | C46/C49；§3.1、§4 |
| 强制新execution-package及五态状态机 | B | rejected | O1以既有图＋pin/readset＋表无损承载，避免新增工具链；§3.2保留所有字段/检查/阶段证据 |
| digest目录/自引用、未来hash/动态PID回灌 | B/O/G | accepted | 已有多处循环风险；§3.2明确禁止自身/未来证据反向hash |
| 原图算法/实际读集/版本权限/复用信息 | B/O/G | accepted | 信息全部保留；优先沿用原展开器，不强制另写递归验证器 |
| 现有图表足以承载所有字段 | O/G | unresolved | O1范围假设；执行时逐字段核，无载体才用单一私有sidecar |
| 单一sidecar后备及权限/格式兼容 | O/G | accepted | 不增authority；§3.2/§4/§5 |
| 逐独立边界识别拒绝，原consumer完整正路径 | O/G | accepted | E16新8未触达关键函数；§3.4，已同版覆盖则引用不重跑 |
| helper拒绝时保存原/当次完整identity差分 | O | accepted | qid1907缺当次元组；§3.5 |
| 原异常/cause/context/空stderr分类/中断UNKNOWN | B/O/G | accepted | E11/E13；§3.5，原通道和预算内 |
| 全资源预算/归档verify-before-removal/PG责任 | B/O/G | accepted | E18；§3.5，磁盘/内存分域 |
| 一轮最多一次集中修复、不换qid重置 | O/G | accepted | 管理假设，无最优次数实证；§3.5/§3.6 |
| 新轮需新根因证据和原授权，不默认强制Oracle | O/G | accepted | 避免再次审查循环；§3.5 |
| 自动限制总轮数/两consumer边作为硬阈值 | O单路提议 | rejected | 没有原合同或实证支持；保留“定点不可行的可复现证据”触发另案，无新增数值门槛 |
| 已裁决留到实施再裁 | B | rejected | 本轮已完成；实施仅核适用性，§6.1/C2 |
| 逐文件影响/九风险/原阶段命令/执行索引 | B | accepted | §4–6完整保留；M0命令仅历史阶段，main结果不证明W |
| 底稿自引、缺完整UUID/行号 | B | rejected | 全部换E01–23原工件/history，不保留被覆盖底稿为权威 |
| 裁决O开头称另一路仍失败 | O | rejected | 工具本轮实际两路Completed；按实际组状态记录 |

初稿所有实质章节、21项覆盖台账内容均保留或按上表具名修正；删去的只有工具包装、底稿自引和被等价简化的独立状态机/文件要求。原资源声明已按E11后继修约核对，保留当前E11 lifetime4GiB及其与sampled current的指标区别，不复用旧2GiB限制。

**独立critique处置：** [一次有界审查](../reviews/v25-b1-closeout-root-cause-plan-critique-2026-11-21.md)提出2项必修与2项澄清，均已对C46:56–60、C49:7/13原件核对并纳入：§3.1/§6.2恢复PTY前preF、READY后allpins与唯一receipt-pin接口；§6.1/§6.2/C5区分有限fixture许可和后续source/current/seven-domain/tool adoption；§3.4统一冻结输入名称；§3.5明确FULL控制面失败不重置修复预算。没有重开O1–O3，没有新建执行框架或增加FULL层级。

**Phase7.5保真核对已完成：** L01–L07对应§1–3.1；L08–L14对应§3.2–3.6及具名裁决；L15–L21对应§4–6.4。逐项保留事实、接口、边界、失败行为、顺序与验证；针对原执行包要求和错误时序的修正均有上述理由。规划导出已完成消费，不作为执行依赖；本文及审查保留决策与原始证据入口。本结论是文档/证据核对，不是gate或B1通过证明。

历史上下文主链：`56E6BD7B-D54F-4642-81BE-1B529125EBAE` → 后续协调记录 `934C6CB7-1A21-4D6A-90B5-55D14097ABAE`、`85F0D4F0-0606-40CF-B9E5-200C800C4141`、`B937248A-1AC4-4F50-BDF7-1665131C60CC` → 目标`221A1CCC-B020-47CE-9D7B-D0055DD26B69`。箭头仅表示已查交接谱系，不声称session父子所有权或穷举所有尝试。无外部API/网页依赖，不做外部研究。
