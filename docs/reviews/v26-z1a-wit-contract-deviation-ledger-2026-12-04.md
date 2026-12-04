# v26-Z1a WIT contract — deviation ledger

更新：2026-12-04。状态：正式 gate 当前 **PASS / exit 0**。本台账只登记偏差与证据边界，不改变合同语义。

| ID | 偏差 / 边界 | 状态 / 处理 |
|---|---|---|
| DEV-Z1A-1 | 探针采用 modern standard32/`cm32p2`，历史 spike glue 使用 legacy export 名 | OPEN_FUTURE；C1 必须裁决生产 glue 是否强制 standard32/reject legacy |
| DEV-Z1A-2 | `wasm-tools component targets` 对额外 export 仍 exit 0，不是封闭 schema equality | OPEN_FUTURE；C1 装载层必须枚举 component type 并精确拒绝未知 export/import |
| DEV-Z1A-3 | post-return no-op 仅适用于 fresh-instance spike | OPEN_FUTURE；生产 allocator/post-return 合同归 C1/C2 |
| DEV-Z1A-4 | 保留字扫描是严格 substring、fail-closed 口径 | OPEN_OWNER；协调者/owner 需确认误伤可接受，或在合同升版时调整 |
| DEV-Z1A-5 | ABI 实测只覆盖锁定 wasm-tools、guest export/lift 方向与手写 spike component | RECORDED；不得泛化到 guest import/lower、其他 ABI 方向或未来工具链 |
| ENV-Z1A-1 | `host_probe` 是 Mach-O 本机构建缓存，不参与 digest | RECORDED；根 `.gitignore` 精确忽略该文件，证据保留为 `host-probe.json` |
| ENV-Z1A-2 | `build-log.json` 是 digest 输入且含 Homebrew 绝对路径事实 | RECORDED；路径是 Z0 本机锁定环境的一部分，不代表可迁移安装布局 |

补充：`digest-manifest.json` 是生成输出，不是自身输入；其 `aggregate_sha256` 是对 24 个输入文件逐文件 sha256 后再聚合。不得用刷新 digest 的方式掩盖字节漂移；若漂移，先定位根因。
