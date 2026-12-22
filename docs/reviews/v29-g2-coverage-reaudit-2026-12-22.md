# V29 G2 覆盖矩阵复审（2026-12-22）

基线：`b323ff5`。范围：只重判 `docs/reviews/v29-g2-conformance-matrix.md` 中 7 条 `partial` / `not_run` 覆盖行和 6 条 §4e.1 park 的**当前证据、归属与剩余工作**；不实现 G2 功能，不关闭偏差，不把 G3/G4 的 gate pass 自动折算成 G2 coverage pass。

## 1. 裁决口径

本次区分三件事：

1. **规范行状态**：G2 receipt/coverage 当前只绑定 8 个 G2 gate，不能直接绑定 G3s、G3 closeout 或 G4 gate。因此本次不直接把下游证据写进 `evidence_gates`，也不升级规范行的 `declared_result`。
2. **候选状态**：下游证据已经可以改变我们对“还缺什么”的判断。本文给出 `candidate_pass` / `candidate_partial` / `still_not_run`，作为下一阶段矩阵修订和 gate 绑定的输入。
3. **park 归属**：旧 park 理由如已失效，必须改写为新的事实状态；但 `not_run` 只有在对应证据进入 G2 覆盖合同后才能改成 `pass`。

因此，本次复审后的规范计数暂时仍为 **2 pass / 2 partial / 11 not_run / 7 not_applicable**；变化的是证据判断和 park 归属，不是 receipt 口径。

## 2. 七条覆盖行逐项复审

| row | 原状态 | 当前证据 | 候选判定 | 剩余最小工作 |
|---|---|---|---|---|
| `G2-COMMAND-API` | partial | G2 root install 仍是 bounded slice；G3s live 已走 owned install、activation、reconcile/on/off、closing/drain、contribution/pin 与 scope fail-closed 路径（`v29/tests/test_cordis_slots.py:1343-1357`，277 live cases）。但 version 7 的实际 command kind 是 `command_install` / `command_reconcile` / `command_dispose`（`v29/cordis/schema_v2.sql:176`），不是五个独立方法 API。 | **candidate_partial；且 criterion/source 需先对账** | 把“install/scope/fiber/episode/contribution command API”改写为实际 advance command 合同，或明确它属于后续 port protocol；随后绑定 G3s owned-install/lifecycle 证据。 |
| `G2-PIN-COEFFECT` | not_run | G2 pin gate 证明冻结、撤回、teardown 与五类 forgery zero-write（`v29/tests/test_cordis_pin.py:530-538`）。G3s SLOT-003B/005/008/009/009B 进一步证明独立 pin、provider epoch/contract digest/frozen descriptor、withdraw→drain→replacement、原 pin 释放与 `seq DESC` inverse（`v29/tests/test_cordis_slots.py:830-1151`）。 | **candidate_partial** | 明确 coeffect 的 closed edge set；补齐 path/capability/budget 随 pin 冻结的显式向量，并把 G3s 证据纳入覆盖绑定。 |
| `G2-EVENT-MODES` | not_run | G2 E01–E14 已覆盖 emit/parallel/serial/bail/waterfall、snapshot freeze/isolation、replay、terminal variants、budget zero-write、allocator/commit ordering（`v29/tests/test_cordis_events.py:1113-1130`）。G4 证明 barrier 不创建 event-dispatch children（`v29/tests/test_terminal_barrier.py:191-195`）。 | **candidate_partial** | 设计 §5.6 的 child crash → recovery scanner → explicit `unknown` lane 仍无 scanner/gate；补该 lane 后才能 pass。 |
| `G2-LIFECYCLE-DEBT` | partial | G2 已有 run_start/model unknown、inverse debt、dispose barrier、operator resolution；G3s 增加 replacement/withdraw/drain/inverse；G4 增加完整 run loop、terminal barrier、blocking debt→ready、`accepted_unknown` 仍阻塞、resolved 后放行（`v29/tests/test_terminal_barrier.py:268-291`）。G3 closeout 增加 compensation/not-sent/visibility 与 settlement projection 的 scoped 证据。 | **candidate_partial** | scanner 驱动的 lifecycle 推进、完整 cleanup/compensation/settlement/delivery debt producer matrix，以及 G3/G4 证据的 G2 绑定仍未完成。 |
| `G2-SCANNER-DRIVER` | not_run | 没有 `v29/cordis/scanner.py` 或 keyset scanner gate。G3s replacement 是测试显式驱动，不是生产 scanner；G4 worker 是 run driver，不是 upgrade/dispose switch driver。 | **still_not_run** | 实现并 gate keyset scanner、`deferred` 零写结果、upgrade install→drain→switch→retire、dispose switch driver。 |
| `G2-CONCURRENCY-BYPASS` | not_run | G2 双连接 gate 证明单写口竞争与 allocator 顺序；D-G2-16 关闭后 business role 无表级 INSERT/UPDATE/DELETE，唯一写口为 `advance`（`v29/tests/test_cordis_role_audit.py:258-274`）。GC-08 静态 gate 也禁止 runtime projection 直写 frozen effects/runs（`v29/tests/test_settlement_projection.py:451-461`）。 | **candidate_partial** | 现有证据覆盖角色 ACL 与已知 runtime 文件，不是所有写路径的穷尽 bypass proof；需把 direct-write、role、runtime static 和并发证据合成一个明确的 bypass matrix。 |
| `G2-PORT-PROTOCOLS` | not_run | 四个 Protocol 只有类型声明（`v29/cordis/ports.py:659-687`）；`test_session.py` 只静态检查方法集合（`v29/tests/test_session.py:291-294`）。G4 有具体 session/driver 实现，但没有四端口 conformance gate。 | **still_not_run** | 为四个端口分别建立实现清单、请求/响应 closed schema、错误与零写/事务边界向量。 |

## 3. 六个 §4e.1 park 重新归属

| park | 旧理由是否仍成立 | 当前证据 | 新归属 / 候选处置 | 剩余条件 |
|---|---|---|---|---|
| `G2-PARK-SUCCESSOR-READY` | **不成立** | G4 已有持久六阶段 barrier、`ready_for_successor` witness、replay 无第二写、blocking debt 在 ready 前阻塞（`v29/tests/test_terminal_barrier.py:177-205,268-291`）。 | 转交 **G4 owner**；`candidate_partial` | 绑定 G4 barrier gate；补 7 种 debt kind × 4 种 state 的 ready 矩阵与 debt insert/resolve 对 barrier 的并发锁序证据。 |
| `G2-PARK-SUCCESSOR-CREATION` | **不成立** | G4 terminal steer 在 readiness 前拒绝且零写；ready 后只创建一个 successor、binding generation 同事务递增、exact replay 返回原 successor（`v29/tests/test_terminal_barrier.py:207-266`）。 | 转交 **G4 owner**；`candidate_partial` | 绑定 G4 gate；补同 key/异 key 双 steer 与 steer×barrier/debt-resolution 并发。G4 fresh run 不经 G2 `run_start` successor 是 D-G4-06，不能混同于 terminal successor creation。 |
| `G2-PARK-DELIVERY-COMPLETION` | **仍成立** | G4 snapshot 有 delivery 词汇/state（`v29/runtime/session.py:26,330-331`），没有 delivery declaration producer 或完成矩阵。 | 保留 park；预归属 **G8 / delivery authority** | 建立 delivery declaration、完成证据与“terminal/ready/successor 不等于 delivery”的 gate。 |
| `G2-PARK-DEBT-MATRIX` | **部分不成立** | G3 有 compensation/not-sent/visibility 与 settlement projection scoped 证据；G4 barrier 消费 blocking debt。但 G2 debt gate 仍只生产 dispatch/execution/inverse，cleanup/delivery producer 仍不存在（`v29/tests/test_cordis_debt.py:743-751`）。G3 vector 中的 Cordis compensation debt 是显式 fixture，不是生产 writer（`v29/g3_vector_runner.py:693-712`）。 | 保留 park，但改理由为 **producer matrix 未闭合**；G3/G4 提供部分输入 | 建立 cleanup、compensation、settlement、delivery 的生产 writer、kind×state 矩阵及 replay/rollback/crash/concurrent-resolution lanes；最终集成适合 G8。 |
| `G2-PARK-EXTERNAL-INVERSE` | **仍成立** | G3 有 external obligation、boundary、evidence、settlement 原语，但没有 Cordis inverse → trusted effect-observation attempt receipt 的绑定 gate。 | 保留 park；归属 **G2 + G3 联合接口** | 定义 inverse effect/观测域/attempt/receipt 身份与绑定，外部 IO 不进入链接事务；补 link/boundary/execute/evidence/settle/consume crash windows，最终验收适合 G8。 |
| `G2-PARK-FRESH-INSTALL` | **仍成立** | fresh `policy_ref='chat_tool'` 仍被 B5 preflight 拒绝；测试通过历史 fixture 改写已有 install 来构造 run（`v29/tests/test_cordis_debt.py:318-363`）。 | 保留 park；归属 **G2 admission / G4 integration** | 要么实现受控 fresh execution admission，要么正式修订合同；不能继续用历史 fixture 冒充 fresh install。 |

## 4. 结论与下一阶段输入

- **没有一行可保守升级为 pass**；successor 两项也仅是 `candidate_partial`，还缺完整矩阵和并发证据。
- **可以降级的认知**：pin/coeffect、event modes、concurrency bypass 已不再是“完全无证据”，而是有下游 scoped 证据、尚缺 G2 绑定的 `candidate_partial`。
- **必须保持 not_run 的**：scanner/driver、四个 port protocols、delivery completion、external inverse link、fresh execution install。
- **两个 park 的理由已过期**：successor ready 与 successor creation 现在由 G4 提供直接证据；不能继续写“G4 authority absent”。
- **一个 park 部分过期**：debt matrix 不能再写“no producer exists”；准确理由是“没有完整 Cordis producer matrix，且现有 compensation 证据含 fixture/scoped lanes”。
- **规范状态暂不升级**：G2 receipt 只能绑定 8 个 G2 gate。下一阶段应先决定是扩展 G2 coverage contract 接受跨 gate 证据，还是为这些行新增 G2 gate；否则直接改 `declared_result` 会制造未绑定的 pass。

## 5. 复现与边界

本复审读取当前 tracked 源码和已有 gate 定义，不重新运行 live gate，不产生新的 gate evidence。引用 counts 来自各 matrix 的 2026-12-22 现行记录。任何 `candidate_*` 都不是 G2 pass；G2 仍为 **not closed**。

## 6. 矩阵合同校验

更新 park/criterion 文字后，规范结果计数仍为 2 pass / 2 partial / 11 not_run / 7 not_applicable，但 matrix row-set digest 变为：

`d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`

已实跑：

- `.venv/bin/python v29/tests/test_g2_evidence.py`：405 cases，exit 0；
- `.venv/bin/python v29/tests/test_g2_accept.py`：60 cases，exit 0；最新 G2 coverage run 为 `58895d80-3c3f-4f7a-843f-2b238a190966`，coverage digest `21317c3498126dc7b48b54e2e018c12c70bbc08b509201e0e1cb81606c18e4f6`，partition 保持 2/2/11/7。

该 receipt 只证明更新后的矩阵可被现有 G2 合同解析、派生和绑定；它不把任何 `candidate_*` 升级为 pass。
