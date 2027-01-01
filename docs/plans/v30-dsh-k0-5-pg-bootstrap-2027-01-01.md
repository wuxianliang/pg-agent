# DSH_ORACLE_PLAN · K0.5 私有 PostgreSQL 18.4 引导与拒绝 · 2027-01-01

## 来源、定稿与范围

K0.1 已完成；K0.5 与 K0.2 独立。当前 HEAD `84418054208d5e38e50db5791aeb0be8c3280449`。输入片段 SHA-256 `9971a5f1320f833e7784688cb5284b9ccf73e60ef0cea8095af421cdacd4e86d`、P0 SHA-256 `2b22284943a95722166e875f77a990c5dfaeeafaea2b9484da56dc9f7a9855d5`。仅 P1 在独立后台页直接咨询一次 RepoPrompt Oracle，裁决 `REVISE`；未建 Git worktree，未让 Oracle 实施或运行命令。

| 证据 | DSH 核对与处置 |
|---|---|
| [技术卡](../designs/v30/roadmap/k0-k1.md#L45-L49)、[core §1/§2](../designs/v30/core.md#L23-L55)、[控制库](../designs/v30/core.md#L263-L266) | 采用版本/制品、目录、SCRAM 分层和缺原生扩展时正式拒绝；不提前实现 K0.6 或产品权限/schema。 |
| [V29 provision](../../v29/runtime/local_agent.py#L426-L451)、[恢复夹具](../../v29/tests/stream_restore_fixture.py#L87-L118)、[检查入口](../../v29/tests/test_cordis_install.py#L990-L1005) | 保留独立连接和 Unix-only 配置思路。不继承集群接管、V29 角色、缺件退出 0 或 psycopg2 wheel 的跨大版本客户端。 |
| [PG 联合探针](../../v30/probes/vigoo/pg_link.py#L25-L54) | 仿照明确 scratch 和自有停机证据，不导入探针，不构建 Blood/guest/Wasmtime。 |
| 固定本地 pgembed `9df8a3775c717dcd8526f0b7b78f911271aff6d2` | 源码 `inspect_pgdata` 只读读回主版本；`get_server` 有默认目录、既有实例忽略配置、Unix 跨用户 0777 与 TCP 分支，故不用工厂。私有上游正文未发送。已核实受检发行物 PG18.4、动态 libpq `PQlibVersion=180004`、所需头文件/工具/模板、未供应 `pgagent_blood`。单机动态依赖不是完整可重定位发行证明。 |
| 固定 PG18.4 libpq | `fe-connect.c::require_auth` 的 `scram-sha-256` 会限制认证协议；`PQstatus/PQsocket/PQserverVersion/PQtransactionStatus` 提供实查，不能用 `psql --version` 或客户端 autocommit 代替。`initdb` 已核可用 `--pwfile`、`--auth-local/host`。 |

## 采用及调整

1. **单一原生执行体**保有 PG 子进程、生命周期、凭据、两条物理 libpq 连接和最终判定；离线 Python 只生成常量、构建、调度独立试验和验收，未来产品不要求 Python。不拆出另一个 shell launcher 或服务。
2. **两条 SCRAM 通道**：初始化安装主体只经本轮私有 socket，固定 HBA；最小登录诊断角色独立，不可执行安装；安装事务成功后封闭安装登录并证明同凭据不能重连。采用 libpq 原生 SCRAM verifier。原生执行体只提供固定诊断，不接受 SQL/DSN/任意命令或凭据参数。
3. **身份与制品实查**：在 K0.1 manifest 只追加 `[extensions.k0_5_pg]`，通过契约摘要绑定受检 `distribution.json`；真实制品摘要与构建时绑定表一致。直接加载指明的同树 libpq 并查符号的真实来源；核 server version、Unix AF、空 listen、PGDATA/socket、SQL 连接身份和同 backend `PQTRANS_IDLE`。源版本、制品 hash 与实际发行物核验分开，不用安装前缀作持久锁定位。
4. **分层结果**：预检/认证/身份失败硬拒。安全诊断可用，`pgagent_blood` 缺失或未绑定时正式运行仍拒绝；记录实际可用/已安装版本及 K0.6 尚未绑定事实，绝不做空扩展或 SQL 代用品。真实扩展安装、到期恢复、完整 SDK/发行留后续。
5. **保留与缩小**：Oracle 建议删除 PGDATA 和凭据文件不采纳。依当前留存规则只停止并回收自己直接启动且经身份核对的进程，保留 scratch、制品及受控证据，不改旧目录、不删除、不升级停止级别作为通过。初始化凭据用管道给 `initdb --pwfile=/dev/fd/0`，不落凭据文件。如固定运行环境不能支持，停止并改用不泄露凭据的最窄实现，不能降为 trust。源码先放一个可审查 C 翻译单元，而非预设多个尚无消费者的模块；K0.6 仅以同一承诺的准入/安装接缝续接。

## 文件、验收与留存

唯一写者：DSH 主代理。`v30/contracts/pg/distribution.json`（受检本地发行物、版本、必要初始化资源、原生扩展声明）、主 manifest 的尾部附加引用、`v30/pg/bootstrap/bootstrap.c`（唯一原生执行体）、`v30/pg/roles/k0_bootstrap.sql`（固定 K0 角色/ACL）、`v30/tests/k0/test_pg_boot.py`（离线加载与验收）。无后续卡写入，无新树。估计同卷峰值 2 GiB，10 GiB 保留预检已通过。验收 scratch 由测试器在仓库外私有短路径新建，原始证据和诊断不提交，不删除或停止其他任务资源；由主代理交接本卡并在 K0.6 入口复查。

测试顺序：发行物/清单/路径在启动前拒错（版本、摘要、已有/不安全 PGDATA、共享/链接 socket、主机名/TCP）；两轮全新真实实例验证 SCRAM 正例与错误密码、权限隔离、安装身份封闭、Unix/IDLE 同 backend、真实 extension 观察并拒正式运行。Trust 对照只在测试构建的隔离配置，当真实 trust 连接成功时 SCRAM 强制连接必须失败；不借外部 PG。控制进程超时/所有权负例必须有独立证据，否则列未跑。命令 `uv run --offline --frozen python -B v30/tests/k0/test_pg_boot.py --pgembed-source <受检本地克隆> --distribution-root <同源发行根>`，同会话独立原生复核后复跑，并回归 `v30/tests/k0/test_contracts.py`。无测量前不写 PASS。真实运行扩展、TCP 通信、K0.6/K0.7、重定位、复用旧 DB、生存进程强停不在本卡通过范围。

## 机器验收与留存

- 同树原生 C 执行体，动态加载真实 libpq，关键符号实际文件身份与受检库一致，`PQlibVersion()` 与实际 `PQserverVersion()` 均为 `180004`。本地树最低系统版本为 macOS 26.0，仍链接系统/本机 OpenSSL 依赖；未验证重定位与完整离线发行。
- 初次合格候选报告 SHA-256 `436184395ec231eb468a4919087946df49ff028a1daff98c5b785f0c77ab0205`。补强版增加独立内核观察：只枚举本轮未回收的直接 postmaster 子进程的描述符，要求真实 `AF_UNIX` listener 并拒绝任何非 Unix listener 或截断快照，不把 `pg_hba` 拒绝或 SQL 设置当成 OS 监听证明。补强版两次命令各跑两轮（首轮正常二进制、次轮测试构建），四次内核检查通过，均退出 0、JSON 逐字节一致，SHA-256 `825927f8b74918b77b222e5c9e9a6cbbddebe4b414050daf84631ce6f66f02ad`。四个实例均正常退出；postmaster PID/Unix socket 文件消失。报告只含 socket 相对标记，实际路径和日志保留本地。
- 八项启动前拒绝：错主版本/非新目录/已有 PID 标志、清单漂移、制品漂移、共享目录链接/权限、TCP 输入。真实连接验证了无/错/对口令；测试构建用同一私有服务和真实 trust 正对照证明强制 SCRAM 拒绝，并实跑诊断角色尝试读写事务写入被 `42501` 拒绝、回滚恢复 IDLE。两轮均封闭安装登录、同 backend 重复诊断且 IDLE。实际扩展可用版本/安装版本都缺，`bootstrap=PASS / diagnostic=READY / runtime=DENIED / reason=EXTENSION_MISSING / binding=unbound`；这不是 K0.6 运行值、损坏库或扩展 ABI 的证明。
- 清单摘要 `8e03070b3f28aea04de6beff586c714f8fc08dbceca6f9c6ef6586b444014e67`，追加前 K0.1 manifest 原 3414 字节保持不变；K0.1 gate 和路线静态检查通过。K0.5 留存：新增 worktree 无；候选与实际验收日志仅本地保留，消费者为 K0.5 审查与后续 K0.6 验收，不作长期构建输入；负责人 DSH 主代理，K0.6 准入时复查。没有清理、打包、网盘操作、推送或提交。

### 独立复核整改复跑

- 诊断现在输出**实查准入** `runtime_admission=DENIED`、合同声明 `binding_state_declared=unbound` 和 `runtime_probe=not_run`，三者分开。八个启动前负例必须为 `NOT_EVALUATED` 且未启动，不能冒充真实扩展拒绝。两轮用目录实查缺失后才返回 `EXTENSION_MISSING`。未执行正式 agentd/扩展调用。
- 正式二进制和测试二进制的两轮都在显式读写事务中分别证明 `public` 建表、临时表、建 schema 被 ACL 以 SQLSTATE `42501` 拒绝，每例回滚至 IDLE。这是受限诊断的 DDL 拒绝证据，不宣称任意 SQL 沙盒；默认只读 GUC 不是授权。第一轮 trust 对照显式 `not_run`，第二轮才在本轮专属实例加载测试 HBA、证实 trust 正对照并验证强制 SCRAM 客户端拒绝；保留的第二轮 HBA 是测试残影，禁止复用作正常配置。
- 错口令证明来自同一 socket/角色的 libpq 实际用过密码且不是缺密码，并从该自家 PG 日志核实 `k0_diag` 的 SQLSTATE `28P01`；无口令是另一个真实返回。安装封闭同时验证不可重连和诊断角色读到 `rolcanlogin=false`，不只看密码清除后连接失败。这里“空目录引导”是**新建私有 scratch 根，由引导器创建并初始化全新的空 PGDATA 子目录**，不是复用已有目录。安装失败尝试显式回滚，超时的 initdb 子进程身份保留至回读；强停、崩溃恢复仍未实测。
- 整改版两次完整 gate 均退出 0；共四个一次性实例、四次 ACL 三项拒绝、四次内核 Unix 监听确认及两次 trust 对照，均正常清退，总报告逐字节一致 SHA-256 `909939b22cc27fb56fefcbcac1d385b97d50a78a3d17bd18328c5e19e0f10290`；原生实现 SHA-256 `edd470097b9dd5cec3b9b100052c67742ca44848715bfac7611dba9c3490a3ee`。K0.1 回归退出 0。旧候选和诊断均留本地，不改变历史结论，不提交任何私有证据。

### 最终独立复判

DSH 原生非实现者回读整改源码、两个最终 scratch 的机器输出及本实例 PostgreSQL 日志，确认五项整改均已落实，无阻断缺陷：正式准入从真实扩展查验派生、两轮均实测 ACL、SCRAM 正反例及登录封闭有独立观察、重新进入 IDLE、新 PGDATA 语义明确。安装身份仅封闭登录（`NOLOGIN` 且清除口令），角色仍有超级用户属性；未验证删除或降权。安装失败时的显式 `ROLLBACK` 与 initdb 超时的子进程所有权回读有代码，但失败注入均为 **not_run**，不计入已验证项。受检树未重定位，正式产品运行及 K0.6/K0.7 仍未验。此结论只关闭 K0.5 技术卡，不关闭整个 K0 阶段。
