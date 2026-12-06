# 多语言插件间 Cordis 系统 r2：库内 WASM 执行层与修订的组合演算

日期：2026-12-02（2026-12-03 按论文启发分析 + Oracle 裁决吸收修订：§5.3 第 5 条、§10.3、§11.1 限定、§13 故障矩阵与红线、§19 第 9–13 条）。版本：intercordis-design-r2。状态：**设计稿，未实施，未运行任何 gate**。
 lineage：本文是 `cordis-multilang-interplugin-2026-12-02.md`（下称 r1）的修订版，修订依据是审查报告 `docs/reviews/cordis-multilang-interplugin-review-2026-12-02.md`（下称「审查」）的 9 条事实错误、15 条逻辑缺陷与 15 条修改建议，以及 R1 方向的三份执行层调查（pgwasm 源码解剖、WASM Component Model 生态、PG 库内执行机制约束）。r1 保留为被审查的历史工件，本文自成完整体系。
论文权威：[arXiv:2608.25512v1](https://arxiv.org/abs/2608.25512)（2026-08-26 提交，当前唯一版本）。`docs/paper/A_Programming_Paradigm_for_Spatiotemporal_Composability_2114250287861366784.md` 是本地转换快照，仅作检索参考；其「十规则 / Definition 50 / Theorem 66」等编号与 arXiv v1 不一致，本文引用一律以 arXiv v1 的「九规则 / Definition 54 / Theorem 73」为准。

---

## 0. 摘要

r2 相对 r1 的根本变化是**执行层架构**：fiber 的身体从「只能是外部进程」改为两种可插拔形态，默认形态是 **PostgreSQL 库内 WASM 组件**。

```
fiber body = wasm      纯计算组件，每步/每 attempt 新鲜实例，库内执行，事务内组合   ← 默认/目标
           | process   IO 必需的例外（LSP daemon、终端、网络出口）      ← 例外
```

这一变化不是实现细节的替换；在 zero-import、或已通过 P1 gate 的受控 `invoke/query` 库内纯计算路径内，它**结构性消解**了审查四条致命缺陷中三条的 wasm 部分，但不替代 process body/外部 IO 的独立协议：

| 审查缺陷 | r1 中的根因 | r2 的消解 |
|---|---|---|
| L2 acquisition 原子性窗口 | provider 在进程外，外部执行与 DB commit 无共同原子性 | zero-import/已验受控 invoke/query 的 wasm-wasm 组合调用在**同一 PG 事务**内完成：成功 effect/逆/receipt 随外层事务共生死，子 attempt 失败有显式局部回滚与诊断 receipt；窗口只残留在 process body/外部 IO 路径，且由 §7 的 execution/attempt/idempotency/fencing/unknown 协议收敛 |
| L5 进程内存可观测性矛盾 | 插件进程内存可影响 outcome 却未 reify | wasm body 每步、每 attempt 新鲜实例，**跨步/跨 attempt guest 内存不存在**（SpacetimeDB 同款纪律），状态不 reify 就不可表达 |
| L7 spawn 未建模为 acquisition | 进程 spawn 游离在逆账本外 | wasm body 无常驻进程——episode 本身是 activation 的第一条 acquisition；process body 的 spawn 显式建模（§4.2/§9.3） |
| L1 release 死锁 | M3 的 `target=ω` 误用于 teardown | §6.3 teardown-release 协议（数学修正，与执行层无关） |

审查 L4（稳态 invocation 不在论文九规则内）的回应是本文最大的理论增量：**§6 稳态调用演算**——显式声明的扩展公理层，不再假装五命题自动遗传。

执行层可行性结论先行（细节 §15）：pgwasm 0.1.0 证明 Wasmtime 嵌入 PG 有可行性线索，但其池化 Store/Instance、能力实施、AOT 校验与线程/engine/pool 生命周期模型不能继承；1.0 必须以新扩展边界重建。PG 库内嵌 wasmtime 的最大风险是 siglongjmp 穿透运行时栈帧，纪律是「host import 内层子事务 + 错误转值，绝不让 PG 错误穿过 WASM 栈」；P0 WASI 与 host import 全部关闭，P1 才开放通用受控 `invoke/query` 通道；WASI 0.2 pinned 是阶段性 ABI 收缩决策（WASI 0.3 已发布，升级须另做兼容矩阵），语言成熟度按固定版本逐项验证；**本系统是受信插件体系（v25 批准制），不做多租户对抗沙箱**。

---

## 1. r1 → r2 修订对照

| 审查条目 | 处置 | 位置 |
|---|---|---|
| F1 v2 已有 L-Finish totality | 事实修正：v2 已有 DB 行形态校验，本稿沿用并重述为 capability 形态 | M10 |
| F2 service proxy 非目标狭义解读 | host-mediated invocation 列为**超出 v25 冻结范围的新架构裁决**，待 owner 批准 | §18 Q1 |
| F3 acquisition ≠ v25 resource | 不再声称直接复用；§7 定义新 ABI（id 预生成 + durable intent） | §7 |
| F4 v2 用过 Thm 63 pin 可读性 | 修正表述：arXiv v1 中相应保证是 Theorem 70（Ordering），并以 Lemma 59(2) 支撑 episode 内 committed view 固定 | §6.3 |
| F5 事件 refinement 的前提 | 引用保留前提 | §11 |
| F6/F7/F8/F9 其余事实 | 已修正 | 各处 |
| L1 release 死锁 | §6.3 teardown-release 协议 | §6.3 |
| L2 acquisition 原子性 | wasm 路径结构性消解；process 路径 §7 协议收敛 | §6.2/§7 |
| L3 digest 非 ≃ | ≃ 按 state_kind 分层定义，digest 只是接口身份 | §8.2 |
| L4 稳态调用无形式地位 | §6 扩展演算，显式公理，诚实划界 | §6 |
| L5/L5A 内存可观测性/confinement | wasm 结构性消解；process 路径降级为纪律性声明 | §4/§5 |
| L6 release 逆分类矛盾 | release 一律为 provider 义务 + host 形状验证 | §5.3 |
| L7/L7A spawn acquisition/进程死亡规则 | §9.3 daemon body-loss 生命周期扩展；one-shot 适用 v25-core 三态 | §9 |
| L8 independence 三分类无证明义务分配 | contract 证据义务 + 默认 shared-mutable 兜底 | §10 |
| L9 fairness 未入 M 系列 | M13/M14 | §2 |
| L10 waterfall「数学上精确」 | 降级为未验证实验协议，删除精确性断言 | §11.2 |
| L11 realm 与 disjointness 冲突 | realm 编码进 key 命名空间，保持全局不交 | §8.4 |
| L12 host 透明性边界 | 三层数据分层 | §8.5 |
| L13 Maybe continuation 误用 | 删除背书；one-shot continuation 自身建模 | §6.5 |
| L14 循环依赖语义摇摆 | 允许安装+报告+永不激活，不拒绝安装 | M7 |
| L15 版本化 satisfaction 改模型未重证 | version 编码进 key 身份，satisfaction 形式不变 | §8.3 |

---

## 2. 数学义务清单（r2 修订版）

r1 的 M1–M12 经审查修订如下，新增 M13/M14。**论文义务与系统义务的归属逐条标明，不再混淆。**

- **M1 witnessed inverse**：每个 effect 在应用点产出逆描述符，与 effect 写入同一事务。PG 事务只结构性保证**effect 与逆描述符的记录原子性**；它不自动证明解释后的逆满足论文 Definition 8 的 witness 方程或 Definition 33/37 的观测等价形式。host 原生逆可用模型检查或属性测试升级为结构性证据，provider 回调逆始终是合同义务（论文 §5.1.1 同款分配）。
- **M2 LIFO accumulator**：逆账本 `(fiber, episode, seq)` 单调，执行按 seq DESC。
- **M3 episode 内 ω 固定**：pin 冻结 `(provider_fiber, provider_episode, contract_digest)`。**`target=ω` 相等前提出现在 L-Iter/L-Finish；resolution coherence 由 Theorem 71 表述**。L-Leave 以 `target≠ω` 进入卸载，L-Unload 不再比较 target；因此 teardown 已开始后的 invocation 沿 pin 解析，不做 target 相等校验（审查 L1 的修正）。
- **M4 withdrawal guard**：provider 的逆执行以 `¬relied`（Definition 54）为前提；deferred 不超时强杀。teardown-release 在 guard 下的存活保证见 §6.3。
- **M5 inertia**：已发射的步必然落地；cancel 不撤回在飞调用。
- **M6 有界迭代/有限名**：activation 步数上限（默认 32）进 contract；compose_depth 上限（默认 8）；子 fiber 数上限。超限拒绝激活（fail-closed）。
- **M7 ≺ 无环**：循环依赖的组件**允许安装、admission 报告、永不激活**（论文 §6.5 原义，不拒绝安装）。
- **M8 confinement**：分级声明——wasm body：结构性（P0 无 WASI、无 host import；P1 唯一增量是通用受控 `invoke/query` 句柄；fuel/memory/字节/深度硬上限）；process body：DB/host 控制面直接篡改结构性不可表达（凭据剥离），其余依赖批准制 + 协议闭集 + gate，**不声称全面结构性**（审查 L5A 修正）。
- **M9 ≃ 纪律**：规则前提只读 key/pin/digest/presence，不读值内部；≃ 实例化按 state_kind 分层（§8.2），digest 只是接口身份不是行为等价（审查 L3 修正）。
- **M10 totality on provision**：L-Finish 核验 `dom(σ_n)=p_n`（v2 稿已有 DB 行形态，本稿重述为 capability 形态，非新增）。
- **M11 registration primitive**：spawn_child 的逆是 retire_child。
- **M12 boundary discipline**：emission 不进逆账本，走 v24/v25 effect 的 claim/unknown 纪律。wasm body **无 emission 能力**（无网络/文件），emission 全部经 process body 或 v24 工具通道。
- **M13 fairness（新，系统义务）**：host 公平扫描 lifecycle 候选；已 claim 的 effect 有限结算；deferred guard 必被重扫；inverse 执行有限推进。对应 v2 稿 E1–E3 并加逆执行有限性（审查 L9）。
- **M14 wire/step 收敛（新，系统义务）**：每步有 deadline（fuel+epoch 或明确降级语义的 wall-clock）；步超时/失败按 §9.4 收敛；daemon process body 死亡按 §9.3 的 body-loss 收敛，one-shot process step 按 v25-core 三态收敛，不允许永久悬挂。

---

## 3. 语境 Γ 的三层 realization（r2）

| 层 | 承载 | 内容 | 崩溃语义 |
|---|---|---|---|
| L-Facts | PostgreSQL | fiber registry（d/p/π/τ/θ/body 类型）、σ 绑定、committed view、逆账本、pin、effect/receipt、组合调用 lineage | 持久权威 |
| L-Exec | PG backend 进程内 wasmtime engine（每 backend lazy init） | 步执行中的瞬时 store/instance；**不持有跨步状态** | 随事务生死，无独立恢复问题 |
| L-Process | 外部进程（process body 专用） | LSP/终端/网络类 capability 的活体（daemon）或单步进程（one-shot） | 易失；daemon 按 §9.3，one-shot 按 v25-core 三态 |

与 r1 的关键差异：**L-Host 层消失了**。wasm 路径下不再需要「host 运行时进程持有 fiber 活体」——步在 PG backend 内执行，调用方（control pump 或嵌套调用者）的事务就是执行帧。host/control pump 仍在，但它只是 lifecycle 的驱动者和唯一写口的执行者，不再是被组合状态寄生的层。

## 4. fiber body 抽象

### 4.1 wasm body：纯步函数组件

组件合同（WIT world `pgagent:fiber/fiber@0.1.0` 形状）：

```wit
interface step {
  // 每步调用：输入为步类型与参数（序列化 envelope），输出为 outcome
  step: func(input: list<u8>) -> result<list<u8>, string>;
}
world fiber {
  export step;
  // P1 受控增量（不属于 P0 zero-import 面）：
  // invoke(capability-handle, op, payload: bytes) -> result<bytes, typed-error>
  // query(query-handle, params: bytes) -> result<bytes, typed-error>
  // 两者都是通用 bytes-in/bytes-out 通道；Cordis 语义只在 pg_cordis 回调层解释。
}
```

承重纪律（全部结构性，非约定）：

1. **每步/每 attempt 新鲜实例**：实例化即用即弃；同一 `execution_id` 的不同 `attempt` 也不得复用可变 Store/Instance。跨步、跨 attempt guest 内存不存在——状态不 reify 进 cell/σ 就在下一步不存在。这是审查 L5 在库内纯计算路径的结构性消解，与 SpacetimeDB「跨调用内存是 undefined behavior」同纪律，但我们更强：**不是 UB，是根本不存在**。实例化微秒级数字只是性能假设，须由独立性能 gate 复测，不进入正确性论证。
2. **WASI 全关**：P0 无文件/网络/环境/时钟/随机数，也无 host import；组件的世界只有输入参数和 outcome。P1 的唯一增量是已通过权限/重入/预算 gate 的通用受控 `invoke/query`。确定性默认成立（加 NaN 规范化配置后 bit 级可重现——审计/replay 的免费午餐；使用 query 时必须带 query-log 证据）。
3. **资源硬上限**：fuel（CPU 确定性计量）+ epoch deadline（前提是其推进机制通过 PG 生命周期 spike）+ ResourceLimiter 内存上限只是必要三件套；端到端预算还必须覆盖输入/输出字节、host SQL 时间/行/字节、编译、实例化、序列化和进程总量。初始内存也计入实例化上限（pgwasm 的「instantiate 后才限」教训）。
4. **错误边界**：组件 trap/panic → host 转为普通错误值，绝不允许 PG `siglongjmp` 穿过 WASM 栈帧（§15.2 纪律）。
5. **无 emission**：网络/文件类副作用物理不可表达。需要外部 IO 的能力用 process body 或 v24 工具通道。

### 4.2 process body：IO 必需的例外形态

process body 的 wire 纪律当前依赖 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md) 的 `v25-process-invoke-v1`（EGM 修订候选稿）：one-shot line-json invoke 是 base profile，daemon 只是待独立验收的 extension；process body 定位为**例外**，只有必须持长连接/外部资源/非确定性 IO 的 fiber 才用。其 confinement、内存可观测性、崩溃语义全部按降级声明（M8），且：

- daemon process body 的 spawn 是 activation 的第一条 acquisition，逆为 `kill_reap`（审查 L7 修正）；one-shot base profile 每步是独立 attempt，没有可跨 step spawn/kill 的常驻 body；
- process body  fiber 的私有内存若影响 outcome，contract 必须声明哪些状态已 reify；未 reify 部分按边界外处理并具名削弱 Recovery/Confluence 宣称；
- 适用清单制：LSP、终端多路复用、浏览器/设备桥、网络出口代理。**纯计算一律不许用 process body**（catalog 审批时强制）。

### 4.3 组合面对两种 body 不变

fiber registry、pin、逆账本、生命周期九规则、invocation 协议对两种 body **语义同一**。差异只在步的传输方式：wasm = 库内 UDF 调用；process = wire 帧。这是 r2 的核心架构承诺——执行层可演进（未来 pgwasm 式引擎成熟后迁移），组合面不动。

## 5. Effect 系统：host ABI 与逆账本

### 5.1 host ABI（wasm 路径的 mediation）

r1 的「wire 上的 operation 请求」在 wasm 路径下**不**展开为一组引擎级 WIT import；否则 fiber、cell、pin、listener 等策略概念会渗漏进 pgwasm 机制层。P0 的 world 只有 `step`。P1 允许两个通用受控通道：

```
invoke(capability_handle, op, payload: bytes) -> result<bytes, typed_error>
query(query_handle, params: bytes) -> result<bytes, typed_error>
```

`capability_handle`/`query_handle` 是 host 签发的不透明句柄；pgwasm 只传输句柄和 bytes，不解释 fiber、target、episode 或 SQL 语义。Cordis 的逻辑操作——`provide`、`unprovide`、`cell_get/put`、`register_listener`、`spawn_child`、稳态 `invoke`、`acquire`、`release`——由 pg_cordis 在回调层映射到这些通道：需要同步返回值的操作走 `invoke`；预注册只读扫描走 `query`；不需同步结果、且可延迟到步末裁决的意图也可由 outcome 携带。确切操作编码属于组合面 ABI 版本，不属于引擎 world。

每次 `invoke` 的执行语义：host 校验（句柄、confinement 边界、pin 有效性、深度/预算）→ 在**当前事务**内写 effect 事实 + 逆描述符 + 执行 → 返回规范化结果。effect 的产生权始终在 host/pg_cordis；fiber 不能直接写库或发 emission。全部权威事实在同一个 PG 事务里提交或回滚——这只保证**记录原子性**，不自动证明逆语义的 witness 条件（见 §5.3）。

### 5.2 嵌套调用的执行模型

`invoke/acquire` 对 wasm-body provider 的目标模型是：pg_cordis 回调在同一事务内调用 pgwasm `execute_step`，以**新的 execution/attempt 与 fresh Store/Instance**同步执行 provider 步。物理上是 guest→host callback→guest 的重入路径；它不是 P0 能力，只有在 pgwasm 的嵌套重入、错误边界、预算继承和 backend 存活矩阵全部通过后才允许开放。若该矩阵失败，组合面必须降级为 process executor 或步级编排，不得把库内嵌套当作既成事实。

组合链共享同一个 PG 事务，但失败语义必须精确：

- 每个子步在自己的内部错误边界中执行；子步 trap/业务错误时，**该子 attempt 的局部 effect 回滚**，typed error 返回父步。父步可按合同传播错误，也可显式处理；因此不能声称「任何节点失败必然整树回滚」。
- 父步最终失败或外层事务 abort 时，整棵已提交逻辑树随之回滚；父步成功提交时，只有成功子步的 effect/逆条目与失败 attempt 的诊断 receipt 保留。
- 子 attempt 的 receipt/审计记录在其错误边界之外、外层事务内写入；否则失败子步的 receipt 会随子事务回滚而消失。
- `QUERY_CANCELED`、statement timeout、FATAL 或外层 PG ERROR 不是可由 guest 吞噬的普通业务错误；清理后必须在引擎最外层重抛或使事务失败（pgwasm §4 F5）。
- compose_depth 上限防环防爆；嵌套深度内 fuel、host SQL、字节和时间预算累进扣减（子调用吃父预算）。
- 两种恢复机制的分工：事务/子事务回滚管执行期失败；逆账本管提交后的生命周期退役。互补，不重叠，不矛盾。

对 process-body provider：走 wire 派发 + claim/settle（r1 路径），跨边界窗口由 §7 协议收敛。

### 5.3 逆的分类（审查 L6 修正）

同事务写入 effect 与逆描述符只保证**两者同时存在或同时不存在**；witness 是否正确取决于描述符语言与解释器。r2 因此把逆语义分成四类可检查义务：

1. **描述符语言**：每类逆描述符必须有版本化 schema、canonical encoding 与 digest；未知版本/未知 opcode 拒绝执行。
2. **解释函数**：`interp(descriptor, current_state, evidence) -> new_state | inverse_error` 必须是显式、可测试的 host 或 provider 实现；解释器版本进入 receipt。
3. **观测域**：每条逆声明自己恢复的是哪些 DB 行、capability、reservation 或外部资源；观测域外差异不得计入 Recovery exactness。
4. **解释失败状态**：inverse_error 不是静默失败；host 原生逆失败使 episode 进入显式 `inverse_failed` 并阻塞后续 teardown 完成，provider/外部逆失败进入 compensation/unknown 台账。
5. **所有权与身份校验（2026-12-03 吸收修订，Oracle 裁决承重项）**：逆描述符除观测域声明外，必须携带原 effect 的身份（effect 行 id/seq）与所有权约束；`interp` 执行前必须校验目标行/cell/reservation 仍归属该 effect 的观测域、且未被更新 episode 或第三方覆盖。典型反例：旧 episode 把值 A→B，新 episode 又改到 C，退役旧 episode 时逆若无条件写回 A，就直接损毁新版本效果——PG 事务回滚帮不了已提交效果的退役，这是数据库化系统特有的裂缝。校验失败的逆不得执行，按第 4 条进入 `inverse_failed`/compensation 路径。independence 已 discharge 的 key 上交换性本身保证逆只撤回自己的贡献（此时校验应恒真，仅作纵深防御）；未 discharge 的 shared-mutable key 上该校验是最后一道防线，不是逆语义正确性的替代品。

| 类 | 例子 | witness 地位 |
|---|---|---|
| host 原生 | unprovide/remove_listener/cell_restore/retire_child | **可结构性验证**：正反皆 host 在事务内对 DB 事实的操作，但仍需模型检查/属性测试证明 `interp(r)(δ) ≃ γ`；不是事务自动赠送的定理 |
| provider 义务 | release、组件自定义逆 | 合同义务 + host 验证形状（幂等、receipt、inspect 对账）——**不得**计入结构性类 |
| episode 关闭 | wasm: 无操作（无活体）；process: kill_reap | wasm 的「无活体可清」是结构事实；process 的 kill/reap 是纪律性/可对账义务 |

---

## 6. 稳态调用演算（新增形式层，回应审查 L4）

### 6.1 诚实的理论划界

论文九规则与五命题覆盖 **activation/teardown**；Active 后的稳态 invocation 不是论文的步。本节是**显式扩展公理层**——我们不声称它从论文导出，声称的是：扩展公理与论文模型的一致性论证（sketch），加上每条公理的可证伪 gate。

### 6.2 扩展公理

**A1 步归属**：一次稳态 invocation 是**调用方 fiber** effect 序列中的一个步，记 `(fiber_c, episode_c, seq)`。逆条目（若有）归属调用方账本。
**A2 操作分类**：contract 对每个 op 声明四类之一：`read_only`（逆 = id，contract 义务）、`internal_reversible`（provider 供逆）、`acquisition`（产 reservation，逆 = release）、`emission`（id_Γ，禁于 wasm body）。未声明分类的 op 不可注册。
**A3 嵌套原子性**（wasm 路径）：组合调用树共享调用方事务；每个子 attempt 是独立错误边界，失败只回滚该 attempt 的局部 effect，typed error 可由父步处理或传播。外层事务 abort 时整树无残留；外层提交时，只有成功步的 effect/逆与失败 attempt 的诊断 receipt 落账。取消/FATAL/外层 PG ERROR 不得被父步吞噬。
**A4 不变式保持**：稳态步不得修改 fiber registry 控制字段（θ/τ/π/ω）——这些是 lifecycle 规则的专属写域。稳态步只写 σ 值/cell/reservation。
**A5 独立性的 discharge**：稳态并发步的 pairwise independence 按 §10 的 key 分类纪律 discharge；不能 discharge 的由 host 串行化（§10.2）。

**一致性 sketch**：A4 保证稳态步不干扰九规则的前提求值（它们只读写 σ，不动控制面）；A1/A2 使逆账本在稳态仍满足 soundness invariant（每个逆与其 effect 同事务诞生）；A3 使失败语义落在显式 attempt 边界内：子 attempt 失败只回滚其局部 effect，外层 abort 才回滚整树；最终提交态只包含成功步的事实，从而与论文的 episode 语义对齐。Preservation/Recovery 在扩展后的论证义务：证明九规则的 preservation 论证不依赖「步只来自激活迭代」——审查指出这一点必须在 gate 中以不变量断言形式验证，而非纸面相信。

### 6.3 teardown-release 协议（审查 L1 修正）

问题回顾：consumer teardown 时 target 已漂移、provider 可能已 Unloading，r1 的两层校验会把 release 拒死，互相死锁。

r2 协议：

1. **teardown invocation 沿 pin 解析，不校验 target**（M3 已修正：`target=ω` 相等校验只管激活迭代）。这对应论文 §4.2 的 L-Leave/L-Unload 顺序与 Algorithm 5 的 component lifecycle：committed view 在逆回放期间保留，直到 L-Unload 最后才丢弃。**Algorithm 6 是 proxy-mediated context access，不能作为本条款依据。**
2. contract 标记 `teardown_safe` 的 op（release 类默认是）；**Unloading 状态的 provider 必须继续服务 teardown_safe op 直到其 episode 关闭**——这是 provider 合同义务，由 guard 保证时机：consumer 未 teardown 完，provider 的 `relied` 为真，其 episode 不可能关闭，故其 body（wasm 可随时实例化 / process 未 kill）仍在。对 wasm body 这甚至是结构性的：provider 根本没有「进程死了」的状态，只要 episode 开着就能实例化执行。
3. 顺序证明（修订版）：C teardown 执行 release → P 处于 Active/Unloading（guard）→ P 的 episode 开着 → wasm 路径实例化执行 / process 路径进程未杀（kill_reap 在逆账本末尾，而逆账本执行被 guard deferred）→ release 可达。崩溃场景不在此定理内，按 §7 的 unknown/compensation 与 §9.4 的步失败分类收敛，与无故障定理分写（审查要求）。
4. 死锁排除：release 不再被 resolution_drift/Active-only 拒绝，guard 链随 consumer teardown 完成而解除，无循环等待（M7 无环 + M13 公平性兜底）。
5. **失联依赖者的隔离出口**：以上只排除无故障/可推进场景下的循环等待，不承诺一个停摆 consumer 会自觉完成 teardown。consumer 的 pump lease 过期、process body 死亡或 teardown 超出租约后，host 可执行显式 `isolate_dependency` 管理迁移：记录 `broken_dependency`、冻结该 pin 的后续访问、把未完成的 provider 回调逆降级为 compensation/unknown 台账，并从 `relied` 的活跃等待集合中移除该依赖。该迁移是带审计的故障隔离语义，不是无故障定理的一部分；执行前不得假装 teardown 已精确完成。

### 6.4 invocation admission 规则（统一表）

| 调用方状态 | provider 状态 | op 类 | 裁决 |
|---|---|---|---|
| Active/Reloading | Active | 任意已声明 | 放行（pin 校验 digest/epoch） |
| Active/Reloading | Unloading | 非 teardown_safe | 拒绝 `provider_retiring`（退役开始后不接受新的普通稳态调用） |
| Active/Reloading | Unloading | teardown_safe | 仅当属于在飞 pin 的收尾路径时放行；不得借此开启新 acquisition |
| Unloading（teardown） | Active/Unloading | teardown_safe | 放行（pin 解析，不查 target） |
| Unloading | Active/Unloading | 非 teardown_safe | 拒绝 `fiber_retiring` |
| 任意 | Inactive/episode 已闭 | 任意 | 拒绝 `provider_unavailable` |
| 任意 | 任意 | 未在 requires 声明 | 拒绝 `undeclared_access` |

### 6.5 one-shot continuation（审查 L13 修正）

删除 r1 用论文 effect iterator 背书的说法。按 arXiv v1，Definition 17 是精确等式意义的 witnessed effect iterator，Definition 37 是其按观测等价的版本，Definition 51 已是 registry bindings；无论旧稿编号如何，论文都不背书跨进程 continuation。wasm 路径下步本来就是界限分明的单次实例化，continuation 问题不成立；process 路径的跨 invoke 续传是独立工程机制（continuation token 入 effect 事实），其形式化列为开放工作，不引用论文背书。

---

## 7. Acquisition 协议（r2，回应审查 L2/F3）

不再声称复用 v25 资源合同（名字借用都不是）。新 ABI 把「意图、派发、对端回执、对账结论」分成四类事实，不压成一个 `success` 布尔值：

1. **id 与 attempt 预生成**：host 在派发前生成 `execution_id`、`attempt`、`idempotency_key`，并在当前事务写 `acquire_intent`（`PLANNED`）。对 wasm 嵌套纯计算调用，intent 与执行天然同事务；对 process 路径 intent 先提交、再派发。重试必须产生新 `attempt`，不得复用上一次可变执行上下文。
2. **claim 与 fencing**：每次派发绑定 `owner_epoch`／fencing token 和 claim lease；只有当前 owner 能写 dispatch/receipt/reconciliation 结果，旧 owner 的迟到写入必须失败关闭；但账本必须提供 `reconcile_original` 恢复写口，由当前 owner 的有效 fence 授权、携带原 execution/attempt/token/idempotency_key，只能幂等写入原 attempt 的证据或结算，不能重新 dispatch。owner 崩溃后的接管不是静默重试，而是显式 fencing + reconciliation。
3. **provider 幂等获取**：provider 收到的 acquire 调用携带 `idempotency_key`；同 key 重复到达必须返回相同结果不重复获取（合同义务 + gate 负例）。不能承诺幂等或可查询执行记录的外部操作，不得自动重试。
4. **状态迁移**：`PLANNED → CLAIMED → DISPATCHED → RECEIPTED`；任何无法确定对端是否执行的中断进入 `UNKNOWN`，不是 `FAILED`。成功 → acquired + 逆条目落账（wasm：同一事务；process：receipt 事务）；明确失败 → failed 无逆；unknown → 待对账债务。
   - 与 v25-core 的映射：`PLANNED` 是 durable intent；`DISPATCHED` 只表示 committed dispatch boundary，不表示 external action 已成功发送；`RECEIPTED` 表示完整合法 response evidence 已 durable，settle/acquired 是后续账本状态。boundary 前或有可信负证据 → `known_not_sent/not_sent`；boundary 后无合法 response → `send_uncertain/UNKNOWN`。
5. **崩溃对账**：process 路径下 host 重启后扫描 pending/acquired/unknown intent，用 `inspect(idempotency_key)` 逐条对账：known → 补 release 或确认存活；absent 且对端保证未执行 → 核销；inspect 失败或对端不可查询 → 保持显式 unknown 债务并进入人工/策略 reconciliation。wasm zero-import 路径无外部执行窗口（intent 与执行共生死）；已验受控 `invoke/query` 若只读写同一 PG 事务内的权威状态，也不引入跨系统 unknown 窗口。只有 host import 触及进程、外部服务、对象存储或其他 PG 事务外资源时，才必须回到本协议。
6. **泄漏窗口的诚实陈述**：process 路径在「provider 已执行 acquire、receipt 未归」的窗口内，资源可能已存在而账本 intent 仍是 pending——对账靠 inspect/幂等键闭合；若 provider 无法 inspect（进程已死且资源在外部系统），记 unknown 债务。**不声称跨系统原子性，声称可对账性；外部补偿是 compensation/saga，不伪装成数学逆**（审查 L2 的精确修正）。

---

## 8. Coeffect 系统（修订）

### 8.1 key 与 contract

key = `namespace:name@major`（版本编码进 key 身份，§8.3）。contract：operations 及分类（A2）、teardown_safe 标记、mutability 类（§10）、state_kind、schema（process 边界使用 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md) 的 strict JSON/封闭帧子集；wasm 边界由 pgwasm WIT/ABI 另行定义）、digest。

### 8.2 ≃ 的分层实例化（审查 L3 修正）

digest 相等是**接口身份**，永远不是行为等价。分 state_kind：

| state_kind | ≃_k 定义 | 义务分配 |
|---|---|---|
| stateless（wasm 纯函数） | digest 相等 ∧ 纯度义务：同输入同输出 | 纯度是 provider 合同义务，**可用确定性执行 gate 证伪**（同输入重放比输出——WASI 全关使这成为可检验性质） |
| cell | digest 相等 ∧ cell 内容按 reified 值相等 | cell 在 DB，相等可判定——结构性 |
| session（仅 process body） | digest 相等 ∧ contract 声明的操作级等价谓词 | 最弱，义务 + 证据向量；凡依赖未 reify 私有状态者具名削弱 Confluence 宣称 |

规则前提继续只用身份/pin（M9），≃ 的作用域限于 Confluence/Recovery 的终态断言。

### 8.3 版本化 satisfaction（审查 L15 修正）

版本不进 satisfaction 谓词，进 **key 身份**：`ns:name@2` 与 `ns:name@3` 是不同的 key。跨版本兼容由 provider 显式多 key 提供（同一 fiber 可同时 provide 两个 major）或 adapter 组件桥接。target view / 九规则 / 五命题的形式模型**零改动**。

### 8.4 realm（审查 L11 修正）

realm 编码进 key 命名空间：`realm:ns:name@major`。全局 provision disjointness 保持不动。作用域解析是 loader/编排层的 key 改写约定，不是运行时第二解析层。v1 不做动态 realm 切换。

### 8.5 host 透明性三层（审查 L12 修正）

1. **capability record**（host 可读）：路由与校验所需。
2. **invocation envelope**（host 按 contract 可读指定字段）：interception 的 attenuation 只许作用在 contract 显式标注的参数路径上（如 `args.path` 标注为 `path_class:fs`）；metadata 语言机器可执行，否则该 attenuation 不注册。
3. **provider 私有值/状态**（host 不读）：wasm body 本来就不存在跨步私有状态；process body 的私有状态对 host 透明不可见。

interception 因此是**可验收的**：衰减规则 = contract 标注字段上的谓词闭集（路径白名单/只读降级/大小上限），host 在 envelope 层强制，不依赖 provider 自觉。

---

## 9. 生命周期（修订映射）

### 9.1 九规则映射的调整

L-Begin 在 wasm 路径下：**无 spawn**——只有 episode 行的开启；activation 的第一步 invocation 才开始实例化组件。L-Finish 的 totality 核验同 r1/v2。其余映射不变。

### 9.2 activation = 步序列

activation 的每个迭代 = 一次步调用；每次执行及同一 `execution_id` 的每个 `attempt` 都使用新鲜实例。iterator 的 continuation 不序列化——它以「activation step 序号 + 已落账的 effect 事实」隐式表达：组件的 initialize 逻辑被设计为**步进函数**（合同要求：`step` 输入含 step_index 与上下文人造事实，组件返回 next/done 指示）。这牺牲了论文 iterator 的隐式连续性，换来崩溃可恢复——崩溃后 activation 从最后已提交的 step 续跑或按 L-Divert/L-Raise 收回。**这是 r2 对论文实现模型的显式偏差，具名登记**；其补偿是步数上限 M6 与步进纯函数义务。

### 9.3 daemon 进程死亡 / body-loss 生命周期扩展（审查 L7A 新增）

论文无对应规则（其 runtime 永续假设），本节是扩展，且只适用于已验收 daemon extension 的常驻 process body；one-shot base profile 每步是独立 attempt，没有 body-loss 概念，只有 v25-core 三态 outcome：

- **body-loss 检测**：daemon process body 的 wire EOF/死亡由 host 感知；wasm body 与 one-shot process step 均无此概念（实例/进程即步）。
- **Reloading 期 body-loss** ≡ L-Raise 路径：逆账本执行，episode 关闭为失败。
- **Active 期 body-loss**：episode 标记 `body_lost`；fiber 的 σ provision 视为失效（target 层面触发 consumer 的 resolution 漂移——coeffect 反应式照常工作）；fiber 自身逆账本执行：host 原生逆照跑；**回调逆全部转 unknown 债务**（body 已死，无可调用）；不自动重 spawn（是否重生是编排决策，不是内核语义）。
- **Unloading 期 body-loss**：同上但逆账本已在执行中——host 原生逆续跑，回调逆转 unknown。
- unknown 逆债务对 Recovery exactness 的影响具名登记：exactness 宣称降级为「host 原生逆精确 + 回调逆 best-effort + unknown 台账」。

### 9.4 步失败分类

步/attempt 的组合面结局闭集：`succeeded`（步逻辑成功；其事实随外层事务最终提交才 durable）/ `not_sent`（仅 process 路径；v25-core `known_not_sent`，无可逆或补偿义务，是否以新 attempt 执行由账本策略决定）/ `attempt_failed`（guest trap、业务错误或普通 host SQL 错误；该 attempt 的局部 effect 回滚，typed error 返回调用方，诊断 receipt 写在外层事务）/ `aborted`（外层事务回滚，零权威残留）/ `unknown`（仅 process 路径、外部 IO 与 host 崩溃窗口）。`QUERY_CANCELED`/FATAL/外层 abort 不属于可被 guest 处理的 `attempt_failed`。process 路径必须再映射到 v25-core 三态：`responded{status:"error"}` 属于 `attempt_failed`，`responded{status:"ok"}` 可进入 `succeeded` 的组合解释，`send_uncertain` 映射为 `unknown`，`known_not_sent` 映射为 `not_sent`。wasm 库内纯计算路径不存在跨系统 unknown 步——这是执行层选择的又一红利。

---

## 10. Independence 纪律（审查 L8 修正）

### 10.1 三分类 + 证据义务

- `commutative`：provider 必须提供证据向量（操作互换的结果一致性测试）；gate 可构造互换反例。
- `handle_scoped`：仅在 contract 满足三条件时允许注册——无跨 handle 共享状态的声明+证据、handle 不作为值参与相等比较、等价可按 handle renaming 关联（论文 allocator 例的精确条件）。**缺一即驳回为 shared-mutable**。服务端存在跨 handle 共享状态（LSP 文档序）的服务必须声明 shared-mutable——r1 自己列的「最可能推翻设计的实验」已被确认为真，直接按此设计。
- `shared_mutable`：默认兜底类。

### 10.2 shared-mutable 的串行化（修正）

r1 说「consumer 声明 coeffect 依赖」——审查正确指出这只排序生命周期不排序并发操作。普通 PG 行锁也**不**自动给出 key 粒度串行化：追加 INSERT 不冲突，READ COMMITTED 下的读后写可丢更新，多 key 嵌套调用还可能锁序死锁。r2 的纪律改为显式协议：

1. contract 把 op 分为 read/write/mixed；shared-mutable key 的 write/mixed invocation 在进入 provider 前必须获取该 key 的同一个事务级序列化锁。首选对 provision/key registry 行 `SELECT ... FOR UPDATE`；若 key 尚未物化，则使用 `pg_advisory_xact_lock(hashtextextended(key, 0))` 一类的规范化锁键。
2. 一个调用链触及多个 shared-mutable key 时，host 按 canonical key 顺序统一预取锁；不能预取时禁止嵌套扩张并失败关闭。锁等待超时/死锁按 typed error 收敛，不得由 guest 吞噬取消类错误。
3. read_only op 可不走写锁，但 contract 必须证明它不写共享状态；证明不了就归类 mixed。
4. 作为替代实现，部署可将该类调用置于 SERIALIZABLE 并定义冲突重试策略；但重试必须是新 attempt，且不允许重放外部副作用。默认设计不依赖这种替代。

wasm 嵌套调用在单事务内仍按程序顺序执行；本协议主要约束多个独立 pump/backend 事务并发调用同一 key 的情形。

### 10.3 SQL 实现层的耦合审查义务（2026-12-03 吸收修订）

independence 的分析单位是 contract key，但耦合在 SQL 实现层发生在行、唯一约束、触发器、谓词读和账本序号上——两个不同 key 的 effect 可以撞同一个唯一索引、共享同一行或同一谓词读集合，此时「不同 key 自动独立」不成立：论文 Theorem 40（distinct keys independent）是对抽象 key 空间而言，不覆盖实现层的隐式耦合。Oracle 裁决据此把默认姿态改保守，纪律如下：

1. **默认不交换，证明后才放宽**：逆回放默认按 LIFO 串行（M2 已规定），跨 fiber 并发步默认按 §10.2 串行化；任意序逆回与并发独立是逐 key 完成证据义务后的特权，不是默认假设。
2. **证据义务扩为两层**：commutative/handle_scoped 的证据从「key 内操作互换」扩为「key 内互换 + 跨 key 碰撞分析」——必须列出该 key 的 effect 触及的表、唯一约束、触发器、谓词读集合，并论证与所有可能并发的 key 不共享可冲突资源；共享即降级 shared-mutable 或显式串行化。仅验证写入行不相交不够。
3. **顺序可观测的 key 不可交换**（论文 §3.3.2 有序链反例：middleware 插入顺序不同则观测可区分）：dispatch 顺序依赖注册顺序的 listener/middleware 类 key，两次注册在不同顺序下产生观测可区分的链，不满足可交换定义。§11.1「listener 注册为 commutative key」仅在 dispatch 顺序不依赖注册顺序（无序集或显式优先级）时成立；顺序敏感的 dispatch（serial 模式的注册序链）必须声明 shared-mutable 或按依赖逆序串行逆回。
4. **两顺序数据库测试是反证手段不是证明**：构造两种顺序的实测对照用于证伪（失败即推翻独立宣称），通过不证明独立；独立的论证义务始终在操作范围与碰撞分析上。

---

## 11. 事件系统（修订）

### 11.1 注册与五模式

listener 注册为 commutative key effect——**仅以 dispatch 顺序不依赖注册顺序为前提**（无序集或显式优先级）；顺序敏感 dispatch 的 key 按 §10.3 第 3 条降级。dispatch 五模式继承 v2/DP5 语义，**引用时保留其条件前提**（listener 步独立、E1–E3、不依赖同步副作用——审查 F5 修正）。

### 11.2 waterfall：未验证实验协议（审查 L10 修正）

删除「数学上精确的 next 栈语义」与「backward 逆为 id」的断言。现状：forward/backward 是一个**待验证 refinement 假设**，其实现前提是 process/daemon body 或 wasm 多步续延；参考状态机（同步 next/throw/return）与双模拟证明均未建立。v1 不交付 waterfall；v1 只交付 emit/parallel/serial/bail 四模式 + acc 链传递（v2 收窄版）。waterfall 的正式化列为独立研究任务。

---

## 12. 崩溃矩阵（修订）

1. 步执行中 host/pump 崩溃（wasm 路径）：事务未提交 → 整步回滚，零残留。无 unknown。
2. 嵌套组合链中途崩溃：同事务，整链回滚。
3. process 路径派发后崩溃：claim/unknown 既有纪律 + §7 第 5 条对账。
4. activation 中途崩溃：已提交 step 的逆在账本；按 L-Divert/Raise 收回，或 reconcile 续跑（步进函数幂等义务）。
5. 逆执行中崩溃：逆条目状态机续跑；回调逆幂等键 + exactly-once claim + unknown 对账。
6. daemon body-loss：§9.3 规则；one-shot process step 不适用 body-loss，只按 v25-core 三态恢复。
7. PG 实例崩溃/重启：wasmtime engine/store 是 backend 内存态，随事务消亡，无独立恢复问题——**恢复故事就是 PG 的恢复故事**。

---

## 13. 验收方向（修订）

前提 gate（先于五命题，审查建议 15）：

| 前提 gate | 内容 |
|---|---|
| ≃ admissibility | stateless key 的确定性重放一致性（同输入 N 次输出 bit 相等）；cell key 的内容相等判定 |
| independence evidence | 每个 commutative/handle_scoped key 的互换/renaming 向量 + 反例构造 |
| teardown-release | §6.3 的正例（release 在双方 Unloading 中可达）+ r1 死锁反例回归（必须不再发生） |
| acquisition reconciliation | pending intent 崩溃对账三态向量 |
| fairness/liveness | guard 最终释放、deferred 重扫、步收敛 |
| 错误边界 | SPI/host import 内 PG 错误不得穿越 WASM 栈（构造 host import 内强制 ereport 的混沌向量） |
| 资源硬上限 | fuel/内存/deadline 超限的 fail-closed 向量 |

五命题 gate 在前提 gate 之上按 v2/DP 方法学构建，跨语言维度用 §15.3 的成熟度纪律选择向量语言（Rust/JS/Python 必选）。

首发故障矩阵与工程红线（2026-12-03 吸收修订，Oracle 裁决承重项）：

| 场景 | 期望 |
|---|---|
| 步执行中回滚 | 权威事实整步回滚，无 WASM 侧可观测残留（对应 §12 第 1 条） |
| 提交后退役 | 逆消费 + 补偿写入 + lifecycle 进度三者同事务；退役完成后该 episode 的贡献按其观测域声明全部收回 |
| 新版本覆盖后退役旧版 | §5.3 第 5 条所有权校验拦截：旧逆不得损毁新版本写入；校验失败走 `inverse_failed`/compensation，无静默回写 |
| 并发发布/读取 | 任意时刻的读取要么绑定单一完整已发布视图，要么显式拒绝/STALE；sequence 间隙与乱序提交不造成混读 |

两条工程红线：

1. **不得用 sequence/自增 id 最大值当已提交前缀**——先领小号的事务可以后提交。代次分配、发布 watermark、lifecycle 进度计数凡充当局外人可读的「已提交时间线」，都必须在持锁事务内推进（底座设计 §3.3 的 `generation_allocator` 单行锁是该纪律在 CAD 面的既有实例，本条把它扩为组合面普遍义务）。
2. **首发单权威写入点**：目标变更、lifecycle 规则步推进、退役逆消费、发布切换全部经同一权威行锁串行化，不做多 backend 并行 lifecycle。理由：串行化只证明选出了一条执行轨迹，不证明换序等价——在 confluence 四前提（independence/totality/无环/无失败）按 §10.3 逐条 discharge 之前，并行驱动是把未证明的定理当事实用。候选排序不等于公平性证明。解除单写入限制前必须逐条审查实际 SQL 转换（谓词读/唯一约束/触发器/逆账本序），不是只审 fiber 图。

---

## 14. 与既有资产的关系（修正版）

| 资产 | 关系 |
|---|---|
| v25 执行/进程合同 | process body 依赖 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md)（事务外执行三态、fencing、秘密/deadline/恢复纪律与 `v25-process-invoke-v1`）；旧 `v25-execution-host-core` / `v25-process-backend-contract-v1` 已降为历史参考。wasm body 是新执行层，与 process backend **并列**不冲突。v25 不拥有 fiber/pin/episode/逆账本语义 |
| v24 内核 effect/advance | emission 与 process 路径的账本不变；wasm 组合调用树是库内事务，不进 v24 effect 队列——**两个执行域的边界是 fiber body 类型** |
| v2/cordis DP1–DP6 | 生命周期 SQL 语义、五模式 dispatch、公平扫描方法学的参考资产；v2 的 L-Finish totality 与 pin 可读性论证已被使用的事实本稿承认，但 arXiv v1 中相应引用应写为 Theorem 70（Ordering）/Lemma 59(2)，不是旧快照的 Thm 63（审查 F1/F4 修正） |
| pgwasm | **不继承运行时模型**。其 catalog schema 方向、artifact layout、WIT/type mapping、fixture/构建配置可逐项参考；其池语义、能力实施、AOT 校验和线程/engine/pool 生命周期假设是反例清单（§15），动态 trampoline 开户方式不采用 |

---

## 15. 执行层可行性（调查结论的浓缩）

### 15.1 pgwasm 解剖的教训（自建必须修正的）

1. **池语义破坏事务隔离**：Store+Instance 跨调用缓存 → 内存跨事务保留；实例 release/poison 决策不看 PG 事务最终 commit/abort，成功调用留下的污染可服务后续调用。r2：**每步/每 attempt 新鲜实例**，性能依赖预编译 `.cwasm` 与实例化优化；具体加载/实例化数字只是待复测性能证据，不进入正确性论证。
2. **线程/engine/pool 生命周期不能假定跨 fork 继承**：postmaster 初始化 engine+线程后 fork 是不安全的；不 preload 则 shmem 不存在。r2：`_PG_init` 只注册 GUC/shmem hook；**engine 每 backend 首用时 lazy 创建**；关闭并行编译。若启用 epoch，ticker 只能是 backend-local、生命周期明确、不调用 PG API 的受控线程，并先通过 preload/fork/crash/join spike；未通过则不得把 epoch 当已解决机制。
3. **能力实施有空洞**：network/env/fs 的 enforcement 未闭环。r2：P0 默认不链接任何 WASI；后续唯一 import 是受控 host ABI，capability 问题在链接层最小化而非配置层关闭。

### 15.2 PG 机制约束（调查确认的硬事实）

1. **siglongjmp 是第一风险**：PG ERROR 通过 siglongjmp 跳帧，穿透 WASM/Rust 栈 = UB。纪律：**host import 内层开 internal subtransaction + PG_TRY/PG_CATCH，普通 SQL 错误转普通值返回，最外层待 `Func::call` 正常返回后才 ereport；QUERY_CANCELED/statement_timeout/FATAL/外层 abort 只能临时捕获以清理，最终必须重抛或使事务失败**——plpython/plv8 的成熟模式。guest→callback→guest 的嵌套重入在 P0 禁止；只有在嵌套深度、锁顺序、预算继承、错误边界和 backend 存活矩阵全绿后，才作为 P1 能力开放（§5.2）。
2. **资源治理不覆盖外部运行时**：work_mem/statement_timeout 对 guest 无效或仅协作式。纪律：fuel（确定性 CPU）+ epoch（deadline，前提是其推进机制安全）+ ResourceLimiter（内存）三件套每步配置；它们必要但不充分，还须覆盖输入/输出、host SQL、编译、实例化、序列化和进程总量的端到端预算。statement_timeout 只能作为外层取消兜底，不是 guest 内部的精细 deadline。
3. **崩溃爆炸半径是整个实例**：backend 崩 = 全实例重启。**本系统是受信批准制插件模型，不做多租户对抗沙箱**——WASM trap 是可恢复错误，wasmtime 自身 CVE 跟进是长期运营义务，架构/后端选择须按当前安全公告复核。
4. SPI 可用但贵：`query` host import 只允许调用 pg_cordis 预注册的只读查询句柄，句柄绑定 SQL 解析结果、参数/返回 schema、执行身份、search_path、RLS、行/字节/时间帽和审计归属；guest 不得提交任意 SQL 文本。重复查询用 prepared plan；接口必须粗粒度。component 边界单次调用与 SPI 的实际成本须按锁定版本实测，不能引用未复跑数字作为设计依据。

### 15.3 语言现实（钉 WASI 0.2）

**v1 钉 WASI 0.2 同步模型**是阶段性 ABI 收缩决策，与步进函数架构自洽；WASI 0.3 已发布，因此 0.2 不是「唯一稳定生态」的静态事实。语言成熟度必须按锁定工具链逐项验证：Rust（原生 wasip2 target）、JS/TS（jco）、Python（componentize-py，体积较重）、Go/C（可用但有适配坑）等只作为候选路线，不作为覆盖率承诺。任何 WIT world、canonical ABI、组件适配器或工具链升级都必须产生兼容矩阵、测试向量和回滚路径。

### 15.4 自建工作量的事实话

引擎是 pgrx 扩展：catalog schema（逻辑 artifact、build、approval/build-attestation、exports、版本、digest）、artifact 管理（source/cwasm/engine/compiler-options/approval/build-attestation 全链校验、原子写、最小权限反序列化）、固定受控的 `execute_step` SQL 入口（不做动态 trampoline 任意开户）、per-backend lazy engine、步执行器（每 attempt 新鲜实例 + fuel/limit + 端到端预算 + 错误边界）、通用 host ABI 的 WIT 定义与 marshal。参考 pgwasm 的反例清单逐条规避。**这是数月级而非数周级的工程**，且不阻塞组合面的先行落地——process body 路径可以先跑（见 §17 路线）。

---

## 16. 组合模式（摘要）

broker/rolling update/相互依赖分解/声明式装配清单是候选组合模式清单；本文不展开其形式化，只记录执行层影响：wasm body 的「升级」因为有了事务边界，可以做到**同事务原子切换**（新 provide 与旧 unprovide 在同一 advance），排空窗口可以比进程模型更短——但 relied guard 语义不变，in-flight 的 episode 固定语义不变。

## 17. 路线建议（非设计本体，供裁决参考）

```
阶段 0：组合面先行（process body only）——fiber registry/逆账本/pin/九规则/
        §6 稳态调用演算/§7 acquisition，用 one-shot process body 落地
        stateless+cell 两类。全部数学 gate 在此阶段建立。
阶段 1：daemon process body + teardown-release + 事件四模式。
阶段 2：wasm 执行层（pgrx 扩展）——先做纯 UDF 步进执行，再接 host ABI，
        最后嵌套调用。组合面零改动迁移（§4.3 承诺的兑现）。
阶段 3：waterfall 形式化（独立研究任务，不在承诺路径上）。
```

## 18. 未决裁决

| # | 问题 | 说明 |
|---|---|---|
| Q1 | host-mediated cross-plugin invocation 作为超出 v25「跨语言 service proxy」非目标的新架构裁决，是否批准（审查 F2——这是整个设计的前提） | 阻塞性 |
| Q2 | 库内执行引擎自建是否立项（数月级工程） | 决定 §17 阶段 2 与否 |
| Q3 | schema 归属：新建 schema（建议）还是 v24_cordis 演进 | |
| Q4 | process body 适用清单的初版（LSP/终端/网络出口……） | catalog 审批执行细节 |
| Q5 | v2 稿 supersede 程序 | 文档程序 |

## 19. 显式债务（r2 诚实清单）

1. §6 稳态调用演算是扩展公理层，其与论文模型的一致性只有 sketch + gate 设计，未形式证明。
2. activation 步进函数化是对论文 iterator 隐式连续性的显式偏差（§9.2）。
3. provider 回调逆 witness 是义务非定理（论文同款，但 daemon process 路径下 body-loss 后转 unknown——Recovery exactness 降级声明见 §9.3）。
4. wasm 嵌套调用树共享事务意味着**长组合链放大事务时长与锁持有**——吞吐与死锁风险的运营约束，非数学缺陷，但必须 gate 压测。
5. PG backend 容量是 invocation 并发上限（每活跃调用链占一个 backend）——容量规划是部署义务。
6. wasmtime CVE 跟进是长期运营义务；受信批准制降低了但不消除沙箱逃逸风险（供应链场景）。
7. session state_kind 的 ≃ 仍是最弱环节；滥用 session 会系统性削弱 Confluence 宣称——catalog 审批应抑制 session 使用。
8. 本文未实施任何内容；所有「结构性成立」的宣称都是设计级论证，待 gate 证伪。
9. **broker 多 provider 多路复用（滚动升级不级联）：显式延迟**（2026-12-03 Oracle 裁决）。延迟理由必须写对——不是「级联不存在」：在论文演算内 provision 不相交、committed view 记 provider uid，provider 替换必然翻转依赖者 target view，级联 teardown 是真实的演算后果。延迟的真正理由是首发负载（repoprompt 计算核、sitting_duck 检索）的 fiber 为短生命周期 episode，依赖者自然排空快，级联代价可承受。解除条件：实测出现升级停机，或长驻 provider 进入负载。§16 的「候选组合模式」表述不构成交付承诺。
10. **HMR 式分类不动点/stale-entry 检测：显式延迟**（同上）。首发用 PG 事务天然的原子切换——显式提交目标、校验新制品、持锁事务内切换发布，切换前失败继续服务旧发布。解除条件：全量校验或保守失效在实测中成为瓶颈。
11. **声明式 entry 树 + reconciliation 管理面：完整形态显式延迟**（同上）；首发义务是**最小管理契约**——可持久化的目标版本、已发布版本、失败状态、重启后可续推的入口。不得以论文 Theorem 73（静止态只是最终配置的函数）替尚未定义的 SQL 管理协议背书：73 的前提（pairwise independence、totality、无环、无失败）在 SQL 实现里尚未 discharge，用它背书是循环论证。
12. §5.3 第 5 条的退役补偿所有权校验目前只是设计条款，无 gate；在 §13「新版本覆盖后退役旧版」场景实跑通过前，逆账本的所有权保护是债务不是事实。
13. Theorem 66 的步数上界 `S(n) ≤ (K+4)(V(n)+1)` 约束抽象步数，不是 SQL 延迟/成本公式——锁等待、重试、WASM 执行耗时独立存在。度量纪律：target 翻动数、已提交规则步数、重试数、耗时分开量；不得用该上界承诺 SLA。

---

## 附录 A：论文映射（r2 版，只列与 r1 的差异）

| 论文 | r2 | 说明 |
|---|---|---|
| effect iterator（Def 17 精确等式版 / Def 37 观测等价版） | 步进函数 + step_index 显式续跑 | 显式偏差（§9.2），换崩溃恢复性 |
| fiber 活体 | wasm：episode 行即全部身份，无活体；process：进程 | wasm 路径比论文更「无物」——论文假定 runtime 内对象，我们没有也不需要 |
| 操作调用（Def 29 的 value 上 witnessed inverse） | §6 扩展公理 A1/A2 | 扩展层，非论文导出 |
| 运行时 module 装载（§6.4 语言要求） | PG catalog + artifact + digest | 装载/卸载是 SQL 事务，可逆性由逆账本而非 GC |
| §6.4 对语言的 closure/Proxy 要求 | **进一步放宽**：wasm 组件无需闭包逆（逆是可序列化数据；其解释器与 witness 正确性仍按 §5.3 另证）、无需 Proxy（mediation 在 host ABI）、无需动态链接器（每步/每 attempt 新鲜实例）——能编受限 WASI 0.2 component 的语言可进入 onboarding 矩阵，但是否成为一等语言仍取决于 golden vector、资源与测试覆盖 | 这是库内执行路线最干净的理论红利 |
