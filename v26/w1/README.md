# v26 W1 — 可行性命题与证据设计

日期：2026-12-05 · 状态：**W1 gate 通过（2026-12-05）：结构机检 exit 0 + owner 评审通过** · 性质：纯文档步

## 本步产物

| 工件 | 说明 |
|---|---|
| `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` | P1–P5 观测手段、W2–W8 对抗向量、闸门/参考级分级、每步必答问题、不授权边界模板 |
| `v26/w1/check_plan.py` | 文档结构机检（只验结构，不验语义） |

## Gate

```bash
python3 v26/w1/check_plan.py     # 2026-12-05 实测 exit 0
```

结构检查覆盖：五节齐全；P1–P5 各有 expected/observed；W2–W8 各有 gate 与四字段向量表；
3.9 每步 3–5 条必答问题；四态词齐全；3.10 含「本证据不授权」模板；3.8 含 §6 四条停止条件映射。

**gate 的另一半是 owner 评审**：2026-12-05 owner 已通过，W1 闭合。

## 来源与证据边界

- 产出方式：RepoPrompt **Deep Plan** 工作流。该会话（`A0603DD7-B045-40E0-AECC-A201A41E7676`）在 55 分钟后仍在整合阶段被取消；
  其 Oracle plan 草案（`prompt-exports/oracle-plan-2026-12-05-085539-new-chat-c4880f-5d08.md`）作为文档主体，人工整合并加注状态。
- 本文所有运行结果均为 `待实测`；未决的物理绑定（写面清单、语言组合、探针入口、检查器之外的机检）标注为 `missing`。
- **不授权**：不构成 C1 生产实现批准或 Q2 裁决；不覆盖 Linux；不覆盖并发 backend；W2 的开工仍受其自身 Deep Plan 约束。

## 下一步

1. ~~owner 评审~~（2026-12-05 通过）→ W1 单次提交；
2. W2 / W4 / W6 三份 Deep Plan 可并行启动（各自只读本文件，不共享 scratch）；
3. W2 的 Deep Plan 必须先绑定：信任链校验顺序、Store/Instance 创建释放点、探针初值与已知复用负对照。
