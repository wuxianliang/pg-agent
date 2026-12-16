---
id: v29-personal-governance-reset
type: operating-rule
status: active
date: 2026-12-16
---

# V29 personal governance reset

本仓库是个人实验项目。自 2026-12-16 起，V29 的开发治理按本文件与 `AGENTS.md` 执行：用户在当前对话中的直接指令就是执行许可，不存在单独的 owner/activation/signoff 审批层。

## 1. 废止的流程门槛

除非用户在当前对话中明确要求恢复，任何 agent 都不得创建、要求或等待以下流程工件，也不得因为缺少它们而停止普通本地实验工作：

- `umbrella authorization` / owner umbrella authorization；
- `action-specific activation record`；
- `owner_immediate_confirmation` / 即时 owner confirmation；
- exact path matrix、path-matrix digest 或 authorization digest 作为执行许可；
- Session B1/B2 或类似的授权拆分；
- human owner signoff 作为本地开发、测试、scratch database、文件编辑或 evidence capture 的前置条件；
- Oracle、子代理、review 或历史文档额外发明的许可门槛。

Oracle、子代理和评审文档只提供技术建议，不是授权来源。

## 2. 对 `v29-fb-*` 材料的处置

`docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md`、`docs/reviews/v29-fb-batch1-*.md`、`docs/reviews/v29-fb-prestart-preparation-2026-12-15.md`、`docs/reviews/v29-fb-mig-dryrun-retry-1-*` 以及相关 detached digest 文件均不再作为执行控制或授权依据。它们若继续存在，只是历史工作笔记或 evidence 索引。

这些文件中关于 activation、immediate confirmation、exact path authorization、not activated、activation pending preconditions、not authorized 的要求全部失效。不要再重算或修复它们的 authorization digest 链，也不要因为 digest mismatch 停止工作。

已经生成的失败报告、correction record、raw evidence 和 scratch 文件可以作为技术事实参考；不要覆盖或删除它们，除非用户在当前对话中明确允许。

## 3. Session B / MIG-DRYRUN 的简化路径

Session B 不需要重新授权。MIG-DRYRUN 的核心机制已经有普通测试入口覆盖：

```bash
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g1_vector_runner.py
uv run --frozen python -m v29.migrations accept
```

`v29/migrations.py` 的 `_run_ledger_negative_matrix` 已覆盖 digest mismatch、unknown higher version、deferred marker、gap、marker without objects、objects without marker、skip-to-step3 和 apply-step6 等负例；`v29/g1_vector_runner.py` 会把这些结果纳入 closed-vector evidence。

如确实需要独立 harness，可直接在 `v29/.scratch/` 下创建 test-only harness/fixture，不需要 exact path approval。应当使用短 socket 路径、保留诊断 bytes、清理 disposable PostgreSQL cluster，并把结果写成普通测试报告或会话摘要即可。

## 4. 仍保留的边界

本文件取消的是流程授权，不取消技术正确性和基本安全边界：

- 测试必须实际运行，不得伪造 pass；
- 冻结 digest 是技术一致性约束，不是许可门槛；修改冻加工件时应同步更新实现、测试和文档，而不是请求额外授权；
- 不泄露密钥、DSN、provider key、prompt/content/reasoning 或私有 evidence；
- 真实 provider/network 仍只使用 `AGENTS.md` 明确列出的受控入口；
- production write、destructive cleanup、覆盖/删除既有 evidence、force-push 等不可逆或有真实副作用的操作，仍必须先向用户说明并取得当次明确确认；
- V29 架构内部的 SQL role、GRANT、capability、artifact approval、threat-model 术语是产品安全设计，不属于本文件废止的流程授权。
