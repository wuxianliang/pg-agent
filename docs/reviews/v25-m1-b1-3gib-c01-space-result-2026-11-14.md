# B1 C01 空间回收结果（2026-11-14）

**状态：`NOT_PACKED_LIVE_DEPENDENCY`。未执行 pack；展开副本未删除；无新代次 archive；未改源码、归档或 Git。**

本工作包只处理候选 `prompt-exports/v25-m1-p0-repair-20261109-final`。预检读取实际外部绑定、生成入口和本 campaign 的 qualification 证据后，确认 p0 仍是 **live external binding**：6 个 expanded 文件被 `read_bytes=True` 读取，且 binding 对 p0 的 1445 项展开 exact-set 有硬校验。按用户条件“若不确定即停并给精确引用，不能删”，本包在 pack 前停止。root 已另行确认同一结论；root 将选择 S2 真正无依赖候选，本包不做泛化检索。

## 1. 候选与预检

| 项目 | 实际值 |
|---|---|
| 候选顶层名 | `v25-m1-p0-repair-20261109-final` |
| 展开路径 | `prompt-exports/v25-m1-p0-repair-20261109-final` |
| 观测分配量 | `2,752,880 KiB` = `2,818,949,120 B` ≈ `2.6253 GiB` |
| 逻辑字节（g0001 receipt） | `2,816,785,976 B` |
| 条目 | `1445`（`1101` files / `344` dirs / `0` symlinks） |
| 当前 mtime / inode | `2026-11-09T17:12:16+08:00` / `217811244` |
| 旧代次 | `g0001`（2026-11-11 完成） |
| 新代次 | 无；`g0002.*` 不存在 |

只做文件系统只读检查：候选内未发现 `lock/owner/writer/pid/intent/socket` 标记；未使用 `ps`、PG、GONE 或 signal。未启动任何生产 lane。

## 2. 阻断证据（精确引用）

1. `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/ARCHIVE-LIVE-DEPENDENCY.json`
   - size `1322`，SHA256 `08b3f4454dec109cc1dcbd175b775d340b444f042614c6d317411cea4ef43740`
   - 明确字段：`"live": true`、`"files": 6`、`"historical_snapshots_excluded": true`、`"pack_performed": false`
   - checker：`v25/harness/m1_b1_identity.py:_third_epoch_external lines197-200 actual _binding_observe(read_bytes=True)`
2. `prompt-exports/v25-m1-b1-external-amendment-proposal-20261113-01/DRAFT-EXTERNAL-CURRENT-EPOCH-DECLARATION.json`
   - size `4,670,303`，SHA256 `f64ee7de44a897de7f90c727196706dc56d2d8c107d580e00bbcf7570df86a42`
   - p0 package `records` = `1445`，全部为 expanded 路径；archive 路径 `0`
   - p0 package 没有 `read_paths`，故 `_bound_external_identity` 的默认 readset 为全部文件；6 个 p0 文件同时在 `files` 中按 `read_bytes=True` 读取
3. `v25/harness/m1_b1_identity.py`
   - `:199` `record = _binding_observe(Path(path), row, read_bytes=True)`
   - `:219` 无 `read_paths` 时 readset 默认为全部 file rows
   - `:252` `require(actual == original_by_path.keys(), 'b1_restored_exact_set')`：要求 p0 展开 exact-set
4. `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/templates/PREPARE-v4.py.in:102`
   - `inputs=B1Inputs.capture(external_binding=binding,full_python=closure)`：每个 lane 的 prepare 都会重新捕获并校验该外部绑定
5. `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/source-qualification/inputs-attempt-03/FORMAL-B1INPUTS-CAPTURE.json`
   - size `1,218,626`，SHA256 `66dc52e2592bf61f59d85e75e0dddf7668a2413151e483163c6a736e45bc4147`
   - `status = PASS_FRESH_CANDIDATE_FULL_B1INPUTS_CAPTURE_AND_CHECK`，`external_validated = true`，`same_binding = true`
   - p0 引用 `1457` 处；`files_p0 = 10`
6. `FORMAL-EXTERNAL-IDENTITY.json`（同目录）
   - size `1,093,579`，SHA256 `85ab5f679252935c9a214a92838171286bd176abdb825ba839b652d4a09ca79f`
   - `files = 1456`，`files_p0 = 10`，`restore_mappings = 8`
7. `v25/gate/b1_input_catalog.json`
   - size `87,520`，SHA256 `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47`
   - `required_existing_top_levels` 含 p0；`transitive_restore_readsets` 含 p0
8. WP1b 私有区在本包检查时仍活跃（最后观测 `2026-11-14T15:10:53+08:00`，`dp2-v6/recipes/*` 持续写入）；本包未触碰 `dp2-v6/` 或其依赖。

WP1a 报告的“B1Inputs 不需要该展开目录”没有反映在当前实际冻结的 external declaration / prepare 入口中；本包不以口头豁免推翻实际字节绑定。若未来改绑，必须由相应 owner 生成新的 declaration/capture 并重新核 pins，不能沿用本候选的 pack 许可。

## 3. 执行记录（未运行）

| 项目 | 实际值 |
|---|---|
| pack argv | **NOT_RUN**（未构造、未调用 `manage_archives.py pack`） |
| producer exit | **NOT_RUN** |
| stdout / stderr | 无（未产生 producer 流） |
| 新 archive / manifest / receipt | 无 |
| 展开副本回收 | 否 |
| 手写 `rm` / 改 pack 工具 / 删旧 archive / 移动 11-14 证据 | 均无 |
| 其他目录 pack | 无 |
| PG / ps / GONE / signal | 均未使用 |
| 测试 / 生产 / Git 写 | 均无 |

## 4. 磁盘（只读观测，非本包释放）

| 时点 | 可用 |
|---|---|
| 预检开始 | `12,365,896 KiB` ≈ `11.79 GiB` |
| 2026-11-14T15:12:03+08:00（预检结束） | `18,749,176 KiB` ≈ `17.88 GiB` |
| 观测差值 | `+6,383,280 KiB`（约 +6.09 GiB） |

该差值**不可归因于 C01**：本包未运行 pack，未删除任何展开副本或归档；期间观察到其他并发活动。**当前实际 free = `18,749,176 KiB`（约 `17.88 GiB`）**，供 root 决定 S2、full-entry 控制重跑及后续准入。达到任何公式都不代表生产通过。

## 5. 原 archive pins（保持不变）

| 文件 | size | SHA256 |
|---|---:|---|
| `v25-m1-p0-repair-20261109-final.g0001.tar.zst` | 124,167,145 | `120bb7728054d0f909b4ac8ce5e23bdb2254cacc66558ad41faec1f2264fedcf` |
| `...g0001.manifest.jsonl` | 504,607 | `da3a497f8c055b87db2a7baeb4efc2de591c1ab5e6a348ef723175e4cf04b7ff` |
| `...g0001.receipt.json` | 906 | `b04c1494080590718067a4cb8082cfc3bd811c0f645d7343d92ddc75dea1228b` |
| `...g0001.verified.json` | 803 | `2df79344eabde89f93ac35d03e87081bd40b5a286d1266b5d9cd3fd0c58dffd6` |
| `...restore-1794376604611650000.json` | 273,735 | `4000a79c15c27e02b078011a4d97d06f6dd7b97da0b31c456833ca0c0bf802fe` |

新 archive / manifest / receipt：**无**。

## 6. 私有收据

`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/space-reclamation/NOT_PACKED_LIVE_DEPENDENCY-01.json`

- 目录 `0700`、文件 `0600`、`O_EXCL` 创建
- size `7784`，SHA256 `d2a605ece04028ea53a5a5ab26932b27e7535ad1f1411634326cd5584fadd7ac`

**结论：本工作包在 pack 前按条件终止；p0 保留展开；未产生回收、未删除、未改 source/archive/Git。本收据不代表生产通过。**
