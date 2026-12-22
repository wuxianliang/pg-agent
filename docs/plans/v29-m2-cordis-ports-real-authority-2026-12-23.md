# V29 M2 — Cordis Ports: Real Authority Slice

日期：2026-12-23。状态：**实施计划就绪；尚未实现、尚未运行 M2 验收**。
基线：`main` / `701a380`（2026-12-23 planning 时实测）。
LoopX：Goal `v29-g2-ports-m2`；Todo `todo_d381066566a6befa0d59a05b`。

> **规划 provenance / degraded fallback**：本轮先按要求调用 RepoPrompt **Deep Plan**，但两次 Codex dispatch 均失败；随后 `context_builder` 也超时。因此本文件是降级产物：以主工作区 `701a380` 的真实源码、既有 M1/G2/G4 文档和测试结构直接扩写 partial draft，不是 Deep Plan 成功报告，也不伪称 Oracle/design review 已通过。后续实施仍按用户要求，在本计划落盘并审阅后另起 **Orchestrate**；本轮不实现代码。

## 1. 目标、非目标与完成定义

### 1.1 目标

为 `v29/cordis/ports.py:659–687` 的四个 Protocol 建立**逐方法、可执行、可反驳**的实现映射，并交付真实 adapter：

1. `CordisCommandPort.execute(bytes) -> bytes`：唯一领域写路径是 `v29_cordis.advance(uuid, bytea)`；只构造三种 command kind，身份来自数据库 `session_user`。
2. `CordisQueryPort.query(bytes) -> bytes`：真实、只读、稳定分页；用既有 principal/request-actor 关系实现安全的可见性子集，不新增 ACL/RLS/DDL。
3. `CordisSessionCommandPort.send(bytes) -> bytes`：复用 G4 `SessionAPI` / `SessionPort.send` 与 SQL 六动词；把 test-local `SqlSessionPort` 安全提升为生产模块。
4. `CordisDriverPort.prepare/finish`：在真实 `CordisSqlDriver.step/settle/refresh` 之上提供 owner-thread handoff，保留 claim/token、projection-only recovery 和异常语义；无法证明的分支明确不覆盖，绝不补假实现。

每个生产 adapter 与它的 live proof 同一切片交付。M2 有自己的 static/live gates、method matrix 和证据记录；**不修改、不重封、不重解释 M1 历史**。

### 1.2 明确非目标

- 不恢复已撤回的 28-method API，不增加 `scope_*` / `fiber_*` / `episode_*` / `contribution_*` SQL 写入口。
- 不为 scope/fiber/episode/contribution 建第二 writer、第二 receipt、SessionBinding、连接池/连接系统或通用 lifecycle planner。
- 不实现 scanner、auto-dispose、upgrade switch、后台 reclaim、自动重试或外部 IO 重放；这些仍是 M3/后续范围。
- 不把 G7 query handle 当作本 QueryPort，不把 fixture 的 writer 当作生产 adapter。
- 不新增数据库迁移、表、触发器、GRANT、RLS、DDL 或 canonical SQL artifact 变更。
- 不实现真实 provider/network IO；live gate 使用既有 deterministic `FakeProviderGateway`。
- 不改 `tools/check_g3_regression.py` 的 registry/count，不把 M2 新 gate 塞进既有 24/1213 分母。
- 不更新 `.loopx`，不 commit/push；本轮唯一交付是本计划文件。

### 1.3 完成定义

只有下列条件同时满足才可称 M2 完成：

- 四个 Protocol 的声明保持原样；四个实现逐方法有真实生产入口和 live witness。
- Command 三种 kind、reconcile 五种 action 的受支持路径、replay/conflict/error/rollback/unauthorized 矩阵通过。
- Query 的受支持方法有独立 SQL readback、稳定 keyset 分页和 `not_found` / `not_visible` 判别；不支持方法显式拒绝。
- Session 六动词通过生产 `SqlSessionPort` + `SessionAPI`，并保留 G4 static/live 原计数。
- Driver `prepare/finish` 证明真实 claim/settle、exact replay、stale token、projection-only 不重发及异常转 unknown；任何残余在 M2 matrix 标 partial/uncovered。
- 保护性回归保持 24 gates / 1213 cases、aggregate 19/19、G2 8/2585、G1 digest 不变。
- M2 matrix/deviation/README 只记录实测结果；M1 的 `2/7/6/7` 与两个 `incomplete` 仍是旧 source binding 下的历史事实。

## 2. 权威链与已测事实

### 2.1 权威优先级

实际 SQL ABI 与角色/事务行为优先于设计笔记概括；生产 runtime 优先于 test-local fixture；既有 frozen gate 的已测结果只适用于其原 source binding。发现冲突时先修计划/实现假设，不改 SQL 或旧 gate 追数字。

| 事实 | 源码/证据 | 对 M2 的约束 |
|---|---|---|
| 四 Protocol 只有声明 | `v29/cordis/ports.py:659–687`；`v29/tests/test_session.py:286–309` | 不得给 Protocol 加默认实现、helper 或 DB import；实现放独立模块。 |
| 唯一领域 writer | `v29/cordis/schema_v2.sql:221–440` | 只调用 `advance(uuid,bytea)`；G4 六动词是既有 session authority，不是新领域 writer。 |
| Command 闭集 | 同文件 `:258–269`、`:3710–3736`、`:1595–1601`、`:5173–5178` | kind 仅 install/reconcile/dispose；reconcile action 为 on/off/retry/ensure/advance；adapter 不扩大 payload。 |
| 双层 canonical 校验 | 同文件 `:228–269` | 外层必须 canonical；`body.canonical_bytes` 必须逐字节等于 payload canonical JSON。 |
| 身份与 effect ID | 同文件 `:28–30`、`:68–71`、`:278–295` | `principal_id(session_user)=md5(login)::uuid`；effect ID 由 principal/kind/request_key 派生；payload principal 不可信。 |
| Replay 不是统一“首答字节” | 同文件 `:285–294` | 一般返回 stored response；committed install replay 会把 disposition 改为 `replay`。测试按 SQL 实际行为断言。 |
| Deferred 可能无 receipt | 同文件 `:429–432`、`:1898–1963` | dispose/reconcile continuation 的 deferred 不是成功终态；adapter 原样返回，不自动循环。 |
| Continuation 强身份 | 同文件 `:1898–1935` | `cordis/reconcile/<parent>/<ordinal>` 只接受原 actor、原 payload、ready/unsettled 的精确 child。 |
| 实际 EXECUTE grants | 同文件 `:6916–6917`；`v29/runtime/schema_v1.sql:1316–1323` | `advance` 仅 loader/runtime；G4 六动词仅 runtime。operator 的 `role_allowed` 不能替代 grant。 |
| Query 现有读权限 | `v29/cordis/schema_v1.sql:792–806` | runtime/readonly 有宽 SELECT；loader 另有 install INSERT。没有通用 caller RLS/ACL；只能按既有 actor/principal 关系收窄。 |
| Session facade | `v29/runtime/session.py:358–458` | 六动词由 `SessionAPI` 构造 canonical request，`SessionPort.send` 返回 canonical bytes。 |
| Test-local SQL session port | `v29/tests/test_agent_loop.py:39–52` | 仅测试夹具；必须提取到生产模块并保留方法白名单，不能直接引用 test class。 |
| 生产 SQL driver | `v29/runtime/cordis_sql_driver.py:25–199` | 真实方法是 `step/settle/refresh/observe`；`step` claim 后返回，外部 IO 在事务外。 |
| Projection-only recovery | 同文件 `:135–161`；`v29/runtime/worker.py:157–259` | 已 claimed 且有 committed settle receipt 只允许 projection，绝不二次 send；`known_not_sent` 不映射为 failure。 |
| M1 结果 | `docs/plans/v29-m1-g2-core-cross-coverage-2026-12-22.md:131–169` | 旧 binding：base `2/2/11/7`，assessed `2/7/6/7`，两个 `incomplete`；不是 M2 输入证据。 |
| M1 source selector | `v29/g2_cross_coverage.py:1180–1221` | 新 tracked Python 会改变 tracked source/binding digest；不得改 expected pin 或 reseal M1。 |
| G2 PORT row 要求 | `docs/reviews/v29-g2-core-scope-v1.json:1061–1114` | 四方法要求 closed schema、replay/conflict/error、zero-write、事务与 recovery；静态方法集合不算实现。 |
| 保护性回归基线 | `docs/reviews/v29-g4-conformance-matrix.md:9–39`；M1 §10/§12 | 保持 24/1213、19/19、G2 8/2585、G4 四项与 G1 digest。 |

### 2.2 复用的测试设施

- G2 command/live 世界：`v29/tests/cordis_b5_fixture.py:379–489` 的真实 login 与 `scratch_chain`；其 `snapshot/snapshot_diff`（`:71–110,919–1046`）可做独立全表 readback。
- G4 世界：`v29/tests/test_agent_loop.py:184–231` 的 `_open_world()`；production projection 世界：`v29/tests/test_settlement_projection.py:51–100` 的 `open_world()`。
- 可复用 fixture 的**读与 setup**，但 M2 的断言必须调用新生产 adapter；不能把 `fx.advance`、`fx.command` 或 `SqlDriver` 当被测写入口。
- 新 gate 不使用真实 provider，不打开外部 socket，不占用网络或真实数据库。

## 3. 四 Protocol 方法映射表

| Protocol / 方法 | 生产实现 | 真实权威入口 | 输入/输出 | 覆盖结论与边界 |
|---|---|---|---|---|
| `CordisCommandPort.execute(request_canonical)` | `v29/cordis/command_port.py::SqlCordisCommandPort.execute` | `SELECT v29_cordis.advance(%s::uuid,%s::bytea)` | canonical command envelope bytes → canonical success/deferred/error bytes | 真实覆盖三 kind；不含 claim/settlement 公共 API、28 methods 或直接表写。 |
| `CordisQueryPort.query(request_canonical)` | `v29/cordis/query_port.py::SqlCordisQueryPort.query` | 固定参数化 SELECT，`REPEATABLE READ READ ONLY` | canonical query DTO bytes → canonical result/error bytes | 真实覆盖 effect/request/session 的本人读取与 effect keyset list；通用资源 ACL 明确不支持。 |
| `CordisDriverPort.prepare(dispatch)` | `v29/cordis/driver_bridge.py::CordisSqlDriverBridge.prepare` | `CordisSqlDriver.step(run_id, allow_dispatch=True)` | closed `{run_id}` → `DriverStep` | 真实 claim/token/context；不做 provider IO，不持有 DB transaction。 |
| `CordisDriverPort.finish(result)` | 同类 `finish` | `CordisSqlDriver.settle(run_id,effect_id,token,outcome)` | closed `{run_id,effect_id,token,outcome}` → canonical parsed response | 真实 settle/replay/stale-token；projection-only 或 missing outcome 拒绝，不伪造成功。 |
| `CordisSessionCommandPort.send(request_canonical)` | `v29/runtime/sql_session_port.py::SqlSessionPort.send` | 固定映射到 `v29_cordis.session_{start,poll,wait,cancel,steer,respond}(bytea)` | G4 canonical request bytes → G4 canonical response bytes | 六动词真实覆盖；SessionBinding/requests 仍由 SQL 同事务管理。 |
| 既有 runtime `observe/step/settle/refresh` | `CordisSqlDriver` 原方法 + bridge 委托 | 原 SQL read / `advance(_v2)` / `session_refresh_run` | 原签名不变 | 不声称它们就是 `prepare/finish`；bridge 是显式适配，worker 原路径保持可用。 |

**静态硬约束**：`ports.py` 四个类仍各只有上表方法，函数体只有 `...`，无 DB/network/provider/process import。实现类可以额外提供 runtime 兼容方法，但不得反过来扩大 Protocol。

## 4. Command adapter 设计

### 4.1 公共形状与纯构造器

新增 `v29/cordis/command_port.py`：

```python
build_command_request(kind: str, request_key: str, payload: Mapping[str, Any]) -> bytes
class SqlCordisCommandPort:
    def __init__(self, connection: Any) -> None: ...
    def execute(self, request_canonical: bytes) -> bytes: ...
```

`build_command_request` 只接受 `command_install|command_reconcile|command_dispose`，生成：

```json
{"v":1,"class":"command","claim":null,"body":{"op":"admit_and_apply","kind":"...","request_key":"...","canonical_bytes":"<base64(canonical payload)>","payload":{...}}}
```

构造器不做数据库访问，不接受 principal/effect_id 参数。`execute` 接收的 `request_canonical` 是**整个信封**；通过校验后把原字节原样传给 SQL，不重新序列化。

### 4.2 本地前置校验（任何失败都不调用 advance）

- 必须 bytes/bytearray；UTF-8、严格 canonical JSON、无重复 key、无 float/exponent、无 unsafe int、无 trailing newline。
- 外层恰为 `{v,class,claim,body}`；`v=1`、`class=command`、`claim=null`。M2 adapter 不接受可选 `receipt_key`，也不接受 claim/success/failure/unknown。
- body 恰为 `{op,kind,request_key,canonical_bytes,payload}`；`op=admit_and_apply`；kind 闭集；request_key 为非空 text 且长度 1..512；payload 为 object。
- base64 严格解码，结果必须等于 `canonical_json_bytes(payload)`。
- reconcile payload 必须是 `{fiber_id,action,expected_control_seq}`；UUID 为规范文本；action 为 on/off/retry/ensure/advance；`expected_control_seq` 为非 bool int，范围 `0..9223372036854775807`。
- `action=advance` 当且仅当 request_key 匹配 `cordis/reconcile/<parent-uuid>/<0..15>`；其他 action 不得使用该保留前缀。
- install 的完整领域 shape 仍以 SQL `install_preflight` 为权威；adapter 只做通用 envelope/base64/reconcile 校验，不复制整张领域校验表。
- dispose payload 在 adapter 层只要求 object；SQL 负责 `{install_id}` 精确闭集和 UUID 校验。

本地错误抛 `CordisCommandValidationError`，不制造 SQL receipt，不返回伪造的 SQL response。

### 4.3 身份、事务与调用顺序

1. 调用方注入已认证、IDLE、非 autocommit 的 DB-API connection；adapter 不建连接、不 import psycopg。
2. 同一 connection 先 `SELECT session_user`，再 `SELECT v29_cordis.principal_id(%s)` 与 `SELECT v29_cordis.effect_id_for(%s,%s,%s)`，参数来自该 login 和已校验 kind/key。不得在 Python 重写一套 md5/sha 作为权威。
3. 只执行 `SELECT v29_cordis.advance(%s::uuid, %s::bytea)`；禁止任何 domain `INSERT/UPDATE/DELETE`，禁止调用 fixture。
4. 返回值必须为 canonical bytes：success/deferred 形状为 `{v,disposition,effect_id,emitted,revision,claim}`，可选 `reason`；error 形状为 `{v,error:{code,detail}}`。error code 使用 SQL 24-code 闭集；disposition 对 command 限 `committed|replay|deferred`。
5. 成功取得 canonical response 后由 adapter `commit`。解析、SQL 或 commit 异常时 `rollback`，然后抛 adapter error；不得吞异常后返回 success。
6. SQLSTATE `42501` 映射为 canonical `unauthorized` 并 rollback；其他 SQLSTATE 保留为 adapter/transport error，不能一律伪装成业务拒绝。
7. commit 结果不确定时抛 `CordisCommitUnknown`：不自动重发、不声称成功；只允许用新的只读连接做 authoritative reread 后再决定。M2 不实现自动恢复循环。

### 4.4 Replay / conflict / deferred 合同

- exact replay：same session_user + kind + request_key + canonical payload；SQL 返回 stored response。install committed replay 的 disposition 为 `replay`，不得错误断言与首答整串字节相同。
- same key/different payload 或 kind：SQL `request_conflict`；adapter 原样返回，domain/receipt/allocator 零变化。
- 非 install 的 stored response 按 SQL 原样返回；adapter 不额外叠加 replay 标记。
- `deferred` 是合法非终态；adapter 不循环 `advance` action、不自动 dispose、不把 deferred 当 committed。
- continuation 的 actor/payload/key 不符由 SQL 拒绝；adapter 不得替换 actor 或补 payload。

## 5. Query adapter 设计

### 5.1 受支持范围（保守但可实施）

新增 `v29/cordis/query_port.py`：

```python
build_query_request(method: str, query: Mapping[str, Any]) -> bytes
class SqlCordisQueryPort:
    def __init__(self, connection: Any) -> None: ...
    def query(self, request_canonical: bytes) -> bytes: ...
```

M2 只支持下列闭集；其他 method 返回 `unsupported_method`，不动态拼 SQL、不接受 caller SQL/table/column：

| method | 封闭 query | 可见性权威 | 结果 |
|---|---|---|---|
| `effect.get` | `{effect_id}` | `effects.request_actor = session_user` | 单个 effect projection |
| `effects.list` | `{after_effect_id: string|null, limit: int}` | 同上 | 按 effect_id 升序的 page |
| `request.get` | `{request_key}` | `requests.principal = principal_id(session_user)` | 单个 request projection |
| `session.get` | `{session_id}` | `session_bindings.principal = session_user` | 单个 binding projection |

这些关系是当前 schema 已有事实，不是新 ACL。**不支持**任意 scope/fiber/episode/contribution/pin/run 的通用 get/list，也不声称跨 principal 授权。若后续产品要求通用资源 ACL，需另立合同；本 M2 不新增 GRANT/RLS/DDL。

### 5.2 Canonical DTO

请求：

```json
{"v":1,"method":"effect.get","query":{"effect_id":"uuid"}}
```

响应成功：

```json
{"v":1,"ok":true,"result":{...},"next_after":null}
```

`next_after` 仅 list 出现且非 null；get 的响应不含该字段。错误：

```json
{"v":1,"ok":false,"error":{"code":"not_found|not_visible|invalid_args|cursor_invalid|unsupported_method"}}
```

`limit` 为 1..100，默认 50；拒绝 bool、float、0、负数、超限。UUID/request_key 严格校验；`after_effect_id` 只能是 UUID 或 null。错误 detail 固定为空 object，不回显 SQL、DSN、角色名或私有 payload。

### 5.3 只读、快照与稳定分页

1. 调用方提供 IDLE、非 autocommit connection；adapter 不建连接。
2. 先做纯 DTO 校验，再 `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY`。
3. 所有 method 使用固定参数化 SELECT；projection 字段显式列举，时间值由 SQL JSON projection 转为字符串，避免 Python datetime 进入 canonical encoder。
4. `effect.get` / `request.get` / `session.get` 在同一快照先判断存在，再判断 actor/principal：不存在 → `not_found`；存在但属于他人 → `not_visible`；本人才返回 projection。不得把权限拒绝解释为不存在。
5. `effects.list` 使用 `WHERE request_actor=session_user [AND effect_id>%s] ORDER BY effect_id LIMIT %s`；`next_after` 是最后一行 ID，无更多为 null。UUID keyset 不用 OFFSET，避免插入/删除导致跳页。
6. “稳定分页”指单次 REPEATABLE READ 快照内存在性/可见性/page 一致，以及跨请求 keyset 无重复；不承诺跨多个独立请求的长期 snapshot token。
7. 正常或错误退出均 `rollback` 结束只读事务；不 commit、不写 receipt、不调用 allocator。若 connection 不支持所需事务模式，fail closed，不降级为 autocommit 查询。
8. `v29_loader_admin` 虽有 install INSERT，也不改变 Query adapter 的 SQL 只读性质；adapter 不获得或使用该写权限。生产调用方应注入 runtime/readonly connection。

### 5.4 独立 readback 证明

live gate 必须用 bootstrap/独立只读连接执行与 DTO 对应的 SQL，逐字段比较 adapter 结果；不能复用 adapter 的 row builder 作为 expected。负例同时验证：

- 他人 effect/request/session 返回 `not_visible`，且不泄漏其 projection；
- 随机不存在 ID 返回 `not_found`；
- unsupported method、非法 cursor/limit/UUID 在 SQL 前拒绝；
- list 在新增/删除无关行后按 keyset 继续，无重复、无跳页；
- 整个 query 前后 domain/receipt/allocator snapshot 完全一致。

## 6. Session-command adapter：安全提升 G4 路径

### 6.1 生产提取

新增 `v29/runtime/sql_session_port.py::SqlSessionPort`，保留现有构造器 `__init__(connection)` 与 `send(request_canonical: bytes) -> bytes`：

- 在 `v29/runtime/session.py` 增加纯函数 `validate_session_request(request_canonical) -> dict`：严格 canonical parse，外层恰为 `{v,method,payload}`，`v=1`，method 为六动词，payload 为 object。无 DB/IO。
- `send` 先调用该纯校验，再用**常量映射**选择 SQL 函数名；禁止 `f"session_{method}"` 直接信任 caller 字符串。
- SQL 为 `SELECT v29_cordis.session_<verb>(%s::bytea)`；返回 bytes 原样交回 `SessionAPI`。
- 保持现有事务行为：取得 canonical response 后 commit；异常 rollback 后抛；不把 poll/wait 擅自改成另一种事务合同。
- 不 import DB driver，不新建 connection，不 import provider/network/process；因此 `test_session.py` 对 runtime 的结构约束仍成立。
- `v29/tests/test_agent_loop.py` 删除 test-local `SqlSessionPort`，改为 `from v29.runtime.sql_session_port import SqlSessionPort`；`SqlDriver` 仍是 test-only，不提升。

### 6.2 不复制 session authority

- `SessionAPI.start/poll/wait/cancel/steer/respond` 继续负责 principal/client key → session UUID、payload 构造、cursor/wake/disposition 校验。
- SessionBinding、requests、run、events、successor readiness 仍由 G4 SQL 六动词在同一权威事务中写入。
- adapter 不另建 receipt，不直接写 `session_bindings` / `requests` / `runs` / `effects`，不实现 `session_refresh_run` 或 barrier 的公共替代入口。
- exact replay / same-key conflict / stale generation / unauthorized 全部以 SQL response 为准；生产 adapter 不“修复”业务结果。

### 6.3 Live proof

在真实 `g4` scratch chain 上使用生产 `SqlSessionPort` 构造 `SessionAPI`，至少证明：

1. `start` 成功后有独立 SQL 可读的一个 binding、run、receipt 和首 model effect；
2. start exact replay 返回同 run/replay，domain/receipt/allocator 零新增；
3. same key/different payload 为 `request_conflict` 且零写；
4. poll/wait/cancel/steer/respond 各至少一个真实正例或既有语义负例，并保留 G4 原 static/live gate；
5. 非 runtime login 调用六动词 fail closed，无 binding/receipt 写入；
6. method injection、非 canonical request、未知 method 在 SQL 前拒绝。

## 7. Driver bridge：prepare/finish 的真实语义

### 7.1 适配而非重写

新增 `v29/cordis/driver_bridge.py::CordisSqlDriverBridge`，组合既有 `CordisSqlDriver`，不复制 claim/settle SQL：

```python
prepare(dispatch: Mapping[str, Any]) -> DriverStep
finish(result: Mapping[str, Any]) -> Mapping[str, Any]
observe/step/settle/refresh  # 仅委托，供 RuntimeWorker 兼容
```

`prepare`：

- 输入恰为 `{"run_id": "<uuid>"}`；拒绝 effect_id/token/outcome 等 caller 注入字段。
- 调 `CordisSqlDriver.step(run_id, allow_dispatch=True)`；无 ready effect 返回 None。
- 原样保留 `DriverStep.effect_id/kind/input/context/token`；token 必须来自 SQL claim response 的 `{attempt,fence,owner}`。
- 若 context 含 `projection_recovery_only=true`，原样返回并标记不可 dispatch；bridge 不发送、不重新 claim、不自动 finish。
- `prepare` 返回时所有 DB read/claim transaction 已结束；owner thread 在返回后执行 gateway。

`finish`：

- 输入恰为 `{"run_id","effect_id","token","outcome"}`；UUID/text/token/outcome 严格校验。
- `outcome` 必须是 owner thread 用既有纯函数 `settlement_envelope(step, ExecutionResult)` 生成的 closed v1 envelope；`outcome.claim` 必须与 token 完全相等。
- 调 `CordisSqlDriver.settle(...)`；只接受 committed/replay，stale token 由 SQL 拒绝且零写。
- projection-only step 不接受普通 outcome，返回明确 bridge refusal；必须走既有 `SettlementProjectionWriter.project_effect`，不重发外部动作。
- `known_not_sent` 不调用 finish，不转 failure；留待 production projection/recovery。
- gateway 异常在 DB 外映射为 `ExecutionResult("send_uncertain", cleanup="unknown", ...)`，再生成 `unknown` envelope；finish 只提交该权威结果。
- commit 异常/ambiguous result 不自动重放；抛出并保留 claim/durable facts 供恢复。

### 7.2 与 RuntimeWorker 的关系

- `RuntimeWorker` 已有顺序必须保持：refresh → observe → terminal/blocked/cancel 检查 → step → projection-first → 外部 send → projection/settle → refresh/observe。
- bridge 的 `observe/step/settle/refresh` 仅委托，因此现有 worker 无需第二套 loop。
- M2 live driver lane 必须**实际调用 `prepare` 和 `finish`**，不能只证明委托后的 worker step/settle。
- owner-thread 顺序：`prepare({"run_id"})` → 构造 `GatewayDispatch` → `FakeProviderGateway.send`（无 DB transaction）→ `settlement_envelope` → `finish(...)`。
- 不把 `prepare` 命名误解为“打开并持有 DB transaction”；不把 `finish` 误解为 provider cleanup。provider cleanup 仍属 gateway/worker。

### 7.3 覆盖判定

若上述 bridge 能保留所有下列事实，则 `prepare/finish` 可在 M2 matrix 标**真实覆盖（bounded）**：claim/token 来自 SQL；exact replay 零写；stale token 拒绝；projection-only 不重发；send exception → unknown；known_not_sent 不伪造失败；DB transaction 不跨外部 IO。

若实现时发现 `CordisSqlDriver` 的 production projection 分支无法通过该 closed handoff 无损表达，则停止扩大 adapter：保留已证明的 `prepare/finish` 子集，把该分支在 M2 matrix 标 `uncovered/partial`，G2 PORT-PROTOCOLS 不得因此升 pass。**不允许 NotImplemented conformance、恒真 success 或另起 scanner/planner。**

## 8. 事务、错误、replay 与 zero-write 合同

| 场景 | Command | Query | Session | Driver bridge |
|---|---|---|---|---|
| 本地 malformed/noncanonical | SQL 前拒绝；无 receipt | SQL 前拒绝；无查询 | SQL 前拒绝 | 拒绝 handoff |
| exact replay | SQL stored response；install disposition=replay；零 domain write | 不适用；read 无 receipt | SQL replay；零 binding/run/receipt 写 | settle replay；零 domain write |
| same key/different payload | `request_conflict`；零写 | 不适用 | `request_conflict`；零写 | token/outcome drift 拒绝；零写 |
| unauthorized | canonical unauthorized 或 fail-closed adapter error；零写 | 只读且按 actor/principal 过滤；无提权 | SQL fail closed；零写 | runtime claim/settle 权限由 SQL 决定 |
| not found vs hidden | SQL `not_found_or_denied` | 明确 `not_found` / `not_visible` | 保留 G4 `not_found_or_denied` | 保留 SQL/refusal，不伪造 |
| deferred | 原样返回；不自动推进 | 不适用 | 不适用 | projection-only/refused 停止 |
| rollback | domain/receipt/allocator 全恢复 | 只读 rollback | domain/receipt/allocator 全恢复 | claim 未提交则回滚；已提交 claim 留恢复 |
| ambiguous commit | `CordisCommitUnknown`；不自动重发 | 无写 | 不自动重发 | 不自动重发；保留 durable facts |
| external IO | 禁止 | 禁止 | 禁止 | 仅在 prepare 返回后、finish 之前 |

**Zero-write 的测量定义**：使用 fixture 的独立全表 snapshot（含 `xmin`）比较 domain 表、requests、events、`event_allocator`、session_bindings；不能只比 row count。rollback lane 必须在真实未提交事务上注入 commit 前失败/连接中断，并确认所有表与 allocator 恢复到 before snapshot。

## 9. 文件所有权与写域

| 路径 | 所有者 / 用途 | 允许变更 |
|---|---|---|
| `v29/cordis/ports.py` | protocol 维护者 | 只允许注释/文档校正；四个声明与方法体必须保持；优先不改。 |
| `v29/cordis/command_port.py` | Command lane | 新生产 adapter + 纯构造器；无 fixture import。 |
| `v29/cordis/query_port.py` | Query lane | 新生产 adapter + 固定 DTO/SQL；无 DDL/动态 SQL。 |
| `v29/cordis/driver_bridge.py` | Driver lane | 新 bridge；只委托 `CordisSqlDriver`。 |
| `v29/runtime/sql_session_port.py` | Session lane | 从 test-local 安全提升；无 DB-driver import。 |
| `v29/runtime/session.py` | Session lane | 仅新增纯 request validator/export；facade 行为不变。 |
| `v29/runtime/cordis_sql_driver.py` | Driver lane（默认只读） | 优先不改；若必须改，需单独说明并重跑 G4/GC-08 保护。 |
| `v29/tests/test_cordis_ports.py` | Ports gate 维护者 | 新 static gate；不注册进 G3 regression。 |
| `v29/tests/test_cordis_ports_live.py` | 同一 owner 串行 | 新 live gate；复用 setup/readback，调用生产 adapter。 |
| `v29/tests/test_agent_loop.py` | Session lane，仅 commit 3 | 删除 local class、改 import；case 数/语义不变。 |
| `docs/reviews/v29-m2-port-conformance-matrix.md` | Closeout owner | 新 M2 逐方法实测矩阵；不改 M1 scope JSON。 |
| `docs/reviews/v29-m2-deviation-ledger.md` | Closeout owner | 新 M2 非主张/阻塞/未覆盖。 |
| `v29/cordis/README.md` | Closeout owner | 新 M2 port 使用与边界说明。 |
| 本计划 | Coordinator | 可追加实测摘要；不覆盖历史段落。 |

**禁止写域**：所有 frozen/generated SQL、migration registry/profile、guarded manifests、G1/G2/G3/G4 旧 gate、M1 plan/scope/cross-coverage pins、`.loopx`、v24/v25/v26/v27 历史实现。新 tracked Python 会改变 M1 source digest，这是预期；不得为让旧 pin 再次匹配而改期望值。

## 10. 分阶段 Work Items 与依赖

后续 Orchestrate 按依赖顺序派工；同一共享文件/scratch gate 由单一 owner 串行修改，避免 fixture 与 live test 并发写。

| WI | 内容 | 依赖 | Done when |
|---|---|---|---|
| M2.0 Contract map / static | 锁定四方法表、DTO、错误/事务合同；新 static gate；Protocol 声明不变 | 本计划审阅 | static 全绿；AST 证明无 28-method/直接表写/假 conformance。 |
| M2.1 Command live | `command_port.py` + command live vectors | M2.0 | 三 kind 真实 install/reconcile/dispose；replay/conflict/malformed/unauthorized/rollback 全绿。 |
| M2.2 Query live | `query_port.py` + query live vectors | M2.0；可与 M2.1 由不同 owner 并行，但 live gate 文件串行合并 | 四方法 independent SQL readback；分页/可见性/只读/零写全绿。 |
| M2.3 Session live | 生产 `SqlSessionPort` + 纯 validator；改 G4 import；六动词 proof | M2.0；共享 `test_agent_loop.py` 仅此 owner | 生产 port + SessionAPI live 全绿；G4 static/live 原计数不变。 |
| M2.4 Driver live | `driver_bridge.py` + prepare/finish/projection/exception proof | M2.0；Command live 的 claim world 可复用 | 实际 prepare/finish、token/replay/stale、projection-only、unknown、known_not_sent 全绿。 |
| M2.5 Closeout | M2 matrix/deviation/README；保护性回归；公开摘要 | M2.1–M2.4 | 所有 gate 实测通过；残余诚实登记；三提交边界清晰。 |

每个生产 adapter 的 WI 必须包含“生产文件 + 对应 live proof”，不得先合一个不可运行的 adapter 再补测试。

## 11. Static / live gates 与负例矩阵

### 11.1 Gate 命令

从 repo root 运行，使用既有 `.venv/bin/python` 与 disposable scratch PG：

```bash
.venv/bin/python v29/tests/test_cordis_ports.py
.venv/bin/python v29/tests/test_cordis_ports_live.py --live
.venv/bin/python v29/tests/test_session.py
.venv/bin/python v29/tests/test_session.py --profile g1-r
.venv/bin/python v29/tests/test_agent_loop.py
.venv/bin/python v29/tests/test_agent_loop.py --live
.venv/bin/python v29/tests/test_terminal_barrier.py
.venv/bin/python v29/tests/test_terminal_barrier.py --live
```

M2 live gate 建议单一 terminal：`[passed] v29 m2 cordis ports live; cases=<n>; live=true`；static 对应 `live=false`。PG 不可用必须 `[not_run] ... postgresql_unavailable` 且非零，不能发 pass。新 gate 不加入 G3 registry，故不改变 24/1213。

### 11.2 必测负例

| 类别 | 必测向量 |
|---|---|
| Canonical | 非法 UTF-8、重复 key、非 canonical key order/whitespace、trailing newline、float/exponent、unsafe int、bool-as-int、错误 v/class/claim、base64 错误、base64 与 payload 不一致。 |
| Command kind/action | 未知 kind、未知 action、install 带 action、advance 缺 reserved key、普通 action 用 reserved key、ordinal 越界、错误 continuation actor/payload/key。 |
| Replay/conflict | 三 kind exact replay；install replay disposition；same key/different payload；same key/different kind；无额外 domain/event/receipt/allocator 写。 |
| Authorization | runtime 正例；readonly/operator 无 advance EXECUTE；role_allowed 与 grant 不一致；非 runtime session 六动词；Query 不因 loader 写权限提权。 |
| Rollback | Command commit 前失败、Session commit 前失败、Driver settle 前失败；独立 snapshot 证明 domain/receipt/allocator 全恢复。 |
| Query | 四方法正例；independent SQL readback；他人对象 not_visible；随机 ID not_found；unsupported method；非法 limit/cursor/UUID；keyset 增删后无重复/跳页；前后零写。 |
| Session | 生产 port + SessionAPI 六动词；start replay/conflict；malformed/method injection；binding/receipt 同事务；非 runtime fail closed。 |
| Driver | prepare 真 claim；token 精确；finish committed/replay；stale token 零写；projection-only 不 send/不普通 finish；gateway exception → unknown；known_not_sent 不 failure；无 DB transaction 跨 gateway。 |
| Static abuse | 禁止生产 adapter import test fixture；禁止 domain DML；禁止动态函数名/SQL；禁止 Protocol 默认实现；禁止 `NotImplemented` 冒充覆盖。 |

## 12. 提交切分（实施时执行；本轮不提交）

1. **Commit 1 — protocol map / static contract**：本计划、四方法映射、新 static gate、必要的纯 DTO/validator；不含未证明的生产 adapter。
2. **Commit 2 — Command/Query live**：两个生产 adapter + 对应 live proof + M2 matrix 中这两行实测结果。
3. **Commit 3 — Session-command / Driver / closeout**：生产 session port、G4 import 切换、driver bridge、各自 live proof、M2 matrix/deviation/README 与保护性回归摘要。

每个 commit 前逐路径 `git add`，禁 `git add -A/.`；`git diff --check`、staged diff 和 secret 检查通过后正常 commit/hook。按仓库里程碑规则，测试全绿且收尾工件更新后才提交/push；本轮仅交付计划，不包含实现提交。任何实现 commit 的 live proof 失败，该切片不得提交为完成。

## 13. 保护性回归（每次生产切片后，最终再跑一次）

```bash
.venv/bin/python v29/tests/test_g2_evidence.py
.venv/bin/python v29/tests/test_g2_accept.py
.venv/bin/python v29/tests/test_cordis_install.py
.venv/bin/python v29/tests/test_cordis_role_audit.py
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

必须保持：

- G2 evidence 405 cases；G2 accept 60 cases；G2 `g2_accept=pass` / `g2_evidence=pass` / 8 gates / 2585 cases。
- G2 install 与 role audit 的既有行为/计数不回归；role audit 不因新 Python adapter 被误报为新增 SQL 写入口。
- full regression **24 gates / 1213 cases**，aggregate **19/19**。
- G1 `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978` 不变。
- G4 `test_agent_loop.py` 与 `test_terminal_barrier.py` 各 static/live 四项通过，case 数不因提取 SqlSessionPort 而改变。
- 不重跑 M1 cross-coverage 来“适配”新 source；若需复核 M1，使用其原 frozen worktree/commit。M1 的 `2/7/6/7`、两个 `incomplete` 和 source pins 不改。

## 14. 风险、停止条件与真实 blocker

| 风险/停止条件 | 处理 |
|---|---|
| Query 需要通用 ACL/RLS/DDL 才能安全支持 | 立即把该方法移出 supported scope；不新增 DDL，不假装 not_found。 |
| 当前 grants 不足以做安全查询 | 标 blocked/out of supported scope；不以 superuser/bootstrap 连接绕过。 |
| Driver bridge 丢失 claim/token/projection-only/exception 语义 | 停止该分支，标 uncovered/partial；不得假实现或第二 writer。 |
| 发现需要直接写 scope/fiber/episode/contribution | 架构违规，停止并回到 `advance`；不新增 SQL 写入口。 |
| 发现需要第二 receipt/SessionBinding/连接系统/planner/scanner | 超范围，停止；留 M3/后续独立计划。 |
| 外部 IO 可能进入 DB transaction | 停止；先证明 transaction 已结束再允许 gateway。 |
| exact replay 产生额外 domain/receipt/allocator 变化 | gate 失败；修 adapter/调用顺序，不放宽 snapshot。 |
| malformed canonical 仍产生 receipt | gate 失败；修本地校验，不把 SQL 拒绝当替代。 |
| 新 tracked Python 使 M1 pin 漂移 | 预期；保留 M1 历史，不 reseal。M2 记录自己的 HEAD/tree/source。 |
| 保护性回归计数/aggregate 变化 | 停止 closeout；定位真实回归，不修改 registry 追数字。 |
| scratch PG 不可用/cleanup proof 不完整 | live gate `[not_run]`/失败；不声明 M2 完成。 |
| Deep Plan/Orchestrate dispatch 再失败 | 记录 degraded；不伪称 workflow 成功；由用户决定是否继续降级实施。 |

**当前真实 blocker**：没有已知的产品决策阻塞本计划。Query 通用 ACL 与 Driver 无法保真分支是明确的**范围停止条件**，不是待用户发明的需求。若实现实测触发，按表处理并记录偏差。

## 15. M2 证据记录模板（实施后填写，不预填成功）

每次 live proof 记录：UTC 时间、HEAD、HEAD tree digest、tracked working-tree source digest、gate argv、exit code、terminal、case count、scratch cleanup proof、四方法覆盖状态、独立 SQL readback 摘要、保护性回归结果。私有 raw output/DSN/payload 不进入公开文档。

| 方法 | 生产入口 | Static | Live | Replay/conflict/error | Zero-write/rollback | 残余 |
|---|---|---|---|---|---|---|
| Command.execute | 待实施 | not_run | not_run | not_run | not_run | — |
| Query.query | 待实施 | not_run | not_run | not_run | not_run | 通用 ACL 不支持 |
| SessionCommand.send | 待实施 | not_run | not_run | not_run | not_run | — |
| Driver.prepare/finish | 待实施 | not_run | not_run | not_run | not_run | 以实测 matrix 为准 |

本计划交付不代表以上任何 gate 已运行。M2 完成只认实施后的真实 terminal 与独立 readback。
