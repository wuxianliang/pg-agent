# v26-Z1a：WIT 合同定义 —— fiber@0.1.0 world 与 canonical ABI 锁定

日期：2026-12-03（同日按 Oracle 审查修订：探针钉死、草案签章、偏差停止条件、保留字单一来源） · 状态：**未开工** · 前置：Z0（版本统一引用 `v26/toolchain-lock.toml`） · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6（Host ABI 与 WIT world）、§3（步进语义） · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

## §1 范围与产出

**范围**：把 pgwasm 设计 §6.1 的 world 形状从设计稿插图物化为**独立、版本化、可机检的合同工件**。本 plan 只交付合同与校验证据，不写引擎代码。

**产出物**：

```
v26/contracts/wit/
├── fiber.wit                  # package pgagent:fiber@0.1.0 权威定义
├── README.md                  # 版本政策 + 演进规则
v26/contracts/abi-lock-v0.md   # canonical ABI 逐项锁定表
v26/z1a/                       # 校验 harness（spike 性质，非生产）
├── run_checks.py
└── probes/                    # wasm-tools 校验与 ABI 行为探针
```

**非目标**：不实现 execute_step；不写任何 host import（invoke/query 是 P1 增量，本 plan 只在文档里登记其预留形状，不进 fiber.wit 正文）；不做任何语言 onboarding。

## §2 合同内容要求（从设计稿提取，不得自由发挥）

fiber.wit 必须忠实于 pgwasm §6.1：

1. `package pgagent:fiber@0.1.0`，world 名 `fiber`；
2. 唯一 export：`step: func(input: list<u8>) -> result<list<u8>, string>`；
3. **P0 无任何 import**——封闭 world；invoke/query 增量以注释形式登记为 v1.1 候选，但其确切编码属于组合面 ABI 版本（r2 §5.1），不在本合同展开；
4. README 写明版本政策：WASI 0.2 pinned 是阶段性收缩决策（WASI 0.3 已发布）；world/canonical ABI/适配器的任何升级必须产生新 abi/version 向量 + 兼容矩阵 + 回滚路径（pgwasm §6.2 第 4 条）。

abi-lock-v0.md 必须逐项锁定（pgwasm §6.2 纪律——「此类细节以 wasm-tools 校验为准，逐一锁定」）：

- canonical ABI 版本与所用 wasm-tools 精确版本；
- `list<u8>` 参数/返回的内存传递布局（指针+长度）；
- `result<list<u8>, string>` 的扁平化多值返回行为——设计稿 pgwasm §6.2 已记录实测结论「callee 自分配返回区、返回单 i32 指针」；本 plan 不复述该历史工具版本号，必须用 `v26/toolchain-lock.toml` 锁定版本**复测确认或推翻**该结论，不允许照抄；
- 对齐、endianness、字符串编码假设；
- 未知 export/import 的封闭 schema 拒绝语义在装载层的含义（引擎义务的合同表述）。

## §3 里程碑与 gate

### M1：合同工件落地

| Gate | 内容 | 通过条件 |
|---|---|---|
| `v26/z1a/run_checks.py` | wasm-tools（锁定精确版本）解析/校验 fiber.wit | 退出码 0；版本不符即失败 |
| 合同自描述检查 | fiber.wit 中 export 恰好一个、import 恰好零个（机检，不肉眼） | 机检脚本断言 |

### M2：ABI 行为探针

| Gate | 内容 | 通过条件 |
|---|---|---|
| 扁平化返回探针 | 探针三要素钉死并写入 abi-lock：**方向**（host 侧 lowering 观察 + guest 侧 lifting 观察分别记录）、**工具链**（wasm-tools 精确版本引用 `v26/toolchain-lock.toml` 的 `[wasm_tools]`；wit-bindgen 伴随事实引用 `[wasm_tools.wit_bindgen]`，当前 CLI unavailable，需要 CLI 的探针路径不得开工）、**产物**（探针 component 的构建方式与 digest） | abi-lock-v0.md 每一项都有实测出处，标注工具版本与命令 |
| 规范/观察分列 | abi-lock 每项分两列记录：**规范约束**（canonical ABI 文档承诺的行为）与**实测观察**（锁定版本工具链下的行为）；「callee 自分配返回区、返回单 i32」类结论只许记为「版本 X 实测观察」，不得抄成通用 ABI 承诺 | 两列齐备，无混入 |
| 偏差条款 | 实测与设计稿记录不符时按 §4 停止条件分级处理 | 按级处理有据 |

### M3：草案签章

| Gate | 内容 | 通过条件 |
|---|---|---|
| 草案签章（非冻结） | 合同头部标 **v0-draft**——Z2/Z3/Z4 裁决落地前不冻结；签章列出 digest 的**输入文件全集**（fiber.wit、abi-lock-v0.md、reserved-keywords.txt、校验 harness 版本） | digest 输入清单无遗漏 |
| 世界形状与装载检查分责 | world 的 import/export 计数机检（本 plan）与 C1 对实际组件制品的封闭 schema 拒绝检查（C1）是两个独立验收，abi-lock 写明各自归属 | 归属成文 |

## §4 关键纪律

1. **合同是机制层的，不是组合面的**：fiber.wit 中不得出现 fiber registry/pin/episode/逆账本任何组合概念（pgwasm §9 机制/策略倒置）——world 里只有 bytes-in/bytes-out。保留字清单维护在 **`v26/contracts/wit/reserved-keywords.txt`**（单一来源，初版 = fiber_ref/episode/pin/ledger/route/target + 设计稿出现的组合概念名），机检脚本对该文件枚举的保留字做出现即红；清单本身的修改走合同升版纪律。扫描路径限定合同声明符号，不误伤注释中的引用说明。
2. spike 性质的 probes 目录不进生产路径；M3 之后本 plan 的 harness 留在仓内作为合同回归检查。
3. 本 plan 阻塞 C 线全部——但不阻塞 A/B 线（它们不消费 WIT）。

## §5 停止条件

- ABI 实测与设计稿记录存在**结构性偏差**（影响内存布局/调用约定/返回区责任归属）→ 停止，回设计稿修订 pgwasm §6.1，不得单方面「登记偏差」通过；仅数值差异（对齐字节数等）可登记偏差以实测为准。
- wasm-tools 锁定版本无法复测设计稿记录的 ABI 行为且原因不明 → 停止，登记 stopped，不猜。
- world 形状在实施中被迫引入第二个 export 或首个 import（例如发现 step 必须拆成多个入口）→ 停止升版评审，不静默膨胀合同面。
