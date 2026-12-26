# prompt-exports 压缩归档与使用约定（2026-11-11）

用户本次明确授权：压缩全部 `prompt-exports`，核验后删除可回收的展开副本；文档同步每次先解压使用、结束后重新压缩保存。此授权替代旧交接中要求所有 `prompt-exports` 必须持续展开的存储约定，不改变测试范围、历史结果或完整 M1 验收标准。不修改产品源码、冻结规范、旧 receipt、旧 manifest、Git 设置或其他工作区文件。

## 存储布局

物理 worktree 根：

`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

- `prompt-exports-archives/`：私有归档根，目录0700、文件0600。每个原顶层条目独立保存为 `<原名>.gNNNN.tar.zst`，便于按需解压，避免一次展开约47GiB。
- 每包配套 `.manifest.jsonl` 保存逐路径原始类型、size、SHA256、mode、uid/gid、device/inode、mtime/ctime、符号链接目标及扩展属性；`.verified.json` 在删除原件前写入，`.receipt.json` 在归档全校验和展开副本删除完成后写入。归档本身及清单也有SHA256。
- `initial-snapshot.json` 保存原280个顶层条目及根元数据；`outside-files-before.json` 用于确认归档范围以外只有本次明确更新的文档发生内容变化。
- `manage_archives.py` 提供 `list`、`restore`、`pack`、`pack-all`；依赖现有主venv Python和本机 `/opt/homebrew/bin/zstd`，不联网、不安装。压缩使用zstd -6、2线程。
- 每个包先完整压缩、解压流逐文件校验bytes及tar元数据，再核源目录exact set/元数据未变化，之后才删除该包的展开副本。遇错保留源，不依据压缩命令退出0就删除源。
- 归档根不是可删除的临时缓存。当前不修改 `.gitignore`；即使Git显示其未跟踪，也不得暂存/提交任何归档或私有清单。

## 使用前解压，结束后归档

以下命令在上述worktree根执行。只解压本次需要的顶层条目及其依赖，所有历史归档保持私有、不可覆盖。

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py list

/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py restore <原顶层条目名> [其他所需条目名...]
```

`restore` 选择该条目最新完成的代次，先校验包及manifest的SHA256，再完整校验压缩流；恢复文件内容、权限、属主/组、mtime、符号链接和扩展属性，并重核所有原文件SHA256/exact set。已存在的展开目录一律拒绝覆盖。空间检查包含待恢复的原分配量及512MiB余量；实际开始测试仍须重新满足各阶段自己的资源门槛。

使用结束，确认相关agent/进程已结束、PG所有权交还、目录不再写入后：

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py pack <已使用的原顶层条目名> [其他条目名...]
```

这会创建全新代次、完整验证后删除展开副本；旧压缩包/原receipt保持原bytes，不覆盖历史。新产生的证据目录也按同一方式归档。不要直接 `rm -rf prompt-exports`、删除归档根，或在没有已核压缩包时清理展开副本。

## 历史 inode 与后续验收

解压会产生新的inode、ctime，device也可能变化。它们不能伪装为历史原值。原始值保存在对应manifest；每次恢复另生成 `<原名>.restore-<时间>.json`，记录原/新device-inode映射和逐文件核验完成事实。测试过程中禁止对其正在监视的证据目录进行压缩或解压。

旧controller或审计若直接要求恢复后的磁盘inode等于历史manifest，必须明确报告存储迁移差异；不得回填原manifest、改写旧PASS/FAIL或笼统忽略inode。后续执行准备应使用新私有launcher，在产品测试规则不变的前提下，明确绑定原归档SHA/原manifestSHA、逐路径恢复映射及当次真实身份；同一次新测试仍要求before=after。必要修改由对应pair在获分配范围内实施并由协调者核验，不直接运行过时的inode断言脚本。

后续执行仍先按实际引用解压所需旧工件，重新核各批资源门槛、唯一PG owner和全部原控制。归档释放空间本身不是测试通过。2026-11-11接续已完成同474候选两套分别调度的fresh home/target/build/full及协调者独立核验，A4正式PASS，receipt SHA `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`，详见[A4 Result](v25-m1-a4-result-2026-11-10.md)；这不改变本存储约定、旧归档原bytes或M1仍INCOMPLETE。B1正在按实际依赖恢复准备，所有使用者结束后再pack，不在测试监视期间改动其目录。

## 本次执行状态

全量压缩与独立全量复核均已实际完成，exit0、stderr0。原280个顶层条目全部覆盖：475484个普通文件、134796个目录、37个符号链接。每包在删除源之前已逐文件全核；最后独立脚本 `prompt-exports-archives/audit_archives.py` 再次逐包核压缩包SHA、manifest SHA、完整tar流、所有文件SHA/size/权限/uid/gid/mtime、符号链接及exact set，累计数量与初始扫描精确一致。扩展属性保存在各包manifest中并纳入其SHA；没有跟随符号链接读取目标。

- 原展开分配量：50167508992bytes，约46.72GiB。
- 282份压缩包合计：5881018710bytes，约5.48GiB。原280个条目各有一份完整初始归档；另外两份代次来自真实的解压/重新归档验证，不是漏包或覆盖历史。
- 包含全部清单、receipt、执行日志和管理脚本的归档根，收尾前实际分配约6299312128bytes（5.87GiB）；相对展开存储约回收40.85GiB，最终实际数值以磁盘和范围检查为准。
- 独立复核时可用空间：47591550976bytes，约44.32GiB。其他系统进程会使即时空闲量波动。
- 已删除全部已核展开副本，独立复核后移除空 `prompt-exports` 根；后续 `restore` 会按需重建私有根。没有丢弃原测试文件内容或历史失败证据。
- 实际验证过空目录及含符号链接的E13 repair完整1887条目：pack→restore→逐文件/权限/xattrs核验→再次pack，均exit0。其原代次保持，恢复另有原/新inode映射。

独立最终结果：`prompt-exports-archives/archive-audit-final.json`，87527bytes，SHA256 `ab04255bf169b8dab233a04283c0b43fcfacbb3362b5d092727cb805523ba103`，状态 `PASS_ALL_PROMPT_EXPORTS_ARCHIVED_VERIFIED_AND_EXPANDED_SOURCES_REMOVED`。全量过程日志为 `pack-all-01.stdout.jsonl`、`pack-all-01.stderr`、`audit-all-01.stdout.jsonl`、`audit-all-01.stderr`；两个stderr均0bytes。范围收尾检查写 `scope-check-final.json`，核对归档根外1821个原文件与当前树，仅六份现有动态交接文档及本新增约定变化，产品691源身份保持47425f4b，暂存区为空。

没有修改 `.gitignore`、产品源码、冻结规范或旧receipt/manifest，没有暂存、提交、推送、安装工具、调用provider或启动新PG/full。A4仍UNVERIFIED，M1仍INCOMPLETE。
