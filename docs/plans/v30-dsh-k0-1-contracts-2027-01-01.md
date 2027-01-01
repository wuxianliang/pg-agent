# DSH_ORACLE_PLAN · V30 K0.1 · 合同清单与语言无关金样 · 2027-01-01

## 1. 范围与输入

- Goal：pg-agent V30 K0，卡 K0.1。
- HEAD：`6337d9a71c289f9464483e334802f3e1f0ba45b2`。
- 路线：`DSH_ORACLE_PLAN`；探索、定稿、实施和验收由 DSH 主代理/原生子代理完成；仅 P1 直接咨询 RepoPrompt Oracle。
- Oracle 输入：`source_set_sha256=96e8e7cee8f7bd8e4671a91be2328e836daac1253c0d3c3bf9c1d7261646f9a9`、`draft_sha256=8beda83ff9a715a4ba42bb4442e94fe1259e455709cefc1dbd82d3626efa2980`。
- Oracle session：首次调用因服务延迟，最终在同一独立 session `untitled-chat-A3E0C3` 回读 2 条消息；Oracle 对 K0.1 裁决为 `REVISE`，并给出完整替代计划。第二独立 session `untitled-chat-D19ACD` 保持 0 消息，未采用。

## 2. DSH 已核实事实

1. [Harness WIT](../designs/v30/harness.wit) 是 `pgagent:harness@0.1.0`，`decide(input) -> result<selection,fault>`；WIT 本身不规定 `binding` 必须 32 字节。
2. [joint.py](../../v30/probes/joint.py) 有 14 组 literal vector，循环外追加两组反例，共 16 组；第 8 组交换 41/73 操作，第 9 组替换为 938/92，证明 offer ID 是点内局部值。
3. [joint.py](../../v30/probes/joint.py) 的常规默认值为 revision=12、steps=8、tokens=100000、time=60000、fact reference=9；component_decision 显式把每个 offer 的 min_steps 设为 1。
4. #15/#16 在 joint 的额外 component_decision 中使用 point=22/revision=1/tokens=1000；[languages/check.py](../../v30/probes/languages/check.py) 的投影使用 point=15/16、revision=12、tokens=100000。金样必须保留来源差异，不能把探针 binding 当 K0.3 产品 identity。
5. [policy.blood](../../v30/probes/vigoo/policy.blood) 先检查 binding 长度/facts，再检查 state；短 binding 属于 guest `invalid-input` 语义反例，不应在结构解析层提前当作损坏 fixture。
6. [V29 G1 测试](../../v29/tests/test_g1_vector_runner.py) 的重签负例不能转述为 G3 loader 已覆盖；K0.1 需要 WIT↔设计稿字节锚、Protocol 结构锚及独立语义判别器。全自洽同步改写仍明确 `not_run`。

## 3. Oracle 替代计划摘要

Oracle 建议：

- 唯一写入 `v30/contracts/{manifest.toml,README.md,wit/harness.wit,golden/decision/*.json}` 与 `v30/tests/k0/test_contracts.py`；不创建 lock、不改 V29/探针/SQL。
- manifest 使用有序 `[[vectors]]`，K0.1 拥有的表拒绝未知字段，后续卡只能追加 `[extensions.<owner>]` 子树；lock 只记录固定相对路径，不要求文件存在。
- JSON 使用完整 snake_case WIT 镜像；u64 用规范十进制字符串；binding 结构层只要求偶数小写 hex，32 字节由语义判别器检查；stop 使用 `{"op":"stop"}`，不带 arg。
- expected 只保存 `operation` 语义与 `next_state` 或 fault，不保存 offer ID；独立参考判别器不得读取 expected；selection verifier 必须先用实际返回 offer_id 查当前 offers，再比较 operation，避免循环论证。
- 覆盖原集合对调和全新 ID 双射、固定 ID 负控制、WIT/输入/expected/JSON 解析/manifest 扩展拒绝矩阵；默认测试输出固定摘要、计数、原因码和 `not_run`。
- 两次 `uv run --frozen python -B v30/tests/k0/test_contracts.py` 输出逐字节一致；`--root` 支持临时副本负例。

## 4. DSH 采纳、修改与驳回

### 采纳

- 唯一版本入口、WIT 字节复制、manifest 有序 vectors、lock 路径只引用不读取、expected 语义化、独立判别器/selection verifier 分离、ID 变换、稳定错误码、两轮确定性和 `not_run` 集合。

### 修改

- 采用仓库现有测试输入中的 snake_case 镜像字段，并固定 16 个 JSON 的来源差异；#15/#16 保留 point/revision/tokens 的 joint 版本。
- 保留 `answer-only`、`request-input`、`delegate` 等 WIT 词表，但不让本批金样声称覆盖它们的运行行为。
- 将完整源码事实、Oracle 计划和本地采用记录落盘于本计划，避免把 Oracle 原文直接当执行指令。

### 驳回/不适用

- 不采纳把 E9 JSON 约定升格为产品 CBOR/identity 协议；K0.3 负责确定性帧。
- 不采纳现有 `v30/probes/decision/schema.sql` 作为 K0.1 动作闭集；其 action 域不足以表达 WIT 的 ask(normal)/run-batch/stop。
- 不采纳生成 `vigoo.lock`、构建 Blood、运行 Wasmtime/PG 或导入探针模块；这些分别属于 K0.2–K0.7。

## 5. 实施顺序与唯一写者

DSH 主代理单写：

1. 复制 WIT 并写 `README.md`，固定静态 JSON 表示和扩展边界。
2. 写 16 个 `decision-01.json`–`decision-16.json`，保留 #15/#16 的真实探针输入差异。
3. 写 `expected.json`，只写操作语义/fault/next_state。
4. 计算实际摘要并写 manifest；manifest 的 build lock path 固定为 `v30/contracts/build/vigoo.lock`，该文件此阶段不存在。
5. 实现独立 test CLI：严格 TOML/JSON、WIT 逐字节锚、语义判别、selection verifier、ID 对调/替换、反硬编码、临时副本拒绝矩阵、确定性输出。
6. 运行两轮测试和独立 diff/读回；未通过不完成 Todo。

## 6. 完成条件与未验证项

完成条件：16 项闭集/顺序/摘要、WIT 字节、expected 语义、ID 变换、反硬编码和拒绝矩阵全绿；两轮输出相同；lock/组件/引擎/DB/provider/K0 合流明确 `not_run`。

未验证：真实 Blood/Wasmtime 组件等价、K0.3 产品 CBOR、K0.4 runner、PG/SQL、K0.7 空环境重建和整个 K0 合流。


## 7. 独立复核与 gate 强化（2027-01-01）

原生子代理 `k01-final-review` 独立只读复核确认机器 gate 通过，并发现三项需要在 K0.1 完成前补强的高风险缺口。主代理已修复并复跑双轮 gate：

1. `test_contracts.py` 现在从实际 WIT enum/variant 提取 `fact_kinds`、`model_modes`、`actions`、`faults`，与 manifest `[semantics]` 逐项比较；新增 `MANIFEST_SEMANTICS_MISMATCH` 负例。
2. `expected.json` 每个 vector 条目现在执行键闭包，仅允许 `vector_id/direct/review`；新增未知 `offer_ids` 的 `EXPECTED_SCHEMA_ERROR` 负例。
3. selection verifier 现在同时校验实际选中 offer 的 operation 与推导出的 `next_state`，避免成功路径只检查 operation 而遗漏状态。

复核仍保留的明确风险：

- 全自洽同步重写（输入、manifest、expected、WIT 设计稿）未运行，也不能由静态摘要单独检测；记录为 `not_run`，不宣称抗签名锚缺失。
- 独立判别器仍是本地测试规范，未证明真实 Blood/Wasmtime 组件等价；组件/引擎/PG/K0.7 均未运行。
- 当前 WIT 设计稿和 V30 新文件尚未进入 Git HEAD；WIT 锚证明的是当前工作树设计稿与合同副本相等，不替代后续提交后的 HEAD 证明。

强化后的两轮命令、`cmp`、Python syntax、roadmap static check 和 WIT `cmp` 均退出 0。
