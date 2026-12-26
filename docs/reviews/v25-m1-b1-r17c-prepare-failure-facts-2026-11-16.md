# B1 r17c prefix PREPARE 失败事实记录 — 2026-11-16

**状态：`PREPARE_FAILED_BEFORE_FROZEN`。`launch=false`、`run-01=false`、`PG=false`、`carrier=false`、`FULL1 机会未消耗`、`B1 未 release`。**
**这是事实记录，不是接受、不是失败分类裁决、不是重试授权。**

## 1. 已执行动作

r17c prefix release-delta 由 root 签署（`r17c-release-01/ROOT-RELEASE-ACCEPTANCE.json`，15258B / `adfb03af0b5d193757a3f489b1ca81002d0433dc51b5d9b95a0ba91b08391345`；接受书终版 10835B / `da468402233c76e083b933829052d7bd8c157128b86b29800c135675dc6d8f55`），随后执行唯一一次 prefix PREPARE。

| 项 | 值 |
|---|---|
| cwd | worktree 根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` |
| 解释器 | `/Users/wxl/Projects/pg-agent/.venv/bin/python` |
| argv | `lanes/prefix/PREPARE.py --root-inputs-sha256 d38f445459c122bcf40d8e4cbe91e1668ca1e2f45601cf5d064ee5880362e349` |
| env | spec 的 14 键（HOME/LANG/LC_ALL/PATH/PYTHONDONTWRITEBYTECODE/PYTHONHASHSEED/TMPDIR/UV_NO_ENV_FILE/UV_NO_SYNC/UV_OFFLINE/XDG_*3/__CF_USER_TEXT_ENCODING），`env -i` 构造 |
| 退出码 | **1** |
| 失败阶段 | `current_identity_capture`（已打印 `free_bytes=23958712320`） |
| 首个错误 | `ValueError: b1_full_dependency_drift` |

调用栈：`PREPARE.py:137 B1Inputs.capture` → `m1_b1_identity.py:346 full_python_identity` → `m1_b1_outer.py:414 runtime_identity` → `closure_read` → `need(...)`。即 Python closure pin 与**当前 durable 字节**逐行比较失败。

授权链说明（不改变上述事实）：Oracle 组 `3BE12FBB-3265-4BAB-98E8-01847D9B5286` 裁决 B 把签署后的 PREPARE 定为独立显式动作。r17c 签署把 `LANE-RELEASE-FIELD-CONTRACT.root_run_release` 与 `ROOT-CANDIDATE-RELEASE.root_final_candidate_release` 置为 true（静态 root release）；root 随后以独立动作调用这唯一一次 PREPARE。该授权现已消耗，不得用相同 `--root-inputs-sha256` 重跑。

## 2. 漂移事实（135 行 closure，4 行不一致）

closure：`lanes/../qualification/PYTHON-CLOSURE-R17.json`，25793B / `7b5db8511f257e729dba2fc912b439c1a8984ba11cfee5375b9c22a39f12f39c`。
漂移文件均在同一外部 editable 源树 `/Users/wxl/Projects/pgembed/src/pgembed/`：

| 文件 | pinned（closure / r16 HEAD） | live（durable user WIP） |
|---|---|---|
| `__init__.py` | 10489 / `8a2b1852baa5ea3ec89b4384a3965f98b77ed7ca9d2dcbd248e88f390a09279f` | 10861 / `36fd7afd621d81b9f2dc58882c2095174f3fd418700e44994801b12d074f732e` |
| `_bundle_metadata.py` | 18042 / `a23c63fd229a22897f5d69a7d63d037bc9611d8323c076c278b6b23fd3e04b51` | 18052 / `d7b98105f217fc4badffa967a198b0ddf02046367e732c8ad7fe298a2e303baf` |
| `base.py` | 8267 / `8f1e5e4f48f782336da838df6799714b796b745a0e44d999f32924caa9b931d9` | 9403 / `26d418b0d4574ec661d1a510a132d1183b97d6e40af56cc8ff035d81fdde5259` |
| `errors.py` | 3543 / `1a0bb65db48f96b885a7e7b21c1b614616ccb965cc940910b41f665e0bbf2e4c` | 3570 / `01637b373d5abe6edfb2df6eeb027e368afa697ff78898568d25aa9623505d29` |

其余 131 行（含 40 个 pgembed pyc 与 venv/site 启动集）一致。live 文件 `ctime=2026-11-16 13:59:19`，mtime 为 2026-11-15 23:43 至 2026-11-16 00:01；`/Users/wxl/Projects/pgembed` 的 `git status` 对这 4 个文件显示 `M`（未提交）。

## 3. 漂移来源证据：closure 是在临时替换 HEAD 字节的会话中生成的

- `r17-wi3-rss4gib-01/pgembed-backup/MANIFEST.json`：`format=r17.pgembed-backup.v1`；`head_files` 正是 closure 的 4 个 pinned 值；`user_files` 正是当前 live 值；`note="Only four source files are temporarily replaced during each offline session; user bytes and mtimes are restored in finally."`；`git_mutation=false`。
- `r17-wi3-rss4gib-01/controls/PGEMBED-SESSION-preflight-{prefix,full1,full2}-01.json` 与 `...-qualification-04.json`：`during="r16_HEAD_bytes_matching_closure"`、`restored_exact=true`、`production_launch=false`、`error=null`；`before` 与 `after` 都是当前 live 值。
- `r17b-wi3-rss4gib-01/FINAL-VERIFY-RECEIPT.json` 含 `"pgembed_user_restored":true`。
- `r16-wi3-production-lane-overlay-01/PYTHON-CLOSURE-R16.json` 对同样 4 个文件 pin 的也是 HEAD 值；r16 的 `run-01` 曾实际启动（owner/guardian 存在），说明当时 live 树处于被替换状态；本次恢复发生在 `ctime=13:59:19`。

结论（事实层面）：**pinned closure 描述的是临时替换态，不是 durable 树**。`full_python_identity` 在生产 PREPARE（无替换）下必然失败；同理，`full_entry_argv` 的启动期 `runtime_identity` 也会对同一 4 行失败。

## 4. 与既有裁决的冲突

- 计划 O17（本工作区已接受）：**"Do not temporarily modify pgembed user files; use a private authenticated closure... This implementation first attempts a no-modification path and stops if that is impossible."** 实际实现执行了临时替换。
- 计划 O15：要求 "generate a new r17 closure receipt from **current bytes**"；若 "current" 指 durable live 字节，则本 closure 不是有效的新身份。
- WI3 计划 §不变量："生产不 pack/restore"。本 closure 只能靠生产期替换才可满足。
- r17b root 静态接受（`accepted:true`）的审阅清单第 5 项只要求 "clean production lane / reverse pins"，未检查 "closure == durable live bytes"；该接受范围本身未覆盖此缺陷。

## 5. 本次 PREPARE 实际写入与未写入

已创建 `lanes/prefix/preflight-01/`（0700），内含 `PREFLIGHT-PROCESS-IDENTITY.json`、`GIT-BEFORE.json`、`GIT-BEFORE.porcelain.raw`、`OS-GUARD-PREFLIGHT.json`、`PROCESSES-BEFORE.raw`、`PROCESSES-BEFORE.stderr`、`PREPARED-CACHE-BEFORE.json`、`TOOLS-BEFORE.json`、`UPSTREAM-ACCEPTANCES.json`、`ARGV-SCANNER-PREFLIGHT.json`。

**未**写入：`FROZEN.json`、`ROOT-RELEASE.json`、`run-01/`、任何 carrier/launchd/plist；**未**启动 PG、provider、guardian、worker；**未**消耗 FULL1 `C01-FULL1-REPLACEMENT-02`；**未**修改 pgembed 用户文件；**未**修改 r17c delta 或 7 个 live lane 文件；**未**写 Git。

## 6. 处置边界

- 本文件只记录事实；不授权重试、不授权第二个 PREPARE、不授权替换 pgembed、不授权 launch。
- 失败 preflight 保留，不删除、不改写。
- 下一步（前向修订或 BLOCKED）须由 root 依 Oracle 裁决执行；任何 closure 重生成都必须基于 durable 字节并重新走独立 review + root 接受。
