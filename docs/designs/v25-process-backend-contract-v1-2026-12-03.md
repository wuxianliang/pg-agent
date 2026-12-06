# v25 进程后端合同 v1（process backend contract）

> **SUPERSEDED / REFERENCE — 历史参考（2026-12-06）**：本稿是旧候选 profile，仅作新设计的历史输入。当前入口为 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md)；本稿不再作为实施或验收权威。

日期：2026-12-03 · 状态：**候选骨架 r2，未裁决，未实施** · 上游：`v25-execution-host-core-2026-12-03.md` · 关系：复用 legacy `v24.line-json.v2` 的线上帧形状；不反写 legacy wire v1、v24 tool parity 或 Rust migration 细则。

## 0. 定位与版本轴

本合同定义**受批准制品以独立进程执行**的机制层 profile，服务 legacy tool/resource 执行与 v26 process body。三条版本轴必须分开：

- **process contract v1**：本文的 artifact、身份、幂等、进程纪律；
- **wire `v24.line-json.v2`**：本文 base profile 复用的线上帧格式，保持其兼容含义；
- **legacy wire v1**：只属于 legacy migration compatibility，不由本文扩展。

本合同是机制层：backend 与宿主协议不认识 fiber、target、episode、pin、inverse、Cordis operation 或 WASM component。v26/pg_cordis 若使用 process body，必须把组合语义编码为 opaque execution input，并自行解释 outcome。

## 1. 合同对象

### 1.1 ArtifactRef

`ArtifactRef` 是宿主侧批准对象，不由 backend 自报或修改：

```text
ArtifactRef = {
  artifact_digest,        # argv[1] 原始字节 SHA-256，catalog 域标签为 v25.process.artifact
  artifact_mode,          # script | executable
  runtime_digest,         # interpreter 或 launcher 身份
  approval_id,
  descriptor_digest       # 能力、timeout、entry、resource、幂等/inspect 声明 digest
}
```

process artifact digest 与 pgwasm logical artifact/build/attestation digest 属于不同命名域，不得混用。

### 1.2 ExecutionEnvelope

宿主发送给 backend 的逻辑输入：

```text
ExecutionEnvelope = {
  operation,              # prepare | invoke | release | inspect
  reservation,            # host 签发的相关身份
  args                    # strict JSON object；组合语义对 backend opaque
}
```

`args` 的保留键：

- `tool`：invoke 必需的 approved entry/tool 选择；非 invoke 禁止；
- `idempotency_key`：对声明为 acquisition-aware、可重入或需要崩溃对账的 operation 必需。它由 host 生成，跨同一 execution 的不同 attempt 稳定；不要求 backend 理解上层 execution/fiber 语义。

对 v26 one-shot process step，建议映射为：

```text
operation   = "invoke"
reservation = "v26:step:<execution_id>:<attempt>"   # 仅本次 attempt 相关性
args.idempotency_key = <execution 级稳定键>
args.tool   = <批准 descriptor 中的 entry>
args.input  = <opaque canonical input>
```

`reservation` 是相关身份，不是能力凭证，也不替代 `idempotency_key`。base profile 中二者都必须是 UTF-8 string，各 ≤256 bytes，且必须匹配 `^[A-Za-z0-9][A-Za-z0-9._:@-]{0,255}$`；若使用命名空间，前缀必须是第一个 `:` 前的版本化小写 token（例如 `v25`、`v26`），其余字节对 backend opaque。不得包含空白、控制字符或实现自定义转义。

### 1.3 ExecutionOutcome

wire 层完整合法响应在宿主侧解释为：

```text
responded {
  status: "ok" | "error",
  value?: strict JSON,
  error?: { code, message },
  meta?: { wall_ms? }       # 目前只允许 wall_ms；非负整数，backend 自报，仅作参考
}
```

宿主必须独立测量 wall time；backend 的 `meta.wall_ms` 不是计费或 deadline 权威。无响应、坏帧、超时、异常退出、额外帧或无法关联时，不进入 `responded`；按 v25-core 崩溃窗口归入 `known_not_sent` 或 `send_uncertain`。

## 2. operation 闭集

| operation | 语义 | wire `result` 精确形状 | 备注 |
|---|---|---|---|
| `prepare` | 建立或确认一个 host-controlled reservation | `{"prepared":true}` | 副作用边界须进 descriptor |
| `invoke` | 在 reservation 上执行一次已批准 entry | `{"value":...,"meta"?}` | one-shot step 也使用此 operation |
| `release` | 释放 reservation 对应资源 | `{"released":true}` | release 本身是 external action，按三态记账 |
| `inspect` | 只读查询 `idempotency_key`/reservation 是否仍可知 | `{"observed":"known"|"absent"}` | 不得写状态；inspect 失败只是 inspect 自身不确定 |

各 operation 的 `args` 责任划分：base 只封闭保留键、类型与上限；业务输入由批准 descriptor schema 唯一约束。`prepare` 的 args 不得含 `tool`，可按 descriptor 含 `idempotency_key` 与 resource params；`invoke` 必须含 `tool`，可按 descriptor 含 `idempotency_key` 与 opaque `input`；`release`/`inspect` 不得含 `tool` 或业务 input，只能含 descriptor 声明的 lookup 键（`idempotency_key` 和/或 reservation 引用）。descriptor 未声明的 args 键必须拒绝，不得忽略。

幂等/对账规则：

1. descriptor 必须声明 operation 是否 `acquisition-aware`、`idempotent`、`inspectable`。
2. 对 acquisition-aware operation，backend/provider 必须以 `idempotency_key` 去重；重复到达不得产生第二次外部副作用。重复响应的精确 value 形状属于 descriptor schema，但必须封闭。
3. 不可 inspect 的 operation 在 `send_uncertain` 后只能保留 unknown/manual debt。
4. 只有 descriptor 明确声明 `absent ⇒ not_executed` 时，inspect 的 `absent` 才能把原 attempt 升级为 `known_not_sent`；否则它只是证据。
5. inspect 是只读 operation。inspect 自身 uncertain 可以由新的 inspect execution 重做；这不是原 side-effecting attempt 的重试。

## 3. transport profile：`v24.line-json.v2`

本 profile 复用 legacy `v24.line-json.v2` 的线上帧含义，不发明第三个 wire 版本；任何偏离都必须改名，不得按 v2 协商或回退。

### 3.1 帧与编码

- 请求：stdin 中恰一个 UTF-8 JSON object，后跟一个 LF；
- 成功/known-error 响应：stdout 中恰一个 UTF-8 JSON object，后跟一个 LF；
- stderr 仅诊断用途，不承载结果；宿主必须持续读取，超过保留上限的部分丢弃并记 `stderr_truncated`，不影响 outcome 分类；stdout 超限后立即标记 malformed，但仍继续读取并丢弃后续 stdout/stderr 直到进程退出或 deadline，避免 pipe 写满造成额外悬挂；
- BOM、额外行、缺末尾 LF、非法 UTF-8、重复键、非法 JSON constant、孤立代理项均为 malformed；
- strict JSON 不接受含 `.`、`e`、`E` 的数字字面量或非安全整数；需要十进制或二进制精确值的应用必须以 tagged string/object 编码，并在 descriptor schema 中声明；
- JSON value 最大嵌套深度、对象键数与总键数必须在 descriptor/profile constants 中固定；base 候选上限为深度 64、单对象键数 1024、总键数 4096。

### 3.2 请求形状

```json
{"v":2,"operation":"invoke","reservation":"...","args":{"tool":"...","input":{}}}
```

规则：

- 顶层键闭集为 `v,operation,reservation,args`；
- `v` 必须为 `2`；
- `operation` 只能是 §2 闭集；
- `invoke` 的 `args.tool` 必需且匹配 `^[a-z][a-z0-9_.-]{0,127}$`；非 `invoke` 禁止 `tool`；
- 请求总字节 ≤ 1 MiB；stdout ≤ 64 KiB（含末尾 LF）；stderr 保留上限 ≤ 16 KiB（超过部分丢弃）；
- response 顶层成功形状恰为 `{v:2,ok:true,result:<object>}`；known error 恰为 `{v:2,ok:false,error:{code,message}}`；
- `error.code` 匹配 `^[a-z][a-z0-9_]{0,63}$`；`error.message` 为不可信文本，≤1024 UTF-8 bytes，宿主不得当作安全/秘密边界信息展示；
- response 不得包含其他顶层键。

### 3.3 关联模型

base profile 是 one-shot：一个进程只接收一个请求、至多返回一个响应。因此 response 与 attempt 的关联由宿主独占的进程/pipe 上下文保证，不要求响应回显 reservation。daemon extension 若允许复用连接，必须引入自己的 request correlation，不得复用本节假设。

### 3.4 exit/error 分类

| 观察 | 分类 |
|---|---|
| exit 0 且 stdout 恰一帧、schema 合法、`ok:true` | `responded{status:"ok"}` |
| exit 3 且 stdout 恰一帧、schema 合法、`ok:false` | `responded{status:"error"}` |
| 其他 exit code、信号、超时、坏帧、额外帧、stdout 超限、无法关联 response | 不是有效 response；按宿主窗口归 `send_uncertain` |
| dispatch boundary 前的批准、预检、artifact/runtime 核验失败 | `known_not_sent` |
| EOF/半帧发生在请求可能已送达后 | `send_uncertain`，不得伪称未执行 |

## 4. artifact 与 runtime 边界

### 4.1 artifact_mode

| mode | argv | 要求 |
|---|---|---|
| `script` | `[absolute_interpreter, absolute_artifact]` | interpreter 与 artifact 都来自批准；不允许 shell/PATH 解析 |
| `executable` | `[absolute_launcher, absolute_artifact]` | launcher 只 execve artifact，不解释 shell、PATH 或模型参数 |

两种 mode 的 `artifact_digest` 都必须覆盖 argv[1]。launcher/interpreter 身份进入 `runtime_digest`。

基线信任边界：批准 artifact/runtime 所在目录由受信 installer 管理，对 backend 与非受信主体不可写；核验后、spawn 前的替换窗口由该部署边界闭合。若部署不能提供此边界，executable profile 必须使用已核验 fd/等价绑定机制，script profile 不得声称防替换。conformance 必须有核验后替换负例。

### 4.2 launcher 与 spawn 失败

launcher 接口必须固定：argv 恰两项、执行前可按自身合同核验 artifact、不得执行 shell。launcher 保留一组专用退出码，且不得使用 0/3；这些退出码只表示 launcher 在目标 artifact 未开始执行前拒绝或失败。

若 `posix_spawn`/exec 错误管道/等价机制能证明目标 artifact 未开始执行，分类为 `known_not_sent`；无法证明时为 `send_uncertain`。

### 4.3 构建 attestation

批准需要本地 build attestation，至少绑定唯一 artifact、digest、language/mode、toolchain/runtime identity、依赖清单、构建输入 digest 或 reproducible-build 证据。多制品、sidecar、未声明动态库/资源、运行时下载/编译/包管理器调用均拒绝。这是受信构建合同，不是任意依赖完备性证明，也不是沙箱边界。

语言支持矩阵是独立 onboarding 证据，不写成本合同的静态承诺。

## 5. 进程与环境纪律

- stdin/stdout/stderr 使用 pipe；不得继承 host IPC、PG、bootstrap 或其他秘密 fd；
- `close_fds` 必须开启；env 使用显式 allowlist，并无条件剥离 provider key、PG*、DSN、host secret 与加载器/解释器注入变量（至少 `LD_*`、`DYLD_*`、`NODE_OPTIONS`；解释器专用注入变量按 denylist/allowlist 交集处理）；
- cwd、argv、env、resource limit、timeout 来自批准 descriptor + execution ticket；
- backend 不得自报 lease、修改 deadline、注册新 tool/provides 或持久化权威状态；
- 本合同**不提供网络/文件系统沙箱**；descriptor 中的网络/文件能力只是审批声明，除非部署另配强制机制，否则不得写成结构性隔离结论。

deadline 覆盖创建、管道处理、等待退出和后代持有 pipe。终止后宿主必须尽量 kill process group 并 `waitpid` 直接子进程。收殓判据为：直接子进程已 reaped，且部署提供的进程组/cgroup/等价机制无剩余成员。若平台或部署不能证明后代已清干净：

- 已取得的完整合法响应仍可分类为 `responded`，清理失败另记 residual/manual debt；
- 未取得完整合法响应时，该 attempt 按 `send_uncertain`；
- 至少隔离该 artifact/profile 的后续 admission，不得让单个 artifact 的 residual 无限放大到全部 owner。

## 6. daemon extension（非 base profile）

base v1 不包含 daemon。长驻 process session 必须由独立 extension 验收；该 extension 至少定义 length framing、hello、request correlation、EOF/body-loss、release/inspect、deadline 与 replay 禁止规则。它不改变 v25-core 三态，也不让 backend 获得权威状态。v26 的 `session` state_kind 在该 extension 未验收前不得宣称可验收。

## 7. 与 v26/pg_cordis 的接缝

v26 使用本合同时必须满足：

1. pg_cordis 在调用前完成 fiber/pin/episode/逆账本/预算决策；
2. process executor 只收到 opaque execution input，不接收 `fiber_ref` 或组合面内部句柄；
3. host 生成 execution/attempt/`idempotency_key` 并经账本持久化；
4. process outcome 的 `responded/known_not_sent/send_uncertain` 映射到 v26 execution receipt；业务 error 是否可逆、是否触发 compensation 是组合面决定；
5. process artifact approval 与 pgwasm artifact/build approval 可共享治理 UI，但 digest namespace、runtime trust chain 和验证逻辑必须分离；
6. 外部 IO 的 compensation/saga 不得伪装成 Cordis 数学 inverse。

## 8. conformance 向量（最小闭集）

- 合法 one-shot invoke 正例；
- known business error（exit 3）正例；
- malformed JSON、重复键、额外行、缺 LF、非法 UTF-8、float/非安全整数、深度/键数超限；
- stdout/stderr/request byte cap，stderr 持续读取与 truncated 标记；
- timeout、后代持 pipe、process group/cgroup 清理与无法清理 residual；
- artifact digest/path/permission/runtime 篡改零 spawn；核验后替换窗口负例；
- env/fd/secret/注入变量泄漏负例；
- spawn/execve 前失败且目标未执行的 `known_not_sent`；
- fence 在 ticket 捕获后、dispatch 前变化导致零外呼；
- crash before boundary / after boundary before send / after send / before response / after response / settle-ack-lost；
- inspect known/absent/failure 三类；`absent ⇒ not_executed` 仅对声明该语义的 descriptor 生效；
- release 成功、release uncertain、late response 不重复 settle。

全部向量都必须能在不连接真实 provider、不持有打开 PG 事务的 fixture 中运行。legacy wire v1 的逐字节兼容、provider history、journal parity 与 Python/Rust crash interop 不属于本 base profile，而属于 legacy migration verification。

## 9. 显式非目标

- 不定义 WASM/WIT/component ABI；
- 不定义 fiber/Cordis operation 编码；
- 不承诺跨进程 exactly-once；
- 不规定 Rust/Python 实现；
- 不把 daemon/session 当作 base v1 已验收能力；
- 不要求 v26 process body 与 legacy v24 tool ABI 逐字节相同。
