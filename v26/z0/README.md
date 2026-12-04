# v26-Z0 — toolchain lockfile 与 verifier

日期：2026-12-03 · 计划：`docs/plans/v26-z0-toolchain-lockfile-plan-2026-12-03.md`

本目录实现 Z0 的第二个产出物 `verify.py`；唯一权威版本表在 `v26/toolchain-lock.toml`。
verifier 进程自身只检测和记录本机事实，不安装、不升级、不联网下载；但正式 gate 的外层 `uv run` 可能在进入 Python 前执行 project lock/sync。

## 正式 gate

历史 plan 命令为 `uv run python v26/z0/verify.py`。自 2026-12-04 起，日常复跑使用 frozen 口径，防止外层 uv project sync 因本机索引配置改写 `uv.lock`：

```bash
uv run --frozen python v26/z0/verify.py
```

`--frozen` 使用现有 lock 并跳过 lock 更新/新鲜度校验；依赖升级仍必须走独立 lock 更新审查。若必须复现历史正式命令，运行前后都必须检查 `git diff -- uv.lock`。

2026-12-03 最终实测：exit 0，stdout 末行 `RESULT PASS`；stderr 只有 `UV_NATIVE_TLS` 弃用警告。2026-12-04 使用 frozen 口径复跑 exit 0。exit 0 不表示外层 uv project sync 无文件副作用。
覆盖机检为 8/8，引用机检覆盖 Z1a/Z1b/Z2/Z3/Z4，scratch PostgreSQL 停止条件未触发。

## 当前键状态

| 键 | 状态 | 实测摘要 |
|---|---|---|
| postgresql | available | pgembed PostgreSQL 18.4；initdb/start/psql/stop scratch 通过；`--without-readline`、`--without-icu`、`--with-libxml`、OpenSSL configure 事实匹配 |
| wasm_tools | available | wasm-tools 1.263.0；空 module validate 通过 |
| rust | available | rustup stable 1.96.0 host toolchain；仅 `aarch64-apple-darwin` target |
| pgrx | available | cargo-pgrx 0.19.1；pg18 指向 pgembed PG 18.4；server include 与 pgxs 存在 |
| wasmtime | available | crate 44.0.0 离线 metadata 可解析；wasmtime-c-api 51.0.0 fuel/epoch/limiter C 探针通过 |
| swift | partial | Apple Swift 6.3.2 与 wasm SDK 在场；匹配 OSS swiftc 缺席，Embedded wasm 编译按记录失败 |
| duckdb_sitting_duck | available | DuckDB 2.0.1 + sitting_duck v1.19.0 离线 LOAD，parse 探针 count=6 |
| python_uv | available | Python 3.12.11、uv 0.11.26；`uv sync --check --frozen` exit 0 / Would make no changes |

`wasm_tools.wit_bindgen` 是伴随事实而非第九个顶层键：本机没有 wit-bindgen CLI，只有 crate 源码缓存
0.46.0/0.51.0/0.57.1。Z1a 若选择需要 CLI 的探针路径，当前不得开工。

## 使用纪律

- 下游 plan 只引用 `v26/toolchain-lock.toml` 的键，不散落工具版本硬编码。
- `--check-references` 可单独运行引用机检；`--key <name>` 可单键诊断。二者是开发入口，不替代上面的正式 gate。
- 引用机检支持显式豁免标记 `z0-toolchain-version-exempt`，只应用于确有必要引用历史编号且已人工确认不是工具链锁对象的行。
- verifier 进程内的 uv/cargo/rustup 子进程默认设置离线/禁止自动安装保护；PostgreSQL scratch 只使用临时目录、Unix socket 并清理 postmaster。外层正式 `uv run` 的 project sync 行为不受 verifier 控制，可能更新 `uv.lock` metadata 或 `.venv`。
