# B1 r17 偏差台账 — 2026-11-16

本台账追加 r17b/r17c 在 PREPARE 阶段暴露的偏差。不改写任何既有接受书、事实记录或包字节；效力变化以本台账与前向记录为准。

## DEV-R17-O17-SWAP

| 项 | 内容 |
|---|---|
| 类别 | 过程偏差 / 静态身份缺陷 |
| 状态 | **static_resolved（2026-11-16，r17d）**；待独立审阅 + root 接受 + PREPARE 写出 `FROZEN.json` 后 closed |
| 发现时间 | 2026-11-16，prefix PREPARE 首次生产执行 |
| 违反条款 | 计划 O17："Do not temporarily modify pgembed user files; use a private authenticated closure... first attempts a no-modification path and stops if that is impossible."；WI3 §不变量："生产不 pack/restore"；O15 "fresh closure from current bytes" |
| 事实 | r16 与 r17 的 `PYTHON-CLOSURE` 均在临时把 4 个 pgembed 源文件替换为 HEAD 字节的会话中生成。`pgembed-backup/MANIFEST.json` 的 `head_files` 等于 closure pinned 值，`user_files` 等于 durable live 值；`PGEMBED-SESSION-*.json` 记录 `during="r16_HEAD_bytes_matching_closure"`、`restored_exact=true`、`production_launch=false`；`r17b/FINAL-VERIFY-RECEIPT.json` 记录 `pgembed_user_restored=true`。 |
| 直接后果 | pinned closure 描述瞬态而非 durable 树。生产 PREPARE（无替换）在 `current_identity_capture` 阶段 fail-closed：`b1_full_dependency_drift`；启动期 `runtime_identity` 同样会对这 4 行失败。 |
| 影响的 4 个文件 | `/Users/wxl/Projects/pgembed/src/pgembed/{__init__.py,_bundle_metadata.py,base.py,errors.py}`；pinned 10489/`8a2b1852…`、18042/`a23c63fd…`、8267/`8f1e5e4f…`、3543/`1a0bb65d…`；live 10861/`36fd7afd…`、18052/`d7b98105…`、9403/`26d418b0…`、3570/`01637b37…`。 |
| 未受影响 | source750/closure46 aggregate `8ce4b750…`、23 writer 容量、ΔR=0、`m1_b1_process.py` 的 4 GiB 单点变更、R4 有界 rebind、r17c 对 7 个 lane 文件的字段释放。 |
| 处置 | r17b 包接受降为"部分有效"（见 `v25-m1-b1-r17c-blocked-2026-11-16.md` §3）；r17c PREPARE 授权已耗尽；选择 A2-H：用户把 4 文件 stash 回 HEAD，补 durable check + addendum acceptance + `r17d-release-01`；不重 pin 包内字节。**2026-11-16 更新**：用户已将 4 文件提交为 pgembed `c4ccb13`，A2-H 前提失效；Oracle 组 `E6A3B525-32EB-4972-932D-0C1A37B90F82` 2/2 lanes 裁决 C（依赖正确闭包 v2）。见 `v25-m1-b1-r17d-pgembed-ruling-2026-11-16.md`。 |
| 关闭条件 | durable check 135/135 一致、addendum 独立 review + root 接受、r17d delta 签署、r17d PREPARE 成功生成 `FROZEN.json`。**2026-11-16 更新**：改为闭包 v2（112 行，零保留漂移）、六项有界控制 C1–C6（已 PASS）、addendum 独立 review + root 接受、r17d delta 签署、r17d PREPARE 生成 `FROZEN.json`。 |
| 责任人 | 用户执行 pgembed stash；root 执行只读核验与前向文书；实现方不写 pgembed。 |

## DEV-R17-ACCEPT-SCOPE

| 项 | 内容 |
|---|---|
| 类别 | 接受范围缺口 |
| 状态 | **static_resolved（2026-11-16，r17d）**；随 DEV-R17-O17-SWAP 一并关闭 |
| 事实 | r17b root 静态接受的审阅清单第 5 项只要求 "clean production lane / reverse pins"，未包含 "closure 每一行 == durable 字节"。因此 `accepted:true` 在形式上成立，但未覆盖 launchability 的这一必要条件。 |
| 处置 | 不修改旧接受书。今后所有静态接受清单新增必审项：closure 每行 == durable 字节；外部 editable 树 pinned 路径的工作树 == 记录的 git commit；生产 lane argv/调用图不可达任何 swap/backup helper。 |
| 关闭条件 | 新的 durable addendum 接受书包含上述三项并获独立 review 通过。 |

## DEV-R17-PREPARE-BUDGET

| 项 | 内容 |
|---|---|
| 类别 | 尝试计数 |
| 事实 | r17c 的 `RUNTIME_RELEASED_FRESH278_PREFIX_PREPARE_ADMITTED` 授权被唯一一次 PREPARE 消耗（exit 1，`preflight-01`）。未写 `FROZEN.json`/`ROOT-RELEASE.json`，无 `run-01`。 |
| 处置 | 不得以相同 `--root-inputs-sha256` 重跑；`preflight-01` 永久保留。FULL1 `C01-FULL1-REPLACEMENT-02` 未消耗。r17d 必须取得新的、单独绑定的 PREPARE 授权。 |

## DEV-R17-PGEMBED-OVERPIN

| 项 | 内容 |
|---|---|
| 类别 | 设计过度绑定（根因） |
| 状态 | **static_resolved（2026-11-16，r17d）**；随 DEV-R17-O17-SWAP 一并关闭 |
| 事实 | B1 从不 `import pgembed`（`grep` 零命中），真实依赖只有 `pginstall/bin` 的 4 个原生二进制。但 `m1_b1_outer.py:217-218` 无条件把整个 editable Python 包（8 `.py` + 15 `.pyc`）写进闭包，`m1_reference_os.py:39` 把同一包写成 `fixture_sources`。因此 pgembed 的任何无关开发都会使 B1 身份失效——本次 `c4ccb13`（gnomon 增量，对 base profile 语义中性）就是这样成为阻断的。 |
| 旁证 | `postgres_server.cpython-312.pyc` 在源码字节与 mtime 均未变的情况下漂移（37116→37088），说明 pyc 字节不是源码身份的确定性函数，不宜作为身份。 |
| 处置 | 闭包 schema v2：移除 23 行 pgembed，135→112，保留 112 行零漂移；`fixture_policy().sources` 改为 4 个原生二进制身份，`validate_python` 比对逻辑不动；新增 `external_tree_pin` 与 `forbidden_module` 双重 fail-closed。六项有界控制 C1–C6 全 PASS：`r17d` 的 `RUN-R17D-CONTROLS.py`。 |
| 关闭条件 | 同 DEV-R17-O17-SWAP。 |
| 责任人 | 实现方已完成代码与离线控制；独立审阅与 root 接受由他人执行。 |
