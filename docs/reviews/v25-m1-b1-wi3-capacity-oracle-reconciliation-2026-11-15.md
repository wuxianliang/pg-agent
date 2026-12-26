# B1 WI3 容量计费 Oracle 裁决与对账 — 2026-11-15

**Oracle reconciliation**：第一轮 group `445830C9-02A3-4396-9B62-588D0B523CCD` 2/2 completed（Claude Opus `new-chat-973B96`、Kimi `new-chat-oracle-2-BCF5EB`）。两路在 `.claim` 修复路径上分歧；同一 group 续问后 Claude lane 因 `content_filter` 失败、Kimi lane completed。Claude 的第一轮立场（选 a）已完整保留，Kimi 续问转为有条件选 a。故本记录以两路第一轮立场加 Kimi 联合裁决为完整对账输入，不把失败 lane 当作新主张。

本记录只裁决 r11 `BLOCKED_NOT_ACCEPTED_R` 的容量计费缺口；不修改源码、不发行生产包、不启动 FULL1/FULL2、不新增生产机会。用户已授权继续推进到 B1 通过；本裁决在授权范围内前向闭合 WI3 静态证据。

## 环境与身份

- worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，候选 aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`。
- 按用户指令，已从 `v25/m0-baseline` 复制并切换至 `v25/m1-b1-closeout-2026-11-15`；原分支 ref 未移动，HEAD/worktree/源码字节不变。两路一致认定 branch 是 execution provenance，不是 source/candidate identity；新增 branch addendum，原计划第 5 行保持字节不变，后续 receipt 的 `provenance.branch` 使用新分支并保留原 HEAD/source pins。
- r11 原件、`BLOCKED-STAGE-SEAL.json`、`BLOCKER-FACTS.json`、`MEASUREMENT-RESULT.json`、`CAPACITY.json`、`MEASUREMENT-RECIPE-v2.json`、`MEASURE-CAPACITY.py` 全部保持原字节；新值只进入新 revision 文件。

## 输入证据

- `R/BLOCKER-CLAIM-ACCOUNTING.md` 13564B / `695f1586d9aa1460674e08d5afca34ce7e070182b98dfa66f2cd04339761369c`。
- `R/BLOCKER-FACTS.json` 23885B / `933fada773d660a8703b51f946812df87337d595b817802debed2ce9b41bd0cc`。
- `R/BLOCKED-STAGE-SEAL.json` 1912B / `4fb4869b025cdc71fc1a9e67f5be9fbf59e6b619e6724392ed9e8ddd2d4e8e08`（r10 的 stage seal；r11 新 seal 见 `BLOCKED-STAGE-SEAL.json` 自身）。
- `docs/plans/v25-m1-b1-wi3-production-evidence-closeout-plan-2026-11-15.md` W01–W09。

其中 R=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r11-wi3-final-01/`。

## 实质主张清单与处置

| ID | 来源 | 主张与核对 | disposition |
|---|---|---|---|
| C01 | 两路 | `PRODUCTION-OBSERVER.py:32,36` 对四个 phase 写非空 compact JSON `.claim`（30 位时钟值精确 48B）；`BUILD-MEASUREMENT-RECIPE.py:21` 与 `MEASURE-CAPACITY.py:49` 误按 0B 空文件计。root 已读源码确认 | accepted |
| C02 | 两路 | 单 lane 生命周期峰只走 normal 或 refusal 一条分支，每 lane 只加两份 96B；不得把四份 192B 或两 lane 总量塞进单 lane 峰 | accepted |
| C03 | 两路 | 原 `raw C=raw D`（full1 2309124096、full2 2310139904），旧 D 内没有可归因于 claim 的余量；原 B/A/D/C 字段必须保留，不得把 +96B 写回 D 或伪作实测 | accepted |
| C04 | L1 第一轮 | 选 (a)：零追加分配，每 lane 在 `max(B,A,D)` 之后加 16384B 前向 allocated reserve；不新增计量 | accepted，附适用域条件 |
| C05 | L2 第一轮 | 选 (b)：必须一次 10 目标补充计量，实测 claim 的 allocated/free 与 `AUDIT-DISPATCH` fixture；理由是 5×4096B 不是严格上界、raw C=raw D | rejected 作为强制路径；其“原 D 未观测 claim”事实 accepted，作为 C03 |
| C06 | L2 续问 | W01 明文允许“具名经验拓扑 + 来源明确的二次幂向上工程余量”，故 (a) 可有条件成立；(b) 不是唯一合规路径 | accepted |
| C07 | L2 续问 | 16384B = 2 文件×4096B×2；加在 max 之后；只适用于固定两 lane、四份既有 claim、单分支最多两份、无重试/轮转/新 inode、每份 ≤48B、同设备 APFS、O_EXCL/fsync、原目录项/inode 已存在 | accepted，作为 C04 的适用域 |
| C08 | 两路 | 5 个 4096B 小 JSON 只是经验参考，不是严格上界；16384B 不是数学保证，超额必须拒绝/UNKNOWN | accepted |
| C09 | 两路 | 原 `MEASUREMENT-RESULT`/recipe/CAPACITY 及 raw 字段不改；新值进入前向文件并标明 raw/forward | accepted |
| C10 | 两路 | `AUDIT-DISPATCH.json` 是 postterminal 才创建的独立物理实体，不在 launch baseline；NORMAL 2GiB 只覆盖其成员序列化副本，不覆盖 lane 上文件本体 | accepted |
| C11 | L1/L2 | `AUDIT-DISPATCH` 逻辑行 131072B；不得只收三个新字段的文本差；Fpost 只能把“未物化但已预留”转为“已物化已核验”，不能追溯改成 baseline | accepted |
| C12 | L2 续问 | 131072B logical cap 不自动证明 allocated/free 上界；若把它当总 reserve 必须证明来源，否则另列 allocated/free 二次幂 reserve 或补测 | accepted；本裁决采用 2× cap = 262144B 的独立 allocated/free reserve，不补测 |
| C13 | 两路 | `AUDIT-DISPATCH` writer/path/完整 schema/serializer/cap/生命周期/consumer binding 必须在 launch 前冻结；O_EXCL、no-follow、0600、fsync；超 131072B 拒绝不截断 | accepted |
| C14 | 两路 | native source 已有字节归 F；128MiB snapshot 副本独立计 R；8MiB line cap 只是读取限制，不是 source 增长预算 | accepted |
| C15 | 两路 | source 外部追加归 F/abort guard 域，不进 R；不得把只读输入算成 lane 输出 | accepted |
| C16 | L2 续问 | 采用 `G_source=0` 零增长模式：launch 固定 source identity+size，任何 append/truncate/identity 替换/越界读取拒绝或 UNKNOWN；不需要新增计量 | accepted |
| C17 | 两路 | branch 名不进入 source/candidate identity；新增 branch addendum，保留旧/新分支、同 HEAD、原 ref 未移动、源码 pins 不变 | accepted |
| C18 | 两路 | 本裁决不授权 FULL1/FULL2；最终静态接受后才另过 fresh F−R 和原生产门 | accepted |

## 采用的前向算术

保留原 `raw_B_normal`、`raw_B_refusal`、`raw_A`、`raw_D`、`raw_C`。前向只新增逻辑/预算字段：

```text
B_fwd(l) = B_normal_raw(l) + 96 + 131072
A_fwd(l) = A_raw(l) + 16384 + 262144
D_fwd(l) = D_raw(l) + 16384 + 262144
C_fwd(l) = max(B_fwd(l), A_fwd(l), D_fwd(l))
R_candidate(l) = C_fwd(l) + 168787968
```

- `96` = 每 lane 单分支两份 claim 的逻辑形状（`18+len(str(monotonic_ns))`，30 位值下 48B×2）。
- `16384` = claim allocated/free 前向 reserve（2 文件×4096B×2）。
- `131072` = `AUDIT-DISPATCH.json` 逻辑 cap。
- `262144` = `AUDIT-DISPATCH` allocated/free 前向 reserve（2× cap），覆盖块取整、元数据、CoW；不是数学上界。
- `168787968` 沿原 payload 经验扣项及原 writer/publish/device 适用域，不因本裁决改变。
- `D_fwd` 是预算合成值，不是新 free 观察；原 D 不改写。

| lane | raw B normal | B normal +96 | raw A | raw D = raw C | B_fwd | A_fwd | D_fwd | C_fwd | R_candidate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full1 | 2300593429 | 2300593525 | 2307383296 | 2309124096 | 2300724597 | 2307661824 | 2309402624 | **2309402624** | **2478190592** |
| full2 | 2300593429 | 2300593525 | 2309021696 | 2310139904 | 2300724597 | 2309300224 | 2310418432 | **2310418432** | **2479206400** |

拒绝的算术：

- 不得只用 `raw C + 96` 修复；逻辑轴与分配轴不同。
- 不得把 `raw C − B` 或 `raw C − A` 当作 claim 的 free 余量；raw C=raw D，旧余量不是新对象的预算。
- 不得把 5×4096B 或 16384B 说成未来严格上界。
- 不得把 `AUDIT-DISPATCH` 131072B 逻辑行与 NORMAL 成员副本重复收费；也不得只收文本字段差。
- 不得把 262144B reserve 当作实测 allocated/free。

## `AUDIT-DISPATCH` 冻结合同

launch 前必须冻结并由独立审查者核验：

1. **writer**：复用 `STATIC-IO.write` 语义：sorted compact JSON、UTF-8、`ensure_ascii=False`、末尾 LF、`O_EXCL|O_NOFOLLOW`、0600、fsync。
2. **路径**：lane 内 `AUDIT-DISPATCH.json`；父目录已存在且 0700；不得新建额外目录或替换 inode。
3. **完整 schema**：lane/attempt 标识；`carrier_command`、`foreground_capture_inputs`、`foreground_native_execution` 三个引用各为 `path/size/sha256/mode` pin；拒绝未知字段、自由文本、无界列表。完整序列化上限 131072B，超限拒绝不截断。
4. **生命周期**：postterminal 由 root 发行；F_launch 时不存在；preaudit 的 `Fpost` 可见并核验；只在 lane R 收一次；NORMAL membership 只含 pin 副本，不另收文件本体。
5. **consumer binding**：postrun argv、wrapper、`POSTRUN-ADMISSION.json`、`POSTRUN-ACTUAL.json` 的 writer/path/cap 必须与本合同同版本；r11 postrun-space writer/path 在最终包中冻结。
6. **Fpost 表**：逐对象列 `创建时刻 / 相对 F_launch / 相对 Fpost / launch gate 是否收费 / post gate 是否扣除`；同一对象不得在两个 gate 都排除或重复扣除。

## source 零增长 guard

- `G_source=0`；launch 固定原 source 的 identity（dev/inode）与 size。
- observer/capture 只按固定 `offset+length` 或等价 size pin 有界读取。
- 任何 append、truncate、identity 替换、size 缩小/增长、越界读取 → 具名拒绝或 UNKNOWN，不得静默截断/忽略。
- 128MiB snapshot 行保持独立；8MiB line cap 保持读取限制语义；原 8GiB run、6GiB scratch、5.5GiB abort gates 不变。
- F 不等式仍为 `F_launch − R_unmaterialized ≥ 13958643712`；`G_source=0` 不产生额外 R 项。

## 接受条件

R_candidate 只有在以下全部成立后才可转为接受 R：

1. 新建前向容量文件，逐项引用 raw 值、reserve 推导、适用域和 source pins；r11 `CAPACITY.json`/recipe/`MEASURE-CAPACITY.py`/result 字节不变。
2. 新增 writer→row 完整性控制：writer 写非空 payload 时 recipe 行 charge 必须 >0，不依赖扩展名；负控把 `.claim` 改回 0B 必须以目标 reason 拒绝。
3. `AUDIT-DISPATCH` writer/schema/路径/131072B cap/262144B reserve 冻结；真实 serializer 投影证明完整序列化 ≤131072B；无新目录/inode；xattr 若出现须另计或拒绝。
4. source 零增长 guard 进入最终 consumer 字节并有正负控制；缺失即不接受。
5. 最终 generator/consumer 使用同一版 C_fwd/R_candidate；独立审查者复算上表；root 静态接受。
6. 最终 W06 字节封存后，凡 pin 变化的控制重跑；旧控制保留为历史，不冒充最终字节。

## 不需要新增计量

本裁决明确不执行 10 目标补充计量，不重跑 `MEASURE-CAPACITY.py`，不重新分配，不重复计 FULL1/FULL2 存量。Kimi lane 的补充计量立场记录为更严格 dissent：

> 原 D 未直接观察非空 claim，五个 4096B 观察不是严格上界；只有补测 claim 与 `AUDIT-DISPATCH` 才能直接确定 allocated/free。

root 采用 W01 允许的具名经验拓扑 + 二次幂工程余量路径，不声称该 dissent 已被证据推翻；若后续静态审查认为 16384B/262144B 适用域不成立，停在 BLOCKED，另行具名裁决，不自动补测。

## 下一步

1. 新建 `r12-wi3-capacity-forward-01`，保留 r11 全部原字节。
2. 实现前向容量文件、writer→row 控制、`AUDIT-DISPATCH` 冻结合同和 source 零增长 guard。
3. 完成 W06 最终字节与针对性控制，交独立审查者和 root 静态接受。
4. 只有 W01/W06 接受后，才可进入 FULL1 replacement 的 fresh F−R 和生产门；FULL2 仍须等 FULL1 完整接受。

**当前状态：BLOCKED_NOT_ACCEPTED_R；B1 UNVERIFIED；M1 INCOMPLETE；FULL1/FULL2 未启动。**
