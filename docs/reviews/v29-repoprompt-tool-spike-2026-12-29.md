# V29 × RepoPrompt 工具面 spike 报告

**日期：** 2026-12-29
**状态：** 已执行；仅在 `v29/.scratch/repoprompt-tool-spike/` 内构建；未修改 V29 生产代码、SQL、合同；不是 Gate，不构成生产验收。
**问题：** V29 缺长驻 process body 合同。能否不改 V29，先把 RepoPrompt 的 Swift 工具做成一个私有 JSON host，验证 `read_file` / `get_code_structure` / `apply_edits` 的可调用性与延迟？
**关联：** [原生工具面计划](../plans/v29-native-tool-plane-2026-12-29.md)。

---

## 0. 结论

**GO。** 三个工具都能直接复用 RepoPrompt 的 Swift 实现，通过一个不依赖 MCP transport 的 `repoprompt-tool` 进程调用：

- **catalog**：32 个 canonical tool，144,193 bytes，约 17 ms。
- **host 冷启动**（spawn + `ping`）：p50 6.9 ms，p95 7.7 ms。
- **`read_file`**（warm）：p50 0.40 ms，p95 0.53 ms。
- **`get_code_structure`**：首次约 223–235 ms（tree-sitter/grammar 初始化）；同一 host 内后续约 0.7–1.1 ms。
- **`apply_edits`**（warm）：约 0.9–2.9 ms；实际改文件成功。
- **shutdown**：约 1.3 ms。
- **RSS**：codemap 后约 22 MiB。
- **debug binary**：65.1 MiB。
- **release（2026-12-30 追加）**：52.32 MiB；spawn+ping 6.9 ms；每 run 首次 codemap **67 ms**，warm 0.78 ms；warm read 0.42 ms；warm apply_edits 1.22 ms（含 journal）。详见 §8。

**对路线选择的含义：**

1. **host-owned sidecar 成立。** 每个 run 启动一次；debug 首调付 ~230 ms codemap 初始化，release 降到 **~67 ms**，之后亚毫秒/毫秒级；不需要 V29 的长驻 process body 合同。
2. **per-call one-shot 也成立**（read/apply ~9–10 ms；codemap ~225–307 ms），但 V25 当前 `artifact_mode=executable` 明确 fail-closed，不能直接走现成 `process_invoke`；要走 V25 得先补 executable mode。
3. **in-process dylib 暂不需要。** sidecar 的 7 ms 冷启动和 1 ms 级 IPC 已经足够；dylib 的 async 桥接和崩溃风险不值得先做。

---

## 1. 环境与产物

| 项 | 值 |
|---|---|
| 主机 | macOS 26（arm64） |
| Swift | 6.3.2（swift-driver 1.148.6） |
| 源 | `~/Projects/repoprompt-ce` @ `718d614bf`，复制到 scratch |
| 生产树 | **未修改**（`repoprompt-ce` 仅有原本的 untracked investigations；V29 生产代码未改） |
| spike 根 | `v29/.scratch/repoprompt-tool-spike/`（gitignored） |
| host 源 | `repoprompt-ce/Sources/RepoPromptToolHost/main.swift`（约 460 行） |
| client | `spike_client.py` |
| fixture | `fixture/Sample.swift`、`fixture/notes.txt` |

---

## 2. 实现

### 2.1 host 形态

`repoprompt-tool` 是 scratch 内新增的 Swift executable target，三个模式：

```bash
repoprompt-tool catalog          # 输出 32 个 canonical tool 的 JSON
repoprompt-tool call             # 读一个 JSON 请求，输出一个响应
repoprompt-tool serve            # 逐行读 JSON，逐行写 JSON
```

请求：

```json
{
  "v": 1,
  "request_id": "run-1/read-1",
  "tool": "read_file",
  "arguments": {"path": "notes.txt", "start_line": 1, "limit": 3},
  "state": {"roots": ["/abs/fixture"]}
}
```

响应：

```json
{"v":1,"request_id":"run-1/read-1","status":"ok","output":"...","usage":{"wall_ms":0,"calls":1}}
```

### 2.2 三个工具的复用点

| 工具 | Swift 复用 |
|---|---|
| `read_file` | `MCPDomainCanonicalWorkspaceService.readFile` |
| `get_code_structure` | `MCPDomainCanonicalWorkspaceService.inspectCodeStructure` → `RepoPromptCodeMapCore` |
| `apply_edits` | `ApplyEditsRequestBuilder` + `ApplyEditsService(engine: .default)`；自定义 `FileEditHost` 做原子写 |

`MCPDomainCanonicalWorkspaceService` 通过 `DomainCanonicalWorkspaceAdapter` 注入 roots/prompt/selection；host 不启动 MCP server，也没有 agent/oracle/provider。

### 2.3 scratch-only 适配（生产不能照搬）

1. **最小 `Package.swift`**：只保留 `RepoPromptDomainRuntime`、`RepoPromptCodeMapCore`、`RepoPromptShared`、`RepoPromptAIContracts`、`RepoPromptWorkspaceCore`、`RepoPromptC`、`RepoPromptRegexCore` 等依赖；去掉 App/UI/Sentry/Sparkle/agent/provider 目标。完整原清单备份为 `Package.full.swift`。
2. **tree-sitter vendoring**：GitHub git fetch 在当前网络下频繁超时（`RPC failed` / `bad pack header`）。改为从 codeload 下载 exact tag 的源码到 `vendor/`，并用 `.package(path:)`；`swift-tree-sitter` 的 tree-sitter 运行时也改为 path。版本仍按原 `Package.resolved` 固定。
3. **remote protocol stub**：`RepoPromptShared/RemoteProtocolExports.swift` 的 `@_exported import RepoPromptRemoteProtocol` 会触发 Iroh xcframework 下载；三个工具不使用它，spike 中置空。
4. **自定义 `FileEditHost`**：没有复用 `MCPDomainMutationCommitContext`/production mutation journal；只做基本 path 检查和 `Data.write(.atomic)`。
5. **synthetic state**：每个请求构造一个临时 workspace/context UUID；没有持久 selection/prompt。

---

## 3. 测量

### 3.1 主结果

| 指标 | 结果 |
|---|---|
| catalog | 32 tools / 144,193 bytes / 17.1 ms；两次运行字节一致，SHA-256 `9f016927…20a16f` |
| serve 冷启动（spawn + ping） | p50 6.9 ms；p95 7.7 ms；max 7.7 ms（10 次） |
| one-shot `call` ping | p50 7.8 ms；p95 8.6 ms（10 次） |
| `read_file` warm | p50 0.40 ms；p95 0.53 ms（3×20 次） |
| `read_file` one-shot | 8.8–16.2 ms |
| `get_code_structure` 首次 | 223–235 ms（3 个新 host） |
| `get_code_structure` warm | 0.7–1.1 ms（同一 host 后续 4 次） |
| `get_code_structure` one-shot | 224.6–307.2 ms（5 次） |
| `apply_edits` warm | 0.86–2.91 ms（3 次） |
| `apply_edits` one-shot | 9.3–10.0 ms（5 次） |
| shutdown | 1.28–1.30 ms |
| RSS after codemap | 22.3 MiB |
| debug binary | 65.1 MiB |

**读法：** `ping` 的 7 ms 只代表进程 + Swift runtime 起来；codemap 的 ~230 ms 是真正的首次重初始化（tree-sitter grammar）。sidecar 每 run 付一次 230 ms；one-shot 每次 codemap 都付。

### 3.2 实际输出

`get_code_structure` on `Sample.swift`（medium）：

```json
{
  "backend": "headless",
  "files": [{
    "language": "swift",
    "path": ".../fixture/Sample.swift",
    "signatures": "Classes:\n  - Greeter\n    Methods:\n      - L6: func greeting() -> String\n    Properties:\n      - let name: String\n  - Counter\n    Methods:\n      - L18: func increment()\n    Properties:\n      - private(set) var value\n\nFunctions:\n  - L11: func add(_ a: Int, _ b: Int) -> Int"
  }],
  "updates_pending": false
}
```

`apply_edits`（`search=beta` → `replace=BETA`）返回 `status=success`、`edits_applied=1`、`lines_changed=1`，文件内容实际变为 `alpha\nBETA\ngamma\n`。

### 3.3 负例

| 请求 | 结果 |
|---|---|
| `read_file` `/etc/passwd` | `status=error`，`code=path_outside_root` |
| `apply_edits` `../escape.txt` | `status=error`，`code=path_outside_root` |
| 未知工具 | `status=error`，`code=unsupported` |
| 不存在的文件 | `status=error`，`code=tool_error`，`invalidParams(...POSIX 2...)` |
| `apply_edits` search 不存在 | `status=error`，`code=tool_error`，`invalidParams("search block not found")` |

---

## 4. 非声明

- 第 3 节只测了 **debug** 构建；release 见 §8.1。
- 只测了一个小 fixture；没有大仓库、二进制文件、超长行、ignore 规则、软链竞态、并发写、跨进程 crash。
- 第 3 节没有输出上限/截断/分页；加固见 §8.2。
- 没有 V29 集成：没有 `tool_call`、pin、receipt、审批、workspace state；journal 是 §8.3 的 spike-local 实现。
- 没有复用 RepoPrompt 的 mutation capability/journal；`FileEditHost` 与 §8.3 的 journal 都是 spike 实现。
- 没有 MCP transport；但 `RepoPromptDomainRuntime` 仍链接 MCP 的 `Value` 类型模块。
- 没有验证 `apply_edits` 的 undo/inverse、并发冲突、partial batch 语义。

---

## 5. 对 V29 的 implications

1. **选 host-owned sidecar 作为生产形态**：每 run 起停；由 `NativeServiceExecutor` 管理（不是 `ProviderGateway`）；私有 line-JSON。需要 `native_service` body/executor + runtime binding 合同（Oracle 2026-12-30），但不是独立 provider plane。
2. **V25 one-shot 不是现成路线**：`v25-process/src/profile.rs:260` 对 executable mode fail-closed；要走它必须先补 verified-fd executable mode，成本高于 sidecar。
3. **catalog 可直接生成**：32 个定义、schema、capability、admission class 都在 Swift 侧；V29 只需 pin digest 并过滤到实际实现的工具。
4. **状态必须留在 V29**：sidecar 只吃 roots/prompt/selection 快照；`manage_selection`/`prompt` 用 V29 host-side SQL，不要塞进 sidecar。
5. **预算要自己定**：V25 的 64 KiB/350 ms 不适用；建议 sidecar 侧 256 KiB/30 s，显式 `truncated`。

---

## 6. 下一步

1. ~~release 构建/复测~~ → §8.1 已完成。
2. ~~输出上限/截断/deadline~~ → §8.2 已完成；并发仍明确为串行。
3. ~~大仓库 codemap~~ → §8.1 已完成（3 文件 / 27 文件目录）。
4. ~~pre/post hash + journal~~ → §8.3 已完成。
5. 决定 sidecar vs dylib：release 数据仍支持 **sidecar 先上**；dylib 只留作后续优化。

---

## 7. 复现命令

```bash
cd v29/.scratch/repoprompt-tool-spike/repoprompt-ce
swift build --product repoprompt-tool -c debug --skip-update

cd ..
./repoprompt-ce/.build/debug/repoprompt-tool catalog | python3 -m json.tool | head
python3 spike_client.py \
  --binary ./repoprompt-ce/.build/debug/repoprompt-tool \
  --fixture ./fixture \
  --runs 3 --calls 20 \
  --json-out /tmp/rp-spike.json
```


---

## 8. 后续：release / 协议加固 / journal（2026-12-30）

> 本节由三个独立子代理在 scratch 内完成；生产 `repoprompt-ce` 与 `v29/**` 未修改，无 git commit。

### 8.1 Release 构建与大仓库 benchmark

**构建：** `swift build --product repoprompt-tool -c release --skip-update`，exit 0，SwiftPM 165.79 s；二进制 **52.32 MiB**（54,866,016 B，sha256 `57cbff15…5eba6db4`），debug 65.1 MiB（0.80×）。

| 指标（release） | 结果 |
|---|---|
| catalog | 32 tools / 144,193 B / p50 9.4 ms；sha256 与 debug 相同 |
| serve 冷启动（spawn+ping，n=10） | p50 **6.89 ms**，p95 7.33 ms |
| spawn → 首次 codemap（n=5） | p50 **67.4 ms**，max 79.1 ms |
| 同 host 首次 codemap | **67.5 ms** |
| 同 host 后续 codemap | p50 **0.78 ms**（p95 4.33 ms 单离群） |
| warm `read_file`（n=50） | p50 **0.42 ms**，p95 0.73 ms |
| warm `apply_edits`（n=5） | p50 **0.52 ms**，p95 0.93 ms |
| one-shot call（ping/read/codemap/edit） | p50 6.8 / 8.9 / **70.0** / 8.3 ms |
| 大仓库 3 文件 codemap（59.3 KB Python） | first p50 **25.7 ms**，warm p50 **15.5 ms** |
| 大仓库目录 `v29/runtime`（27 文件） | **170.1 ms**，89,853 B，5/5 ok |
| RSS after codemap | 22.16 MiB |
| shutdown | p50 1.28 ms |

**冷启动语义（关键）：**

| 路径 | release | 含义 |
|---|---|---|
| spawn → ping | 6.9 ms | 进程 + Swift runtime；不含 codemap |
| spawn → 首次 codemap | 67.4 ms | 进程启动与首请求重叠 |
| ping 后首次 codemap | 67.5 ms | 纯 grammar 初始化 |
| 同 host 第二次起 | 0.78 ms | 已初始化 |

release 把 debug 的首次 codemap 223–235 ms 压到 ~67 ms；成本与 grammar 有关（Swift +67 ms，Python +10 ms）。**这笔钱每 run 付一次，不是每次调用。**

### 8.2 协议加固：limits / truncation / deadline

二进制 54,886,192 B（sha256 `64add63d…fcf69`）；`hardening_client.py` **79/79**，连续 3 次 exit 0；`spike_client.py` 仍 exit 0；catalog 字节/hash 不变。

- **`usage.wall_ms` 修复**：现在覆盖 `handle` 到截断后的整个 dispatch；整毫秒，亚毫秒调用仍可能为 0。
- **`limits`**：`max_output_bytes` 默认 256 KiB / 上限 4 MiB；`timeout_ms` 默认 30 s / 上限 120 s；非法值 `invalid_limits`（reject，不静默 clamp）。
- **显式截断**：`read_file` 按 UTF-8 边界截断（1,080,000 B → 65,536 B；边界 65,546 → 65,545）；`get_code_structure` 保持合法 JSON，丢尾部 files 再收缩 signatures（13,784 → 2,344 B，6→1 files）；`apply_edits` 先完成编辑，再丢 `diff/outcomes/note/stats`（4,646 → 237 B）。三者都带 `truncated/bytes_returned/bytes_total`，无静默截断。
- **deadline**：`__sleep 5000` + `timeout_ms=100` → `error.code=timeout`，响应 110 ms，flush 后 **exit 3 @ 112 ms**。超时即杀 host，避免迟到的 Swift task 污染下一条响应。
- **cancel 语义**：host 严格串行，无 control channel；客户端取消 = 关 stdin / kill。这是 spike 边界，不是生产 cancel。
- **限制**：cap 只限响应，不减读盘/解析成本（1 MiB read 仍 ~47 ms）；caps 低于最小骨架时无法再缩；timeout 不协作取消。

### 8.3 `apply_edits` pre/post hash + journal

二进制 54,939,744 B（sha256 `ea2d417a…6da8b0`）；`journal_client.py` **58/58**；`hardening_client.py` 79/79；`spike_client.py` exit 0。

- **identity**：`arguments.operation_id` → `request_id` → `missing_operation_id`；journal 文件名是 `sha256(operation_id).json`。
- **journal dir**：`state.journal_dir`（绝对/相对）→ 默认 `<first root>/.repoprompt-tool-journal`；目录 0700、文件 0600；record 用 temp → fsync → rename。
- **record 14 键**：`v/operation_id/request_id/path/args_sha256/pre_sha256/post_sha256/bytes_before/bytes_after/status/result/error/created_at/updated_at`；`result` 是未截断输出。
- **flow**：`prepared` → edit → `applied`；失败写 `failed`。`applied` + current==post → replay，不动文件；`prepared` + current==post → 补 applied 后 replay；current==pre → 重试；否则 `file_changed`；path/args 不同 → `journal_conflict`。
- **响应位置**：7 个 journal 元数据放在 **response envelope 的 `journal` 对象**，不放进 `output`。原因是 hardening 测试把 `output` 的 cap 字节数钉死（放 core 会 631/634 B > 600 cap）。V29 的 `NativeToolGateway` 应把 envelope `journal` 抬进 receipt，而不是给模型看。
- **延迟**：warm `apply_edits` 0.52 → **1.22 ms p50**（读 + 两次 journal 写）；首次 11.0 ms；replay 0.33 ms。
- **限制**：edit 与 journal 不是同一事务；无锁/无 GC；stored result 未 cap；崩溃在“edit 完成、applied 未写”窗口会留下 `prepared` + `post_sha256:null`，下次 `file_changed`，需要 unknown/reconcile；`journal_write_failed` 可能发生在文件已改之后，V29 必须按 unknown 处理，不能当失败重试。

### 8.4 更新后的结论

1. **Sidecar 生产形态成立。** release 首 codemap ~67 ms/run，warm ~0.8 ms；read ~0.4 ms；apply ~1.2 ms（含 journal）；RSS ~22 MiB。
2. **V25 one-shot 仍不是现成路线。** executable mode fail-closed；sidecar 是当前唯一低摩擦路径。
3. **协议层已具备 V29 需要的三件基础**：catalog/schema、显式输出预算、deadline、写前/写后 hash + journal。
4. **还缺 V29 侧集成**：tool catalog/pin、`NativeToolGateway`、workspace state schema、审批/回执、journal→receipt 映射。下一步进 P1，不再改 Swift 工具语义。

**产物：**

- `bench-release.md` / `bench-release.json`
- `hardening-report.md` / `hardening-results*.json`
- `journal-report.md` / `journal-results*.json`
- 全部在 `v29/.scratch/repoprompt-tool-spike/`。
