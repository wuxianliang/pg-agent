# v26-Z0 toolchain lockfile — deviation ledger

更新：2026-12-03。状态：正式 gate 当前 **PASS / exit 0**。本台账区分当前偏差、候选事实与已解决环境故障；不把 partial 粉饰为 available。

| ID | 合同 / 偏差 | 状态 / 处理 |
|---|---|---|
| DEV-Z0-1 | Swift Embedded/wasm 编译不可用：Apple Swift 6.3.2 与 wasm SDK 在场，但匹配 OSS swiftc 缺席，Apple swiftc 报 swiftmodule compiler-version mismatch | OPEN_PARTIAL；`swift` 键如实为 partial；Z2 只能用该事实，D1 不得把 macOS Swift 可用性当 wasm 可用性 |
| DEV-Z0-2 | wit-bindgen CLI 缺席；registry 只有 crate 源码缓存 0.46.0/0.51.0/0.57.1 | OPEN_UNAVAILABLE；记录为 `[wasm_tools.wit_bindgen]` 伴随事实，不是第九个顶层键；Z1a 需要 CLI 的探针路径不得开工 |
| DEV-Z0-3 | Rust 1.96.0 只安装 host target `aarch64-apple-darwin`，无 wasm32 target | OPEN_FACT；Z0 不安装；未来 Rust→wasm guest 编译需 owner 环境准备并升版锁 |
| DEV-Z0-4 | wasmtime crate 候选 44.0.0 与 wasmtime-c-api 候选 51.0.0 版本不同 | OPEN_FACT；这是实测候选事实不是错误；Z3 必须把覆盖度与错配成本纳入裁决 |
| DEV-Z0-5 | 默认 Rust toolchain 是 nightly，但锁选 stable 1.96.0 | OPEN_FACT；下游必须使用 lockfile/rustup 指定 1.96.0，不得继承默认 nightly |
| DEV-Z0-6 | PostgreSQL 服务端不在 PATH；`/opt/homebrew/opt/libpq` 是 18.6 客户端工具链，不是 scratch server 来源 | OPEN_FACT；锁定使用兄弟仓 pgembed PostgreSQL 18.4 bin_dir |
| ENV-Z0-1 | 锁定早期根 `uv run` 因缺失本地 duckdb 1.6 dev wheel，在进入 Python 前 exit 2 | RESOLVED_OWNER_AUTHORIZED；随后根 `pyproject.toml`/`uv.lock` 在工作区并发修改为 duckdb 2.0.1，根 `.venv` 实测转为 duckdb 2.0.1；owner 在 Z0 收尾时确认该修改已获授权。实施者未编辑这两个文件、未运行 `uv lock`/`uv add`/裸 `uv sync`，但运行过 `uv sync --check`/`uv sync --check --frozen` 与正式 `uv run` |
| ENV-Z0-2 | `UV_NATIVE_TLS=1` 产生弃用警告 | OPEN_NOISE；不影响 exit 0，实施者未修改该变量；uv 建议后续迁移到 `UV_SYSTEM_CERTS` |
| ENV-Z0-3 | Z3 front matter 的 lockfile 引用在工作区中由并发修改补齐 | RECORDED_EXTERNAL；修改来源不是实施代理，方向与 M2 一致，经复核纳入本里程碑；引用机检最终覆盖通过 |

补充副作用边界：verifier 进程自身不安装、不下载、不升级、不 sync；正式 `uv run` 的外层 uv project sync 在进入 Python 前运行，可能更新 `uv.lock` metadata 或 `.venv`，因此整条 gate 不应被描述为无副作用。2026-12-04 起日常复跑采用 `uv run --frozen` 并核验 `uv.lock` 工作区/暂存区无变化；若必须使用历史 `uv run` 命令，运行前后必须检查 lock diff。无 SQL 变更；无生产代码变更。四个既有无关未跟踪文档未触碰。
