# V29 M3 — First Autonomous Cordis Lifecycle: Dispose

日期：2026-12-24 · 状态：M3-A…E 已实现并通过 focused gates + 26/1318 保护回归 · 源码基线：`dbcf7ff`；实现提交：`777875e`、`b79ef56`、`9bf63d1`、`06cfdcd`、`4716a31`。

## 1. 目标与交付边界

在现有 V29 Cordis authority 上交付第一条可重启、可竞争、可对账的自动生命周期切片：

```text
合法 dispose_pending 事实
  → read-only keyset scanner 发现
  → driver 在同一 Cordis 写锁下重验
  → 每次最多一次真实 v29_cordis.advance
  → 根据持久 receipt/state 分类
  → 重启后从持久事实继续
```

M3 只证明 dispose 切片。它更新 G2-Core scope 中 `scanner_driver.keyset_scan`、`scanner_driver.deferred_zero_write`、`scanner_driver.dispose_recovery` 的证据；不把 `G2-SCANNER-DRIVER` 整行升级为 pass，因为 `upgrade_switch` 仍未实现。

不恢复 28-method API；不新增 scope/fiber/episode/contribution 写入口；不让 scanner 直接写表；不创建第二套 lifecycle reducer/状态机；不引入常驻 daemon、持久 scanner checkpoint 或 host journal；不处理 upgrade、外部 inverse、fresh `chat_tool` install 或 blanket G2 closure。默认不新增 DDL/GRANT；只有源码核对证明现有 authority 无法安全完成时，才另立最小 additive migration 里程碑。

## 2. 实测基线与复用资产

| 资产 | 当前事实 | M3 用法 |
|---|---|---|
| Command port | `v29/cordis/sql_command_port.py`：closed wire、canonical envelope、storage ID、response validator、单笔自有事务 | 复用 parse/build/ID/validate；为 locked driver 抽出最小内部执行 primitive，不复制第二套命令语义 |
| Query observer | `v29/cordis/sql_query_port.py`：可信 `session_user`、独立 read-only、repeatable read、g2/g4 profile 验证 | scanner 使用同等级只读连接和固定投影；不把 scanner SQL 扩成公共 QueryPort 任意查询 |
| 事务边界 | `v29/cordis/sql_port_boundary.py:346–500`：IDLE、precommit rollback、commit unknown、discard | driver 与故障注入遵循同一错误/事务模型 |
| Cordis 写锁 | `schema_v2_adaptations.sql:103–165`：`pg_advisory_xact_lock(24,1)` 后进入 v1 `advance` | scanner 发现后，driver 必须在同一事务持有同一 G 锁重验并调用 advance |
| Dispose planner | `schema_v2.sql:2038–2120,2490–2528`：`dispose_pending`、subtree、pin/effect/run/unknown inverse 阻塞、P6/barrier | 所有生命周期判断留给 SQL；Python 只分类结果 |
| 已持久 continuation | `schema_v2.sql:1898–1966`：`command_reconcile` 的 parent/ordinal、actor、payload 和 reserved key | driver 消费真实 ready continuation，不合成 effect/identity |
| 旧 scanner | `v24/cordis/dp6/driver.py:1–22,911–921`：发现与写入分离 | 复用模式，不 import 代码；尤其不沿用随机 dispose key |
| 保护回归 | 当前 `tools/check_g3_regression.py --through G3-S8 --full`：26 gates / 1318 cases，aggregate 19/19 | M3 gates 独立计数，不挤入历史分母 |

M2  focused gates（`test_m2_*_port.py`）不在 1318 分母中；M3 不得修改 runner 来伪造历史计数。

## 3. 不可变约束

1. **Scanner 只读**：只使用 verified read-only observer；不得调用 `advance`、写 receipt、分配 event、释放 pin 或修改 domain row。
2. **合法 intent**：只发现 `installs.state='dispose_pending'`。`installed` 不得被自动 dispose；scanner 不把“当前无 pin”解释为 dispose 授权。
3. **真实 writer**：driver 的唯一领域写路径是 `SELECT v29_cordis.advance(%s::uuid,%s::bytea)`；不得直接 INSERT/UPDATE/DELETE `v29_cordis.*`。
4. **同一锁下重验**：候选快照不是授权。driver 在自有事务中取得 G `(24,1)`，重验 install/state、continuation identity、actor 和 progress anchor 后才调用 advance。
5. **一次调用一次推进**：每个 driver step 最多调用一次 advance；不为同一候选循环重试。
6. **稳定身份**：同一逻辑步骤在竞争、重启和 lost ACK 后必须使用相同 request key/effect identity；不得使用随机 key。
7. **无第二状态机**：Python 不实现 withdraw/drain/inverse/teardown planner；`deferred`、`blocked_unknown`、P6 和 barrier 均由 SQL 决定。
8. **未知不重放**：`commit_unknown` 后丢弃连接；只在新只读连接上核对权威 receipt/state，不自动重发、不换 key。
9. **无外部 IO**：M3 不调用 provider、network、子进程或 V25 owner；所有动作都是 DB-only Cordis 命令。
10. **权限不扩张**：复用现有 runtime/readonly SELECT 与 runtime/loader advance EXECUTE；禁止 bootstrap/superuser fallback。
11. **M3 writer 固定为 runtime login**：现有 all-table SELECT 授予 runtime/readonly，loader 只有 installs 表读权限；且 continuation 要求 `effects.request_actor = session_user`。因此 M3 driver 固定使用一个已验证 runtime writer，scanner 使用独立 readonly observer。只消费 root dispose actor 与 continuation actor 都等于该 runtime login 的链；loader 创建的链可见但返回 `refused(actor_mismatch)`，不得跨 actor 消费。该范围限制不需要 DDL。

## 4. 组件设计

### 4.1 `CordisDisposeScanner`

新增 `v29/cordis/dispose_scanner.py`。

构造时注入已认证的独占 observer 连接，复用 `verify_query_observer` 的 identity/membership/ACL/profile 检查；每次扫描使用短只读事务，结束即 rollback。模块不读环境 DSN、不创建连接、不导入 DP6。

候选查询使用固定 SQL、参数化 keyset 和固定 page size（默认 32，配置有正上限）：

```text
state = 'dispose_pending'
AND install_id > last_install_id
ORDER BY install_id
LIMIT page_size
```

同时读取：

- `install_id`、`state`；
- 最近一次已提交 `install_dispose_progress` 的不可变 anchor（优先 `global_seq`，缺省用初始 succeeded dispose effect 的稳定 identity）；
- 当前 ready 的真实 `command_reconcile` continuation（effect_id、request_actor、reserved request_key、canonical payload、parent/ordinal）；
- 只用于诊断/分类的 pin、unknown effect、unknown inverse、open/reconciling debt 计数或 IDs。

候选查询不得以可变 `state`、时间戳或 reply `revision` 单独作为游标；不得使用 OFFSET。页尾游标只表示扫描位置，不表示工作完成。进程重启无本地 checkpoint，从空游标重新扫描，依靠持久状态与幂等 receipt 消除重复推进。候选同时暴露 root dispose command 的 `request_actor`；driver 只处理与固定 runtime writer 相同的链，其他链保持可见但 refused，不跨 actor 恢复。

### 4.2 `CordisDisposeDriver`

新增 `v29/cordis/dispose_driver.py`。

Driver 消费 scanner candidate，选择且仅选择一条真实步骤：

1. **ready continuation 优先**：使用 SQL 已持久化的 effect_id、actor、reserved request_key 和 exact payload；actor 必须等于当前 writer login，否则 refused/不可见。
2. **无 ready continuation**：使用 `command_dispose`，payload 精确 `{install_id}`；request key 由 install_id + 当前不可变 dispose-step anchor 派生，例如 `cordis/m3/dispose/<install_id>/<anchor>`。同一 anchor 始终同一 key。
3. **installed**：不动作；scanner 根本不产出该候选。

`dispose-step anchor` 不能只用 `install_dispose_progress`。continuation 提交可能只产生 `contributions_released`、`pins_released` 或 `episode_closed` 而不产生新的 install progress event。anchor 必须同时覆盖当前 dispose 链的最新持久步骤事实：最近 install progress 的不可变 identity，加上该 install 相关最新 continuation effect 的 identity/终态。实现时使用固定 canonical 结构求 digest，不使用 reply revision、时间戳或可变状态单独作 key。ready continuation 本身始终以其持久 effect_id 作为步骤身份。

Driver 不调用公开 `SqlCommandPort.execute`，因为它自拥有事务且入口要求 IDLE。相反，在 `sql_command_port.py` 中提取最小内部 locked primitive：

- 复用 `parse_command_request`、`build_sql_command_envelope`、`command_effect_id`、`validate_command_response`；
- 提供一个仅模块内可用的 context/helper，要求调用方已经持有 G `(24,1)`，并在同一事务中执行固定 SQL；
- 不新增公共 wire 方法，不改变公开 `execute` 的事务语义；
- helper/context 自己拥有完整事务边界：入口 IDLE、取得 G、执行与 bytea 形状检查、precommit rollback、响应验证后 commit、commit 异常或非 IDLE 时 discard 并返回 `commit_unknown`；driver 不得在外部再包一层 commit/rollback；
- 若无法证明锁已被当前事务持有，fail closed。

### 4.3 并发与稳定 key 算法

每个 candidate step：

1. 开始自有 writer 事务，取得 G `(24,1)`。
2. 重读 install 与最新 progress anchor。
3. 若 anchor 与 scanner 快照不同：不调用 advance；返回 `deferred`（stale candidate），下一轮重新发现。
4. 若存在 ready continuation：重验 effect/parent/ordinal/actor/payload/status 仍完全一致；使用原 effect_id 与原 reserved key。
5. 若使用稳定 dispose key：先查同一 principal/key 的 receipt。`requests` 的主键是 `(principal,request_key)`，不是 `(principal,kind,key)`；必须精确匹配 verb、effect_id、canonical request payload bytes、`request_state='committed'` 和权威 response envelope。只有完整匹配才分类为 `replay`/已完成；`pending`/`unknown` 保持 `unknown`，任何 bytes/verb/effect 不匹配保持 `refused`/conflict。不得为恢复 unknown attempt 自动再次调用 advance。
6. 无 receipt 且重验通过：调用 advance 恰好一次。
7. 提交前验证响应；提交后根据响应和持久状态分类。

这样两个 driver 对同一 anchor 竞争时，败者要么同 key replay，要么发现 anchor 已变化而 deferred；不会像 DP6 随机 key 那样误推进下一步。

### 4.4 结果分类

| 结果 | 条件 | 持久写入 |
|---|---|---|
| `idle` | 无候选 | 无 |
| `progressed` | advance committed，且目标状态/anchor 出现预期持久进展 | 仅 SQL 本次写入 |
| `replay` | 同 key/continuation 已存在，权威响应为 replay 或 receipt 已证明完成 | 无新增领域写入 |
| `deferred` | SQL disposition=deferred，或 pin/effect/run/unknown inverse/debt 阻塞，或 candidate anchor 已过期 | 本次零写 |
| `refused` | 非法候选、actor 不匹配、权限/身份/请求不合法、确定性 stale/terminal；或 SQL 确定性 `unsupported`（如 `host_io`，SQLSTATE `0A000`）并附稳定 reason，scanner 不将其当 transient 重试 | 本次零写 |
| `unknown` | commit ACK 丢失、连接状态不明、提交结果不可判定；或 receipt 为 `pending`/`unknown` | 不假设成功或失败；弃连接，后续只读对账 |

`debt_resolve` 只更新 debt/resolution 台账，不释放 unknown contribution、不结算 unknown effect。M3 必须分别验证“台账已 resolve”和“物理阻塞仍存在”，后者继续 deferred。

## 5. 恢复、重启与 lost ACK

- **crash before commit**：事务回滚；重启 scanner 重新看到原 candidate/anchor。
- **crash after commit**：重启 scanner 看到新 state/anchor 或 ready continuation；同 key replay，不重复 inverse。
- **lost ACK**：driver 返回 `unknown` 并 discard 原连接；不得自动重放该 attempt。下一轮用新 observer 只读分类：稳定 dispose key 可按 `principal + request_key LIKE 'cordis/m3/dispose/<install_id>/%'` 从未决 requests 重新发现；continuation 按持久 effect_id 查询。只有权威 committed receipt 且 exact bytes/identity 匹配，才归类为已完成；`pending`/`unknown` 继续保持 unknown，读不到不证明未提交。后续新步骤必须在持久事实证明前一步完成后，基于新 anchor 才允许调用 advance。
- **stale candidate**：anchor/continuation 已变化时零写 deferred，不操作旧 generation。
- **双 driver**：同一逻辑步骤最多一个 commit；另一个 replay/refused/deferred。测试必须用 PostgreSQL lock observation/barrier，不依赖固定 sleep。
- **重启**：无进程内状态依赖；scanner 从头扫描，driver 从持久 receipt/state 继续。

## 6. 验证矩阵

新 gates 均为独立脚本，static 与 `--live` 分开计数；live 使用 disposable PostgreSQL 18.4 和普通 test LOGIN，不使用 bootstrap 作为被测路径。

| Gate | 必证 lanes |
|---|---|
| `test_m3_dispose_scanner.py` | installed 排除；dispose_pending 合法 intent；多页 keyset 无重复漏页；并发新增候选后续轮次可见；observer 只读；扫描零 receipt/event/domain 写入；重启从空游标重扫 |
| `test_m3_dispose_driver.py` | 正常 dispose；ready continuation 原身份消费；稳定 key；同 key replay；anchor 变化 stale deferred；active pin deferred；unknown inverse blocked/deferred；open/reconciling debt 阻塞；debt_resolve 后物理阻塞仍在时继续 deferred；无直接表写 |
| `test_m3_dispose_recovery.py` | crash-before/after-commit；lost ACK 两种（未提交/已提交）；新 observer 对账；双 driver 同 key/异 key；continuation 竞争；lock order witness；重启继续；无重复 inverse/effect/event |
| `test_m2_command_port.py`、`test_m2_port_boundary.py` | locked primitive 不破坏公开 Command 合同、事务与 commit-unknown 语义 |
| `test_cordis_inverse.py`、`test_cordis_debt.py`、`test_cordis_concurrency.py`、`test_cordis_slots.py --live` | 既有 pin/inverse/debt/concurrency/replacement 保护回归 |

每个 lane 记录 profile、applied chain、case 数、退出码和清理证明。红 gate 不提交；不得把未运行写成 pass。

## 7. Orchestrate 任务分解与 exclusive write sets

| 任务 | Exclusive write set | 依赖 | Done when |
|---|---|---|---|
| M3-A Scanner | `v29/cordis/dispose_scanner.py`, `v29/tests/test_m3_dispose_scanner.py` | `dbcf7ff`；observer 验证 API | 候选查询、keyset、只读与重启 lanes 全绿 |
| M3-B Locked command primitive | `v29/cordis/sql_command_port.py`, `v29/tests/test_m2_command_port.py`, `v29/tests/test_m2_port_boundary.py` | A 的候选/identity 合同 | 同一 G 锁下复用真实 advance；公开 Command 回归全绿 |
| M3-C Driver | `v29/cordis/dispose_driver.py`, `v29/tests/test_m3_dispose_driver.py` | A+B | 正常/continuation/stable-key/pin/inverse/debt/deferred lanes 全绿 |
| M3-D Recovery & competition | `v29/tests/test_m3_dispose_recovery.py`；必要时仅修改 C 的实现文件 | C | crash/lost-ACK/双 driver/重启 lanes 全绿 |
| M3-E Closeout | `docs/reviews/v29-m3-conformance-matrix-2026-12-24.md`, `docs/reviews/v29-m3-deviation-ledger-2026-12-24.md`, `docs/reviews/v29-g2-core-scope-v1.json`, `v29/README.md` | A–D | 保护回归、scope bindings、矩阵与残余记录完成 |

A→B→C→D 串行；E 在实现全部通过后执行。若 B 需要新增 SQL authority，停止 C/D，先单独提交最小 migration + manifest + registry + live gate，不混入 Python adapter 提交。

## 8. 保护回归与证据更新

每个实施切片完成后至少运行相关 focused gates；M3-E 前串行运行：

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

必须保持：

- 26 gates / 1318 cases，aggregate 19/19；
- G1 execution SHA `f931811e…`；
- G2 `g2_accept=pass`、`g2_evidence=pass`、8/2585；
- G3 80 registered mutants / 4 accepted residual 不被重新解释；
- G4 四条 static/live aggregate gates 仍通过。

M3 focused gates 单列计数，不修改历史 runner。M3-E 只为 `scanner_driver.keyset_scan`、`scanner_driver.deferred_zero_write`、`scanner_driver.dispose_recovery` 增加实际 evidence bindings；`upgrade_switch` 保留未满足，`G2-SCANNER-DRIVER` 仍不得声明 pass。

## 9. 停止条件与非目标

- 现有 SQL 无法在同一 G 锁下安全重验/推进，或缺少必要只读权限：记录精确缺口，停止对应切片；不得 bootstrap fallback 或直接写表。
- commit unknown 后无法证明权威结果：保留 unknown，不自动重试。
- unknown inverse/effect 没有独立物理证据：继续 deferred/parked；不得用 debt 台账冒充物理解决。
- 需要改变 frozen G2 reducer、新增第二 writer、扩大 grant 或打开 version 6：停止并另立设计里程碑。
- 不实现 upgrade、外部 inverse、fresh execution install、provider/network、multi-host、exactly-once 或 G2/G3/G4 全量关闭。
