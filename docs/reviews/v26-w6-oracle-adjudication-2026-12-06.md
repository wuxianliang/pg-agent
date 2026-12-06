# v26 W6 Oracle 语义裁决记录

日期：2026-12-06 · 范围：W6 canonical string encoding 的实施期语义冲突 · 结论：采用 resolved implicit/explicit UTF-8，保持全部负例与封闭 option 检查

## 1. 问题

计划 `docs/plans/v26-w6-multilang-body-plan-2026-12-06.md` §5.2 曾要求 lifted step 的 canonical options 字面包含 `CanonicalOption::UTF8`、Memory、Realloc、PostReturn。只读 parser 探针发现真实 `wasm-tools 1.263.0` 对 UTF-8 省略 encoding option，因此 literal-token 检查会误拒本应合规的 component。

选择：A，允许无 encoding option 作为规范默认 UTF-8；B，强制显式 UTF8 并把当前构建标为 missing。owner 已将此类语义取舍交 Oracle。

## 2. 证据与裁决

- `v26/contracts/abi-lock-v0.md:44-53` 要求 UTF-8，但不要求字面 token 必须出现。
- wasmparser 0.246.2 `src/readers/component/canonicals.rs:450-464` 分别解析 UTF8/UTF16/CompactUTF16 及 Memory/Realloc/PostReturn/Async/Callback。
- Orchestrate 只读探针 session `C3717846-9397-4029-99A2-D90B427B47F7` 观察到真实 lift options 无显式 UTF8，并指出 ABI 默认 UTF-8 与完整 type index space 的实施陷阱。
- Oracle group `9BACDF43-FDED-4AE8-8FFE-29A357381354`，两条 lane 均选择 A。完整导出：`prompt-exports/oracle-plan-2026-12-06-172203-new-chat-0faaa7-ef75.md`。

## 3. 执行落点

W6 计划 §5.2 已改为 resolved encoding predicate：

1. 显式 `CanonicalOption::UTF8`，或 UTF8/UTF16/CompactUTF16 均缺席时的规范隐式 UTF-8，均满足 UTF-8。
2. Memory、Realloc、PostReturn 仍必须显式存在；缺失即拒绝。
3. UTF16、CompactUTF16、Async、Callback、重复 option 或其他不在允许集合的 option 继续拒绝；async 的专门 class `step_async` 优先。
4. ABI descriptor 仍只作 corroboration；检查必须针对原始 component bytes 的 lift graph，不得用省略 token 推断任意编码或降低封闭集合。
5. `registry.json` 和 evidence 记录 observed options 与 `resolved_string_encoding=utf8 (explicit|implicit)`，不得向 fixture 注入 synthetic UTF8。

计划新 SHA-256：`b3ecd0d4126dbfb5d5225b4a5fe0cb64d56f193c0170ffd4c335c3243909ce24`。旧评审 hash `80d705b4…` 仅作历史，不声称覆盖这一后续修订；本修订将由实施 workspace 的独立 Review 复核。

本记录不是生产批准、合同升版、W7 放行或 async 支持声明；不读取、执行或依赖 W5，不运行完整 W6 gate。

## 4. V01 export-name semantic correction

### 4.1 冲突

Lane C 在实施前冻结接口检查中停止：V01 原 frozen mutation 为 component export name `Step`，但 `wasm-tools validate` 拒绝该 literal，因为 `Step` 不是合法 component extern name/kebab-case。该 artifact 因 registry 的 loader stage order 会在 `component_decode_or_deserialize` 被拒，无法到达冻结的 `component_surface_validate / missing_step_export` 期望。Lane C conflict report：`v26/w6/abi_negatives/LANE_C_CONFLICT_REPORT.json`，report sha256 `4585d601a7bc1fb090bf06292a9255a8ce52484d7f70788c8c8ffe29133c362e`；其引用的历史 probe 证据保持只读保留。

### 4.2 Oracle 裁决

Oracle group `F3B9316F-AC69-4DCF-976A-625041B44464` 两条 lane 初次分别提出 `STEP` 与 `stepx`；本地只读验证确认两者均可通过 `wasm-tools validate`，而 mixed-case `Step` 不可通过，因此有效性本身不能破局。后续同组追问中两条 lane 收敛为唯一拼写 **`STEP`**。裁决理由：原 `Step` 是相对 `step` 的 case-only mutation，V01 的探测目标是 exact/case-sensitive export-name matching；`stepx` 会把该语义收窄为普通 wrong-name 测试。完整导出：`prompt-exports/oracle-chat-2026-12-06-195600-new-chat-5c2f1e-2032.md`。

### 4.3 执行约束

- V01 mutated variable 改为 `STEP`；expected stage/class、requiredness、allowed/green states、first-failure ordering 全部不变。
- V01 G→H mutant 的 core module 必须与 baseline WAT control 逐字节相同；只允许 component-level export 名从 `step` 变为 `STEP`。不得通过改变 WIT/core export 名引入第二变量。
- H→G 使用 baseline artifact，仅在该测试的 `ExpectedAbi` 副本中将 `exports[0].name` 改为 `STEP`。
- 按既有 `missing_step_export_stage_rule`，无 exported `step` lift 时 `core_abi_inspect` defer，不得误报 `ambiguous_embedded_core`、`missing_canonical_export` 或 `unsupported_lift_graph`；由 `component_surface_validate` 报 `missing_step_export`。
- Lane C 必须先以 `wasm-tools validate` 证明修订后的 V01 artifact realizable；若失败，再次停止并申请裁决，不得改用其他拼写。
- 禁止把 V01 标记为 missing/not-applicable、跳过、改变 stage order、使用 case-insensitive matching 或在未再裁决情况下使用非 `STEP` 拼写。

### 4.4 修订后哈希与评审要求

计划新 SHA-256：`9d1adc0dd431bf906850926aeefc45b6ef70164d4b3fa6b1eae161af4778bf4d`。registry 已同步更新 V01 mutation 文本与 `authority.plan_sha256`；registry 文件新 SHA-256：`39caa649466650264f59c7e892c56848a656bc7d906ac9bc183aa04239324a2b`。

这是冻结接口的语义修正，必须在最终 closeout 前由实施 workspace 的独立 Review 复核：仅 V01 拼写语义发生上述修正；V01 core module 与 baseline 逐字节相同；两个方向均观察到 `component_surface_validate / missing_step_export` 且无 Store、Instance、guest entry。此裁决不是生产批准、合同升版、W7 放行、ABI validation 放宽或 full-gate 授权。

## 5. V05 second-parameter semantic correction

### 5.1 冲突

V05 原冻结要求 G→H artifact mutant 与 H→G host-expectation mutant 均命中 `component_surface_validate / param_count`。实施证据表明 Canonical ABI 将 component 参数与 core 签名耦合：`extra: u8` probe `v26/w6/abi_negatives/.lane-c-scratch/wit-mutations/v05u8.wit` 在 baseline core 下 componentization 报错 `expected [I32,I32,I32] -> [I32] but found [I32,I32] -> [I32]`（`v05u8.new.err`）；bare `result` probe（`v05result0.wit/.new.err`）也同样增加 canonical representation。coordinator 进一步验证 hand-authored zero-width 备选 `(record)`、`(tuple)`、`(variant)`、`(enum)`、`(flags)` 均被 component validation 拒绝，因而不存在零 flat 宽度的第二参数类型。随后仅把 canonical consequence 包含进 core（`cm32p2||step` 变为 `(i32,i32,i32)->(i32)`）后，`wasm-tools component new --reject-legacy-names` 与 `wasm-tools validate` 均退出 0，证明真实 valid artifact 可构造，但会先被 W6 exact core ABI inspection 拒绝。

### 5.2 Oracle 裁决

Oracle group `F3B9316F-AC69-4DCF-976A-625041B44464` 初次出现 B（接受实际 core-inspection rejection）与 C（新增 bounded missing）分歧；补充 valid-artifact construction evidence 后，两条 lane 收敛为 **Outcome B**。理由：强制性 canonical core-signature consequence 是单一命名变量 `second param` 的 canonical image，不是第二个自由变量；V01 之所以要求 core byte-identical，是因为那里存在可避免 core change 的构造路径，而 V05 不存在。将可构造且可观察拒绝的 cell 标为 missing 会错误丢弃真实 negative execution。完整导出：`prompt-exports/oracle-chat-2026-12-06-202155-new-chat-5c2f1e-557d.md`。

### 5.3 执行约束

- V05 G→H mutant：component `step` type 为 `func(input: list<u8>, extra: u8) -> result<list<u8>, string>`；core `cm32p2||step` type 为 `(param i32 i32 i32) (result i32)`；其余 core exports/imports、canonical options、lift graph、component imports/exports 与 baseline 相同。
- V05 G→H expected 改为 `core_abi_inspect / core_export_kind_or_type_mismatch`，且 `deserialize_attempted=false`、无 Store、无 Instance、无 guest entry。
- V05 H→G 不变：baseline artifact + mutated ExpectedAbi，expected `component_surface_validate / param_count`。
- 这是“两方向必须同 class”规则的唯一登记例外，原因是两方向制品字节不同，不是标签依赖；不新增 loader deferral，不改变 stage order，不放宽 exact core inspection。
- 禁止将 V05 G→H 标为 missing/not-applicable、使用任何 `W6-MISS-*`、改变 extra 参数类型、加入额外 core change，或把 direction-divergence 例外扩展到其他 cell。

### 5.4 修订后哈希与评审要求

计划新 SHA-256：`fe19b2225b69d3bf24a323fe8caccbe1276aad2bad8a9267a7efdc6d13c1836c`。registry 已同步更新 V05 mutation、V05 G→H expected/rationale、`cell_requiredness` rationale 与 `authority.plan_sha256`；registry 文件新 SHA-256：`9822761ac970a5b6f1d853d6659cfe8ce62cf7deada9b829929a1211e403a06e`。

这是冻结接口的语义修正，必须在最终 closeout 前由实施 workspace 的独立 Review 复核：仅上述 V05 字段与 plan hash 改变；G→H mutant 与 baseline 的差异仅为 component 参数及其强制 canonical core 签名；G→H 观察到 `core_abi_inspect / core_export_kind_or_type_mismatch` 且无 deserialize/Store/Instance/guest；H→G 观察到 `component_surface_validate / param_count` 且无 Store/Instance/guest。此裁决不是生产批准、合同升版、W7 放行、ABI validation 放宽或 full-gate 授权。

## 6. V11 null-cwasm eligibility and preauthorized-missing emission correction

### 6.1 冲突与裁决

Lane C 已实际构造 V11 async-lift mutant，且冻结期望为 `component_byte_parse / step_async`，早于 decode/precompile。原 §7.2 却穷尽式规定 `cwasm_digest=null` 只允许 `not_a_component` 或 malformed precompile negative；V11 `step_async` 不属于二者，因此存在真实语义冲突。Oracle session `8B255810-2925-4189-AD71-24674C6854F5` / run `DC967004-33DE-4A30-BD3F-057B11B84D14` 裁决：必须窄化扩展 null-cwasm allowance，覆盖自身 bytes 被冻结为在 decode/precompile 前 `component_byte_parse` 拒绝的 G→H artifact-negative，包括 V11 `step_async`。

执行约束：

- V11 G→H `cwasm_digest=null` 现获授权；loader 不得 precompile、deserialize 或 instantiate null-cwasm artifact，raw negative 绝不得 instantiate。
- V11 H→G 不变：它使用 sync baseline artifact，actual cwasm digest 仍必需。
- V14 G→H 已由原 `not_a_component` allowance 覆盖；V14 H→G 仍为 reference-only not-applicable。
- V05 G→H 在 `core_abi_inspect` 拒绝，不在本 allowance 内；V01–V10、V12、V13 的其他可 precompile ABI negatives 保持 actual cwasm digest 要求。
- 本修正不放宽 identity verification、positive cwasm binding、surface validation、async prohibition 或 raw-negative instantiation prohibition。

### 6.2 preauthorized-missing emission 裁决

同一 Oracle session 裁决：registry 的具体 emission rule 优先于把 §9.5 “逐项复制”读作无条件复制全部九个 ID。`W6-MISS-03`–`W6-MISS-09` 是 green closeout 的 standing scope gaps；`W6-MISS-01` 只在 async-mutant construction inability 实际发生时发出；`W6-MISS-02` 只在 producers-section evidence 不能区分 C17/C++20 时发出。summary 与 handoff 的 `preauthorized_missing` 必须逐字复制同一 registry-derived selected emission set。

因 `--strip-all` 移除 custom sections 导致 inspected core artifacts 无 producers custom section 时，该 section 不能区分 C17/C++20，因而触发 `W6-MISS-02`；这只是一项 corroborating signal missing，不声称 clang 本质上不能发出区分性 producers metadata。当前事实为 V11 可构造（`W6-MISS-01` 不触发）且 producers custom section absent/indistinguishable（`W6-MISS-02` 触发），green emission 必须 exactly：

```json
[
  "W6-MISS-02",
  "W6-MISS-03",
  "W6-MISS-04",
  "W6-MISS-05",
  "W6-MISS-06",
  "W6-MISS-07",
  "W6-MISS-08",
  "W6-MISS-09"
]
```

问题 2 无需修改计划/registry 语义；“copy verbatim” 适用于 emission rule 选出的 ID 集，不把 conditional IDs 变为 unconditional。

### 6.3 修订后哈希与评审要求

计划新 SHA-256：`40bb2b8e2b55e3084caf28315edba31eeeff7d0a0420eaeb32f9c2c235e3ff71`。registry 已同步更新 `authority.plan_sha256` 并新增 machine-readable `digest_and_identity_rules.null_cwasm_digest_eligibility`；registry 文件新 SHA-256：`3d5625ae93c87ab975a56f82b78144e48369e37b5c1bbfdaed5dcb63a385b334`。

最终 closeout 前的独立 Review 必须复核：仅 §7.2/§8.1 的 V11 null-cwasm allowance 与 registry 对应 machine-readable rule 改变；V11 G→H null cwasm 与 parser-stage rejection 一致；V11 H→G sync baseline 仍有 actual cwasm；没有任何 null-cwasm artifact 被 precompile/deserialize/instantiate；summary/handoff preauthorized missing emission exactly 如上且不包含 `W6-MISS-01`。本裁决不是生产批准、合同升版、W7 放行、async runtime 支持或 full-gate 授权。

## 7. fuel_calibration implementation-efficiency ruling

### 7.1 问题与裁决

窄集成观察到 C15 2 MiB positive corpus 的 fuel 超过冻结阈值：C17 `58,836,126`、C++20 `87,556,335`，阈值 `50,000,000` 且 owner 禁止调大预算。Oracle group `362D34E8-E9BC-4F99-B29C-E239572CCD19` 两条 lane 均裁决 **A：implementation-efficiency narrow-test failure**。完整导出：`prompt-exports/oracle-plan-2026-12-06-223402-new-chat-4314f8-7394.md`。

执行约束：

- 不得改变 fuel limit `500,000,000`、阈值 `50,000,000`、corpus、ABI、V/XP matrix 或任何合同。
- 必须通过优化 glue/body 的可避免拷贝与遍历使 `fuel_calibration` 变绿；只有在真正 minimal-pass 实现仍超阈值时才可重新申请 threshold 语义裁决。
- 在 `fuel_calibration` 变绿前不得运行 authoritative full gate。
- ABI layer 只评估 V/XP cells；`fuel_calibration` 属于 corpus layer。后续 `run_checks.py` 的 L4 filter 不得把 corpus/fuel cells 混入 ABI layer。
- 本裁决不授权 W5 读取/修改、生产启用、合同升版、W7 放行、性能保证或 threshold/corpus 变更。

### 7.2 实施状态记录

Lane A narrow correction 已在 spike-only implementation artifacts 中执行：两个 glue reallocators 保留原 trap/alignment/arena 语义并加入 frontier in-place realloc fast path 与更宽 copy fallback；C++20 body 的 statistics/transformation 已融合；两个 body 的 byte transformation/statistics 使用 wasm SIMD128 实现等价的 16-byte lane-wise `+1 mod 256` 与 newline bitmask 统计，外部 ABI、输入、输出 bytes、output length、marker 与 oracle digest 不变。该实施细节不改变 frozen contracts；若最终 review 认为 SIMD128 构成未授权 wasm feature expansion，必须作为 implementation defect 返工，不得调整 threshold。

窄验证结果（非 gate）：C15 C17 fuel `5,416,617`，C++20 fuel `5,416,614`，均低于 `50,000,000`；L2 build evidence complete，L3 host tests green；完整 narrow corpus probe 的 19 cases × 2 frontends 输出 digest/length 均匹配 registry oracle（C00 host kind 为 `guest_err`，对应 registry oracle kind `err`）。该记录本身不是 gate result。
