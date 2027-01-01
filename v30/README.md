# pg-agent V30 · K0

K0 固定跨语言合同和同机离线构建路径；不是可部署的 agent 服务。入口是 [K0 合同清单](contracts/manifest.toml)，包括 WIT、决策金样、规范帧、Vigoo 锁、嵌入引擎边界及 PostgreSQL 安装输入。

## 验证

- [验收矩阵](../docs/reviews/v30-k0-conformance-matrix.md) 列出 K0.1–K0.7 的验收范围，[K0.7 计划](../docs/plans/v30-dsh-k0-7-cold-rebuild-2027-01-01.md) 记录执行方案和实证结果。
- [整合协调器](contracts/tools/rebuild_full.py) 是完整 K0.7 入口；[输入/拒绝测试](tests/k0/test_rebuild.py) 不是完整重建。单门、冒烟、替身线路测试或上一轮产物均不能作为完整验收。
- 构建前验证保留空间：同卷启动至少 26 GiB，且每轮开工至少 18 GiB。第一轮材料必须保留。如证据与 `/private/tmp` 分卷，后者另要求启动 18 GiB、每轮 14 GiB。先通过仓库留存预检，不清理旧资料换取一次通过。
- 同机验证要求已准备、经钉住摘要或提交核对的只读输入：含两个提交的 Vigoo 源、种子归档与可执行、Rust vendor 与 Wasmtime 历史对照、实际 `rustc`/`cargo`、`llvm-strip`、K0.2 历史收据和固定 pgembed 发行物。缺项时停止，不使用可自行安装的 Rustup 代理，不从网络补依赖。

从仓库根运行，变量均为已核验的绝对路径。`OUTPUT_PARENT` 是已存在、属主独占、模式 `0700` 且位于 `prompt-exports/v30-k0/` 下的新证据父目录；分别捕获 stdout 和私有 stderr，不覆盖已有证据。

```sh
python3 -B tools/retention.py preflight --peak-gib 16
RUSTUP_AUTO_INSTALL=0 uv run --offline --frozen python -B v30/contracts/tools/rebuild_full.py \
  --source "$VIGOO_SOURCE" --seed "$SEED" --seed-archive "$SEED_ARCHIVE" \
  --vendor "$VENDOR" --historical "$HISTORICAL_CLOSURE" \
  --rustc "$PINNED_RUSTC" --cargo "$PINNED_CARGO" --strip "$PINNED_STRIP" \
  --reference-receipt "$REFERENCE_RECEIPT" --pgembed-source "$PGEMBED_SOURCE" \
  --output-parent "$OUTPUT_PARENT"
```

退出 0、`full_k0_7_pass: true`、两轮同指纹及闭拒绝矩阵都需核对实际子门证据。机器断网结论仅限受测子进程的 socket 策略；正常运行不依赖研究探针。PG 18.4 是固定平台输入，重建对象是本轮私有集群与原生边界，不是 PG 发行物本身。

## 不覆盖

编译器同版自举固定点、完整扩展发行、实例复用、恢复和 K1 不在 K0.7 的通过范围。临时路径、二进制、完整命令日志及其余私有证据不入库。
