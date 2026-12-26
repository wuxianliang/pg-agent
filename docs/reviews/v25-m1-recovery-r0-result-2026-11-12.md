# v25 M1 completion recovery — R0 result（2026-11-12）

状态：**R0 身份/入口材料绑定完成；建议仅放行 R1 pure controls。** R1–R5 未执行，B1 UNVERIFIED、M1 INCOMPLETE。device 迁移接合保持具名 **UNBOUND**，阻断旧 external capture 及后续完整验收，不阻断 R1 root/argv/import 纯控制。

本次用户明确恢复执行的授权覆盖历史暂停；当前明确只执行 R0。只读核验与本动态报告写入已获授权，不重新询问。未实施 R1、未启动子 agent、未执行 Cargo/tests/PG/provider/full、未 restore/pack、未暂存/提交/推送；未修改源码或规范。本文不授予后续阶段 PASS 或 Git 写权限。

## 1. 当前独立观测与规范绑定

观测时间：2026-11-12T04:49:18.886149+00:00（Git 初始快照）；2026-11-12T04:52:25.181947+00:00（有界材料核验）。所有 shell Git 使用 `git --no-optional-locks` 或 `GIT_OPTIONAL_LOCKS=0`。RepoPrompt `manage_worktree.show @current` 与物理 shell 独立核对一致。

| 项目 | 当前事实 |
|---|---|
| 物理根 / cwd / Git top-level | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` |
| binding | `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` |
| branch | `v25/m0-baseline` |
| HEAD | `324ca7396b7f72ce5de8555766162bed618a630f`，匹配用户 expected |
| upstream | 无；查询实际 exit128，准确 stderr：`fatal: no upstream configured for branch 'v25/m0-baseline'`（原流末尾 LF） |
| effective origin URL | `https://gh-proxy.com/https://github.com/wuxianliang/pg-agent.git`；只读观察，不变更 remote，也不确定最终集成路由 |
| 本次 recovery 计划 | `docs/plans/v25-m1-completion-recovery-2026-11-12.md`，100229 bytes，SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| 原 M1 合同 | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md`，128538 bytes，SHA256 `eb6ecae1d5077667ab53c94522692ab03094212e161555b63ccefede62c0ca08` |

首先完整读取 recovery 计划（1247 行）。本次将实际计划原 bytes SHA 绑定到 R1，不声称存在另一份独立批准 SHA。§3.17 具名裁决 `M1-ADJ-RECOVERY-SEAMS-20261112` 随该 SHA 绑定，不重开选择：D1 纯 snapshot/transition helper、旧 consumers 逐点核准；D2 每次 full 内 compile 后/begin 与昂贵业务前同 validator 早核，最终仍全核；D3 先小见证/八 controls/廉价观测，再双 fresh；D4 私有稿精确 rebase、只局部替换具名不兼容处；D5 独立 M1 在旧 M0 preflight 前分流；D6 默认精确 M0、显式精确 M1 format，共用严格展开算法。报告不改这些裁决。

## 2. 完整 porcelain 与 index 证明

实际完整消费 stdout 后在内存计算摘要，没有用截断显示推断状态。以下为写本报告之前的快照：

| 只读观测 | exit / 完整原流身份 |
|---|---|
| `git status --porcelain=v1 --untracked-files=all` | 0；106139 bytes / 1396 行；SHA256 `0d0bf11d72fca94f35a7ec417c14cbf52b3b2ba8444ae0cf7324b543912cc416` |
| 同命令加 `-z` | 0；106139 bytes / 1396 NUL entries；SHA256 `794ca918d5f38ebb6111a0e942c062e00e025f57c2619c8e48f56b19b9b099cb` |
| `git diff --cached --raw` | 0；0 bytes，SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`；暂存变更为空 |
| `git ls-files --stage -z` | 0；1668 entries / 141526 bytes；SHA256 `7796fc0edd031accc8b79c46e49c770f5ca14903fb92294fbf124c534bf88c40` |
| `git ls-files --unmerged` | 0；无 unmerged entries |
| index 原 bytes | 196329 bytes；SHA256 `f8fa702ec5360a8e51005f282c0ebd2a8bbb1c17225e259c06f0d170a4d86347` |

“空 index”在此精确表示空 staged diff，index 本身存在且有1668条。index 物理路径为 `/Users/wxl/Projects/pg-agent/.git/worktrees/rp-worktree-v25-m0-baseline-68610da6-7baf963d/index`，device=16777233、inode=218625701、mtime_ns=1794457243566654000、ctime_ns=1794457243566822100。没有 refresh/index 写命令。

当前 4 tracked modified / **1392 untracked**，不照抄计划历史 1390。1392 是当前实测，本文不在缺历史 full porcelain 的情况下追认两条新增的确切来源。既有 tracked modified 精确集合：

- `docs/designs/v25-rust-control-pump-2026-11-06.md`
- `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`
- `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`
- `v25/README.md`

全部既有未提交内容保留。唯一新增输出是本文，故写入后预期为4 tracked modified /1393 untracked，不能与写前摘要混用；不暂存任何已有工作。未逐一重新审计所有无关未跟踪 payload，不将 Git 状态等同全树 bytes 不变证明。

## 3. 当前 source 与 historical739

独立用 stdlib 展开 `v25/gate/source_manifest_b1.json` 的 include/exclusions，核重复与当前路径，并重读实际文件 size/SHA；没有 import 项目、调用 gate 或使用历史 aggregate 代替重算。此前完整展开也检查了 recursive symlink directory、normative inclusion、case-fold collision 与各 glob 非空；这是静态身份核验，不是 validator/行为 gate PASS。

- 当前 739 文件 aggregate：`8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`。
- historical739 来源：`prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CANDIDATE-FINAL-739.json`，94736 bytes，SHA256 `a85707542102bfef4685c99565f06e7528d5d870fe646761b04d59a861e6f66e`。
- 历史声明与历史 rows 重算、当前严格展开 rows 重算三者一致；相对 historical739：**0 added / 0 removed / 0 changed**。
- 精确路径集合 canonical SHA256：`afd66fdd242f88e4ad260aa2cd293bcf41275f817f3809cd90b40dcb925d671f`。rows 按 path UTF-8 排序；aggregate 域为每行精确 `path/size/sha256`，Python `json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')`，无尾 LF。路径集合摘要对排序后 path 数组用同一编码。
- source manifest 自身3424 bytes，SHA256 `1daeb4f40d23739fea6f249b0a972b141f39b02e6ed712cd2d57a5c33416715b`。该精确 manifest＋历史739 rows＋当前零差异给出可复现 exact set，未另建或放宽 source manifest。
- 本 recovery 计划与本动态报告不在旧 B1 source aggregate 中；规范 SHA 必须单独随新候选传递。相同 source bytes 不表示 metadata/外部 epoch/新行为验收相同。任何 R1 源修后重新冻结身份，不沿用739行为 PASS。

## 4. R1 可复用入口与唯一具名外部阻断

历史输入根简称 `D=/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01`。这些文件现已展开，按精确物理路径读取，**不需要 restore 才能开始 R1**：

| 输入 | 当前用途 / 证明限度 |
|---|---|
| `D/CONTROL-CONTROLLER.py` | 4383 bytes；历史行3在 bootstrap 前 import 项目；只读参考，禁止原地修或直接运行（它会创建 controls 并进入八控制） |
| `D/CONTROL-WORKER.py` | 19465 bytes；行7期望 argv 为 worker/output-root/mode；行33/85会触发旧 `B1Inputs.capture()`；不能用 root 修复后直接执行它来冒充纯入口控制 |
| `D/CONTROLLER-LAUNCH.json` | 原记录是批准 Python `-B <absolute-controller-script>`；实际相对 argv 的澄清在 failure record |
| `D/CONTROL-FAILURE-RETAINED.json` | 历史 exit1、0/8 children、无 controls store/plan、未 retry；不改写 |
| `D/CONTROLLER.stderr` | 360 bytes，SHA256 `81fb51196c258a7ab1dd12513f20c988745edc33237d40a28549c9146c57556b`；末行准确 `ModuleNotFoundError: No module named 'v25'` |
| `D/CONTROLLER.stdout` | 0 bytes；不是新控制成功证据 |
| `v25/harness/m1_b1_outer.py` / `m1_b1_admit.py` / `m1_b1_process.py` | 只读提取真实入口/admit/有限 owner 合同；不改 ACK/PGID/birth/cleanup/资源口径 |
| `v25/tests/test_b1_contracts.py` | 既有 full/compile 入口只读参考，本次不得调用 |
| `v25/tests/test_b1_recovery_controls.py` | recovery 计划的未来正式入口；R0未创建、未运行，不伪称已存在 CLI |

**UNBOUND：B1-EXTERNAL-DEVICE-REBIND-20261112。** catalog 精确绑定输入为：

`prompt-exports/v25-m1-b1-executor-integration-20261111-01/ENVIRONMENT-DEVICE-TRANSITION-01.json`

3554404 bytes / SHA256 `289dba11de4193972aeb694a7b10914d2c281859d8066a137ff230f1e7b13dfd`。其 `files[0].current` 指向：

`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports-archives/v25-m1-b1-a4-rebase-prep-20261110-01.g0001.manifest.jsonl`

该 row 要求 `device=16777226`，当前实读 `st_dev=16777233`；inode 两者均217716857、ctime_ns 两者均1794371005588220000。只取此一个充分见证，不扩大审计或推断迁移原因。按当前 `m1_b1_identity.py external_identity()` 对 current row 的逐字段相等谓词，这足以静态阻断旧 capture 的 `b1_device_transition_current_binding`。**未实际调用 capture，不记录一次虚构运行失败。**

此项不阻断只验证 root/argv/import 的 R1 pure controls；阻断直接运行旧 snapshot-start、旧完整 controller 以及后续要求 external identity 合格的验收。后续由身份接合 owner 在计划§3.15与§4.1范围内具名解决：保留原 archive/manifest/receipt/restore-record SHA链；精确登记原→当前 device/inode/ctime、权限/uid-gid/mtime/xattrs与 bytes/exact-set；新显式 binding 输入进入 candidate external identity，执行时 before=after。禁止改旧 epoch/receipt、忽略 inode、选择“最新”来逃过冻结；R0不创建该映射、不解除 UNBOUND。若修改 `m1_b1_identity.py`，另有界交接该路径后实施；该路径不授 R1 写权。

批准工具只做文件存在性/可执行位及 bytes 对照，没有运行 Cargo/rustc/rustup/guard 自测：

- Python alias `/Users/wxl/Projects/pg-agent/.venv/bin/python3` → `/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12`；五项历史 Python provenance 文件 size/SHA均同历史。R0 stdlib脚本实际使用该venv的 `bin/python -I -B -`。
- 固定工具链目录 `/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin` 的 cargo/cargo-clippy/cargo-fmt/clippy-driver/rustc/rustdoc/rustfmt，以及 /usr/bin/cc、ld、xcrun、sandbox-exec、/bin/ps，12项均存在、可执行、bytes同 `D/TOOLS-BEFORE.json`。未证明动态库/SDK/完整可编译性或当前 guard 能力。
- prepared CARGO_HOME：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home`；目录存在、125个 .crate 存在；catalog声明的262 extra-file路径均存在。没有在 R0 执行 offline build/fetch/unpack，也没有授予该home完整正确性/metadata资格。
- catalog 的7个直接 archive packages及1个transitive包，其指定 archive/manifest/receipt 与各1份 restore-record路径均存在。R1不消费其业务 payload；完整流、精确readset、metadata与当前epoch验证留到实际消费阶段。早期较宽的B1 catalog读取曾超过工具输出限额，见§7，不作为完整归档审计结论。未 hash 后续 B2–G 的整个 archive。

## 5. 有界 R1 派工输入与 write/read ownership

**本报告只给出下一派工合同，不执行或派出 R1。** R1继承上述 root/branch/HEAD/binding、计划SHA、source aggregate和下表 admission readset。开始前复验；冲突即停，不清理现有工作区。

R1唯一可写路径：

1. `v25/tests/test_b1_recovery_controls.py`：只实现/执行 root、实际 controller/worker argv、隔离 globals 与 import 来源的 R1 子集；partial 明确 exit2/INCOMPLETE，不进入 transition/八controls/full，不产生 B1 acceptance。
2. `v25/harness/m1_b1_outer.py`：仅确有必要的实际入口 root/bootstrap/argv 接合；原 Guardian owned 集合、进程资格、准入、资源限额与cleanup不改。若纯私有 bootstrap 足够，不要求改该文件。
3. **新且空的** `prompt-exports/v25-m1-recovery-r1-entry-20261112-01/**`：冻结 stdlib bootstrap、新 controller/worker payload、正负控和 raw/intent/terminal/receipt。若已存在，拒绝覆盖并先选定另一明确新目录、记录映射。R0未创建它。

其余源码/规范、旧 `D/**`、旧receipt/manifest/epoch、Git/index、后续阶段文件只读。不得调用旧 controller 全循环、旧 worker snapshot/capture、Cargo/tests中的业务集合、PG/provider/full、restore/pack，不自行重试full或暂存提交。新controller必须支持有界入口控制并在业务能力前返回，不能直接把旧controller完整body当smoke执行。

R1正控：实际 controller 与worker每层都使用冻结 stdlib `-c` bootstrap，在首次项目 import 前核物理root、入口size/SHA；批准解释器与源码root分开；隔离globals，不把私有脚本注册为项目模块；显式排列每层argv及各层所需flags，记录import实际路径来自本worktree。负控至少错root、缺root、错payload SHA、错参数顺序、script/`-c`层混用；父测试核稳定准确拒绝与零业务child。R1不得通过monkeypatch旧external verifier/skip当作完整输入核验。

仅准具名本地pure-control子进程；child≤15s、总≤1800s、私有新增≤128MiB、output≤32MiB、运行free≥8GiB，批准OS guard/私有HOME-XDG-config与秘密剥离；固定UV_OFFLINE=1/UV_NO_SYNC=1/UV_NO_ENV_FILE=1/PYTHONDONTWRITEBYTECODE=1。PG owner NONE，零业务IO。记录实际argv/cwd/清洗后的有效env、解释器/payload/import身份、exit、raw size/SHA、PID/PGID/birth、reap/group observation/cleanup errors；EPERM/监视缺失如实UNVERIFIED或失败，不填groupgone。R1 release需当前候选身份稳定、正负控原始证据及协调独立核验；纯入口通过不解除本报告device UNBOUND。

R1–R5按依赖串行交接同路径，不允许并行写。精确阶段归属如下，均为未来范围：

| 阶段 | 独占写面（未列者只读） | 必留义务 / release边界 |
|---|---|---|
| R1 | 上述两个产品/测试路径＋唯一新私有root | 实际root/argv/import正负控；不运行旧八controls、不授seal/full |
| R2 | `m1_b1_contracts.py`、`m1_b1_phase_facts.py`、recovery controls测试；`m1_b1_suite.py`与`m1_b1_resolutions.py`仅逐旧consumer核准后必要接入 | 纯helper从批准manifest推导125/7997；闭schema/marker集合单调/真实树原verify全保留；§3.3.2全部正负控；不批量放宽旧全等 |
| R3 | `m1_b1_phase_facts.py`、`m1_b1_suite.py`、`m1_b1_regression.py`、`m1_b1_resolutions.py`、`test_b1_contracts.py`与recovery测试；`m1_b1_build.py`仅必要输入/prefix接缝 | 同validator早/晚核、原facts/body/业务顺序；A3/A4 producer→consumer全字段对照、xattr/行预算及readset等价性；动态producer与真实prefix留R5；身份device接合另具名移交identity路径，不自动扩大R1 |
| R4 | recovery测试、新固定controller/worker与独立证据；仅计划§3.17小记录所需的suite/phase_facts/outer观测接合 | 原八名称exact set、真实raw/receipt/cleanup；不新增监控器/抬预算/重跑API probe，不冒充full资格 |
| R5 | 已冻结source/规范只读；每套新fresh home/target/build/evidence和协调独立报告 | 两套同共同输入、分别调度、各自构建；真实prefix早核→业务产物→原时点动态核验/seal/consume→全284晚核；任何源修使两套重冻重验 |

上述表中短文件名均位于 `v25/harness/`，`test_*.py`位于 `v25/tests/`。凡跨阶段共享路径先交还再接管；新身份接合必须列精确新可写输入，不以此表授权未知文件。R5每套保留284命令/6634请求/607义务/6679断言/30golden、三mutants、六overlay、A2 224813、A3 762+3locks、A4 PGNUM24672+27detector/229责任及RESOURCE004原诊断角色；start free13GiB/run8GiB、scratch6GiB/5.5GiB中止、outer/inner各2GiB、output32MiB、command240s、Guardian14400s/外14430s。唯一PG owner与RETURNED、outer终态、协调独立核验和新scope review对账均为必需。R0/R1不执行这些验收，也不以无upstream提前阻断技术工作。

## 6. 精确 admission readset identity

下表为R1绑定的有界准入读集；路径相对本物理root（绝对工具另列于§4）。这是所列材料的 bytes 身份，不声称原私有包全部metadata/exact-set或所有额外探索读取都经过正式audit。source exact set另由§3绑定。对相关metadata，§4保留已证device冲突，禁止将byte相等扩大成历史epoch相等。

| path | bytes | SHA256 |
|---|---:|---|
| `AGENTS.md` | 7411 | `4719addaadeca06f652c96e213023d378c84905287a17af3f182c0c2bb6c9cb9` |
| `docs/investigations/v25-m1-864a-stalled-acceptance-2026-11-12.md` | 32602 | `b49ca76e770a88a49dd413a30a888cd42aeb33585e50c66b06c05a20dc46d29c` |
| `docs/plans/v25-m1-completion-recovery-2026-11-12.md` | 100229 | `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md` | 128538 | `eb6ecae1d5077667ab53c94522692ab03094212e161555b63ccefede62c0ca08` |
| `docs/reviews/v25-m1-b1-source-checkpoint-2026-11-10.md` | 23692 | `90bdf7d0aae02f6e222543e38bd393ff8c0bdcc096695bfe6f1d67bd77538301` |
| `docs/reviews/v25-m1-completion-recovery-plan-critique-2026-11-12.md` | 16702 | `4c9b0f3bd7e972f1607ac8ba3f5f885d84f6daac1fc68cd6ee823e980f8085a6` |
| `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md` | 7161 | `6406e1946e09142f7effca838a5a5fcc3a3876a1e442f32e25b5de6858f0f9c6` |
| `prompt-exports/v25-m1-b1-executor-integration-20261111-01/ENVIRONMENT-DEVICE-TRANSITION-01.json` | 3554404 | `289dba11de4193972aeb694a7b10914d2c281859d8066a137ff230f1e7b13dfd` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CANDIDATE-FINAL-739.json` | 94736 | `a85707542102bfef4685c99565f06e7528d5d870fe646761b04d59a861e6f66e` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROL-CONTROLLER.py` | 4383 | `bf5c17286aaf9df2e96f5082e00a79452012d46b3f17eaea4b1e492afd7d8805` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROL-FAILURE-RETAINED.json` | 1512 | `e25d5fcf30153729df628ff2a2aa8399f6b93aac681a17462f69d80a08d26115` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROL-WORKER.py` | 19465 | `e6e31050480000b6283d80d141ef8fb7565e69659eb1c67345380a0ce8478820` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROLLER-LAUNCH.json` | 514 | `f7a7605347fd464ce0ee80273492a86cb65772b9e06a3d2cf724cd35048bf9dd` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROLLER.stderr` | 360 | `81fb51196c258a7ab1dd12513f20c988745edc33237d40a28549c9146c57556b` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CONTROLLER.stdout` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/EXACT-MANIFEST.json` | 11782 | `e8a744f70cbdc3a29a08266d17bd5d424a9ff7435498b521ac4edcc580cb9b48` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/HANDOFF.md` | 3830 | `68486c8e6f687ab6d5bf8941cd75aecc7afa8192e66d4bc0f3a979120cced35b` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/INPUTS-BEFORE.json` | 1661876 | `e7db91f4443b2eac16e8f1f72a1ca67d1d2a19c15e07929d9d51ab7467c6dc33` |
| `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/TOOLS-BEFORE.json` | 4372 | `d2885f5e87a258cb391e3511006ad3f4e0be24e92cd9af0c728f86cd74316f23` |
| `v25/gate/b1_build_profile.json` | 157443 | `bc3f56dd7ae35dd5bc7948bd8660755e1d1fe6821b58e7817de5015c10002d91` |
| `v25/gate/b1_input_catalog.json` | 87520 | `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47` |
| `v25/gate/source_manifest_b1.json` | 3424 | `1daeb4f40d23739fea6f249b0a972b141f39b02e6ed712cd2d57a5c33416715b` |
| `v25/harness/common.py` | 12654 | `15187fda5d86b7503ef3d6d8f587ba28a5df22eccb43aa5ea5217c3883d3dcf6` |
| `v25/harness/m1_b1_admit.py` | 2416 | `d01b59d1a2c54c59acd29e4cd5244454a5be1682484f6ae18f53c2d79ed62c9d` |
| `v25/harness/m1_b1_identity.py` | 10708 | `604e67c8add2781e380aa509fb2b800d82a143df6563c7e39ce1a43d2221202f` |
| `v25/harness/m1_b1_outer.py` | 26587 | `de659bcbd08036b8f284fade5420d47c1facbbab7b68dec9937741c9be11ded7` |
| `v25/harness/m1_b1_process.py` | 19251 | `833cc26ef9f1e5b1af7d5e5e05005ca63830e904a881a18228e42075fdd6fdc3` |
| `v25/harness/network_guard.py` | 5423 | `411bf085bd652fe6baf2aa12be60d2be510a876153858651af0ddde4d13800ff` |
| `v25/tests/test_b1_contracts.py` | 4986 | `e56718b78c0586d83fa6e5dadc4c87dc4d95987a60148ad50fa19bfd1a3148f4` |

## 7. 后续前置条件与失败/限制

以下仅核到公开checkpoint及路径可用性，不继续准备完整性审计，不放行后续阶段。后续按原合同/checkpoint/私有manifest机械展开全部Done when、UNBOUND与原→新SHA，当前应使用新正式pair，不恢复旧准备会话；旧checkpoint中的“继续原pair”不覆盖本次recovery计划。

| 后续准备manifest路径 | 当前状态 |
|---|---|
| `prompt-exports/v25-m1-b2-source-draft-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-b3-source-draft-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-c1-pure-source-draft-20261111-01/EXACTMANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-c2-contract-preparation-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-c3-scheduler-preparation-20261111-01/MANIFEST-FINAL.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-c4-contract-preparation-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-c5-contract-preparation-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |
| `prompt-exports/v25-m1-g-atomic-runner-preparation-20261111-01/MANIFEST.json` | 存在；正式 payload/exact-set/metadata/rebase 核验留到对应阶段 |

B2/B3/C1及C2–C5/G的正式实现、API类型/编译、六语言/真实launcher、deadline/helper终止、共享spine、scheduler、owner/ticket/IPC/compat/capabilities、14/19/当次34均未验收。工具链在磁盘存在、准备包存在、历史A1–A4 PASS不能替代这些结果。后续需要的C1资源/路线与archive完整流、restore epoch等留对应阶段绑定，不因R0收束删除义务。

本轮准确保留的失败与限制：

- upstream查询exit128及stderr见§1：符合无upstream事实，**不阻断R1**；Git路由留整M1技术/文档完成后处理。
- 历史controller实际exit1及准确错误见§4；原raw不改。它是R1待修入口，R0未重跑，也不能宣称已修。
- `functions.exec`尝试批量调用未暴露的RepoPrompt读取方法，编排错误准确为 `TypeError: tools.mcp__RepoPromptCE__read_file is not a function`；无文件写入。后续用直接RepoPrompt读与stdlib物理读取取必要事实。它不阻断R1。
- 写报告时曾调用未暴露的编辑方法，编排错误准确为 `TypeError: tools.apply_patch is not a function`，尚无写入；随后仅用原子 O_EXCL 创建指定报告，不覆盖既存文件。其后首次shell参数编排又报 `TypeError: s.replace is not a function`，未调用shell、无写入；已纠正。此工具缺口不阻断R1。
- 早期过大的Git/index显示、私有catalog显示及一份身份摘要被工具截断（`Warning: truncated output`）；JSON消费两次报 `SyntaxError: Unexpected token 'W', "Warning: t"... is not valid JSON`。这些是辅助输出/消费失败，不是业务测试失败；底层只读Python命令exit0。已改用小摘要完成Git/source/R1材料取证；不从被截断数据授完整archive/preparation PASS。
- 旧external device不匹配是静态充分反证，未执行capture，保持UNBOUND；**不阻断R1 pure controls，阻断原snapshot/后续完整验收**。没有把它伪装为恢复后的历史identity相等。
- 没有新PID/PGID/进程清理或当前PG全局survey结果；本轮未启动业务/PG，不能据此为旧运行回填cleanup。没有新provider/network能力实测。

结论：可把本文及计划SHA交给下一R1，仅实施上述三处有界写面与pure controls。后续device接合、R2–R5及M1正式验收继续OPEN。本文是唯一动态产物，不构成阶段commit或milestone完成。
