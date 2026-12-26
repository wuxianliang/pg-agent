# B1 3 GiB 收尾执行 — 空间输入取证（只读）

**状态**：`READ_ONLY_SPACE_INPUT / NO_DELETE / NO_MOVE / NO_ARCHIVE / NO_PRODUCTION`。本轮只新增本文件；未删除、移动、打包、解包任何目录；未运行 tests/PG/ps/probe，未改源码、冻结文档或既有 receipt。

- worktree：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
- HEAD：`324ca7396b7f72ce5de8555766162bed618a630f`（branch `v25/m0-baseline`）
- 测量时刻：2026-11-14 14:29 CST。`df` 会随系统进程波动；下列数值均为当刻 `df -k` / `du -sk` 的 **allocated** 量。

## 0. 结论（供 Oracle 先读）

1. **当前 free = 12,684,236 KiB = 12,988,657,664 B = 12.0966 GiB。** 硬编码 start gate 为 13 GiB = 13,958,643,712 B，**缺口 969,986,048 B（0.9033 GiB）**。3 GiB 修约只改 RSS，磁盘预算不变。
2. **唯一“内容已完整封存、无需新归档写”的可回收项**：17 个已归档后又被 restore 到 `prompt-exports/` 的展开副本，**du = 5,755,040 KiB = 5.4884 GiB**。其中 15 个与封存包 exact-set + 逐文件 SHA256 **全等**（10,283 文件，du 3,232,164 KiB = 3.0827 GiB）；`a2`/`a3` 是封存包的严格子集（现 23,696 个文件全部 SHA 匹配，manifest 中 5,871 个条目（5,044 个文件）不在展开树，额外文件 0）。当前 lane spec 仍引用的 4 组活路径合计 du 441,520 KiB（0.4211 GiB）；保留它们、删其余内容可回收 **5,313,520 KiB = 5.0674 GiB**（见 §2B）。
3. 整目录回收这 17 项后 free = **17.585 GiB**（需 rebind `a3` 的 cargo-home）；保留 4 组活路径的推荐方案 free = **17.164 GiB**。prefix 的 reserve 工作底（13 + 观测峰值 2.505 = 15.506 GiB）可通过，余 **+2.079 / +1.659 GiB**；FULL1 的 reserve 工作底（13 + 观测峰值 8.497 = 21.497 GiB）仍**缺 3.911 / 4.333 GiB**；FULL2 还要再加 FULL1 的保留量。
4. **因此不存在只靠“删除工作区内冗余副本/可再生 cache”就能满足 FULL 的纯无损方案。** 要进 FULL，只能按既有归档政策 `pack` 指定旧批次（内容保留，但展开路径消失、inode/ctime 变、archive 增新代次），预计净回收约 6.8–7.3 GiB，free 到 24.0–24.9 GiB（取决于是否保留活路径）；两 FULL 还需 lane 间再 pack 或前置 pack 到 ≥25.8 GiB。
5. `prompt-exports-archives/`（du 8,765,616 KiB，299 个包）是 mandatory retention，**不是缓存，不得删除**；当前 B1 证据（11-14 批合计 3,520,376 KiB）也不得删。若 Oracle 不授权 pack 旧批次，则真实状态是空间不足，不得盲删。

## 1. 门槛与实测

| 项 | 值 | 依据 |
|---|---:|---|
| start gate | 13,958,643,712 B（13 GiB） | `v25/harness/m1_b1_outer.py:632-634`，`:750` |
| run free floor | 8,589,934,592 B（8 GiB） | 同上 |
| scratch ceiling / abort | 6,442,450,944 / 5,905,580,032 B | 同上 |
| reserve 不等式 | `F_launch − (C_payload + C_metadata + C_other_new) ≥ 13 GiB` | `docs/reviews/v25-m1-b1-reserve-method-amendment-oracle-reconciliation-2026-11-14.md:66` |
| 当前 free | 12,988,657,664 B | 本刻 `df -k` |
| prefix 观测增长 | 2,690,007,040 B（2.5053 GiB） | `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/lanes-v05/prefix/run-01/guardian/heartbeats/*.json`：首个 free 15,807,721,472 → min 13,117,714,432 |
| prefix max scratch | 2,773,151,744 B（2.5827 GiB） | 同上 |
| FULL 观测增长 | 9,123,278,848 B（8.4967 GiB） | `prompt-exports/v25-m1-recovery-r5-current-entry-preparation-20261113-01/first-full-01/guardian/heartbeats/*.json`：首个 free 24,842,285,056 → min 15,719,006,208 |
| FULL max scratch | 4,529,434,624 B（4.2184 GiB） | 同上 |

- 两次观测都是 2 GiB RSS 合同的旧运行；3 GiB 只改内存，不改变磁盘分配路径，故仍可作为磁盘下界。B1 FULL 的 exact sets（284 commands / 6,634 requests / 6,679 assertions）比该 recovery FULL 更大，**8.497 GiB 是下界，不是保证**。
- 若只看硬 guard（launch ≥13 GiB，run ≥8 GiB），要避免 FULL 撞 8 GiB floor，launch 至少需 `8 + 8.497 = 16.497 GiB`；若执行已接受的 reserve 不等式，则需 `13 + C`，按观测峰值 C ≥ 8.497 GiB，即 **≥21.497 GiB**。后文以 21.497 GiB 作为 FULL 规划底。

## 2. 分类清单

### A. Mandatory retention（不得删/不得 pack）

- `prompt-exports-archives/`：**8,765,616 KiB（8.3595 GiB）**，299 个 `.tar.zst`（297 个条目，2 个 `g0002` 代次）。政策明定“归档根不是可删除的临时缓存”；本次不删任何 `.tar.zst`、manifest、receipt、`.restore-*.json`、审计日志。
- 当前 2026-11-14 B1 证据，合计 **3,520,376 KiB（3.3573 GiB）**：
  - `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01/` 2,983,868 KiB（含 `lanes-v05/prefix/run-01` 唯一 P 失败、DP2 v5 包）
  - `.../v25-m1-b1-w1r-20261114-01/` 364,012 KiB
  - `.../v25-m1-b1-dp3-prefix-runtime-20261114-01/` 136,476 KiB
  - `.../v25-m1-b1-original-prefix-independent-20261114-bf4lrecd/` 32,628 KiB
  - `.../v25-m1-b1-reader-independent-20261114-ub4vtkp0/` 1,728 KiB
  - `.../v25-m1-b1-original-full-independent-20261114-u692p21x/` 1,360 KiB
  - 其余 `consume-static-schedule` / `reserve-independent` / `full-mapping-stage-a-stop` / `prefix-failure-root-acceptance` 合计 304 KiB
- `prompt-exports/intermediate-archives-20261113-01/` 560,240 KiB：本身就是已封存 tar + manifest + receipt，不是展开缓存。

### B. 已归档的展开副本（唯一纯无损可回收项）

全部 17 项在 `prompt-exports-archives/` 均已有完整代次；删除展开树不丢失任何未封存字节。15 项 exact-set 相等且逐文件 SHA256 全等（10,283 文件）；`a2`/`a3` 为严格子集，现有文件 SHA256 全对，无额外文件；`a4-install` 的 1 个符号链接 target 也与 manifest 一致。17 项内 **无硬链接**（nlink>1 计数为 0），删除的 du 即实际释放量。归档根的既有 `archive-audit-final.json`（87,527 B，`PASS_ALL_PROMPT_EXPORTS_ARCHIVED_VERIFIED_AND_EXPANDED_SOURCES_REMOVED`）仍有效，本条另做逐文件 SHA 复核。

| 展开路径（`prompt-exports/` 下） | du KiB | GiB | 与封存包关系 |
|---|---:|---:|---|
| `v25-m1-p0-repair-20261109-final` | 2,752,880 | 2.6253 | exact + SHA 全等 |
| `v25-m1-a3-coordinator-20261110-01` | 2,004,504 | 1.9119 | 子集（12,792/15,333 文件，全 SHA 匹配） |
| `v25-m1-a2-20261109-01` | 518,372 | 0.4944 | 子集（10,904/13,407 文件，全 SHA 匹配） |
| `v25-m1-e05-resume-coordinator-20261110-02` | 233,400 | 0.2226 | exact + SHA 全等 |
| `v25-m1-b1-leaf-oracles-20261110-01` | 90,088 | 0.0859 | exact + SHA 全等 |
| `v25-m1-b1-source-draft-20261110-03` | 39,584 | 0.0378 | exact + SHA 全等 |
| `v25-m1-b1-source-draft-20261110-02` | 28,564 | 0.0272 | exact + SHA 全等 |
| `v25-m1-b1-source-draft-20261110-01` | 24,592 | 0.0235 | exact + SHA 全等 |
| `v25-m1-b3-prep-20261110-01` | 22,392 | 0.0214 | exact + SHA 全等 |
| `v25-m1-a4-install-source-count-repair-20261111-01` | 18,904 | 0.0180 | exact + SHA 全等（g0002 最新代） |
| `v25-m1-b1-caller-profiles-20261110-01` | 6,536 | 0.0062 | exact + SHA 全等 |
| `v25-m1-b1-prep-20261110-01` | 4,928 | 0.0047 | exact + SHA 全等 |
| `v25-m1-c1-offline-resource-prep-20261110-01` | 4,416 | 0.0042 | exact + SHA 全等 |
| `v25-m1-c1-deadline-options-20261110-01` | 3,112 | 0.0030 | exact + SHA 全等 |
| `v25-m1-b1-a4-rebase-prep-20261110-01` | 2,408 | 0.0023 | exact + SHA 全等 |
| `v25-m1-b2-prep-20261110-01` | 232 | 0.0002 | exact + SHA 全等 |
| `v25-m0-w8-preflight-20261107-06` | 128 | 0.0001 | exact + SHA 全等 |
| **合计 17 项** | **5,755,040** | **5.4884** | 15 exact + 2 子集 |
| 其中 15 项 exact 小计 | 3,232,164 | 3.0827 | — |

**执行前必须处理的两个引用/成本问题**：

1. **活路径核验（对当前 stale 9691 包逐文件 grep）**：`a3` 只有子路径 `independent-01/batch/cargo-home`（305,312 KiB）被引用，出现在 `full2/LITERAL-SPEC.json`、`full2/` 与 `prefix/COMPLETE-STATIC-VECTORS.json`、`prefix/preflight-01/PREPARED-CACHE-BEFORE.json`、`prefix/preflight-01/ARGV-SCANNER-PREFLIGHT.json`；`caller-profiles` 的 `OBSERVATION-INDEX.json`（整目录 du 6,536 KiB）、`leaf-oracles` 的 `ORIGINAL-EXPECTED.jsonl`（整目录 du 90,088 KiB）、`source-draft-20261110-03` 的 4 个文件（`AUTHORITATIVE-INCREMENT-03-final.json`、`cases/page-bases.json`、`cases/page-leaf-mutations.json`、`matrix/obligations-607-authoritative.json`，整目录 du 39,584 KiB）出现在 prefix/full1/full2 的 `INDEPENDENT-ACCEPTANCE-INPUTS.json`。w8/a2/a4-rebase/prep/source-draft-01/02/p0 只出现在 `prefix/preflight-01/INPUTS-BEFORE.json` 这一历史快照，不是活输入。四组保留合计 du **441,520 KiB**；保留它们即可避免任何 rebind，其余按 §4 回收。
2. 删除后若要再次读取，`manage_archives.py restore` 需重新占用原分配量并另加 512 MiB 余量（policy §使用前解压）；在 free 紧张时等于把空间问题推迟。故这是“内容无损”，不是“访问零成本”。

### C. 可再生 build/cache（金额小，且大多嵌在未归档证据内）

| 路径 | du KiB | 说明 |
|---|---:|---|
| `v25-m1-b1-driver-parity-compile-only-20261111-01/batch/cargo-home` | 305,312 | 离线 registry cache；与 a4/a2/a3 的副本同形 |
| `v25-m1-a4-full-archive-resume-20261111-04/batch/cargo-home` | 305,312 | 同上 |
| `v25-m1-b2-process-api-probe-20261111-02/cargo-home` | 90,676 | 同上 |
| `v25-m1-b2-process-api-probe-20261111-01/cargo-home` | 37,148 | 同上 |
| `v25-m1-b2-process-api-probe-20261111-02/target` | 31,772 | Rust target；真正的可再生 build 输出 |
| `prompt-exports-archives/__pycache__` + `prompt-exports/*/__pycache__` | 36 | 可忽略 |
| `.venv/`（worktree 根） | 76 | 非批准解释器（批准的是 `/Users/wxl/Projects/pg-agent/.venv`），但仅 76 MiB |

- 去掉 B 中已含的 a2/a3 cargo-home 后，C 的独立增量约 **770,256 KiB（0.7346 GiB，不含 `.venv` 的 76 KiB）**。
- 这些 cache 都位于“未归档证据批次”内部，删子目录会改变该批 exact set、使旧 receipt/manifest 的树形断言失真；在未 pack 该批次前不建议单独删。它们不构成独立的、可观的回收面。

### D. 可依既有政策 pack 的旧批次（内容保留，metadata/路径改变）

以下批次均早于当前 11-14 B1 链，且其结论已被后续 receipt 取代；按 `docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md` 的 `pack` 流程可压缩后删除展开副本。数值为展开 du；净回收取决于实测压缩率（同政策旧包观测为 4.4%–10.7%，即净回收约源量的 89%–96%）。

| 路径 | du KiB | GiB | 选择理由 |
|---|---:|---:|---|
| `v25-m1-b1-validation-preparation-20261113-01` | 2,753,500 | 2.6260 | `finalized/prefix-03` 等旧包，3 GiB 报告明定为历史旧失败，非本轮 |
| `v25-m1-recovery-r5-current744-preparation-20261113-02` | 2,735,180 | 2.6085 | recovery r5 旧准备批，已被 current-entry/11-14 结果取代 |
| `v25-m1-recovery-r5-preparation-20261112-01` | 2,544,080 | 2.4262 | 更早的 r5 准备批，已被 11-13/11-14 receipt 取代 |
| （可选）`v25-m1-a4-full-archive-resume-20261111-04` | 2,492,800 | 2.3773 | A4 后恢复批，结论已入 A4 result |
| （可选）`v25-m1-all284-diagnostic-20261113-01` | 2,211,880 | 2.1094 | 诊断批，已由 11-14 窄调查取代 |

- 前三项合计 **8,032,760 KiB（7.6606 GiB）**；按 89%–96% 净回收估算，free 将从 17.585 GiB 升到约 **24.4–24.9 GiB**。
- **metadata/历史引用影响**：`pack` 生成全新 `<name>.gNNNN` 代次，旧包/旧 receipt 原 bytes 不动，归档根增加压缩包大小；展开目录在完整校验后才删除。之后 `restore` 产生新 inode/ctime、device 可能变化，并按政策写 `<name>.restore-<ns>.json` 记录原/新映射；任何要求“恢复后 inode 等于历史 manifest”的旧断言必须报告存储迁移差异，不得回填旧 manifest 或改写旧 PASS/FAIL。旧文档中指向展开路径的引用在 restore 前不可读（内容仍在包内）。pack 期间不得有 lane/PG 正在监视该目录。

## 3. 空间算术与 prefix + 两 FULL 余量

以 21.497 GiB 为 FULL reserve 工作底、15.506 GiB 为 prefix reserve 工作底：

| 场景 | free（GiB） | vs prefix 15.506 | vs FULL1 21.497 | 备注 |
|---|---:|---:|---:|---|
| 当前 | 12.097 | −3.409 | −9.400 | 连 13 GiB 硬门都差 0.903 |
| 仅删 15 项 exact | 15.179 | −0.326 | −6.318 | 仍不够 prefix reserve（差 350 MB） |
| 整目录删 17 项（需 rebind a3） | 17.585 | **+2.079** | **−3.911** | prefix 可过；FULL1 仍不足 |
| 保留 4 组活路径、删其余（推荐） | 17.164 | **+1.659** | **−4.333** | 零 rebind；prefix 仍可过 |
| 推荐方案 + pack 前三项 | ~24.0–24.5 | +8.5–9.0 | **+2.5–3.0** | FULL1 有余量；FULL2 需 lane 间处理 |
| 整目录删 17 项 + pack 至 ≥25.8 | ≥25.8 | +10.3 | +4.3 | 若 FULL1 整批 4.208 GiB 必须保持展开，则前置到此量 |

- **prefix**：观测峰值 2.505 GiB，reserve 底 15.506 GiB；整目录回收 17.585 GiB（余 2.079），推荐保留活路径方案 17.164 GiB（余 1.659）。考虑 free 波动与 512 MiB restore 余量，建议执行前再测，低于 15.6 GiB 不 launch。
- **FULL1**：观测峰值 8.497 GiB，reserve 底 21.497 GiB；整目录回收后缺 3.911 GiB，推荐方案缺 4.333 GiB。pack 前三项后约 24.0–24.5 GiB，余 2.5–3.0 GiB。
- **FULL2**：FULL1 结束后 scratch 释放，但整批证据 `first-full-01` 为 4,412,692 KiB（4.208 GiB）。若这 4.208 GiB 全部保留，则从 24.0–24.5 起跑 FULL2 只剩 19.8–20.3 GiB，低于 21.497，需在 lane 间 pack FULL1 的非 mandatory 大块（`batch/work` 1.60 GiB、`cargo-home` 0.30 GiB、`detectors` 0.23 GiB、`response-drift` 0.23 GiB、`b1-replay` 0.60 GiB 等），只留 sealed delivery / PG / mandatory proof。若 policy 或 Oracle 将 FULL1 整批解释为必须保持展开，则必须在 FULL1 前把 free 前置到 ≥25.8 GiB，否则两 FULL 在本 FS 上不可能顺序完成。
- FULL1 mandatory 子集的精确字节目前 **UNKNOWN**（现有包未冻结“保留集”清单）；这是 FULL2 余量的唯一未定项，Oracle 应先命名该集合，不能沿用整批 4.208 GiB 或假定为 0。

## 4. 最小可执行无损方案（供 Oracle；本轮未执行）

1. **前置**：确认无 live lane、PG owner 已交还、无 agent 正在写 `prompt-exports/`；记录 `df` 基线。
2. **纯无损回收（推荐、零 rebind）**：再次核 17 项对应 archive 包 SHA/manifest（本轮已核 10,283 + 23,696 文件全等）；保留 §2B 的四组活路径——`a3/independent-01/batch/cargo-home`（305,312 KiB）、`caller-profiles/`（6,536 KiB）、`leaf-oracles/`（90,088 KiB）、`source-draft-20261110-03/`（39,584 KiB），共 441,520 KiB——删除其余全部展开内容（保留 archive 根、`.restore-*.json`、receipt）。预期 **+5,313,520 KiB = +5.0674 GiB → 17.164 GiB**。若 Oracle 选择整目录删除并 rebind `a3`，则回收 5.4884 GiB → 17.585 GiB，但新 9691 包必须显式替换该 cargo-home 路径，不能沿用旧 spec。
3. **若 Oracle 只批 prefix**：到此为止；prefix 前要求 free ≥15.6 GiB 且 ≥13 GiB 硬门。
4. **若批 FULL1**：按 D 表逐批 `pack`（一次一批，先压后验、验后删源），每批后实测 free；达到 **≥23.0 GiB**（21.497 + 1.5 余量）即停。预计 pack 前三项后 24.0–24.5 GiB。
5. **FULL1 后**：先完成独立审计；再把 FULL1 的非 mandatory 大块按同一 policy pack，保留 sealed delivery/PG/mandatory proof；重新实测，未回到 ≥21.5 GiB 不 launch FULL2。
6. **禁止项**：删 `prompt-exports-archives/` 任何包或日志；删 11-14 当前 B1 证据；在 lane 监视期间 pack/restore；用 `rm -rf prompt-exports` 代替逐包验证；以 free 观察替代 reserve 收据。

## 5. 真实不足（若不允许 pack）

- 仅靠工作区内“内容已封存”的 17 项：整目录删除到 **17.585 GiB**（需 rebind `a3`），推荐零 rebind 方案到 **17.164 GiB**。FULL1 reserve 底 21.497 GiB，**真实缺 4.333 GiB**（整目录版缺 3.911）；若只做这 17 项回收，FULL2 在保留 FULL1 整批时 free 只剩 12.956 GiB（整目录 13.377），缺 8.541 GiB（8.120）；即使先 pack D 表前三项，保留整批时仍缺 1.2–1.7 GiB（整目录 0.8–1.3）。
- 工作区内没有其他可观的纯无损项：C 类独立增量仅 0.735 GiB 且嵌在未归档证据内；`.venv` 76 MiB；archive 根 8.36 GiB 是 mandatory retention；当前 B1 证据 3.36 GiB 不可删。
- 因此：**不 pack 旧批次，就不存在满足 FULL 的无损回收路径**。此时应报告真实空间不足并请求扩容/外部卷/授权 pack，而不是删除证据或放宽 13 GiB/8 GiB/6 GiB 门槛。
