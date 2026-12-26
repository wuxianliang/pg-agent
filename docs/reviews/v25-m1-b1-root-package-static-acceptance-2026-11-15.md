# Root package static acceptance — B1 WI3 r16 — 2026-11-15

## 性质

本文件是 root 对 `r16-wi3-production-lane-overlay-01` **静态字节包**的接受。它不接受 B1、不授权生产、不启动 FULL1/FULL2、不发行 lane authority、不完成 M1。`production_authorized=false`；B1 仍 `UNVERIFIED`；M1 仍 `INCOMPLETE`。

## 被接受字节

- revision：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r16-wi3-production-lane-overlay-01/`
- seal：`FINAL-CAPACITY-SEAL.json` 5051B / `ca73dc0b5144c092667d46fcbd823b09c6a406eb35cbc01f7e3fe3e82d313890`
- index：`REVIEWABLE-STATIC-INDEX.json` 34588B / `d35bcf156b0f751e312acab02f7b942b388abd766e61ea5762f04abbda60cdd2`
- stage：`STAGE-RESULT.json` 91087B / `9822684fe6086f1dfc2d9b7bf0a2f84dca958a6c023d58c450f50a305d08202f`
- 前向容量方法/数值接受：`docs/reviews/v25-m1-b1-root-forward-capacity-acceptance-2026-11-15.json` 3213B / `d1c7d6e7cc8e0a8d0bf6e1fe30b50fea10c54cc585fdbab8bcfaacd4fa40ed64`；Markdown 3607B / `4110a33076db0083d25474c40feb070c5e6e266c2695be7a2d0566641cade7cb`
- 独立审查：session `88BE642D-A508-46D5-BAD7-7C3C8C935C78`，verdict `ACCEPTED_FOR_ROOT_STATIC_ACCEPTANCE`。

## 接受依据

- r11 五个原字节 pin 一致；r12/r13/r14/r15 seal/index/stage 未变；候选 aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`、source750/closure46 未重开。
- 前向算术 full1 `C_fwd=2309402624`/`R=2478190592`；full2 `C_fwd=2310418432`/`R=2479206400`；独立审查复算通过。
- 生产 `lanes/full1`/`full2` 自包含、干净、无 `carrier-01`/launch 文件；`lane_directory==BASE`、`BASE=Path(__file__).resolve().parent`；模板 bridge `15f1086d…`/4064B、rules/instantiate payload `f0c715bf…`/5590B、capture `acccd2b9…`/2716B。
- `EXECUTION-CLOSURE-01` 在 controls 干净副本上真跑 `instantiate()`；生产 lane 未实例化。`label_submitted=false`，无 launchctl。
- accepted-R 生产门、`AUDIT-DISPATCH` 实际 writer、postrun writer、`capture_pins` 字节重读、source guard 读取路径均已闭合。
- 六项控制 actual exit 0；index 59 文件 0 mismatch；seal/stage 旗标一致。

## 已知边界（不是阻断）

1. 完整 `PREPARE.py` / `ROOT-OWNED-VALIDATION.py` 未执行；r16 只执行了 gate 片段。完整执行需要 runtime inputs：`LITERAL-SPEC.json`、设备/容量、git freeze、sandbox、packages、`ROOT-RELEASE.json`。
2. 生产 `lanes/full1`/`full2` 未调用 `instantiate()`；这是为了保持干净，不是跳过。FULL1 启动前必须在生产 lane 上执行一次 fresh carrier 解析。
3. `D_fwd` 是预算合成，不是新的 free 观测；`16384`/`262144` 不是数学上界，未重测。
4. `v25.harness.m1_b1_outer.full_entry_argv` 未单独 pin；接受依据是 payload 路径/sha 和 gate 内联 pin。
5. `certify_refusal`、`refusal_reader`、`i12_helper`、`capacity_consumer` 等由模板哈希覆盖，不在 7 个 `capture_pins` 名单内。

## 生产前置（下一步，不在本接受内）

- 新建唯一 FULL1 replacement 的 runtime lane/spec；fresh `F_launch`，`F_launch − R_unmaterialized >= 13958643712`；run free 8GiB、scratch 6GiB、abort 5.5GiB；3GiB `3221225472`；command 240s；Guardian 14400s；owner 14430s。
- 在干净生产 lane 上安装本包 `PREPARE`/`ROOT-OWNED-VALIDATION`/template/admission；生成 `ROOT-RELEASE.json`、`LITERAL-SPEC.json`、`RESERVE-ADMISSION.json` 的运行时版本并 pin。
- 先跑完整 `PREPARE.py` 与 `ROOT-OWNED-VALIDATION.py` 的静态/资源门；全部通过后才允许唯一 FULL1 launch。
- 任何 gate 失败/UNKNOWN 即停，保留原件，不自动重试、不换 lane、不退款；FULL1 完整接受后才可 FULL2。
