# V25 历史资料存档索引

日期：2026-12-06 · 状态：**ARCHIVED / REFERENCE ONLY**

当前 V25 开发入口：[V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md)。

## 存档原则

- 原 V25 文档、代码、向量和 receipt 仅作设计/开发参考；
- 不恢复旧 M0–M3 全量路线、Python byte parity、shadow tape 或 UI/provider 兼容；
- 不将旧 M1 C2 WIP 当作已验收 owner；
- 新实现必须遵循新范围与 conformance 门槛；
- 历史 receipt 保持原样，不改写为当前验收证据。

## 文档存档

| 文档 | 状态 | 用途 |
|---|---|---|
| [Rust control pump 设计](v25-rust-control-pump-2026-11-06.md) | ARCHIVED | 历史 Rust 迁移设计与失败范围参考 |
| [Rust control pump 计划](../plans/v25-rust-control-pump-2026-11-06.md) | ARCHIVED | 历史 M0–M3 排期，不再执行 |
| [旧 execution host core](v25-execution-host-core-2026-12-03.md) | SUPERSEDED / REFERENCE | 三态、fencing、dispatch 纪律的历史输入 |
| [旧 process backend contract](v25-process-backend-contract-v1-2026-12-03.md) | SUPERSEDED / REFERENCE | line-json/process profile 的历史输入 |
| [M0 baseline 说明](../../v25/README.md) | ARCHIVED | M0 历史基线与证据入口 |

## 代码与证据存档

- Rust 实现：本地分支 `v25/m1-c2-2026-11-29`，远端 orphan 快照 `v25-code-snapshot`；
- 完整盘点：[V25 M1 代码盘点](../investigations/v25-m1-code-inventory-2026-12-05.md)；
- M0 receipt 与历史 review 保留在原位置，不作为新设计验收证据。

## 允许复用

- 已验收的规范、向量和测试方法；
- 三态、canonical、journal、process 的边界知识；
- 历史失败与偏差教训。

## 禁止复用为当前权威

- 旧计划标题或历史状态；
- 未验收 C2 WIP；
- byte parity/shadow 门槛；
- 旧物理表或旧 owner 隐含数据模型。
