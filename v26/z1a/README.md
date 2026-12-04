# v26-Z1a — WIT / canonical ABI 合同 harness

日期：2026-12-04 · 计划：`docs/plans/v26-z1a-wit-contract-plan-2026-12-03.md` · 签章：`v0-draft`

本目录承载 Z1a 的校验 harness 与探针证据。合同工件在 `v26/contracts/wit/` 与 `v26/contracts/abi-lock-v0.md`；本 plan 不交付生产 execute_step、host import 或语言 onboarding。

## 交付物

| 路径 | 作用 |
|---|---|
| `v26/contracts/wit/fiber.wit` | `pgagent:fiber@0.1.0` 封闭 world，唯一 export `step` |
| `v26/contracts/wit/README.md` | WIT 版本政策与演进规则 |
| `v26/contracts/wit/reserved-keywords.txt` | 保留字扫描单一来源 |
| `v26/contracts/abi-lock-v0.md` | canonical ABI 逐项锁定表，规范约束与实测观察分列 |
| `v26/z1a/run_checks.py` | wasm-tools 校验、组件构建、host ABI 探针、封闭 schema 负例与 digest manifest gate |
| `v26/z1a/probes/` | 探针源码与 WIT 输入 |
| `v26/z1a/probes/artifacts/` | 经 digest manifest 登记的证据；`host_probe` Mach-O 构建缓存被精确 ignore，不属于证据 |

## 正式 gate / 日常复跑

历史 plan 命令为 `uv run python v26/z1a/run_checks.py`。日常复跑使用 frozen 口径，避免外层 uv 因本机索引配置改写 `uv.lock`：

```bash
uv run --frozen python v26/z1a/run_checks.py
```

退出码 0 且 stdout 末行 `RESULT PASS` 为通过。harness 只使用 `v26/toolchain-lock.toml` 锁定的 wasm-tools 1.263.0，不依赖缺席的 wit-bindgen CLI。每次运行会重建探针组件和本机 host probe，重算 digest manifest；`host_probe` 二进制是本机构建缓存，不提交。

## 证据边界

- 探针方向是 guest export/lift；不覆盖 guest import/lower。
- 探针组件采用 modern standard32/`cm32p2`；legacy glue 名只作为反面对照。
- post-return no-op 只适用于 fresh-instance spike 策略，不是生产 allocator/post-return 合同。
- `component targets` 不是封闭 schema equality；C1 必须自行枚举 artifact component type 并精确拒绝未知 export/import。

收尾矩阵与偏差台账：
- `docs/reviews/v26-z1a-wit-contract-conformance-matrix-2026-12-04.md`
- `docs/reviews/v26-z1a-wit-contract-deviation-ledger-2026-12-04.md`
