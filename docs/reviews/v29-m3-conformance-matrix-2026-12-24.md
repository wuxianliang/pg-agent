# V29 M3 — First Autonomous Cordis Lifecycle: Dispose conformance matrix

日期：2026-12-24。代码基线：`4716a31`（M3-A…D）；计划：`004bc27`。

## 1. 判定

M3 在计划范围内交付第一条自主 Cordis dispose 生命周期：

- read-only keyset scanner：**pass（scoped）**；
- locked real-advance driver：**pass（scoped）**；
- restart / crash / lost ACK / competition：**pass（scoped）**；
- G2-Core `scanner_driver.keyset_scan`、`scanner_driver.deferred_zero_write`、`scanner_driver.dispose_recovery`：**有直接 gate evidence**；
- `scanner_driver.upgrade_switch`：**未实现**；
- 原 G2 `G2-SCANNER-DRIVER` 规范行：**仍不升级为 pass**。

M3 不等于 G2/G2-Core 关闭，不证明 upgrade、外部 inverse、fresh execution install、multi-host、exactly-once 或 G4/G5 readiness。

## 2. 实现与权威边界

| 组件 | 实现 | 权威路径 | 结果 |
|---|---|---|---|
| Scanner | `v29/cordis/dispose_scanner.py::CordisDisposeScanner` | verified readonly observer；固定 keyset SELECT；每页只读事务 | pass |
| Driver | `v29/cordis/dispose_driver.py::CordisDisposeDriver` | 同一 G `(24,1)` 下重验，最多一次 `v29_cordis.advance(uuid,bytea)` | pass |
| Locked primitive | `v29/cordis/sql_command_port.py::_LockedCommandExecution` | 复用 M2 closed wire/ID/response validators；自拥有 IDLE/G/validate/commit/rollback/discard 边界 | pass |
| Recovery | `v29/tests/test_m3_dispose_recovery.py` | fresh observer receipt/state 对账；不自动重放 unknown attempt | pass |

Scanner 只发现 `installs.state='dispose_pending'`，不把 `installed` 或无 pin 解释为 dispose 授权。Driver 不直接 INSERT/UPDATE/DELETE 领域表，不实现第二套 lifecycle planner。

## 3. 关键合同

### 3.1 稳定身份

- ready continuation 使用 SQL 已持久的 effect_id、reserved request key、actor 与 exact payload。
- 无 ready continuation 时，`command_dispose` key 由 install_id 与 dispose-step anchor 派生。
- anchor 同时覆盖 install progress 与 continuation chain 的持久 identity/终态，避免 continuation 后永久 replay。
- 同一 anchor 使用同一 key；竞争败者只能 replay、refused 或 deferred，不能误推进下一步。

### 3.2 Receipt 与 lost ACK

- `requests` 按 `(principal,request_key)` 查询，exact 匹配 verb、effect_id、canonical payload bytes、committed state 与 response envelope。
- `pending`/`unknown` receipt 保持 unknown；bytes/identity 不匹配保持 refused/conflict。
- commit ACK 丢失后 writer discard；新 observer 只读分类。未决 stable key 按 install_id 前缀重新发现，continuation 按 effect_id 查询。
- 不自动调用 advance 重放 unknown attempt；只有权威事实证明前一步完成后，才基于新 anchor 执行下一步。

### 3.3 结果分类

| 结果 | 含义 |
|---|---|
| `idle` | 无候选 |
| `progressed` | 真实 advance committed 且持久状态/anchor 推进 |
| `replay` | exact committed receipt 已存在，无新增领域写入 |
| `deferred` | SQL deferred、pin/effect/run/unknown inverse/debt 阻塞或 stale candidate；本次零写 |
| `refused` | 非法候选、actor 不匹配、权限/身份/请求不合法、确定性 stale/terminal 或 SQL unsupported |
| `unknown` | commit ACK 丢失、状态不明或 receipt pending/unknown；不假设成功/失败 |

## 4. Gate 证据

| Gate | Static | Live | 结果 |
|---|---:|---:|---|
| `test_m3_dispose_scanner.py` | 224 | 97 | pass |
| `test_m2_command_port.py`（locked primitive 回归） | 249 | 220（live 总 473） | pass |
| `test_m2_port_boundary.py` | 445 | 20（live 总 445） | pass |
| `test_m3_dispose_driver.py` | 187 | 77 | pass |
| `test_m3_dispose_recovery.py` | 37 | 291 | pass |

Recovery live 四条 lane：crash/restart 84、lost ACK 97、competition 87、lock order 23；四个 scratch cluster cleanup 均为 true。所有 live lane 使用 disposable PostgreSQL 18.4、普通 runtime/readonly LOGIN；bootstrap 仅用于 fixture setup、fault injection 和 readback。没有真实 provider/network IO。

## 5. 覆盖矩阵

| M3 claim | 证据 | 判定 |
|---|---|---|
| keyset 分页、无重复漏扫、后续轮次可见 | scanner live | pass |
| installed 不自动 dispose | scanner live | pass |
| deferred 零 receipt/event/inverse/pin/continuation/successor 写入 | driver live | pass |
| 正常 dispose 与真实 continuation 消费 | driver live | pass |
| active pin / unknown inverse / open-reconciling debt 阻塞 | driver live | pass |
| debt_resolve 不冒充物理解锁 | driver live | pass |
| crash-before/after-commit 与重启继续 | recovery live | pass |
| lost ACK 未提交/已提交两种未知 | recovery live | pass |
| 同 key、异 key、continuation 竞争 | recovery live | pass |
| G 锁与 receipt/closure 行锁顺序 | recovery live `pg_locks` / `pg_stat_activity` | pass |
| 无直接领域表写、无第二状态机 | static/AST + live readback | pass |
| upgrade install→drain→switch→retire | 无 | not_run |

## 6. 保护性回归

在 M3-A…D 代码基线上串行实跑：

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

结果：exit 0，`g3_regression=pass through=G3-S8 gates=26 cases=1318`；`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true`；`g3_aggregate=pass commands=19`。G4 四条 static/live aggregate 均 pass，G2 `accept --profile g2` 保持 `g2_accept=pass` / `g2_evidence=pass gates=8 cases=2585`，G1 execution SHA 仍为 `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`。M3 focused gates 未计入 26/1318。

## 7. 非承诺与残余

- M3 writer 固定一个 runtime login，只消费同 actor dispose 链；loader 创建的链可见但 refused。该范围避免跨 actor continuation 消费，不需要 DDL。
- `debt_resolve` 只更新债务台账；没有独立物理证据的 unknown effect/inverse 继续 deferred/parked。
- 不实现 upgrade、外部 inverse link、fresh `chat_tool` install、delivery declaration 或 provider/network IO。
- 不改变 frozen G2 schema/manifest，不新增 migration/GRANT，不打开 version 6。
- M1 cross-coverage v1 的 supplemental gate 集合固定为 role audit/slots/terminal barrier；M3 不静默扩展该合同，也不改 `v29-g2-core-scope-v1.json` 的既有 digest。M3 evidence 供未来显式 cross-coverage v2 或新 G2 gate 绑定。
- 不声称 G2/G2-Core 关闭、exactly-once、multi-host、universal clock 或 general PostgreSQL `LedgerPort`。
