# C01 WP1a 源码与资格交付 — 2026-11-14

**WP1a DELIVERED / SOURCE FROZEN；不是静态接受或生产授权。** 绑定 checkout 为 `rp-worktree-v25-m0-baseline-68610da6-7baf963d`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。

仅修改 `m1_b1_process.py`、`m1_b1_outer.py`、`test_b1_recovery_controls.py`：统一 `B1_SAMPLED_RSS_LIMIT_BYTES = 3 * GIB`，inner default、owned capability/判定与 PLAN fixture 引用同一常量。整个文件的批准变换逆向核对通过；原 `>` / `<=`、owned live parent、heartbeat/采样顺序、reason、接口和业务代码保留。未改 writer/producer、三个原业务函数或非 B1 预算。

新 source **750** / import closure **46**，aggregate：

`f27ed17f73480757b03bdfac8a22f6c61495ef7b025e56f6af552ac0eaac500a`

与旧9691相比恰好四项 delta：三个实现文件，另加 WP1 前已授权完成的 design §9 文档追加。该 design 确在旧 frozen689 内，不能称689当前字节全等：**688 exact + 1具名文档例外**；design 新53049 B，唯一追加1792 B，前51257 B的 SHA 精确恢复旧 `e11af25e02183261c411126c50578c0a1670b8f77e4a027632465542a5bf63e4`。`DOC-HUNK-REBIND.json` 单列该 hunk 与修约报告；canonical/lib 仍仅原批准302/5行插入。三函数1550/1569/713 B及原SHA全部相等。集合交集与业务不变由实际清单/原字节核验，未采用Oracle“689都是Rust”的概括。

## 实跑与七域

| 原七域 ID | 本次处置 |
|---|---|
| `source/frozen689/insert-only/three-functions` | 新source/closure检查 exit0，688 exact与文档具名inverse分列 |
| `B1Inputs/external/Python` | 新候选原capture/check exit0；Python/external与旧记录精确相等 |
| `R4-original-named-predicate` | 有界原命名谓词 exit0，check_count1，原statement inverse及定向拒绝保持 |
| `W1R/lifetime/glue` | 未变输入字节复用，静态glue补核 exit0；full finite remaining0，未重跑 |
| `W2/W3` | W2、W3 diagnostic、真实code-object RSS/PLAN控制 exit0；原full-entry actual1环境阻断保留，见下 |
| `W1 copy/equivalence` | 原copy argv仅换evidence目录，exit0；静态exact rehome/glue exit0，未变producer资格仅精确复用，无新live producer |
| `schema/supplemental` | WP1b负责FULL/schema/profile及包的重bind，WP1a不代签 |

`guard-controls-v1.py` 共21项通过：真实Guardian构造/tick与inner owner完整code object使用隔离协作者；2GiB+1024、3GiB接受，3GiB+1024分别以原 `b1_guardian_rss_resource` / `b1_resource_group_rss` 拒绝；覆盖live parent、无关sibling排除、heartbeat先于拒绝、PLAN以及AST/接口变异。无3GiB分配、无生产globals修改。

**原full-entry driver actual1 / `b1_guardian_start_free` 不改判。** 原F01–F23及F24/F25已执行至最后F26构造处；未生成whole-driver成功收据。另行具名F26 seam只隔离 `Guardian.__init__.shutil.disk_usage`，保留真实transport/bootstrap/cleanup，actual0；它不是whole-driver actual0，也不是磁盘或生产准入。对应域保留 **environment pending**；root可在空间回收后以原冻结argv和fresh evidence重跑适用driver。

全部失败attempt保留：source最初未列既有design差异/冻结文档例外两次exit1；输入资格启动flags两次exit1后按原已接受 `-I -B` 命令exit0；full-entry环境exit1；最终seal曾因index缓存bytes变化exit1。后者实核1668个stage0 mode/object/path均等于HEAD、暂存差异为空，随后按语义核对封存；未暂存、提交、推送或切换分支。

## 私有交接 pins

私有根为 `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/source-qualification/`，0700目录/0600文件，独占创建；旧记录未覆盖。

| 文件 | bytes | SHA256 |
|---|---:|---|
| `FINAL-SOURCE-QUALIFICATION-MANIFEST.json` | 3710 | `8dcc1a02867c31e521021261ec2a290dd98c4addb524ee27f1396ccd454a3fa7` |
| `CANDIDATE-SOURCE.json` | 121408 | `429098275045adcc8fc8e2ddd72d0f9ed97136450ed442106688e5ed77dfeef8` |
| `CANDIDATE-CLOSURE.json` | 1812 | `f2be9727aa025e1eb1a5063e9697f8612987e00f2a02819a82002cd0eacaa687` |
| `QUALIFICATION-REBIND.json` | 29322 | `5df7041b745dba1716f06c5a17850a455cb14b9abc36b7185b34e91fd94c26ea` |
| `BRANCH-CONTROLS-RECEIPT.json` | 7581 | `985cbeaad8163e337c8f47172e02f170194dd1aab937ab3cc881fea8386d4d4e` |
| `R4-REBIND-RECEIPT.json` | 1746 | `e6aeab9630435f366e4ee9e3d8e2f933a8f22117817689fdd9183ffc3cccff79` |
| `COMMANDS-AND-EXITS-v2.json` | 6367 | `941688e87a64b5a4797a8ed107a849599ecc650c25170e063d7fc335e9317eb0` |

实际完整argv/cwd/env、各attempt exit/stdout/stderr pins见 `*-INTENT.json` / `*-EXIT.json` 与命令索引；R4 argv单独冻结于 `R4-REBIND-LAUNCH.json`。`finish-WP1a.py` 最终封存 actual0另见 `finish-WP1a-EXIT.json`。WP1a无须将 `v25-m1-p0-repair-20261109-final` 展开目录作为活资格输入；该结论仅覆盖本工作包，不替代root对新包依赖的核验。

未进行full finite、fresh prefix/FULL、PG/provider生产、归档回收或Git发布。WP1b四层/package/schema集成、原full-entry环境pending及root独立静态接受仍由协调者处理。
