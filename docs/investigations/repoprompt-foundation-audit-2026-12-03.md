# RepoPrompt CE Foundation 依赖审计 —— embedded-wasm 路线覆盖率量化

日期: 2026-12-03 · 审计器: `v26/audit/foundation_audit.py`(可重跑) · 数据: `v26/audit/per_file.csv`
关联: spike `v26/spikes/swift-embedded-component/`、设计 r2 §15.3

## 审计问题

Embedded Swift 无 Foundation。repoprompt-ce 库代码(~316k LOC, 24 个 target)中
多少能在「替换 Foundation 值类型」的成本内迁移到 embedded-wasm fiber body?
多少因 IO/平台耦合必须走 process-body 或重构?

## 方法

逐文件静态分析: import 清单 + Foundation 符号命中 + POSIX/IO 符号命中 + 语言子集风险,
按迁移决策树分层(E0 无依赖 / E1 仅值类型 / E2 IO 耦合 / E3 平台框架),**LOC 加权**,
并抽样人工核对分类器准确性(结论: 分类器在 E1 方向可信, E2/E3 边界有交叉需正交解读)。

## 核心数字

```
库总 LOC:                        316,367   (488+44+74+160 = 766 文件)
─────────────────────────────────────────────────────────────
E0+E1 原始可移植层:               138,420   (44%)
E0+E1 扣除 IO target 依赖闭包:    110,604   (35%)  ← 严格口径
E3-shimable 中实质 E1 级:         +29,220        (Darwin/CryptoKit import 近于残留、
                                                 无 POSIX 使用, 人工核对属实)
─────────────────────────────────────────────────────────────
embedded 路线现实覆盖率:           ~140,000   (44%)
  另 E3-shimable 含 POSIX 部分:    ~65,000   (20%) —— process-body 天然适配,
                                               shim 后部分可入 embedded
```

### 关键 target 分层

| target | LOC | E0+E1% | 判定 |
|---|---|---|---|
| WorkspaceContext | 92k | 39% | 混合: 搜索/路径/上下文计算可移植; 25k 单文件 megatile(Combine+CoreServices)深陷平台 |
| DomainRuntime | 58k | 71% | **最佳大件** —— 领域逻辑主体可移植 |
| AIContracts / WorkspaceCore / Instrumentation / HTTPProviders | ~12k | 100% | 纯契约, 全可移植 |
| CodeMapCore | 13k | 70% | **首要候选** —— tree-sitter C interop 是主要未知 |
| RegexCore | 2.3k | 83% | **首要候选** —— PCRE2 C interop |
| FileSystem / Persistence / Process | 45k | 13-16% | IO 本体 —— process-body 正当公民, 不进 embedded |
| MCPCore | 22k | 10% | 宿主编排逻辑 —— 不搬 |
| VCS / SecureStorage / SettingsCore | ~25k | 22-37% | 平台/IO 耦合, 逐案 |

## 三个决定性发现

**1. shim 面非常小 —— 6 个类型覆盖 ~95% 命中。** E0/E1 文件的 Foundation 值类型使用剖面:
UUID 2082 hits(压倒性多数)、Date 355、Data 337、URL 141、NSRange 74、JSON 67、
CharacterSet 34、NSRegularExpression 19, 其余个位数。
**迁移 shim 的工程量是 bounded 的**: UUID(16 字节值类型, 纯 Swift 重写 ~100 行)、
Data(= [UInt8] 封装)、NSRange(Range 转换)、ISO 日期(Int64 时间戳 + 格式化)、
JSON(序列化可以上移到 wire 边界由 host 做, 或 vendor 纯 Swift JSON)。
CharacterSet 最重(unicode 表), 但 embedded SDK 自带 libswiftUnicodeDataTables,
且实际命中只有 34 处 —— 逐点重写可行。

**2. 平台耦合的大头是「可 shim 的浅耦合」。** E3 的 136k LOC 中:
Darwin 65k / CryptoKit 62k / OSLog 31k(文件多重重叠计数) —— 人工核对证实:
CryptoKit 用法 100% 是 `SHA256.hash` 摘要(vendored C SHA256 ~200 行替换);
Darwin import 大量近于残留(抽查 2k 行文件零 POSIX 调用);
OSLog 换 logging facade 即可。
**真硬耦合**(Combine 33k / CoreServices 31k / Security 3k)只有 ~42k LOC, 
集中在 WorkspaceContext 的 megatile 与文件系统监听层 —— 那些本来就不属于计算核。

**3. 迁移的颗粒度陷阱: 单文件 megatile 与依赖闭包。** `WorkspaceFileContextStore.swift`
单文件 24,950 行(占 target 27%), 混合 Combine 反应式 + CoreServices + 上下文存储逻辑 —— 
它不进 embedded, 但它内部的纯计算片段(上下文组装/裁剪/打分)可能是业务上最想搬的。
结论: **不能按 target 整体搬, 要按文件甚至按类型/函数切片搬**。
同时 44 个 E1 文件(27k LOC)import 了 FileSystem/VCS/Persistence —— 
依赖闭包决定它们实际需要 IO 能力注入重构, 不是纯 shim。

## 对搬迁路线的精确含义

```
第一批 (embedded, 高置信):     RegexCore + CodeMapCore + DomainRuntime 计算核
                              ≈ 40-50k LOC, shim 成本 bounded, 前置是 C interop 验证
第二批 (embedded, 中置信):     WorkspaceContext 中搜索/路径/codemap-overlay 切片
                              ≈ 35k LOC, 需先做依赖解耦(把 IO 调用挤压到切片外)
process-body 正当公民:         FileSystem/VCS/Process/Persistence ≈ 45k LOC
                              —— 它们就是 IO, 不需要伪装; process body 是设计内形态
不进插件系统:                  MCPServer/MCPCore(宿主角色)、SecureStorage(Keychain)、
                              UI/app shell(596k, 本来也不在审计范围)
```

## 残留不确定性

- embedded 语言子集约束未全面扫描(本审计测了 existentials/reflection 命中率低,
  但 `Codable` 合成的迁移成本、泛型 specialization 体积膨胀未量化 —— 编译实测才知道)
- tree-sitter/PCRE2 静态链接进 wasm 未验证(纯 C, 低风险, 但是第一个真实插件的前置)
- Combine 耦合的 42k LOC 中可能有反应式逻辑对宿主编排有价值, 不在 embedded 讨论范围
- hard_io 符号表基于正则, 存在小比例误报/漏报(抽查修正后估计 ±3% 以内)

## 复跑

```bash
python3 v26/audit/foundation_audit.py     # 重生成 per_file.csv + 汇总表
```
