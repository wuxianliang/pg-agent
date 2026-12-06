# v26 W5 · Retirement inverse spike checkpoint

日期：2026-12-06 · 状态：**CURRENT FINAL GREEN spike-only / authoritative gate pass** · 性质：spike-grade 验证，不是生产实现、生产启用批准、合同升版、W6/W7 启动授权或完整 RetirementTx/CompensationSpan。

权威计划：`docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md`。实施授权：`docs/reviews/v26-w5-implementation-authorization-2026-12-06.md`；启动判定：`docs/reviews/v26-w5-launch-decision-2026-12-06.md`；输入清单：`v26/w5/input-manifest.json`（startup checker/input manifest 保留，均不是 W5 gate）。

## 不授权边界

本目录全部证据仅适用于 v26 W5 spike schema、scratch PostgreSQL、命名 scratch roles、固定 fixtures/schedules/fake executor 与明确 fault/crash windows。即使当前 gate 已为 green spike-only，也不授权生产 schema/API/roles/scope/RLS、生产启用、真实外部 compensation settlement/provider、真实网络、owner repair/unlock、retention/GC、完整普通观察隔离、PinC/CAD/AdmissionState 生产证据、多 scope/多 key 生产矩阵、完整 P3、contract upgrade、W6/W7 启动或停止条件豁免。fixture-injected rows 不得被计为 runtime facts；drain-chain 不得标成 direct overlap。

## Authoritative gate

唯一 authoritative full gate command：

```bash
uv run --frozen python v26/w5/run_checks.py
```

当前 authoritative run：

- run id：`w5-20261206T055651Z-62778x419000`
- exit code：`0`，stdout `RESULT PASS`
- evidence dir：`v26/w5/evidence/w5-20261206T055651Z-62778x419000`
- evidence tree：38 files / 2,976,823 bytes；run directories `0700`，files `0600`，`index.json` 最后写入
- summary SHA-256：`9d9d52d5b9313ae8d566e16851f1052be7c7265bd38a0603e0c9a926326893d6`
- index SHA-256：`34f4a2233fc55224430ab3659136e685bc47b51e4d7b77332c7853958fc573d2`
- run-scoped handoff：`v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json`
- handoff SHA-256：`4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267`（index 中记录的 handoff hash 相同）
- registered runners：34；missing integration inputs：0
- 四态：`pass=33, fail=0, missing=0, not_applicable=1`
- unexpected missing：0；reference missing：0
- error channels：`unexpected=[]`、`schema=[]`、`evidence=[]`、`infrastructure=[]`
- hard assertions：33/33 pass；failed/missing hard assertions：0
- write-surface audit：complete；connections 115；statement surfaces 1234；unauthorized committed rows / unapproved write surfaces / unexplained committed rows / limitations 均为空
- W4 pins exact：run `w4-20261205T203321Z-59514x324000`；summary `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`；handoff `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`
- network/provider：未使用；gate summary `network_accessed=false`、`real_provider_accessed=false`

当前结论为 **green spike-only**。它证明的是本 spike 明确定义的 34-cell matrix 与 33 hard assertions 在上述边界内成立；不得外推为生产语义或生产验收。

## Lane / cell completion

- Lane A：14/14 cells pass。覆盖 stale inverse、positive exact reclaim、ownership failure rows、ordinary inverse error boundary、outer abort zero residue、retry/adopt、failed-resume no-auto-retry、corrupt stop regression、first seal scan/defer/seal。
- Lane B：10/10 CompensationSpan minimal fake-executor cells pass。覆盖 intent seal/defer、planned duplicate/adopt/conflict、control fence revalidation、success settle atomicity、conditional rejection、explicit failure、unknown reconcile、settle-response-lost adoption、degraded audit separation、pre-dispatch crash same-attempt resume。
- Lane C：9 required observation/admission/close cells pass；`W5-03b3-nested-lazy-inertia-boundary` 按计划为 reference-only `not_applicable`。覆盖 inflight drain、fail-closed admission、teardown-safe pin、close guards、ordinary prefix adversary、failure/debt close block、empty-ledger close/seal scan。
- `W5-03b3` 的 `not_applicable` 是计划内 reference disposition，不是 infrastructure missing，也不是被转换成 pass。

## Narrow verification before the one gate

所有窄测试均独立以 `uv run --frozen python <script>` 复跑，退出码 0，并输出 `NON_AUTHORITATIVE_NARROW_TEST`；它们不写 authoritative evidence/handoff、不代表 gate：

- Lane A：11/11 scripts pass
- Lane B：9/9 scripts pass
- Lane C：16/16 scripts pass（C0 4、C1 6、C2 6）
- 总计 36/36 narrow scripts pass

窄测试全绿后才运行唯一一次 authoritative gate；没有 red 后 fix-and-rerun，也没有第二次 authoritative gate。

## Run-scoped W5→W7 handoff

`v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json`：

- `schema_version=w5-to-w7-v1`
- `result=pass_green_spike_only`
- `boundary=spike_only_not_production`
- 包含 W4 input pins、write-surface closure、hard-assertion summaries、missing dispositions、forbidden dependencies、direct-overlap labels、evidence/index hashes
- direct-overlap labels：`W4-MISS-17=drain_chain_only`，`W4-MISS-18=missing/unadjudicated`
- forbidden dependencies仍列明：production schema、external compensation settlement、compensation retry/reconcile、owner repair、retention/GC、complete observation isolation、PinC/relied guard

下游如使用本 handoff，必须消费 run id + handoff SHA-256 pin；不得把本 handoff 当作生产实现批准。

## Remaining missing / limitations

 emitted preauthorized W4 missing rows 仍为：`W4-MISS-04`, `W4-MISS-06`, `W4-MISS-08`, `W4-MISS-09`, `W4-MISS-10`, `W4-MISS-15`, `W4-MISS-16`, `W4-MISS-17`, `W4-MISS-18`。它们未被 W5 green 关闭或收窄。其他关键限制与偏差见 `docs/reviews/v26-w5-deviation-ledger-2026-12-06.md`；逐条 requirement/cell/hard assertion 覆盖见 `docs/reviews/v26-w5-conformance-matrix-2026-12-06.md`。
