# 多语言插件间 Cordis 系统设计稿审查报告

日期：2026-12-02。审查对象：`docs/designs/cordis-multilang-interplugin-2026-12-02.md`（下称「设计稿」）。基准文献：`docs/paper/A_Programming_Paradigm_for_Spatiotemporal_Composability_2114250287861366784.md`（下称「论文」）、`docs/designs/v25-rust-control-pump-2026-11-06.md`（下称「v25 稿」）、`docs/designs/cordis-plugin-system-2026-10-25.md`（下称「v2 稿」）。本报告只审查事实准确性、数学/逻辑闭合性与遗漏，不评价实现品味。

## 1. 总体 verdict

**总体 verdict：设计稿方向有价值，但当前版本不能作为「遵守论文数学规则」的实施授权；核心 service invocation、acquisition、跨进程逆回调、≃、independence 与瀑布续延都还没有形成闭合证明，且有多处对 v2/v25 的事实误引。**设计稿正确识别了若干真正困难点（逆必须可持久化、provider/consumer teardown 排序、host 崩溃不是论文模型的一部分、daemon 是前置依赖），也正确继承了 v2 的红项表、cell `restore_prev`、realm「隔离不是 ACL」等事实。但它把若干尚未证明的实现假设写成了论文定理的直接兑现：最严重的是 Active-only invocation 校验与「consumer teardown 调 provider release」之间存在直接死锁反例；acquisition 的「outcome + 逆同事务」不能覆盖外部执行已经发生后、事务提交前的崩溃窗口；digest+version 相等被错误当作可操作的 observational equivalence；而 Active 后的稳态 service operation 根本没有被纳入论文十规则的步语义。建议按本文 §5 逐项重写得失、前提与协议后再评审。

---

## 2. 事实错误清单（按严重度排序）

### F1.【高】错误声称 v2 稿没有显式执行 total-on-provision

- 设计稿位置：L89-L90 称「这条 v2 稿没有显式执行，本稿提升为硬前提」；L267-L268 又称「`dom(σ_n)=p_n`（M10，v2 稿没有这条）」。
- 原文位置：v2 稿 L593-L595 明确把 P6.3 定义为 total-on-provision，并要求 L-Finish 逐 key 检查本 fiber 自己 `provides[]` 中每个 key 都有 live contribution，缺一项即 L-Raise；v2 稿 L597 进一步说明批量原子性不是定义、L-Finish 校验本身才是 Definition 69 的落点；v2 稿 L677 的矩阵也列出「L-Finish totality（Def 69）」。
- 错误内容：v2 稿并非没有显式执行 M10；它已经将其作为 Confluence 前提 P6.3 和 L-Finish 硬校验。
- 修正建议：删除「v2 没有」两处说法。可改成「v2 已有 DB 行形态校验；本稿需要重新论证 capability/invocation 形态下 provision 的可观测完备性」。

### F2.【高】把 v25 对「跨语言 service proxy」的未限定排除改写成只排除直连/旁路形态

- 设计稿位置：L22 称「无跨语言 service proxy 的**直连**形式——本稿的 host 中介 invocation 不是 service proxy」；L204-L206 进一步断言 v25 排除的那种形态是「插件间直连或代理转发，调用不经过 effect 账本」，因此 host 中介不是 proxy。
- 原文位置：v25 稿 L15 的非目标就是未加限定语的「跨语言 service proxy」；v25 稿 L291 对未来 daemon 明确写「不使用 UDS、不加 service proxy」；v25 稿 L409 与 L458 也重复「不引入/无跨语言 service proxy」。v25 稿没有把它定义成「只有直连或绕过账本的代理」。
- 错误内容：设计稿对 v25 非目标作了有利于自身的狭义解释，该解释没有原文依据。host 中介 invocation 是否落入 v25 的 service proxy 禁令，是架构裁决问题，不能靠重新命名消失。
- 修正建议：把 host-mediated cross-plugin invocation 明确列为**超出 v25 当前冻结范围的新 ABI/架构扩展**，需要 owner 显式裁决；在裁决前不得声称与 v25 非目标兼容。

### F3.【高】「service acquisition = v25 resource」不符合 v25 资源合同的实际形状

- 设计稿位置：L232-L237 称 v25 已有 `prepare/invoke/release/inspect` 四操作与 reservation 稳定身份，因此「service acquisition = v25 resource；handle 就是 reservation；inspect 是对账通道」。
- 原文位置：v25 稿 L243-L255 的 wire 是 `{operation,reservation,args}`，`reservation` 是请求中的稳定身份；resource 的结果形状仅为 prepare `{prepared:true}`、release `{released:true}`、inspect `{observed:known或absent}`。v25 稿 L258-L260 还规定了输入/输出限额与未知分类。没有任何条款说 provider 可在一次 invoke outcome 里返回一个新 acquisition handle，也没有 reservation 枚举或扫描接口。
- 错误内容：设计稿把「既有 resource 操作集」误读成「动态 service acquisition 合同」。尤其 §6.2 L221-L224 是 provider 返回 `{outcome, acquire: handle}` 后 host 才写逆账本，这不是 v25 现有 reservation 生命周期。
- 修正建议：要么定义新的 acquisition ABI revision（含 reservation 由谁生成、prepare/commit 两阶段、provider durable record、inspect 是否可枚举）；要么承认这只是借用四个操作名，不是「直接复用」。

### F4.【中】错误声称 v2 稿「从未真正用到」Thm 63

- 设计稿位置：L170-L172 称 v2 稿因为没有 invocation 路径，「从未真正用到这条定理」。
- 原文位置：v2 稿 L407-L414 明确用 pin、两段式释放和 `withdrawn_at`/`released_at` 实现「旧 pin 在消费者排空期间仍可读」，并直接标注这是论文 §4.4.3 Th 63 的 consumer teardown 读取保证。
- 错误内容：v2 确实没有跨进程 invocation，但它明确使用了 Thm 63 的值读取/绑定保持部分。设计稿的说法过强。
- 修正建议：改为「v2 只使用 Thm 63 的 pin 可读性；本稿额外需要证明 operation invocation/process liveness，这部分超出了 v2」。

### F5.【中】把 v2 的事件 refinement 说成已无条件证明正确

- 设计稿位置：L300-L302 称 emit/parallel/serial/bail 四者已被 DP5 验收，「v2 稿已证明这条路的正确性」。
- 原文位置：v2 稿 L605-L607 的命题明确以 listener 步独立、宿主满足 E1–E3、listener 不依赖同步副作用为条件；v2 稿 L611 又列出 waterfall next、`emit` 同步性和数据依赖破防三类偏差。
- 错误内容：v2 的证明是条件 refinement，不是无条件正确性。设计稿引用时丢掉了前提。
- 修正建议：引用时保留 P7.1/P7.2/P7.3 与偏差表；尤其不能用它支撑「waterfall 忠实版数学上精确」。

### F6.【中】夸大论文对结构性兼容不可判定的表述

- 设计稿位置：L184-L186 称「结构性子类型不做（论文自证其行为合同不可判定）」。
- 原文位置：论文 L1942 说的是行为合同使谓词「complex」，并进一步说「once parametric polymorphism introduces bounded quantification」时 undecidable；L1944 说统一模型仍是 open problem。
- 错误内容：论文没有断言一切行为合同的结构性兼容都不可判定。
- 修正建议：改成「行为合同复杂，含 bounded quantification 的 parametric polymorphism 时不可判定；v1 因此选择名义+精确版本」。

### F7.【低】Algorithm 6 的拒绝形态被误写为「三态拒绝」

- 设计稿位置：L228 称「论文 Algorithm 6 的三态拒绝（undeclared/inactive）原样保留」。
- 原文位置：论文 L1681-L1691 的 Algorithm 6 是成功返回 committed binding，或抛 `INACTIVE_ACCESS` / `UNDECLARED_ACCESS` 两类错误；不是「三态拒绝」。
- 修正建议：写成「成功 + 两类拒绝」，或直接列设计稿自己的五个错误码，不将其归入 Algorithm 6 原文。

### F8.【低】Thm 66 前提与「注册树深度有界」的层次混淆

- 设计稿位置：L67-L70 把 `len(e_n) ≤ K`、有限名、注册树深度有界并列成「论文 Thm 66 前提」。
- 原文位置：论文 L1365-L1375 的 Thm 66 前提是 ≺ 无环、每个 `len(e_n) ≤ K`、Definition 60 的名字集有限、且每步应用 lifecycle rule；论文 L1409 才把「注册树深度有界 + len 限制分支」作为推出有限名的一类组件条件。
- 错误内容：注册树深度有界是实现有限名假设的充分工程条件，不是 Thm 66 字面前提。
- 修正建议：分开写「定理假设」与「本系统如何保证假设」。同时注意论文没有名为 E1–E3 的 fairness 条款；E1–E3 是 v2 稿为实现扫描语义显式加入的外部假设（v2 稿 L421-L425、L577-L583）。

### F9.【低】daemon pipe EOF 活性义务被写得像 v25 既有合同

- 设计稿位置：L345 称 provider 进程「被要求 pipe EOF 自行退出（daemon wire 活性义务）」；L351-L353 又称这是 v25 §3.5.3 的「自然延伸」。
- 原文位置：v25 稿 L291 明确 daemon/hello 只是未来设计约束，M0–M3 不实现；v25 稿 L110、L134 的 EOF 语义是宿主 control IPC/ticket 的收尾，不是 daemon backend 的活性义务。
- 修正建议：统一改成「本稿新增 daemon backend 活性义务」，不要暗示它已经在 v25 冻结面中。

### 事实核对无误或基本准确的主要点

- v2 红项 R1–R5 的名称与内容：设计稿 L20、L306 与 v2 稿 L704-L716 一致。
- cell 的 `restore_prev`：设计稿 L158 与 v2 稿 L270、L392 一致。
- realm「解析隔离，不是 ACL」、近者优先：设计稿 L192-L194 与 v2 稿 L242、L453 一致。
- witnessed inverse 的作者义务：设计稿 L172 引用论文 §5.1.1 与论文 L1527 一致。
- withdrawal guard 的数值读取保证：设计稿 L57-L60 对 Def 50/Thm 63 的概括大体忠实；问题不在引用本身，而在后文把它扩展成跨进程 invocation 存活性证明。

---

## 3. 证明/逻辑缺陷清单（按严重度排序）

### L1.【致命】release 逆回调同时被 resolution-drift 与 provider-Active 校验拒绝，§6.4 证明不闭合且与 Thm 63 正面冲突

- 设计稿位置：M3 L54-L55 要求 host 在**每次 invocation** 核对 consumer 的 `ω` 仍等于 target，不等即拒绝；§6.2 L214-L215 还要求「provider Active」，L228 的错误码包括 `resolution_drift`；§6.4 L241-L243 声称 consumer teardown 调 provider release 时 provider 必活着；§7 L271-L272 又说 L-Leave 后 host 拒发新 invocation，L-Unload 由 guard 挡住。
- 论文位置：Def 50/L-Unload 在论文 L999-L1007；installed 包含 Reloading/Active/Unloading（论文 L968-L973）；Thm 63 的明文在论文 L1309-L1316 要求 consumer episode 内 `ω` 固定、provider binding 保持；Algorithm 6 后的论文 L1691 明确说读取 committed view 而不是 store，正是为了让被 dependency 撤离触发 teardown 的组件仍能读该 dependency。
- 反例：
  1. C active，committed view `ω_C(k)=P`；P active。
  2. P 因 retire/target 变化执行 L-Leave，进入 Unloading；C 的 target 因此漂移，C 进入 Unloading。此时按设计稿自己的 M3，`target_C ≠ ω_C`。
  3. C 执行逆账本，第一条需要向 P 发 `release`。host 首先按 M3/`resolution_drift` 拒绝，因为 `ω_C` 已经不是 target；即使绕过这一层，P 也不是 Active，§6.2 的 provider Active 校验再次拒绝。
  4. C 的逆不能完成，C 永远 installed；因 `ω_C(k)=P`，Def 50 的 `relied(P)` 为真，P 永远不能 L-Unload。
  5. 双方永久停在 Unloading：这正是 Thm 66 要排除的 deadlock。
- 缺陷本质：设计稿把 Thm 64 对**激活中 iteration** 的 `target=ω` 前提错误扩展到 Active/teardown 期间的一切 invocation。Thm 63/Algorithm 6 的要点恰恰是 teardown 仍沿旧 committed view 访问；设计稿的 resolution-drift 拒绝使该保证无法兑现。若 release 是普通 invocation 的例外，必须定义「Unloading consumer 经 pinned view 调 Unloading provider 的 teardown-release」专用协议并证明安全；若不是例外，§6.4 定理直接为假。
- 额外问题：论文 Thm 63（论文 L1303-L1323）陈述的是绑定 `σ_n^t(k)` 在 consumer episode 内保持相同及 provider episode 的相对顺序；它没有讨论跨进程 socket、进程崩溃或 daemon 是否能处理新帧。把它扩展成「release 调用必达」必须另加进程活性与 wire 协议不变量。

### L2.【致命】§6.2 步骤 4 的原子性只覆盖 consumer 可见性，不能覆盖 acquisition 已发生但逆未记账的崩溃窗口

- 设计稿位置：L223-L229 称 receipt、acquire 逆账本 append、settle 在一个事务内，因此不存在「handle 给了 consumer 但逆没记上」；L237 称恢复时对每个未结算 acquisition 逆条目 inspect；L343-L348 是崩溃矩阵。
- v25 位置：v25 稿 L180 要求 provider/backend/文件外部 IO 前两连接全部 IDLE，即外部 invocation 不可能与 DB 事务真正同生共死；v25 稿 L254 的 inspect 只返回指定 reservation 的 `known/absent`；v25 稿 L260 规定 post-spawn 异常不得伪称未执行。
- 反例时间线：
  1. host 发出 invoke；provider 创建 reservation R 并返回 `{outcome, acquire:R}`。
  2. host 已收到或尚未读完该帧时崩溃，receipt+inverse 事务未提交。
  3. OS pipe 与 host 内存随崩溃消失；重启后 L-Facts 中没有 R 的逆条目，也不知道 R 的身份。
  4. v25 inspect 是「给定 reservation 查 known/absent」，不是枚举未知 reservation；设计稿没有任何 durable provider journal 或两阶段 acquire 可找回 R。
  5. R 泄漏，且这不是任何已知 unknown 债务，因为账本上根本没有条目。
- 结论：步骤 4 最多证明「consumer 看到 handle 与逆条目可见性原子」，不能证明 M1 所需的「effect 应用点产生逆」。分布式外部执行与 DB commit 之间没有单事务原子性；该声明与崩溃矩阵 §11.3 不自洽。

### L3.【致命】digest+version 相等不是 Lemma 35 意义下可接受的 ≃；论证方向用错

- 设计稿位置：M9 L82-L85 与 §5.2 L188-L190 把 `≃_k` 实例化为 `(descriptor_digest, contract_version)` 相等 + state_kind 相同，并断言「digest 相等的两个 record 对所有 operation test 不可区分」。
- 论文位置：Def 34/L717 定义 indistinguishability 为所有 operation test 的 definedness 与 outcomes 相同；Lemma 35/L719-L723 说 indistinguishability 是 operations respect 的 coarsest relation，任何 admissible equivalence 都必须 contained in indistinguishability。
- 反例：两个 session provider 有完全相同 descriptor/version，但内部计数器分别为 0 与 100。操作 `increment()` 的 outcome 一个返回 1，另一个返回 101。它们被 digest equivalence 识别为相等，却能被 Def 34 的 test 区分。
- 方向问题：设计稿的文字「≃ 不比操作能分辨的更细」方向大致对，但实例化时把条件用反了：必须证明「digest 相等 ⇒ 所有 test 不可区分」，而不是「operations 以 digest 版本化 ⇒ digest 相等者不可区分」。后者不成立。digest 是接口身份，不是行为等价。
- 后果：M9、Lemma 55 的 rule invariance、Recovery exactness 与 Confluence 的 ≃/≈ 结论都不能按该实例化成立。

### L4.【致命】Active 后的稳态 service invocation 没有进入论文十规则的步语义；「跨 fiber 可逆性只需要 acquisition 逆」不成立

- 设计稿位置：L16 把跨插件调用定义为 host 中介 effect；L138 称 operation「可选地」产生 acquisition handle，「跨 fiber 可逆性只需要 acquisition 这一类逆」；§6.2 L210-L230 描述 invocation 生命周期。
- 论文位置：Def 24/L561-L567 规定 key 的每个 operation 都返回 successor value、value 上的 inverse 和 outcome，并要求 respect ≃；Table 1（论文 L1127）和十规则只把 activation iteration 的 forward map 或 L-Unload accumulator 作为 `Ψ`，没有 Active 稳态 operation invocation 的规则步。
- 缺陷：设计稿把 v24/v25 的 claim/receipt effect、论文的 witnessed effect、以及 service operation 三者混为一谈。一次 invocation 若是只读操作，inverse 可以是 identity，但必须证明；若改变 provider 内部状态或外部世界，则必须有逆、补偿或明确归入 emission。不能说只有 acquisition 需要逆。
- 更根本的是：论文的 lifecycle metatheory并未自动覆盖 Active 后持续发生的 RPC。设计稿若要把它作为新步类型，必须扩展规则、Definition 60 independence、accumulator/ledger 与 Thm 61/63/66/73 的证明；不能只说「每一步都是 effect 事实」就继承五命题。

### L5.【高】把插件进程内存一律判定为 ≃ 不可观测，与 session service 的存在矛盾

- 设计稿位置：L18、L136、L174-L176、L331 反复说插件进程内存未 reify、进程退出即遗忘、在 ≃ 下不可观测。
- 论文位置：Def 32 后论文 L691 说 Σ 可承载所有跨组件共享状态；Def 33/L705-L713 只遗忘「没有任何 key 绑定」的状态；Def 34/L717 的观察者可通过 operation outcomes 区分值；论文 L799 明确不能 reify 为 coeffect 的共享位置在边界和定理之外。
- 反例：session service 的进程内存若影响后续 invocation outcome（游标位置、连接状态、文档版本），它虽然不是 DB 行，却能通过绑定在该 key 的 operations 被观察。它不是「无 key 绑定」的状态。
- 结论：只有在能证明进程内存不影响任何 operation outcome/emission 时，才可遗忘。否则必须 reify 到 coeffect/cell，或明确把相应操作划为边界外 emission/compensation 并具名削弱 Recovery/Confluence。设计稿现在两边都想要：既保留有状态 session service，又宣称其状态不可观测。

### L5A.【高】「插件物理上无法越界，confinement 因而不是检查而是结构」超出 v25 实际保证

- 设计稿位置：M8 L77-L80 与 §4.2 L164 称插件物理上无法触碰 DB 与 host 状态，越界写入「不是被拒绝而是无法表达」，因此 Def 48 confinement 是结构性实现。
- 论文位置：Def 48/L944-L954 约束的是 effect 对所有 Γ 中 fiber 表与 ambient state 的读写，不只是「没有 DB 凭据」；论文 L799 还提醒，凡系统不能 reify 为 coeffect 的共享位置都在边界和定理之外。
- v25 位置：v25 稿 L130/L283 确实剥离 provider key、PG*、DSN 且后端无 DB 配置入口；但 v25 稿 L15 把租户沙箱列为非目标，L281 明确说这是受信构建合同、不是沙箱，artifact digest 不覆盖所有可能动态执行字节。
- 缺陷：没有 DB 凭据最多结构性堵住直接 SQL 写口；它不能证明插件不能通过文件系统、网络、共享内存、被批准 cwd、其他进程或 host 输出侧信道影响那些已被系统当作组合状态的资源，也不能证明插件不读/写 ambient state。Def 48 是行为约束，不是「进程隔离 + 凭据剥离」的自动推论。
- 修正建议：把 M8 改成「DB/host 控制面直接篡改结构性不可表达；其余 confinement 依赖批准、协议闭集、资源边界与 gate 检查」。若要保持结构性宣称，必须引入真正 sandbox/capability OS 边界，而这正是 v25 的非目标。

### L6.【高】`release` 同时被说成 host 原生结构性定理与 provider 回调义务，内部矛盾

- 设计稿位置：§4.3 L166-L168 说 §4.1 五类逆「正逆皆 host 执行」「M1 不是义务而是定理」，并明确「四类扩为五类（加 `release`）」；§4.4 L170-L172 紧接着说 `release` 需要调用 provider 进程、witness 是 provider 合同义务；§6.3 L236 又写成「host 原生可验证形状 + provider 回调义务的组合」。
- v2/v25 位置：v2 稿 L393 的 `release_reservation` 后置检查是 DB 内额度/引用形状；v25 稿 L245-L255 的 release 是发给 backend 的 operation，其结果只是 `{released:true}`，并不能由 host 结构性证明真实资源已释放。
- 结论：host 可以验证 release receipt 的形状、幂等键和 inspect 结果，但不能把 provider 实际释放资源验证成定理。必须把 release 从「host 原生结构性逆」中移除，并明确 host/provider 各自可验证的子性质。

### L7.【高】进程 spawn/hello 本身是 acquisition，却被放进论文中 `Ψ=id` 的 L-Begin，逆账本模型缺第一层资源

- 设计稿位置：L266 把 L-Begin 实现为「spawn 进程 + hello」；L174-L176 说 fiber 逆账本穷尽后 host 终止进程。
- 论文位置：L-Begin/L-Iter/L-Finish 规则在论文 L1051-L1055；L-Begin 只是控制状态转换，Table 1（论文 L1127）给出的 `Ψ=id`。论文 §6.1 L1876 明确把 fork/start child process 作为 acquisition 例子：记录 install 在边界内，kill/terminate 是其逆。
- 缺陷：插件进程不是纯粹的边界外事实。它是 host 创建、可持续消耗资源、影响 invocation 可用性的子进程；按论文自己的例子应建模为 acquisition effect，并在逆账本中有 kill/reap 逆。设计稿现在把进程退出写成「最终逆」，却没有对应的 acquisition 条目、时间点、崩溃围栏或 witness。
- 修正方向：将 `spawn_process`/`hello` 明确建模为 activation 的第一条可逆 effect（或单独 resource acquisition），并把 pipe EOF、kill group、reap、daemon 不退出时的 unknown 债务纳入同一状态机。

### L7A.【高】Active provider 进程死亡不能按 L-Raise 收敛；崩溃矩阵引用了不存在的规则路径

- 设计稿位置：§11 L346 称 provider 进程在 invocation 中途死亡后，「provider fiber 的 episode 结局由 reconcile 按 L-Raise/L-Unload 路径收敛；其逆账本照跑」。
- 论文位置：L-Raise 规则在论文 L1081-L1085，前提形态是 fiber 处于 `Reloading` 且**当前激活 iteration** raise；论文 L1079 明说 raise 是 iteration 做的事，是退出 Reloading 的路径。论文十规则没有「Active fiber 的宿主进程死亡」这一 transition。
- 缺陷：Active provider crash 不是 activation iterator 的 raise；把它塞进 L-Raise 是范畴错误。若进程死亡被视为外部事实，还需要定义它如何使 target/live/episode 失效、未完成的 operations 如何分类、provider 的 accumulator 是否可运行、依赖它的 consumer 如何 teardown。更糟的是，若其逆账本含需要该进程执行的 release/自定义逆，L346 的「逆账本照跑」不成立。
- 修正建议：新增明确的 process-failure 检测与 lifecycle 扩展规则，区分 Reloading failure、Active process loss、Unloading process loss；不得直接引用论文 L-Raise。

### L8.【高】independence 三分类没有 discharge 论文 Definition 19/60；handle-scoped 的关键推断不受论文 allocator 例支持

- 设计稿位置：§8 L278-L290，尤其 L287 称「对不同 handle 的操作视为不同 key（独立性结构性成立）」。
- 论文位置：Definition 19/L471-L487 要求 transformation monoid 的正向与逆向全部交换且不扰动对方逆；Definition 39/L761-L767 还要求 outcome 不被扰动；allocator 例在 L775：只有当 handles 不被 key 的任何 operation 比较时，≃ 才可按 handle renaming 关联，allocation 才可能 commutative；若地址作为 outcome 被相等比较，则不是 commutative。Theorem 42/L787-L793 只覆盖共享 key 可交换的情形；L797-L799 说明非交换部分必须由 coeffect 外加顺序，且 commutative 是 provider 义务。
- 缺陷：
  1. 「不同 handle 当作不同 key」不是论文结论。论文没有允许运行时把动态 handle 升格为静态 key，也没有说这会避开 Definition 39 的 outcome/逆扰动条件。
  2. 服务端常有跨 handle 共享状态（文档版本、全局 ordering、allocator free-list），不同 handle 操作并不交换。设计稿 L406 自己也把 LSP 列为可能推翻该假设的实验。
  3. shared-mutable key 的「consumer 声明 coeffect 依赖」只排序 provider/consumer 生命周期，不排序两个平级 consumer 的并发 operation。论文 L797 的「across components a declared coeffect imposes it」是依赖方向上的激活/退役排序，不是通用并发互斥。
- 结论：三分类是可用的工程分类，但还没有数学证明义务分配。必须按 key contract 要求 provider 证明 commutativity/renaming independence；否则默认 shared-mutable，并由 host 定义明确的全序或互斥语义，不能只写「声明依赖」。

### L9.【高】deferred guard 的安全性有了，但 Progress 所必需的有界/公平/终止假设没有进入设计

- 设计稿位置：M4 L59-L60 说 guard 未释放则 deferred、不超时强杀；L266 只在 L-Begin 行顺带提「E1–E3 假设与 v2/DP6 相同」；§12 L365 却验收「guard 最终释放（无死锁）」。
- 论文位置：Thm 66/L1365-L1375 的前提与结论；v2 稿 L421-L425 把 E1–E3 显式列为外部假设，L583 强调这是条件定理。
- 缺陷：在多进程实现里，guard 释放不仅要求依赖图无环，还要求 consumer teardown 的逆执行有限终止、inverse executor 公平扫描、进程/wire 不永久阻塞、unknown 债务有收敛策略。设计稿均未列为 M-series 硬义务。尤其 L1 的 Active 校验反例已经给出永久互相等待；provider crash 后 release 失败也可能让 consumer 永远 installed。
- 结论：必须把 fairness/liveness/termination 单独列成数学义务（至少对应 v2 E1–E3，另加逆执行有限性），或在 Progress 命题中显式排除这些场景并降低验收宣称。

### L10.【高】waterfall forward/backward 协议不是「数学上精确的 next 栈语义」；论文也没有可引用的 waterfall 数学语义

- 设计稿位置：L304-L320 声称 daemon+host 可忠实实现，forward/backward「数学上这就是 next 栈的精确构造语义」，backward 逆为 `id` 因 waterfall 是 emission 链。
- 基准事实：论文只在 L775 把 event listener registration 作为 commutative key 的例子；全文没有定义 waterfall、next 栈或事件 dispatch 的形式语义。v2 稿 L443、L611 只是把 waterfall 标为收窄并说明丢失 listener 不调 next 的控制权。
- 逻辑缺口：
  1. `yield` 若已是 forward 响应，listener 进程必须在外部续延点保存调用帧/状态；协议没有 continuation token、调用并发隔离、帧过期、内存上限或崩溃语义。
  2. 同步 next 栈的异常会沿栈回传并触发 catch/finally；协议没有 backward error/throw 路径。
  3. listener 不 yield 也不 final、多次 yield/next、backward 中再次调用下游、dispatch 重入等情形未定义。
  4. backward 逆为 `id` 没有理由。只有穿出系统边界的 emission 才是 `id_Γ`（论文 L1872-L1878）；waterfall listener 的内部 effect 不自动是 emission。
- 结论：该协议最多是一个待验证的 refinement 设计。必须先用精确参考语义定义 next/throw/return/concurrency，再证明 forward/backward 状态机双模拟；当前不能声称「数学上精确」。

### L11.【高】realm 语义与全局 provision disjointness 冲突，capability record 也缺少 realm 维度

- 设计稿位置：L192-L194 声称 v1 实现同一 key 在不同 scope 绑定不同 provider；L263 的 O-Insert 仍要求「provision 两两不交」；capability record L124-L133 没有 realm 字段。
- 论文位置：论文 L841-L842 明确说形式演算不引入 realms；若携带 realms，应把 disjointness 放宽为「同一 realm 内 disjoint」。论文 L1411 提到实现携带 scoped resolution，但这不是已完成的形式化扩展。
- 缺陷：如果全局两两不交，同 key 不同 realm 的多 provider 根本无法注册；如果允许，则 Preservation、provider 唯一性、target/view、≺、cycle check 都必须改成 realm-aware。设计稿没有做这层改造。
- 修正方向：把 provision 身份明确为 `(realm,key)` 或把 realm 编码进 key；重写 O-Insert、unique constraint、committed view、relied 与 cycle relation。

### L12.【中】「host 永不检查 value 内部」与「host 强制执行 attenuation」不是必然矛盾，但边界未定义，现文本过宽

- 设计稿位置：M9 L85 称 host 永不检查 value 内部、invocation 信封外 value 字节透明；§5.4 L196-L198 称 host 强制执行路径白名单、只读降级等 attenuation。
- 论文位置：论文 L1896-L1898 的 interception 是 metadata 交给 provider，由 provider 在 dependency invoked 时检查；host 强制执行是设计稿的强化。
- 判断：若 attenuation 只读 invocation envelope 中的 op 名、声明过的参数路径和 metadata，二者可以兼容；但这意味着 host 必须理解 operation schema 与参数语义，并非完全透明。若 attenuation 要检查 value 内部状态，则直接矛盾。
- 修正建议：精确定义三层数据：capability record（host 可读）、invocation envelope/args（host 可按 contract 检查）、provider private value（host 不读）。同时定义 attenuation metadata 的机器可执行语义；否则「host 强制执行」不可验收。

### L13.【中】用 Def 51 的 Maybe continuation 为 one-shot service continuation 背书是范畴误用

- 设计稿位置：L230 称 one-shot 续传不违反数学规则，因为「论文的 iteration 本来就是界限分明的延续（Def 51 的 Maybe continuation）」。
- 论文位置：Def 51/L1019-L1047 的 `Maybe` continuation 是 effect iterator 的下一迭代，用于 activation/deactivation 的步边界与 LIFO accumulator；它不是任意 RPC response 的 resumption token。
- 结论：one-shot continuation 可以是合理工程机制，但需要自己的形式化。Def 51 不能自动背书跨进程 service call 的续传、重试、取消或崩溃语义。

### L14.【中】循环依赖的语义在「永不激活」与「admission 拒绝」之间摇摆

- 设计稿位置：M7 L74-L75 正确说循环依赖组件永不激活但 admission 必须报告；§15 L415 又写「admission 报告环并拒绝建议分解方向」，读起来像 install admission 直接拒绝。
- 论文位置：论文 L1920 说 dependency cycle 使组件 permanently inactive，并且 runtime 可以在加载时报告；没有要求拒绝加载。
- 修正建议：明确区分「允许安装、报告、永不激活」与「拒绝安装」。若选择后者，这是更强实现策略，必须具名并说明不影响定理适用范围。

### L15.【中】版本化 satisfaction 改了形式模型，却没有重证 target/view 相关定理

- 设计稿位置：L184-L186 把 satisfaction 从论文的 `k∈dom(σ)` 加强为 `k∈dom(σ) ∧ version(σ(k))∈declared_versions`。
- 论文位置：target view 定义在论文 L902-L916；§6.6 L1936-L1944 明确版本/结构链接仍是 open problem。
- 缺陷：这不是不能做的扩展，但它改变了 dependency satisfaction 与 target view 的定义。若要复用 Thm 59/63/64/66/73，必须证明版本谓词在 episode 内的稳定性、version 变化如何触发 target 变化、provider 替换如何命名。
- 修正建议：把 version 编码进 key/realm/provider identity，或新增一节形式化 versioned target 并重证受影响命题。

---

## 4. 遗漏清单

1. **effect iterator 的 `Maybe` continuation 在跨进程下没有 representation。**设计稿只说 initialize handshake/setup 帧是迭代（L266-L268），但没有说明 continuation 是否为数据、如何随 receipt 持久化、崩溃后如何恢复、是否可依赖 outcome 分支。论文 Def 51/L1019-L1047 的 continuation 是递归 iterator 本身；多语言进程不能序列化闭包时，这正是与 inverse 同等级别的难题。
2. **Active 稳态 operation invocation 不是论文十规则的步。**需要新增形式步类型、账本归属、与 activation iterator/independence 的关系，而不是把它只当 v24 effect receipt。
3. **provider 处于 Unloading 时能否接受 release/逆回调没有协议。**Thm 63 只保证原 binding 值在 consumer teardown 期间保持（论文 L1315-L1323）；它不自动给出跨进程 socket 可写、进程未死、daemon event loop 可服务的保证。
4. **provider 崩溃时插件回调逆的收敛缺失。**设计稿 L346 说 provider 死后其逆账本照跑，因为 host 原生逆不依赖进程；但 release/自定义回调逆恰恰依赖进程。unknown 逆债务如何影响 Recovery exactness、guard、episode close 与 Progress 没有规则。
5. **进程 spawn/hello/EOF/kill/reap 没有作为 acquisition 资源生命周期建模。**包括 hello 失败、daemon 不退出、后代持 pipe、host crash 后 process group 对账。
6. **动态 acquisition identity 与崩溃后枚举机制缺失。**若 handle 由 provider 返回，host 崩溃即可能永远不知道它存在；若由 host 预生成，协议必须写明 provider 如何使用与幂等提交。
7. **waterfall 续延协议细节缺失。**continuation token、并发调用隔离、异常回传、多次/零次 next、backward 中再调用下游、内存上限、listener 卸载时未完成帧、unknown 后不重放等都没有定义。
8. **fairness/liveness 义务没有成为 M-series 硬约束。**至少要有 v2 式 E1–E3，外加 inverse executor 有限推进、deferred 重扫、wire timeout/unknown 后的 episode 收敛规则。
9. **realm-aware provision uniqueness 与 committed view schema 缺失。**capability record 无 realm，O-Insert 仍全局 disjoint，二者不能同时成立。
10. **per-key independence 证明合同缺失。**`mutability` 字段只是声明；没有 provider evidence、负例、renaming equivalence 的精确条件、shared-mutable 的全序/互斥实现。
11. **interception metadata 的可执行语义缺失。**host 若要强制路径白名单/只读降级，必须有标准化 op 分类和参数路径语言，否则无法验证也不可在多语言间一致。
12. **稳态 operation 的逆分类缺失。**至少需要 `read_only`（identity inverse）、`internal_reversible`（provider 逆义务）、`acquisition`（release）、`emission`（idΓ/补偿）四类，并要求 contract 声明。

---

## 5. 修改建议汇总（可执行）

1. **先修事实层。**删除或改写 F1–F9：尤其承认 v2 已有 L-Finish totality；把 host-mediated invocation 标为超出 v25 service-proxy 非目标的新裁决；不再称动态 acquisition 是 v25 resource 的直接复用。
2. **新增「稳态 invocation 微积分」一节。**定义 Active fiber 的 operation invocation 是哪类 step、谁拥有该 effect、何时写入逆、如何参与 pairwise independence、是否改变 `σ_n`/ambient state、崩溃后如何进入 episode 语义。没有这一层，不得引用 Thm 61/63/66/73 证明 service invocation。
3. **重写 §6.4 release ordering。**首先撤销 M3 对 Active/teardown invocation 的 `target=ω` 拒绝：Thm 64 的该前提只适用激活 iteration，teardown 必须沿 committed view 访问。然后显式引入定理前提：无 provider/host crash、process-liveness invariant、C 在逆账本完成前保持 installed、release 使用 pinned `(fiber,episode)`、Unloading provider 接受 teardown-release。给出与 §6.2 Active 校验一致的例外协议；再证明无 deadlock。崩溃场景另列 unknown/compensation 定理，不与无故障定理混写。
4. **重做 acquisition 协议。**推荐 host 在 dispatch 前生成 `reservation_id` 并 durable 写 pending acquire intent；provider prepare/acquire 必须幂等接受该 id 并 durable 记录；outcome 丢失后 host 可按 id inspect/reconcile。若做不到，至少把「response 已出但 inverse 未记账」列为显式泄漏窗口，不得声称 M1 原子性成立。
5. **重做 ≃。**digest/version 只能表示接口身份或兼容性，不是 value observational equivalence。为每类 key 定义：`stateless` 可尝试证明 digest 决定行为；`cell` 的等价必须包含 reified cell state；`session` 若依赖私有状态，要么把行为状态纳入 key 的抽象值，要么承认更弱/更粗的 equivalence 并重证 commutation。
6. **修正进程状态边界。**不要一概宣称插件内存不可观测。按「是否影响任何 key operation outcome/emission」分类；影响者必须 reify 或具名置于边界外，并降低 Recovery/Confluence 宣称。
7. **把 spawn/hello 纳入逆账本并新增 process-failure 规则。**新增 `acquire_process` 条目及 `kill_reap/close_pipe` 逆，明确它在 activation iterator 中的位置、hello 失败的 L-Raise 路径、daemon EOF 义务与崩溃对账；Active/Unloading 进程丢失必须有独立 lifecycle 扩展，不能套用只适用于 Reloading iteration 的论文 L-Raise。
8. **修正 confinement 与逆分类。**confinement 只声称 DB/host 控制面直接篡改不可表达；其余依赖批准、协议闭集、资源边界和 gate，若要结构性保证必须另立 sandbox 裁决。把 host-native inverse 限定在纯 DB 事实逆；`release` 与插件自定义逆全部归为 provider obligation + host shape verification。所有 invocation operation 标注 read-only/internal-reversible/acquisition/emission，禁止默认无逆。
9. **收紧 independence。**handle-scoped 只在 contract 证明「无跨 handle shared state、handle 不被 operation equality 比较、等价可按 renaming」时允许；否则降为 shared-mutable。shared-mutable 必须由 host 实现明确 serialization/mutual exclusion，不能靠 consumer 声明同一个 coeffect 自动获得。
10. **把 waterfall 降级为未验证实验协议。**先写参考状态机（同步 next/throw/return）与跨进程状态机，再证双模拟；补齐异常、零次/多次 next、并发、continuation 内存、崩溃与 unload 规则。删除「数学上精确」与「backward 逆必为 id」的未证明断言。
11. **做 realm-aware 形式化。**决定 `(realm,key)` 是否进入 key identity；同步修改 O-Insert disjointness、provider uniqueness、committed view、relied、≺/cycle、capability record 与 pin schema。
12. **把 fairness/liveness 加入 M-series。**至少列：host 公平扫描、已 claim effect 有限结算、reconcile/inverse 阶段有限推进、wire/deadline 后有限收敛、deferred guard 会被重扫。无法保证的场景必须从 Progress 验收陈述中排除。
13. **明确 host 透明性边界。**capability record/envelope/args/provider-private-value 分层；interception 只允许读取 contract 标注的 envelope 字段。若 attenuation 需要理解业务 payload，定义机器可执行 metadata 语言，否则改成 provider enforcement。
14. **重审版本化 satisfaction。**给出 versioned target 的形式定义，证明 episode 内 committed view 固定不受 version metadata 漂移影响；或把 version 编码进 key/provider identity 后直接复用原模型。
15. **修订验收矩阵。**在现有五命题 gate 前增加前提 gate：≃ admissibility、independence evidence、process-liveness、acquisition reconciliation、fairness。没有这些前提，五命题 gate 的正例不能证明论文意义下的时空组合性。
