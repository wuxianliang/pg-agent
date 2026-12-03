# v26-Z2：E2 envelope 序列化格式 spike —— CBOR vs canonical JSON 裁决

日期：2026-12-03（同日按 Oracle 审查修订：gate 二值化、规范 profile 锁定、混合候选定义、bit 一致≠规范符合的警示） · 状态：**未开工** · 前置：Z0（工具链版本统一引用 `v26/toolchain-lock.toml`） · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6.2（envelope 格式待定 + canonical 化必填）、§14 E2；`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md` D2（重放自包含义务） · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

**这是 spike：产出是裁决 + 证据，不是生产代码。spike 的成功可以是否决某个候选格式。**

## §1 为什么这个裁决必须现在做

envelope 是组合面与 fiber 之间唯一的字节通道，其内部序列化格式横跨合同全部内容：feed 输入、outcome、invoke/query 载荷、receipt hash 输入、golden vector。pgwasm §6.2 已定纪律「canonical 化必填：键序确定、无浮点模糊、NaN 规范化」，但 CBOR vs canonical JSON 未决。**改动越晚越贵**：C6 golden vector、D2 之后的一切迁移负载、receipt hash 链全都锚定在这个格式上——一旦冻结后更换，全部重放证据失效。

## §2 裁决维度（验收矩阵的骨架）

| 维度 | 具体问题 |
|---|---|
| canonical 唯一性 | 同一逻辑值是否恰好一个编码？键序/整数宽度/浮点/NaN/Unicode 规范化各自如何处理？ |
| 多语言可实现性 | Rust / Swift / JS-TS / Python 四语言是否有成熟 canonical 实现？Swift（repoprompt 主体语言）的 Foundation 外依赖成本多大？——**这是关键路径维度** |
| 确定性可证伪性 | 能否构造「两实现输入同逻辑值、输出不同字节」的反例？反例越难构造越好 |
| 体积与编解码成本 | 典型 envelope（codemap 分析输入级别）的字节数与 µs 级基准——只作参考维度，不作为决定性依据 |
| schema 演进 | 增删字段、版本标记、未知字段拒绝语义 |
| 可调试性 | 审计/排障时人读成本（次要维度） |

候选：CBOR（+ deterministic encoding 规则，RFC 7049/8949）、canonical JSON（键序固定 + 数字受限子集）、或两者混合（逻辑 JSON 模型 + CBOR 物理编码）。**不允许发明第三种自定义格式。**「混合」若要进入对照，必须在 M1 前给出精确定义（逻辑模型、物理编码、canonical 化规则各自取自哪一边），否则按两候选对照。每个候选先锁定**规范 profile**：输入域（哪些类型/值域合法）、预期字节（规范导出的 canonical 样本）、拒绝语料（非法输入枚举）、不支持的数值与 Unicode 策略、重复键处理——profile 是评分的尺子，没有尺子的候选不可比。

## §3 里程碑与 gate

### M1：候选实现矩阵

| Gate | 内容 | 通过条件 |
|---|---|---|
| 双语参考实现 | Rust + Swift 各自实现两个候选的 canonical 编码器（最小自足，不用外部服务） | 四组合都能编/解码测试语料 |
| Swift 可行性取证 | Swift 侧实现记录：依赖了什么、Foundation 用到什么、能否在 Embedded/wasm 约束下编译——**此证据直接喂给 D1 spike** | 证据成文 |

### M2：确定性反例攻击

| Gate | 内容 | 通过条件 |
|---|---|---|
| 边缘语料 | 浮点（含 -0.0/NaN/Inf/次正规）、整数宽度边界、Unicode（NFC/NFD/组合字符）、键序、嵌套深度、大整数——每类至少一个用例 | 语料入库 |
| 跨语言 bit 一致性 | 同一逻辑值，Rust 与 Swift 实现输出比对 | **矩阵填满 + 每个漂移有根因**（库行为/规范歧义/语言限制），空根因才算未过——零漂移不是通过条件：发现漂移后裁决可以选择「禁止该值域」或换候选，这正是 spike 的产出 |
| 规范符合性（独立于一致性） | **bit 一致只证明两实现互相同意，不证明符合规范**——每个候选的核心语料必须与规范 profile 导出的预期字节比对 | 一致性与规范符合性两矩阵分别成文 |
| 反例构造尝试 | 主动构造 canonical 破坏（重复键、非规范浮点、宽度溢出） | 每候选的拒绝/接受行为成文 |

### M3：裁决成文

| Gate | 内容 | 通过条件 |
|---|---|---|
| `v26/designs/envelope-format-decision-v1.md` | 裁决 + 证据 + 维度矩阵 + canonical 化规则全集（键序/数字/NaN/Unicode/深度上限）+ 未知字段拒绝语义 + 版本演进规则 | 文档冻结 |
| golden vector 首版 | 3–5 个固定 envelope 样本 → 固定字节 → 固定 digest，双语一致 | digest 入库，供 C6 冻结引用 |

## §4 关键纪律

0. **证据单元格四态**（roadmap 总则 3）：pass / fail（有效否决证据）/ not-applicable（有证据）/ missing——只有 missing 算未过。
1. **裁决文档必须给出失败重审条款**：什么证据出现时必须重开裁决（例如 Swift wasm 侧 canonical 实现被证不可行）。
2. 本 spike 不裁决 envelope 的**逻辑字段**（那是 Z1b logical-schemas 的事），只裁决**物理编码**。
3. 体积/速度数字必须附语料形状、机器、编译选项，按 pgwasm §11 的数字纪律登记——外推禁止。
4. spike 代码放 `v26/z2/`，不进生产路径；golden vector 本身（数据，非代码）升格为合同工件进 `v26/contracts/`。
5. Rust/Swift 等工具链版本不在本 plan 自封；证据表统一引用 `v26/toolchain-lock.toml` 的键，并附该键验证命令的实测输出摘要。

## §5 停止条件

- 两候选都无法在 Swift 侧实现 canonical 一致性 → 停止并上报：这是 repoprompt 迁移路线的承重问题，与 D1 spike 证据合并评审，不得降级为「Swift 特殊处理」。
- canonical 化需要发明的规则超出候选格式本身的规范范围 → 停止，说明候选选择错误而非继续打补丁。
