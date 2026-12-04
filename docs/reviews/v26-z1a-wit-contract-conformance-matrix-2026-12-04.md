# v26-Z1a WIT contract — conformance matrix

更新：2026-12-04。实施范围：`v26/contracts/wit/`、`v26/contracts/abi-lock-v0.md`、`v26/z1a/`。合同签章为 `v0-draft`。

正式 gate：`uv run --frozen python v26/z1a/run_checks.py` 于 2026-12-04 复跑 **exit 0**；stdout 末行 `RESULT PASS`。digest manifest 聚合值：`d3a0e3a6351aea1a20bf212b8685f71621c10dd0c192c4c5b48c9ef4fe618871`。

| 合同要求 | 实现与当次证据 | 结果 |
|---|---|---|
| `fiber.wit` 为 `pgagent:fiber@0.1.0` 封闭 world | 唯一 export `step: func(input: list<u8>) -> result<list<u8>, string>`；无 import | PASS |
| WIT 版本政策与保留字单一来源 | `contracts/wit/README.md` 与 `reserved-keywords.txt` 存在并被 gate 机检 | PASS |
| ABI 逐项锁定成文 | `abi-lock-v0.md` 含 v0-draft、规范约束/实测观察两列、digest 输入全集机器块 | PASS |
| 使用 Z0 锁定 wasm-tools | harness 从 `v26/toolchain-lock.toml` 读取 wasm-tools 1.263.0；不依赖 wit-bindgen CLI | PASS |
| 组件可构建、可打印、可校验 | `step-core.wasm` / `step-component.wasm` 构建并进入 digest 输入 | PASS |
| canonical ABI step 形状实测 | export `(param i32 i32) (result i32)`；输入 `(ptr,len)`；result flatten 超 1 后返回单 i32 pointer | PASS |
| result variant 内存布局实测 | 12 字节布局：offset 0 discriminant、4 payload ptr、8 payload len；小端 UTF-8 | PASS |
| host probe 证据 | `host_probe.c` 编译执行；`host-probe.json` 纳入 digest；Mach-O `host_probe` 只是本机缓存且精确 ignore | PASS |
| 封闭 schema 负例 | extra-export probe 的 `component targets` exit 0，extra-import probe exit 1；两结果纳入 `closed-schema-probes.json` | PASS |
| digest 输入全集 | 24 项输入全部存在、UTF-8/LF 或二进制规则按 harness 处理；manifest 聚合值与 abi-lock 记录一致 | PASS |
| SQL_LOAD_ORDER | 未新增 SQL | N/A |

## 非目标确认

未实现 execute_step；未添加 host import；未做 Swift/Rust onboarding；未把 spike glue 当生产 glue。Z1a 只冻结 v0-draft 合同与探针证据。
