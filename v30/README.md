# pg-agent V30

V30 当前包含 **K0（跨语言合同与离线构建）** 与 **K1（首个持久闭环，K1.1–K1.9）** 两个已验收阶段；不是可部署的 agent 服务。K2（真实 owner/持久等待/委派/撤销换代/恢复与清理债务）尚未启动，其专属实验在 K1 证据中逐条 `not_run`。

## K1 · 首个持久闭环（K1.1–K1.9）

K1 在单一产品 schema `pgagent_v30`（迁移 `0001–0007`，显式依赖已安装的 `pgagent_blood` 0.1.0 扩展）上实现了受控写入口：`start_v1` → `claim_decision_v1` / `accept_v1` → `claim_effect_v1` / `authorize_once_v1` → `record_outcome_v1` / `settle_v1` → 候选私有存储、候选绑定复核与同候选 `publish` 原子封口。命令、求值、执行、恢复、只读五组 NOLOGIN 角色分离；30 张基表对运行角色直写全拒，公开只经 `public_stream_v1` 与登记函数。

- [K1 验收矩阵](../docs/reviews/v30-k1-conformance-matrix.md) 列出 K1.1–K1.9 每卡的可验收要求、源码/迁移 sha256、原终门与收尾新鲜回归证据摘要，并逐条核对 K1 合流条件 6 条；[K1 偏差与边界台账](../docs/reviews/v30-k1-deviation-ledger.md) 记录全部 `not_run` 与口径边界。
- [K1 测试入口说明](tests/k1/README.md) 给出 K1.1–K1.9 各正式门的精确参数命令、安装 `0001–0007` 后的活函数分派落点与 ACL 归属（迁移目录 `README.md` 因被 `test_schema_writer` 的 `registry` sha256 钉住而保持 K1.1 时点的字节不动，后续 ABI 增补索引写在测试 README 中）。
- 产品源码布局：迁移在 [pg/migrations](pg/migrations/)；SQL 合同/ABI 说明在 `kernel/{start,claim,accept,review}`；原生宿主/候选/派发在 `host/`；Blood 合成 owner 在 `owners/`；产品 Rust 策略在 `plugins/policies/rust/guest_policy.rs`（独立制品锁 `contracts/runner/rust-policy.lock.json`）；快照金样在 `contracts/golden/snapshot/`；门与测试驱动在 `tests/k1/`。
- 运行要点：全部测试离线（Seatbelt `sandbox-exec` `deny network*` 加私有 Unix socket 白名单见证）、合成数据、私有临时 PG 18.4 集群（SCRAM、`listen_addresses=''`、每轮全新 `PGDATA`）。不调用真实 provider/网络，不重建 pgembed 发行物或 Vigoo/Blood 编译器种子。
- 临时目录与容量：按 [V30 规则](AGENTS.md) §2.1，新临时文件落在外置卷 `/Volumes/develop/temp/pg-agent`（`0700`），容量预检以实际落盘卷 `/Volumes/develop` 空闲量为准；pgembed 源路径在本地环境位于 `/Volumes/develop/Projects/pgembed`（正式门显式传 `--pgembed-source` 并核 `distribution` pin）。旧 K1.1–K1.7 门入口内部硬编码的 `/private/tmp` 预检按各自原代码执行（详见偏差台账）。
- 提交前收尾证据：K1.1–K1.6 各门双轮、K1.7 专项七簇、K1.8 整卡（A+B+C）双轮、K1.9 合流反例双轮均在最终源码树上新鲜 PASS；K1.8 与 K1.9 各自另有独立原生只读 V 的 `VERDICT: PASS`（0 阻断）。

## K0 · 合同与冷重建

K0 固定跨语言合同和同机离线构建路径；不是可部署的 agent 服务。入口是 [K0 合同清单](contracts/manifest.toml)，包括 WIT、决策金样、规范帧、Vigoo 锁、嵌入引擎边界及 PostgreSQL 安装输入。

### K0 验证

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

### K0 不覆盖

编译器同版自举固定点、完整扩展发行、实例复用、恢复不在 K0.7 的通过范围。临时路径、二进制、完整命令日志及其余私有证据不入库（K1 同理，见 K1 偏差台账）。
