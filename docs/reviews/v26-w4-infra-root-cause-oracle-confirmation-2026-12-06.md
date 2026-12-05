# v26 W4 infrastructure timeout Oracle 确认

日期：2026-12-06 · 状态：**根因与修复方向已确认；待 Deep Plan** · 性质：只读调查裁决，不授权跳过测试或降低 N
Oracle group：`99995C5C-B30B-4FC7-AA23-DC843368C99D`（2/2 lanes completed）
Oracle 导出：`prompt-exports/oracle-review-2026-12-06-015122-new-chat-3ef872-3a81.md`
调查报告：`docs/investigations/v26-w4-infra-timeout-root-cause-2026-12-06.md`

## Oracle reconciliation

两个 Oracle lane 均完成：`claude-opus-5-5` 与 `gpt-6.2-sol`。

| # | 材料 claim | 来源 lane | 核对证据 | disposition |
|---|---|---|---|---|
| 1 | `run_inverse_error_lock_retention` 先 dispatch B、再 dispatch P，但 dispatch 顺序不保证 PostgreSQL tuple queue 顺序 | Oracle 1 + Oracle 2 | `concurrency.py` inverse schedule；B/P 同争 authority singleton | accepted |
| 2 | P-first 时 P 可先拿锁并保持事务，B 等 P，harness 先等 B，形成 client-mediated deadlock | Oracle 1 + Oracle 2 | 固定 `finish(b)` 先于 `finish/rollback P`；probe 事务到 rollback 才结束 | accepted as mechanism；历史实际归因仍中等置信 |
| 3 | 成功样本 68/68 为 `P→B→A`，B 领先最小 0.202ms，支持真实竞态 | Oracle 1 + Oracle 2 | 调查报告 lock-shape 扫描 | accepted |
| 4 | A release 已生效；失败发生在后续 `finish(b)` | Oracle 1 + Oracle 2 | 失败 summary 的 steps/timeline 精确停在 `finish(b)` | accepted |
| 5 | `sample_until_edges` deadline 后仍 release 是放大器，不是根因 | Oracle 1 + Oracle 2 | sampler 返回 `deadline_exceeded`，schedule 未检查 | accepted |
| 6 | R1（B-first authority-specific barrier，再 dispatch P）是语义保守修复 | Oracle 1 + Oracle 2 | 与成功路径及 Lane C `fixture_probe_edge_observed` 要求一致 | accepted |
| 7 | P→B barrier 必须保留 | Oracle 1 + Oracle 2 | Lane C 要求 `fixture_probe_edge_observed=True` | accepted |
| 8 | R2 必须同 cycle，但不能只把 `infrastructure_errors` 并入文档 | Oracle 1 + Oracle 2 | `envelope()` 先 close 清空 actors；except 缺 window/lock snapshot；直接并入会产生错误 pass cell | accepted |
| 9 | infra 文档必须使用独立标签，不得复用 invalid-timing pass cell | Oracle 1 + Oracle 2 | `attempt_kind` 只有 valid/invalid_timing；infra result 自身带 `failure.kind=infrastructure` | accepted |
| 10 | ordering barrier 失败应分类 `infrastructure_error`，不得分类 `invalid_timing` | Oracle 1 + Oracle 2 | invalid_timing 会自动重试/不计数，等于跳过 iteration | accepted |
| 11 | R3 fail-fast 本轮不做 | Oracle 1 | R1 后 pre-release inversion 构造上不可能；R2 snapshot 足够 | accepted |
| 12 | 修复前无需额外完整 gate；用窄测试验证机制与回归 | Oracle 1 + Oracle 2 | 每 cycle 只允许一次完整 gate | accepted |

## 最终根因表述

1. **已直接证实**：harness 没有 B-before-P 的数据库级排序屏障；失败证据不落盘；sampler deadline 被忽略。
2. **机制高置信、未实测**：P-first 会导致 client-mediated deadlock。
3. **历史实际归因**：P-first 是三次 timeout 的首要解释，但缺 failure-time lock graph，不能写成 100% 直接证明。

## 修复范围

### R1 — deterministic authority queue ordering

只在 `run_inverse_error_lock_retention` 内：

1. dispatch B；
2. 有界等待 authority-specific barrier：B 在目标 tuple 有 granted tuple lock，未授予 transactionid lock 指向 A 的 `backend_xid`，`pg_blocking_pids(B)` 含 A；
3. 再 dispatch P；
4. 有界等待 P 在同一 tuple 上等待 B；
5. release A 前检查 `all_required_edges_seen`；不满足则快照、受控清理、按 infrastructure 终止，不 release A。

### R2 — failure-time evidence 与 infra 文档

1. 在 `harness.close()` 前采集 observer snapshot、A/B/P actor reports/phases、已发布未 keep 的 records、已累积 window 样本；
2. 快照有界、尽力而为；采集失败只记 missing，不掩盖原错误；
3. `_schedule_iteration_documents` 为 `infrastructure_errors` 生成独立诊断文档，使用 `infrastructure_error` 标签；
4. infra 文档不计 valid iteration、不产生 invalid-timing pass cell；
5. `full_result_location` 只在文档真实存在时写入；
6. 保留 close/cancel 报告，确保后续 reset 可运行。

### 本轮不做

- R3 fail-fast inversion guard；
- 其他 schedule 的同类 sampler 检查；
- SQL、锁语义、N、Lane C comparator、timeout 时长调整；
- W5。

## 必须新增的窄测试

1. **强制 P-first 机制复现**：断言 release 后 `pg_blocking_pids(B)={P}`、P `idle in transaction`；rollback P 后 B 完成。
2. **修复后倒置/barrier 失败**：错误 tuple/xid、跨样本拼边、barrier deadline 均不得正常 release，必须 infrastructure 分类并留下快照。
3. **真实队列顺序回归**：COMMIT/ROLLBACK 合计至少 100 次，每次 B 边先于 P dispatch、P 边先于 release。
4. **失败证据持久化**：真实 `run_series → _classify_series_result → _schedule_iteration_documents → summarize_concurrency_facts` 链路回读 infra 文档，actors 非空、无 pass cell、valid_count 不变。
5. **清理回归**：受控 timeout 后 close/cancel 完整，reset/下一次窄迭代成功。

## 授权边界

本裁决只确认根因与修复方向。实际实施由后续 Deep Plan → Orchestrate 执行；每 cycle 仍只允许一次完整 gate。若同一根因两次 targeted repair 后仍复现，升级 Oracle，不盲修。
