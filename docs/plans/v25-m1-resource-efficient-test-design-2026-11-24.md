# v25 M1 资源高效测试设计 — 2026-11-24

状态：**设计草案，伴随 [B1 supersede](../reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md) 生效**。本文定义 B1 新验收合同及 M1 剩余各 stage（B2/B3/C1–C5/G）的测试与资源框架；只新增文档，不暂存、不提交、不推送。

## 1. 目标与设计动机

- **目标**：M1 剩余推进（B1 验收 + B2/B3/C1–C5/G）的全部测试在本机（单机、当前磁盘/内存量级）可持续运行；不再出现每批十几 GB 的验收过程。
- **动机数据**（成本解剖）：产品代码 524K Rust；合同 case family 均为小确定集合（104/3168×3seed/762/20/30）；数十 GB 花在验收机器自身——per-batch 闭包复制（9,890 cache 文件级身份核验）、fresh cargo home、GB 级 evidence root、为机器定尺寸的 13–18 GiB 磁盘门与 4 GiB RSS guard、单批 1.2–4h 墙钟（r18f=4314s）。根因结论见 [根因文档 §1](../plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md)。

## 2. 四层测试金字塔与预算

| 层 | 内容 | 触发 | 预算（硬上限，超出即该层 FAIL） |
|---|---|---|---|
| **L0 合同单测** | §3.13 case family 逐族直接驱动模块/函数 | 每次源码改动 | 墙钟 <10s/族；scratch <100MB |
| **L1 语料回归** | 冻结语料作为数据由已构建 binary 回放：PGNUM 24,672（`m1_pgnum_gate --replay` 入口沿用）、B1 6,634+30 golden、journal 762 | 每次改动 | 墙钟 <10min；scratch <2GiB |
| **L2 里程碑冻结** | 该 stage 全语料 + 全负控 + golden/mutant/overlay 合取；**每 stage 只跑一次**，同一身份 manifest 的双 seed 各完整执行一遍 | stage 冻结时（非每候选） | 墙钟 ≤30min；**evidence ≤512MB** |
| **L3 集成/生命周期** | PG18 短命 fixture + 进程/owner/lease 生命周期（仅 A4/C2 DB 触点与 B2/B3 进程触点） | 仅当 DB/dispatch/process 代码变化 | 墙钟 ≤1h；fixture RSS ≤1GiB |

全 suite 全局磁盘 floor：启动前 free <4GiB 则拒绝（为整个测试进程留余量，不再有 per-run 13–18GiB 门）。所有层遵守既有纪律：Fake provider、无网络（离线 canary 正控保留）、外部 IO 不进事务、三态退出码（0/1/2）不变。

## 3. 三个结构性替换

1. **身份 = 逐路径 manifest，与测试执行解耦。** 新增 `v25/gate/b1_identity_manifest.json`，以有序 `(path,size,sha256)` 列表覆盖全部 identity 路径，并记录 `Cargo.lock` SHA-256 与私有输入摘要；私有输入包括装载器实际 `load_ref()`／`pinned()` 消费的全部树外部件、cache 与工具链身份，tracked 源依赖按批准 commit/tree/blob + SHA-256 绑定。receipt 记录 manifest 文件自身 SHA-256，manifest 不写自身摘要。`v25/` 下每个文件必须属于 include 或显式 exclude，未归类即 FAIL；测试输出、共享 target 和私有证据目录不作为 payload 输入。每个 seed 前后各计算一次身份，四次数值相等才称「同 tree 双 seed」，同时核 HEAD、index 与实际消费字节；closeout 后逐 include 路径核 `HEAD:<path>` blob SHA-256。任何层不再复制、不再 per-run capture/check；若 manifest 完备性无法实现或 owner/审阅方要求 receipt 绑定 commit SHA，只能按总计划 §3.1 的具名候选 commit 回退，不能混用两种身份。
2. **一个共享 build + 一个已批准 cache。** A1 已核过 125 包 offline cache 身份；cache 只在 `Cargo.lock` 变化时重核一次（重算 lock 与批准 probe 的 digest 相等）。构建一律 `cargo build --offline` + 共享 target 增量；fresh cargo home per batch 停用。
3. **双 fresh → 同身份双 seed。** 排除跨候选拼接的等价做法：同一 manifest 身份、两个 seed/tempdir 各跑一遍完整 L2；两遍全绿即通过。中间无重资格、无身份重建，运行期间不做 Git 写操作，也不创建 per-seed 树副本。

## 4. receipt 与 evidence 政策

receipt schema（每层每次运行一行 JSON）：

```
{format, v, layer, stage, contract="new", identity_variant="manifest",
 manifest_sha256, ordered_input_identities, cargo_lock_digest,
 signature:{S_path, S_sha256, D_path, D_sha256, authorization,
            signed_at, signature_commit},
 command, exit_code, outcome, b1_acceptance, counts, duration_s,
 budget_high_water, first_error
 {label, boundary, context_sha256} | null, evidence_dir,
 seed_memberships_and_digests, identity_checks_before_after}
```

- **first_error 保留原始异常链**（根因文档 §3.5 教训）：类型、模块、traceback 摘要、cause/context、发生阶段、stdout/stderr 空否，单错误上下文上限 1MB。
- 除 first_error 上下文与计数 receipt 外，**不保留全量 stdout/stderr**；L2 里程碑 evidence 总量上限 512MB，超出即 FAIL 并报告。
- evidence 目录沿用 0700/0600/O_EXCL 私有纪律，位于 `prompt-exports/v25-<stage>-<fresh-id>/`；失败批次保留 receipt 与 first_error，不保留中间产物树。

## 5. B1 新验收合同（五模块）

- **对象**：descriptor、schema、result、page、render 五个纯合同模块（依赖 A2 codec）。
- **必跑集合（数据全部已在库）**：6,634 case 语料回放（6,633 公共差分 + RESOURCE.004 诊断角色照旧）+ 30 golden digest + 3 mutant（必检出具）+ 6 overlay resolution + §3.4 负控边界五类（pretty/canonical、pin-dict/path、bytes/JSON、accepted=false 自锁、loader 前置顺序）。
- **薄 runner**：单文件 Python gate（`v25/tests/test_b1_contract.py` 形态），驱动已构建 binary，用 `v25/harness/m1_b1_contracts.py` 的 `strict_json`／`typed_equal`／`compare_one` 比较真实 Rust 输出与独立 Python reference；`common.py` 负责 canonical JSON+LF 字节。`normalize.py` 不承担该比较，无 PTY/READY/issuer/资格链。
- **通过判据**：L2 冻结门全绿 + 同一身份 manifest 的双 seed 各完整执行并通过；receipt 签发即 **B1 PASS（新合同）**。旧 284 命令/suite/outer 机器不再运行。
- 旧 `m1_b1_*` harness 与旧 B1 展开物的逐文件退役候选见 §10；退役在 L2 **之前**按 owner 签字清单执行，新 gate 实际消费的输入与比较资产不得落入退役面。

## 6. §3.13 case family → 层落点映射

| family（§3.13 原名） | 层 | 驱动方式 |
|---|---|---|
| CANON-PY / CANON-J / CANON-PG | L0 | codec 单测 + L1 语料回放兜底 |
| JOURNAL-OPEN/READ/RECOVERY-INDEX/DURABLE/PAYLOAD | L0 + L3 触点 | journal 单测；锁竞争/fsync 故障注入属 L0 |
| WIRE-V1 / WIRE-V2 | L0 | 帧级负控 |
| DESCRIPTOR-SCHEMA / RESULT-RENDER-PAGE | L0 | B1 五模块单测 |
| PROVIDER-BUILD / PROVIDER-INTERPRET / HISTORY-NEXT / PRICING / SECRET-BOUNDARIES / M2-PORTS | L0 | C1 阶段单测（Fake provider） |
| SINGLE-ORDER / FAIR-SELECTION-104 / FAIR-ENTRY-3168 / STATS-20 / PHASE-EQUIVALENCE / OWNER-ISOLATION / BUSY-ADMISSION / TOOL-INLINE-QUEUEING | L0 | 确定性小集合，seeds 0/1/25 |
| D-LEASE/RECOVER/TOKEN/NOIO/ERROR/TOOLLEASE | L0 | lease 状态机单测 |
| IPC-FRAMING / IPC-DEDUP / IPC-CACHE-BOUND / TICKET-LIFECYCLE / TICKET-EOF | L0 + L3 | 状态机单测 + 一次真进程 EOF 竞态（L3） |
| COMPAT-READONLY / LOCAL-RECOVERY / SHUTDOWN | L0 + L3 | 恢复/关停负控各一次真进程（L3） |
| PGNUM 24,672 / B1 6,634 / journal 762 语料 | L1 | binary 回放 |
| 各 stage 冻结合取 | L2 | 本表全部 + 负控 |
| A4/C2 DB 生命周期、B2/B3 六语言 launcher | L3 | 短命 PG18 fixture；六语言孤立目录进程生命周期 |

## 7. 与旧范式成本对照

| | 旧（每 FULL 批） | 新（M1 全剩余推进累计口径） |
|---|---|---|
| 磁盘 | 13–18GiB 启动门 + GB 级 evidence root | 峰值 <2GiB；evidence ≤512MB/stage |
| 时间 | 单批 1.2–4h × 双 fresh × 每候选 | L0 秒级随时；L2 ≤30min/stage ×1 |
| 迭代放大 | 修一缺陷→重新资格→全量重跑 | 改动→L0/L1 分钟反馈；身份随 git 免费保持 |

## 8. M1 剩余各 stage 的验收落点

| stage | L2 冻结门内容 | L3 触点 |
|---|---|---|
| B1 | §5 全集合 | 无（纯模块） |
| B2 wire/process | WIRE-V1/V2 全负控 + 超限/stdin/pipe/signal/异常退出分类 | 一次真子进程生命周期 |
| B3 registry/launcher | runtime/artifact 变更零 spawn + 三 native launcher + compile-fail 正负控 | 六语言孤立目录各一次生命周期 |
| C1 provider/history/pricing | PROVIDER/HISTORY/PRICING/SECRET 全族 + Fake 全链 | 无 |
| C2 共享 spine | D-* 全族 + owner 隔离 + phase equivalence | 一次 PG18 fixture 生命周期 |
| C3 两调度器 | 104/3168×3seed + 配额/claim guard/stats/stop_reason | 无 |
| C4 supervisor/IPC/ticket | IPC/TICKET 全族 + busy/secret/fd | 一次 EOF/关停真进程 |
| C5 compat | COMPAT-READONLY + 门面独立运行 + 零写口证明 | 无 |
| **G 收口** | 上述 stage receipt 合取索引 + 14 主命令身份核对 + 19 继承回归（v24 现有命令，本就分钟级）+ 当次 M4 34 项 | — |

G 不新增 corpus；它核对的是"各 stage 已按本设计各自冻结"这一事实的 receipt 合取。

## 9. 必须保留清单（新设计的前提资产）

M0 冻结基线全套；A1–A4 gate/receipts/语料（v6 109M、m1_a3_cases 75M、pgnum_probe）；`m1_b1_contracts.py` 的 `strict_json`／`typed_equal`／`compare_one`、`m1_b1_catalog.py`、`m1_b1_reference.py` 与 `common.py`；A 段保护件 `m1_a1_identity.py`；§3.13 合同表；§3.4 负控知识；全部历史 plans/reviews 文档（只增不删）。B1 新 gate 消费的 `b1_input_catalog.json`、`b1_resolution_overlay.json`、`b1_build_profile.json`、六个固定 casefiles 及其实际 `load_ref()`／`pinned()` 闭包全部保留；`b1_execution_plan.json` 保持旧 `b1_acceptance=false` 的历史语义。`v25/gate/b1_mutant_control_overlay_20261112.json` 及其 legacy 引用是 PGNUM 两角色控制（正控 `EQUIVALENCE_POSITIVE_NOT_DETECTION` 与负控 zero-case）的冻结权威，同样受保护，不落入 `gate/` 退役面。

## 10. 停用与逐文件退役候选（L2 前执行）

本节是**候选清单，不是当前删除命令**。旧「`gate/` B1 区域约 31MB」只是历史探针口径，现已作废，不构成容量目标或删除依据。E4 只能在实际导入／读取闭包已查清、下列前置全部满足、owner 对精确路径签字后，逐路径执行非递归 `rm -- <file>`；不得使用通配或 `git rm`，删除保持未暂存直到 closeout commit。发现共享消费者、历史恢复依赖或新 gate 依赖时，该文件转为保留例外并重修签字清单，不得静默恢复或继续删除。

### 10.1 明确排除在退役面之外

- 新入口 `v25/tests/test_b1_contract.py`；比较资产 `v25/harness/m1_b1_contracts.py`、`m1_b1_catalog.py`、`m1_b1_reference.py`、`common.py`；A 段保护件 `m1_a1_identity.py`。
- `v25/gate/b1_input_catalog.json`、`b1_resolution_overlay.json`、`b1_build_profile.json`、`b1_execution_plan.json`、`b1_mutant_control_overlay_20261112.json` 及 mutant overlay 的 legacy 引用；六个固定 casefiles、实际 `load_ref()`／`pinned()` 输入闭包、消费的 vectors 与原 profile/映射。
- M0/A 段资产、全部 receipts、FULL1 FAILED 原始现场、E1–E3、`FINAL-INDEX`／`RESTORE-MAP`、retained 责任记录，以及 `prompt-exports/` 和 `prompt-exports-archives/` 的全部现有内容。后两者分类与清理另案。

### 10.2 旧测试脚本（22 个精确路径）

```text
v25/tests/test_b1_a4_copy_adapter.py
v25/tests/test_b1_a4_source_controls_equivalence.py
v25/tests/test_b1_contracts.py
v25/tests/test_b1_diagnostic_controls.py
v25/tests/test_b1_discovery_controls.py
v25/tests/test_b1_discovery_resolution_controls.py
v25/tests/test_b1_full_entry.py
v25/tests/test_b1_helper_identity.py
v25/tests/test_b1_jobs_nested_controls.py
v25/tests/test_b1_joint_repair_controls.py
v25/tests/test_b1_nested_owner_controls.py
v25/tests/test_b1_outer_controls.py
v25/tests/test_b1_owner_fault_controls.py
v25/tests/test_b1_prior_glue_controls.py
v25/tests/test_b1_prior_lifetime_controls.py
v25/tests/test_b1_proof_controls.py
v25/tests/test_b1_rebase_projection.py
v25/tests/test_b1_recovery_controls.py
v25/tests/test_b1_recovery_seams.py
v25/tests/test_b1_restore_binding.py
v25/tests/test_b1_review_controls.py
v25/tests/test_b1_review_owner_controls.py
```

`test_b1_helper_identity.py` 必须先按 OQ2 完成仅该路径的 WIP-preservation commit（或 owner 明确改为仅私有副本并重新签字退役清单）；不得把当前未暂存 diff 顺手带入删除。

### 10.3 旧 B1 harness（23 个精确路径；比较器三件套已剔除）

```text
v25/harness/m1_b1_a4_source_controls.py
v25/harness/m1_b1_admit.py
v25/harness/m1_b1_build.py
v25/harness/m1_b1_closure_controls.py
v25/harness/m1_b1_e11_preflight.py
v25/harness/m1_b1_emergency.py
v25/harness/m1_b1_fixture.py
v25/harness/m1_b1_helper_identity.py
v25/harness/m1_b1_identity.py
v25/harness/m1_b1_ledger.py
v25/harness/m1_b1_mutants.py
v25/harness/m1_b1_outer.py
v25/harness/m1_b1_owner_controls.py
v25/harness/m1_b1_pg.py
v25/harness/m1_b1_phase_facts.py
v25/harness/m1_b1_prior_controls.py
v25/harness/m1_b1_process.py
v25/harness/m1_b1_regression.py
v25/harness/m1_b1_resolutions.py
v25/harness/m1_b1_resources.py
v25/harness/m1_b1_specialized.py
v25/harness/m1_b1_suite.py
v25/harness/m1_b1_terminal.py
```

`m1_b1_identity.py` 只有在 ROOT/CATALOG/`pinned()` 行为迁入新 gate 或新小模块、`m1_b1_catalog.py` 仅单行改 import，并以路径拒绝、symlink 拒绝、size/SHA 不符和 stat 漂移负控证明等价后才可退役。`m1_b1_mutants.py` 只有在三个 SITES 锚点、唯一替换与语义检出判据（含 PGNUM 两角色控制）转录进 gate 清单，并在旧文件仍在场时完成预检后才可退役。

### 10.4 旧 gate 展开物（5 个精确路径，均须先证无共享／历史恢复消费者）

```text
v25/gate/b1_helper_profile.json
v25/gate/source_manifest_b1.json
v25/gate/commands_m1.json
v25/gate/contract_inventory_m1.json
v25/gate/scenarios_m1.json
```

`scenarios_m1.json` 等名称含 M1 不等于可删除：E2/E4 必须核查其它 stage 与保护工件的读取／解析引用；`source_manifest_b1.json` 还须核查历史恢复引用。不能证明可退役即保留并列为例外。

### 10.5 退役前置与删除后检查

1. 对清单内每个文件逐一证明 tracked（`git ls-files --error-unmatch -- <path>`）且 `git diff --exit-code -- <path>` 为零；helper 当前修改必须先按 OQ2 处置。未跟踪或有不明的额外文件不并入清单。
2. 冻结实际 import/read 闭包和 manifest 完备性分类；任何新 gate 进口不得指向待退役文件。mutant 迁移、pin 迁移及五类负控预检已完成。
3. owner 签署逐文件清单后，才逐路径 `rm -- <file>`；不得 `git add`、`git rm`、递归删除或用通配。删除后复验闭包／manifest，再进入同身份双 seed L2。
4. 若退役后 L2 因缺文件失败，将该文件列为保留资产并重修本节签字清单，按原 SHA 精确恢复后重新执行完整 L2；不得用退役前结果补证。

## 11. 实施顺序

1. 落薄 runner + `test_b1_contract.py`，先以极小真实输入核端到端，再用同一入口完成五模块 6,634+30 与六 overlay 的 L1 回放；identity manifest 从第一步启用完备性检查。
2. 补 §3.4 五类负控及各自正控并全绿；完成 native 19+3 精确测试、三 mutant 定点预检、parent harness fake-child 失败路径测试。mutant 机制先在旧文件在场时验证，OQ2 可选独立观察实跑也在此窗口完成，结果只入台账。
3. 按 §10 经 owner 签字的精确清单逐路径退役，保持删除未暂存；复验实际导入／读取闭包与 manifest 完备性。
4. 冻结身份并执行一次完整 L2：同一身份 manifest 的固定双 seed 各跑完整集合，四次身份计算相等，合计 ≤30min。
5. 验证唯一 receipt 的读回、成员、预算、身份和 `b1_acceptance=true` 后，才在 supersede 文档追加独立 **B1 PASS（新合同）** 注记；旧 FULL1 FAILED 不回写，M1 仍 INCOMPLETE。
6. 更新 `v25/README.md`、conformance matrix、deviation ledger 与总计划 Result，完成工作区／暂存 blob／`HEAD` 三段身份核验后按 owner 批准路径做唯一 closeout commit；push 仍需另行明确授权。
7. B2 起按 §8 逐 stage 推进：先 L0 family 后 L2 冻结，L3 只在触点 stage；这些后续 stage 不属于本次 B1 closeout。
8. G 收口 → 按 AGENTS.md 收尾工件与逐路径提交规则办理（本地 `v25:` commit；push 届时按用户明确授权）。

每步完成即向 owner 报实际耗时/磁盘/evidence 数字，与 §2/§7 预算核对。任何步骤失败即停，不默认重试或换 tree 拼批。

## 12. 已裁决事项与剩余开放问题

| 问题 | 裁决／待决 |
|---|---|
| retained PG 两个精确拼写 `/private/tmp/v25-m0-pg-9vt2fhf`／`/private/tmp/v25-m0-pg-9vt2qfhf` | OQ1 已按双行拆分：运行时责任为 `observed absent / cleanup provenance unknown`，可局部关闭；证据责任为 `referenced directory absent, not reproducible`，保留损失记录。E0 私有证据与输出 SHA-256 见 supersede §5；不授权启动、停止或清理任何 PG |
| A1–A4 gate 是否迁移到新 runner | 不迁移：保持冻结引用；codec/journal 变更时新 L1 以语料回放覆盖回归 |
| A 窗 `test_b1_helper_identity.py` tracked 修改 | OQ2 无条件保史；当前文件 SHA 与 11/23 fresh exit0、59/59 回执相同，较早 0-run 记录作为前一时刻保留。仅该路径的 WIP-preservation commit 仍须 owner 明确批准；可选观察实跑不 gate 保史 |
| 11/23 四份执行／调查／Oracle 对账／计划文档 | 内容与秘密审查后进入独立 history commit，不并入 PASS；两个 11/16 JSON candidate 与根目录额外脚本不提交、不运行，另行保留处置 |
| MB／GiB 字节单位 | **唯一剩余合同开放项**：封候选前由 owner 明确 MB 采用十进制、GiB 采用二进制，并写入固定预算配置与 receipt；未明确不签发 PASS |
