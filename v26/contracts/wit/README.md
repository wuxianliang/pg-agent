# pgagent:fiber WIT 合同

版本签章：**v0-draft**（草案，不是冻结） · 适用计划：`docs/plans/v26-z1a-wit-contract-plan-2026-12-03.md` · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6.1/§6.2

## 当前 world

`fiber.wit` 定义唯一的 P0 world：

```wit
package pgagent:fiber@0.1.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

P0 是封闭 zero-import world：没有 WASI import，没有 host import，也没有第二个 export。`step` 的输入输出都是字节；envelope/outcome 的内部编码不是本 WIT 合同的一部分，归 Z2 及组合面合同裁决。

## v1.1 候选登记（非正文声明）

`invoke` / `query` 只作为后续 v1.1 候选在 `fiber.wit` 注释和本 README 中登记：

- `invoke`：host 签发的不透明 capability handle、操作标识与 payload 的受控回调候选；
- `query`：预注册只读查询 handle 的同事务快照查询候选。

它们不是 `fiber@0.1.0` 的 import；其确切编码、授权上下文、错误类型、预算和审计归属必须走合同升版，不得由实施者静默加入。

## 版本政策

1. WASI 0.2 pinned 是阶段性收缩决策；WASI 0.3 已发布这一事实不自动扩大攻击面，也不授权迁移。
2. world、canonical ABI、组件适配器、string encoding 或 core mangling 的任何升级，都必须产生新的 abi/version 向量、兼容矩阵、测试向量和回滚路径。
3. 本文件与 `fiber.wit` 在 Z2/Z3/Z4 裁决落地前保持 **v0-draft**；下游引用本草案的产出自动继承草案地位。
4. `reserved-keywords.txt` 是机制/策略倒置保留字的单一来源。它约束合同声明符号，不禁止注释中为解释分层边界而引用组合面术语。

## 机检入口

从仓库根运行：

```bash
uv run python v26/z1a/run_checks.py
```

该 harness 是 spike/合同回归检查，不是生产引擎代码。
