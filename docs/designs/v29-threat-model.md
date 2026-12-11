# V29 Threat Model（G0 freeze candidate）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | G0 冻结候选；待 owner 签认；签认前不是只读合同 |
| 上游 | 主设计 §6–§8、§11、§13、§17.2 |

## 1. 安全立场

V29 首版是受信插件体系，不是多租户敌对代码平台。受信不等于无约束：artifact 必须批准、不可变、可审计；插件不持 PG 凭据；capability 默认拒绝；process env 剥离 provider/PG secrets。

v1 不提供结构性同 UID fail-closed，不补 namespace/cgroup/seccomp。需要同 UID 隔离或不可信代码的 profile 在可验证控制冻结前保持关闭。

## 2. 资产

- PostgreSQL 权威账本、Request/SessionBinding、V25 ledger/boundary/outcome；
- artifact/source/cwasm/evidence 不可变字节及 digest；
- provider/model/tool secrets 与 PG DSN；
- capability handle、DispatchPermit、owner incarnation/fence；
- event ordering、run terminal digest、successor readiness。

## 3. 威胁边界

| 边界 | 威胁 | v1 控制 | 不承诺 |
|---|---|---|---|
| wasm guest↔backend | 内存/燃料/表/字节/深度逃逸、trap/ERROR/cancel 损 backend | zero-import/WASI-off、fresh instance、hard/cooperative/coarse/observed 分级、G5 故障向量 | coarse/observed 项不冒充 hard |
| host import | capability 伪造、越权 query/invoke、reentry 死锁/逃逸 | capability handle、query snapshot、G7 linker/回调错误防火墙/同 backend reentry | G5 不证明实 reentry |
| process | argv/env/cwd/fd 注入、runtime 替换、secret 泄漏 | absolute argv、env_clear、cwd allowlist、verified-bytes 私有 fd、process group、timeout/cap、credential stripping | 子进程后续传递性网络/文件/exec 逐项经 V25 |
| provider/gateway | 绕过 V25、误把 status 当探活、自动重发 uncertain | 受管方法分类、账本四标签、send_uncertain 禁止自动重发 | exactly-once provider 语义 |
| session/API | replay/conflict 混淆、cursor 越过未提交事件、successor 双写 | principal 级 key、canonical payload、同事务 binding/receipt、同快照 cursor、run 锁内 readiness | active session 扫描恢复 |
| restore | 旧恢复点缺行被当作 not-sent | restore epoch、高水位、owner generation 对账 | 缺行证明未外呼 |

## 4. Process/Gateway v1 方法分类

| 方法 | v1 分类 |
|---|---|
| `capabilities` | 本地声明 |
| `start` | 本地 admission，不单独构成外呼 |
| `send` | 受管 V25 动作 |
| `status` | 本地读 ledger/evidence；四个标签是账本分类，不是对端探活 |
| `reconcile` | 将 late evidence 交给 `reconcile_original`，不新派发 |
| `interrupt` | 只打向本次 one-shot 已有 process group；证明不了就禁用 |
| `cleanup` | 本地 residual 记账加已有收殓；收不干净保持 debt |
| `subscribe` | 本地事件；尾随 provider 流则 v1 禁用 |
| `close` | 本地关闭，不隐含 exactly-once |

## 5. 安全向量

| vector | 通过条件 |
|---|---|
| TM-WASM-001 | 未知 import/export load 拒绝 |
| TM-WASM-002 | trap/ERROR/cancel 后 backend 存活，错误边界不扩散 |
| TM-HOST-001 | 伪造/过期/revoked capability 全拒 |
| TM-HOST-002 | reentry 矩阵未通过前 host import 关闭 |
| TM-PROC-001 | shell/PATH 解释、relative argv、secret env 全拒 |
| TM-PROC-002 | symlink/runtime 替换、不可信 cwd、executable mode 未闭合 fail-closed |
| TM-PROC-003 | env 不含 provider/PG key；子进程继承审计通过 |
| TM-GATE-001 | gateway 不直接 spawn/provider 调用；send 经 V25 |
| TM-GATE-002 | status/reconcile 不触发新 dispatch；send_uncertain 不自动重发 |
| TM-UID-001 | 需要同 UID 隔离的 profile 默认关闭；不把 G5/G7 当 UID 边界 |
| TM-CURSOR-001 | cursor 不越过未提交低位；空页推进必须同快照 |
| TM-RESTORE-001 | restore 后 dispatch 默认关闭，缺行不得判 not-sent |

## 6. 禁用/关闭条件

- 不能验证 trusted root、owner/child UID、原子路径时 script mode 或相应 profile fail-closed；
- 不能证明 transitive IO 控制时，不得声称隔离；
- 不能证明对端幂等/wire key 时，去重依赖型 retry policy 拒绝；
- 不能完成 restore epoch 对账时 dispatch 保持关闭。
