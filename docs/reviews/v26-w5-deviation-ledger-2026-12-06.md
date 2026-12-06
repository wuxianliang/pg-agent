# v26 W5 deviation ledger · 2026-12-06

状态：**FINAL GREEN spike-only**。本台账记录 green 不得掩盖的限制、fixture/surrogate 边界与过程偏差。权威证据为 run `w5-20261206T055651Z-62778x419000`；summary SHA-256 `9d9d52d5b9313ae8d566e16851f1052be7c7265bd38a0603e0c9a926326893d6`；handoff SHA-256 `4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267`。

| id | item | status | note |
|---|---|---|---|
| DEV-W5-01 | spike-only 边界 | OPEN_LIMITATION | green 仅适用于 scratch schema/roles/fixtures/fake executor/controlled schedules；不授权生产 schema/API/roles/scope/RLS、生产启用、合同升版、W6/W7 或完整 RetirementTx/CompensationSpan |
| DEV-W5-02 | `W5-03b3-nested-lazy-inertia-boundary` | REFERENCE_NOT_APPLICABLE | 按计划 reference-only `not_applicable`；未转成 pass，也不是 unexpected missing |
| DEV-W5-03 | W4 preauthorized missing | OPEN_LIMITATION | emitted `W4-MISS-04, W4-MISS-06, W4-MISS-08, W4-MISS-09, W4-MISS-10, W4-MISS-15, W4-MISS-16, W4-MISS-17, W4-MISS-18` 仍未关闭；W5 green 不收窄它们 |
| DEV-W5-04 | direct overlap | OPEN_LIMITATION | `W4-MISS-17=drain_chain_only`、`W4-MISS-18=missing/unadjudicated`；drain-chain 证据不得标为 direct overlap |
| DEV-W5-05 | fake executor | OPEN_LIMITATION | CompensationSpan executor 是本地 fake/scripted spike；未进行真实外部 settlement/provider/network IO |
| DEV-W5-06 | W5-03a lifecycle waiter surrogate | OPEN_LIMITATION | inflight drain 使用真实 `w5ordinary_forward_write` holder，但 lifecycle-transition waiter 是 fixture-controlled surrogate，不是 runtime lifecycle authority |
| DEV-W5-07 | tuple-lock exact pair visibility | OPEN_LIMITATION | PostgreSQL `pg_locks` 未暴露该 schedule 的精确 holder tuple-lock pair；证据使用 `pg_blocking_pids` 与受控单行 primary-key schedule，未声称 exact tuple-pair |
| DEV-W5-08 | PinC/CAD/AdmissionState carriers | OPEN_LIMITATION | 相关 setup rows 是 fixture carriers，不是 production PinC/CAD/AdmissionState evidence |
| DEV-W5-09 | ordinary forward write surrogate | OPEN_LIMITATION | `w5ordinary_forward_write` 是 scratch-only single-key surrogate；不是生产 ordinary write path |
| DEV-W5-10 | positional suffix/debt causality | OPEN_LIMITATION | suffix block 已物理构造并观察到 blocked，close/debt hard assertion pass；但 positional ordering 与 debt-specific branch 未被隔离成独立因果证明，因此只声称 unresolved inverse/debt 状态下 suffix/close blocked，不声称 debt-specific selector internals |
| DEV-W5-11 | tuple system-column equality | OPEN_LIMITATION | PL/pgSQL compensation subtransactions 可使 target `xmin` 成为 child xid；atomicity 不以裸 `xmin` 四者相等作唯一证明，而使用独立 statement sequence/txid/post-commit visibility evidence |
| DEV-W5-12 | zero-residue meaning | OPEN_LIMITATION | outer-abort zero residue 表示无新的 logical authoritative residue；row locks 可能改变 tuple headers/system columns，不声称 byte-for-byte tuple immutability |
| DEV-W5-13 | write-surface registration model | OPEN_LIMITATION | audit 覆盖当前 registered connections；connection-registration invariant 已静态证明现有 Lane A/B/C pattern，但未来绕过 registration mechanism 的 runner 不可独立枚举，仍是 harness limitation |
| DEV-W5-14 | pre-gate fact-derivation defects | CLOSED_PRE_GATE | 非权威 memory rehearsal 暴露 ownership stale-shape、CS03 outcome literal、debt evidence labeling、zero-dispatch recursive overcount 四类 derivation defect；已在唯一 authoritative gate 前修复并用窄测试验证。未消耗 red authoritative run |
| DEV-W5-15 | narrow tests | CLOSED_PRE_GATE | A 11/11、B 9/9、C 16/16 scripts exit 0，均含 `NON_AUTHORITATIVE_NARROW_TEST`；总计 36/36 scripts green 后才运行唯一 authoritative gate |
| DEV-W5-16 | authoritative full gate | FINAL_GREEN_SPIKE_ONLY | run `w5-20261206T055651Z-62778x419000` exit 0 / `RESULT PASS`；`pass=33/fail=0/missing=0/not_applicable=1`；33/33 hard assertions pass；error channels empty |
| DEV-W5-17 | singleton handoff risk | CLOSED_FOR_W5 | W5 使用 run-scoped immutable handoff `v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json`；index 在 handoff 后记录 SHA-256 `4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267`；未使用 W4 singleton 模式 |
| DEV-W5-18 | forbidden dependencies | OPEN_LIMITATION | production schema、external compensation settlement、compensation retry/reconcile、owner repair、retention/GC、complete observation isolation、PinC/relied guard 仍 forbidden/open |
| DEV-W5-19 | unrelated workspace dirty files | RESPECTED_BOUNDARY | 实施与提交只按 W5/closeout 路径审计；预存 unrelated dirty/untracked files 不得被卷入 |
| DEV-W5-20 | production/generalization claims | OPEN_LIMITATION | green 不关闭 production physical schema/roles/scope、general row-lock visibility、完整 observation isolation、multi-scope concurrency、cross-attempt reconcile、owner repair/unlock、retention/GC 或 direct-overlap adjudication |

## 当前收尾判定

唯一 authoritative full gate 已为 **green spike-only**：exit 0 / `RESULT PASS`，`pass=33, fail=0, missing=0, not_applicable=1`，unexpected missing 0，evidence/schema/infrastructure/unexpected error channels empty，write-surface audit complete 且无 unauthorized/unapproved/unexplained committed rows。run-scoped immutable W5→W7 handoff 已生成并由 index pin hash。

该结论不是生产批准、不证明生产语义、不授权 W6/W7 或任何范围扩张。所有 emitted W4 missing 与上表 OPEN_LIMITATION 仍开放。
