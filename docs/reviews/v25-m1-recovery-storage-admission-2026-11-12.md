# v25 M1 recovery：full 空间准入只读探针（2026-11-12）

状态：**三目录条件性候选；未 pack，未证明实际净回收或 full 已准入。** 未发现目录仍在执行、PG 未交还或当前 catalog 引用的阻断。后续仍必须确认所有使用者退出读取/监视窗口，并实际完成 archive manager 的逐包全流校验；压缩量与最终 free 以当次实测为准。

本次唯一写入为本报告。不修改 source、私有证据、旧 receipt/manifest、Git；不执行 tests、Cargo、PG、provider、pack、restore 或 delete。不读取 R1 的 `test_b1_recovery_controls.py`、`m1_b1_outer.py` 或 `v25-m1-recovery-r1-entry-20261112-01`，不作源码全树 before/after 断言，也不重复 sibling 的 external identity chain 审计。

## 依据与资源缺口

物理根（下文 `ROOT`，所有相对路径均相对此根）：

`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

- standing archive policy：`docs/reviews/v25-prompt-exports-archive-policy-2026-11-11.md`，7161 bytes，SHA256 `6406e1946e09142f7effca838a5a5fcc3a3876a1e442f32e25b5de6858f0f9c6`。
- recovery plan §3.14/§3.15：`docs/plans/v25-m1-completion-recovery-2026-11-12.md`，100229 bytes，SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`。
- 已读现有管理器 `prompt-exports-archives/manage_archives.py` 的 pack/verify 实现，SHA256 `f1cb27403cc01c37a41ee7f62be9d44d5b0ed61fe591892172d3e23008bd91b9`；未执行或 import 管理器。
- 协调者给定 free=11186728960，full start=13958643712（13GiB），narrow=8589934592（8GiB）；full 缺口2771914752 bytes。净回收4GiB后，按该快照为15481696256 bytes。
- 本探针2026-11-12 05:15:25 UTC另测 free=10236260352 bytes，仍介于 narrow 与 full 之间；说明不能沿用旧 free。该快照加4GiB为14531227648，超过 full start 572583936 bytes。实际调度前必须再次测量；运行下限仍8GiB，其他 full 限额不变。

## 最小候选集合

只建议以下三个**完整顶层目录**，不单独删除 target/cache，不带通配符。精确绝对路径为 `ROOT` 拼接下表路径；ROOT 为上文唯一绝对根。三个目录均非 symlink，mode0700，uid501/gid20；候选内部未发现 symlink。

| 精确相对路径 | `du -sk` KiB | 唯一 inode 分配量 bytes | 普通文件 / 目录 |
|---|---:|---:|---:|
| `prompt-exports/v25-m1-b1-pgnum-control-full-20261112-01` | 2662344 | 2726240256 | 25020 / 3669 |
| `prompt-exports/v25-m1-b1-public-reason-full-20261112-01` | 1545124 | 1582206976 | 18325 / 3007 |
| `prompt-exports/v25-m1-b1-mixed-profile-full-20261111-01` | 969112 | 992370688 | 14205 / 3006 |
| 合计 | 5176580 | **5300817920（约4.94GiB）** | 57550 / 9682 |

计量使用只读 `du` 和候选内 `lstat.st_blocks*512`，按 `(st_dev,st_ino)` 去重。逐路径直接相加为5302763520，会重复计算内部 hardlink；不能将其冒充净释放量。三个目录之间无重复分配；每个非目录 inode 的候选内路径数均覆盖 `st_nlink`，**外部 hardlink inode=0**，故当前未发现被外部 hardlink 保留的分配量。APFS共享 extent/快照、文件系统元数据及系统并发空间变化仍不能由 st_blocks 保证。

这是本次有界样本中按目录数量最小的实际建议集，不声称全仓全局字节最优。最大单目录不足4GiB；最大两目录合计4308447232，仅比4GiB多13479936 bytes，不能容纳预期新包与清单。第三目录提供压缩开销余量。此前仅额外测量 driver-parity-full 及相关 launcher 大小，未扩展成全仓扫描。**三个 `-launcher` 兄弟目录全部保留展开，不在 pack argv 中**；其原始终态证据仍可直接阅读。没有纳入当前 active R1 或 external identity sibling 的目录。

### 净回收估计与成功判据

只读核了两个相近旧 full 的现成 receipt（未解压、未核包流，不是新归档审计）：

| 原 receipt（`prompt-exports-archives/` 下） | source_allocated_bytes | archive_size | receipt SHA256 |
|---|---:|---:|---|
| `v25-m1-b1-a4-detector-reason-full-20261112-01.g0001.receipt.json` | 1715830784 | 210267528 | `87ef9f5de785f4d23c4f413d55e18fafcc39f307e9c7006baf3dfd435fccaf0b` |
| `v25-m1-b1-case-ref-assertion-full-20261112-01.g0001.receipt.json` | 2254888960 | 338502497 | `624c021e0c16c0a6089e99d85f3a7251fab48fbdf8bd20a6e61c788210757838` |

两 receipt 均记 `archive_verified_all_bytes=true`、`expanded_source_removed=true`；包/source 比约12.3%和15.0%。按较大约15%推算，三目录净额约4505695232 bytes（4.20GiB），再扣新清单/receipt。此为相似工件估计，**不是压缩率保证**。

可审阅的保守收尾预算：所有新 archive、manifest、verified、receipt 及日志的**实际新增分配合计≤943718400 bytes（900MiB）**时，以当前唯一分配估计净额4357099520 bytes，超过4GiB 62132224 bytes。精确4GiB净额要求新增分配≤1005850624 bytes。管理器不会替本报告执行900MiB净额限制；不得把此估计写成已实现的成功门。

后续每包完成后累计实际新工件分配，并以磁盘 free 复测交叉核对；未达到4GiB净额或 free<13958643712，均不得宣称本项/full admission已满足。其他进程使 free 差额不能单独归因于归档。若超过净额预算，保留已核档案与原失败，不直接删除别的目录或自行扩大名单，应返回协调者更新有界候选。

## 原始终态与 PG handback

下列 JSON 均实际读取原 bytes；所有引用是历史记录，不是本次运行。表内路径前缀 `P/G/U` 分别表示上表 pgnum-control/public-reason/mixed-profile 目录，`L` 是对应保留的 `-launcher` 兄弟。JSON 为格式化多行，表中引用覆盖整个文件，不伪造行号。

| 原始文件 | size bytes | SHA256 | 已核事实 |
|---|---:|---|---|
| `P/COMPLETED.json` | 1134 | `c70357bb040596eb222cbc2aefaefdd5c42bdee1456f433f1fb9dca1148e3b45` | FULL_FAILED；PG_owner RETURNED；266/284 receipts；outer1/worker−15；无第二full |
| `P/PG-OWNER-RETURNED.json` | 262 | `9e293b63bd8e3858a8bf9089e1614643ee96958e90742d6ffb8657872200ea4f` | status RETURNED；fixture未启动；pg_process_rows_after=[]；all_registered_groups_gone=true |
| `P/outer-result.json` | 146546 | `9b97d1ffb1bbafbe11c5eb76df564deb226db6a1145fb6b0369a8498bc4ccced` | resource / b1_guardian_rss_resource；原 worker cleanup PermissionError/非全gone，保留原失败 |
| `P-L/registered-process-terminal.json` | 70185 | `b2229b6317ac739099368aba5b46b57da5dee3036277b42ce57c5cb45fe98f17` | guardian61402已reap/exit1；后续 all_groups_gone=true |
| `G/COMPLETED.json` | 542 | `9246893c4463b43ae889ae486915877d2590a874aed0d1cc340aeb39fbc533dd` | coordinator cancelled；underlying FULL01_FAIL；163 final；sole_PG_owner_released=true |
| `G/PG-OWNER-RETURNED.json` | 1297 | `e2c9d3e681df74d08d5e16a38c445341c77a85c5111a094a4648e4542aa30b24` | state RETURNED；PG_not_started；no_PG_at_terminal；guardian_reaped；all_current_registered_groups_gone |
| `G/outer-result.json` | 90336 | `64e7ec82549b05cb1d066d3be3bbee9d3c6fdea2dc8f68c532e50bfb60d17444` | KeyboardInterrupt/guardian.pipe_read；原 cleanup PermissionError 保留 |
| `G-L/registered-process-terminal.json` | 43149 | `e6b630f07ed1d99c37419861452ce3876702ec9ce740cfa52cc1e3f0cb5f81f1` | guardian45041已reap/exit1；后续 all_groups_gone=true |
| `U/COMPLETED.json` | 406 | `1d5fcdbc893b6a109c4ee1c48883655cf251ab6d55702ccb0a9c2d8b92bf07f8` | FULL01_FAIL；43 final；no_PG_at_postflight=true；sole_PG_owner_released=true |
| `U/outer-result.json` | 24516 | `227e717a03dc27a1884453b3312f8d2db2d2874e7497a01fafeaaecf39237560` | exit1；fixture_runtime=null；all_registered_gone=true；cleanup errors=[] |
| `U-L/completion.json` | 29436 | `2f4e33b6a53d946b11dd03197d2b8822644ba5dc1bc181cacd24fc33f2452db4` | FULL_BATCH_FAILED；actual_exit1；single_pg_owner=B1_COORDINATOR_SOLE_PG_OWNER |
| `U-L/registered-process-terminal.json` | 11969 | `13a80f450cf52749e3cd5d3e3f50b18ac5f86a4212609ddd20e654d63d50d80b` | guardian20603已reap/exit1；all_groups_gone=true |

U 顶层没有独立 `PG-OWNER-RETURNED.json`；handback依据是原 COMPLETED 的 `sole_PG_owner_released` 与 launcher completion/terminal，而不是虚构独立文件。三个 launcher 的 command-result 均记录 supervisor leader已reap、group_gone=true、cleanup_errors=[]。P/G 的后续观察支持当前存储回收候选资格，**不把原 UNKNOWN/PermissionError 改写成执行时 clean，更不改变 B1 UNVERIFIED/M1 INCOMPLETE**。

## 当前 catalog 精确排除证明

`v25/gate/b1_input_catalog.json`：87520 bytes，SHA256 `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47`。直接解析 JSON 的全部645个 string leaves，逐一检查三个完整候选名，结果各为0命中；262个 extra_files 中也没有候选后代。包名、required_existing_top_levels 和 implementation_top_level 同样精确排除。

catalog 中 archive_packages（7）、transitive_restore_readsets（1）、required_existing_top_levels、implementation_top_level 与 environment_device_transition 所属顶层目录的并集为以下14项，**不含本候选集合**：

```text
v25-m0-w8-preflight-20261107-06
v25-m1-a2-20261109-01
v25-m1-a3-coordinator-20261110-01
v25-m1-b1-a4-rebase-prep-20261110-01
v25-m1-b1-caller-profiles-20261110-01
v25-m1-b1-executor-integration-20261111-01
v25-m1-b1-formal-integration-20261111-01
v25-m1-b1-formal-integration-preparation-20261111-01
v25-m1-b1-leaf-oracles-20261110-01
v25-m1-b1-prep-20261110-01
v25-m1-b1-source-draft-20261110-01
v25-m1-b1-source-draft-20261110-02
v25-m1-b1-source-draft-20261110-03
v25-m1-p0-repair-20261109-final
```

`m1_b1_identity.py:91` 的 external_identity 明确仅声明 readsets，遍历上述 archive/transitive packages、transition 与 extra_files，不把全部 prompt-exports 隐式纳入。这里只证明**该 SHA 的当前声明排除**，不核验 sibling 正在核的 archive/restore chain，不证明任意未来 catalog 或私有监视器排除。pack 前若 catalog SHA/readset改变必须重核；不能沿用本报告豁免新 reader。

## 无当前 reader/monitor 的观测及限制

2026-11-12 05:14:32 UTC完成：

- `/bin/ps -axo pid=,pgid=,comm=,args=`，仅输出匹配三个完整候选名的结果：0行；exit0，stderr0。
- 对三个精确绝对目录分别执行 `/usr/sbin/lsof -nP -Fpcfn +D <absolute-directory>`：各exit1、stdout0、stderr0，表示该快照未列出打开句柄。未递归扫描其他证据树。
- 当前探针读取结束后无自建长驻 reader/monitor，未启动新 Guardian、worker 或 PG。

以上不是“所有 agent 永远不再读取”的证明：权限不可见的进程、已缓存到内存的 before snapshot、关闭句柄后稍后再读的监视器、PID复用及快照之后新访问均可能不出现在 lsof/名称匹配中。正式 pack 前由协调者确认这三个精确目录的所有使用者已结束，禁止与任意正在读取/监视它们的测试或 sibling 审计重叠；重新做定点进程/打开句柄检查。若未知则暂缓 pack；不把原 terminal 作为当前独占锁。R1 的源码写入可并行，但不得据此作全源码或全证据树稳定断言。

## 后续预期 argv 与删除条件（本次未执行）

站立授权允许按现有 policy 后续归档已结束证据；本任务仅提交候选报告。quiet window 与上述排除条件满足后，在 `ROOT` 下使用原管理器，顺序从最大目录开始；仅这三个参数，不使用 pack-all：

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py pack \
  v25-m1-b1-pgnum-control-full-20261112-01 \
  v25-m1-b1-public-reason-full-20261112-01 \
  v25-m1-b1-mixed-profile-full-20261111-01
```

执行时重新绑定解释器/管理器身份、cwd、actual argv、exit、stderr size/SHA及逐包生成物；本次没有替该未来命令生成私有日志。三个候选当前无匹配的 `.g*.receipt.json`，正常预期新代为g0001；以执行时管理器避碰结果为准，绝不覆盖残留 partial 或旧代次。不得为满足净额条件绕过原管理器、降低压缩验证或自行 rm。

现有 manager 的不可跳过顺序（`verify`:70；`pack`:96–141）：

1. 新代次/O_EXCL建立partial与manifest；完整保存逐路径类型、metadata、原device/inode/ctime、xattrs及普通文件SHA；zstd -6/-T2。
2. 对新partial执行**完整解压 tar stream**，逐member核精确集合/无重复、类型、size、所有普通文件SHA、mode、uid/gid、精确mtime及symlink目标；解码进程exit0。只校包SHA或zstd exit0不足以删除。
3. 重扫源 exact set，逐路径复核 size/type/device/inode/mtime/ctime/mode/uid/gid/xattrs/target 稳定；任一变化停止，保留源。xattrs记录在manifest并绑定manifest SHA，不能声称tar流单独证明xattrs。
4. SHA新包及manifest，发布新包，**删除前**O_EXCL写 `.verified.json`，确认 `archive_verified_all_bytes`、`source_stable_before_removal` 等事实。仅此之后由管理器删除该完整展开目录；所有旧历史原bytes由新包/manifest保留。
5. 确认展开目录确已消失，写 `.receipt.json` 含 `expanded_source_removed=true`、free_bytes_after。任何失败停止后续目录；若已过删除点而receipt写失败，保留包/verified现场并报告，不伪称源仍在或自动重试。
6. 汇总真实包/清单新增分配与free，实证≥4GiB净回收及 full start free≥13958643712 后才重新申请/执行原 full 准入。空间释放本身不是任何产品测试PASS；旧包、receipt、manifest不覆盖、不提交，不改Git设置。

结论：**无已观察到的 standing-policy 内容/PG/catalog 阻断；当前不能无条件立即 pack，也不能保证未执行压缩的净量。** 等待协调者确认无人读写/监视的窗口，随后按原管理器全流验证与当次净额/free实测收口。若这两个条件满足，预计该三个完整目录足以净回收至少4GiB，不需要触碰 active R1、external readset 或源码。
