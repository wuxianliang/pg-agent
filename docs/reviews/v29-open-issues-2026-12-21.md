# V29 G0–G4 遗留问题清单

日期：2026-12-21。基线：`9465c07`。
性质：**汇总文件**，不是新证据。每条都出自现有 deviation ledger / conformance matrix 的现行记录；§6 单列"记录可能已过期"的条目，并给出依据——那里只是标注，不做重新裁决。

## 0. 一页概览

| gate | 现行结论 | 主要遗留 |
|---|---|---|
| G0 | candidate freeze，未签认 | D1、D2、D4–D10（D3 是 closed_artifact，不抵消 D1/D10） |
| G1 | skeleton 有证据，**不是 gate pass** | 继承 D2、D4–D10；G1-R 另有 4 条 open |
| G2 | **G2 is not closed** | 22 行中 2 pass / 2 partial / 11 not_run / 7 not_applicable；6 个 §4e.1 park；D-G2-10/14/15/17/18 仍 open |
| G3 | 23 gate / 881 例、aggregate 19/19 全绿，**计划未完全满足** | D-G3-01a open（第 5 次复核 2026-12-21 仍判 reject；第六候选进行中）；R2/F7 停放；10 行变异未见证 |
| G4 | S0–S3 绿，带明确 scope 限制 | D-G4-03…08 六条 open |

---

## 1. G0 遗留（`docs/reviews/v29-g0-deviation-ledger.md`）

| id | 状态 | 遗留问题 |
|---|---|---|
| D1 | open | 五份合同、artifact sets 与评审记录仍是 candidate，未经 owner 签认 → 不能声称 freeze 生效。注：`docs/plans/v29-personal-governance-reset-2026-12-16.md` 已把签认仪式从执行门槛降级，freeze index 仍是技术一致性的参照（见 G2 ledger §3） |
| D2 | open_partially_reduced | G0 vector corpus 仍 `executable: false`、无 v29 runner、`ES-CANON-001` golden bytes 未 pin。G1-R 之后 5 条 closed vector 可执行通过，其余 43 行仍 not_run |
| D3 | closed_artifact | exact SQL 缺口已补（34 个 `CREATE FUNCTION` = 32 public + 2 helper）；**仍是 candidate**，不含 owner approval、PostgreSQL parse 或 migration 执行 |
| D4 | open | V25 vendored 源只有目录边界，逐文件 path/digest 清单未补 → 不能防止未审核源码进入 |
| D5 | open | 参考资产的 digest baseline 仍是 working-tree candidate，未在干净提交上重算 |
| D6 | open | JS/TS zero-import 未解决 → G6 风险 |
| D7 | open | W9 committed-branch 只是证据，不是定理 → G0/G8 还要收 COMMIT-in-flight 证据 |
| D8 | open | G3 的平台 / owner-child UID / trusted-root 方案未选定 → script/process profile 不能默认开放 |
| D9 | open | G0–G8 的 receipt/coverage 只有 v0 框架，逐 gate 的 JSON Schema 与示例未完全展开 |
| D10 | open_reduced | `validate_g0_artifacts.py` 只做了静态检查；G0 层没有 runtime vector / migration / live PG execution 的实跑 |

---

## 2. G1 遗留（`docs/reviews/v29-g1-deviation-ledger.md`、`v29-g1-r-deviation-ledger.md`）

### 2.1 继承 G0 的 open 条目（G1 明确**没有**关闭任何一条）

| id | 状态 | 对 G1 的意义 |
|---|---|---|
| D2 | open_partially_reduced | 阻塞任何 vector-pass 声明 |
| D4 | open | 阻塞 vendoring 或执行 V25 源码 |
| D5 | open | 字节匹配期间不阻塞；一旦漂移则阻塞 |
| D6 | open | G1 内不阻塞；G6 风险 |
| D7 | open | G1 内不阻塞；仍是证据不是定理 |
| D8 | open | G1 内不阻塞；平台/UID/trusted-root 未选 |
| D9 | open | 阻塞 G1 closeout，直到 §10 schema 在 `test_contracts.py` 内校验通过 |
| D10 | open_reduced | 阻塞 live G1 half；`0006` 与 G2–G8 未执行 |

另：`G1-DEFAULT-ACL-001` 在 candidate 层被 A+C 修复路径取代，属于历史接受项。
§5「Non-closure statement」：**本 ledger 没有任何一条被关闭**。

### 2.2 G1-R 特有遗留（`v29-g1-r-deviation-ledger.md` §2）

| id | 状态 | 遗留 |
|---|---|---|
| G1R-DEV-01 | open_owner_signoff | G1-R candidate 未 owner 签认 |
| G1R-DEV-04 | open | G1-R 未创建 `schema_v2.sql` / version 7 executable artifact（留给 G2） |
| G1R-DEV-05 | open | G1-R receipt v3 仍沿用 G1 的 5/8/35 vector partition |
| G1R-DEV-06 | open | Cordis 四个 Protocol 只有类型骨架，没有 G2 command 实现 |
| G1R-DEV-07 | open | session G1-R structural profile 仍在检查 inert runtime 文件（G4 实现时替换） |

RP-07R 补充：scratch-cluster 的路径硬化（`_write_private_json` 之外的广泛路径）仍是 residual hardening work。

---

## 3. G2 遗留（`docs/reviews/v29-g2-conformance-matrix.md`、`v29-g2-deviation-ledger.md`）

**G2 is not closed.**

### 3.1 覆盖行（22 行：2 pass / 2 partial / 11 not_run / 7 not_applicable）

| 行 | 结果 |
|---|---|
| G2-INVERSE-TEARDOWN | pass |
| G2-RECEIPT-COVERAGE | pass |
| G2-COMMAND-API | partial |
| G2-LIFECYCLE-DEBT | partial |
| G2-PIN-COEFFECT | not_run |
| G2-EVENT-MODES | not_run |
| G2-SCANNER-DRIVER | not_run |
| G2-CONCURRENCY-BYPASS | not_run |
| G2-PORT-PROTOCOLS | not_run |
| G2-PARK-SUCCESSOR-READY、-SUCCESSOR-CREATION、-DELIVERY-COMPLETION、-DEBT-MATRIX、-EXTERNAL-INVERSE、-FRESH-INSTALL（6 个 §4e.1 park） | not_run |
| G2-NC-01…07（§3 非承诺） | not_applicable |

> 六个 park 的归属：`successor_ready` / `successor_creation` 等属于 G4 权威；`delivery_completion` 缺 delivery declaration；`cleanup/compensation/settlement/delivery` 缺 producer；`external_inverse_link` 缺 trusted effect-observation 绑定；`execution_fresh_install_admission` 被 chat_tool 策略拒绝。

### 3.2 仍 open 的 G2 偏差

| id | 级别 | 遗留 |
|---|---|---|
| D-G2-10 | C | 已提交 `command_install` 的 replay 返回的是"由存储响应改写 disposition 后的规范字节"，不是原提交响应逐字节；需要在下一版 advance 合同里显式对账 |
| D-G2-15 | C | `events.global_seq` 仍由内联 singleton `event_allocator` 分配，未合并成统一 helper |

> **2026-12-21 更新**：D-G2-14 已于当日关闭（`v29-g2-deviation-ledger.md` §7）。它只是台账过期——
> 内核早已把 unknown-effect / inverse-unknown 诊断写入 `v29_cordis.debts`，operator `debt_resolve`
> 写 `debt_resolutions`，debt gate 136 例 + operator 23 例已覆盖关闭条件。
| D-G2-17 | C | step 7 需要一次 `SET LOCAL check_function_bodies = off;`（helper 有循环引用），因此建库成功不能证明未执行分支的 body 对 v29 schema 有效 |
| D-G2-18 | C | `schema_v2_adaptations.sql` 的 12 处手写替换（`role_family`、`advance`、`install_preflight` 等）保真度仍是 review debt |

历史 Stage-0 行（`D-G2-01`、`D-G2-03`）已被移植内核取代但仍作为历史记录保留；`D-G2-04` 是写边界修订（close 条件：§13.4 改写成 module-ownership 表）；`D-G2-08`/`D-G2-09` 已撤回/记录。
已关闭：D-G2-02、11、12、13、16、19、20、21。

### 3.3 继承的 open 项（G2 ledger §3）

- `D1` open（G0 freeze 未签认）
- `D2, D4–D10` open（承自 G0）
- `F4, F5, F9–F16` open（承自 `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4）

---

## 4. G3 遗留

**判据：23 gate / 881 例全绿，aggregate 19/19（15 G3 + 4 G4 gate），G1 `execution_sha256=f931811e…` 未变——但计划未被完全满足。**

### 4.1 D-G3-01（已拆分）

| 半 | 状态 | 遗留 |
|---|---|---|
| D-G3-01a | **open** | 工程半：失败单调的导出合同。第 4 次独立复核判 **reject**；随后按复核方向修复（`b4071aa`：遗留 dispatch 不再把任意正数字节当成功、clock 拒绝超长回复、`v29_owner_execute` 绑定 obligation 事实、A6 负例补齐），attempt-4 报告 `9465c07` 已提交。**第 5 次复核（2026-12-21）仍判 reject**：round-trip 导出在整体拒绝时留下陈旧的 out 缓冲；B10/B16 两条变异豁免被指为不实。第六候选进行中 |
| D-G3-01b | accept-with-fixes（已改） | 措辞半：trusted-path custody 声明 + 九条非承诺；两个 conformance matrix 的过期 custody 陈述已在 `b1995d3` 修正。等复核确认 |

### 4.2 其他

- **R2/F7 停放**：action-edge 的毫秒 expipry 用的是 millisecond **floor** 而不是保守上界；没有任何文档声称 action-edge 时钟是保守界。要关闭需建立真正的保守界（含分数取整、采样延迟、时钟域/速率假设、等时与首个被拒毫秒的边），否则继续停放。
- **变异审计**：56/56 registered 变异被杀死，**10 条行为未见证**（B5-rust-missing-permit-custody、B10-exact-reread-projection、B11-post-claim-ack-no-remint、B16-missing-reread-typing、settle-ack-exact-replay、known-not-sent-positive-settlement、owner-boundary-ack-no-action、owner-obligation-cas、owner-unprivileged-role、owner-repeat-intent-no-action）。
- **未做的实验**：无分阶段双跑（两次 `--full` 都在最终累积字节上）、无跨进程并发 claim 证据、lease 来源是私有入口契约（非独立传输证明）、无更广的生产调用方。
- **G3 自身非承诺**（`v29-g3-conformance-matrix.md` §3）：不声称 G4、不声称 wasm、不声称完整 PG `LedgerPort`、不声称 exactly-once、不声称 hostile native caller 等——九条见 D-G3-01b。

---

## 5. G4 遗留（`docs/reviews/v29-g4-deviation-ledger.md`）

**判据：S0–S3 绿（`test_agent_loop.py` 21 static / 102 live；`test_terminal_barrier.py` 9 static / 43 live；`test_session.py` 44），带明确 scope 限制。**

### 5.1 open 偏差

| id | 级别 | 遗留 |
|---|---|---|
| D-G4-03 | C | 交互产出、active-steer 消费、cancel-aware seal 未交付：frozen G2 loop 不能产出 waiting interaction（`model_receipt_valid(success)` 要求 `result.interaction = null`）；G2 run writer 没有 pending-steer 消费/cancel-aware close。`steer` 只记录 V24 兼容的 `pending_steer` 值并推 generation；`cancel` 只记录 intent 并取消 ready children。operator `run_cancel/run_reconcile/run_compensate` 仍在 G4 之外 |
| D-G4-04 | C | pending/unknown request-receipt 历史未实现；pending → linked terminal 历史与 operator `request_resolve` 未做，也未声称 |
| D-G4-05 | C | `teardown_uncertain` 没有 operator `barrier_resolve`（emit 了 durable response，但不写 ready witness；恢复靠重查与释放原身份） |
| D-G4-06 | C | G4 直接起 run，不经过 G2 的 `run_start` successor（frozen activation 只为 `chat_tool` 建 run_start successor） |
| D-G4-07 | C | `wait` 用有界权威重读 + 时钟/睡眠循环，**没有** LISTEN/NOTIFY 订阅 |
| D-G4-08 | C | `respond` 存在，但 model-originated waiting interaction 不声称（G4 gate 先 seed 一个权威 waiting interaction 来证明 exact matching 与一次 model continuation） |

### 5.2 已记录的（非 open）

- D-G4-01：G4 的 DDL 放在单个 version-9 文件 `v29/runtime/schema_v1.sql` 下，由 `v29/runtime/guarded_ddl_manifest.json` 守护
- D-G4-02：G1 的 unknown-version 探针从 9 移到 10

---

## 6. 跨 gate / 文档漂移（本次汇总发现的**记录过期**，未改判）

这些不是新发现的缺陷，而是"下游已经做了、上游 ledger/matrix 还写着旧状态"。

**2026-12-21 对齐提交**：本节的 #1–#8 已在同一天的文档对齐提交里修复（G0 侧因为 `v29-g0-deviation-ledger.md` 的摘要被冻结在 `validation-summary.json`，改为新增 `v29-g0-deviation-ledger-addendum-2026-12-21.md` 而不是直接改主台账）；#9（G4 gate 接入回归套件）在同日随后修复。下表保留为对齐当时的事实记录。

| # | 位置 | 现状 | 依据 |
|---|---|---|---|
| 1 | `v29-g0-deviation-ledger.md` D4 | 仍写 "逐文件 digest 清单未补"（该文件摘要被冻结，不可直接改） | G3 已为 `v25/core`、`v25/process`、`v25/owner` 生成 port ledger（每文件 `source_sha256`/`target_sha256`，`docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`）；已记入 addendum `v29-g0-deviation-ledger-addendum-2026-12-21.md` |
| 2 | `v29-g0-deviation-ledger.md` D8 | 仍写 "trusted-root 方案未选定" | G3-S7 已实现 trusted-root admission（`v29/exec/native/src/process_security.rs`，模式/属主/符号链接逃逸/竞态检查）；已记入 addendum |
| 3 | `v29-g0-deviation-ledger.md` D10 / `v29-g1-deviation-ledger.md` D10 | 仍写 "G2–G8 未执行" | 现在 `1,2,3,4,5,7,8,9` 已实跑（G1/G2/G3/G4 均有 live gate）；G5–G8 仍未执行，`0006`(wasm) 仍是保留洞；G0 侧记入 addendum，G1 侧已在 2026-12-21 更新 |
| 4 | `v29-g1-r-deviation-ledger.md` G1R-DEV-04/05/06/07 | 仍写 G1-R 未建 schema_v2、receipt 仍 v3、Cordis Protocol 只有骨架、session 仍查 inert runtime | G1R-DEV-04 已被 G2 的 version 7 覆盖；05 已被 G2/G3 各自的 receipt schema 绕过；06/07 **需要核实**（`v29/cordis/ports.py` 仍以类型/抽象为主，`test_session.py` 仍在跑 g1-r profile）——建议由对应 gate 的 owner 确认后再改 |
| 5 | `v29-g2-deviation-ledger.md` 末尾 | 仍写 "D-G2-16 is not closed by this inventory/ACL evidence" | §1i 已把 D-G2-16 记为 closed（两条轴）；该末尾句是 B7 之前的措辞 |
| 6 | `v29-g2-conformance-matrix.md` 开头 | 仍写 "records Stage 0 and ported-kernel slices B1–B4" | 实际已有 §4e（B5）、§4f（B6）、§4f.1（B7） |
| 7 | `v29-g3-conformance-matrix.md` 头部 | 写 "gate sequence G3-S0…S8 (9 stages, **20 gates**)", "accepted cases **591**" | 当前是 **23 gates / 881 cases**（D-G3-01a attempt-4 之后）。S0/S1/S2/S6/S8 的 case 数也过期 |
| 8 | `v29-g4-conformance-matrix.md` 开头 / `v29-g4-deviation-ledger.md`「Inherited G3 qualifier」 | 仍写 "G3 gates … **22 gates / 632 cases**"、"D-G3-01 reopened by `3f04df8` and `6650f97`" | 当前 G3 是 23 gates / 881 cases；D-G3-01 已在 2026-12-20 **拆分**为 01a/01b（见 G3 ledger） |
| 9 | G4 gate 不在回归套件里 | **已修复（2026-12-21）**：`check_g3_regression.py --full` 的 aggregate 增加了四条——`g4_agent_loop`、`g4_agent_loop_live`、`g4_terminal_barrier`、`g4_terminal_barrier_live`（每条用 `lines` 分类器钉住 gate 名与 `live` 标志），aggregate 由 15 项变为 19 项；G3 侧的改动现在会触发 G4 gate。`test_session.py` 仍在 `session_g1`/`session_g1r` 里 |

> 说明：上表 #1–#8 属于"记录未同步"，#9 属于集成覆盖缺口（G4 gate 未被任一自动套件执行），两者都不是新的 gate 失败。

---

## 7. 出处与复现

一手来源（本文件不复制其细节）：

| gate | 文件 |
|---|---|
| G0 | `docs/reviews/v29-g0-deviation-ledger.md` |
| G1 | `docs/reviews/v29-g1-deviation-ledger.md`、`v29-g1-conformance-matrix.md`、`v29-g1-r-deviation-ledger.md`、`v29-g1-r-conformance-matrix.md` |
| G2 | `docs/reviews/v29-g2-deviation-ledger.md`、`v29-g2-conformance-matrix.md` |
| G3 | `docs/reviews/v29-g3-deviation-ledger.md`、`v29-g3-conformance-matrix.md`、`v29-g3-d-g3-01-conformance-attempt-4.md`、`v29-g3-d-g3-01-root-cause-2026-12-20.md` |
| G3s | `docs/reviews/v29-g3s-deviation-ledger.md`、`v29-g3s-conformance-matrix.md` |
| G4 | `docs/reviews/v29-g4-deviation-ledger.md`、`v29-g4-conformance-matrix.md`、`docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md` |

复现（仓库根，`export PATH="$HOME/.cargo/bin:$PATH"`）：

```bash
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full   # 23 gates / 881 cases + 19 aggregate
.venv/bin/python v29/tests/test_g3_export_contract.py                   # 62
.venv/bin/python v29/tests/check_g3_d_g3_01_mutations.py                # 126 cases / 56 mutants / 10 unwitnessed
.venv/bin/python v29/tests/test_agent_loop.py --live                    # G4 live gate (not in the suite above)
.venv/bin/python v29/tests/test_terminal_barrier.py --live              # G4 live gate (not in the suite above)
```

## 8. 建议的处置顺序

1. **D-G3-01a**：把 `b4071aa` + `9465c07` 交第五次独立复核（对照 12 条矩阵判据）；通过后再谈 `01a` 关闭
2. **文档对齐**（§6 #1–#8）：一次提交把 G0/G1-R/G2/G3/G4 里过期的 gate 数与状态说明对齐，避免下游误读"已关闭"
3. ~~**把 G4 gate 接入自动套件**（§6 #9）~~ —— 已于 2026-12-21 完成（aggregate 19/19）
4. **G2**：`G2-PORT-PROTOCOLS`、`G2-SCANNER-DRIVER`、`G2-CONCURRENCY-BYPASS` 以及 D-G2-15/17/18 —— 这些是 G2 真正未闭合的部分，需要 G2 的专项工作（D-G2-14 已于 2026-12-21 关闭）
5. **G4**：D-G4-03…08 是 scope 限制，需要各自的设计决定（若要实现 interaction 产出 / pending-steer 消费 / LISTEN-NOTIFY 等，会触及 frozen G2 writer 的边界）
6. **R2/F7**：要么建立真正的保守时钟界，要么继续显式停放——不要再引入含糊的"已验证"措辞
