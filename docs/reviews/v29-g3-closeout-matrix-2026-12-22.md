# V29 G3 full-scope closeout matrix

日期：2026-12-22。基线：`cf488ec` 之后的当前工作树（D-G3-01 A/B acceptance 加上已实测的 R2/F7 clock repair）。

性质：收口清单，不是新的 gate 证据。每条区分 **required / deferred / non-claim**；只有 required 行全部满足，且最终证据在同一冻结字节上复跑通过，才能声明原计划 full-scope G3 收口。

## 1. 当前判定

- D-G3-01a/01b：**accepted**。trusted-path custody 与 failure-monotone export 合同已关闭。
- 现有回归：当前工作树实测 `24 gates / 1006 cases`，aggregate `19/19`；native owner `33`、permit `123`、export `74`、mutation audit `171 cases / 80 registered mutants killed / 4 accepted residual`。G1 execution SHA 不变，G2 evidence 通过。
- R2/F7：独立复核对 clock repair 给出**限定 accept**。该 accept 只适用于 private trusted-clock contract；`1000 ppm` 最大速率差、bounded horizon 内 database clock **no forward step**、以及 lease provenance 都是合同 premises，不是被证明的 universal guarantee。
- 整体 G3：**尚未收口**。现有 gates 绿色不等于原 stage plan 已完整交付。
- 4 条 residual dispositions：已由 D-G3-01 独立复核接受；不是本轮 full-scope 收口阻塞，但不得改写成“全部行为均有 witness”。

## 2. Required rows

| id | 条件 | 当前状态 | 完成标准 |
|---|---|---|---|
| GC-01 | D-G3-01a/b accepted | **pass** | `47d330b` / `cf488ec` 已记录 A/B accept |
| GC-02 | S0–S8 gates 全绿 | **pass at baseline** | 最终字节上重跑 `24 gates` 全绿；新增 gate/case 数同步 |
| GC-03 | frozen G1/G2 evidence 不变 | **pass at baseline** | G1 SHA `f931811e…`；G2 `8/2585` + role audit `4565`；bound sources 不变 |
| GC-04 | R2/F7 conservative action-edge clock | **pass（限定 private trusted-clock contract）** | op32 使用 millisecond ceiling；RTT/post-finish/rate margin 全部进入 checked upper bound；freshness 用 rate-adjusted total age；equality/first-overdue/overflow 有确定性证据；针对性 mutants 全 killed。`1000 ppm` rate premise、no-forward-step premise 与 lease provenance 是合同前提，不是 universal clock/lease guarantee |
| GC-05 | OA/ES vector-bound execution | **in progress / partial** | 第一阶段合同前置已建立：23 行全部登记（21 required = OA 9 + ES 12；OA-CANCEL/OA-RESTORE deferred）并有 frozen digest/file SHA/manifest binding/assertion-forbidden-io-write obligations；但 vector lanes 未实现、生产 SQL/语义未改，GC-05 **不得判 pass**。完成标准仍是 21 required 有实际 assertion/forbidden/io/write evidence，2 deferred 不 silently drop |
| GC-06 | native real process execution | **open** | vendored `ProcessInvokeExecutor` 进入 `v29_owner_execute`；typed descriptor/args 与 durable identity/digest 绑定；external IO 前 IDLE；最多一次 spawn；unknown 不重放 |
| GC-07 | durable ToolResultRecord lifecycle | **open** | guard-local append/fsync → PG pending promotion → settle 同事务 settled；crash recovery 不重跑；digest mismatch quarantine/debt |
| GC-08 | V25 settle → Cordis settlement/projection | **open** | 真实 Cordis `tool_call` effect 经既有 `advance` writer 进入 terminal outcome；V25 receipt、ToolResultRecord、Cordis effect 的 identity/digest 对齐；unknown 不伪造 success |
| GC-09 | final receipt/evidence binding | **open** | receipt 绑定最终 HEAD/input/environment/artifact hashes、cleanup、vector execution 和完整 regression；写后重读校验；不覆盖旧证据 |
| GC-10 | active docs match actual result | **open** | G3/G3s/G4 matrix、ledger、README、open-issues 不再保留 D-G3-01 open 或 R2/F7 parked 的过期陈述；历史报告不改写 |
| GC-11 | final double run on frozen bytes | **open** | 同一最终提交字节连续两次完整 regression/acceptance 通过；公开报告只含状态、计数、digest |

## 3. Deferred rows

| id | 条件 | 处置 |
|---|---|---|
| GD-01 | `OA-CANCEL-001` | deferred to G4/G8；manifest 明确 `not_applicable_for_g3` |
| GD-02 | `OA-RESTORE-001` | deferred to G8；manifest 明确 `not_applicable_for_g3` |

## 4. Binding non-claims

以下不是待修 bug，不得借 full-scope closeout 扩大声明：

- 不抗同进程恶意代码或 hostile native caller。
- 不保证 exactly-once external effect；unknown 不等于 rollback。
- 不证明 cross-process/cross-host permit minting 或全局唯一性。
- 不抵抗 privileged SQL writer。
- 不证明 live provider/network IO；process gate 只使用本地受控 helper。
- 不证明独立 lease provenance；lease 仍是 private trusted input。
- 不证明 universal clock agreement、跨时钟域一致或任意部署下的时钟速率/步进性质；`1000 ppm` 与 no-forward-step 仅是 private trusted-clock contract 的 premises。
- 不声称 Windows/Linux/multi-host；当前 native/live lane 是 macOS POSIX。
- 不自动推出 G4/G5–G8 readiness。

## 5. 实施顺序

1. ~~**GC-04**：保守时钟修复与独立复核~~ —— 已在 private trusted-clock contract 内限定通过；不得扩大成 universal clock/lease provenance claim。
2. **GC-05 contract 前置**：先建立 vector freeze-amendment manifest，统一 disposition/replay/canonical-byte 语义，再实现 lanes。
3. **GC-06**：真实 native process 接入。
4. **GC-07**：durable ToolResultRecord。
5. **GC-08**：Cordis projection。
6. **GC-09/10/11**：证据绑定、文档同步、最终双跑。

## 5.1 GC-05 第一阶段状态（2026-12-22）

本阶段只完成 contract 前置，不构成 vector execution evidence：

- successor contract：`v29/exec/g3_contract_v2.json`；`v29/exec/g3_contract_v1.json` byte-preserved，v2 记录其 SHA-256。
- freeze-amendment manifest：`docs/reviews/v29-g3-oa-es-vector-freeze-amendment-v1.json`；23 行 OA/ES vector 全部登记，21 required / 2 deferred。
- fail-closed 静态验证：`v29/g3_contract_v2.py` 与 `v29/tests/test_g3_contract_v2.py` 覆盖 digest/file SHA/ID/binding/deferral/v1 lineage 负例。
- 明确非声明：未实现 vector lanes，未修改 SQL/ledger/native，未改变生产语义，GC-05 仍为 **in progress / partial**，不是 pass。

## 6. 复现

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
.venv/bin/python v29/exec/accept.py
```
