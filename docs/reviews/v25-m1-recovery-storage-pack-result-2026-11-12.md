# v25 M1 recovery：有界存储维护结果（2026-11-12）

状态：**MAINTENANCE_COMPLETED_NO_PRODUCT_PASS**。四个精确旧 full 根均由原 manager 创建 g0001，完整解压流核验及源 before/after 稳定性检查后才移除展开本体；随后使用现有独立 audit 的原逐 receipt 循环再次全流核验，exit0。没有重试 R1、启动 tests/build/full/PG、restore、安装、网络或 Git 写入。B1 不获 PASS，M1 仍 INCOMPLETE；全部 full 资源下限保持原值。

物理根 `ROOT`：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。下文相对路径均在 ROOT。新私有证据 `E=prompt-exports/v25-m1-recovery-storage-pack-20261112-01/`，目录0700、文件0600。最终收尾快照及本报告 SHA 另存 `E/terminal-measurement.json`；最终报告之后不启动任何产品执行。

## 冻结依据与静默窗口

已读 recovery plan §3.14/3.15，plan SHA256 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`；standing archive policy SHA256 `6406e1946e09142f7effca838a5a5fcc3a3876a1e442f32e25b5de6858f0f9c6`。原 admission 报告 SHA256 `d21f707f77cc1d0ada4af53dff97729f478f6d8108bbac53829257f2cc3a32b3`，执行前后不变。

- 当前 catalog `v25/gate/b1_input_catalog.json` SHA256 `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47`。重新解析全部645个 string leaves，四个完整候选名各0命中；精确 catalog 原值保存在冻结计划。未复核/改变 catalog 的其他 external readsets 或 archive chain。
- 原 manager SHA256 `f1cb27403cc01c37a41ee7f62be9d44d5b0ed61fe591892172d3e23008bd91b9`，原 audit SHA256 `dae84d3d8e0f327d5b28af4c728f7a9017a64b91267099689a667594e2268e8a`，两者执行前后不变。解释器与 zstd 的实际解析路径、size/SHA/metadata 已绑定在计划，执行后 SHA 不变。
- 初次及紧邻 manager 前各执行一次精确进程检查及四次 `/usr/sbin/lsof -nP -Fpcfn +D <exact-root>`。每次候选名/相关 PG、Cargo、Rust、full/Guardian/controls 执行匹配均为空；lsof 各 exit1、stdout0、stderr0。raw stdout/stderr 与 command records 均保留在 E，不扫描其他旧 full 根。
- 协调者最新明确确认四目录无其他 agent 读取；diagnosis62584A4C 已完成；source-only repair E0776378 仅编辑自己的 seam/test/新私有工件且维护终态前不启动 child controls。此确认写入最终 quiet freeze。没有对并发 R1 修改的源码作全树稳定断言。
- 四目录原 COMPLETED、outer-result、PG-return（存在时）及各自 launcher completion/terminal/command-result 原 bytes 已复制保留。P/G 原 cleanup PermissionError/UNKNOWN 不被改写；后续 terminal 的已 reap、all groups gone 与当前观测支持存储资格。
- 新增第四候选 driver-parity 的原 COMPLETED SHA `c1b9ba283b23b9c46b05c3a991da95626ca963373f203f3cfaf509dd5b689768`：FULL01_FAIL、27 final、sole_PG_owner_released=true、no_PG_at_postflight=true。无独立 PG-return 文件；原 outer fixture_runtime=null、all_registered_gone=true；launcher terminal SHA `cb72121c8f342e444badc1dafed1ce0a71c323168582ba1b770680d9048913e0`：guardian9388已 reap/exit1、all_groups_gone=true。与 mixed-profile 一样，handback 依据为原复合记录，不虚构文件。

`E/execution-plan.json` SHA256 `828942426be96e9b81592a20a8a7728f7816b8070a97ebc688e2bcbf3fd06637`；最终 `E/quiet-window-frozen.json` SHA256 `10f6d6772e25b7189fbd2e0222ec3dbbe06e8cd0fe304c1a2eddb185bdeaef95`。后者在 manager 调用前已 O_EXCL/fsync 写入，绑定最新四根协调确认及实际 argv/cwd。四候选之前均无 `.g*` 工件；本次未覆盖旧代次。

## 实际执行及独立核验

cwd 为 ROOT。clean env 仅有 `PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin` 与 `PYTHONDONTWRITEBYTECODE=1`；所有 PG/provider 环境变量均不传递。实际 argv：

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py pack
  v25-m1-b1-pgnum-control-full-20261112-01
  v25-m1-b1-public-reason-full-20261112-01
  v25-m1-b1-mixed-profile-full-20261111-01
  v25-m1-b1-driver-parity-full-20261111-01
```

上述为单一 argv 的换行显示，四完整目录按唯一 inode 分配量从大到小执行，未使用 pack-all、直接 rm 或自制删除路径。manager 每包先完整解压 tar stream，核 exact set/重复 member/type/size/普通文件所有 bytes SHA/mode/uid/gid/纳秒 mtime/链接目标，再核源 exact set/device/inode/ctime/mtime/权限/xattrs 稳定；发布 archive 并 O_EXCL 写 verified 后才移除该展开目录，最后 receipt 记 expanded_source_removed。历史状态不变。

| 命令 | PID / PGID | exit | 实耗秒 | reap / group gone | raw stderr bytes / SHA256 |
|---|---|---:|---:|---|---|
| manager | 97503 / 97503 | 0 | 67.485350 | true / true；无 cleanup signal | 0 / `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| 独立 exact-four audit | 268 / 268 | 0 | 10.546788 | true / true；无 cleanup signal | 0 / 同上 |

独立命令为 `/Users/wxl/Projects/pg-agent/.venv/bin/python -B ROOT/E/bounded_audit.py`（ROOT/E 按上文精确展开）。该新 wrapper 从 SHA 已固定的原 `audit_archives.py` 取原 `for rp,r in receipts:` 到 `counts=dict(` 之间的逐包循环，原样编译执行；只选择这四个新 receipt，跳过历史全仓前置条件与全仓收尾删除，未执行原 archive-all 脚本。每包独立复核 archive SHA、manifest SHA、完整解压流、所有文件 bytes/metadata、exact set、receipt flags；另核 verified SHA 绑定、source 不存在及新工件权限。逻辑片段 SHA、每包条目数和完整 device/inode/ctime 映射在独立结果中。

manager stdout 1320 bytes / SHA `42d44dde4835740c160f74265ea9c3753693201066b0284bbc37a79212cec67b`；audit stdout 1298 bytes / SHA `28c46774ae06f7ec22c27849640e8944ccea0e5b166c0729b6a8b76b7204b9a1`。raw stderr 指这两个顶层命令捕获文件；manager 内部 zstd 的独立 raw stderr 未另行截获，不扩张证据范围。spawn records 保存实际 argv/cwd/env/birth ps；command records 保存 PID/PGID/退出/已 reap/组消失/cleanup。外层工具 session 最终实际 exit0。

## 新代次与身份

表中别名对应完整目录：P=`v25-m1-b1-pgnum-control-full-20261112-01`，G=`v25-m1-b1-public-reason-full-20261112-01`，U=`v25-m1-b1-mixed-profile-full-20261111-01`，D=`v25-m1-b1-driver-parity-full-20261111-01`。全部新工件在 `prompt-exports-archives/<完整名>.g0001.{tar.zst,manifest.jsonl,verified.json,receipt.json}`。

| 根 | 原唯一分配 bytes | archive logical size bytes | manifest SHA256 | receipt SHA256 |
|---|---:|---:|---|---|
| P | 2726240256 | 421886837 | `ed411e5765b07aebc147131bd73c1598314b58dec5e78b5b900019c02c307740` | `3ac49c17e51ad5a432dfb3f63649cb91d4cdc7c659b1772dc52a4f121fd24909` |
| G | 1582206976 | 208025877 | `28323e30eff18f332ea43fc5a18c0a9ddc637cde32db70cffd4edd9c4adfd6cf` | `3c557d456243d7d42d7113bc094fecf304b30e4b9434e88442c7d91568bb612a` |
| U | 992370688 | 207172618 | `8c8d5b8c297e517df776518738ce5a926a05c6f58873b510c13298c4b9e735bc` | `1a58e3a5c6fa660fb25b761676e6892d7404afd3d9e1b1cb31d9032c6856e3a0` |
| D | 978595840 | 206816276 | `1ba829923ec0c2cc805729f0fe9d926e85ff8ca9b393fcce869e66eb478f91c8` | `65f078d9183d92326c2a80cff63f9431794d1395aea351eb068ecede7bfa5bc9` |

| 根 | archive SHA256 | verified SHA256 |
|---|---|---|
| P | `7cc91c19c84db3cf7040bc600ff37aee741306a477897339aec1566d5e8b3aeb` | `9d5a1ac76f513b35b0d3e539b1013569adb5a7735c2305d52ca271c15ffa6cbd` |
| G | `5dd913d3ae8c26a8f0222d7070152afb2ff866b33795003d2a4ced6f6a3b71b0` | `8da62494e0fe078f3e115c005c326d1bea393fdf5b5c30b6eaa64c28fb84c33b` |
| U | `d56c3e262ca9d62c7a88f06fbce6589f9baf988fc644af3138a5c6aa0e05de0e` | `c00c8e87d3539b748d88b12eaee040f7da085755322005cce57e9be216303a9d` |
| D | `67cd45941daa3aacfe74278c2bcaab87fdeca6aef7f6266ae2dd2a7223515f2e` | `47187a71144f46e043cf8ccee63da97eb05444b5ad974126bb4728de86627642` |

旧根 device 均16777233，P/G/U/D inode 分别218472733/218300981/218265968/218236967；旧 ctime_ns 分别1794435395591989943/1794418355205582796/1794413418353928119/1794411637958386541。新 archive inode 分别218835577/218835620/218835654/218835679（device 同上），新 artifact 的 ctime/mtime/size/分配量逐项保存在独立结果。旧逐路径身份全保留在 manifest，未 restore、不伪装旧 inode 仍存在。原 terminal bytes SHA 与新 manifest 文件 SHA 逐项相等；保留的 launcher 证据内容及 device/inode/ctime/mtime 也逐项未变。未读取或改动当前 external/R1 readsets。

## 空间、预算及边界

manager 前 free=9087299584 bytes。独立审计及有界收尾检查后，结果快照 free=14157635584 bytes，对比 full start floor **13958643712**，高出198991872 bytes；随后一次只读快照为14156627968 bytes，说明 free 仍随系统活动波动。最终收尾瞬时值以 `E/terminal-measurement.json` 为准；不能沿用本数字启动未来 full，且本维护未授权任何产品运行。

- 原四根唯一 inode 分配合计6279413760 bytes；已核无外部 hardlink、无跨候选共享 inode。manager receipt 的逐路径 source_allocated_bytes 会重复计算内部 hardlink，未用它冒充净回收。
- 独立结果时新 archive/manifest/verified/receipt 共分配1112797184 bytes，故归档工件口径净额5166616576 bytes。扣当时私有证据1781760 bytes后为5164834816 bytes（约4.81GiB）；该快照尚未包含最终 result/public report/terminal record 的少量分配，最终按 terminal record 的重测值收口。
- 同窗 free 增量5070336000 bytes，与按分配量核算不同；不将系统并发活动归因于维护。新工件超过原三根估计900MiB预算，但该预算原本不是 manager gate；本次四根在明确授权范围内全部按冻结计划完成。
- 到 maintenance-result 的预算锚点耗时321.203s，远低于总1800s；manager 和 audit 均未超时，无失败、无 replay。最终 terminal 另记录总耗时，预算包含本轮维护及收尾。
- APFS 共享 extent/快照、延迟分配和元数据使 st_blocks 不能保证物理独占释放；free 为当时实际测量。xattrs 保存在 manifest 并由 SHA 绑定，不能声称 tar stream 单独证明 xattrs。ps/lsof 是快照，另有协调者四根静默确认支持；不声称永久独占锁。

主要结果：`E/maintenance-result.json` SHA256 `4446f977d1419176ab817478f252e0b3fbd0a7586a05a5c3cac47a8cb393a77b`；`E/independent-audit-result.json` SHA256 `912cde3d0ca76b634645c5ef84281194f9a0108f301c48c877ffd38eaf9cf059`。原 admission 报告、catalog、manager、audit、解释器与 zstd SHA 在维护前后相等；断言仅覆盖本轮声明的读取集。没有 source/spec/Git 写入，没有修改 launcher 或 R1 当前工件。空间维护完成不改变旧 FULL_FAILED/UNKNOWN，也不授予产品 PASS。
