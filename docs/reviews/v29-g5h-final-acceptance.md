# V29 G5H 最终验收（2026-12-27）

**基线：** `main` / `10cc61eb`（文档提交后更新）。  
**Oracle 裁决：** 两个技术硬阻塞（D-G5H-22、D-G5H-19）+ 三个可延期事项。

## 1. 完成判据（冻结）

```
G5H Complete =
  既有已完成能力无回退
  ∧ PASS-22（H2b 真实 listener claim/settle + 五模式）
  ∧ PASS-19（durable event binding + writer + 真实消费）
  ∧ H4 scoped 范围准确披露
  ∧ retention 删除保持关闭
```

## 2. 硬阻塞关闭

### D-G5H-22 — H2b live

- `test_harness_listener_live.py`：**28 live cases**；
- 复用 `test_g2_lifecycle_recovery` 的真实 install/activation 链生成 `listener_call` 子行；
- 用 `v29_runtime` 登录，`HarnessListenerDriver` 经 `advance_v2` claim → settle；
- 五模式（emit/parallel/serial/bail/waterfall）各一条成功，`serial` 额外 error/unknown；
- 多 listener 顺序/停止仍由 `test_harness_listener_coordinator` 26 cases 覆盖。

### D-G5H-19 — durable binding

- migration **21**：`harness_event_bindings` + `harness_bind_event(bytea)` + `harness_read_binding(bigint)`；`g5h = 1–5,7–21`，probe **22**；
- `HarnessBindingWriter/Reader`（16 unit cases）；
- `test_harness_binding.py` **17 live cases**，含 `HarnessBindingReader.inverse_event_binding` 从持久化行读回真实 attempt；
- 历史无绑定事件读取返回 `found=false`，不伪造。

## 3. 可延期事项（明确披露）

| 项 | 状态 |
|---|---|
| H4 V25 lane | scoped：ok lane 有真实 `NativeOwnerExecute` 证据；timeout/crash/unknown 仅本地 transport + session |
| D-G5H-14 | 保持 claim-first；claim 失效后不 exact replay |
| retention 删除 | 继续关闭，等 owner freeze |
| H2b 多 listener 严格顺序 | live 只覆盖单 listener/模式；顺序由单测覆盖 |

## 4. 回归证据

| 测试 | 结果 |
|---|---|
| `g5h` / `g8s` accept | 两轮 `probe=22 cleanup=pass` |
| binding | 17 live + 16 unit |
| listener | 28 live + 22 unit + 26 coordinator |
| cleanup/episode/harness registry | 112 / 108 / 250 |
| H2a/H3/H4 既有 | 未回退（本轮仅文档与 21 注册） |

## 5. 结论

**G5H 在两个硬阻塞关闭、范围限制披露的前提下完成。**  
不声称 production activation；不声称 H4 全 lane；不声称 retention 可用。
