# B1 C01 S2 空间回收结果（2026-11-14）

**状态：`PACKED_VERIFIED_EXPANDED_REMOVED`。仅 pack `v25-m1-recovery-r5-preparation-20261112-01`；新代次 `g0001` 完整校验后回收展开副本。未处理其他目录，未改 pack 工具、source 或 Git。**

## 1. 候选与活依赖核验

| 项目 | 实际值 |
|---|---|
| 候选顶层名 | `v25-m1-recovery-r5-preparation-20261112-01` |
| pack 前分配量 | `du -sk` 观测 `2,544,080 KiB`；tool `source_allocated_bytes` `2,606,231,552 B` ≈ `2.4272 GiB` |
| 逻辑字节 | `2,537,950,828 B`（tool receipt） |
| 条目 | `31,407`（`27,918` files / `3,489` dirs / `0` symlinks） |
| mtime / inode | `2026-11-12T21:52:03+08:00` / `218997777` |
| 旧 archive | 无 |
| 新代次 | `g0001`（本包） |

活依赖核验（精确名，不扩大历史搜索）：

- approved external declaration `DRAFT-EXTERNAL-CURRENT-EPOCH-DECLARATION.json`：`0` 命中。
- catalog schema `ENVIRONMENT-DEVICE-TRANSITION-01.json`：`0` 命中。
- `v25/gate/b1_input_catalog.json`：`0` 命中。
- 新 campaign `v25-m1-b1-3gib-c01-20261114-01`（含 `source-qualification`、`dp2-v6`）：`0` 命中。
- `v25/`：`0` 命中；WP1 旧/新生成工具（含 `FINAL-PACKAGE-GENERATOR-v5.py.original`、`PREPARE-v4.py.in`）：`0` 命中。
- 当前 full-entry 树（`v25-m1-recovery-full-entry-20261112-01`）与 external amendment 目录：`0` 命中。
- `docs/` 仅计划与 space-input 历史授权文本提及，不是活输入。

候选内 owner 工件均为历史终端，不是活 owner/writer：

- `ROOT-OWNER-LAUNCH.json`：`state = HOLD / STOPPED`、`release_exists = false`。
- `first-full-01/owner/launcher-failure.json`：`actual_exit = 1`；`command-result.json`：`exit = 1`。
- `first-full-01/owner/registered-process-terminal.json`：`guardian_reaped = true`，已观测 group `state=true` 为 `0`。
- 无 lock/writer/pid/intent/socket 活标记；无 symlink、无 special file；未使用 `ps`/PG/probe。

## 2. pack 执行

实际 argv：

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python
-B
prompt-exports-archives/manage_archives.py
pack
v25-m1-recovery-r5-preparation-20261112-01
```

| 项目 | 实际值 |
|---|---|
| producer exit | `0`（见下注） |
| elapsed | `26.063 s` |
| stdout | `S2-r5-preparation-01.stdout.jsonl`，335 B，SHA256 `022eac88030387ce5c19ef456d397e4c4372d617cf9db4954b1cce76ac783025` |
| stderr | `S2-r5-preparation-01.stderr`，0 B，SHA256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| stdout 末行 | `archived_removed`，`free_bytes = 21,871,345,664` |

exit 注：`subprocess.run` 已返回 `0`；本地收据写入器在返回后因字段名 `KeyError` 中止，原始 returncode 未持久化。该错误发生在 producer 完成之后，没有影响 pack；零 stderr、`archived_removed` 输出及 tool receipt 的 `expanded_source_removed=true` 共同佐证 producer 正常完成。此写入器错误如实保留，不追认为 producer 失败。

## 3. 新代次与完整校验

| 文件 | size | SHA256 |
|---|---:|---|
| `v25-m1-recovery-r5-preparation-20261112-01.g0001.tar.zst` | 401,618,711 | `758666465ae3d57e6bc45d37a29f4485d063f5adfc837c3e5e1a5d9ca5ba4482` |
| `...g0001.manifest.jsonl` | 13,343,810 | `82aa60d597bfface58f38619d904e120c825ff1601e3f8d64d54628ef6b9980a` |
| `...g0001.receipt.json` | 942 | `22dec2f7c8dbb406c8c03af782c96996cfda0e80f97287b099ff95fb51888ab5` |
| `...g0001.verified.json` | 839 | `933bcc60e9bc5f31600097f299e4e79ce32b726773d2e25fb00786c5dd140c24` |

- manifest 逐行计数 = `31,407` entries / `27,918` files / `3,489` dirs / `0` symlinks，与 receipt 完全一致。
- archive SHA 与 manifest SHA 均与 receipt 一致。
- tool receipt 明确：`archive_verified_all_bytes=true`、`source_stable_before_removal=true`、`expanded_source_removed=true`。
- 展开源已不存在；无 `g0002`；无旧 archive 可删。回收由原 `manage_archives.py` 在完整校验后执行，未手写 `rm`。

## 4. 磁盘实测与归因

| 时点 / 口径 | 可用 |
|---|---|
| 任务前直接观测（15:12:44，S2 前） | `18,689,220 KiB` ≈ `17.82 GiB` |
| pack 前直接样本 | **丢失**（本地写入器 `KeyError`，未持久化） |
| pack 前由 tool 账目推导 | `19,666,732,823 B` ≈ `18.316 GiB`（`free_after - (source_allocated - archive_size)`） |
| tool receipt `free_bytes_after`（15:19:04） | `21,871,345,664 B` ≈ `20.369 GiB` |
| 交付前 fresh 复核（15:20:38） | `21,847,838,720 B` ≈ `20.347 GiB` |

**S2 净回收（只按 tool 实测账目）= `source_allocated_bytes - archive_size` = `2,606,231,552 - 401,618,711 = 2,204,612,841 B` ≈ `2.053 GiB`。** 该净额只归因 S2 pack；任务前 `17.82 GiB → 20.35 GiB` 的总回升还包含非 C01 的并发活动，不全部归因本包。pack 前直接样本的丢失已在私有收据中具名记录，不用推导值冒充直接观测。未设置 15.6/21.5/23 等新准入门。

## 5. 私有收据与边界

- `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/space-reclamation/S2-r5-preparation-01.PACKED.json`
  - 目录 `0700`、文件 `0600`、`O_EXCL`
  - size `6231`，SHA256 `ba88ea07e2c684962675a5fd1a7b320dbf12ae6ee0a47b643ad6888e48547a65`
- 原 p0 收据 `NOT_PACKED_LIVE_DEPENDENCY-01.json` 保留未改。
- 未 pack 其他项；未改工具；未手写 `rm`；未删旧 archive；未移动 11-14 证据；未使用 PG/ps/probe；未测试/生产；未 Git 写；未改 source；WP1a/WP1b 区域未触碰。

**本结果是现有计划的可逆归档风险处置，不是生产通过；达到空间公式不代表生产准入。**
