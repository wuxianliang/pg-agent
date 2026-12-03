# 多语言插件间 Cordis 系统：在 v25 后端合同上的时空组合

日期：2026-12-02。版本：intercordis-design-r1。状态：**设计稿，未实施，未运行任何 gate，未改任何运行时/SQL/冻结面**。
论文权威：`docs/paper/A_Programming_Paradigm_for_Spatiotemporal_Composability_2114250287861366784.md`（下称「论文」，引用节号、定义号、定理号均指该文）。
既有资产：v25 后端合同 v1（`docs/designs/v25-rust-control-pump-2026-11-06.md` §3.5）；v24 内核 effect/advance/journal；v24/cordis DP1–DP6（已实施已验收，v25 起归档为参考语义）；Cordis v2 设计稿（`docs/designs/cordis-plugin-system-2026-10-25.md`，下称「v2 稿」）。
用户指令：不必拘泥于实现形式——特别是数据库中没有对象系统——但必须遵守论文的数学规则，否则系统的健壮性没有保证。

---

## 0. 摘要

v25 交付了「多语言插件**个体**如何被批准、执行、记账」的合同；插件**之间**的协调机制一个也没有（设计内排除）。本稿给出后者：一个跨进程、多语言的 Cordis 系统，把论文的时空组合语义实现在「PostgreSQL 事实 + host 中介 + 插件进程」三层结构上。

三句话结论：

1. **组合即 coeffect，调用即 effect。** 插件以 manifest 声明 `requires`/`provides`；运行时解析绑定（pin/committed view）是 PostgreSQL 事实；一次跨插件调用是一条 host 中介的 effect，全程有 claim/receipt/预算/崩溃语义。**任何时刻不存在插件到插件的直接通道**——这不是裁剪，是数学规则的实现形式：effect 的写入面必须可归因、可逆、可验证（§4）。
2. **逆是数据，不是闭包。** 多语言系统无法把 JS 闭包逆函数存进数据库；本稿把逆实现为**具体化的逆操作描述符**（reified inverse descriptor），在 effect 应用点产生、随 effect 同事务持久化、LIFO 执行。论文的 witness 条件 `g(δ) ≃ γ` 对 host 原生逆是结构性可验证的，对插件回调逆是合同义务——与论文对组件作者的义务分配完全一致（§3）。
3. **进程是插件私有状态的恢复单元。** 插件进程内状态不进上下文 Γ 的 coeffect 投影；fiber 终结 = 逆账本执行 + 进程退出。共享状态必须 reify 为 coeffect（cell/service key），否则它在系统边界之外，论文 §6.1 的纪律原样适用（§10）。

与 v2 稿的关系：v2 稿把一切都压进数据库行，接受了五条红项（同步 disposer、ESM HMR、对象身份、prototype 链、同步 next 栈）。本稿按用户指令**不以「DB 没有对象」为前提收窄语义**：值可以是活的能力引用，invocation 可以跨进程往返，waterfall 可以忠实实现。数学规则比 v2 稿更完整地被保留；实现形式从「纯 DB」变为「DB 事实 + host 中介 + 进程能力」。

非目标：不实现 daemon/hello（v25 §3.5.3 的冻结约束是本稿的前置依赖，其实施仍属 v25 后续里程碑）；不重开 v25 已定局的架构（无跨语言 service proxy 的**直连**形式——本稿的 host 中介 invocation 不是 service proxy，区别见 §6.1）；不做多宿主、不做沙箱之外的租户隔离、不改 v24 内核十表、不改 v25 冻结面。

---

## 1. 判据与验收方向

三个判据，每个都必须落到可执行证据：

| 判据 | 达标含义 | 证据位置 |
|---|---|---|
| 数学忠诚 | §2 的十二条数学义务逐条有实现机制 + 反例 + gate；五命题（Preservation/Recovery/Ordering-Coherence/Progress/Confluence）各有验收向量 | §2、§12 |
| 多语言真实 | 同一 service key 的 provider/consumer 用不同语言实现，跨语言调用、跨语言逆回调、跨语言事件订阅全部有逐语言向量 | §6、§9、§12 |
| 崩溃健全 | host/plug独奏/两侧同时崩溃的每个窗口有确定收敛；零二次外呼；逆账本无泄漏执行或显式 unknown 债务 | §11、§12 |

---

## 2. 数学义务清单（不可协商）

以下是从论文提取的、本设计必须遵守的数学规则。每条给出论文出处、规则内容、本稿的实现形式。**任何一条的实现形式被削弱，都必须在偏差台账具名，且不得声称时空组合性成立。**

### M1. Witnessed inverse（论文 Def 8/37/51）

规则：每个 effect 在应用点产出逆 `g`，满足 `g(δ) ≃ γ`（在该状态撤销该 effect）；逆 respect ≃。
实现形式：逆描述符在 effect 操作被 host 执行的**同一事务**内写入 fiber 的逆账本。host 原生逆（§4.3）的 witness 结构性成立；插件回调逆的 witness 是 provider 的合同义务（§4.4），与论文对组件作者的义务分配相同。

### M2. LIFO accumulator（论文 Def 52、Thm 16）

规则：逆按应用逆序复合；recover 应用 accumulator 时每个逆遇到自己应用产生的状态；soundness invariant `φ(γ) ≃ γ₀` 在每个中间状态成立。
实现形式：逆账本 `(fiber_id, episode_id, seq)` 严格单调，执行按 seq DESC。LIFO 顺序是数据库事实，不是调度巧合。

### M3. Episode 内 ω 固定（论文 Lemma 54(2)、Thm 64）

规则：committed view ω 在 episode 内不变；激活的每个 iteration 要么针对同一 resolution 运行（L-Iter/L-Finish 的 `target = ω` 前提），要么 transition divert（L-Divert）。
实现形式：pin 冻结 `(provider_fiber, provider_episode, descriptor_digest, contract_version)`；host 在每次 invocation 中介时核对 consumer 的 ω 仍等于 target——不等则拒绝该次 invocation 并按生命周期规则处理，**不允许在漂移的 resolution 下执行**。

### M4. Withdrawal guard（论文 Def 50、Thm 63）

规则：provider 的 L-Unload 以 `¬relied(n)` 为前提——任何 installed consumer 的 ω 仍解析到它，则 accumulator 不得运行；consumer 在整个 teardown 期间仍能读到原 binding（`σ_n^t(k) = σ_n^{b'}(k)`）。
实现形式：逆账本执行前，host 在事务内检查 relied 谓词（从 DB 的 committed view 计算）；guard 未释放则 deferred，不结算、不跳过、不超时强杀。**这条是跨 fiber 逆回调安全的数学根基**（§6.4）。

### M5. Inertia（论文 §4.3.3）

规则：已发射的 iteration 必然落地，不可拒绝；target 翻转时只能走 L-Divert 的 landing 分支。
实现形式：host 一旦向插件进程发出 operation 帧，该次调用的结局只有 success/failure/unknown 三态（v24/v25 既有纪律）；cancel/divert 不撤回在飞调用，等它落地后收尾。

### M6. 有界迭代与有限名（论文 Thm 66 前提）

规则：`len(e_n) ≤ K`；fiber 名集合有限；注册树深度有界。
实现形式：激活（initialize）的迭代步数上限进 descriptor（默认 32）；组合深度上限、每 fiber 子 fiber 数上限进 catalog 批准；超限拒绝激活（fail-closed，不是截断）。

### M7. ≺ 无环（论文 Def 65、Thm 66、Lemma 68）

规则：provision-dependency 关系 `n ≺ m := p_n ∩ d_m ≠ ∅` 必须无环（含自环 `n ≺ n`）。
实现形式：install admission 时对 manifest 的 requires/provides 做静态环检查；运行期注册（Definition 47 的子 fiber）在每次注册时重查。循环依赖的组件**永不激活**是论文 §6.5 的语义，不是错误——但 admission 必须报告它。

### M8. Confinement（论文 Def 48）

规则：fiber 的 effect 只写自己的 σ_n（加注册原语），只读自己声明的 coeffect；不得读其他 fiber 的控制字段。
实现形式：host 中介是**唯一**的 context 写口。插件的一切 context 操作请求携带 fiber 身份，host 校验写入 key ∈ 该 fiber 的 provides、读取 key ∈ 该 fiber 的 requires（transitively 经 ω）。插件进程物理上无法触碰 DB 与 host 状态——v25 的凭据剥离纪律原样继承——confinement 因此是**结构性**的而非检查性的。这是本设计相对论文 TS 实现（同进程、靠纪律）的强化。

### M9. ≃ 纪律（论文 Def 33/36/37、Lemma 35/38/55）

规则：所有状态相等断言读作 ≃；规则前提只按 ≃ 分辨状态；reactivity 是 Σ/≃ 的性质。
实现形式：每个 key 的 contract 声明其等价关系；本稿 v1 统一实例化为 `(descriptor_digest, contract_version)` 相等 + 值的操作不可区分（论文 Def 34 的 test 语义）。**host 永不检查 value 的内部内容做分支**——invocation 信封之外的 value 字节对 host 透明。生命周期规则的前提只读 digest/version/presence，不读值。

### M10. Totality on provision（论文 Def 69）

规则：激活完成的 fiber 安装了 p 的**全部** key（`dom(σ_n) = p_n`）；否则 Confluence（Thm 73）不成立。
实现形式：L-Finish 的额外前提：激活迭代的最终事务核验 `dom(σ_n) = p_n`；缺 key 按 L-Raise 等价路径失败收回。这条 v2 稿没有显式执行，本稿提升为硬前提。

### M11. Registration primitive（论文 Def 47）

规则：组件可在激活中注册子组件；该注册的逆是 retire（不是 remove）；级联逐层展开。
实现形式：子 fiber 创建是父 fiber 的一条 effect，逆描述符为 `retire_child(fiber_id)`。父 unload 不必等子（paper 明确）；子的退役由生命周期规则独立完成。

### M12. Boundary discipline（论文 §6.1）

规则：穿过系统边界的 emission 是 `id_Γ`，不可恢复；要么 withhold（output commit），要么 compensate（更粗等价，且须重证 commutation）。
实现形式：**这就是 v24/v25 的 effect/unknown/no-replay 纪律**。跨边界 IO（网络发送、写共享路径）不是 context effect，不进逆账本；它是 v24 内核 effect，走 claim/settle/unknown。本稿不发明第二条外部一致性承诺。

---

## 3. 语境 Γ 的三层 realization

### 3.1 分层

论文的 `Γ∞ := μΓ. Γ × (Γ→Γ) × Σ`（Def 32）在本稿的实现：

| 层 | 承载 | 内容 | 崩溃语义 |
|---|---|---|---|
| **L-Facts** | PostgreSQL（advance 唯一写口） | fiber registry（d/p/π/τ/θ）、σ 绑定事实、committed view ω、逆账本、pin/epoch、事件 dispatch 事实 | 持久；恢复的唯一权威 |
| **L-Host** | host 运行时（单 owner） | 进程句柄、wire 连接、in-flight 调用、公平扫描循环 | 易失；崩溃后从 L-Facts + 对账重建 |
| **L-Plugin** | 插件进程 | 插件私有状态、service value 的活体、in-flight 业务逻辑 | 易失；fiber 终结即进程退出；私有状态不恢复 |

coeffect 投影 Σ（论文 Def 45 的 `σ_γ` 并集）**由 L-Facts 派生**：`σ_γ = ∪ {σ_m | m Active}`。L-Host/L-Plugin 的状态要进入组合语义，必须 reify 为 L-Facts 事实——这是 M12 的正面表述。

### 3.2 值（ν_k）是什么

论文 Def 22/24：key 绑定类型化值，值携带操作集 `A_k`。本稿：

**值 = capability record**（数据，可进 DB）：

```json
{
  "provider_fiber": "<fiber_id>",
  "provider_episode": "<epoch>",
  "descriptor_digest": "<sha256>",
  "contract_version": 1,
  "operations": {"<op>": {"parameters": {...}, "output_schema": {...}}},
  "state_kind": "stateless|cell|session",
  "equivalence": "digest-v1"
}
```

值的**活体**在 provider 进程里；capability record 是到达活体的、可被 host 核验的引用。这对应论文 Table 2 的「γ = the context tree together with everything the running system has touched」——活体的存亡由 episode 生命周期管理，不是逆账本的对象。

操作 `a ∈ A_k` 的论文类型 `a: X_a → V_k ⇀ V_k × (V_k ⇀ V_k) × B_a`（Def 24）在本稿的读法：operation 消费 args、产生 outcome，**可选地**产生一个 acquisition handle（见 §6.3）。值内部状态的演化是 provider episode 内的事；跨 fiber 可逆性只需要 acquisition 这一类逆（§4.4）。

### 3.3 为什么不把值塞进 DB 行

v2 稿把值数据化，代价是红项 R3/R4（对象身份、活方法）。本稿的选择：组合语义需要的**可观测性**（Def 34 的 test）全部由 contract 的 operations 提供，host 只需要 capability record 就能中介一切交互。对象身份问题因此转化：`provider_fiber + provider_episode` 就是身份——论文的名字原子纪律（Def 44/45：names are atoms，只按相等比较）原样适用，且比 v2 稿更忠实，因为 episode 内的活体确实有身份连续性（同一进程），只是这个连续性不暴露为可观测语义。

---

## 4. Effect 系统：host 中介操作与可持久化逆

### 4.1 唯一写口

插件对 context 的一切修改都是向 host 的 operation 请求，host 校验后在**一个 advance 事务**内完成：执行变更 + 写入逆描述符 + 写 effect 事实。这给出 M1/M2 的事务级保证：逆永远和 effect 同时存在，不存在「effect 提交了但逆没记上」的窗口。

插件可请求的 context 操作闭集（v1）：

| op | 论文对应 | 逆 |
|---|---|---|
| `provide(key, capability)` | `set(k,v)`（Def 23），provision effect | `unprovide(key)`（= 论文的 restriction `σ∖k`） |
| `register_listener(event, filter, mode, priority)` | commutative key 上的 set（Thm 40 后的论文例子） | `remove_listener(listener_id)` |
| `cell_put(cell_key, subkey, value)` | cell 类 key 的 operation | `cell_restore(cell_key, subkey, prev)`（前值在应用点捕获——M1 的 per-state witness） |
| `spawn_child(component_ref, config)` | 注册原语 Def 47 | `retire_child(fiber_id)` |
| `reserve(resource, params)` | §6.1 acquisition | `release(reservation_id)`（v25 资源合同已有 release/inspect） |

### 4.2 confinement 的结构性实现（M8）

每个请求带 `(fiber_id, episode, op_seq)`。host 校验：写入 key ∈ provides（manifest 声明且 digest 匹配）；读取/调用 key ∈ requires 且经 ω 解析；`op_seq` 在 episode 内单调（幂等与乱序拒绝）。插件物理上无 DB/凭据（v25 纪律），所以越界写入不是「被拒绝」而是「无法表达」。

### 4.3 host 原生逆：witness 结构性成立

§4.1 前五类的逆都是 host 对 DB 事实的操作，正逆皆 host 执行、都在 advance 内、后置条件可重查（行不存在/前值相等/引用归零）——v2 稿 §6.1 的可验证逆机制原样继承，四类扩为五类（加 `release`）。对这类逆，M1 不是义务而是**定理**，验收 gate 可直接证伪。

### 4.4 插件回调逆：义务 + 排序安全

`release` 和未来的插件自定义逆（如「关闭 cursor」）需要调用 provider 进程。论文里 witness 本来就是作者义务（§5.1.1：「an obligation on the component author rather than a property the runtime verifies」）。本设计新增的保证是**执行时机安全**：consumer 的逆账本在 Unloading 执行时 provider 仍 Active/可读（M4 的 guard），所以 release 调用不会打到一个死进程上。这是 Thm 63 在跨进程世界的精确兑现——v2 稿因为没有 invocation 路径，从未真正用到这条定理。

### 4.5 进程退出：私有状态的最终逆

fiber 逆账本穷尽后，host 终止进程组并 reap（v25 已有纪律）。进程内一切未 reify 状态随之消失——在 ≃ 下不可观测，因为没有任何 key 绑定它们（M9/论文 Def 33：「The part of a state that no key binds is thereby forgotten」）。**这就是多语言世界的 recover**：插件私有状态不需要逆，需要的是不泄漏进 coeffect 投影的纪律。

---

## 5. Coeffect 系统：契约、等价、隔离、拦截

### 5.1 key contract 与版本（论文 §6.6 的裁决）

论文列出三条路：key namespacing、peer dependencies、structural compatibility。本稿裁决：

**key = `namespace:name`，链接 = 名义 + 精确版本**。`namespace` 是接口定义包的标识（论文的 K × P 方案）；consumer 的 requires 声明 `key + contract_version 闭集`；satisfaction 从论文的 `k ∈ dom(σ)` 加强为 `k ∈ dom(σ) ∧ version(σ(k)) ∈ declared_versions`。结构性子类型不做（论文自证其行为合同不可判定）；digest 精确匹配已经在 v25 ABI 证明可行，直接继承。

### 5.2 ≃ 的实例化（M9）

v1 每个 key 的等价关系：`≃_k` = capability record 的 `(descriptor_digest, contract_version)` 相等 ∧ state_kind 相同。论文要求「≃ 不比操作能分辨的更细」（Lemma 35）——operations 全部经 host 中介、以 digest 版本化，所以 digest 相等的两个 record 对所有 operation test 不可区分：条件结构性成立。更粗的等价（如跨小版本兼容）不在 v1，因为无法用现有机制证伪。

### 5.3 isolation（论文 Def 28/29）

realm 两级解析 `k → ρ(k) → σ(ρ(k))` 继承 v2 稿的 `scopes.realm_overrides` 设计（近者优先、沿祖先链合并），但语义按论文修正：realm 是**解析隔离**，不是 ACL。v1 实现论文的核心情形：同一 key 在不同 scope 绑到不同 provider（测试替身、多租户）。managed realm 的 loader 语义（论文 §5.2.1 Algorithm 7 delimiter）后置——v1 只做静态 scope 声明。

### 5.4 interception（论文 Def 30/31、§6.3）

每 key 一个 metadata monoid，merge 右偏（context-carried 覆盖 component-declared）。在本系统它比论文更强：因为 invocation 全部经 host 中介，**host 强制执行** metadata 中声明的 attenuation（如路径白名单、只读降级），不依赖 provider 自觉。这是 §6.3 论文设想的 capability 访问控制在零信任插件模型下的正确形态：provider 可以是半受信的，host 是唯一的强制执行点。

---

## 6. Service invocation path（核心新机制）

### 6.1 为什么这不是 service proxy

v25 非目标排除「跨语言 service proxy」：那种形态是插件间直连或代理转发，调用不经过 effect 账本——无资格、无预算、无 receipt、无恢复。本稿的 invocation **每一步都是 effect 事实**：调用请求入 consumer 的 effect 流，派发经 host 的既有 claim/settle 通道，结果进 receipt，预算逐跳扣减。host 不是代理，是论文意义上的 context 中介——正如论文里一切 coeffect 访问都经 ctx。判别测试：拔掉 host，任何插件调用都无法发生——proxy 架构里拔掉代理插件仍可能有旁路；本设计里「拔掉 host」等于系统不存在。

### 6.2 一次调用的完整生命周期

```text
consumer 进程                    host                          provider 进程
     │  service_invoke           │                                │
     │  {key, op, args, call_id} │                                │
     ├──────────────────────────►│ 1. 校验: key∈d_c, ω 固定 (M3),  │
     │                           │    provider Active, intercept   │
     │                           │    合并 (§5.4), 预算足够         │
     │                           │ 2. 写 effect 事实 + claim        │
     │                           ├───────────────────────────────►│
     │                           │   (daemon 帧 / one-shot spawn)   │
     │                           │◄───────────────────────────────┤
     │                           │ 3. {outcome} 或                 │
     │                           │    {outcome, acquire: handle}   │
     │                           │ 4. 一个事务: receipt +           │
     │  ◄────────────────────────┤    (若有 acquire) 逆账本 append  │
     │   outcome                 │    + settle                     │
```

- 步骤 1 的任一检查失败：零派发，按普通 failure 结算，`code` 闭集（`undeclared_access`/`inactive_access`/`resolution_drift`/`provider_unavailable`/`intercept_denied`）。论文 Algorithm 6 的三态拒绝（undeclared/inactive）原样保留。
- 步骤 4 的原子性是 M1 的关键：acquisition 的逆与 outcome 的到达**同事务**，不存在「handle 给了 consumer 但逆没记上」的窗口。
- consumer 同步等待（daemon）或跨 invoke 续传（one-shot，continuation token 由 host 穿线）。one-shot 的续传形态不违反任何数学规则——论文的 iteration 本来就是界限分明的延续（Def 51 的 Maybe continuation）。

### 6.3 acquisition：论文 §6.1 与 v25 资源合同的统一

论文 §6.1：acquisition 在边界内安装记录，emission 穿出边界。v25 资源合同已有 `prepare/invoke/release/inspect` 四操作与 reservation 稳定身份。**本稿裁决：service acquisition = v25 resource**。handle 就是 reservation；`inspect` 是崩溃后对账的既定通道。这意味着：

- acquisition 的逆 = `release(reservation)`，host 原生可验证形状 + provider 回调义务的组合（§4.3/§4.4）。
- host 崩溃恢复：对每个未结算 acquisition 逆条目，用 `inspect` 对账：`known` → 重发 release；`absent` → 核销为已知不泄漏；inspect 本身失败 → 显式 unknown 债务。复用 v24/v25 的 unknown 纪律，不发明新语义。

### 6.4 跨 fiber 逆回调的排序证明（M4 的兑现）

定理（设计级，需在 gate 中证伪）：consumer C unload 执行逆账本时，若逆条目是「向 provider P 调 release」，则此刻 P 的 episode 仍开着且 capability 可读。
证明草图：C 的 ω 在整个 episode 固定（M3/Lemma 54(2)）且解析 key→P；C 进入 Unloading 仍 installed；P 的 L-Unload 前提 `¬relied(P)` 因此为假（Def 50：存在 installed 的 m 使 ω_m(k)=P）；故 P 的 accumulator 不可能先于 C 的逆执行运行。P 的进程存活由 P 的 episode 保证（§4.5 进程退出发生在逆账本穷尽后）。□
这不再是论文的假设复述——它在 host 中介模型里是**可执行检查**：gate 可以直接构造「consumer teardown 期间 provider 收到 release」的正例和「provider 提前退出」的反例。

### 6.5 状态形态与进程形态的配合

| state_kind | 进程形态 | invocation 形态 | 逆语义 |
|---|---|---|---|
| `stateless` | one-shot（每次 spawn） | 纯函数调用 | 无 acquisition 时零逆义务 |
| `cell` | one-shot + 状态在 DB cell | 读写经 host cell 操作 | `cell_restore` host 原生逆 |
| `session` | daemon（v25 §3.5.3 合同实施后） | 帧往返，多调用共享会话 | release 回调 + 进程退出兜底 |

`cell` 行是本稿对「有状态但不需要活进程」服务的标准答案：状态在 DB（coeffect reify），进程是无状态计算器。RepoPrompt 式 workspace/context 状态应该走这条路，而不是塞进 daemon 内存——这直接继承 v2 稿 cell contribution 的正确直觉，但不再假装状态必须是 JSON 行：cell 的值可以是任意可序列化结构，schema 由 key contract 约束。

---

## 7. 生命周期：十条规则的实现映射

论文 §4.3 的十规则到本稿（对照 v2 稿 §5.1，但补充 invocation 时代的精确语义）：

| 规则 | 论文前提 | 本稿实现 |
|---|---|---|
| O-Insert | 新鲜名、provision 两两不交 | install admission（事务内）；digest 版本冲突即拒 |
| O-Retire | n 存在 | catalog/编排写 retired 事实；无条件 |
| O-Remove | τ=⊤ ∧ Inactive ∧ 无子指针 | 墓碑清理，vestigial 语义按论文 Lemma 57 |
| L-Begin | Inactive(⊥) ∧ target≠⊥ | host 公平扫描发现 target/live 差异（E1–E3 假设与 v2 稿/DP6 相同），spawn 进程 + hello（v25 §3.5.3） |
| L-Iter | target=ω 且迭代出 Just | initialize 的每个 handshake/setup 帧 = 一次迭代；**每帧前重查 target=ω**（M3） |
| L-Finish | target=ω 且迭代出 Nothing | 核验 `dom(σ_n)=p_n`（M10，v2 稿没有这条）→ Active |
| L-Divert | target≠ω | hello/setup 期间 resolution 漂移：已发帧落地（M5），逆账本执行 |
| L-Raise | 迭代 raise | initialize 失败/超时/坏帧：逆账本执行，记 outcome ξ，fiber 停 Inactive(ξ) 不重试（论文：「withholds a fiber whose effect function has shown itself unsound」） |
| L-Leave | Active ∧ target≠ω | 停止提供（σ 并集剔除）——**先停新解析，再排空**；host 此后拒发新 invocation |
| L-Unload | Unloading ∧ ¬relied | M4 guard；逆账本 LIFO + 进程终止 + ω 废弃 |

quiescence、quiet 谓词、episode 边界全部按论文 Def 49/53 实现为 DB 派生谓词——不存冗余状态列，避免第二真相源。

---

## 8. Independence 纪律：跨语言世界如何满足论文 §3.1.3

这是 v2 稿用 footprint confinement 强制、但在 invocation 时代必须重新回答的问题：两个 consumer 并发调用**同一个** service，它们的 effect 可交换吗？

论文的答案结构（§3.3.2 末尾）：可交换部分由 effect 承载，顺序敏感部分由 coeffect 承载。本稿把它落成三类 key 合同：

| 类别 | 论文依据 | 规则 | 例子 |
|---|---|---|---|
| **commutative key** | Thm 40/42 + Def 39 后论文原文：「a key whose value is a table of entries added and removed independently is commutative」 | contract 声明 `commutative: true`；提供者义务：任意两操作独立（Def 39，含 outcome 不被扰动） | listener registry、route table、只读查询服务 |
| **handle-scoped key** | 论文 allocator 例：handles 不被任何操作比较时 ≃ 可按重命名关联，allocation 可交换 | acquisition 返回的 handle 是 per-consumer 子资源；对**不同 handle** 的操作视为不同 key（独立性结构性成立）；对同一 handle 的操作沿该 consumer 自己的 episode 排序（LIFO 已覆盖） | cursor、subscription、workspace session |
| **shared-mutable key** | 论文：「a key whose value is an ordered chain is not [commutative]」 | 允许存在，但消费它的组件必须声明对该 key 的 coeffect 依赖——顺序由 coeffect 机制外加（论文 §3.3.2 末：「across components a declared coefect imposes it」）；**禁止**两个无依赖关系的 fiber 并发获得同一 shared-mutable key 的写操作——interception metadata 强制降级为只读 | 全局计数器、有序 middleware 链 |

第三类的「禁止并发写」是 host 在 interception 层的强制执行：若无依赖顺序保证，independence 失败意味着跨 fiber 逆不精确——用户要求的健壮性就是在这里失守的，所以这是硬约束不是建议。contract 声明 `mutability: commutative|handle|shared`，host 按上表执行。

---

## 9. 事件系统：五模式的跨进程忠实实现

### 9.1 listener 注册

`register_listener` 是 commutative key 上的 provision effect（§4.1）——论文明确点名可交换，independence 免费成立。注册/撤销走逆账本，崩溃后监听器集合从 L-Facts 精确重建。

### 9.2 五种 dispatch

继承 v2 稿/DP5 的异步精化语义（emit/parallel/serial/bail 四者已被 DP5 的 Python 独立参照验收），全部经 host 派发、每个 listener_call 是独立 effect。v2 稿已证明这条路的正确性，不重复设计。

### 9.3 waterfall：从收窄到忠实

v2 稿红项 R5：同步 next 栈不可复刻，收窄为 acc 链传递，丢了「listener 弃权不调 next」的控制权。**在 daemon + host 中介模型下可以忠实实现**，因为 host 就是调用栈的持有者：

```text
host → L1.forward(input)
       L1 返回 {yield: input'}        ← 弃权/改造，等价于调 next(input')
host → L2.forward(input')
       L2 返回 {yield: input''}
host → L3.forward(input'')
       L3 返回 {final: out3}          ← 不调 next，栈开始回退
host → L2.backward(out3)  → out2'    ← 回程后处理，等价于 next 返回后的代码
host → L1.backward(out2') → out1'
out1' 为 dispatch outcome
```

每个 forward/backward 是独立 invocation effect（有 receipt/预算/unknown 语义）；「listener 可弃权」= forward 返回 final 而不再 yield。数学上这就是 next 栈的精确构造语义：栈帧由 host 的 effect 序列承载而非进程调用栈。代价与边界：listener 必须是 daemon（one-shot 无法接收 backward）；backward 的逆语义是 `id`（不回滚已 dispatch 的下游——waterfall 是 emission 链，§6.1 纪律）；listener 在 backward 前崩溃，该帧按 unknown 收敛，不重发。v1 可将 waterfall 标为实验性，但语义不再收窄。

---

## 10. 系统边界（论文 §6.1 的原样适用）

| 位置 | 边界内/外 | 后果 |
|---|---|---|
| DB 事实（σ/逆账本/registry） | 内 | advance 可逆，结构性 |
| host 私有 scratch、capability record | 内 | 可逆 |
| cell/声明式共享状态 | 内（已 reify） | `cell_restore` 逆 |
| 插件进程内存 | **外**（未 reify） | 进程退出即遗忘；≃ 不可观测 |
| 网络发送、共享文件系统、provider API | **外** | 不进逆账本；v24/v25 effect 的 claim/unknown/no-replay 纪律接管 |
| 模型对话历史 | 外 | 不属本系统 |

论文的两个恢复手段：withhold（v24 的 durable-before-send 纪律正是 output commit）与 compensation（若未来需要，补偿的 ≃ 更粗，**必须重证 commutation**——届时具名修订，不隐含）。

---

## 11. 崩溃矩阵与恢复

### 11.1 崩溃点（必须逐点有向量）

1. host 在 effect 事务提交前崩溃：事务回滚，effect 与逆都不存在——干净。
2. host 在事务提交后、派发前崩溃：dispatch 未发，按 v24/v25 prepared-not-sent 纪律恢复执行或 no-IO 收敛。
3. host 在派发后、receipt 前崩溃：在飞调用 unknown；provider 进程被要求**pipe EOF 自行退出**（daemon wire 活性义务）；reservation 经 inspect 对账（§6.3）。
4. provider 进程在 invocation 中途死亡：调用按 unknown/ failure 收敛，不重发；provider fiber 的 episode 结局由 reconcile 按 L-Raise/L-Unload 路径收敛；其逆账本照跑（host 原生逆不依赖进程存活）。
5. consumer 进程在等待 invocation 结果时死亡：consumer fiber 进入 teardown；in-flight 结果到达时 consumer 已死——结果落 receipt 但零投递，acquisition 逆由逆账本照常执行（M4 保证 provider 仍活）。
6. 逆账本执行中 host 崩溃：逆条目有状态机（pending/claimed/done/unknown），恢复后续跑或经 inspect 对账；**逆的执行也要幂等键化**，防止同一 release 执行两次（release 幂等是 provider 合同义务，host 端用 exactly-one claim 保证至多一次主动执行 + unknown 对账）。
7. 两侧同时崩溃：先恢复 host 侧事实，再按 3/4 收敛。

### 11.2 daemon 活性义务（v25 §3.5.3 的自然延伸）

daemon 插件必须在 host pipe EOF 后有限时间自行退出；hello 失败杀组 reap 继承 v25 冻结合同；不提供额外保活/重连——进程身份随 episode 终结而终结，重连即新 episode（新 epoch，旧 pin 全部失效——这正是论文的 names-are-atoms 纪律）。

---

## 12. 验收方向：五命题 → gate

| 命题 | 验收向量（设计，未实施） |
|---|---|
| Preservation（Thm 59） | registry 四条款（树形/provision 不交/ω total 且值在 registry/installed 链）在每个 advance 后作不变量断言；专门构造破坏每条的负例必须被拒 |
| Recovery exactness（Thm 61/Cor 62） | 交错激活两个独立 fiber（不同语言），卸载其一，断言共享状态 ≃ 等同于另一 fiber 单独运行的轨迹（≈ 语义按论文：控制字段之外逐项相同） |
| Ordering（Thm 63） | consumer teardown 期间发起对 provider 的 release 调用必达（正例）；provider 在 relied 时不得执行逆（反例：构造 guard 攻击向量，必须 deferred）；consumer 全程读同一 capability |
| Resolution coherence（Thm 64） | initialize 中途替换 provider：L-Divert 路径收回全部已执行迭代，零残留；target 不变的对照组正常 Active |
| Progress（Thm 66） | 构造 ≺ 链深度 n 的装配，断言有限步内 quiesce；构造环，断言永不激活且被报告；guard 最终释放（无死锁） |
| Confluence（Thm 73） | 同一最终装配走不同编排顺序（含中途装卸回滚）到达 ≃/≈ 相等终态；M10 违反（partial provision）的组件被排除在断言外并各有失败向量 |

跨崩溃重跑以上全部（§11 的窗口 1–7 每个叠加一遍）。多语言维度：每类向量至少一组 Python/JS/Go 三语言混合 provider/consumer。

---

## 13. 与既有资产的接口清单

| 资产 | 关系 | 具体条款 |
|---|---|---|
| v25 后端合同 v1 | **直接复用** | artifact/digest/单文件/六语言/provides=install；本稿的 component manifest 是 descriptor 的扩展不是替代 |
| v25 daemon transport v2（§3.5.3） | **前置依赖** | frame/hello/deadline 冻结合同不变；本稿的 service_invoke/forward/backward 是其上的 operation 闭集扩展，需具名 ABI revision |
| v25 资源合同 | **直接复用** | acquisition = resource；inspect 对账 |
| v24 内核 effect/advance/journal | **直接复用** | 唯一写口、claim/settle、unknown 纪律；不新增 SQL 表之外的写路 |
| v24/cordis DP1–DP6 | **参考语义与测试资产**（v25 归档裁决不变） | 生命周期解释器的 SQL 语义、五模式 dispatch 参照、公平扫描器、崩溃矩阵方法学可移植；**不继承其纯 DB 收窄**（红项 R3/R4/R5 在本稿解除） |
| Cordis v2 设计稿 | ** supersede 关系待裁决** | 本稿覆盖其 §8.4 多语言裁决与 §9.3 红项表；其论文映射主体（§2/§5/§7）仍有效 |

---

## 14. 显式边界、债务与不做

### 不做（v1）

- daemon transport 的实施（前置依赖，属 v25 后续）；因此 `session` state_kind 与忠实 waterfall 在 daemon 落地前不可验收，`stateless`/`cell` 路径不受影响。
- 多宿主/跨进程 broker 跨机部署（论文 §6.2 的 cross-process invocation 远程形态）；单机多进程是边界。
- 结构性子类型版本协商（§5.1 已裁决）；managed realm 动态重配（论文 Algorithm 7）。
- HMR 的模块级热替换（论文 §5.2.2 形态）；升级 = 排空切换 + 可选 broker 平滑（§15 模式）。
- 插件自定义逆操作类型（v1 逆闭集五类）；补偿语义（§10 末尾）。
- 沙箱。plugins 仍是批准的受信主体（v25 纪律）；interception 是能力衰减不是安全边界。

### 显式债务

- 插件回调逆的 witness 是义务非定理（论文同样）；用 gate 负例约束但不声称验证。
- 共享 mutable key 的并发写禁令依赖 interception 正确配置；错配时 independence 弱化，台账登记。
- daemon 进程泄漏（未按 EOF 义务退出）只能由 host kill group 兜底，残留窗口记入未知债务。
- 论文不覆盖 host 崩溃（其模型内 runtime 永续）；§11 的崩溃语义是 v24/v25 纪律与论文模型的**拼接**，其形式化（episode 与 claim fence 的统一）是开放的理论工作，不声称已证明。

### 最可能推翻设计的三个实验

1. acquisition 逆与 outcome 的原子事务在高并发 invoke 下成为吞吐瓶颈，迫使拆事务——一旦出现，M1 的窗口重新打开，设计需要重做。
2. handle-scoped 独立性在真实服务（如 LSP）下不成立：服务端内部有跨 handle 共享状态（如文档同步顺序），操作实际不可交换——则该服务类别必须降级为 shared-mutable，组合性收缩，需实测。
3. 忠实 waterfall 的 backward 链在崩溃窗口下无法避免重放/漏调，证明跨进程 next 栈仍然不可忠实——则退回 v2 稿的 acc 链收窄并具名。

---

## 15. 组合模式（论文 §6.2/§6.5 的应用，非内核机制）

**Service broker**：对需要滚动升级/多实现的 service key，标准模式是 broker 组件：consumer inject broker 提供的 key；backing providers 注册到 broker（注册是可逆 effect，卸载自动退注册——论文 §6.2 原文机制）；broker 按策略分发。consumer 的依赖在 provider 切换时不受扰动——这是论文 rolling update 的应用级表达，比「先破后立」的排空切换更强的可用性形态，且不需要内核新机制：broker 是普通组件。

**相互依赖分解**（论文 §6.5）：循环依赖永不激活（M7 语义），正确解法是把双向交互分解为 core + 单向 integration 组件。本稿不发明循环容忍机制；admission 报告环并拒绝建议分解方向。

**loader/编排**：声明式装配清单（entry = component ref + config + isolate/intercept/disabled）是上层编排；论文 §5.2.1 的 reconciliation 语义由 Confluence（Thm 73）背书——编排顺序自由，终态唯一。这是「组合使用」对用户最可见的形态：一份装配清单 = 一个 agent 能力包。

---

## 16. 未决裁决（需要 owner 回答）

| # | 问题 | 分叉 |
|---|---|---|
| Q1 | 实施宿主：生命周期解释器/扫描器/wire 管理落在 v25 Rust pump、独立 Python host、还是新组件？ | 决定所有实施形态；建议 Rust pump 扩展（M3 后）但需评估其当前闭集 IPC 的扩展成本 |
| Q2 | schema 归属：新事实表进 `v24_cordis` schema 的演进、新建 schema、还是 v24 内核扩展？ | v24 内核十表是冻结面，建议新建 schema；但 advance 唯一写口的归属需裁决 |
| Q3 | waterfall 忠实版是否进 v1 范围 | 依赖 daemon；建议标实验性后置 |
| Q4 | v2 稿的 supersede 程序 | 文档程序问题，按仓库惯例走具名修订 |

---

## 附录 A：论文概念到本稿的完整映射

| 论文 | 本稿 | 差异说明 |
|---|---|---|
| Γ∞（Def 32） | L-Facts + L-Host + L-Plugin 三层 | 同 Table 2 的「everything touched」 |
| witnessed effect function `E*Γ`（Def 8/37） | host 中介 operation + 同事务逆描述符 | 逆从闭包变为数据；witness 分配不变 |
| effect iterator（Def 51） | initialize 的帧序列；service 稳态不是迭代 | 迭代有界（M6）|
| accumulator φ | 逆账本（DB 行，seq DESC） | 持久化，崩溃可续 |
| coeffect context Σ（Def 22/45） | σ 事实并集（派生谓词） | 不存第二份 |
| 值 ν_k（Def 24） | capability record + provider 进程活体 | 比 v2 稿多活体；比论文少同进程对象 |
| notify/reactivity（Def 26） | 公平扫描 + target/live 派生 | 与 v2 稿/DP6 相同；延迟上界 = 扫描周期 |
| isolation/interception（Def 28-31） | scope realm + host 强制 metadata | interception 比论文更强（host 执行点） |
| ≃（Def 33） | digest+version 相等 | v1 最严实例化 |
| 十规则（§4.3） | §7 映射表 | M10 加严 L-Finish |
| 五命题（§4.4） | §12 gate 向量 | 前提是 M6/M7/M8/independence 纪律 |
| 注册原语（Def 47） | spawn_child + retire 逆 | 同 v2 稿 |
| 系统边界（§6.1） | §10 表 | emission 纪律 = v24 unknown 纪律 |
| broker/rolling（§6.2） | §15 组合模式 | 应用层模式非内核 |
| 语言独立性（§6.4） | wire ABI + reified inverse | 不要求语言提供闭包逆/Proxy——**这是本稿对论文实现要求的实质放宽**：逆是数据所以不需要闭包捕获，中介在 host 所以不需要语言层 Proxy；任何能实现 v25 后端合同的语言即一等公民 |
