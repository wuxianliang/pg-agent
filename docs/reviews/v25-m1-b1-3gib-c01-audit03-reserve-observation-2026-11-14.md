# C01 audit03 空间观察对账 — 2026-11-14

已实读原POSTRUN-ACTUAL/admission并重核算术，未回写prefix账或已封存输入。

- audit03整段free差D=5853184B，较原R_post3252224B高2600960B。D保留原定义，含并发噪声；不能据此归因到8个审计输出或把差额当新增对象成本。
- 原实际B3210520B/A3227648B仅覆盖收据列出的8个audit输出，不含两份space收据及目录。8项逐文件logical均在各自收费形状内，其收费合计3216136B；不冒称完整10项实测。
- FULL1/FULL2原r9各自完整生命周期B均16251767B，A均16277504B，D分别16293888B/16285696B；C=max(B,A,D)分别16293888B/16285696B。各自12core+10postrun布局与prefix postrun不同，不能移植prefix整D或叠加2600960B差额。即将这笔新D整体仅作为已知观察作比较，它仍低于两个FULL C，无受影响费用需要提高。
- FULL1 R185081856B、FULL2 R185073664B不变；payload168787968B不受此次无spill的postrun观察修订。未设旧总R floor、未降低收费、未改变原经验/xattr条款。此结论不是未来容量充分保证，也不构成FULL/root接受。

新不可变对账收据：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r9-schema-five/AUDIT03-OBSERVATION-RECONCILIATION.json`，5803B / SHA256 `50d2297e9a8fab5d7de622aaf10f203e432d84f1bcb3ca1ed8923475ba22aef2`。包含原观察/方法/现有reserve/index/seal精确pins和8项逐对象对账。实际核算driver exit0；无新测量/生产/资格重跑，无新增门。原R9 seal及全部FULL recipe/入口pins维持不变。
