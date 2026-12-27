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

---

## 6. R1 后续里程碑状态（2026-12-27，不覆盖上文结论）

**里程碑：** `v29-g5h-r1` — Durable S1 tool dispatch idempotency（G5H 之后的独立里程碑，**不是** production activation，也不改变本节上文的 G5H 结论）。

| 项 | 结果 |
|---|---|
| R1 幂等核心（默认 fail closed / 唯一 `fresh` / 单事务 T2 / 每 attempt `execute_step` 恰好 1 / replay 只读 `effects.outcome`） | **PASS**（17/18 矩阵行，真实 PG 18.4 + 真实 `execute_step`） |
| R1-18（C17 全故障 + Rust/MoonBit committed lane） | **BLOCKED**：缺 C17 `denied`/`timeout`/`unknown` fixture 与 committed lane 资产（`v29/tests/fixtures/**` 无 component） |
| 核心 gate | migrations（`applied=1..5,7..21`、`probe=22`）、protocol 759、gateway 1089、composition 620、idempotency 433、negative 185（`not_implemented=0`）、attempts 306、attempts_live 127、dispatch 209、dispatch_repro `--expect=fixed` 43 全 exit 0；`dispatch_live` exit **2**（17 PASS / 1 BLOCKED） |
| Stage 回归 | 15/17 exit 0；`test_harness_lifecycle.py`（过期迁移断言 19→21）与 `test_harness_process_v25_live.py`（离线 cargo）为红，二者均非 R1 改动所致 |
| 提交 | **未提交、未推送**：stage 红灯 + R1-18 BLOCKED，提交条件不成立；已拆 R1-FIX-01..04 |

**明确未完成：** R1-18 fixture provisioning；observe 执行路径；inverse/teardown 真实 Cordis authority；H4 timeout/crash/unknown lane；§14 G8-S 联合接口；`RuntimeWorker`/driver 的 harness 接线与 production activation。

**状态边界（不得被后续文档覆盖）：**

- `D-G5H-06` 仍 `open（正式裁决）`；`D-G5H-14` 仍 `documented`（R1 的 replay 规则是其实现约束，不是关闭）。
- HM §24 的 H1–H4 退出表仍全部 `PENDING`；R1 不关闭任何 H 阶段。
- 本节的 R1 状态不改变上文（§1–§5）对 G5H 的既有验收结论，也不把 G5H 标为“全绿”。

**证据：** `docs/reviews/v29-g5h-r1-review.md`、`docs/reviews/v29-g5h-r1-closeout.md`、`docs/reviews/v29-g5h-r1-00-transaction-audit.md`、`docs/reviews/v29-g5h-conformance-matrix.md` §R1、`docs/reviews/v29-g5h-deviation-ledger.md` §R1。

---

## 7. R1 最终状态（R1-FIX-04 收口，2026-12-27）

> §6 保留首轮（FIX 前）状态作为历史：R1-18 BLOCKED、stage 2 红、提交 withdrawn。R1-FIX-01/02/03 关闭后，最终状态如下。

| 项 | 结果 |
|---|---|
| R1-01..R1-18 | **18/18 PASS**（真实 scratch PostgreSQL 18.4 + 真实 `pgagent_wasm.execute_step`） |
| `test_harness_dispatch_live.py` | **exit 0**，`pass=18 fail=0 blocked=0`；证据 `v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json` |
| R1-18 committed lane | 8 lane（C17 6 + Rust + MoonBit）全部由 committed `v29/tests/fixtures/harness_dispatch/build.py` + `manifest.json` 构建，`digest_match=True`；normal 三语言真实 `succeeded` 且 `output_digest` 相同；timeout 为真实 SQLSTATE 57014；重复请求零二次执行 |
| fixtures gate | `test_harness_dispatch_fixtures.py` exit 0，246 cases |
| 核心 gate（16） | migrations（`1..5,7..21`、probe 22、cleanup pass）、dispatch_repro `--expect=fixed` 43（A1–A9）、protocol 759、gateway 1089、composition 620、idempotency 433、negative 185（`not_implemented=0`）、inverse 827、teardown 1624、process 51、binding_unit 16、attempts 306、attempts_live 127、dispatch 209、dispatch_live 18/18、dispatch_fixtures 246 —— 全部 exit 0 |
| Stage 回归（13） | binding 17 / registry 250 / **lifecycle 138 live** / crash 115 / attempt 3242 / debt_unit 139 / listener 22 / listener_live 28 / listener_coordinator 26 / process_live 17 / process_session 25 / process_v25 11 / **process_v25_live 2** —— 全部 exit 0 |
| FIX-01 | lifecycle 19→21 断言修复；exit 0，138 live |
| FIX-02 | committed fixtures + controlled build entry；R1-18 由 BLOCKED 转 PASS |
| FIX-03 | offline cargo 依赖闭包补齐（仓库外缓存）；process_v25_live exit 0 |
| Review verdict | **ACCEPT**（`docs/reviews/v29-g5h-r1-review.md` §8–§9） |
| 提交 | 单里程碑 commit `v29: enforce durable S1 dispatch idempotency`；`git push origin main`（结果见交付回复） |

**状态边界（不变，不得被后续文档覆盖）：**

- R1 是 G5H 之后的独立里程碑，**不是** production activation；不改变 §1–§5 的 G5H 结论。
- H1–H4 退出表仍全部 `PENDING`；R1 不关闭任何 H 阶段。
- `D-G5H-06` 仍 `open（正式裁决）`；`D-G5H-14` 仍 `documented`；R1 的 replay 规则是其实现约束，不是关闭。
- 剩余风险（live G5 host library provisioning、`run_stream_state` 无生产 writer、A5-P grant、全局 advisory lock 吞吐、worker 未接线、canonical replay 约束）见 closeout §9.5。

**最终证据：** `docs/reviews/v29-g5h-r1-closeout.md` §9、`docs/reviews/v29-g5h-r1-review.md` §8–§9、`docs/reviews/v29-g5h-conformance-matrix.md` §“R1 最终验收”、`docs/reviews/v29-g5h-deviation-ledger.md` §R1。
