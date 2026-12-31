# V29 G8–G10：两轮独立只读文档 Review

对象为以本地 `f73faab2` 为基线的[本轮设计交付](../plans/v29-g8-g10-design-handoff.md#本轮交付索引)。评审检查设计与派工，不执行产品测试或替代机器证据。本记录的摘要保持上一版候选原值；其后用户要求 [G8-A 必须用 DeepSeek Flash 真模型实测](../plans/v29-g8-agent-delivery.md#b-可直接分派的切片)，属新范围，不冒称已由原两轮 reviewer 复审或已实跑。

## 第 1 轮：架构边界与依赖

**独立只读 reviewer：`review-boundary`；结论：有条件通过（文档）。** 核对共同合同/路线图、各轨修订及现有 worker、stream、barrier、cancel 源码。认可 Cordis 单一权威、事务外 IO、native 有条件 settle、单 `global_seq`、独立 G9 async profile、G7-X→G9-5、首版 CopilotKit/真 Swift 和资格范围边界。要求以下修订：

| 发现 | 整合处置 |
|---|---|
| B1 基线与候选不可混用 | [交接索引](../plans/v29-g8-g10-design-handoff.md#本轮交付索引)、[现状审核](v29-g8-g10-baseline-review.md)分别声明产品基线和工作树文档；下列摘要绑定修订后候选，不倒填 reviewer 原快照的摘要。 |
| B2 final-only 缺可重读的 wire 语义 | [G8-S §16.1](../plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md#161-首版写读合同与停点)定义源自既有最终 outcome 的 replace frame、前缀边界、marker/terminal 原子消费确认和不消耗 producer seq；S6 有断线重投负例。 |
| B3 `terminal_cancelled` 可能漏 seal | G8-A 默认禁 UI/CLI cancel；S5 明确受控 terminal 四状态同事务 seal、cancel intent 不早 seal，不能只挂 final settle。 |
| B4 非 terminal unknown/debt 没可见出口 | 同快照返回 run/tail/cleanup/debt 状态，补完前缀后 `paused`，不伪造 terminal；旧结果和清理状态分别观察。另吸收 S1 既有回归与后续增量的文字区分。 |

## 第 2 轮：各轨切片的可派工性

**独立只读 reviewer：`review-dispatch`；结论：修正接口分工和联合测试后再派 A1-read/A3。** 核对切片目标/非目标、可执行准备、独占写集、正负例和 STOP；确认断线不重跑方向正确，列出以下可执行性修正：

| 发现 | 整合处置 |
|---|---|
| D1（阻断）`GET stream` 没有唯一落点 | [G8-A §B](../plans/v29-g8-agent-delivery.md#b-可直接分派的切片)拆 A1-start/A1-read，后者独占 Python HTTP 读适配，依赖 S3/S4-min；W0 锁 DTO/auth；A2 只做 AG-UI 映射。同步路线图和 S4-min。 |
| D2 A2/A3 UI 写集重叠、无共享测试夹具 | A2 排除 `tests/joint.spec.ts`；A3 独占 Python fixture、Python gate、浏览器联合 gate。test-only socket 明确 latch 和禁止部署路由。 |
| D3 A3 少迟到响应与回收失败向量 | 现列真实 crash、dispose 后零 IO、撤销后投递旧有效 frame（零成功/重复 receipt）、确认失败→pending/unknown+debt，测试收尾仍确认实际进程退出。 |
| D4 A3 依赖未钉制品与 fixture roots | A3 明列 N0…N3、受控只读 mock workspace 和 root descriptor digest，不读 live repo、不用替身冒充真实正例。 |
| D5 新 SQL 无可测 profile | 既有 `g8s` 仅回归，新增待建 `g8s-next`/`g8-local-agent` 精确闭包；S1 走 `g8s-next` accept，A3 绑定联合 profile；迁移号单写登记。 |
| 次级 G9 SQL file 标识、native D0 测试归属 | G9 后继候选为 `schema_v8_async.sql`，明确保留 28；D0 退出为静态合同和角色矩阵，N1 才实现机器测试。 |

## 整合核验与候选坐标

两轮发现已写回计划，由主审做写域、链接、锚点与改动核验；未声称两位 reviewer 在每次修订后再次独立评审，也未执行产品 gate。首批仅可按[路线图](../plans/v29-g8-g10-roadmap.md#3-并行分派与单写点)的明确依赖开工，A3 需等各轨事实成立。基线 `f73faab2`；以下为修订后未提交工作树中文档候选（此记录不自哈希）。摘要是按路径排序、以 `sha256<两个空格>path<LF>` 拼接后的 SHA-256：`179f4deb273a3bac990c238b1c419b2706bcbcf922e7d3dd091ac97d028f05dd`。

```text
8ec5df1adbb23a155c5ed91215df33ea74b03fffc1ef3e1f0302a137f6508e53  docs/designs/v29-g8-g10-common-contract.md
d4031623f71eef6b9f9d11d77d42dc6368c62aab66da51f8beb8f176178f16e1  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
018f89a9c1c1ad972ea48cb4e7a2f3808e64734d98e185d8206cf7f6f9146f6b  docs/plans/v29-g8-agent-delivery.md
c9f2a83c42ff8ee8797920317b1d75139e4f0ea6aa788c3898afd7c123a215f9  docs/plans/v29-g8-copilotkit-frontend-research-2026-12-26.md
6024b90ecd55dba92d0842edeb29dc391cf8e8fb8b5106852a8c63a9ef3defd1  docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md
a6db2ec0d97bbd0a498c436e2542471e0a327d67876816cfb3550ad68ef3f81c  docs/plans/v29-g8-g10-design-handoff.md
d20cb87ffc73c623203cf3b3902454bf8b6e935cb5d5216ee3f4407a62ed0664  docs/plans/v29-g8-g10-roadmap.md
cb81e06289e1ea1f10e2ff12ecc1f262fcfbf5e24c7e23c48d10bff9e53199df  docs/plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md
feb85b08d97aa0b8d52c1e6bfcf17329c3ff71f925f3e5593523ed0b1fdb6124  docs/plans/v29-native-tool-plane-2026-12-29.md
fd235ca4a247c5750d6596407a32686f90bc77afc9f9be904d4db891a1cec03d  docs/reviews/v29-g8-g10-baseline-review.md
```

## DeepSeek Flash 真模型范围的两轮增量 Review

随后用户明确首版不能用 fake model 联验；两位独立只读 reviewer `review-live-scope`、`review-live-dispatch` 复核当前 G8 计划。结论是真实模型路径可派工，但 A3 前需补齐退出条件与验收判据，现已修订：

1. A4 同时要求离线协议测试和独立的单请求无工具 smoke，smoke 不替代 A3；缺 opt-in/key 分别退出 0/2、零外呼且不建库。
2. `g8_deepseek_live` 为唯一受信父进程，joint fixture 仅在其进程内加载；Playwright 环境剥离 provider/PG，S6/N2 测试钩子默认关闭且由各自单写人提供。
3. 每个非空上游 delta 独立提交一次，至少两个不同 delta；禁止本地切分/合并凑数。dispose 后零新 IO、Swift crash 无 success receipt、模型 ID 精确匹配进入否决项。
4. 两个工具固定专属 slot/key；A4 覆盖同响应双工具映射，A3 必须验证每个 model effect 的 Cordis projection、receipt、专属 pin 和模型后续输入。
5. native 历史目标图同步专属 slot；不再以分轮提示掩盖同一 stack 的重复 key。

以上修订只改计划与受控入口约定。曾误启动的少量实现探索已停止并撤销，最终 `v29/` 产品树无本轮代码改动；未读取/输出密钥、未调用真实 provider、未执行 Gate、未提交推送。本段之后如继续改稿，应重新生成候选摘要，而非沿用上方历史值。
