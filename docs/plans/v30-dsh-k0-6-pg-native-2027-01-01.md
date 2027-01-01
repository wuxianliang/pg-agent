# K0.6 · pgagent_blood 私有扩展边界 · DSH_ORACLE_PLAN

2027-01-01 · **P1 已恢复，实施及验收见下。** 基线 `84418054208d5e38e50db5791aeb0be8c3280449`。K0.3 规范帧、K0.5 私有 PG 18.4 两项前置已验；不进入 K0.7。唯一写者与收尾负责人：DSH 主代理。不开 Git worktree；估计同卷新增峰值 3 GiB、保留 10 GiB 的容量预检通过。本卡现使用下文定稿。

## E · 实读与边界

| 来源 | 观察与待验 |
|---|---|
| [K0.6 卡片](../designs/v30/roadmap/k0-k1.md#L51-L55) · [core §9](../designs/v30/core.md#L263-L266) | C 管参数、内存、错误；Blood 只做有界字节验证，同线程立刻读 trap、先离开 Blood 再进入 PG ERROR。不运行客体、Aorta、反向 SPI、SQL 写者或真实外呼。 |
| [原生旧探针](../../v30/probes/native/run.py#L53-L107) · [历史覆盖](../designs/v30/validation-report.md#L25) | 原 0/41/73 和按索引触发的 trap 是两字节 ABI 先例；绝对路径加载函数并非安装扩展。不能把 probe 的截断即 trap、int4 或固定 41/73 直接移入正式函数。普通截断/坏帧应为拒绝，真实 trap 另测。 |
| [K0.3 帧](../../v30/contracts/frames/cbor.md#L7-L39) · [verify](../../v30/kernel/codec/frame.blood#L355-L361) | 现有 Blood decoder/verified projection 可复用，帧/状态/offer 上限 1 MiB/64 KiB/64，32 字节期望绑定需独立提供；校验不构成授权。全宽 u32 包含 0，故不能用被选 offer ID=0 表示弃权。 |
| [V29 pgaw_capture](../../v29/wasm/pgagent_wasm/src/pg_guard.c#L184-L209) · [Blood 导出包装](https://github.com/vigoo/blood/blob/5c2edd8c3fb591af12fa96e59875c5dc6dc8fff5/compiler/llvm/ffi/cdylib_embed.blood#L178-L205) | V29 在恢复事务上下文后收存错误；本卡不调用 SPI。固定 Blood export wrapper 重置 TLS trap 记录，读取其返回值后先读同线程 trap code，再离开；不用原始 trap message。ABI、PIC 和实际可恢复的 trap 仍须实编和实测。 |
| [K0.5 引导](../../v30/pg/bootstrap/bootstrap.c#L217-L248) · [连接/会话](../../v30/pg/bootstrap/bootstrap.c#L295-L354) · [最终验收](v30-dsh-k0-5-pg-bootstrap-2027-01-01.md#L29-L45) | 原 pin、11 个制品和两份保留证据独立复算一致。18.4、Unix-only、SCRAM、admin 封闭、IDLE、旧 `unbound` 如实拒绝正式运行。服务器与 libpq 仍有本机 SDK/OpenSSL 依赖；libpq 的 Mach-O install ID 含构建前缀，这不单独证明已验证或不可能重定位。禁止把 K0.5 旧工件或共享安装前缀改写为 K0.6 安装树。 |
| 同一个本地 PG 18.4 源 (`extension.c` 488–527/567–582、`dfmgr.c` 95–121、服务端 `access/detoast.h` 67–72) | 候选备选：自定义 `extension_control_path` 会查 `<root>/extension`，无 `directory` 配置时 SQL 与 control 同目录；函数加载会剥掉**简单** `$libdir/foo` 再走 `dynamic_library_path`，不是 preload 的通则。可能做到完全不复制/修改 PG 私有发行前缀，只引入自有 control/SQL/lib 目录。需确证实际加载的是预期目录中的精确库（路径不对或未装明确拒绝）；这是比 P0 完整复制更窄的备选，不是实测。`toast_raw_datum_size` 可在可控且非 NULL 参数上先核原长度、再 materialize 及复核实际尺寸。 |

## P0 · 候选，等待独立 P1

- 生产原生调用拟收规范帧、独立期望 binding、SQL `bigint` offer ID 和 operation-family 参数。`(-1,-1)` 仅在空 offer 表验证为 0；其他完整匹配返回 1；负 ID/越界/类型、重复缺失、坏绑定、错族或非法 NULL 都明确拒绝 22023，只有独立实际 Blood trap 或未知内部状态走 22000。C 预检尺寸、用借用 slice 和生成声明、只在离开 Blood 后 PG ERROR，禁止 PG 长跳穿越 Blood。RLS/授权/事务收据不是本函数的职责。
- Native source follow-up (read-only): guarded FFI emits `(const uint8_t *, size_t)` for each byte slice. The zero sentinel on an actual trap is paired with thread-local trap code; enter/leave alone must not be used to reset or diagnose it. A guarded bounds check maps to trap kind 4. Consider a distinct `--rt-prefix` and a linker export allowlist to keep independent production/test libraries from interposing runtime symbols; verify the actual generated header and loaded bundle before accepting this layout. Nested/fatal traps or traps outside the guarded export can terminate the backend and are not ordinary SQL refusals. Do not expose internal trap text or claim those paths are qualified. The evidence supports a versioned new install binding, not editing K0.5's accepted unbound test or adding a probe ABI to the product.
- 真实 `CREATE EXTENSION`，标准 control + version SQL + 本轮私有路径 `$libdir` 引用的模块。control 用非 trusted superuser 安装；新受限角色仅 CONNECT、私有 schema USAGE 和必要函数 EXECUTE，撤 PUBLIC；本轮数据库不赋表写、CREATE/TEMP。测试专用两字节 ABI 与实际 checked-index 夹具使用另一个测试模块/受控 SQL，不进正常 module/export list；truncation 拒绝和真实 trap 分别观测。旧 K0.5 的 absent/unbound 回归不改语义或摘要；K0.6 安装清单通过 manifest 扩展附加，不声称 agentd 已授权激活。
- 两个隔离私有 PG18.4 实例；同版 libpq、SCRAM、真 Unix socket、同 PID 的 `INERROR → ROLLBACK TO → INTRANS` 和外层 `ROLLBACK → IDLE` 后继续合法调用，交错 22023/22000/合法 0/合法 1。独立连接读见保护行未被受限角色篡改，停机后验证仅本轮 PID 和 socket 消失。不用 `psycopg2` wheel 作为精确 libpq 证据，不把受限查询复跑当作任意原生副作用可回滚。
- 独立 P1 应审查上述未决点、尤其是私有路径证明、测试夹具分离和可归因的同后端恢复。定稿后才进入 C/Blood/SQL 与 `test_native_boundary.py`。本轮没有改动 K0.1–K0.5 工件、没有构建、没有启动/连接 PostgreSQL、没有暂存/清理/推送。新增关联 Git 树：无。P0/只读片段与回执留存本地，后续消费者为同一 K0.6；DSH 主代理在续接时核对版本与容量。

定向离线输入预检已通过：K0.5 发行清单 `8e03070b3f28aea04de6beff586c714f8fc08dbceca6f9c6ef6586b444014e67` 的 11 个制品通过，PG 服务端头文件树 894 项摘要 `fafa2a9cb886e8828e88f01a1cb234fd5182c8e34a57b5a498f22856b9a2584b`，Blood bridge 与 HEAD std 对齐，固定 cbor 包摘要 `00a15b42d17b10a61ae6ac7df5fbd0fcaa378ba00bed8f6d4790a93666928567`。它们是现有材料可用证据，不是原生 ABI、`CREATE EXTENSION` 或事务验收。

## P1 · 首次传输异常（历史）

草案 SHA-256 `ebee6a521dac89cf2888999a9ba6a69975bd71013bda49eca328bb3ee7e3dfc9`；已提交源摘录集 SHA-256 `1ae67c17104758cdc9c11581f1147c8d0d6f951f4f2596f82f1fd6e97a2fae2b`。在本卡独立空后台页面直接向单一 RepoPrompt Oracle 送出一次自包含脱敏包；未开启任何外部开发工作流或附文件。调用返回 `interactiveWatchdogFinalization`，原标签包含一对已记录消息，但从定向持久回读中只恢复了 5 字符的助手片段（SHA-256 `92cb7c515d49136158a97ea9346b57eb96da5a279807e241ed650bae1eae42f2`），没有裁决或完整替代计划。这个结果不能当成无投递，也不能当成 P1。没有重发或切模型，没有猜测断点原因。恢复同一会话的完整答复优先；只有查明原操作已终止且有明确可用的受控恢复入口，才可在新鲜准入后按手册处理必要补问。不要以原生报告取代 P1、不要为传输问题新增用户签批、不要在本待验卡之外启动 K0.7。

## P2 · 恢复裁决及定稿

原会话重新回读确认只保存残片；一次有界同会话补问仅取回缺失裁决，未重发原包或开启新会话。恢复答复为 `REVISE`（CLI·GPT-6.3 Astra High；答复摘要 `ea43368aa8ecc71e5fb0f450d99e1b1c9a74b147a2675fa350fa92600f0dacf8`），源和草案摘要一致。采纳独占 overlay（启动参数仅包含本轮 extension 根和库路径，无默认前缀回退）、先双参数 TOAST 尺寸检查、显式拒绝 NULL、内部非零 discriminants、真实 trap 优先和独立夹具。源中已核实路径剥离/同目录 SQL 和生成的 TLS hook 语义；实际解析、载入及回滚由正式 gate 验证。产品与测试 ABI 分开，核心帧仅复用不改。K0.5 继续保留自然缺扩展/未绑定结论；K0.6 单独报告安装与受限执行，不升级 agentd 为可用。

## 实施与正式验收

- [产品 Blood 包](../../v30/pg/extension/check.blood)复用 K0.3 `verify/project`，固定操作族和全宽 u32 含零；`(-1,-1)` 仅空 offers 返回合法零。其余匹配返回一，普通拒绝为 SQLSTATE `22023`。C 先核双参数逻辑 TOAST 长度与 SQL 整数边界、再 detoast；调用后先在同一线程读 trap、离开、释放 PG 副本、最后报错。夹具的真实 bounds trap 是 SQLSTATE `22000` 和 trap 4；生产模块不含该钩子。没有 SQL 授权或客体执行。
- [安装清单](../../v30/contracts/pg/native-install.json)锁住 18.4 发行合同、894 个服务端头文件、固定 Blood/cbor/clang、产品源码/生成头和 control/SQL/库。正常包只有对应三个 PG 导出。用独占 `extension_control_path` 和 `dynamic_library_path` 实装，`$libdir/pgagent_blood` 实际加载到私有 overlay 的 `.dylib`；`pg_get_loaded_modules()` 只提供文件名，辅以自有安装/执行 backend 的 OS 映射路径。保留三类开发纠偏：选择摘要一致的 clang、遵循 PG 实际 `.dylib` 后缀、保留 dyld 强制的 Mach-O `LC_UUID`。先以空库路径做真实 `58P01` 反证，回滚后证实无已安装记录，再从核验路径安装。没有复制、重定位或写共享发行前缀。
- `uv run --offline --frozen python -B v30/tests/k0/test_native_boundary.py --pgembed-source <固定本地 PG 源>` 退出 0：两次独立 Blood check/lint/staticlib、C link、各一个产品-only 和一个 ABI-test 实例，四个受检 PostgreSQL/libpq 版本均 `180004`。两轮产品与夹具库指纹各自一致、语义报告逐字节一致；总报告 SHA-256 `1b53644fa13e7b3f13ff57a327327d1dcd96b6d6d9b5349336c041b80137f2d6`，逐轮语义报告 `dd0faf27882fd3530d76f32d2a337f76f986442504c642977c14eca4a8d4f798`。产品模块 SHA-256 `4b7a3a964ad358c28bef8901205ba81604e65b0433ea647aa3662a6eee7305e6`。
- 每轮各完成 30 次真实保存点错误后续跑及一次外层错误后 `ROLLBACK`；持续核对同一 backend PID 和连接事务状态。产品实例记录 SQL 结果：合法零 35、合法一 40、`22023` 78、ACL `42501` 5。夹具实例：合法零 51、合法一 40、`22023` 66、真实 `22000` 16、ACL `42501` 5、仅夹具 41/73 各 1/2。每次 trap 后直接再调用合法零的同一夹具，不仅仅是另一份库健康。SQLSTATE `58P01` 安装拒绝单列不计入上述数字。外部 TOAST 表实测两组 chunk，边界 1 MiB 正确且大 1 字节拒绝。错误后同 conn/PID 继续，不重连；独立受信查询前后保护行不变。
- K0.1 合同回归通过，K0.5 未绑定原测试重跑两轮退出 0、原报告 SHA-256 `909939b22cc27fb56fefcbcac1d385b97d50a78a3d17bd18328c5e19e0f10290` 不变。清单只有追加引用；旧 WIT、帧和 K0.5 发行留存不变。未验 reverse SPI/Aorta、异步、fatal 或 nested trap、内存耗尽、生产准入、发行重定位和 K0.7 全量重建。
- 独立原生复核确认两份语义报告、产品/夹具各自导出、正式安装输入和当前 12 项源码/测试输入摘要一致。`22000` 只由隔离夹具触发，生产 shim 的 trap 分支未注入；不将其写成正式产品故障恢复达标。PUBLIC 检查结合脚本显式撤权和实测受限写/DDL 拒绝；未另起 PUBLIC-only 账号做直接调用负例。测试脚本摘要由正式报告绑定，不纳入产品安装 pin。`cleanup_verified` 指已停止自有进程且 PID/套接字消失，不是删除 PGDATA。
- 留存：新关联 Git worktree 无。四个专属集群均正常停机并回读 PID 文件和 socket 消失；PGDATA、失败候选、构建与原始诊断留私有，未删除、归档、暂存、提交或推送。K0.7 只消费稳定输入与可重建源码/清单而非本轮中间产物。责任人 DSH 主代理，下一卡准入时复查。
