# V29 G2 前置调查：既有基础价值、G1 阻碍与最小改造方案

日期：2026-12-13  
状态：Phase 0 延伸调查；只读源码，不含 G2 实现，不构成 owner 授权。  
Goal：`v29-g2-cordis-kernel`  
RepoPrompt workspace：`v29-g2-foundation-oracle`  
Oracle 原始导出：`prompt-exports/oracle-question-2026-12-13-102447-v29-9f369e-ef20.md`

## 1. 结论

1. **V29 G1 已经正式 gate pass，不是未签候选。** `docs/reviews/v29-g0-signoff-package.md` §8（119–141 行）记录 owner 于 `2026-12-13T08:51:32+08:00` 批准 exact commit `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5`，independent re-review 为 PASS。当前 freeze index `b17edca…` 正确；`190879b…` 是 pre-RP-03 历史基线，两者差异不是未决 D5 漂移。
2. **主要阻碍不是 V24–V27 资产不足，而是 V29 G1 把“G1 时刻的迁移与证据形状”写成了长期不变量。** `v29/migrations.py`、`v29/tests/test_contracts.py`、`v29/g1_vector_runner.py` 共同钉死 1..5、6=wasm、`schema_v1.sql`、34 个 stub、5 行 ledger；设计 §13.4 又不允许后续阶段修改这些关键文件。
3. **原 Phase 0 的 B（延迟注册）不是一次性延迟，而是把同一障碍推到 G2/G3/G4/G5。** 每次新增 migration 都会再次撞上 registry、ledger、receipt 和测试断言。
4. **原 A（只授权改 `v29/migrations.py`）方向正确但不完整。** 最小可行修订是 A′：版本策略裁决 + 数据驱动 registry/ledger + G1 历史 profile 与当前 profile 分离 + G1 测试/runner 固定到历史 profile + G2 所需路径授权。
5. **推荐版本策略：sparse reserved-hole。** 保留 `6 = 0006_wasm`，G2 使用 `7 = 0007_cordis_kernel`，依赖 1..5、不依赖 6；ledger 允许已注册的稀疏版本集合，拒绝未知版本、重复版本、缺依赖和对象/marker 不一致。这样 G2 不必等 G5 的 0006，也不挪用 0006。该策略是对设计 §10.4“固定顺序”的受控放宽，必须由 owner addendum 批准。
6. **既有资产价值排序（对 V29 交付的贡献）：** V24 Cordis 对 G2 最高；V25 core/process 对 G3 最高；V27 session/runtime 对 G4 最高；V26 对 G5/G6 主要是设计输入、反例与可改造 spike。不能整体 vendor V24–V27。

## 2. 证据范围与方法

本轮只读检查了：

- V29：`v29/migrations.py`、`v29/cordis/**`、`v29/contracts/**`、`v29/exec/**`、`v29/runtime/**`、`v29/tests/**`、`v29/g1_vector_runner.py`、`v29/README.md`。
- 权威文档：主设计 §3.1、§5、§10、§13；G1 计划 §3、§16–§19；G0/G1 conformance、matrix、deviation、signoff；authority matrix、exec seam、obligation API。
- 既有资产：V24 `kernel/contracts.py`、`cordis/dp6/README.md`；V25 `core/README.md`、`core/src/ports.rs`、`process/README.md`、`owner/README.md`；V26 W2/W4 README；V27 README 与 `runtime/terminal_barrier.py`。

未运行数据库、未调用 provider、未执行 G2 业务测试、未修改任何源码或冻结件。Oracle 首次输出中的两处结论经协调者复核后纠正：

- Oracle  initially 将 `b17edca…` 与 `190879b…` 视为未决漂移，并称 G1 signoff pending；这是错误的。signoff §8 已批准 exact candidate。
- Oracle 将 `test_session.py` 简称为“强制 inert”；实际是 `test_session.py:229–254` 对 docstring + 空 `__all__`、无 imports、无 calls 的精确 AST 断言。

本报告保留 Oracle 的架构判断，但以仓库源码和 signoff 原文为最终事实来源。

## 3. V24–V27 对 V29 的实际价值

### 3.1 V24：G2 的首选语义来源与故障反例库

| 资产 | 价值 | 处置 | 不能直接复用的原因 |
|---|---|---|---|
| `v24/cordis/sql/40_advance.sql`–`44_events.sql` | 单 `advance` 写口、生命周期、effect identity、event modes、teardown/inverse 语义 | 参考/改造 | V29 是 bytea canonical envelope、Request/SessionBinding/SuccessorReadiness 模型，不能搬 `v24_cordis.*` 表或旧 advance payload |
| `v24/cordis/dp6/driver.py` | keyset scanner、`ensure`、claim/receipt journal、SwitchDriver 排空升级/回滚 | 改造算法 | V29 写入必须经自己的 SECURITY DEFINER 单写口；journal 不能成为第二 receipt 权威 |
| `v24/cordis/dp6/test_*.py` | 40/40 串行 gate；真实子进程 kill/restart、COMMIT/ROLLBACK、unknown debt、dispose/upgrade 反例 | 测试/反例复用 | 必须改断言到 V29 schema/API，不能直接计为 V29 pass |
| `v24/kernel/contracts.py` | `CommandReceipt`、`DebtState`、`StepResult`、`DispatchCapability` 等窄端口类型 | 改造 | V29 disposition 闭集更小；`DispatchCapability` 只能作为同进程 native capability 蓝本 |
| V24 物理表、角色、legacy UI/session store | 无直接复用价值 | 拒绝 | 设计 §2/§13.2 明确不继承物理模型 |

成熟度证据：`v24/cordis/dp6/README.md:1–80` 记录 W1–W5 与 `CDP6-B`；`:590–649` 记录 40/40 exit 0，同时明确不证明 multi-host、exactly-once、自动 unknown resolution 或 seamless HMR。

### 3.2 V25：G3 最可 vendor 的执行内核

| 资产 | 价值 | 处置 | 边界 |
|---|---|---|---|
| `v25/core` | `LedgerPort`、`Clock`、`IdleGuardPort`、`EvidenceStore`、`Executor`；显式状态机、permit、fence、ack-loss/reconcile | vendor（G3） | D4 逐文件 digest 未闭环前不能 vendor；E1 fake ledger 不是 PG 证明 |
| `v25/process` | one-shot、verified-bytes fd、exact frame、deadline/reap/cleanup debt | vendor/改造（G3） | 平台/UID/trusted-root（D8）未选；executable mode 当前 fail-closed |
| `v25/owner` | reference owner 的恢复、failover、evidence-before-settle、unknown 零重试 | 参考/改造 | 不是 PostgreSQL-backed owner，不是生产批准 |
| `v25/seam-v24` | neutral fixture | 参考 | 不授权 physical adapter |
| FakeLedger | 差分测试 oracle | 仅测试 | 禁止进入生产路径 |

成熟度证据：V25 core E1 `46/46` vectors、`76/76` tests；process E2 `39/39`、`68/68`；owner E3 `27/27`、24 个故障点。它们证明 reference profile，不证明 V29 PG adapter。

### 3.3 V26：G5/G6 的设计输入与可改造 spike

| 资产 | 价值 | 处置 | 边界 |
|---|---|---|---|
| W2 pgrx executor | trust chain、fresh Store/Instance、zero-import 的可行性与代码起点 | 改造（G5） | `v26/w2/README.md:205–218` 明列 10 项生产语义 missing |
| W3 budget/firewall | hard/cooperative/observed 预算与反例 | 参考 | spike 计数不能当生产 gate |
| W4 lock/inverse | 锁序、seq DESC roster、COMMIT/ROLLBACK 矩阵 | 参考/反例 | `v26/w4/README.md:3–9` 明确 spike-only，不授权生产 schema/API |
| W6 multilang | C17/C++20 同 ABI 的方法 | 参考 | 不能替代 JS/TS 独立生态证明（D6） |
| W7/W8/W9 | host-mediated、backend crash、feasibility 反例 | 参考/拒绝外推 | host-mediated ≠ host import；scratch crash ≠ in-backend wasm crash；feasible ≠ theorem |

### 3.4 V27：G4 最可改造的 session/runtime 基础

| 资产 | 价值 | 处置 | 边界 |
|---|---|---|---|
| `v27/session/models.py`、`api.py`、`input_router.py` | 六动词、cursor、canonical payload、InputRouter 纯函数 | 改造/可少量物理复用 | 需对齐 V29 envelope 与 Cordis 端口 |
| `v27/runtime/terminal_barrier.py` | drain→recheck→stage→publish→teardown 顺序与 identical-delta retry | 改造 | 当前是进程内 `RLock + _states`；V29 必须改为 run 行锁 + `successor_readiness` 持久阶段 |
| `attempt.py`、`delivery.py`、`incarnation.py`、`start_stop_fence.py` | 瞬态 attempt/fence/delivery 视图 | 改造 | 持久事实必须来自 Cordis |
| `v27/providers/fake.py` | 无 socket provider/executor 替身 | 测试复用 | 不是生产 provider |
| `v27/adapters/v24_*`、V25/V26 translators | offline conformance | 拒绝作为生产 bridge | 直接搬会绕过 V29 Cordis 端口，形成第二 binding/receipt 权威 |

成熟度证据：`v27/README.md:3–22,50–76` 记录 N0–N4 PASS 与垂直闭环，同时明确 V24 仍是持久权威，V27 不持有 DB/HostDB。

## 4. 阻碍开发的 V29 文件与约定

严重度：P0=阻塞 G2；P1=阻塞对应后续 gate；P2=需修正但不阻塞当前实现。

| ID | 位置 | 写死/缺失内容 | 影响 | 严重度 |
|---|---|---|---|---|
| F1 | `v29/migrations.py:105–122` | `REFERENCE_STEP_FILES`/`STEP_NAMES` 固定 1..6，6=wasm | 新版本无合法名字 | P0 |
| F2 | `v29/migrations.py:510–528` | registrar 序列精确匹配；`schema_filename` 只能 `schema_v1.sql`；版本必须在固定 `STEP_NAMES` | `schema_v2.sql` 无法注册 | P0 |
| F3 | `v29/migrations.py:575–615` | Cordis `(1,2)`、Exec `(3,4)`、merged `(1..5)`；无后续域版本入口 | G2/G3/G4/G5 全部受阻 | P0 |
| F4 | `v29/migrations.py:1041–1114` | 1..5 executable equivalence；34 个 stub 逐字节检查 | 真实业务 SQL 替换 stub 后静态检查红 | P0 |
| F5 | `v29/migrations.py:1155–1161` | 断言 runtime schema/migrations 与 `v29/wasm` 不存在 | G4/G5 一创建文件就红 | P1 |
| F6 | `v29/migrations.py:1490–1523,1625–1670` | ledger 只接受 1..6；1..5 必须连续前缀；apply 到 5 停止 | version 7 无法落地 | P0 |
| F7 | `v29/migrations.py:4484–4506,5025–5093` | live catalog/receipt 固定 5 步、5 行、applied 1..5、deferred 0006 | G2 receipt 无法表达真实迁移 | P0 |
| F8 | `v29/tests/test_contracts.py:61–70,607–725` | order/applied/deferred、5/8/35、5 steps 写死 | 扩展 registry 后既有测试红 | P0 |
| F9 | `v29/g1_vector_runner.py:443–510,531–545` | apply 必须严格 `[1..5]`；search-path pin 必须恰好 34 functions | G1 runner 不能用于当前 profile | P0 |
| F10 | `v29/cordis/ports.py:1–671` | 只有 artifact path/EvidenceStore，缺 Command/Query/Driver/SessionCommand 端口 | G2 单写口与 G4 runtime 无接缝 | P0 |
| F11 | `v29/runtime/{session,worker,gateway}.py` + `v29/tests/test_session.py:229–254` | 空 skeleton + 精确 inert AST 断言 | G4 不能只改 runtime | P1 |
| F12 | `v29/exec/seam.py:18–85,195–298` | fixture 仅 `create/mark_executing`；`commit_boundary` wire payload 为 `permit` | G3 需澄清不可序列化 permit 的 native custody | P1 |
| F13 | `v29/exec/obligation.py` | 空 skeleton | G3 无 Service client | P1 |
| F14 | `v29/cordis/schema_v1.sql:811–1057` | 只有 session/operator/helper stub，无 install/fiber/episode/pin/effect 组合面命令 API | G2 需 additive API；search_path/GRANT 覆盖需扩 scope | P0 |
| F15 | 设计 §13.4 写边界 | G2 不能改 `migrations.py`、`ports.py`、`test_contracts.py`；G4 不能改 `test_session.py` | 文件级修复全部越界 | P0 |
| F16 | `v29/contracts/envelope.py` | v1 closed envelope 本身合理；缺 Cordis method-set 定义 | G2/G4 调用会 `unknown method` | P1 |

**根因**：设计 §10.4 要求 additive migration 与唯一 orchestrator，但 G1 把“当前快照”实现成全局不变量；§13.4 又把修复这些不变量的权限锁在后续阶段之外。

## 5. 最小 G1-R 改造方案

目标：保留 G1 已签证据与默认行为，同时让 G2+ 通过同一 orchestrator、同一 ledger、同一测试纪律演进。

### 5.1 必须现在改（G2 前置）

| 文件 | 动作 | 具体修改 | 兼容策略 | 验收 |
|---|---|---|---|---|
| `v29/migrations.py` | 重构/参数化 | ① `MigrationStep` 收集 `version/name/schema_filename/domain/depends_on`；② 删除 Cordis/Exec/merged 固定序列；③ schema 文件按域 allowlist；④ ledger 从“1..5 前缀”改为“已注册集合 + 显式依赖 + 稀疏保留号”；⑤ stub 检查按 profile/STUB_POLICY；⑥ runtime/wasm absence 检查移入 G1 profile；⑦ receipt/live catalog 从 target registry 推导 | 默认 `accept` 保持 G1 profile：1..5、5 行、deferred 0006、34 stubs；G2 显式 target 使用 1..5+7 与新 receipt schema | G1 全量回归；G2 registry 正负例；G1 receipt 形状复现 |
| `v29/cordis/migrations.py` | 扩展 | `MigrationStep` 增加 `domain/depends_on`；G2 注册 version 7、`schema_v2.sql`、依赖 1..5 | 现有 version 1/2 声明字节行为不变 | 假 v2 注册、缺依赖、重复版本、未知版本拒绝 |
| `v29/exec/migrations.py` | 扩展 | 同上，暂不注册 G3 v2 | 现有 3/4 不变 | G1 profile 回归 |
| `v29/tests/test_contracts.py` | 增量扩展 | 保留 v1/v2 历史 validator；新增 G2 receipt/coverage validator 与稀疏 ledger case；不得改历史 5/8/35 语义 | 历史文档仍由原 validator 验证；G2 文档用新 schema id | 原 cases 全绿 + 新 cases |
| `v29/g1_vector_runner.py` | 固定历史 profile | runner 默认显式使用 G1 registry profile，保持 `[1..5]` 与 34 pin | 不重写已签 5 条向量结果 | `test_g1_vector_runner.py` 仍 5 pass |
| `v29/cordis/ports.py` | 扩展 | 新增 `CordisCommandPort`/`QueryPort`/`DriverPort`/`SessionCommandPort` Protocol；保留 EvidenceStore 与 artifact path | 只加类型，不 I/O、不持连接 | 现有 evidence/artifact 测试不红；新增端口形状测试 |
| `v29/cordis/lifecycle.py` | 新增 | 定义 Cordis method 闭集与单写口 client；所有写经 version 7 SECURITY DEFINER API | 不新增第二 runner/receipt store | `test_cordis_lifecycle.py` |
| `v29/cordis/schema_v2.sql` | 新增 | additive DDL、G2 command API、`allocate_event_global_seq` 真实实现、guard/trigger | G1 profile 不加载；G2 profile 加载 | scratch PG 18.4 live |
| `v29/cordis/events.py`、`scanner.py`、`inverse.py` | 新增 | V24 语义改造到 V29 表与 API | 不复制 V24 SQL 文本 | 对应 G2 live/concurrency/crash 测试 |
| `v29/tests/test_cordis_lifecycle.py`、`test_cordis_events.py` | 新增 | 覆盖 §13.2 G2 全部门槛 | 不新增 vector ID | 真实 scratch + 并发 + crash/restart |

### 5.2 可后续改

| 文件 | 时机 | 修改 |
|---|---|---|
| `v29/runtime/{session,worker,gateway}.py` + `v29/tests/test_session.py` | G4，必须同批 | 用 V27 纯函数/barrier 改造；测试从 inert 形状改为端口/无直连 DB 断言，或显式 G4 profile |
| `v29/exec/seam.py` | G3 | 澄清 `permit` 为 native custody 的不透明引用；若改 wire 闭集，按 seam 升版规则处理 |
| `v29/exec/obligation.py` | G3 | 替换为 Service client，只调 bytea API，不直写表 |
| `v29/exec/schema_v2.sql` | G3 | 实现 obligation API 与 restore helper；stub policy 逐函数登记 |
| `v29/exec/native/v25-core/**` | G3 | D4 闭环后 vendor V25 core/process |
| `v29/wasm/**` | G5 | 改造 V26 W2；注册 0006，依赖显式满足 |

### 5.3 明确保留不动

- `docs/reviews/v29-g0-reference-freeze.md` 及 25 项 freeze inventory。
- `docs/designs/v29-g0/sql/**`、vectors、validator、validation summary。
- `docs/reviews/v29-g0-signoff-package.md`、G0 deviation ledger。
- G1 conformance/matrix/deviation 的历史段落与已签 receipt/coverage 字节。
- V24–V28 源码。
- `v29/contracts/envelope.py` 的 v1 闭集与 canonical JSON 规则；需要新 surface 时新增方法集或升版，不静默扩闭集。

G1-R 会产生新的 candidate 字节，必须重新跑 G1 profile 回归与独立 review；不能把旧 signoff 自动延伸到新 commit。

## 6. 版本策略与 Phase 0 A/B 的修订建议

### 6.1 三方案比较

| 方案 | 代码改动 | §10.4 兼容 | G2 是否等待 0006 | 结论 |
|---|---|---|---|---|
| (a) sparse reserved-hole：6=wasm，G2=7，依赖 1..5、不依赖 6 | 中 | 需 owner addendum 将“固定连续顺序”放宽为“注册集合 + 显式依赖” | 否 | **推荐** |
| (b) 严格连续，把 wasm 重编号到更后 | 较少 | 破坏 0006=wasm 的冻结语义与历史 receipt 解释 | 否 | 不推荐，除非 owner 明确重定义 0006 |
| (c) G2 不入 ledger，测试直接加载 schema_v2 | 表面最少 | 违反唯一 orchestrator/唯一 ledger | 否 | **拒绝** |

### 6.2 对原 A/B 的回答

- **B 不推荐**：它保留现状，但 G2/G3/G4/G5 每阶段都会再次申请注册例外。
- **A 不完整**：只改 `v29/migrations.py` 会让 `test_contracts.py` 或 `g1_vector_runner.py` 变红。
- **建议 A′**：授权一次 G1-R，范围包含 `migrations.py`、两个域 registrar、`test_contracts.py`、`g1_vector_runner.py`、`cordis/ports.py`、G2 新增文件与测试；版本采用 sparse reserved-hole。

### 6.3 需要的 owner 裁决

| ID | 内容 |
|---|---|
| OG-ORDER-G2 | 批准 6=wasm、7=Cordis G2、允许 1..5+7 的稀疏 ledger 与显式依赖 |
| OG-G1R-SCOPE | 授权上述 G1-R 文件与新增测试路径 |
| OG-STUB-G2 | G2 只实现 `allocate_event_global_seq` + additive Cordis command API；其余 33 个 stub 按 G3/G4 保留 |
| OG-CORDIS-API | 批准新 DEFINER 函数名称、bytea seam、固定 search_path 与 GRANT；扩 AM-SEARCHPATH-001 的覆盖方式，不发明 vector ID |
| OG-PERMIT-WIRE | G3 前澄清 `commit_boundary.permit` 的 native custody/不透明引用语义 |

## 7. 推荐改造顺序与验收

### R0：owner 裁决

只新增/追加实施文档，落实 OG-ORDER-G2、OG-G1R-SCOPE、OG-STUB-G2、OG-CORDIS-API；不改冻结件。

### R1：G1-R 内核修订

实现数据驱动 registry、sparse ledger、profile、stub policy、receipt 分支；G1 runner 固定历史 profile。

建议验收（尚未执行）：

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
uv run --frozen python -m v29.cli doctor
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g1_vector_runner.py
uv run --frozen python v29/tests/test_seam.py
uv run --frozen python v29/tests/test_session.py
uv run --frozen python v29/tests/test_v25_port_conformance.py
uv run --frozen python v29/tests/test_evidence_store.py
uv run --frozen python v29/tests/test_artifact_paths.py
uv run --frozen python -m v29.migrations accept --profile g1
```

最后一条是 live scratch 验收，必须 PG 18.4；缺 PG 时 exit 2 = not_run，不得算 pass。

### R2：G2 Cordis 内核

按 Phase 1 asset mapping → Deep Plan → slices 执行。G2 target 使用 1..5+7；验收覆盖单写口、replay/conflict、seq DESC、pin/digest/fence、unknown listener、inverse/debt、并发与 crash/restart。

### R3：G3/G4/G5

- G3：D4 后 vendor V25 core/process，实现 PG LedgerPort/Service client。
- G4：改造 V27 session/runtime，同步改 `test_session.py`。
- G5：改造 V26 W2，注册 0006，按显式依赖补入稀疏 ledger。

## 8. 非承诺与残余风险

- 本轮没有修改源码、冻结件或 V24–V28；没有数据库/provider 调用。
- 静态检查、registry 单测、Oracle 建议都不是 live gate。
- 不把 V24 物理表/角色/advance envelope 搬入 V29。
- 不把 V25 FakeLedger/reference owner、V27 offline translator、V26 spike 当生产实现。
- D4/D5/D8 等仍按其原边界开放；本报告不关闭任何 deviation。
- G1-R 是受控内核修订，不是重写 G1 历史；新 candidate 必须重新签认。
- 若 owner 不接受 sparse reserved-hole，则 G2 在版本策略落地前不能进入实现。
