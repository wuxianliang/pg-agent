# B1 r17c prefix release-delta 接受（root 已签署）— 2026-11-16

**状态：`ACCEPTED`（root 签署，仅静态释放）。`accepted=true`、`production_authorized=false`、`b1_acceptance=false`、`m1_complete=false`。**
**本签署只把 prefix lane 的 7 个 live 文件从静态 PENDING 释放为 PREPARE 准入；不授权 launch、不发行 root run release、不启动 PG、不消耗 FULL1 机会。**
签署人：root（本会话）。签署时间：2026-11-16T08:26:33Z。签署依据：Oracle 裁决组 `3BE12FBB-3265-4BAB-98E8-01847D9B5286`（2/2 lanes completed）的 A 项；签署前已完成窄范围独立 review（会话 `246B3208-B38E-4435-A5FE-9D16A8750D96`，engineer/grok-4.7-build-fast-xhigh，verdict `ACCEPTED`，`blocking=[]`）。

## 1. 裁决来源：只采用 1/2 lane

| 项 | 值 |
|---|---|
| Oracle group | `779E573E-59AD-4BE0-9F8C-A1483A78CC93`（mode=`plan`，2 lanes） |
| Lane 1（primary） | `claude-opus-5-5`，`completed`，167s，裁决 **A′：staged, preservation-backed release deltas** |
| Lane 2（additional） | `kimi-code-plan-cn/k3.1-pro`，**`cancelled`**（3016s，error code `cancelled`）；turn status `partial_failure` |
| 一致性声明 | 本接受**只**基于 lane 1。**不宣称两路一致**，不把 lane 2 的取消当作赞同或否决 |

Lane 1 的关键裁决：

1. 就地修改 `lanes/<lane>/`，先把原始字节保存到新的前向 revision（`r17c-release-01/superseded/`），使 r17b index 的 33,459 行仍可逐行验证。
2. 一次只释放一个 lane：FULL1/FULL2 的 authority 字段依赖尚不存在的 prefix `predecessor_audit` 与 root prefix acceptance，因此本次只释放 prefix。
3. 否决 B（整树复制 459 MB）：`cwd`、`guardian_root`、owner-home、HOME/XDG 都是 r17 绝对路径，复制树不自治，且吃掉 13 GiB 门所需的余量。
4. 任何方案都必须同步 validator 内嵌的 spec sha，因此必须显式记录 validator amendment，并证明只改 pin 字面量。

## 2. 已渲染的候选（仅 prefix，7 个文件）

| 文件 | before（size / sha256） | after（size / sha256） | 变更点 |
|---|---:|---:|---:|
| `LITERAL-SPEC.json` | 107724 / `0a3c04d9078f…` | 107776 / `66928f8baaa5…` | 2 |
| `ROOT-OWNED-VALIDATION.py` | 15840 / `052e6dcf7485…` | 15840 / `175220009099…` | line 52 |
| `ROOT-OWNER-LAUNCH.json` | 1198 / `5941f88f6c74…` | 1198 / `9e3176bb3884…` | 1 |
| `RESERVE-ADMISSION.json` | 2099 / `85400a1c4ae9…` | 2066 / `8ff3b9c4b697…` | 5 |
| `ROOT-CANDIDATE-RELEASE.json` | 1983 / `a4f7a3c43e19…` | 1979 / `b54eadb26d18…` | 4 |
| `LANE-RELEASE-FIELD-CONTRACT.json` | 2036 / `a017bd284b08…` | 2032 / `db9180935d6a…` | 8 |
| `UPSTREAM-INPUTS.json` | 3558 / `a1fbea4bf28b…` | 3554 / `d38f445459c1…` | 10 |

- `LITERAL-SPEC.json`：`status` → `RUNTIME_RELEASED_FRESH278_PREFIX_PREPARE_ADMITTED`；`execution_state` → `UNRUN; RELEASED_BY_ROOT_DELTA_ACCEPTANCE; PRODUCTION_NOT_AUTHORIZED`。仅这两个 leaf 变化。
- `ROOT-OWNED-VALIDATION.py`：仅第 52 行 `checked_pin` 的 `size`+`sha256` 同步；行数不变；把 pin 字面量归一化后与原件逐字节相等。先例：`RUN-CONTROLS.py` 的 `prepare_copy()` 本来就重写同一行。
- `ROOT-OWNER-LAUNCH.json`：仅 `root_owned_validation` 的 pin 同步（**裁决表之外的发现**，见 §4）。
- `RESERVE-ADMISSION.json`：`accepted`、`independently_accepted`、`method_adopted_by_root`、`root_package_acceptance` → `true`；`stage` → `prelaunch`。`R_unmaterialized=183300096 = payload 168787968 + metadata 14512128` 不变。
- `ROOT-CANDIDATE-RELEASE.json`：`independent_acceptance`、`root_acceptance`、`root_final_candidate_release`、`source_finalization_authorized` → `true`。
- `LANE-RELEASE-FIELD-CONTRACT.json`：`current_controls_independently_accepted`、`R4_named_function_rebind_independently_accepted`、`root_final_candidate_release`、`root_run_release` → `true`；同步 reserve/candidate pin。`predecessor_independently_accepted` 保持 `false`（prefix 无 predecessor，validator 对该 lane 跳过该检查）。
- `UPSTREAM-INPUTS.json`：同上四个布尔 → `true`；同步 reserve/candidate/lane-contract pin。`package_manifest_sha256` 不变。

## 3. 已执行的静态验证（全部实跑）

| # | 检查 | 结果 |
|---:|---|---|
| 1 | 7 份 preserved copy 与 r17b index 行逐字节一致（size/sha256/mode） | 7/7 |
| 2 | 7 个 live 文件与 delta `after` pin 一致，mode 0600 | 7/7 |
| 3 | `json_pointer_changes` 穷尽（before→after 即 live 字节） | 6 个 JSON 全部穷尽 |
| 4 | validator 归一化后与原件相等；仅 1 行变化；行数不变 | 通过 |
| 5 | `'PENDING' not in json.dumps(upstream)` 且 `not in json.dumps(active_spec)`（PREPARE:66 原断言） | 通过 |
| 6 | validator 的 `checked_pin(spec)` 在 live 字节上解析；reserve→candidate→lane-contract→upstream DAG 全部解析 | 通过 |
| 7 | 未变更 index 行重新哈希 | **33452/33452**，0 bad；superseded = 7 |
| 8 | 除 `superseded/`、delta、本文件外无其它写入 | 通过 |

补充事实：

- 排练差分：production vs `controls/rehearsal/lanes/prefix/*` 共 17 个 leaf 差异，语义差异只有 `/status` 与 `/execution_state`；其余为 `rehearsal_only`、`R17_OFFLINE_REHEARSAL` 与排练绝对路径。**没有**从排练复制 `rehearsal_only=true`、`production_authorized=true`、recipe 字节或 capacity acceptance pin。
- 跨 lane pin：无。各 lane validator 只 pin 自己的 spec；prefix/full2 里出现的 `lanes/full1/` 路径全在 `original_campaign_history`（`active_spec` 之外）。
- 新鲜度：`lanes/{prefix,full1,full2}/run-01` 均不存在；`guardian_root` 的 parent 不存在；`owner-home` 存在。
- 环境：PREPARE 与 validator 都要求 `dict(os.environ)==spec['environment']`（13 个键）；launch 必须用完全一致的环境，不能继承交互 shell。
- `PREPARE.py` 不写 `LITERAL-SPEC.json`（只写 `preflight-NN/`、`FROZEN.json`、`ROOT-RELEASE.json`），因此本次释放不需要 re-seal。
- `STAGE-RESULT.json`、`INSTANTIATE-CARRIER-COMMAND.json` 内的 PENDING 字符串不是 PREPARE 的输入；未改动，由本 delta 取代其静态语义。

## 4. 与 lane 1 裁决的偏差（需 root 明示接受或否决）

1. **7 个文件而不是 6 个。** `lanes/prefix/ROOT-OWNER-LAUNCH.json` pin 了 validator 的 size/sha256；不改它则包内 pin 自相矛盾。它是纯 pin 变更、无消费者（只有 index 与 HANDOFF 引用其自身字节）。因此 prefix 的 superseded 行是 7 行，不是 6 行；若三个 lane 各自释放，总数是 21 行而不是 18 行。
2. **capacity acceptance pin 指向 proposal。** `RESERVE-ADMISSION.acceptance` pin 的 `FORWARD-CAPACITY-ACCEPTANCE-R17-REVIEW.json` 自身写着 `proposal_only=true`、`independently_accepted=false`。本 delta **没有**改写该提案，而是用 §2 的四个布尔 + 本接受书表达“root 采纳”；权威链为 `v25-m1-b1-root-forward-capacity-acceptance-2026-11-15.md` + r17b 静态接受（独立会话 `88BE642D-A508-46D5-BAD7-7C3C8C935C78`）。审阅者若认为该 pin 必须改指新的接受工件，请否决本条。
3. **`root_package_acceptance=true`。** 该字段无消费者，排练副本也保持 `false`；本 delta 依 r17b root 静态接受置 `true`。若认为属于过度声明，请否决并回退为 `false`（不影响任何断言）。

### §4 处置（root，2026-11-16）

| # | 处置 | 约束与理由 |
|---:|---|---|
| 1 | **accept** | 以实际 7 路径集合为准。`ROOT-OWNER-LAUNCH.json` 只允许改 `root_owned_validation` 的 pin；独立 review 已确认除此之外无字段变化，validator 184 行不变、归一化后与原件逐字节相等。 |
| 2 | **accept，但不得声称门已满足** | 采纳由四个布尔、`stage=prelaunch`、本接受书与 `authority_basis` 的 r17b 静态接受书 pin 表达。提案仍是 `proposal_only=true`，仅作历史引用；R_unmaterialized 保持 `183300096 = 168787968 + 14512128`。**这不是空间门或 launch 门已通过的声明。** |
| 3 | **accept，仅限静态包接受** | `root_package_acceptance=true` 只表示接受 r17b 基线叠加本次 7 文件 delta；必须 pin r17b 接受书 JSON 的 sha256 `50f005ed7868ce9fd485ed9df9027c7545177147219fc0372d07d0870770f771`（15083B）。不得连带修改 `production_authorized`、`b1_acceptance`、`m1_complete`。 |

## 5. 不授权范围

本候选**不**授权：PREPARE 运行、fresh278 prefix 执行、root release 发行、carrier/launchd 安装、PG 启动、FULL1/FULL2、`B1-RELEASE-RECEIPT.json`、M1 完成、Git 提交或推送。唯一的 FULL1 机会 `C01-FULL1-REPLACEMENT-02` 仍未消费。

## 6. 空间观察（不是 launch gate 的替代）

渲染时 `statvfs`：`free_bytes=24334159872`，`F−R=24150859776`，相对 `start_free_bytes=13958643712` 余量 `10192216064`。这是观察值，不是授权；launch 时仍由 `ROOT-OWNED-VALIDATION.py` 现场重查。

## 7. 签署记录（root 已完成）

1. 本文顶部状态已改为 `ACCEPTED`，并写下签署人、时间与 §4 逐条处置。
2. 已新建 `r17c-release-01/ROOT-RELEASE-ACCEPTANCE.json`：pin 本文终版 sha256、delta `57ca8e14b16580dd6c64fee4ca00d1d0dafa51980486741ea7d401e689d3ae94`（25673B）、7 个 `after` 的 size/sha256/mode、7 行 superseded 的 index/preserved 三元组、r17b 静态接受书 JSON（15083B / `50f005ed7868ce9fd485ed9df9027c7545177147219fc0372d07d0870770f771`）以及 §4 三条处置。
3. delta 本体未改；`RUNTIME-DELTA-2-PREFIX.json` 的 `root_release_acceptance` 保持 `null`，由第 2 步的独立工件承接签署，避免循环 pin。
4. 签署后**仍不**自动获得 launch 授权；prefix 的 root run release 是另一次显式动作，签发前必须重新测量空间并 pin 本次 PREPARE 产物。

## 8. 独立审阅转录

| 项 | 值 |
|---|---|
| 会话 | `246B3208-B38E-4435-A5FE-9D16A8750D96`（`r17c prefix release review`） |
| 角色/模型 | engineer · `grok-4.7-build-fast-xhigh` |
| verdict | `ACCEPTED` |
| blocking | `[]` |
| 范围 | superseded 7 行、live before→after 语义 diff、validator 第 52 行、§4 三项、生产门未动 |
| 复核结果 | 33452/33452 行重算一致（mismatch 0、missing 0）；7 份 preserved 与 index 一致；6 个 JSON 叶差异穷尽；validator 归一化后逐字节相等且 184 行不变；full1/full2 仍 PENDING；三 lane 无 run-01 |
| 写入行为 | 未写任何字节、未签署、未运行 PREPARE/launch |

审阅方结论原文（摘要）：`verdict: ACCEPTED`、`blocking: []`、不是 `REQUIRES_FORWARD_REVISION`。root 另行独立重算 7 个 live pin、7 份 preserved、delta sha256 与 33452 行 index，结果与审阅一致。
