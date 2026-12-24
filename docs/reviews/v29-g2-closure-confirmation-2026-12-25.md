# V29 G2 关闭确认（2026-12-25）

## 1. 结论

**当前 HEAD `97b562a9cbd2d8808158bb636cbce1b6a1507fb9` 不能关闭 G2，也不能关闭 G2-Core。**

需要区分三个状态：

| 状态 | 本次结论 | 含义 |
|---|---|---|
| G2 base migration acceptance | **pass** | 八门、迁移、receipt/coverage、cleanup 均通过 |
| G2-Core closure | **incomplete / not closed** | Cordis 自有命令、生命周期、恢复、接口与写边界仍有未满足项 |
| G2 integrated closure | **incomplete / not closed** | 还包括六个跨 gate park；其中四项正式 deferred，两项仍有残余矩阵/并发证据 |

M1–M3 是真实进展，但三份交付文档都明确声明它们不等于 G2/G2-Core 关闭。本次确认不改变这一边界，也不把下游 scoped evidence 静默折算成 G2 pass。

## 2. 本次实跑证据

### 2.1 权威 G2 acceptance

命令：

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python -m v29.migrations accept --profile g2
```

结果：exit 0。

```text
g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=2026-12-24T17:25:26Z
g2_evidence=pass run_id=8e588794-afc8-41e5-81e5-4f1ca0d72108 gates=8 cases=2585 receipt_digest=6432ea86390aa79e10e361e25a3ad3a173c2d3a96f458b2e1721427c320f79e5 coverage_digest=86b76a7ee052ccf186d13748bfecd5635f84139fc723638dfd605dbcc8011c33 matrix_row_set_digest=d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487
```

八门逐项：kernel 96、install 188、pin 82、inverse 405、events 1162、debt 136、concurrency 493、operator 23，全部 `pass / exit 0`。cleanup proof 的 `pg_ctl_returncode=0`、postmaster/root/socket removed、destroyed 均为 true。

**同一 receipt 的 coverage verdict 仍是 `incomplete`：**

```text
total=22 pass=2 partial=2 not_run=11 not_applicable=7
```

未满足行：

```text
G2-COMMAND-API
G2-CONCURRENCY-BYPASS
G2-EVENT-MODES
G2-LIFECYCLE-DEBT
G2-PARK-DEBT-MATRIX
G2-PARK-DELIVERY-COMPLETION
G2-PARK-EXTERNAL-INVERSE
G2-PARK-FRESH-INSTALL
G2-PARK-SUCCESSOR-CREATION
G2-PARK-SUCCESSOR-READY
G2-PIN-COEFFECT
G2-PORT-PROTOCOLS
G2-SCANNER-DRIVER
```

### 2.2 合同与组成校验

| 命令 | 实测 |
|---|---|
| `.venv/bin/python v29/tests/test_g2_evidence.py` | exit 0，405 cases |
| `.venv/bin/python v29/tests/test_g2_accept.py` | exit 0，60 cases |
| `.venv/bin/python v29/tests/test_g2_cross_coverage.py` | exit 0，344 cases |
| `.venv/bin/python tools/compose_schema_v2.py --check` | exit 0，175 functions；schema SHA-256 `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`；step SHA-256 `19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283` |
| `git diff --check` | exit 0 |

### 2.3 M2 / M3 focused gates

以下命令全部 exit 0；live 均使用 disposable PostgreSQL 18.4，没有真实 provider/network IO。

| Gate | 当前实测 |
|---|---|
| `test_m2_port_boundary.py` | 445 cases |
| `test_m2_command_port.py --live` | 473 total / 220 live |
| `test_m2_query_port.py --live` | 603 static / 61 live |
| `test_m2_session_port.py --live` | 287 total / 57 live |
| `test_m2_driver_port.py --live` | 128 static / 74 live |
| `test_m3_dispose_scanner.py --live` | 224 static / 97 live |
| `test_m3_dispose_driver.py --live` | 187 static / 77 live |
| `test_m3_dispose_recovery.py --live` | 37 static / 293 live |
| `test_cordis_role_audit.py` | 4565 cases，parks=0，deviations=1 |

计数以本次 terminal 输出为准。例如 Driver gate 当前打印 `static_cases=128 live_cases=74`；M2 matrix 的 123/74 是较早记录。M3 recovery 当前打印 37 static / 293 live，也早于其 matrix 的 37/291 记录。

### 2.4 保护回归

完整保护回归命令：

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

结果：exit 0。

```text
g3_regression=pass through=G3-S8 gates=26 cases=1318
g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true
g3_aggregate=pass commands=19
```

19 个 aggregate 命令全部 pass，包括 G2 `accept --profile g2`、registry/advance/install，以及 G4 agent loop 与 terminal barrier 各自的 static/live 四项。G1 `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978` 保持不变。

## 3. G2-Core 不能关闭的具体原因

### 3.1 证据合同尚未绑定 M2/M3

M1 cross-coverage v1 的 supplemental gate 集合固定为 `role_audit`、`slots`、`terminal_barrier`，并固定 scope/binding digest。它不能绑定 M2 的四个 port gates，也不能绑定 M3 的 scanner/driver/recovery gates。

因此：

- M1 已发布的 `2/7/6/7` assessed 分区只属于旧 HEAD `84cc5eb` 的证据，不能直接当作当前 HEAD 的结论。
- v1 固定 binding-set digest 并拒绝漂移，而其 source selector 覆盖新增的 `v29/` 文件；因此 v1 在当前 HEAD 会在 source/binding preflight 失败，而不只是生成一份 `incomplete` 文档。
- M2/M3 的 focused gates 全部通过，但仍是“可供后续绑定的直接证据”，不是当前 G2-Core pass。
- 需要 cross-coverage v2 或新增 G2-owned gates，并在当前 HEAD 重新生成、重读、重算证据。

### 3.2 upgrade switch 尚未实现

M3 只实现 dispose 生命周期。`scanner_driver.upgrade_switch` 明确为 `not_run`；`install → drain → switch → retire`、重启恢复与 stale-generation 排除没有生产实现和 gate。

这直接阻止 `G2-SCANNER-DRIVER` 整行关闭。

### 3.3 Driver prepare/finish 仍为 partial

M2 的 Command、Query、Session 在各自 closed surface 内通过，但：

- `prepare` 不支持 descriptor-bearing claim，不证明 provider send、V25 permit/owner 接线或其他 effect kinds。
- `finish` 只支持显式 legacy/no-V25 typed result；production V25 durable-result finish、projection-only finish 和 `known_not_sent` 投影未覆盖。
- `D-M2-01`、`D-M2-02` 仍 open。

这直接阻止 `G2-PORT-PROTOCOLS` 整行关闭。

### 3.4 其他 Core 行仍有明确残余

| 行 | 当前直接证据 | 未满足条件 |
|---|---|---|
| `G2-COMMAND-API` | root/owned install、reconcile/dispose、M2 command port | 完整 role × action × state 可达矩阵；root/reuse/child 全生命周期负例、零写、幂等对账 |
| `G2-PIN-COEFFECT` | pin freeze/withdraw/teardown/forgery、G3s replacement；P08 已覆盖 forged path/capability descriptor 零写 | coeffect closed edge set；专门的 budget freeze 证据；完整 coeffect positive/negative/replay 矩阵 |
| `G2-EVENT-MODES` | 五模式、snapshot、replay、allocator/commit ordering | child crash → recovery scanner → explicit unknown；lease expiry 不充当 not-sent 或重派许可 |
| `G2-LIFECYCLE-DEBT` | unknown/inverse debt、operator resolution、dispose barrier、G4 消费 | 本地 producer/consumer/recovery 的闭合矩阵；scanner 驱动的通用 lifecycle/debt 推进 |
| `G2-CONCURRENCY-BYPASS` | 双连接竞争、role ACL、trigger inventory、direct-write 拒绝 | 明列 role × table × write-entry × runtime-path 的闭合旁路矩阵；目前不是发现活跃绕过，而是缺完整证明 |

## 4. 完整 G2 额外阻塞项

六个 §4e.1 park 均进入 integrated 分母，不能因“归属下游”而自动关闭：

| Park | 当前状态 | 剩余条件 |
|---|---|---|
| `SUCCESSOR-READY` | G4 已有 scoped barrier 证据 | 7 debt kinds × 4 states ready 矩阵；debt insert/resolve × barrier 锁序；败方确定性、无遗漏 blocking debt、无重复 ready witness |
| `SUCCESSOR-CREATION` | G4 已有 terminal steer 证据 | 同 key/异 key 双 steer；steer × barrier/debt-resolution 并发；败方零写与确定性 replay/conflict |
| `DELIVERY-COMPLETION` | deferred / 无 producer | delivery declaration、完成矩阵，以及 terminal/ready/successor 不等于 delivery 的证明 |
| `DEBT-MATRIX` | deferred / producer matrix 未闭合 | cleanup、compensation、settlement、delivery 的生产 writer 与 kind×state 矩阵；replay/rollback/crash/concurrent-resolution，无重复债务、丢失 resolution 或 fixture 冒充 producer |
| `EXTERNAL-INVERSE` | deferred / 未绑定 | Cordis inverse → trusted effect-observation attempt receipt 的身份、绑定与 crash windows；外部 IO 必须在链接 DB 事务之外，不能作为事务内写入回滚或重放 |
| `FRESH-INSTALL` | deferred / 未实现 | fresh execution admission，或正式版本化合同修订 |

successor 两项旧理由“G4 authority absent”已过期；准确理由是完整矩阵与并发证据不足，而不是 G4 完全没有实现。

## 5. 偏差状态对账

| 偏差 | 当前状态 | 本次处理 |
|---|---|---|
| `D-G2-10` | open，C | replay contract 文档与实现仍需显式对账；不是已发现的 Core 行为失败 |
| `D-G2-15` | open，C | G2/G4 仍各有内联 allocator；合并未做，但 event/concurrency gates 通过 |
| `D-G2-17` | **closed** | 默认 body checking 下整链应用通过；动态 SQL 三处仍在关闭范围之外 |
| `D-G2-18` | open，C | 23 个 replacement（含 `debt_resolve`）的逐条合同对账与未覆盖分支 review 仍未完成 |
| `D-M2-01/02` | open，C | Driver prepare/finish partial |
| `D-M3-03` | recorded，C | M1 v1 不能绑定 M3，需 v2/new G2 gate |

`D-G2-17` 已关闭，任何仍把它列为 open 的汇总都是过期记录。

## 6. 最小关闭路径

1. **先确定关闭目标**：G2-Core 与 G2 integrated 必须分别声明；不能用 integrated 的 deferred 项反向阻塞 Core，也不能用 Core 进展冒充 integrated 完成。
2. **实现 upgrade switch**，补齐 `install → drain → switch → retire`、重启与 stale-generation gates。
3. **完成或正式收窄 Driver 合同**：要么补齐 production V25/projection-only finish，要么以版本化 scope amendment 明确不属 G2-Core；不能继续把 partial 当 pass。
4. **建立 cross-coverage v2 / G2-owned gates**，绑定 M2/M3 与当前 HEAD，逐行重算 Core/integrated verdict。
5. **补齐其余 Core 残余矩阵**，尤其是 command、coeffect、event recovery、lifecycle/debt 和 bypass matrix。
6. **对六个 park 逐项关闭或正式版本化 deferred**；full G2 关闭前必须明确 integrated 分母如何处理，不能静默改为 not_applicable。
7. 对 `D-G2-10`、`D-G2-15`、`D-G2-18` 做合同/重构对账，或明确保留为 accepted severity-C residuals；它们是清洁台账的收尾项，不是本次识别出的 A 级 Core 行为阻塞。
8. 重跑 base acceptance、全部 focused gates 与完整保护回归，再更新矩阵、台账和公开状态。

## 7. 本次确认的边界

- 没有修改生产 SQL、runtime、migration/profile 或 normative matrix 行结果。
- 没有把 M2/M3 的 scoped pass 升级为 G2 pass。
- 没有把 severity C 的合同/重构残余误报为已证明的行为缺陷。
- 没有要求新的 owner/signoff 审批层；个人实验项目按当前仓库约定执行。
- 私有 receipt/coverage 保持 ignored，不在公开文档复制 raw output、DSN、payload 或凭据。
