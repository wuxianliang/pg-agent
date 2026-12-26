# B1 r17d pgembed 身份裁决与实施记录 — 2026-11-16

**状态：`STATIC_RESOLVED_PENDING_INDEPENDENT_REVIEW_AND_ROOT_ACCEPTANCE`。**
`launch=false`、`FROZEN=false`、`PG=false`、`carrier=false`、`B1 未 release`、`M1 INCOMPLETE`。
**本文件不是接受、不是 launch 授权、不是 B1 完成声明。**

本文件记录 Oracle 裁决、据此实施的两处身份修正、以及六项有界控制的实际结果。它取代
`v25-m1-b1-r17c-blocked-2026-11-16.md` §4 的 A2-H 解除条件（该条件的前提已失效，见 §2），
但不改写该文件的任何字节。

## 1. Oracle 裁决

| 项 | 值 |
|---|---|
| Oracle group | `E6A3B525-32EB-4972-932D-0C1A37B90F82`（mode=`plan`，2/2 lanes completed） |
| Lane 1 | `claude-opus-5-5`（`new-chat-E6CBBF`） |
| Lane 2 | `gpt-6-astra-fast-xhigh`（`new-chat-oracle-2-91C689`） |
| 收敛结论 | 两路独立选择 **C（依赖正确闭包 v2）**，并否决 A / B / D |
| 实质分歧 | `fixture_policy().sources` 的处置：Lane 1 主张返回空并删除比对；Lane 2 主张改为原生二进制身份并保留严格比对 |
| root 取舍 | **采用 Lane 2**。保留 `validate_python` 的严格逐行比对，不删除校验；旧收据因此 fail-closed，新投影必须重新接受 |

Lane 1 的"删除比对"会把一处已接受的强校验换成弱校验，与仓库"不自我接受、不放宽既有 gate"的约定冲突。
Lane 2 的形态只改变 `sources` 的**取值来源**，比对逻辑一行不动。

## 2. 前提变更：A2-H 已不可执行

`r17c-blocked` §4 要求用户把 4 个 WIP 文件 `git stash` 回 `195f2f2`，使 durable 字节回到旧 HEAD。
现状：

| 项 | 实测 |
|---|---|
| pgembed HEAD | `c4ccb13`（"Bundle gnomon and add an opt-in profile that preloads its C module"），非 `195f2f2` |
| `git status -- src/pgembed/` | **空**（`--untracked-files=all`） |
| 4 文件当前字节 | 正是原 `user_files`（WIP）值：10861/`36fd7afd…`、18052/`d7b98105…`、9403/`26d418b0…`、3570/`01637b37…` |
| 结论 | WIP 已被用户提交为 durable 身份；A2-H 除非改写 pgembed 历史（禁止）否则不可执行 |

这正是 `r17c-blocked` §4 末尾预留的另一条分支（"用户先 commit → 完整 r17d revision → qualification 影响评估"）。
因此本次按"新 durable 身份"处置，不执行 stash、不写 pgembed 工作树。

## 3. 根因：B1 从未 import pgembed Python

`grep -rn "import pgembed\|from pgembed" v25/` **零命中**。B1 对 pgembed 的真实依赖只有
`pgembed/src/pgembed/pginstall/bin/{initdb,pg_ctl,postgres,pg_config}` 四个原生二进制。
但有两处硬编码把整个 Python 包拉进 B1 身份：

| 站点 | 原文 | 后果 |
|---|---|---|
| `v25/harness/m1_b1_outer.py:217-218` | `closure_files()` 无条件加入 `EDITABLE/'pgembed'/*.py` 与 `__pycache__/*.pyc` | 闭包 135 行中 23 行与 B1 无关；pgembed 每次提交都使 B1 身份失效 |
| `v25/harness/m1_reference_os.py:39` | `fixture_policy()` 的 `sources=images_identity(pgembed/*.py)` | `validate_python` 对已接受 A4/P0 收据逐行比对，产生 `reference_fixture_source_drift` |

`m1_b1_outer.py:216` 的既有注释自己写明 pginstall 另有独立身份，说明 Python 包本不在设计意图内。

决定性旁证：`postgres_server.cpython-312.pyc` 相对旧闭包漂移（37116→37088），而其源码
`postgres_server.py` 字节与 mtime 记录**完全未变**。pyc 字节不是 `(source bytes, mtime)` 的确定性函数，
把它写进身份既不充分也不必要。

## 4. 已实施的修正（2 文件 / 4 处）

| # | 文件 | 变更 | 语义 |
|---:|---|---|---|
| 1 | `m1_b1_outer.py` | 删除 `closure_files()` 中两行 pgembed glob，保留 `EDITABLE`（仍用于 `sitecustomize` 检查） | 闭包不再 pin 外部 editable Python 树 |
| 2 | `m1_b1_outer.py` | 闭包 schema `v==1` → `v==2` | 旧闭包 fail-closed；`doc['files']==rows` 强制**精确成员集** |
| 3 | `m1_b1_outer.py` | `closure_read` 增加 `external_tree_pin`；`runtime_identity` 增加 `forbidden_module` | 双重 fail-closed：即使有人把 pgembed 行写回闭包，或运行期 import 该包，都会停止 |
| 4 | `m1_reference_os.py` | `fixture_policy()` 的 `sources` 改为 4 个原生二进制身份 | 三元组 `(profile, images, sources)` 形状不变；`validate_python` 未改动 |

未改动：`closure46` 成员数、任何 writer、任何预算常量、`m1_b1_process.py` 的 4 GiB 单点变更、
`m1_b1_identity.py`、lane 生成器、`validate_python` 的比对逻辑。

## 5. 有界控制实测（全部离线）

产物：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-wi3-native-pgembed-01/controls/`
入口：`…/r17d-wi3-native-pgembed-01/RUN-R17D-CONTROLS.py`（exit 0，`PASS_R17D_BOUNDED_CONTROLS`）

| ID | 断言 | 结果 |
|---|---|---|
| C1 依赖边界 | 静态：`v25/**/*.py` 无 `import/from pgembed`，全部 `pgembed` 字面量均属 `pginstall` / `.pth` / editable 布局 / 新增守卫；动态：闭包无 `EDITABLE` 行 | PASS |
| C2 原生等价 | 4 个二进制与 **pgembed 变更前**的 A4 fixture 记录逐字节相同：`initdb` 213712/`bb358842543a…`、`pg_config` 76496/`4c313e4ce634…`、`pg_ctl` 116160/`e5e46d9fe5e8…`、`postgres` 9540768/`72df3f27814e…` | PASS |
| C3 闭包等价 | v1 135 行 → v2 112 行；移除 23（8 `.py` + 15 `.pyc`，全在 `EDITABLE` 下）；**新增 0**；保留 112 行**漂移 0** | PASS |
| C4 身份排演 | 真实生成路径，`python -I -B`、cwd=root；`closure_read`=112 行，`runtime_identity` 通过；注入 `sys.modules['pgembed']` 后精确报 `b1_full_forbidden_module` | PASS |
| C5 容量等价 | 源码 750 文件，`added=0 removed=0 changed=2`（仅上述 2 文件）；新 aggregate `23eab867…`；23 个 writer 全在 7 个 lane 脚本，**不在**这 2 文件内；`prefix 183300096`、`full1 2478190592`、`full2 2479206400`、`delta_R=0`、未启动计量 | PASS |
| C6 参考兼容 | 新 `sources` 对 live 字节稳定；旧 8 行 pgembed `fixture_sources` 已不等于 live 字节 → 旧收据 fail-closed，新投影必须重新接受 | PASS |

`CANDIDATE-SOURCE` 新 aggregate 为 `23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d`
（旧 `8ce4b750…`）。这是 r17d 必须重新绑定到所有下游 pin 的根身份。

## 6. 证据 provenance 的处置

`r16` run-01、r17 controls、rehearsals、qualification-04 均在"临时替换为旧 HEAD 字节"的会话中产生。
本次裁决认为这**不构成**重新资格或重新计量 R 的理由，依据是 C1+C2+C5 的合取：

1. B1 不 import pgembed Python（C1），故其字节对执行无影响；
2. 真正被执行的 4 个原生二进制字节未变（C2）；
3. 已接受证据绑定的 writer / 预算 / 源码主体未变，源码 delta 仅 2 个身份函数（C5）。

若上述任一为假，则必须升级为完整重资格或 BLOCKED。本记录不把该推理用于其它外部依赖。

## 7. 偏差台账效力

| 偏差 | 新状态 | 关闭条件 |
|---|---|---|
| `DEV-R17-O17-SWAP` | `open` → **`static_resolved`** | 剩余：独立审阅 + root 静态接受 + `r17d` PREPARE 成功写出 `FROZEN.json` |
| `DEV-R17-ACCEPT-SCOPE` | `open` → **`static_resolved`** | 同上；三项必审项已并入本文件的审阅清单 |
| `DEV-R17-PREPARE-BUDGET` | 不变 | `preflight-01` 保留；`preflight-02` 需新的、单独绑定的 PREPARE 授权 |

## 8. 剩余门与未授权范围

| # | 动作 | 状态 |
|---:|---|---|
| 1 | 以新 aggregate / 闭包 v2 重渲染 prefix / full1 / full2 三条 lane 的 LITERAL-SPEC、PREPARE、ROOT-OWNED-VALIDATION | 未执行 |
| 2 | 逐字段 diff + 容量重封 + seal / index / stage / final-verify / handoff | 未执行 |
| 3 | 独立补充审阅（清单：closure 每行 == durable 字节；pinned 路径工作树 == 记录的 git commit；生产 lane 不可达 swap/backup helper；闭包无外部 editable 行；`sys.modules` 守卫存在） | 未执行 |
| 4 | root 签署 `R17-DURABLE-ADDENDUM-ACCEPTANCE.json` | 未执行 |
| 5 | `r17d-release-01` delta 渲染 + 逐字段 diff + root 签署 | 未执行 |
| 6 | 唯一一次 prefix PREPARE（应自增为 `preflight-02`） | **未授权** |
| 7 | prefix launch / FULL1 / FULL2 / B1 release receipt | **未授权** |

本记录**不**授权：任何 PREPARE、任何 launch、PG、provider、carrier/launchd、`B1-RELEASE-RECEIPT.json`、
M1 完成、Git 提交/推送、对 `/Users/wxl/Projects/pgembed` 的任何写操作。
