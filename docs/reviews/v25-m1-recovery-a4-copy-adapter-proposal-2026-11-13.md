# A4/B1 显式复制适配：最小补丁提案

2026-11-13。**SOURCE_READY（精确提案）/ HOLD / STOP。未应用、未测试。B1 UNVERIFIED / M1 INCOMPLETE。** 当前明确 worktree `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；根为本报告所在物理 checkout。用户/root 给定当前743源 aggregate `004f946b0fd882e64482050f6e6d030e6718dc99554cbc2f65aabb6ec1e5996f`，本轮未重跑 identity capture/资格。已只读核分支/HEAD及受影响源码原bytes。

先读恢复计划、协调日志最新节和 R5 结果；沿已知调用链窄读源码，没有重做入口23/R4/API探针或35094行失败清单核验。沿用 root 已独立核验 failed manifest `5bd16b673eacd5f9b7c73fca22bad65835779ae6840a0805b186780457cbcfc3`、278原命令/cleanup事实；PG未取得，责任 RETURNED_UNUSED。无新 full 授权。

## 精确交付

私有根：`prompt-exports/v25-m1-recovery-a4-copy-adapter-proposal-20261113-01/`，新建0700；所有文件0600/O_EXCL。

- `EXACT-PROPOSED-SOURCE.patch`：5206 bytes，SHA256 `4a775fc73ef0c43df1a22a56ace23e17089ce1ae3bcbf54f5ede2d1a754d6403`；仅三文件拟议diff，未写正式源码。
- `SOURCE-PINS.json`：三份正式原源码与拟议after size/SHA、只读依赖pins；after不代表新候选已冻结。
- `READINESS.md`：API/owner、最小写集合、不变量、兼容/producer-readset影响和廉价资格目标命令/预算。全部运行状态 UNRUN。
- `DELIVERY-MANIFEST.json`：简单文件size/SHA清单并绑定本报告；不是执行/审计框架。

| 拟议正式写路径 | 当前原bytes / SHA256 |
|---|---|
| `v25/harness/m1_a4_contracts.py` | 106670 / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58` |
| `v25/harness/m1_b1_build.py` | 12409 / `ab5303466cdd5c70256509f4aa889ad008254bc80e81293affecf1625d6a1824` |
| `v25/harness/m1_b1_regression.py` | 3642 / `76997cc28daf366d8adaa35aa580a5bc4be0dd582e0278ea490687a56aa8fdcc` |

## 方案与边界

A4 controls 只新增一个 keyword-only `copy_source=None`，并转发给原 copy_order_controls。默认继续 a4_source_identity 和 A4 exact18，不接受当前29树。B1 run_a4 从已有 before 身份显式调用 B1Build.a4_copy_source(before)；owner 将传入pins、builder.source、实时严格 b1_source_identity 三者核等并深拷贝保存。私有 B1 adapter 对真实源根用原 B1 exact29验证，再对完整29行（含不复制的11行）调用原 pinned；recipe、源完整lock及根同样受限。没有历史aggregate产品门槛、按树猜阶段、fallback、globals替换或monkeypatch。

原 MutatedCopy 仍继承 A4Build；真实 workspace_copy body、A4 rust_files和排序 snapshot未变。只把复制前的源 validate dispatch 给显式 adapter；目的18条投影/原五负控/第七pending-lock17→18完全沿原代码执行。七项原checks、IDs/reasons/paths/counts、JSON schema、失败零copies登记不改。默认18与显式29共享18份bytes时，计划比较原copy-order-controls.json整份bytes，不使用新比较器掩盖差异。

**具名修订 R3 producer 声明**：`v25-m1-recovery-r3-producer-map-2026-11-12.md` 的“no source/control body altered”是历史R3范围。此次拟议修改 source_controls参数转发、copy_order_controls身份选择/源校验dispatch和run_a4接线；新候选不能沿用那句无变化声明。原七项业务/负控statements保持。原freeze计划和R3报告只读，不回写历史；old_validators_changed=False仍仅描述旧identity validators未改。

producer仍写source-controls.json、copy-order-controls.json及同一copy-order-controls/**，没有新正式证据文件。_FIXED[A4]/_TREES[A4]、唯一symlink负控路径、_base_files的全source覆盖、evaluator/seal/consumer schema不变。三文件变更与未来独立测试将产生新source身份；旧failed partial278不能拼接为PASS。适配器维持既有非原子hash/copy证明限制，不宣称任意Python调用者的安全隔离。

## 后续廉价资格（仅计划）

建议独立脚本 `v25/tests/test_b1_a4_copy_adapter.py --evidence-dir <NEW-absolute-private-dir>`（尚未编写，确切命令见私有READINESS）。后续root实施阶段承接：私有自然import根下A4默认18正控/29拒绝，B1显式29→18，缺/错pins/误阶段、绑定后A4或B1-only bytes漂移/增删/symlink/recipe/root/lock拒绝，原七项输出及真实workspace_copy路径/转发接线。原负控仍精确核a1_copy_destination_identity_mismatch或a1_cache_tree_symlink，不能用新增adapter拒绝代替其执行。

沿用有限owner/批准解释器/清洗环境/OS guard；child15s、controller240s、总1800s、private128MiB、output32MiB、RSS2GiB、run free8GiB。fixture不含大向量，无B1Inputs.capture、构建、PG、evaluator/seal、入口23/R4/API探针重跑。资格只证明复制接缝；完整source_controls、既定回归和完整fresh验收由root另行安排，不在本任务执行。测试实现是后续单独新增文件，本精确源码patch只含上述三文件。

本轮实际写集合仅本新报告和指定新私有目录。无正式源码/共同日志/旧证据写，无测试/资格/compile/Cargo/PG/provider/full/pack/restore/Git写。SQL_LOAD_ORDER=N/A。交付SOURCE_READY exactdiff/pins后停止；root审核及另行实施授权仍待进行。
