# v25 M1 计划 Phase 6 有界 critique

日期：2026-11-08。结论：**需以下定向补丁后冻结，不重开 §5.3／§7 已裁项。** 本报告不是实现或验收结果。

- Binding 已核实：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，`v25/m0-baseline@324ca7396b7f72ce5de8555766162bed618a630f`。
- 审查计划为最新 1,287 行版本，冻结 SHA-256：`79aa87f8ba6c5b5219856ee38969a6454cf9cf6464771e4ee32b6ce9dccf2bb4`。
- 原始 export 已完整阅读：`prompt-exports/oracle-plan-2026-11-08-194033-v25-m1-ba6c98-69e5.md`，SHA-256 `2c7331a17e00fd271a409c336dfb89948649464b5cbdd6bc17445618ba01c5bb`；仅以 L1 `:347–1316`、L2 `:1327–2524` 为保全 baseline，前 323 行不计为计划。
- 未改计划或代码，未跑 gate，未做 Git 操作，未再委派或调用 Oracle。

## 具名发现与最小补丁

### 1. P0 — 14 个主命令缺少普通 gate-fake binary build，artifact identity 时序也未闭合

**证据：** 计划 `:762–781` 的 `M1-RUST` 只有 tests，`:1021–1046` 没有普通 `cargo build`；但 PUMP/LANGUAGES/COMPILE-FAIL 需要实际产物，`:803` 要求 binary SHA。`:743/:809/:1131` 又把 binary identity 纳入逐命令前后不变检查，未区分首次合法生成与漂移。L1 export `:1160–1162` 原有 build 步骤。

**最小补丁：** 保持 14 IDs，在 `M1-RUST` 内先执行：

```bash
cargo +1.96.0 build --manifest-path v25/rust/Cargo.toml \
  --workspace --no-default-features --features gate-fake --locked --offline
```

随后运行 tests，并令 PUMP/LANGUAGES/COMPILE-FAIL 只读复用同一组 artifacts。source 与声明的 toolchain/lock/features 每命令前后不变；实际 binary 只允许在 M1-RUST 从无到有并在其末点冻结 SHA，之后变化才判漂移。live-http 仍只 compile check。

### 2. P0 — `UI-STRUCTURED` 仍把 15 处裸 RPC 写成 15 个生产 SQL 模板

**证据：** 计划 `:515–530` 已正确改为“15 处调用点，含 fixture 重复”，但 `:681` 仍要求“15 SQL 模板”。`v24/ui/control.py` 的生产模板为 12 个：`create_root:97`、`install:111`、fiber `on:124/off:149`、`dispose:155`、`start:174`、`poll:181`、`wait_check:185`、`cancel:262`、`steer:265`、`respond:268`、`close:317`；`:396` 是 selftest，不是生产 UI verb。`call_surface_v4.json` summary 的 `raw_rpc_statements=15/uses=964` 不是 operation 或生产模板计数。

**最小补丁：** 将 `:681` 改为“P0 从生产 wrapper 机械冻结的逐模板 schema 任一缺失即 FAIL”，并覆盖 `create_root/close/on/off`；以当前 12 个生产模板交叉检查，差异停 P0，不用 15 凑数。**32-operation 闭集不变。**

### 3. P1 — model claim lease、admission required 与 provider tool naming 被泛化

**证据：** 当前 `:462–481` 的 resume/prepare/lease_ok 算子和 int/ceil 保留正确，但遗漏另一条 claim lease 路径：`worker.py:1092–1095` 调用 `DeepSeekAdapter.lease_ms`，其 `deepseek.py:203–208` 公式为 `min((ceil(timeout_s)+60)*1000,300000)`；总设计 `:287` 同此式，并给工具默认 claim lease=30000ms。它不同于 `worker.py:1152–1155` admission 的 `int(timeout_s*1000)+5000`。此外 `deepseek.py:124–139` 的 `_safe_name`／`_v2_provider_name` 与 `:363–413` 双映射、collision 规则在计划中只剩测试名；L1 export `:691–700` 原本明确保留。

**最小补丁：** 分开写清 claim lease 与各 admission required，不合并公式。机械转录 `_SAFE_NAME=[^A-Za-z0-9_-]` 替换、strip/base≤80/`tool` 回退、key SHA-256 前 8 hex、最终≤128，以及 v2 合法 key 原样放行、否则 `_safe_name` 的规则；在 PROVIDER-BUILD 加 fractional timeout、cap、Unicode/unsafe key、长度边界和 collision 负例。不是第七 delta。

### 4. P1 — journal 创建耐久性及三类恢复索引被泛化

**证据：** 当前 `:324/:339–342` 未完整列出 `journal.py:76–84` 的目录 0700、`:121–137` 的文件 0600/fchmod 与创建后 file+directory fsync；`:332` 的 blank strip 应据 `:161–163` 明确为 `JournalCorrupt`。L1 export `:597–612` 的恢复索引在现稿只剩“索引”：`journal.py:273–316` 实际要求：
- `prepared_without_dispatch`：排除已有 started/settlement_committed，按首个 effect_prepared 首次出现顺序；
- `pending_settlements`：排除已 settlement_committed，按首个 dispatch_finished 首次出现顺序；
- `unfinished_dispatches`：排除已有 dispatch_finished，按首个 dispatch_started 首次出现顺序。

**最小补丁：** 补回 mode、创建 fsync、blank 拒绝及以上三项内部查询的排除集合和首次出现顺序；增加 JOURNAL-OPEN/JOURNAL-RECOVERY-INDEX 的 mode、fsync 故障、重复事件、已 settled 排除及交错 effect 顺序负例。不得混淆 prepared-only 与 started-unfinished。

### 5. P1 — Running 的 deadline 持有、join 与 late completion 所有权未定义

**证据：** `:400–406` 的 `send(owned PreparedCall)` 字段不含 timeout/deadline，`:546–564` 却要求 Running EOF 等有限 deadline。Python 在 `deepseek.py:168–185` 保存 timeout，并在 `:422–433` 把单调 deadline 交给 transport。两稿都未说明只停止 owner 等待后 detached send 如何终止、何时释放锁，以及迟到 facts 是否能改写 durable outcome。这是**设计未定义，不是已观察运行故障**。

**最小补丁：** 在 owned `ExecutionInput` 捕获 timeout_s/单调 deadline、ticket、epoch；send 自身到期终止并返回可用 facts，不能只取消接收 future。completion 只归原 ticket；任务未终止不得回 Idle/先释放锁，无法 join 则 Stopping/poisoned 留债或进程退出，不能称干净 shutdown。durable 后迟到 completion 不改写 history/outcome、不二次 settle/外呼。用 Fake 延迟完成覆盖 EOF 竞争、timeout、late completion 和锁释放；Running 仍归 SendUncertain/unknown。

### 6. P1 — IPC“同内容”的 canonical 身份及去重缓存生命周期不足

**证据：** `:499` 允许宽数值域，`:535` 却只说“已验证请求的 canonical 内容”，未定义键序、`1` vs `1.0`、`-0.0`、大整数、Unicode、默认值省略/显式是否同内容。`:536–538` 也未说明 read/error 缓存及不同新 ID status 刷新的容量策略；可能积累是**未实测的资源风险**。两稿均缺此 seam。

**最小补丁：** 在 P0 schema 冻结 IPC request identity：明确验证前/后规范化、默认值和数值类别；复用 Python canonical 前须证明全 IPC 域，否则定义专用 typed canonical identity，不得暗套 strict J。冻结 read/write/in-flight/completed/error 缓存及容量/背压；写请求仍不得 LRU 淘汰。补键重排、数值边界、默认值、在途并发、首份响应和 status 压力 case。

### 7. P1 — SQL 闭集与 R15 从精确集合/双证明弱化为笼统拒绝

**证据：** `db.py:30–57` 是精确 11-function 闭集：九 reader、`v24.advance`、`v24.command_recover`；L1 export `:622/:1111` 要求集合相等，当前 `:674` 只有笼统“未批准函数”。M0 计划 `:764` 同时要求 service reader EXECUTE 正控与生产路由边界，当前 `:675` 只剩路由约束。

**最小补丁：** RPC-CLOSED 增加静态与运行观测的精确 11-function 集合相等；ROUTE-R15 补 service 对九 reader EXECUTE 正控及越权负例，同时保持 reader→control、claim/settle→service。当前 `:273` 对“一条显式隔离设置＋四项 `_SESSION_SETTINGS`，共五次设置而非五种独立配置”的表述正确，无需修改。

### 8. P2 — 三个小范围保真补丁应与上述修改同批落入

- **inline 排队：** L1 export `:739–743/:1099` 的 `tool_inline_queueing` 未落入当前测试，尽管 `:1256` 声称保留。增加 TOOL-INLINE-QUEUEING：host_prepare/host_release/inspect_resource 有界 inline 期间 IPC 不穿插、不丢不重、无第二 ticket，结束并 reap 后才处理 EOF/shutdown。
- **process 探针：** L1 export `:682/:1238` 的固定版本 process-group API 可用性仍是**技术待证**。B2 入口最小编译/运行验证 tokio `process_group(0)`、rustix 杀组、直接 child reap 和 pipe 事实；失败即停 B2。`:372` 的执行权限明确为 owner-exec、拒 setuid/setgid；不要恢复已否决的一律拒 symlink。
- **bootstrap 秘密包装：** 总设计 `:130` 与 L1 export `:762–766` 要求秘密类型、脱敏和双方关闭。补最小 bootstrap schema、Debug/Display 不泄密、读写后关闭及 gate 无 provider key 行为；不新增 zeroize 依赖，并将 buffer/Debug/错误串/二次读写纳入 SECRET-BOUNDARIES。

## 实施顺序与明确不重开项

- 先补 P0 两项；A3 先冻结恢复索引，C1 先确定 ExecutionInput deadline，C4 前冻结 IPC identity/cache，B2 前完成 process 探针。上述均是局部合同补齐，不增加 milestone 或第七 delta。
- **Prepared EOF／SIGKILL 正确：** `:561–564/:948–949` 已规定 owner 证明 execute 从未准入时写普通 KnownNotSent failure finished、**省略 no_io**、按原 token settle；execute 已准入则 Running，Completed 用原 facts；SIGKILL 无内存证明走 unknown/债务，不补发、不复活 ticket。第 4/5 项只补恢复与生命周期，不改变该裁决。
- **六 delta 闭集不变。** D-RECOVER 的确认命令/动作计数与总设计 `:207` 一致；D-LEASE 当前 `>`/`>=`/int/ceil 表与源码一致，第 3 项不得被用于统一它们。
- s13 golden 已由 `v25/vectors/generate.py:449/:465` 纳入 v5，wire v1 已有 U+2028/U+2029 case；不另报遗漏。

以上 8 项落实前，不建议标记为 implementation-ready 冻结版。
