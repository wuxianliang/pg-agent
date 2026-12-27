# V29 G5H H2a 收口（2026-12-27）

**状态：** H2a scoped closeout。**不是** H2b/H3/H4 gate PASS。  
**LoopX goal：** `v29-g5h-g0`；**基线：** `main` / `41774243`。  
**范围：** tool_call dispatch + protocol + gateway + composition + 三语 live G5 + 负例 + 幂等。

---

## 1. 结论

**H2a 在其声明范围内完成：** C17/Rust/MoonBit 三语都能经真实 G5 返回同一 Harness response；gateway 只接受 `tool_call`，对 listener/model/陈旧 claim 零执行；负例与幂等钩子有机器证据。

**H2b 仍被 listener writer 接缝阻塞**（A+ 拆分时的 P2 前置），不在 H2a 内。

## 2. 交付

| 项 | 证据 |
|---|---|
| protocol | `v29/runtime/harness_protocol.py`，759 cases |
| gateway | `v29/runtime/harness_gateway.py`，1028 cases |
| composition | `v29/runtime/harness_composition.py`，620 cases |
| idempotency | gateway slot hooks，406 cases |
| 三语 live G5 | C17 1,112 B / Rust 4,230 B / MoonBit 11,303 B，同一 37 B 输出 |
| 负例 | invalid_response、guest_trap live；listener/stale/recorder 单测 |
| 引擎 | 当前 `runtime_manifest` 为 Wasmtime **52.0.1**，非 H0 假设的 44 |

## 3. H2a 退出清单

| 条件 | 状态 |
|---|---|
| C17/Rust/MoonBit 解析同一 request | 通过 |
| 同一业务向量产生相同规范化结果 | 通过（37 B 相同） |
| 两轮 clean build | 通过（三语各自一致） |
| 真实 G5 admission→receipt | 通过（三语各自） |
| guest/native envelope 分层 | 通过（协议与 G5 闭集分离） |
| ENV 正负例 | 通过（30/30，部分边界留 admission/gateway） |
| 联合身份验证 | 通过（gateway claim 校验；真实 Cordis 行绑定仍属 H3） |
| receipt ↔ attempt 关联 | **部分**：G5 receipt 已有，Host attempt 事件未接（H3） |
| disposition 映射 | 通过 |
| 无重复 settlement / 无自动重发 | 通过（unit + negative） |
| stale/ACL/rollback/crash | 通过（单测 + live 负例） |
| tool 与 listener 分别验证 | tool 通过；listener 移交 H2b |
| G5/G3/G4 回归 | 通过 |

## 4. 未闭合

| ID | 项 | 影响 | 责任 |
|---|---|---|---|
| R1 | gateway 幂等跨进程仍靠事件层 | 崩溃窗口可能重复执行 | H3 |
| R2 | `step_execution_id` 未穿过 invoker 接口 | receipt↔attempt 关联不完整 | H3 |
| R3 | listener writer 接缝未获准 | H2b 不能启动 | H2b |
| R4 | D-G5H-14 claim-first replay | claim 失效后无历史 replay | H2b/H3 裁决 |
| R5 | engine 52.x 与 H0 44 假设 | 文档已改，证据链需持续记录 | 已完成（D-G5H-17） |

## 5. 建议

1. H2b 先解决 listener writer 接缝，再做五模式。
2. H3 接 Cordis claim/episode 与 receipt 关联，并补真实 debt writer。
3. 不把 H2a 的 tool 证据当作 listener 或 process 证据。

**本文件不是 gate PASS；H2a 完成仅指其声明范围。**
