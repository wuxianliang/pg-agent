# v25 M1 P0：PG 数值与批准身份调查

日期：2026-11-09。状态：调查及 Oracle 规范裁决已完成，技术前置仍待实施；不是 P0/M1 验收。未改 v24、M0 manifest/v5/六 delta，未暂存/提交/推送。

## 问题与新增证据

2026-11-08 的 P0 停步符合冻结计划 §3.6：已裁 DEV-M1-1 仅处理负零，真实 PG18.4 还出现指数格式差异。不能直接改预期把 8 个 FAIL 变 PASS。进一步调查发现问题包含三个独立层次：

1. **Python binary64 输出与 PG numeric text 不同**：负零、科学记数/展开格式，以及由小数词法保留的 scale。PG `1.2300` 保留四位小数，不等于简单“去掉尾零”；不能用 Decimal 默认 normalize 代替 PG。
2. **DB JSONB 解码会改变信息**：`1e16` 的 PG text 是展开整数，psycopg2 读回为 int；`1.2300` 读回 float 后丢 scale；长小数读回 binary64 后丢精度。后续再编码无法恢复原 PG descriptor digest。
3. **批准链的摘要权威**：SQL 的 slot/pin 摘要来自 PG text，Python helper 自洽的内存匹配不是实际 pin 证明；同一数值原输入与 DB readback 构造的批准结果可以不同。不能按“有 float”全拒，也不能见“readback 构造通过”就自动把原批准项改身份。

证据：`prompt-exports/v25-m1-p0-identity-20261109-01/identity-investigation.json`，SHA-256 `a8ebee00a9c74e2dc41337a043fe514d7f37892f220ab7c252e103a0098da014`。真实 PG `180004`，19 组词法输入、6 个独立 synthetic install→host_prepare→activate→start→host_run_pins 生命周期，全部收集完成（脚本 exit0 表示调查成功，不是行为等价通过）。调查执行时 source before=after，588 文件 aggregate `881d09b88ba6cbed35e82370709476fe9aa2312f40bdb05c421275b38e0c12d0`。这是本轮规范文档修订**之前**的历史快照，不是当前候选aggregate；后续必须重新冻结规范与候选身份。

新增可重跑调查脚本 `v25/harness/m1_pg_identity.py`。复用 PrivateFixture、网络 guard 与冻结 b0 生命周期 helper；只操作私有 fixture，不扫描真实业务数据，不执行工具/backend/provider。凭据通过 inherited stdin pipe 给 guarded child，未进入 argv/env/证据；只有私有 PG Unix socket 例外。不是 Rust 两连接/IDLE/六语言 L123 验收。

```bash
export UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
export UV_NO_ENV_FILE=1 UV_NO_SYNC=1 UV_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
uv run python v25/harness/m1_pg_identity.py \
  --evidence-dir prompt-exports/v25-m1-p0-identity-<fresh-id>
```

## PG 数值词法与读回

| 原 JSON token | PG jsonb::text 数值片段 | Python loads/psycopg2 读回再编码 | 影响 |
|---|---|---|---|
| `1`, `1.0` | `1`, `1.0` | int / float 保留两类 | 正控；不能按数值相等合并身份 |
| `-0.0`, `-0` | `0.0`, `0` | 正零 float / int | 符号规范化，scale 仍不同 |
| `±1e-5` | `±0.00001` | float 再输出 `±1e-05` | 两侧 descriptor SHA 不同 |
| `±1e16` | `±10000000000000000` | DB 读回 int，可重现 PG text；原输入 float 仍输出指数 | 原批准对象与读回对象有不同 Python 身份 |
| `1.2300` | `1.2300` | `1.23` | scale 丢失 |
| `1.00e2`, `1.00e-2` | `100`, `0.0100` | `100`, `0.01` | 指数与小数位共同决定 scale |
| `0e-3`, `0.000` | `0.000` | `0.0` | 数值为零仍不能丢 scale |
| `1e-4` | `0.0001` | `0.0001` | 小指数兼容边界正控 |
| `1e15` | `1000000000000000` | 原 loads 为 float，读回 int | 不仅 Python 科学计数阈值造成类型变化 |
| `5e-324` | 展开至第324位小数 | `5e-324` | 次正规数 |
| `1.7976931348623157e308` | 展开整数 | 原 float / 读回任意精度 int | 有限 binary64 极值，不走固定精度舍入 |
| `0.123456789012345678901234567890` | 完整精度和尾零 | `0.12345678901234568` | 不可逆精度损失 |
| `9007199254740993` | 原精确整数 | 原精确整数 | PG/Python 宽整数正控，J 单独拒绝 |

raw token 测试直接传入 JSON text；它与先 Python loads 再 dumps 后发送的测试输入不同，证据分别保留。PG exact codec 应对真实发送/接收的来源字节负责，不能把原始 `1.2300` 与已经 binary64 转换后的 `1.23` 当成相同来源。

## 真实 SQL 生命周期与匹配

源码链经实测确认：`30_advance.sql:4` 的 `canonical_json` 就是 `jsonb::text`；`40_interpreters.sql:3256` 为 slot 摘要；start pin 引用 slot 摘要；`host_run_pins` 返回相同 SHA。六个 case 都断言 slot 摘要 = SQL 重新计算 SHA = host pin 摘要 = 实际 slot descriptor::text SHA。

每个 case 均使用 public install、真实 host_prepare claim/settle、fiber on、start，再调用 reader；未直接注入 slot/pin 表，未调用模型或启动 backend。表中 O=原输入 descriptor，R=host reader 的 Python 解码 descriptor；H=helper 计算 SHA，P=实际 PG SHA。每个入口再对**真实 pin**调用 match_pin。证据中的五字段 install identity 由提交manifest与fixture常量构造，**未从 `host_scope_installs` 读回核对**；故本调查不证明五字段reader链。脚本仅记录拒绝阶段，没有捕获reason，也没有执行match_tool。后续gate须实际读回并交叉核对I、分别捕获constructor/matching稳定reason；完整裁决所列具体reason为源码推断。

脚本使用普通Python invocation的assert，`python -O`会关闭断言，不能作为合格执行；原证据按上述普通模式运行。它复用私有fixture helper与动态导入，属于调查工具局限，不证明独立产品validator已实现。

| token | O+H | O+P | R+H | R+P |
|---|---|---|---|---|
| `1` | 接受 | 接受 | 接受 | 接受 |
| `1.0` | 接受 | 接受 | 接受 | 接受 |
| `-0.0` | pin 拒绝 | 构造拒绝 | 接受 | 接受 |
| `1e-5` | pin 拒绝 | 构造拒绝 | pin 拒绝 | 构造拒绝 |
| `1e16` | pin 拒绝 | 构造拒绝 | 接受 | 接受 |
| `1.25` | 接受 | 接受 | 接受 | 接受 |

所以“5 个 PG-digest 原输入构造被拒”不能推成“所有真实旧批准项都安全阻断”：读回 `-0.0`/`1e16` 的对象可成为另一个有效批准输入。反之，`1e-5` 的真实 pin 在这四种受测路径中全部拒绝，并不是一个已经工作的 Python 批准项。调查只证明合成私有生命周期，不代表真实业务目录有这些安装。

## 请求 Oracle 裁决

需明确选项而不是只给风险提示：

- 将 DEV-M1-1 日期化扩为 PG numeric 身份修订，是否保留六 delta 原字节并仅在新 v6/专属合同域处理？修订边界如何阻止未经具名批准的第七运行时差异？
- PG-text 是否采用原 numeric token 的精确十进制/scale 表示；Python codec 是否仍将含点/指数词法按 binary64 解析、整数按精确整数，J 不变？如何保留原始 DB descriptor 数值，同时不把精确 PG 数值错误带入 journal/request/provider 的 Python 语义？
- registry 是否仅当捕获批准输入的旧 helper bytes、新 PG bytes、实际 pin 的精确 PG bytes/digest 及五字段身份严格相容时准入；差异/不可证明者稳定拒绝，不双摘要匹配、不重算旧身份？读回构造的有效旧批准输入应否作为独立输入重新验证而非一刀切禁 float？
- 重新批准是否限定 M1 之外的显式新 manifest/新 install identity（含受控 version/manifest bytes）路径，不在本轮重写现有 slot/pin/journal/DB？未改变域如何保留原摘要？
- 需要哪些精确 gate、v6适用性、负例与 P0 解除条件？19/6 调查不足以证明哪些语义？
- 本轮是否只落实规范修订、生成可复核裁决记录并保持 P0/旧探针 FAIL，后续在完整向量和新校验器实跑后再解除 blocker？不以文档裁决代替技术验收。

## 裁决已登记（2026-11-09）

[完整 M1-ADJ-PGNUM-20261109 裁决与逐项对账](../reviews/v25-m1-pgnum-adjudication-2026-11-09.md)已落盘，并日期化追加到总设计§8、M1计划§9。以上调查观测、表格、SHA和技术限制保持。Oracle两lane中L2完成、L1 stream失败，未称两lane一致。

采用PG exact来源/scale、独立Python语义视图、旧批准兼容门禁；新PG codec不能放行旧拒绝。仅登记后续raw driver/v6/validator/全域差分及解除条件，本轮未实现它们；调查完成不等于P0通过，当前P0 BLOCKED、M1 INCOMPLETE。
