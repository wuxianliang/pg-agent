# v26-Z0 toolchain lockfile — conformance matrix

更新：2026-12-03。实施范围：`v26/toolchain-lock.toml`、`v26/z0/verify.py`、Z1a/Z2/Z4 引用纪律修订；Z1b 原本已引用 lockfile；Z3 的 front matter 在工作区中已补齐同类引用。

正式 gate：`uv run python v26/z0/verify.py` 最终实测 **exit 0**；stdout 关键行：`[coverage] PASS 8/8`、`[references] PASS`、`[stop-condition] not-triggered`、`RESULT PASS`。stderr 只有 `UV_NATIVE_TLS` 弃用警告。该命令的外层 uv project sync 在进入 verifier 前运行，可能更新 `uv.lock` metadata 或 `.venv`；exit 0 不是无副作用证明。

2026-12-04 风险收尾复跑采用 `uv run --frozen python v26/z0/verify.py`，结果 **exit 0**；复跑前后 `git status --short -- uv.lock` 均为空。日常复跑口径见 `v26/z0/README.md`：使用 `--frozen` 防止外层 uv 因本机索引配置改写 lock；依赖升级仍走独立 lock 更新审查。

| 合同 | 实现与当次证据 | 结果 |
|---|---|---|
| 产出 `v26/toolchain-lock.toml` | 已创建；TOML 可解析；八个顶层键齐全 | PASS |
| 产出 `v26/z0/verify.py` | 已创建；正式 gate exit 0 | PASS |
| postgresql 版本 + configure 选项 | PG 18.4；configure 子串、includedir-server、pgxs、scratch initdb/start/select/stop 全通过 | PASS |
| wasm-tools | 1.263.0；空 WAT validate exit 0 | PASS |
| Rust rustc/cargo | rustup 1.96.0；rustc/cargo 输出精确匹配；host target 事实匹配 | PASS |
| pgrx 候选 | cargo-pgrx 0.19.1；pg18→pgembed PG 18.4；crate cache 0.19.1 | PASS |
| wasmtime crate / c-api 候选 | crate 44.0.0 离线 metadata；C API 51.0.0 compile/run fuel/epoch/limiter probe | PASS |
| Swift toolchain + Embedded/wasm SDK 事实 | Apple Swift 6.3.2、SDK 0.0.1 在场；Embedded wasm 编译失败事实被 verifier 断言为 partial | PASS（partial 如实登记） |
| DuckDB / sitting_duck | DuckDB 2.0.1；sitting_duck v1.19.0 hash、info、LOAD、install_path、parse count=6 | PASS |
| Python / uv | Python 3.12.11、sys.prefix、uv 0.11.26、离线 frozen sync check exit 0 | PASS |
| 每项记录版本/获取途径/验证命令/输出摘要/消费方 | `schema_problems` 机检六公共字段；命令字段写明底层探针与统一执行器，不再是单纯自引用 | PASS |
| 八键覆盖机检 | `[coverage] PASS 8/8 required tool keys present` | PASS |
| M2 下游引用统一归口 | Z1a/Z1b/Z2/Z3/Z4 均含 `v26/toolchain-lock.toml`；目标硬编码版本扫描 PASS | PASS |
| 非目标：不得安装/升级/联网下载 | verifier 进程内默认 `UV_OFFLINE=1`、`UV_PYTHON_DOWNLOADS=never`、`CARGO_NET_OFFLINE=true`、`RUSTUP_AUTO_INSTALL=0`；cargo metadata 用 `--offline`；DuckDB 显式 LOAD；实施者未执行 brew install、uv add、uv lock、pip install、cargo install 或裸 uv sync。外层正式 `uv run` 的 project sync 副作用另行如实记录 | PASS |
| scratch PG 隔离与清理 | 临时目录、Unix socket、`listen_addresses=''`、清理 PG* 环境、fast/immediate stop 失败即失败 | PASS |
| 任一不一致即非零 | checker 异常转 FAIL Probe；声明/实测不匹配即 nonzero；正式通过轮无 mismatch | PASS |
| Z0 §5 停止条件 | scratch PG 建立成功，停止条件 **not-triggered**；负向注入确认 scratch 失败会传播为 `scratch_failure` | PASS |
| SQL_LOAD_ORDER | 未新增 SQL | N/A |

补充引用机检正负例：`wasm-tools@v1.263.0`、`cargo-pgrx 0.19.1`、`Rust 1.96.0`、`PostgreSQL 18`、`pg18`、`wasmtime = "44.0.0"` 可命中；`fiber@0.1.0`、`WASI 0.2`、`N=100` 不命中。显式豁免标记为 `z0-toolchain-version-exempt`。
